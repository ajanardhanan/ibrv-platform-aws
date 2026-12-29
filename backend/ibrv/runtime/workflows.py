from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from ibrv.aws_adapters import AwsCloudAdapters
from ibrv.settings import settings


class WorkflowStepRecord(BaseModel):
    step_num: str
    step_name: str
    done_by: str  # Model | Code | Person
    status: str   # COMPLETED | WAITING_APPROVAL | FAILED | SKIPPED
    detail: dict[str, Any] = Field(default_factory=dict)
    timestamp: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class WorkflowRun(BaseModel):
    workflow_id: str
    tenant_id: str
    journey_id: str
    risk_class: str
    status: str  # RUNNING | WAITING_APPROVAL | COMPLETED | REJECTED | DENIED | FAILED
    actor_sub: str
    actor_role: str
    agent_id: str
    act_chain: list[str]
    plan_payload: dict[str, Any]
    plan_hash: str
    approval_id: str | None = None
    steps: list[WorkflowStepRecord] = Field(default_factory=list)
    result: dict[str, Any] = Field(default_factory=dict)
    created_at: str
    updated_at: str


class DurableWorkflowStore:
    """
    Durable, resumable workflow state store (Temporal-compatible local abstraction).
    Every step is checkpointed to SQLite so crashes or human approval waits lose nothing.
    """

    def __init__(self, db_path: Path | None = None, aws: AwsCloudAdapters | None = None) -> None:
        self._db_path = db_path or (settings.data_dir / "workflows.db")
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
                CREATE TABLE IF NOT EXISTS workflows (
                    workflow_id TEXT PRIMARY KEY,
                    tenant_id TEXT NOT NULL,
                    journey_id TEXT NOT NULL,
                    risk_class TEXT NOT NULL,
                    status TEXT NOT NULL,
                    actor_sub TEXT NOT NULL,
                    actor_role TEXT NOT NULL,
                    agent_id TEXT NOT NULL,
                    act_chain_json TEXT NOT NULL,
                    plan_json TEXT NOT NULL,
                    plan_hash TEXT NOT NULL,
                    approval_id TEXT,
                    steps_json TEXT NOT NULL,
                    result_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )

    def save(self, run: WorkflowRun) -> WorkflowRun:
        run.updated_at = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO workflows VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    run.workflow_id,
                    run.tenant_id,
                    run.journey_id,
                    run.risk_class,
                    run.status,
                    run.actor_sub,
                    run.actor_role,
                    run.agent_id,
                    json.dumps(run.act_chain),
                    json.dumps(run.plan_payload),
                    run.plan_hash,
                    run.approval_id,
                    json.dumps([s.model_dump() for s in run.steps]),
                    json.dumps(run.result),
                    run.created_at,
                    run.updated_at,
                ),
            )
        self._aws.put_workflow_dynamodb(run.model_dump())
        return run

    @staticmethod
    def _row_to_run(r: sqlite3.Row) -> WorkflowRun:
        return WorkflowRun(
            workflow_id=r["workflow_id"],
            tenant_id=r["tenant_id"],
            journey_id=r["journey_id"],
            risk_class=r["risk_class"],
            status=r["status"],
            actor_sub=r["actor_sub"],
            actor_role=r["actor_role"],
            agent_id=r["agent_id"],
            act_chain=json.loads(r["act_chain_json"]),
            plan_payload=json.loads(r["plan_json"]),
            plan_hash=r["plan_hash"],
            approval_id=r["approval_id"],
            steps=[WorkflowStepRecord.model_validate(s) for s in json.loads(r["steps_json"])],
            result=json.loads(r["result_json"]),
            created_at=r["created_at"],
            updated_at=r["updated_at"],
        )

    def get(self, workflow_id: str, tenant_id: str) -> WorkflowRun | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM workflows WHERE workflow_id = ? AND tenant_id = ?",
                (workflow_id, tenant_id),
            ).fetchone()
        return self._row_to_run(row) if row else None

    def list_for_tenant(self, tenant_id: str, limit: int = 50) -> list[WorkflowRun]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM workflows WHERE tenant_id = ? ORDER BY updated_at DESC LIMIT ?",
                (tenant_id, limit),
            ).fetchall()
        return [self._row_to_run(r) for r in rows]

    @staticmethod
    def new_id() -> str:
        return f"wf-{uuid.uuid4().hex[:10]}"
