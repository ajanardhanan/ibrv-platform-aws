from __future__ import annotations

from typing import Any

import duckdb

from ibrv.msiv_core.simulator import MsivCoreSimulator
from ibrv.trust.policy import PolicyEngine


class TenantContextService:
    """
    Per-tenant live context (partitioned strictly by tenant_id).
    Provides entitlements, sandbox vs. production config diff, portfolio counts, and BrAIn OLAP analytics.
    """

    def __init__(self, policy_engine: PolicyEngine, simulator: MsivCoreSimulator) -> None:
        self._policy = policy_engine
        self._sim = simulator
        self._memory: dict[str, list[dict[str, Any]]] = {}

    def get_context(self, tenant_id: str) -> dict[str, Any]:
        tenant_cfg = self._policy.get_tenant(tenant_id)
        if not tenant_cfg:
            raise ValueError(f"Unknown tenant '{tenant_id}'")

        sbx_progs = self._sim.list_programs(tenant_id, env="sandbox")
        prod_progs = self._sim.list_programs(tenant_id, env="production")
        cards = self._sim.list_cards(tenant_id)

        prod_names = {p["name"] for p in prod_progs}
        sbx_only = [p["name"] for p in sbx_progs if p["name"] not in prod_names]

        return {
            "tenant_id": tenant_id,
            "display_name": tenant_cfg["display_name"],
            "org_id": tenant_cfg["org_id"],
            "home_cell": tenant_cfg["home_cell"],
            "kms_key_id": tenant_cfg["kms_key_id"],
            "entitlements": tenant_cfg["entitlements"],
            "programs": {"sandbox": sbx_progs, "production": prod_progs},
            "config_diff": {
                "sandbox_only_programs": sbx_only,
                "sandbox_count": len(sbx_progs),
                "production_count": len(prod_progs),
            },
            "portfolio": {
                "virtual_cards_issued": len(cards),
                "recent_cards": cards[:5],
            },
            "memory_decisions": list(self._memory.get(tenant_id, []))[-10:],
        }

    def record_decision(self, tenant_id: str, item: dict[str, Any]) -> None:
        self._memory.setdefault(tenant_id, []).append(item)

    def run_olap_analytics(self, tenant_id: str, question: str) -> dict[str, Any]:
        """
        BrAIn-style OLAP analytics over tenant-filtered DuckDB lakehouse tables.
        Never touches production OLTP; every query is pinned to tenant_id.
        """
        snap = self._sim.export_lakehouse_snapshot(tenant_id)
        con = duckdb.connect(":memory:")
        con.execute(
            "CREATE TABLE events (event_id VARCHAR, tenant_id VARCHAR, event_type VARCHAR, account_id VARCHAR, amount DOUBLE, release_tag VARCHAR, occurred_at VARCHAR)"
        )
        for ev in snap["events"]:
            con.execute(
                "INSERT INTO events VALUES (?,?,?,?,?,?,?)",
                (
                    ev["event_id"],
                    ev["tenant_id"],
                    ev["event_type"],
                    ev["account_id"],
                    ev["amount"],
                    ev["release_tag"],
                    ev["occurred_at"],
                ),
            )

        sql = (
            "SELECT event_type, COUNT(*) AS event_count, ROUND(SUM(amount), 2) AS total_volume "
            "FROM events WHERE tenant_id = ? GROUP BY event_type ORDER BY event_count DESC"
        )
        rows = con.execute(sql, [tenant_id]).fetchall()
        con.close()
        return {
            "tenant_id": tenant_id,
            "engine": "DuckDB OLAP (BrAIn tenant-filtered)",
            "question": question,
            "sql": sql.replace("?", f"'{tenant_id}'"),
            "rows": [
                {"event_type": r[0], "event_count": r[1], "total_volume": r[2]}
                for r in rows
            ],
        }
