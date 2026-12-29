from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from ibrv.aws_adapters import AwsCloudAdapters
from ibrv.settings import settings
from ibrv.trust.protection import redact_sensitive


class AuditRecord(BaseModel):
    seq: int
    event_id: str
    tenant_id: str
    workflow_id: str
    actor_sub: str
    actor_role: str
    agent_id: str
    act_chain: list[str]
    event_type: str
    risk_class: str
    outcome: str
    payload: dict[str, Any]
    prev_hash: str
    entry_hash: str
    created_at: str


class AuditLedger:
    """
    Append-only, SHA-256 hash-chained evidence ledger (local S3 Object Lock equivalent).
    Partitioned by tenant_id; all PII/PCI values are redacted before persistence.
    """

    GENESIS_HASH = "0" * 64

    def __init__(self, db_path: Path | None = None, aws: AwsCloudAdapters | None = None) -> None:
        self._db_path = db_path or (settings.data_dir / "audit_ledger.db")
        self._aws = aws or AwsCloudAdapters()
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS audit_entries (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_id TEXT NOT NULL UNIQUE,
                    tenant_id TEXT NOT NULL,
                    workflow_id TEXT NOT NULL,
                    actor_sub TEXT NOT NULL,
                    actor_role TEXT NOT NULL,
                    agent_id TEXT NOT NULL,
                    act_chain_json TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    risk_class TEXT NOT NULL,
                    outcome TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    prev_hash TEXT NOT NULL,
                    entry_hash TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_audit_tenant ON audit_entries (tenant_id, seq)")

    @staticmethod
    def _compute_hash(prev_hash: str, body: dict[str, Any]) -> str:
        canonical = json.dumps(body, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(f"{prev_hash}:{canonical}".encode("utf-8")).hexdigest()

    def append(
        self,
        *,
        tenant_id: str,
        workflow_id: str,
        actor_sub: str,
        actor_role: str,
        agent_id: str,
        act_chain: list[str],
        event_type: str,
        risk_class: str,
        outcome: str,
        payload: dict[str, Any],
    ) -> AuditRecord:
        safe_payload = redact_sensitive(payload)
        event_id = f"ev-{uuid.uuid4().hex[:12]}"
        created_at = datetime.now(timezone.utc).isoformat()

        with self._connect() as conn:
            row = conn.execute(
                "SELECT entry_hash FROM audit_entries WHERE tenant_id = ? ORDER BY seq DESC LIMIT 1",
                (tenant_id,),
            ).fetchone()
            prev_hash = row["entry_hash"] if row else self.GENESIS_HASH
            body = {
                "event_id": event_id,
                "tenant_id": tenant_id,
                "workflow_id": workflow_id,
                "actor_sub": actor_sub,
                "actor_role": actor_role,
                "agent_id": agent_id,
                "act_chain": act_chain,
                "event_type": event_type,
                "risk_class": risk_class,
                "outcome": outcome,
                "payload": safe_payload,
                "created_at": created_at,
            }
            entry_hash = self._compute_hash(prev_hash, body)
            cur = conn.execute(
                """
                INSERT INTO audit_entries (
                    event_id, tenant_id, workflow_id, actor_sub, actor_role, agent_id,
                    act_chain_json, event_type, risk_class, outcome, payload_json,
                    prev_hash, entry_hash, created_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    event_id,
                    tenant_id,
                    workflow_id,
                    actor_sub,
                    actor_role,
                    agent_id,
                    json.dumps(act_chain),
                    event_type,
                    risk_class,
                    outcome,
                    json.dumps(safe_payload, sort_keys=True),
                    prev_hash,
                    entry_hash,
                    created_at,
                ),
            )
            seq = cur.lastrowid

        record = AuditRecord(
            seq=int(seq or 0),
            event_id=event_id,
            tenant_id=tenant_id,
            workflow_id=workflow_id,
            actor_sub=actor_sub,
            actor_role=actor_role,
            agent_id=agent_id,
            act_chain=list(act_chain),
            event_type=event_type,
            risk_class=risk_class,
            outcome=outcome,
            payload=safe_payload,
            prev_hash=prev_hash,
            entry_hash=entry_hash,
            created_at=created_at,
        )
        # Mirror append-only evidence record to S3 Object Lock bucket (encrypted with tenant KMS key) when deployed on AWS
        self._aws.put_audit_evidence_s3(
            tenant_id=tenant_id,
            event_id=event_id,
            entry_hash=entry_hash,
            record_dict=record.model_dump(),
        )
        return record

    def list_entries(
        self, tenant_id: str, *, workflow_id: str | None = None, limit: int = 100
    ) -> list[AuditRecord]:
        with self._connect() as conn:
            if workflow_id:
                rows = conn.execute(
                    "SELECT * FROM audit_entries WHERE tenant_id = ? AND workflow_id = ? ORDER BY seq DESC LIMIT ?",
                    (tenant_id, workflow_id, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM audit_entries WHERE tenant_id = ? ORDER BY seq DESC LIMIT ?",
                    (tenant_id, limit),
                ).fetchall()
        return [
            AuditRecord(
                seq=r["seq"],
                event_id=r["event_id"],
                tenant_id=r["tenant_id"],
                workflow_id=r["workflow_id"],
                actor_sub=r["actor_sub"],
                actor_role=r["actor_role"],
                agent_id=r["agent_id"],
                act_chain=json.loads(r["act_chain_json"]),
                event_type=r["event_type"],
                risk_class=r["risk_class"],
                outcome=r["outcome"],
                payload=json.loads(r["payload_json"]),
                prev_hash=r["prev_hash"],
                entry_hash=r["entry_hash"],
                created_at=r["created_at"],
            )
            for r in rows
        ]

    def verify_chain(self, tenant_id: str) -> dict[str, Any]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM audit_entries WHERE tenant_id = ? ORDER BY seq ASC",
                (tenant_id,),
            ).fetchall()

        expected_prev = self.GENESIS_HASH
        for r in rows:
            if r["prev_hash"] != expected_prev:
                return {
                    "valid": False,
                    "checked_entries": len(rows),
                    "broken_at_event_id": r["event_id"],
                    "reason": "prev_hash chain link broken",
                }
            body = {
                "event_id": r["event_id"],
                "tenant_id": r["tenant_id"],
                "workflow_id": r["workflow_id"],
                "actor_sub": r["actor_sub"],
                "actor_role": r["actor_role"],
                "agent_id": r["agent_id"],
                "act_chain": json.loads(r["act_chain_json"]),
                "event_type": r["event_type"],
                "risk_class": r["risk_class"],
                "outcome": r["outcome"],
                "payload": json.loads(r["payload_json"]),
                "created_at": r["created_at"],
            }
            recomputed = self._compute_hash(expected_prev, body)
            if recomputed != r["entry_hash"]:
                return {
                    "valid": False,
                    "checked_entries": len(rows),
                    "broken_at_event_id": r["event_id"],
                    "reason": "entry_hash mismatch (record tampered)",
                }
            expected_prev = r["entry_hash"]

        return {
            "valid": True,
            "checked_entries": len(rows),
            "head_hash": expected_prev,
        }
