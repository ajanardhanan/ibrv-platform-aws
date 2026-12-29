from __future__ import annotations

import fnmatch
import time
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, Field

from ibrv.settings import settings
from ibrv.trust.identity import IbrvPrincipal


class PolicyDecision(BaseModel):
    outcome: Literal["ALLOW", "ALLOW_WITH_APPROVAL", "DENY"]
    reason: str
    risk_class: str
    requires_maker_checker: bool = False
    requires_step_up: bool = False
    matched_layers: list[str] = Field(default_factory=list)
    latency_ms: float = 0.0


class PolicyEngine:
    """
    Deterministic 4-layer Cedar-style Policy Engine (runs strictly outside the LLM):
      Layer 1: MSIV platform ceiling
      Layer 2: Tenant entitlements
      Layer 3: Bank policy (roles, registered agents, limits)
      Layer 4: This request (person, agent, action, amount, env, risk class)
    """

    def __init__(self, config_dir: Path | None = None) -> None:
        self._config_dir = config_dir or settings.config_dir
        self._ceiling: dict[str, Any] = {}
        self._tenants: dict[str, dict[str, Any]] = {}
        self.reload()

    def reload(self) -> None:
        ceiling_path = self._config_dir / "platform_ceiling.yaml"
        self._ceiling = yaml.safe_load(ceiling_path.read_text(encoding="utf-8"))
        self._tenants = {}
        tenants_dir = self._config_dir / "tenants"
        if tenants_dir.exists():
            for fp in sorted(tenants_dir.glob("*.yaml")):
                data = yaml.safe_load(fp.read_text(encoding="utf-8"))
                self._tenants[data["tenant_id"]] = data

    @property
    def ceiling(self) -> dict[str, Any]:
        return self._ceiling

    def list_tenants(self) -> list[dict[str, Any]]:
        return list(self._tenants.values())

    def get_tenant(self, tenant_id: str) -> dict[str, Any] | None:
        return self._tenants.get(tenant_id)

    def update_agent_limits(self, tenant_id: str, agent_id: str, new_limits: dict[str, Any]) -> dict[str, Any]:
        tenant = self._tenants.get(tenant_id)
        if not tenant:
            raise ValueError(f"Unknown tenant: {tenant_id}")
        agent = tenant.get("registered_agents", {}).get(agent_id)
        if not agent:
            raise ValueError(f"Unknown agent {agent_id} for tenant {tenant_id}")

        # Enforce Layer 1 ceiling on any bank policy update
        caps = self._ceiling["global_caps"]
        if "single_use_card_max_amount" in new_limits:
            if float(new_limits["single_use_card_max_amount"]) > caps["max_single_use_card_amount"]:
                raise ValueError(
                    f"Bank cap exceeds MSIV platform ceiling (${caps['max_single_use_card_amount']})"
                )
        if "single_use_card_daily_count" in new_limits:
            if int(new_limits["single_use_card_daily_count"]) > caps["max_single_use_cards_per_day"]:
                raise ValueError(
                    f"Bank daily count exceeds MSIV platform ceiling ({caps['max_single_use_cards_per_day']}/day)"
                )

        agent["limits"].update(new_limits)
        return agent

    def allowed_knowledge_audiences(self, role: str) -> list[str]:
        mapping = self._ceiling.get("role_knowledge_access", {})
        return list(mapping.get(role, ["External/Tenants"]))

    @staticmethod
    def _matches_any(action: str, patterns: list[str]) -> bool:
        return any(fnmatch.fnmatch(action, pat) for pat in patterns)

    def evaluate(
        self,
        *,
        principal: IbrvPrincipal,
        action: str,
        risk_class: str,
        required_feature: str | None = None,
        required_product: str | None = None,
        env: str | None = None,
        amount: float | None = None,
        daily_action_count: int = 0,
        target_tenant: str | None = None,
    ) -> PolicyDecision:
        t0 = time.perf_counter()
        layers: list[str] = []
        req_env = env or principal.env

        def finish(
            outcome: Literal["ALLOW", "ALLOW_WITH_APPROVAL", "DENY"],
            reason: str,
            maker_checker: bool = False,
            step_up: bool = False,
        ) -> PolicyDecision:
            elapsed = round((time.perf_counter() - t0) * 1000, 3)
            return PolicyDecision(
                outcome=outcome,
                reason=reason,
                risk_class=risk_class,
                requires_maker_checker=maker_checker,
                requires_step_up=step_up,
                matched_layers=layers,
                latency_ms=elapsed,
            )

        # Cross-tenant isolation check (Principle 8)
        if target_tenant and target_tenant != principal.tenant:
            return finish("DENY", f"Cross-tenant access denied: token tenant '{principal.tenant}' != target '{target_tenant}'")

        # Layer 1: MSIV Platform Ceiling
        risk_cfg = self._ceiling["risk_classes"].get(risk_class)
        if not risk_cfg:
            return finish("DENY", f"Unknown risk class '{risk_class}'")
        if req_env == "production" and not risk_cfg.get("allowed_in_production", False):
            return finish("DENY", f"Risk class {risk_class} is not allowed in production")
        if action.startswith("resolve.write") and not self._ceiling["global_caps"].get("resolve_write_allowed", False):
            return finish("DENY", "MSIV platform ceiling: Resolve is strictly read-only in Phase 1")
        if amount is not None and amount > self._ceiling["global_caps"]["max_single_use_card_amount"]:
            return finish(
                "DENY",
                f"Amount ${amount:.2f} exceeds MSIV platform ceiling (${self._ceiling['global_caps']['max_single_use_card_amount']})",
            )
        layers.append("L1:platform_ceiling")

        # Layer 2: Tenant Entitlements
        tenant_cfg = self._tenants.get(principal.tenant)
        if not tenant_cfg:
            return finish("DENY", f"Unknown tenant '{principal.tenant}'")
        entitlements = tenant_cfg.get("entitlements", {})
        if required_feature and required_feature not in entitlements.get("ibrv_features", []):
            return finish("DENY", f"Tenant '{principal.tenant}' is not entitled to Ibrv feature '{required_feature}'")
        if required_product and required_product not in entitlements.get("products", []):
            return finish("DENY", f"Tenant '{principal.tenant}' is not entitled to MSIV product '{required_product}'")
        layers.append("L2:tenant_entitlements")

        # Layer 3: Bank Policy (Role + Registered Agent intersection -> no confused deputy)
        role_cfg = tenant_cfg.get("roles", {}).get(principal.role)
        if not role_cfg:
            return finish("DENY", f"Role '{principal.role}' is not defined for tenant '{principal.tenant}'")
        if not self._matches_any(action, role_cfg.get("permissions", [])):
            return finish("DENY", f"Role '{principal.role}' lacks permission for action '{action}'")

        agent_cfg = tenant_cfg.get("registered_agents", {}).get(principal.agent)
        if not agent_cfg:
            return finish("DENY", f"Agent '{principal.agent}' is not registered for tenant '{principal.tenant}'")
        if req_env not in agent_cfg.get("allowed_envs", []):
            return finish("DENY", f"Agent '{principal.agent}' is not permitted in environment '{req_env}'")
        if not self._matches_any(action, agent_cfg.get("allowed_scopes", [])):
            return finish("DENY", f"Agent '{principal.agent}' lacks scope for action '{action}'")

        # Also check token scope intersection
        if principal.scopes and not self._matches_any(action, principal.scopes):
            return finish("DENY", f"Delegated token scopes do not include '{action}'")
        layers.append("L3:bank_policy")

        # Layer 4: Request Context (risk class, amount caps, daily counts)
        layers.append("L4:request_context")
        agent_limits = agent_cfg.get("limits", {})

        if risk_class == "R0":
            return finish("ALLOW", "R0 read allowed by role, agent scope, and tenant entitlements")

        if risk_class == "R1":
            if req_env != "sandbox":
                return finish("DENY", "R1 writes are permitted in sandbox only")
            return finish("ALLOW", "R1 sandbox write allowed; reversible and logged")

        if risk_class == "R2":
            return finish(
                "ALLOW_WITH_APPROVAL",
                "R2 production change requires confirmation and maker-checker approval",
                maker_checker=True,
            )

        if risk_class == "R3":
            max_amt = float(agent_limits.get("single_use_card_max_amount", 0.0))
            max_daily = int(agent_limits.get("single_use_card_daily_count", 0))
            if amount is not None and amount > max_amt:
                return finish(
                    "ALLOW_WITH_APPROVAL",
                    f"R3 amount ${amount:.2f} exceeds bank agent cap (${max_amt:.2f}); approval needed in Control Center",
                    maker_checker=False,
                    step_up=True,
                )
            if max_daily > 0 and daily_action_count >= max_daily:
                return finish(
                    "ALLOW_WITH_APPROVAL",
                    f"R3 daily count ({daily_action_count}/{max_daily}) reached; approval needed in Control Center",
                    maker_checker=False,
                    step_up=True,
                )
            return finish(
                "ALLOW",
                f"R3 action within bank limits (amount <= ${max_amt:.2f}, daily count {daily_action_count + 1}/{max_daily})",
            )

        return finish("DENY", f"Unhandled risk class {risk_class}")
