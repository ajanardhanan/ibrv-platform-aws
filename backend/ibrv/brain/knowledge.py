from __future__ import annotations

import re
from typing import Any

import httpx
from pydantic import BaseModel, Field

from ibrv.settings import settings


class KnowledgeDocument(BaseModel):
    doc_id: str
    title: str
    category: str
    audience: str  # "External/Tenants" | "Internal Sales/Teammates" | "Internal Developer"
    method: str | None = None
    endpoint: str | None = None
    risk_class: str = "R0"
    summary: str
    tags: list[str] = Field(default_factory=list)
    source_url: str = ""


# Curated baseline seed mirroring the MSIV Developer Portal (9 Guides + 65+ API domains)
SEED_KNOWLEDGE_DOCS: list[KnowledgeDocument] = [
    KnowledgeDocument(
        doc_id="msiv-auth-01",
        title="Platform Authentication — Passport OAuth2 Token",
        category="Platform authentication",
        audience="External/Tenants",
        method="POST",
        endpoint="/passport/v2/oauth/token",
        risk_class="R0",
        summary="Authenticate with server_key and server_secret (or OAuth2 client_credentials) to obtain a short-lived Bearer JWT. Optional account_id restricts scope to a single account.",
        tags=["auth", "oauth", "passport", "jwt", "token"],
    ),
    KnowledgeDocument(
        doc_id="msiv-prg-01",
        title="Create Program (Sync / Template)",
        category="Platform setup - Programs",
        audience="External/Tenants",
        method="POST",
        endpoint="/programs/v1/programs",
        risk_class="R2",
        summary="Create a new banking or card program (CREDIT, DEBIT, PREPAID, CURRENT ACCOUNTS) from a template with network, shared limit, fees, and billing parameters.",
        tags=["program", "revolving", "credit", "configure", "launch"],
    ),
    KnowledgeDocument(
        doc_id="msiv-prg-02",
        title="List Programs",
        category="Platform setup - Programs",
        audience="External/Tenants",
        method="GET",
        endpoint="/programs/v1/programs",
        risk_class="R0",
        summary="List all programs configured for the organization parsed from the bearer token, filterable by program type.",
        tags=["program", "list", "read"],
    ),
    KnowledgeDocument(
        doc_id="msiv-fees-01",
        title="Configure Program Rates & Fees",
        category="Platform setup - Rates and fees",
        audience="External/Tenants",
        method="POST",
        endpoint="/programs/v1/programs/{programId}/rates-fees",
        risk_class="R2",
        summary="Attach annual fee, late payment penalty percentage, and interest schedules to a revolving credit or lending program.",
        tags=["fees", "rates", "interest", "revolving", "credit"],
    ),
    KnowledgeDocument(
        doc_id="msiv-rev-01",
        title="Revolving Credit Configurations & Installment Management",
        category="Revolving credit - Configurations",
        audience="External/Tenants",
        method="PUT",
        endpoint="/revolving-credit/v1/programs/{programId}/configurations",
        risk_class="R2",
        summary="Configure revolving credit cycle calendar, max installments (e.g., 12), monthly interest rate, statement refinancing, and delinquency rules.",
        tags=["revolving", "installments", "statements", "credit", "calendar"],
    ),
    KnowledgeDocument(
        doc_id="msiv-card-01",
        title="Create Virtual or Physical Card",
        category="Card issuing - Cards",
        audience="External/Tenants",
        method="POST",
        endpoint="/wallet/v2/cards",
        risk_class="R3",
        summary="Issue a physical or single-use virtual card linked to an account. Sensitive PCI details (PAN/CVV) are generated asynchronously inside the PCI zone and never returned over standard APIs.",
        tags=["card", "virtual", "single-use", "issuing", "pci", "wallet"],
    ),
    KnowledgeDocument(
        doc_id="msiv-card-02",
        title="List Customer Account Cards",
        category="Card issuing - Cards",
        audience="External/Tenants",
        method="GET",
        endpoint="/wallet/v1/customers/{customerId}/accounts/{accountId}/cards",
        risk_class="R0",
        summary="Retrieve masked card metadata and lifecycle statuses for a given customer account.",
        tags=["card", "list", "wallet", "read"],
    ),
    KnowledgeDocument(
        doc_id="msiv-tok-01",
        title="Card Issuing — Digital Wallet Tokenization",
        category="Card issuing - Tokenization",
        audience="External/Tenants",
        method="POST",
        endpoint="/tokenization/v1/programs/{programId}/settings",
        risk_class="R2",
        summary="Enable Visa/network tokenization, Apple Pay / Google Pay provisioning, and card-on-file lifecycle updates.",
        tags=["tokenization", "visa", "wallet", "cards"],
    ),
    KnowledgeDocument(
        doc_id="msiv-acc-01",
        title="List Accounting Event Types & Scripts V2",
        category="Core platform - Accounting",
        audience="External/Tenants",
        method="GET",
        endpoint="/accounting/v1/event-types",
        risk_class="R0",
        summary="Retrieve accounting event types (INSTALLMENT_CREATED, PURCHASE_CLEARED, PAYMENT_POSTED, STATEMENT_CLOSED) and double-entry accounting scripts mapping events to debit/credit ledger accounts.",
        tags=["accounting", "events", "ledger", "reconciliation", "scripts"],
    ),
    KnowledgeDocument(
        doc_id="msiv-bal-01",
        title="Balances, Shared Limits & Flex Controls",
        category="Core platform - Balances and limits",
        audience="External/Tenants",
        method="PUT",
        endpoint="/balances/v1/programs/{programId}/limits",
        risk_class="R2",
        summary="Configure corporate shared limit hierarchies (parent-child centralizer accounts), velocity caps, and merchant category flex controls.",
        tags=["limits", "shared_limit", "corporate", "balances", "flex"],
    ),
    KnowledgeDocument(
        doc_id="msiv-mig-01",
        title="Portfolio Migrations API & Bulk Staging",
        category="Migrations",
        audience="External/Tenants",
        method="POST",
        endpoint="/migrations/v1/batches",
        risk_class="R2",
        summary="Ingest validated account, card, and transaction payloads in deterministic sequence with balance verification and cutover checkpoints.",
        tags=["migration", "legacy", "portfolio", "cutover"],
    ),
    KnowledgeDocument(
        doc_id="msiv-sales-01",
        title="MSIV Commercial Packaging & Tier Pricing Playbook",
        category="Internal Sales Enablement",
        audience="Internal Sales/Teammates",
        summary="Internal pricing tiers, enterprise SLA negotiation guidelines, and target segment positioning for MSIV Ibrv.",
        tags=["pricing", "sales", "commercial", "internal"],
    ),
    KnowledgeDocument(
        doc_id="msiv-dev-01",
        title="Zordon Service Graph — credit-cycle-job Release 3.4.1 Internals",
        category="Internal Engineering Runbooks",
        audience="Internal Developer",
        summary="Internal runbook & code path: credit-cycle-job release-3.4.1 batch cursor bug skips accounting emit when split-cycle flag is active. Remediation requires ops replay script.",
        tags=["zordon", "internal", "credit-cycle-job", "release-3.4.1", "runbook", "reconcile"],
    ),
]


