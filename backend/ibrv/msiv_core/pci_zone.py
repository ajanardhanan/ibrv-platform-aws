from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any


class PciZoneVault:
    """
    Isolated PCI Zone simulator.
    Generates and holds PAN and CVV strictly inside the PCI boundary.
    Ibrv NEVER receives card numbers or CVVs — only card_id, last4, and status.
    """

    def __init__(self) -> None:
        self._vault: dict[str, dict[str, Any]] = {}

    def issue_virtual_card(
        self,
        *,
        tenant_id: str,
        account_id: str,
        spend_limit: float,
        category: str,
        valid_days: int,
        brand: str = "SIVV",
    ) -> dict[str, Any]:
        card_id = f"crd_{uuid.uuid4().hex[:12]}"
        # Generate synthetic PAN & CVV strictly inside PCI zone
        digits = "4111" + "".join(str(secrets.randbelow(10)) for _ in range(12))
        cvv = f"{secrets.randbelow(900) + 100}"
        now = datetime.now(timezone.utc)
        expires_at = (now + timedelta(days=valid_days)).isoformat()

        # Store sensitive PAN/CVV only in PCI vault
        self._vault[card_id] = {
            "card_id": card_id,
            "tenant_id": tenant_id,
            "account_id": account_id,
            "pan": digits,
            "cvv": cvv,
            "expires_at": expires_at,
        }

        # Return PCI-safe metadata ONLY to Ibrv
        pci_channel_token = f"pci_tok_{hashlib.sha256(card_id.encode()).hexdigest()[:16]}"
        return {
            "card_id": card_id,
            "account_id": account_id,
            "type": "VIRTUAL_SINGLE_USE",
            "brand": brand,
            "last4": digits[-4:],
            "status": "ACTIVE",
            "spend_limit": spend_limit,
            "category": category,
            "valid_days": valid_days,
            "expires_at": expires_at,
            "pci_delivery_channel": "cardholder_pci_channel_only",
            "pci_channel_token": pci_channel_token,
        }
