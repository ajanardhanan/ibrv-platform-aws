"""
Ibrv Edge — MCP Server (Model Context Protocol).
Exposes curated MSIV banking journeys to Claude, ChatGPT, Gemini, IDEs, and Bank/Partner AI Agents.
Every call flows through the exact same Ibrv Identity, 4-Layer Policy, Safe Executor, PCI Isolation, and Audit Ledger.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

# Ensure backend package is importable when launched standalone
BACKEND_DIR = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from mcp.server.mcpserver import MCPServer

from ibrv.app_state import get_container
from ibrv.runtime.registries import JOURNEY_REGISTRY, TOOL_CATALOG

mcp = MCPServer(
    "ibrv-msiv-edge",
    instructions=(
        "Ibrv MCP Server for the MSIV Deterministic Banking Core. "
        "All tool calls enforce person + agent + tenant identity, 4-layer Cedar policy, "
        "maker-checker approvals for R2/R3 changes, and strict PCI isolation."
    ),
)


def _issue_mcp_principal(tenant: str, sub: str, role: str, agent: str, env: str, intent: str):
    c = get_container()
    t_cfg = c.policy.get_tenant(tenant)
    if not t_cfg:
        raise ValueError(f"Unknown tenant '{tenant}'")
    agent_cfg = t_cfg.get("registered_agents", {}).get(agent, {})
    _, principal = c.identity.issue_token(
        aud="ibrv-edge",
        tenant=tenant,
        org=t_cfg["org_id"],
        sub=sub,
        role=role,
        agent=agent,
        agent_owner=agent_cfg.get("owner", "ibrv"),
        act=["mcp-client", agent],
        intent=intent,
        env=env,
        scopes=agent_cfg.get("allowed_scopes", []),
        limits=agent_cfg.get("limits", {}),
        cnf=agent_cfg.get("client_cert_thumbprint", ""),
    )
    return c, principal


@mcp.tool()
def discover_journeys() -> str:
    """Discover curated Ibrv journeys and registered MSIV tools with their risk classes (R0-R3)."""
    payload = {
        "journeys": [j.model_dump() for j in JOURNEY_REGISTRY.values()],
        "tools": [t.model_dump() for t in TOOL_CATALOG.values()],
    }
    return json.dumps(payload, indent=2)


@mcp.tool()
def search_msiv_knowledge(query: str, role: str = "developer") -> str:
    """Search MSIV API docs and guides filtered strictly by the caller's audience access level."""
    c = get_container()
    audiences = c.policy.allowed_knowledge_audiences(role)
    docs = c.knowledge.search(query, allowed_audiences=audiences, top_k=6)
    return json.dumps(
        {"allowed_audiences": audiences, "results": [d.model_dump() for d in docs]},
        indent=2,
    )


@mcp.tool()
async def issue_single_use_card(
    account_id: str,
    amount: float,
    category: str = "travel",
    valid_days: int = 7,
    tenant: str = "bank-123",
    sub: str = "user-8812",
    role: str = "branch_manager",
    agent: str = "travel-assistant",
    env: str = "production",
) -> str:
    """
    Issue a capped single-use virtual card through MSIV's isolated PCI Zone.
    Within bank caps (<= $500, <= 20/day), executes immediately and returns card_id + status (never PAN/CVV).
    Above bank cap, routes to Control Center Approvals Inbox.
    """
    c, principal = _issue_mcp_principal(
        tenant=tenant,
        sub=sub,
        role=role,
        agent=agent,
        env=env,
        intent=f"single-use ${amount:.0f} virtual card for {category}",
    )
    res = await c.connect.issue_single_use_card(
        principal=principal,
        account_id=account_id,
        amount=amount,
        category=category,
        valid_days=valid_days,
    )
    return json.dumps(res, indent=2)


@mcp.tool()
async def preview_revolving_credit_plan(
    prompt: str = "Launch a revolving credit product",
    tenant: str = "bank-123",
    sub: str = "pm-alice",
    role: str = "product_manager",
) -> str:
    """Draft a typed YAML configuration plan for launching a revolving credit product on MSIV."""
    c, principal = _issue_mcp_principal(
        tenant=tenant,
        sub=sub,
        role=role,
        agent="ops-copilot",
        env="sandbox",
        intent=prompt,
    )
    draft = await c.configure.draft_plan(
        principal=principal, journey_id="launch-revolving-credit", prompt=prompt
    )
    return json.dumps(draft, indent=2)


@mcp.tool()
async def run_accounting_reconciliation(
    tenant: str = "bank-123",
    sub: str = "ops-marcus",
    role: str = "operations_analyst",
) -> str:
    """Run read-only accounting-event completeness reconciliation rules over the tenant OLAP lakehouse."""
    c, principal = _issue_mcp_principal(
        tenant=tenant,
        sub=sub,
        role=role,
        agent="reconcile-investigator",
        env="production",
        intent="accounting-event completeness reconciliation",
    )
    run = await c.reconcile.run_reconciliation(principal=principal)
    return json.dumps(run.model_dump(), indent=2)


if __name__ == "__main__":
    mcp.run()
