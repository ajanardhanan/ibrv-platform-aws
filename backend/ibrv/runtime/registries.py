from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class ToolDefinition(BaseModel):
    tool_id: str
    name: str
    description: str
    action: str
    method: str
    endpoint: str
    risk_class: str  # R0 | R1 | R2 | R3
    required_feature: str | None = None
    required_product: str | None = None
    parameters: dict[str, Any] = Field(default_factory=dict)


class JourneyPackage(BaseModel):
    journey_id: str
    version: str
    pillar: str  # Launch | Resolve | Connect | Migrate
    owner: str
    title: str
    description: str
    risk_class: str
    required_feature: str
    eval_status: str = "PASSED"
    eval_score: float = 0.98
    default_params: dict[str, Any] = Field(default_factory=dict)


TOOL_CATALOG: dict[str, ToolDefinition] = {
    "list_programs": ToolDefinition(
        tool_id="list_programs",
        name="List MSIV Programs",
        description="Read configured banking and card programs for the current tenant.",
        action="context.read",
        method="GET",
        endpoint="/programs/v1/programs",
        risk_class="R0",
        required_feature="configure",
        parameters={"env": "sandbox | production"},
    ),
    "apply_program_sandbox": ToolDefinition(
        tool_id="apply_program_sandbox",
        name="Apply Program Manifest to Sandbox",
        description="Apply a validated configuration manifest to the tenant's sandbox environment and run synthetic tests.",
        action="configure.sandbox.apply",
        method="POST",
        endpoint="/programs/v1/programs",
        risk_class="R1",
        required_feature="configure",
        required_product="revolving_credit",
        parameters={"name": "string", "program": "object", "fees": "object", "installments": "object"},
    ),
    "promote_program_production": ToolDefinition(
        tool_id="promote_program_production",
        name="Promote Program Manifest to Production",
        description="Promote a sandbox-tested configuration manifest to production with maker-checker approval.",
        action="configure.production.promote",
        method="POST",
        endpoint="/programs/v1/programs",
        risk_class="R2",
        required_feature="configure",
        required_product="revolving_credit",
        parameters={"name": "string", "manifest": "object"},
    ),
    "reconcile_accounting_completeness": ToolDefinition(
        tool_id="reconcile_accounting_completeness",
        name="Run Accounting-Event Completeness Reconciliation",
        description="Run deterministic expectation rules over the tenant OLAP lakehouse snapshot (read-only).",
        action="resolve.read",
        method="GET",
        endpoint="/accounting/v1/event-types",
        risk_class="R0",
        required_feature="resolve_readonly",
        required_product="accounting",
        parameters={"rule_set": "accounting-event-completeness"},
    ),
    "issue_single_use_card": ToolDefinition(
        tool_id="issue_single_use_card",
        name="Issue Single-Use Virtual Card",
        description="Create a single-use virtual card with amount, category, and expiry controls. Card PAN/CVV stays strictly inside the PCI zone.",
        action="cards.virtual.create",
        method="POST",
        endpoint="/wallet/v2/cards",
        risk_class="R3",
        required_feature="connect_mcp",
        required_product="virtual_cards",
        parameters={
            "account_id": "string",
            "amount": "number (USD)",
            "category": "string (e.g. travel)",
            "valid_days": "integer",
        },
    ),
    "list_virtual_cards": ToolDefinition(
        tool_id="list_virtual_cards",
        name="List Issued Cards (Masked Metadata)",
        description="List cards issued for the tenant (card_id, last4, status only — never PAN/CVV).",
        action="cards.read",
        method="GET",
        endpoint="/wallet/v1/customers/{customerId}/accounts/{accountId}/cards",
        risk_class="R0",
        required_feature="connect_mcp",
        required_product="virtual_cards",
        parameters={"env": "sandbox | production"},
    ),
    "query_olap_analytics": ToolDefinition(
        tool_id="query_olap_analytics",
        name="Run BrAIn OLAP Analytics",
        description="Run tenant-filtered SQL analytics over MSIV lakehouse snapshots (never OLTP).",
        action="analytics.read",
        method="POST",
        endpoint="/analytics/v1/query",
        risk_class="R0",
        required_feature="analytics_olap",
        parameters={"question": "string"},
    ),
}

