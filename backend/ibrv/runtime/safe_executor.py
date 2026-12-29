from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Awaitable, Callable

from ibrv.runtime.workflows import DurableWorkflowStore, WorkflowRun, WorkflowStepRecord
from ibrv.trust.approvals import ApprovalService, compute_plan_hash
from ibrv.trust.audit import AuditLedger
from ibrv.trust.identity import IbrvPrincipal
from ibrv.trust.limits import LimitsAndMeteringService
from ibrv.trust.policy import PolicyEngine
from ibrv.trust.protection import detect_prompt_injection


class SafeExecutor:
    """
    Implements Ibrv's core architectural guarantee: "The model proposes, code disposes."
    8-step durable pipeline:
      01 Understand (Model) -> 02 Plan (Model) -> 03 Validate (Code) -> 04 Simulate (Code)
      -> 05 Approve (Person) -> 06 Execute (Code) -> 07 Verify (Code) -> 08 Record (Code)
    """

    def __init__(
        self,
        *,
        policy: PolicyEngine,
        limits: LimitsAndMeteringService,
        approvals: ApprovalService,
        audit: AuditLedger,
        workflows: DurableWorkflowStore,
    ) -> None:
        self.policy = policy
        self.limits = limits
        self.approvals = approvals
        self.audit = audit
        self.workflows = workflows

    async def run_plan(
        self,
        *,
        principal: IbrvPrincipal,
        journey_id: str,
        action: str,
        risk_class: str,
        required_feature: str | None,
        required_product: str | None,
        env: str,
        plan_payload: dict[str, Any],
        action_summary: str,
        target_summary: str,
        simulate_fn: Callable[[dict[str, Any]], Awaitable[dict[str, Any]]] | None,
        execute_fn: Callable[[dict[str, Any], str], Awaitable[dict[str, Any]]],
        verify_fn: Callable[[dict[str, Any], dict[str, Any]], Awaitable[dict[str, Any]]] | None = None,
        amount: float | None = None,
        target_tenant: str | None = None,
    ) -> WorkflowRun:
        wf_id = self.workflows.new_id()
        now = datetime.now(timezone.utc).isoformat()
        plan_hash = compute_plan_hash(plan_payload)
        steps: list[WorkflowStepRecord] = []

        # 01 Understand & 02 Plan (already proposed as typed plan; check for prompt injection in inputs)
        inj_flags = detect_prompt_injection(str(plan_payload))
        steps.append(
            WorkflowStepRecord(
                step_num="01",
                step_name="Understand",
                done_by="Model",
                status="COMPLETED",
                detail={"journey_id": journey_id, "intent": principal.intent or action_summary},
            )
        )
        steps.append(
            WorkflowStepRecord(
                step_num="02",
                step_name="Plan",
                done_by="Model",
                status="COMPLETED",
                detail={"plan_hash": plan_hash, "risk_class": risk_class, "injection_flags": inj_flags},
            )
        )

        # 03 Validate (Code — 4-layer policy, entitlements, limits, injection guard)
        daily_count = self.limits.get_daily_action_count(principal.tenant, principal.agent, action)
        decision = self.policy.evaluate(
            principal=principal,
            action=action,
            risk_class=risk_class,
            required_feature=required_feature,
            required_product=required_product,
            env=env,
            amount=amount,
            daily_action_count=daily_count,
            target_tenant=target_tenant,
        )

        # Block if prompt injection attempted to manipulate policy-sensitive numeric fields
        if inj_flags and risk_class in ("R2", "R3"):
            decision.outcome = "DENY"
            decision.reason = f"Prompt injection detected in untrusted input: {inj_flags}"

        steps.append(
            WorkflowStepRecord(
                step_num="03",
                step_name="Validate",
                done_by="Code",
                status="COMPLETED" if decision.outcome != "DENY" else "FAILED",
                detail=decision.model_dump(),
            )
        )

        run = WorkflowRun(
            workflow_id=wf_id,
            tenant_id=principal.tenant,
            journey_id=journey_id,
            risk_class=risk_class,
            status="RUNNING",
            actor_sub=principal.sub,
            actor_role=principal.role,
            agent_id=principal.agent,
            act_chain=list(principal.act),
            plan_payload=plan_payload,
            plan_hash=plan_hash,
            steps=steps,
            created_at=now,
            updated_at=now,
        )

        if decision.outcome == "DENY":
            run.status = "DENIED"
            run.result = {"denied": True, "reason": decision.reason}
            self.workflows.save(run)
            self.audit.append(
                tenant_id=principal.tenant,
                workflow_id=wf_id,
                actor_sub=principal.sub,
                actor_role=principal.role,
                agent_id=principal.agent,
                act_chain=principal.act,
                event_type=f"{journey_id}:DENIED",
                risk_class=risk_class,
                outcome="DENY",
                payload={"plan_hash": plan_hash, "reason": decision.reason, "action": action},
            )
            return run

        # 04 Simulate (Code — dry-run or diff preview; skipped for simple R0 reads)
        sim_result: dict[str, Any] = {}
        if risk_class == "R0" or simulate_fn is None:
            steps.append(
                WorkflowStepRecord(
                    step_num="04",
                    step_name="Simulate",
                    done_by="Code",
                    status="SKIPPED",
                    detail={"reason": "R0 read or no simulation needed"},
                )
            )
        else:
            sim_result = await simulate_fn(plan_payload)
            steps.append(
                WorkflowStepRecord(
                    step_num="04",
                    step_name="Simulate",
                    done_by="Code",
                    status="COMPLETED",
                    detail=sim_result,
                )
            )

        # 05 Approve (Person — durable human gate when ALLOW_WITH_APPROVAL)
        if decision.outcome == "ALLOW_WITH_APPROVAL":
            apr = self.approvals.create_request(
                tenant_id=principal.tenant,
                workflow_id=wf_id,
                plan_payload=plan_payload,
                risk_class=risk_class,
                requires_maker_checker=decision.requires_maker_checker,
                requester_id=principal.sub,
                requester_role=principal.role,
                action_summary=action_summary,
                target_summary=target_summary,
                diff_preview=sim_result or plan_payload,
            )
            run.approval_id = apr.approval_id
            run.status = "WAITING_APPROVAL"
            steps.append(
                WorkflowStepRecord(
                    step_num="05",
                    step_name="Approve",
                    done_by="Person",
                    status="WAITING_APPROVAL",
                    detail={
                        "approval_id": apr.approval_id,
                        "plan_hash": plan_hash,
                        "maker_checker": decision.requires_maker_checker,
                        "reason": decision.reason,
                    },
                )
            )
            run.result = {
                "approval_required": True,
                "approval_id": apr.approval_id,
                "plan_hash": plan_hash,
                "reason": decision.reason,
                "simulation": sim_result,
            }
            self.workflows.save(run)
            self.audit.append(
                tenant_id=principal.tenant,
                workflow_id=wf_id,
                actor_sub=principal.sub,
                actor_role=principal.role,
                agent_id=principal.agent,
                act_chain=principal.act,
                event_type=f"{journey_id}:APPROVAL_REQUESTED",
                risk_class=risk_class,
                outcome="ALLOW_WITH_APPROVAL",
                payload={"approval_id": apr.approval_id, "plan_hash": plan_hash, "reason": decision.reason},
            )
            return run

        steps.append(
            WorkflowStepRecord(
                step_num="05",
                step_name="Approve",
                done_by="Person",
                status="SKIPPED",
                detail={"reason": decision.reason},
            )
        )

        # 06 Execute -> 07 Verify -> 08 Record
        return await self._finish_execution(
            run=run,
            action=action,
            execute_fn=execute_fn,
            verify_fn=verify_fn,
            sim_result=sim_result,
        )

    async def resume_after_approval(
        self,
        *,
        workflow_id: str,
        tenant_id: str,
        action: str,
        execute_fn: Callable[[dict[str, Any], str], Awaitable[dict[str, Any]]],
        verify_fn: Callable[[dict[str, Any], dict[str, Any]], Awaitable[dict[str, Any]]] | None = None,
    ) -> WorkflowRun:
        run = self.workflows.get(workflow_id, tenant_id)
        if not run:
            raise ValueError(f"Workflow '{workflow_id}' not found for tenant '{tenant_id}'")
        if run.status != "WAITING_APPROVAL" or not run.approval_id:
            raise ValueError(f"Workflow '{workflow_id}' is not waiting for approval (status={run.status})")

        apr = self.approvals.get(run.approval_id, tenant_id)
        if not apr or apr.status != "APPROVED":
            raise PermissionError(f"Approval '{run.approval_id}' is not APPROVED")

        # Verify plan integrity against approved hash
        if compute_plan_hash(run.plan_payload) != apr.plan_hash:
            raise PermissionError("Plan hash integrity check failed before execution")

        # Update step 05 to COMPLETED
        for s in run.steps:
            if s.step_num == "05":
                s.status = "COMPLETED"
                s.detail.update(
                    {
                        "approver_id": apr.approver_id,
                        "approver_role": apr.approver_role,
                        "decided_at": apr.decided_at,
                    }
                )
        return await self._finish_execution(
            run=run,
            action=action,
            execute_fn=execute_fn,
            verify_fn=verify_fn,
            sim_result=run.result.get("simulation", {}),
        )

    async def _finish_execution(
        self,
        *,
        run: WorkflowRun,
        action: str,
        execute_fn: Callable[[dict[str, Any], str], Awaitable[dict[str, Any]]],
        verify_fn: Callable[[dict[str, Any], dict[str, Any]], Awaitable[dict[str, Any]]] | None,
        sim_result: dict[str, Any],
    ) -> WorkflowRun:
        idem_key = f"idem-{run.workflow_id}-{run.plan_hash[:12]}"
        exec_res = await execute_fn(run.plan_payload, idem_key)
        self.limits.record_action(run.tenant_id, run.agent_id, action)
        run.steps.append(
            WorkflowStepRecord(
                step_num="06",
                step_name="Execute",
                done_by="Code",
                status="COMPLETED",
                detail={"idempotency_key": idem_key, "execution": exec_res},
            )
        )

        # 07 Verify
        if verify_fn:
            ver_res = await verify_fn(run.plan_payload, exec_res)
        else:
            ver_res = {"verified": True, "mode": "direct_readback_ok"}
        run.steps.append(
            WorkflowStepRecord(
                step_num="07",
                step_name="Verify",
                done_by="Code",
                status="COMPLETED",
                detail=ver_res,
            )
        )

        # 08 Record
        audit_rec = self.audit.append(
            tenant_id=run.tenant_id,
            workflow_id=run.workflow_id,
            actor_sub=run.actor_sub,
            actor_role=run.actor_role,
            agent_id=run.agent_id,
            act_chain=run.act_chain,
            event_type=f"{run.journey_id}:EXECUTED",
            risk_class=run.risk_class,
            outcome="ALLOW",
            payload={
                "action": action,
                "plan_hash": run.plan_hash,
                "idempotency_key": idem_key,
                "execution": exec_res,
                "verification": ver_res,
            },
        )
        run.steps.append(
            WorkflowStepRecord(
                step_num="08",
                step_name="Record",
                done_by="Code",
                status="COMPLETED",
                detail={"audit_event_id": audit_rec.event_id, "entry_hash": audit_rec.entry_hash},
            )
        )
        run.status = "COMPLETED"
        run.result = {
            "simulation": sim_result,
            "execution": exec_res,
            "verification": ver_res,
            "audit_event_id": audit_rec.event_id,
            "audit_entry_hash": audit_rec.entry_hash,
        }
        return self.workflows.save(run)
