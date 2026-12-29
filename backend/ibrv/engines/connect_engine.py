from __future__ import annotations

from typing import Any

from ibrv.msiv_core.client import MsivCoreClient
from ibrv.runtime.safe_executor import SafeExecutor
from ibrv.runtime.workflows import WorkflowRun
from ibrv.trust.identity import IdentityService, IbrvPrincipal


class ConnectEngine:
    """
    Pillar 3 (Connect — Bring Your Own AI):
    Implements the 9-step virtual card issuance flow with RFC 8693 token exchange,
    4-layer policy & cap enforcement, approval routing when above bank cap, and strict PCI isolation.
    """

    def __init__(
        self,
        *,
        identity: IdentityService,
        msiv: MsivCoreClient,
        executor: SafeExecutor,
    ) -> None:
        self.identity = identity
        self.msiv = msiv
        self.executor = executor

    async def issue_single_use_card(
        self,
        *,
        principal: IbrvPrincipal,
        account_id: str,
        amount: float,
        category: str = "travel",
        valid_days: int = 7,
        customer_sub: str | None = None,
    ) -> dict[str, Any]:
        # Step 1 & 2: Simulate RFC 8693 hop exchange for the bank agent -> Ibrv Edge -> MSIV Cards API
        subject_token, _ = self.identity.issue_token(
            aud="ibrv-edge",
            tenant=principal.tenant,
            org=principal.org,
            sub=customer_sub or principal.sub,
            role=principal.role,
            agent=principal.agent,
            agent_owner=principal.agent_owner,
            act=principal.act or ["consumer-assistant", principal.agent],
            intent=principal.intent or f"single-use ${amount:.0f} virtual card for {category}",
            env=principal.env,
            scopes=principal.scopes or ["cards.virtual.create", "cards.read"],
            limits=principal.limits,
            cnf=principal.cnf,
        )
        exchanged_token, exchanged_principal = self.identity.exchange_token(
            subject_token,
            new_aud="msiv-cards-api",
            actor_hop="ibrv-edge",
            client_cert_thumbprint=principal.cnf or None,
        )

        plan_payload = {
            "tool": "issue_single_use_card",
            "account_id": account_id,
            "amount": float(amount),
            "category": category,
            "valid_days": int(valid_days),
            "env": exchanged_principal.env,
            "act_chain": exchanged_principal.act,
        }

        async def simulate_fn(plan: dict[str, Any]) -> dict[str, Any]:
            return {
                "preview": f"Create single-use virtual card on {plan['account_id']} for ${plan['amount']:.2f} ({plan['category']}, {plan['valid_days']}d)",
                "pci_boundary": "PAN/CVV generated in MSIV PCI zone only; never enters Ibrv",
            }

        async def execute_fn(plan: dict[str, Any], idem_key: str) -> dict[str, Any]:
            return await self._execute_card_issue(exchanged_principal.tenant, plan, idem_key)

        async def verify_fn(plan: dict[str, Any], exec_res: dict[str, Any]) -> dict[str, Any]:
            # Confirm zero PCI leakage in Ibrv response
            has_pan = "pan" in exec_res or "cvv" in exec_res
            return {
                "verified": (not has_pan) and bool(exec_res.get("card_id")),
                "pci_clean": not has_pan,
                "card_id": exec_res.get("card_id"),
                "status": exec_res.get("status"),
            }

        run = await self.executor.run_plan(
            principal=exchanged_principal,
            journey_id="issue-single-use-card",
            action="cards.virtual.create",
            risk_class="R3",
            required_feature="connect_mcp",
            required_product="virtual_cards",
            env=exchanged_principal.env,
            plan_payload=plan_payload,
            action_summary=f"Issue single-use ${amount:.2f} virtual card ({category}, {valid_days}d)",
            target_summary=f"tenant={exchanged_principal.tenant} · account={account_id} · agent={exchanged_principal.agent}",
            simulate_fn=simulate_fn,
            execute_fn=execute_fn,
            verify_fn=verify_fn,
            amount=amount,
        )

        # Build explicit 9-step Connect sequence trace for UI & Developer Portal visibility
        sequence_trace = [
            {"step": 1, "from": "Bank agent", "to": "Ibrv Edge (MCP)", "detail": f"Connected as '{exchanged_principal.agent}' (mTLS cnf verified)"},
            {"step": 2, "from": "Ibrv Edge", "to": "Identity & policy", "detail": f"RFC 8693 exchange -> aud=msiv-cards-api · act={' -> '.join(exchanged_principal.act)}"},
            {"step": 3, "from": "Bank agent", "to": "Ibrv Edge", "detail": "discover -> issue_single_use_card (R3)"},
            {"step": 4, "from": "Bank agent", "to": "Ibrv Edge", "detail": f"call: ${amount:.2f} · {category} · {valid_days} days"},
            {"step": 5, "from": "Ibrv Edge", "to": "Identity & policy", "detail": run.steps[2].detail.get("reason", run.status)},
            {"step": 6, "from": "Ibrv Edge", "to": "Safe executor", "detail": f"workflow={run.workflow_id} · status={run.status}"},
        ]
        if run.status == "COMPLETED":
            card = run.result["execution"]
            sequence_trace.extend(
                [
                    {"step": 7, "from": "Safe executor", "to": "MSIV APIs", "detail": f"POST /wallet/v2/cards (idempotent)"},
                    {"step": 8, "from": "MSIV PCI Zone", "to": "Safe executor", "detail": f"card_id={card['card_id']} (last4={card['last4']}) · NO PAN/CVV returned"},
                    {"step": 9, "from": "Safe executor", "to": "Bank agent", "detail": f"Returned card_id={card['card_id']}, status={card['status']}"},
                ]
            )
        elif run.status == "WAITING_APPROVAL":
            sequence_trace.append(
                {"step": 7, "from": "Safe executor", "to": "Control Center Inbox", "detail": f"Paused for human approval ({run.approval_id})"}
            )

        return {
            "workflow": run.model_dump(),
            "token_claims": exchanged_principal.model_dump(),
            "token_preview": exchanged_token[:42] + "...",
            "sequence_trace": sequence_trace,
        }

    async def _execute_card_issue(self, tenant_id: str, plan: dict[str, Any], idem_key: str) -> dict[str, Any]:
        return await self.msiv.create_virtual_card(
            tenant_id=tenant_id,
            env=plan.get("env", "production"),
            account_id=plan["account_id"],
            spend_limit=float(plan["amount"]),
            category=plan["category"],
            valid_days=int(plan["valid_days"]),
            idempotency_key=idem_key,
        )

    async def resume_card_issue(self, *, workflow_id: str, tenant_id: str) -> WorkflowRun:
        return await self.executor.resume_after_approval(
            workflow_id=workflow_id,
            tenant_id=tenant_id,
            action="cards.virtual.create",
            execute_fn=lambda plan, idem: self._execute_card_issue(tenant_id, plan, idem),
            verify_fn=lambda plan, res: self._verify_pci_clean(res),
        )

    @staticmethod
    async def _verify_pci_clean(res: dict[str, Any]) -> dict[str, Any]:
        has_pan = "pan" in res or "cvv" in res
        return {"verified": (not has_pan) and bool(res.get("card_id")), "pci_clean": not has_pan}
