from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from ibrv.app_state import IbrvContainer, get_container
from ibrv.brain.capability_graph import CAPABILITY_GRAPH, resolve_capability_path
from ibrv.runtime.registries import JOURNEY_REGISTRY, TOOL_CATALOG
from ibrv.settings import settings
from ibrv.trust.identity import IbrvPrincipal


class IssueTokenRequest(BaseModel):
    tenant: str = "bank-123"
    sub: str = "user-8812"
    role: str = "product_manager"
    agent: str = "ops-copilot"
    env: str = "sandbox"
    intent: str = ""
    aud: str = "ibrv-edge"
    scopes: list[str] = Field(default_factory=list)


class ConfigureDraftRequest(BaseModel):
    tenant: str = "bank-123"
    sub: str = "pm-alice"
    role: str = "product_manager"
    journey_id: str = "launch-revolving-credit"
    prompt: str = "Help me launch a revolving credit product"
    overrides: dict[str, Any] = Field(default_factory=dict)


class ConfigureExecuteRequest(BaseModel):
    tenant: str = "bank-123"
    sub: str = "pm-alice"
    role: str = "product_manager"
    manifest: dict[str, Any]


class ResolveRunRequest(BaseModel):
    tenant: str = "bank-123"
    sub: str = "ops-marcus"
    role: str = "operations_analyst"


class ConnectCardRequest(BaseModel):
    tenant: str = "bank-123"
    sub: str = "user-8812"
    role: str = "branch_manager"
    agent: str = "travel-assistant"
    env: str = "production"
    account_id: str = "acc-123-101"
    amount: float = 500.0
    category: str = "travel"
    valid_days: int = 7
    intent: str = "single-use card for a trip"


class ApprovalDecisionRequest(BaseModel):
    tenant: str = "bank-123"
    approver_id: str = "admin-priya"
    approver_role: str = "admin"
    approve: bool = True
    note: str = ""


class UpdateAgentLimitsRequest(BaseModel):
    tenant: str = "bank-123"
    agent_id: str = "travel-assistant"
    limits: dict[str, Any]


class AnalyticsQueryRequest(BaseModel):
    tenant: str = "bank-123"
    question: str = "Summarize events and volume by event type"


class IntegrationConfigRequest(BaseModel):
    llm_provider: str | None = None
    bedrock_model_id: str | None = None
    bedrock_guardrail_id: str | None = None
    bedrock_guardrail_version: str | None = None
    aws_region: str | None = None
    llm_model: str | None = None
    llm_base_url: str | None = None
    msiv_mode: str | None = None
    msiv_sandbox_base_url: str | None = None
    msiv_docs_base_url: str | None = None
    msiv_server_key: str | None = None
    msiv_server_secret: str | None = None
    persist_to_env: bool = False


class LlmTestRequest(BaseModel):
    prompt: str = "Confirm Ibrv Model Gateway connectivity in one sentence."