class KnowledgeService:
    """
    Ibrv Brain Knowledge Service (MSIV-wide, versioned, audience-partitioned).
    Enforces Section 3.1 Pre-requisites: separates External/Tenants, Internal Sales, and Internal Developer knowledge.
    Supports optional live ingestion from MSIV_DOCS_BASE_URL/llms.txt.
    """

    def __init__(self) -> None:
        self._docs: dict[str, KnowledgeDocument] = {d.doc_id: d for d in SEED_KNOWLEDGE_DOCS}
        self.version: str = "2026.12-msiv-seed"

    async def sync_from_portal(self, base_url: str | None = None, max_categories: int = 8) -> dict[str, Any]:
        """Optional live sync from a developer portal llms.txt index."""
        url = (base_url or settings.msiv_docs_base_url).rstrip("/") + "/llms.txt"
        added = 0
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.get(url)
                resp.raise_for_status()
                links = re.findall(r"-\s+\[([^\]]+)\]\((https?://[^\)]+)\)", resp.text)
                for title, link in links[:max_categories]:
                    doc_id = f"portal-{re.sub(r'[^a-z0-9]+', '-', title.lower()).strip('-')}"
                    if doc_id not in self._docs:
                        self._docs[doc_id] = KnowledgeDocument(
                            doc_id=doc_id,
                            title=title,
                            category="MSIV Developer Portal Index",
                            audience="External/Tenants",
                            summary=f"Indexed portal section from {url}: {title}",
                            tags=[w.lower() for w in re.findall(r"[A-Za-z0-9]+", title)],
                            source_url=link,
                        )
                        added += 1
            return {"synced": True, "source": url, "added": added, "total_docs": len(self._docs)}
        except Exception as exc:
            return {"synced": False, "source": url, "error": str(exc), "total_docs": len(self._docs)}

    def search(self, query: str, *, allowed_audiences: list[str], top_k: int = 6) -> list[KnowledgeDocument]:
        terms = [t.lower() for t in re.findall(r"[a-zA-Z0-9_.-]+", query) if len(t) > 1]
        scored: list[tuple[int, KnowledgeDocument]] = []
        for doc in self._docs.values():
            if doc.audience not in allowed_audiences:
                continue
            haystack = f"{doc.title} {doc.category} {doc.endpoint or ''} {doc.summary} {' '.join(doc.tags)}".lower()
            score = sum(3 if t in doc.tags else 1 for t in terms if t in haystack) if terms else 1
            if score > 0:
                scored.append((score, doc))
        scored.sort(key=lambda x: x[0], reverse=True)
        return [d for _, d in scored[:top_k]]

    def list_catalog(self, *, allowed_audiences: list[str]) -> list[KnowledgeDocument]:
        return [d for d in self._docs.values() if d.audience in allowed_audiences]
