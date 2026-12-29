from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel

from ibrv.settings import settings


class ApprovalRequest(BaseModel):
    approval_id: str
    tenant_id: str
    workflow_id: str
    plan_hash: str
    risk_class: str
    requires_maker_checker: bool
    requester_id: str
    requester_role: str
    action_summary: str
    target_summary: str
    diff_preview: dict[str, Any]
    status: Literal["PENDING", "APPROVED", "REJECTED", "EXPIRED"]
    approver_id: str | None = None
    approver_role: str | None = None
    decision_note: str | None = None
    created_at: str
    expires_at: str
    decided_at: str | None = None


def compute_plan_hash(plan_payload: dict[str, Any]) -> str:
    canonical = json.dumps(plan_payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class ApprovalService:
    """Hash-bound approval inbox with maker-checker enforcement and expiry."""

    def __init__(self, db_path: Path | None = None) -> None:
        self._db_path = db_path or (settings.data_dir / "approvals.db")
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS approvals (
                    approval_id TEXT PRIMARY KEY,
                    tenant_id TEXT NOT NULL,
                    workflow_id TEXT NOT NULL,
                    plan_hash TEXT NOT NULL,
                    risk_class TEXT NOT NULL,
                    requires_maker_checker INTEGER NOT NULL,
                    requester_id TEXT NOT NULL,
                    requester_role TEXT NOT NULL,
                    action_summary TEXT NOT NULL,
                    target_summary TEXT NOT NULL,
                    diff_preview_json TEXT NOT NULL,
                    status TEXT NOT NULL,
                    approver_id TEXT,
                    approver_role TEXT,
                    decision_note TEXT,
                    created_at TEXT NOT NULL,
                    expires_at TEXT NOT NULL,
                    decided_at TEXT
                )
                """
            )

    @staticmethod
    def _row_to_model(row: sqlite3.Row) -> ApprovalRequest:
        status = row["status"]
        expires = datetime.fromisoformat(row["expires_at"])
        if status == "PENDING" and datetime.now(timezone.utc) > expires:
            status = "EXPIRED"
        return ApprovalRequest(
            approval_id=row["approval_id"],
            tenant_id=row["tenant_id"],
            workflow_id=row["workflow_id"],
            plan_hash=row["plan_hash"],
            risk_class=row["risk_class"],
            requires_maker_checker=bool(row["requires_maker_checker"]),
            requester_id=row["requester_id"],
            requester_role=row["requester_role"],
            action_summary=row["action_summary"],
            target_summary=row["target_summary"],
            diff_preview=json.loads(row["diff_preview_json"]),
            status=status,
            approver_id=row["approver_id"],
            approver_role=row["approver_role"],
            decision_note=row["decision_note"],
            created_at=row["created_at"],
            expires_at=row["expires_at"],
            decided_at=row["decided_at"],
        )

    def create_request(
        self,
        *,
        tenant_id: str,
        workflow_id: str,
        plan_payload: dict[str, Any],
        risk_class: str,
        requires_maker_checker: bool,
        requester_id: str,
        requester_role: str,
        action_summary: str,
        target_summary: str,
        diff_preview: dict[str, Any],
        ttl_minutes: int = 60,
    ) -> ApprovalRequest:
        now = datetime.now(timezone.utc)
        req = ApprovalRequest(
            approval_id=f"apr-{uuid.uuid4().hex[:10]}",
            tenant_id=tenant_id,
            workflow_id=workflow_id,
            plan_hash=compute_plan_hash(plan_payload),
            risk_class=risk_class,
            requires_maker_checker=requires_maker_checker,
            requester_id=requester_id,
            requester_role=requester_role,
            action_summary=action_summary,
            target_summary=target_summary,
            diff_preview=diff_preview,
            status="PENDING",
            created_at=now.isoformat(),
            expires_at=(now + timedelta(minutes=ttl_minutes)).isoformat(),
        )
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO approvals VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    req.approval_id,
                    req.tenant_id,
                    req.workflow_id,
                    req.plan_hash,
                    req.risk_class,
                    int(req.requires_maker_checker),
                    req.requester_id,
                    req.requester_role,
                    req.action_summary,
                    req.target_summary,
                    json.dumps(req.diff_preview),
                    req.status,
                    None,
                    None,
                    None,
                    req.created_at,
                    req.expires_at,
                    None,
                ),
            )
        return req

    def get(self, approval_id: str, tenant_id: str) -> ApprovalRequest | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM approvals WHERE approval_id = ? AND tenant_id = ?",
                (approval_id, tenant_id),
            ).fetchone()
        return self._row_to_model(row) if row else None

    def list_for_tenant(self, tenant_id: str, status: str | None = None) -> list[ApprovalRequest]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM approvals WHERE tenant_id = ? ORDER BY created_at DESC",
                (tenant_id,),
            ).fetchall()
        items = [self._row_to_model(r) for r in rows]
        if status:
            items = [i for i in items if i.status == status]
        return items

    def decide(
        self,
        *,
        approval_id: str,
        tenant_id: str,
        approver_id: str,
        approver_role: str,
        allowed_risk_classes: list[str],
        approve: bool,
        note: str = "",
        expected_plan_hash: str | None = None,
    ) -> ApprovalRequest:
        req = self.get(approval_id, tenant_id)
        if not req:
            raise ValueError(f"Approval '{approval_id}' not found for tenant '{tenant_id}'")
        if req.status != "PENDING":
            raise ValueError(f"Approval '{approval_id}' is not pending (status={req.status})")
        if expected_plan_hash and req.plan_hash != expected_plan_hash:
            raise ValueError("Plan hash mismatch: approved payload differs from submitted plan")
        if req.requires_maker_checker and approver_id == req.requester_id:
            raise PermissionError("Maker-checker violation: requester cannot approve their own change")
        if req.risk_class not in allowed_risk_classes:
            raise PermissionError(
                f"Role '{approver_role}' is not authorized to approve risk class '{req.risk_class}'"
            )

        new_status = "APPROVED" if approve else "REJECTED"
        decided_at = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE approvals
                SET status = ?, approver_id = ?, approver_role = ?, decision_note = ?, decided_at = ?
                WHERE approval_id = ? AND tenant_id = ?
                """,
                (new_status, approver_id, approver_role, note, decided_at, approval_id, tenant_id),
            )
        updated = self.get(approval_id, tenant_id)
        assert updated is not None
        return updated