def create_app(container: IbrvContainer | None = None) -> FastAPI:
    app = FastAPI(title="Ibrv Platform API", version="0.1.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    c = container or get_container()

    def _build_principal(
        *,
        tenant: str,
        sub: str,
        role: str,
        agent: str,
        env: str,
        intent: str,
        scopes: list[str] | None = None,
    ) -> IbrvPrincipal:
        t_cfg = c.policy.get_tenant(tenant)
        if not t_cfg:
            raise HTTPException(status_code=404, detail=f"Unknown tenant '{tenant}'")
        agent_cfg = t_cfg.get("registered_agents", {}).get(agent, {})
        _, principal = c.identity.issue_token(
            aud="ibrv-edge",
            tenant=tenant,
            org=t_cfg.get("org_id", "default"),
            sub=sub,
            role=role,
            agent=agent,
            agent_owner=agent_cfg.get("owner", "ibrv"),
            act=[sub, agent],
            intent=intent,
            env=env,
            scopes=scopes or agent_cfg.get("allowed_scopes", []),
            limits=agent_cfg.get("limits", {}),
            cnf=agent_cfg.get("client_cert_thumbprint", ""),
        )
        return principal

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "platform": "Ibrv Intelligence Layer (AWS Bedrock)",
            "core": "MSIV Deterministic Core",
            "aws_account_id": settings.aws_account_id,
            "aws_region": settings.effective_aws_region(),
            "cell_id": settings.cell_id,
            "msiv_mode": c.msiv.mode,
            "llm_provider": c.gateway.active_provider(),
            "llm_model": c.gateway.active_model(),
            "audit_s3_enabled": bool(settings.audit_s3_bucket),
            "workflows_ddb_enabled": bool(settings.workflows_ddb_table),
            "knowledge_version": c.knowledge.version,
        }

    # --- AWS Cloud & Bedrock Diagnostics ---
    @app.get("/api/aws/status")
    def aws_status() -> dict[str, Any]:
        return {
            "target_account_id": settings.aws_account_id,
            "region": settings.effective_aws_region(),
            "cell_id": settings.cell_id,
            "caller_identity": c.aws.get_caller_identity(),
            "bedrock": c.gateway.status_summary(),
            "stores": {
                "audit_s3_bucket": settings.audit_s3_bucket or "(local SQLite fallback)",
                "workflows_ddb_table": settings.workflows_ddb_table or "(local SQLite fallback)",
                "approvals_ddb_table": settings.approvals_ddb_table or "(local SQLite fallback)",
                "per_tenant_kms_configured": bool(settings.tenant_kms_key("bank-123")),
            },
        }

    @app.get("/api/aws/bedrock/models")
    def list_bedrock_models() -> dict[str, Any]:
        return c.aws.list_bedrock_models()

    # --- Live LLM & MSIV Sandbox Integrations ---
    @app.get("/api/integrations/status")
    def integrations_status() -> dict[str, Any]:
        return {
            "llm": c.gateway.status_summary(),
            "msiv": c.msiv.status_summary(),
            "aws": {
                "account_id": settings.aws_account_id,
                "region": settings.effective_aws_region(),
                "audit_s3_bucket": settings.audit_s3_bucket,
                "workflows_ddb_table": settings.workflows_ddb_table,
            },
            "env_file_exists": (settings.root_dir / ".env").exists(),
        }

    @app.post("/api/integrations/config")
    def update_integrations_config(req: IntegrationConfigRequest) -> dict[str, Any]:
        if req.llm_provider is not None:
            settings.llm_provider = req.llm_provider.strip()
        if req.bedrock_model_id is not None:
            settings.bedrock_model_id = req.bedrock_model_id.strip()
        if req.bedrock_guardrail_id is not None:
            settings.bedrock_guardrail_id = req.bedrock_guardrail_id.strip()
        if req.bedrock_guardrail_version is not None:
            settings.bedrock_guardrail_version = req.bedrock_guardrail_version.strip()
        if req.aws_region is not None:
            settings.aws_region = req.aws_region.strip()
        if req.llm_model is not None:
            settings.llm_model = req.llm_model.strip()
        if req.llm_base_url is not None:
            settings.llm_base_url = req.llm_base_url.strip()

        msiv_changed = False
        if req.msiv_mode is not None:
            settings.msiv_mode = req.msiv_mode.strip()
            msiv_changed = True
        if req.msiv_sandbox_base_url is not None:
            settings.msiv_sandbox_base_url = req.msiv_sandbox_base_url.strip()
            msiv_changed = True
        if req.msiv_docs_base_url is not None:
            settings.msiv_docs_base_url = req.msiv_docs_base_url.strip()
        if req.msiv_server_key:
            settings.msiv_server_key = req.msiv_server_key.strip()
            msiv_changed = True
        if req.msiv_server_secret:
            settings.msiv_server_secret = req.msiv_server_secret.strip()
            msiv_changed = True
        if msiv_changed:
            c.msiv.clear_token_cache()

        persisted = False
        if req.persist_to_env:
            env_lines = [
                f"IBRV_AWS_ACCOUNT_ID={settings.aws_account_id}",
                f"IBRV_AWS_REGION={settings.aws_region}",
                f"IBRV_CELL_ID={settings.cell_id}",
                f"IBRV_LLM_PROVIDER={settings.llm_provider}",
                f"IBRV_BEDROCK_MODEL_ID={settings.bedrock_model_id}",
                f"IBRV_BEDROCK_GUARDRAIL_ID={settings.bedrock_guardrail_id}",
                f"IBRV_BEDROCK_GUARDRAIL_VERSION={settings.bedrock_guardrail_version}",
                f"IBRV_MSIV_MODE={settings.msiv_mode}",
                f"IBRV_MSIV_SANDBOX_BASE_URL={settings.msiv_sandbox_base_url}",
                f"IBRV_MSIV_DOCS_BASE_URL={settings.msiv_docs_base_url}",
                f"IBRV_MSIV_SERVER_KEY={settings.msiv_server_key}",
                f"IBRV_MSIV_SERVER_SECRET={settings.msiv_server_secret}",
            ]
            (settings.root_dir / ".env").write_text("\n".join(env_lines) + "\n", encoding="utf-8")
            persisted = True

        return {
            "saved": True,
            "persisted_to_env": persisted,
            "llm": c.gateway.status_summary(),
            "msiv": c.msiv.status_summary(),
        }

    @app.post("/api/integrations/llm/test")
    async def test_live_llm(req: LlmTestRequest) -> dict[str, Any]:
        return await c.gateway.test_connection(prompt=req.prompt)

    @app.post("/api/integrations/msiv/test")
    async def test_live_msiv() -> dict[str, Any]:
        return await c.msiv.test_connection()

    @app.get("/api/tenants")
    def list_tenants() -> list[dict[str, Any]]:
        return c.policy.list_tenants()

    @app.get("/api/registries")
    def registries() -> dict[str, Any]:
        return {
            "journeys": [j.model_dump() for j in JOURNEY_REGISTRY.values()],
            "tools": [t.model_dump() for t in TOOL_CATALOG.values()],
            "capability_graph": {k: v.model_dump() for k, v in CAPABILITY_GRAPH.items()},
            "platform_ceiling": c.policy.ceiling,
        }

    @app.post("/api/tokens/issue")
    def issue_token(req: IssueTokenRequest) -> dict[str, Any]:
        t_cfg = c.policy.get_tenant(req.tenant)
        if not t_cfg:
            raise HTTPException(status_code=404, detail=f"Unknown tenant '{req.tenant}'")
        agent_cfg = t_cfg.get("registered_agents", {}).get(req.agent, {})
        token, principal = c.identity.issue_token(
            aud=req.aud,
            tenant=req.tenant,
            org=t_cfg["org_id"],
            sub=req.sub,
            role=req.role,
            agent=req.agent,
            agent_owner=agent_cfg.get("owner", "ibrv"),
            act=[req.sub, req.agent],
            intent=req.intent,
            env=req.env,
            scopes=req.scopes or agent_cfg.get("allowed_scopes", []),
            limits=agent_cfg.get("limits", {}),
            cnf=agent_cfg.get("client_cert_thumbprint", ""),
        )
        return {"token": token, "claims": principal.model_dump()}

    # --- Ibrv Brain ---
    @app.get("/api/brain/knowledge")
    def search_knowledge(q: str = "", role: str = "product_manager") -> dict[str, Any]:
        audiences = c.policy.allowed_knowledge_audiences(role)
        docs = c.knowledge.search(q, allowed_audiences=audiences, top_k=12) if q else c.knowledge.list_catalog(allowed_audiences=audiences)
        return {"role": role, "allowed_audiences": audiences, "count": len(docs), "documents": [d.model_dump() for d in docs]}

    @app.post("/api/brain/knowledge/sync")
    async def sync_knowledge(base_url: str | None = None) -> dict[str, Any]:
        return await c.knowledge.sync_from_portal(base_url=base_url)

    @app.get("/api/brain/capability-graph")
    def get_capability_graph(intent: str = "launch-revolving-credit") -> dict[str, Any]:
        return resolve_capability_path(intent).model_dump()

    @app.get("/api/brain/context/{tenant_id}")
    def get_context(tenant_id: str) -> dict[str, Any]:
        try:
            return c.context.get_context(tenant_id)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/api/brain/analytics")
    def run_analytics(req: AnalyticsQueryRequest) -> dict[str, Any]:
        return c.context.run_olap_analytics(req.tenant, req.question)

    # --- Pillar 1: Configure ---
    @app.post("/api/configure/plan")
    async def configure_plan(req: ConfigureDraftRequest) -> dict[str, Any]:
        principal = _build_principal(
            tenant=req.tenant, sub=req.sub, role=req.role, agent="ops-copilot", env="sandbox", intent=req.prompt
        )
        return await c.configure.draft_plan(
            principal=principal, journey_id=req.journey_id, prompt=req.prompt, overrides=req.overrides
        )

    @app.post("/api/configure/sandbox")
    async def configure_sandbox(req: ConfigureExecuteRequest) -> dict[str, Any]:
        principal = _build_principal(
            tenant=req.tenant,
            sub=req.sub,
            role=req.role,
            agent="ops-copilot",
            env="sandbox",
            intent=f"sandbox apply {req.manifest.get('name', '')}",
        )
        run = await c.configure.apply_to_sandbox(principal=principal, manifest=req.manifest)
        return run.model_dump()

    @app.post("/api/configure/promote")
    async def configure_promote(req: ConfigureExecuteRequest) -> dict[str, Any]:
        principal = _build_principal(
            tenant=req.tenant,
            sub=req.sub,
            role=req.role,
            agent="ops-copilot",
            env="production",
            intent=f"promote {req.manifest.get('name', '')} to production",
        )
        run = await c.configure.promote_to_production(principal=principal, manifest=req.manifest)
        return run.model_dump()

    # --- Pillar 2: Resolve (Read-Only) ---
    @app.post("/api/resolve/run")
    async def resolve_run(req: ResolveRunRequest) -> dict[str, Any]:
        principal = _build_principal(
            tenant=req.tenant,
            sub=req.sub,
            role=req.role,
            agent="reconcile-investigator",
            env="production",
            intent="accounting-event completeness reconciliation",
        )
        run = await c.reconcile.run_reconciliation(principal=principal)
        return run.model_dump()

    # --- Pillar 3: Connect (BYO-AI) ---
    @app.post("/api/connect/virtual-card")
    async def connect_virtual_card(req: ConnectCardRequest) -> dict[str, Any]:
        principal = _build_principal(
            tenant=req.tenant,
            sub=req.sub,
            role=req.role,
            agent=req.agent,
            env=req.env,
            intent=req.intent,
        )
        return await c.connect.issue_single_use_card(
            principal=principal,
            account_id=req.account_id,
            amount=req.amount,
            category=req.category,
            valid_days=req.valid_days,
        )

    # --- Optional Phase 1 Preview: Migrate ---
    @app.get("/api/migrate/preview/{tenant_id}")
    def migrate_preview(tenant_id: str) -> dict[str, Any]:
        return c.migrate.preview(tenant_id)

    # --- Approvals Inbox (Maker-Checker & R3 Escalations) ---
    @app.get("/api/approvals")
    def list_approvals(tenant: str = "bank-123", status: str | None = None) -> list[dict[str, Any]]:
        return [a.model_dump() for a in c.approvals.list_for_tenant(tenant, status=status)]

    @app.post("/api/approvals/{approval_id}/decide")
    async def decide_approval(approval_id: str, req: ApprovalDecisionRequest) -> dict[str, Any]:
        t_cfg = c.policy.get_tenant(req.tenant)
        if not t_cfg:
            raise HTTPException(status_code=404, detail=f"Unknown tenant '{req.tenant}'")
        role_cfg = t_cfg.get("roles", {}).get(req.approver_role)
        if not role_cfg:
            raise HTTPException(status_code=403, detail=f"Unknown approver role '{req.approver_role}'")

        try:
            apr = c.approvals.decide(
                approval_id=approval_id,
                tenant_id=req.tenant,
                approver_id=req.approver_id,
                approver_role=req.approver_role,
                allowed_risk_classes=role_cfg.get("can_approve_risk", []),
                approve=req.approve,
                note=req.note,
            )
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        resumed_wf: dict[str, Any] | None = None
        if apr.status == "APPROVED":
            wf = c.workflows.get(apr.workflow_id, req.tenant)
            if wf:
                if wf.journey_id == "issue-single-use-card":
                    done = await c.connect.resume_card_issue(workflow_id=wf.workflow_id, tenant_id=req.tenant)
                else:
                    done = await c.configure.resume_production_promotion(workflow_id=wf.workflow_id, tenant_id=req.tenant)
                resumed_wf = done.model_dump()
        else:
            wf = c.workflows.get(apr.workflow_id, req.tenant)
            if wf:
                wf.status = "REJECTED"
                c.workflows.save(wf)
                c.audit.append(
                    tenant_id=req.tenant,
                    workflow_id=wf.workflow_id,
                    actor_sub=req.approver_id,
                    actor_role=req.approver_role,
                    agent_id=wf.agent_id,
                    act_chain=wf.act_chain,
                    event_type=f"{wf.journey_id}:REJECTED",
                    risk_class=wf.risk_class,
                    outcome="DENY",
                    payload={"approval_id": apr.approval_id, "note": req.note},
                )
        return {"approval": apr.model_dump(), "workflow": resumed_wf}

    # --- Governance, Limits & Metering ---
    @app.put("/api/governance/agent-limits")
    def update_limits(req: UpdateAgentLimitsRequest) -> dict[str, Any]:
        try:
            updated = c.policy.update_agent_limits(req.tenant, req.agent_id, req.limits)
            return {"tenant": req.tenant, "agent_id": req.agent_id, "agent": updated}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/governance/usage/{tenant_id}")
    def get_usage(tenant_id: str) -> dict[str, Any]:
        t_cfg = c.policy.get_tenant(tenant_id)
        if not t_cfg:
            raise HTTPException(status_code=404, detail=f"Unknown tenant '{tenant_id}'")
        return {
            "usage": c.limits.snapshot(tenant_id).model_dump(),
            "budgets": t_cfg.get("budgets", {}),
            "registered_agents": t_cfg.get("registered_agents", {}),
        }

    # --- Audit & Evidence Ledger + Workflows ---
    @app.get("/api/audit")
    def list_audit(tenant: str = "bank-123", workflow_id: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
        return [r.model_dump() for r in c.audit.list_entries(tenant, workflow_id=workflow_id, limit=limit)]

    @app.get("/api/audit/verify/{tenant_id}")
    def verify_audit(tenant_id: str) -> dict[str, Any]:
        return c.audit.verify_chain(tenant_id)

    @app.get("/api/workflows")
    def list_workflows(tenant: str = "bank-123", limit: int = 30) -> list[dict[str, Any]]:
        return [w.model_dump() for w in c.workflows.list_for_tenant(tenant, limit=limit)]

    # Serve compiled Control Center UI if present (enables single-process local launch on :8000)
    dist_dir = settings.root_dir / "frontend" / "dist"
    if dist_dir.exists():
        app.mount("/", StaticFiles(directory=str(dist_dir), html=True), name="frontend")

    return app


app = create_app()
