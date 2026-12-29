from __future__ import annotations

from typing import Any

import yaml

from ibrv.brain.capability_graph import resolve_capability_path
from ibrv.brain.context import TenantContextService
from ibrv.msiv_core.client import MsivCoreClient
from ibrv.runtime.model_gateway import ModelGateway
from ibrv.runtime.registries import JOURNEY_REGISTRY
from ibrv.runtime.safe_executor import SafeExecutor
from ibrv.runtime.workflows import WorkflowRun
from ibrv.trust.identity import IbrvPrincipal


class ConfigureEngine:
    """Pillar 1 (Launch / Configure): Intent -> Capability Graph -> YAML Manifest -> Sandbox -> Maker-Checker -> Production."""

    def __init__(
        self,
        *,
        msiv: MsivCoreClient,
        context: TenantContextService,
        gateway: ModelGateway,
        executor: SafeExecutor,
    ) -> None:
        self.msiv = msiv
        self.context = context
        self.gateway = gateway
        self.executor = executor

    async def draft_plan(
        self,
        *,
        principal: IbrvPrincipal,
        journey_id: str,
        prompt: str,
        overrides: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        journey = JOURNEY_REGISTRY.get(journey_id) or JOURNEY_REGISTRY["launch-revolving-credit"]
        cap_path = resolve_capability_path(journey.journey_id)
        tenant_ctx = self.context.get_context(principal.tenant)

        params = dict(journey.default_params)
        if overrides:
            params.update(overrides)

        manifest = {
            "plan": journey.journey_id,
            "journey_version": journey.version,
            "tenant": principal.tenant,
            "env": "sandbox -> production",
            "name": params.get("name", journey.title),
            "program": {
                "type": params.get("type", "revolving_credit"),
                "network": params.get("network", "visa"),
                "shared_limit": params.get("shared_limit", {"mode": "corporate", "amount": 50000}),
            },
            "fees": params.get("fees", {"annual": 0, "late_payment": {"percent": 2.0}}),
            "installments": params.get("installments", {"max": 12, "interest": {"monthly_percent": 1.99}}),
            "tokenization": params.get("tokenization", "enabled"),
            "accounting": params.get("accounting", {"event_set": "default"}),
            "checks": ["schema", "dependencies", "entitlement", "policy"],
            "tests": params.get("tests", ["purchase", "installment", "statement", "payment"]),
            "approval": "maker_checker(product_admin)",
        }

        fallback = (
            f"Mapped intent '{prompt or cap_path.intent}' through the MSIV Capability Graph "
            f"({len(cap_path.apis)} APIs, {len(cap_path.events)} events, {len(cap_path.accounting)} accounting rules). "
            f"Drafted manifest for '{manifest['name']}' targeting {principal.tenant}. "
            f"Next step: apply to Sandbox (R1) to run synthetic tests ({', '.join(manifest['tests'])}), "
            f"then request maker-checker promotion to Production (R2)."
        )
        llm = await self.gateway.complete(
            tenant_id=principal.tenant,
            agent_id=principal.agent,
            system_prompt="You are the Ibrv Configure assistant for the MSIV banking platform. Be concise and cite API steps.",
            user_prompt=f"Intent: {prompt}\nJourney: {journey.journey_id}\nManifest: {manifest}",
            fallback_response=fallback,
            new_conversation=True,
        )

        return {
            "journey": journey.model_dump(),
            "capability_path": cap_path.model_dump(),
            "tenant_context_summary": {
                "entitlements": tenant_ctx["entitlements"],
                "existing_production_programs": [p["name"] for p in tenant_ctx["programs"]["production"]],
            },
            "manifest": manifest,
            "manifest_yaml": yaml.safe_dump(manifest, sort_keys=False),
            "assistant_guidance": llm["text"],
            "model_meta": {"provider": llm["provider"], "tokens": llm["tokens"], "cost_usd": llm["cost_usd"]},
        }

    async def apply_to_sandbox(self, *, principal: IbrvPrincipal, manifest: dict[str, Any]) -> WorkflowRun:
        async def simulate_fn(plan: dict[str, Any]) -> dict[str, Any]:
            existing = await self.msiv.list_programs(principal.tenant, env="sandbox")
            return {
                "target_env": "sandbox",
                "diff": {"action": "CREATE_PROGRAM", "program_name": plan["name"], "existing_sandbox_count": len(existing)},
                "schema_valid": True,
                "dependencies_valid": True,
            }

        async def execute_fn(plan: dict[str, Any], idem_key: str) -> dict[str, Any]:
            prog = await self.msiv.create_program(
                tenant_id=principal.tenant,
                env="sandbox",
                name=plan["name"],
                program_type=plan["program"]["type"],
                network=plan["program"]["network"],
                config={
                    "shared_limit": plan["program"].get("shared_limit"),
                    "fees": plan.get("fees"),
                    "installments": plan.get("installments"),
                    "tokenization": plan.get("tokenization"),
                    "accounting": plan.get("accounting"),
                },
                idempotency_key=idem_key,
            )
            tests = await self.msiv.run_synthetic_tests(
                tenant_id=principal.tenant,
                program_id=prog["program_id"],
                tests=plan.get("tests", ["purchase", "installment", "statement", "payment"]),
            )
            return {"program": prog, "synthetic_tests": tests}

        async def verify_fn(plan: dict[str, Any], exec_res: dict[str, Any]) -> dict[str, Any]:
            progs = await self.msiv.list_programs(principal.tenant, env="sandbox")
            found = any(p["program_id"] == exec_res["program"]["program_id"] for p in progs)
            return {
                "verified": found and exec_res["synthetic_tests"]["all_passed"],
                "readback_program_id": exec_res["program"]["program_id"],
                "tests_passed": len(exec_res["synthetic_tests"]["scenarios"]),
            }

        return await self.executor.run_plan(
            principal=principal,
            journey_id=manifest.get("plan", "launch-revolving-credit"),
            action="configure.sandbox.apply",
            risk_class="R1",
            required_feature="configure",
            required_product="revolving_credit",
            env="sandbox",
            plan_payload=manifest,
            action_summary=f"Apply '{manifest['name']}' manifest to sandbox",
            target_summary=f"tenant={principal.tenant} · env=sandbox",
            simulate_fn=simulate_fn,
            execute_fn=execute_fn,
            verify_fn=verify_fn,
        )

    async def promote_to_production(self, *, principal: IbrvPrincipal, manifest: dict[str, Any]) -> WorkflowRun:
        async def simulate_fn(plan: dict[str, Any]) -> dict[str, Any]:
            prod = await self.msiv.list_programs(principal.tenant, env="production")
            return {
                "target_env": "production",
                "diff": {
                    "action": "PROMOTE_TO_PRODUCTION",
                    "program_name": plan["name"],
                    "program_type": plan["program"]["type"],
                    "shared_limit": plan["program"].get("shared_limit"),
                    "fees": plan.get("fees"),
                    "installments": plan.get("installments"),
                    "existing_production_programs": [p["name"] for p in prod],
                },
            }

        async def execute_fn(plan: dict[str, Any], idem_key: str) -> dict[str, Any]:
            return await self._execute_production_promotion(principal.tenant, plan, idem_key)

        async def verify_fn(plan: dict[str, Any], exec_res: dict[str, Any]) -> dict[str, Any]:
            return await self._verify_production_promotion(principal.tenant, exec_res)

        return await self.executor.run_plan(
            principal=principal,
            journey_id=manifest.get("plan", "launch-revolving-credit"),
            action="configure.production.promote",
            risk_class="R2",
            required_feature="configure",
            required_product="revolving_credit",
            env="production",
            plan_payload=manifest,
            action_summary=f"Promote '{manifest['name']}' manifest to production",
            target_summary=f"tenant={principal.tenant} · env=production · program={manifest['name']}",
            simulate_fn=simulate_fn,
            execute_fn=execute_fn,
            verify_fn=verify_fn,
        )

    async def _execute_production_promotion(
        self, tenant_id: str, plan: dict[str, Any], idem_key: str
    ) -> dict[str, Any]:
        prog = await self.msiv.create_program(
            tenant_id=tenant_id,
            env="production",
            name=plan["name"],
            program_type=plan["program"]["type"],
            network=plan["program"]["network"],
            config={
                "shared_limit": plan["program"].get("shared_limit"),
                "fees": plan.get("fees"),
                "installments": plan.get("installments"),
                "tokenization": plan.get("tokenization"),
                "accounting": plan.get("accounting"),
            },
            idempotency_key=idem_key,
        )
        self.context.record_decision(
            tenant_id,
            {"type": "production_promotion", "program_id": prog["program_id"], "name": plan["name"]},
        )
        return {"program": prog, "promoted": True}

    async def _verify_production_promotion(self, tenant_id: str, exec_res: dict[str, Any]) -> dict[str, Any]:
        progs = await self.msiv.list_programs(tenant_id, env="production")
        found = any(p["program_id"] == exec_res["program"]["program_id"] for p in progs)
        return {"verified": found, "readback_program_id": exec_res["program"]["program_id"], "env": "production"}

    async def resume_production_promotion(self, *, workflow_id: str, tenant_id: str) -> WorkflowRun:
        return await self.executor.resume_after_approval(
            workflow_id=workflow_id,
            tenant_id=tenant_id,
            action="configure.production.promote",
            execute_fn=lambda plan, idem: self._execute_production_promotion(tenant_id, plan, idem),
            verify_fn=lambda plan, res: self._verify_production_promotion(tenant_id, res),
        )