JOURNEY_REGISTRY: dict[str, JourneyPackage] = {
    "launch-revolving-credit": JourneyPackage(
        journey_id="launch-revolving-credit",
        version="v1.3",
        pillar="Launch",
        owner="Credit Product Squad",
        title="Launch a Revolving Credit Product",
        description="Guided journey from business intent to sandbox-tested revolving credit program, then maker-checker promotion to production.",
        risk_class="R2",
        required_feature="configure",
        default_params={
            "name": "Revolving Credit Visa Classic",
            "type": "revolving_credit",
            "network": "visa",
            "shared_limit": {"mode": "corporate", "amount": 50000},
            "fees": {"annual": 0, "late_payment": {"percent": 2.0}},
            "installments": {"max": 12, "interest": {"monthly_percent": 1.99}},
            "tokenization": "enabled",
            "accounting": {"event_set": "default"},
            "tests": ["purchase", "installment", "statement", "payment"],
        },
    ),
    "onboard-corporate-program": JourneyPackage(
        journey_id="onboard-corporate-program",
        version="v1.1",
        pillar="Launch",
        owner="Commercial Cards Squad",
        title="Onboard Corporate Shared-Limit Program",
        description="Configure parent-child corporate card hierarchy with centralizer shared limit, tokenization, and flex controls.",
        risk_class="R2",
        required_feature="configure",
        default_params={
            "name": "Corporate Travel & Expense Visa",
            "type": "corporate_credit",
            "network": "visa",
            "shared_limit": {"mode": "corporate", "amount": 150000},
            "fees": {"annual": 75, "late_payment": {"percent": 1.5}},
            "installments": {"max": 6, "interest": {"monthly_percent": 1.49}},
            "tokenization": "enabled",
            "accounting": {"event_set": "corporate_v2"},
            "tests": ["purchase", "statement", "payment"],
        },
    ),
    "configure-fees-installments": JourneyPackage(
        journey_id="configure-fees-installments",
        version="v1.0",
        pillar="Launch",
        owner="Pricing & Billing Squad",
        title="Configure Fees & Installment Schedule",
        description="Update annual fees, late payment penalties, and installment interest tiers safely via sandbox simulation.",
        risk_class="R2",
        required_feature="configure",
        default_params={
            "name": "Promo 0% 6-Month Installment Plan",
            "type": "revolving_credit",
            "network": "visa",
            "shared_limit": {"mode": "individual", "amount": 15000},
            "fees": {"annual": 0, "late_payment": {"percent": 2.0}},
            "installments": {"max": 6, "interest": {"monthly_percent": 0.0}},
            "tokenization": "enabled",
            "accounting": {"event_set": "default"},
            "tests": ["purchase", "installment", "statement"],
        },
    ),
    "reconcile-accounting-completeness": JourneyPackage(
        journey_id="reconcile-accounting-completeness",
        version="v1.0",
        pillar="Resolve",
        owner="Ledger & Accounting Squad",
        title="Accounting-Event Completeness (Read-Only)",
        description="Deterministic rules detect missing accounting entries; the investigator agent groups exceptions and explains root cause with evidence.",
        risk_class="R0",
        required_feature="resolve_readonly",
        default_params={"rule_set": "accounting-event-completeness"},
    ),
    "issue-single-use-card": JourneyPackage(
        journey_id="issue-single-use-card",
        version="v1.2",
        pillar="Connect",
        owner="Card Issuing & Connect Squad",
        title="Issue Single-Use Virtual Card (BYO-AI)",
        description="Curated Connect MCP journey enabling a bank agent to issue a capped single-use virtual card with PCI isolation and act-chain provenance.",
        risk_class="R3",
        required_feature="connect_mcp",
        default_params={"account_id": "acc-123-101", "amount": 500.0, "category": "travel", "valid_days": 7},
    ),
}
