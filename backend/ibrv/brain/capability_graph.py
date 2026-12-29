from __future__ import annotations

from pydantic import BaseModel


class CapabilityPath(BaseModel):
    journey_id: str
    intent: str
    products: list[str]
    features: list[str]
    configuration: list[str]
    apis: list[str]
    events: list[str]
    accounting: list[str]


CAPABILITY_GRAPH: dict[str, CapabilityPath] = {
    "launch-revolving-credit": CapabilityPath(
        journey_id="launch-revolving-credit",
        intent="launch a revolving credit product",
        products=["Credit program", "Cards"],
        features=["Shared limit", "Fees", "Installments", "Tokenization"],
        configuration=[
            "program.type=revolving_credit",
            "program.network=visa",
            "shared_limit.{mode,amount}",
            "fees.{annual,late_payment.percent}",
            "installments.{max,interest.monthly_percent}",
            "tokenization=enabled",
            "accounting.event_set=default",
        ],
        apis=[
            "POST /programs/v1/programs",
            "PUT /balances/v1/programs/{programId}/limits",
            "POST /programs/v1/programs/{programId}/rates-fees",
            "PUT /revolving-credit/v1/programs/{programId}/configurations",
            "POST /tokenization/v1/programs/{programId}/settings",
        ],
        events=[
            "PROGRAM_CREATED",
            "PURCHASE_AUTHORIZED",
            "INSTALLMENT_CREATED",
            "STATEMENT_CLOSED",
            "PAYMENT_POSTED",
        ],
        accounting=[
            "CARDHOLDER_RECEIVABLE_DR / SETTLEMENT_CLEARING_CR",
            "INSTALLMENT_PRINCIPAL_DR / INSTALLMENT_RECEIVABLE_CR",
            "INTEREST_ACCRUAL_DR / INTEREST_INCOME_CR",
            "CASH_SETTLEMENT_DR / CARDHOLDER_RECEIVABLE_CR",
        ],
    ),
    "issue-single-use-card": CapabilityPath(
        journey_id="issue-single-use-card",
        intent="issue a single-use virtual card",
        products=["Virtual cards", "Accounts"],
        features=["Single-use spend cap", "Merchant category control", "Auto-expiry", "PCI isolation"],
        configuration=["amount", "category", "valid_days", "account_id"],
        apis=["POST /wallet/v2/cards", "GET /wallet/v1/customers/{customerId}/accounts/{accountId}/cards"],
        events=["CARD_CREATED", "CARD_AUTHORIZED", "CARD_EXPIRED"],
        accounting=["CARDHOLDER_RECEIVABLE_DR / SETTLEMENT_CLEARING_CR"],
    ),
    "configure-fees-installments": CapabilityPath(
        journey_id="configure-fees-installments",
        intent="configure fees and installment schedule",
        products=["Credit program"],
        features=["Annual fee", "Late payment fee", "Installment tiers", "Interest accrual"],
        configuration=["fees.annual", "fees.late_payment.percent", "installments.max", "installments.interest.monthly_percent"],
        apis=[
            "POST /programs/v1/programs/{programId}/rates-fees",
            "PUT /revolving-credit/v1/programs/{programId}/configurations",
        ],
        events=["PROGRAM_CONFIG_UPDATED", "INSTALLMENT_CREATED"],
        accounting=["FEE_INCOME_CR / CARDHOLDER_RECEIVABLE_DR", "INTEREST_ACCRUAL_DR / INTEREST_INCOME_CR"],
    ),
    "onboard-corporate-program": CapabilityPath(
        journey_id="onboard-corporate-program",
        intent="onboard a corporate shared-limit card program",
        products=["Corporate cards", "Accounts"],
        features=["Parent-child centralizer hierarchy", "Shared limit", "Flex controls", "Tokenization"],
        configuration=["shared_limit.mode=corporate", "shared_limit.amount", "flex_controls.mcc_allowlist"],
        apis=[
            "POST /programs/v1/programs",
            "PUT /balances/v1/programs/{programId}/limits",
            "POST /tokenization/v1/programs/{programId}/settings",
        ],
        events=["PROGRAM_CREATED", "LIMIT_ALLOCATED", "CARD_CREATED"],
        accounting=["CORPORATE_RECEIVABLE_DR / SETTLEMENT_CLEARING_CR"],
    ),
    "reconcile-accounting-completeness": CapabilityPath(
        journey_id="reconcile-accounting-completeness",
        intent="reconcile accounting event completeness",
        products=["Accounting", "Ledger"],
        features=["Expectation rules", "Exception grouping", "Evidence attribution", "Read-only workbench"],
        configuration=["rule_set=accounting-event-completeness", "window_minutes"],
        apis=["GET /accounting/v1/event-types", "GET /timeline/v1/events"],
        events=["INSTALLMENT_CREATED", "PURCHASE_CLEARED", "PAYMENT_POSTED", "STATEMENT_CLOSED"],
        accounting=["All configured double-entry DR/CR pairs must post within window W"],
    ),
}


def resolve_capability_path(intent_or_journey: str) -> CapabilityPath:
    key = intent_or_journey.lower().strip()
    if key in CAPABILITY_GRAPH:
        return CAPABILITY_GRAPH[key]
    if "card" in key or "virtual" in key or "travel" in key:
        return CAPABILITY_GRAPH["issue-single-use-card"]
    if "reconcil" in key or "accounting" in key or "gap" in key or "exception" in key:
        return CAPABILITY_GRAPH["reconcile-accounting-completeness"]
    if "corporate" in key or "onboard" in key:
        return CAPABILITY_GRAPH["onboard-corporate-program"]
    if "fee" in key or "installment" in key:
        return CAPABILITY_GRAPH["configure-fees-installments"]
    return CAPABILITY_GRAPH["launch-revolving-credit"]
