from __future__ import annotations

from typing import Any


class MigrationPreviewEngine:
    """
    Optional Phase 1 Migrate preview (Section 8.4 & 11.5):
    Ingest -> Profile -> Propose legacy-to-MSIV mappings with confidence -> Human decision queue.
    """

    SAMPLE_PORTFOLIO = {
        "portfolio_name": "Legacy Core Retail Cards Q4",
        "accounts_count": 1_200_000,
        "cards_count": 1_600_000,
        "legacy_products_count": 38,
        "mappings": [
            {
                "legacy_code": "LEG-REV-CLASSIC",
                "legacy_name": "Classic Revolving Visa",
                "proposed_msiv_program": "CREDIT / revolving_credit (visa)",
                "confidence": 0.96,
                "status": "AUTO_MAPPED",
                "evidence": "Matches 30-day cycle, 12x installments, standard late fee schema.",
            },
            {
                "legacy_code": "LEG-CORP-SHARED",
                "legacy_name": "Corporate Fleet Centralizer",
                "proposed_msiv_program": "CREDIT / corporate_credit (shared_limit)",
                "confidence": 0.91,
                "status": "AUTO_MAPPED",
                "evidence": "Parent-child hierarchy maps to MSIV Balances & Limits centralizer.",
            },
            {
                "legacy_code": "LEG-HYBRID-OVERDRAFT",
                "legacy_name": "Hybrid Overdraft + Split Pay",
                "proposed_msiv_program": "CURRENT ACCOUNTS + Overdraft + Installments",
                "confidence": 0.64,
                "status": "NEEDS_DECISION",
                "evidence": "Custom legacy grace-period interest formula requires bank product sign-off.",
            },
        ],
    }

    def preview(self, tenant_id: str) -> dict[str, Any]:
        return {"tenant_id": tenant_id, "phase": "Phase 1 Mapping Preview (dry-run only)", **self.SAMPLE_PORTFOLIO}
