from __future__ import annotations

import time
from typing import Any

import httpx

from ibrv.msiv_core.simulator import MsivCoreSimulator
from ibrv.settings import settings


class MsivCoreClient:
    """
    Unified MSIV Core Connector.
    Modes (`IBRV_MSIV_MODE`):
      - `simulator` (default): local deterministic MsivCoreSimulator + isolated PCI Zone.
      - `live`: authenticates via POST /passport/v2/oauth/token against MSIV Sandbox/Prod
        and executes live REST calls with idempotency keys (fails fast on upstream errors).
      - `live_with_fallback`: attempts live MSIV Sandbox call first and gracefully falls back
        to local simulator if the sandbox endpoint is unreachable.
    """

    def __init__(self, simulator: MsivCoreSimulator | None = None) -> None:
        self.simulator = simulator or MsivCoreSimulator()
        self._token_cache: dict[str, tuple[str, float, dict[str, Any]]] = {}
        self.last_status: dict[str, Any] = {"live_verified": False, "last_error": None}

    @property
    def has_live_credentials(self) -> bool:
        return bool(settings.msiv_server_key and settings.msiv_server_secret and settings.msiv_sandbox_base_url)

    @property
    def mode(self) -> str:
        requested = settings.msiv_mode.lower().strip()
        if requested in ("live", "live_with_fallback") and self.has_live_credentials:
            return requested
        return "simulator"

    def clear_token_cache(self) -> None:
        self._token_cache.clear()

    def status_summary(self) -> dict[str, Any]:
        return {
            "configured_mode": settings.msiv_mode,
            "active_mode": self.mode,
            "sandbox_base_url": settings.msiv_sandbox_base_url,
            "docs_base_url": settings.msiv_docs_base_url,
            "credentials_configured": self.has_live_credentials,
            "server_key_preview": (settings.msiv_server_key[:6] + "…") if settings.msiv_server_key else "",
            "cached_tokens": len(self._token_cache),
            "last_status": self.last_status,
        }

    async def _get_live_token(self, account_id: str | None = None, force_refresh: bool = False) -> tuple[str, dict[str, Any]]:
        cache_key = account_id or "__tenant__"
        now = time.time()
        if not force_refresh and cache_key in self._token_cache:
            tok, exp, meta = self._token_cache[cache_key]
            if now < exp - 30:
                return tok, meta

        if not self.has_live_credentials:
            raise RuntimeError("MSIV live credentials (IBRV_MSIV_SERVER_KEY & IBRV_MSIV_SERVER_SECRET) are not configured")

        payload: dict[str, Any] = {
            "server_key": settings.msiv_server_key,
            "server_secret": settings.msiv_server_secret,
        }
        if account_id:
            payload["account_id"] = account_id

        base = settings.msiv_sandbox_base_url.rstrip("/")
        candidate_urls = [
            f"{base}/passport/v2/s2s/access-token",
            f"{base}/passport/v2/oauth/token",
        ]
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = None
            url = candidate_urls[0]
            for candidate in candidate_urls:
                url = candidate
                resp = await client.post(url, json=payload)
                if resp.status_code != 404:
                    break
            assert resp is not None
            resp.raise_for_status()
            data = resp.json()
            token = data.get("token") or data.get("access_token")
            if not token:
                raise RuntimeError("Passport token response did not include 'token' or 'access_token'")
            ttl = int(data.get("expires_in", 3000))
            meta = {
                "tenant": data.get("tenant", ""),
                "roles": data.get("roles", []),
                "endpoint": url,
                "expires_in": ttl,
            }
            self._token_cache[cache_key] = (token, now + ttl, meta)
            return token, meta

    async def test_connection(self) -> dict[str, Any]:
        """Tests live MSIV Passport authentication + read-only Programs & Accounting Event Types probes."""
        t0 = time.perf_counter()
        if not self.has_live_credentials:
            return {
                "ok": False,
                "mode": self.mode,
                "sandbox_base_url": settings.msiv_sandbox_base_url,
                "latency_ms": round((time.perf_counter() - t0) * 1000, 2),
                "error": "MSIV Sandbox credentials not configured. Provide Sandbox Base URL, server_key, and server_secret.",
            }
        try:
            token, meta = await self._get_live_token(force_refresh=True)
            headers = {"Authorization": f"Bearer {token}"}
            base = settings.msiv_sandbox_base_url.rstrip("/")
            programs_count = None
            accounting_types_count = None
            async with httpx.AsyncClient(timeout=15.0) as client:
                r_prog = await client.get(f"{base}/programs/v1/programs", headers=headers)
                if r_prog.is_success:
                    body = r_prog.json()
                    items = body if isinstance(body, list) else body.get("items", [])
                    programs_count = len(items)
                r_acc = await client.get(f"{base}/accounting/v1/event-types", headers=headers)
                if r_acc.is_success:
                    body = r_acc.json()
                    items = body if isinstance(body, list) else body.get("items", [])
                    accounting_types_count = len(items)

            latency_ms = round((time.perf_counter() - t0) * 1000, 2)
            self.last_status = {"live_verified": True, "last_error": None, "latency_ms": latency_ms}
            return {
                "ok": True,
                "mode": self.mode,
                "sandbox_base_url": base,
                "passport_tenant": meta.get("tenant"),
                "passport_roles": meta.get("roles", []),
                "programs_discovered": programs_count,
                "accounting_event_types_discovered": accounting_types_count,
                "latency_ms": latency_ms,
            }
        except Exception as exc:
            latency_ms = round((time.perf_counter() - t0) * 1000, 2)
            self.last_status = {"live_verified": False, "last_error": str(exc)}
            return {
                "ok": False,
                "mode": self.mode,
                "sandbox_base_url": settings.msiv_sandbox_base_url,
                "latency_ms": latency_ms,
                "error": str(exc),
            }

    async def list_programs(self, tenant_id: str, env: str | None = None) -> list[dict[str, Any]]:
        if self.mode in ("live", "live_with_fallback"):
            try:
                token, _ = await self._get_live_token()
                async with httpx.AsyncClient(timeout=15.0) as client:
                    resp = await client.get(
                        f"{settings.msiv_sandbox_base_url.rstrip('/')}/programs/v1/programs",
                        headers={"Authorization": f"Bearer {token}"},
                    )
                    resp.raise_for_status()
                    body = resp.json()
                    return body if isinstance(body, list) else body.get("items", [])
            except Exception as exc:
                self.last_status = {"live_verified": False, "last_error": str(exc)}
                if self.mode == "live":
                    raise
        return self.simulator.list_programs(tenant_id, env=env)

    async def list_accounting_event_types(self) -> list[dict[str, Any]]:
        if self.mode in ("live", "live_with_fallback"):
            try:
                token, _ = await self._get_live_token()
                async with httpx.AsyncClient(timeout=15.0) as client:
                    resp = await client.get(
                        f"{settings.msiv_sandbox_base_url.rstrip('/')}/accounting/v1/event-types",
                        headers={"Authorization": f"Bearer {token}"},
                    )
                    resp.raise_for_status()
                    body = resp.json()
                    return body if isinstance(body, list) else body.get("items", [])
            except Exception as exc:
                self.last_status = {"live_verified": False, "last_error": str(exc)}
                if self.mode == "live":
                    raise
        return [
            {"code": "INSTALLMENT_CREATED", "source": "simulator"},
            {"code": "PURCHASE_CLEARED", "source": "simulator"},
            {"code": "PAYMENT_POSTED", "source": "simulator"},
            {"code": "STATEMENT_CLOSED", "source": "simulator"},
        ]

    async def create_program(
        self,
        *,
        tenant_id: str,
        env: str,
        name: str,
        program_type: str,
        network: str,
        config: dict[str, Any],
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        if self.mode in ("live", "live_with_fallback"):
            try:
                token, _ = await self._get_live_token()
                headers = {"Authorization": f"Bearer {token}"}
                if idempotency_key:
                    headers["x-idempotency-key"] = idempotency_key
                async with httpx.AsyncClient(timeout=20.0) as client:
                    resp = await client.post(
                        f"{settings.msiv_sandbox_base_url.rstrip('/')}/programs/v1/programs",
                        headers=headers,
                        json={"name": name, "type": program_type, "network": network, **config},
                    )
                    resp.raise_for_status()
                    data = resp.json()
                    data.setdefault("program_id", str(data.get("id", "msiv-live-prg")))
                    data["source"] = "msiv_live_sandbox"
                    return data
            except Exception as exc:
                self.last_status = {"live_verified": False, "last_error": str(exc)}
                if self.mode == "live":
                    raise
        return self.simulator.upsert_program(
            tenant_id=tenant_id,
            env=env,
            name=name,
            program_type=program_type,
            network=network,
            config=config,
            idempotency_key=idempotency_key,
        )

    async def create_virtual_card(
        self,
        *,
        tenant_id: str,
        env: str,
        account_id: str,
        spend_limit: float,
        category: str,
        valid_days: int,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        if self.mode in ("live", "live_with_fallback"):
            try:
                token, _ = await self._get_live_token(account_id=account_id)
                headers = {"Authorization": f"Bearer {token}"}
                if idempotency_key:
                    headers["x-idempotency-key"] = idempotency_key
                async with httpx.AsyncClient(timeout=20.0) as client:
                    resp = await client.post(
                        f"{settings.msiv_sandbox_base_url.rstrip('/')}/wallet/v2/cards",
                        headers=headers,
                        json={
                            "account_id": account_id,
                            "type": "VIRTUAL",
                            "spend_limit": spend_limit,
                            "category": category,
                            "valid_days": valid_days,
                        },
                    )
                    resp.raise_for_status()
                    data = resp.json()
                    # Defense in depth: strip any PCI fields if ever present
                    for pci_key in ("pan", "card_number", "cvv", "cvc", "security_code", "pin"):
                        data.pop(pci_key, None)
                    data.setdefault("card_id", str(data.get("id", "crd_live")))
                    data["source"] = "msiv_live_sandbox"
                    return data
            except Exception as exc:
                self.last_status = {"live_verified": False, "last_error": str(exc)}
                if self.mode == "live":
                    raise
        return self.simulator.create_virtual_card(
            tenant_id=tenant_id,
            env=env,
            account_id=account_id,
            spend_limit=spend_limit,
            category=category,
            valid_days=valid_days,
            idempotency_key=idempotency_key,
        )

    async def run_synthetic_tests(self, *, tenant_id: str, program_id: str, tests: list[str]) -> dict[str, Any]:
        return self.simulator.run_synthetic_tests(tenant_id=tenant_id, program_id=program_id, tests=tests)
