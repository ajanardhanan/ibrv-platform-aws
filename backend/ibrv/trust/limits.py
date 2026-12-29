from __future__ import annotations

import time
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, Field


class UsageSnapshot(BaseModel):
    tenant_id: str
    tokens_used: int = 0
    conversations: int = 0
    spend_usd: float = 0.0
    action_counts_today: dict[str, int] = Field(default_factory=dict)
    alerts: list[str] = Field(default_factory=list)


class LimitsAndMeteringService:
    """In-memory Valkey-equivalent rate limits, daily action counters, and usage billing metering."""

    def __init__(self) -> None:
        self._tokens: dict[str, int] = defaultdict(int)
        self._conversations: dict[str, int] = defaultdict(int)
        self._spend: dict[str, float] = defaultdict(float)
        self._daily_actions: dict[tuple[str, str, str, str], int] = defaultdict(int)
        self._rpm_window: dict[tuple[str, str], list[float]] = defaultdict(list)
        self._alerts: dict[str, list[str]] = defaultdict(list)

    @staticmethod
    def _today() -> str:
        return datetime.now(timezone.utc).strftime("%Y-%m-%d")

    def check_and_record_rate(self, tenant_id: str, agent_id: str, max_per_minute: int) -> bool:
        now = time.time()
        key = (tenant_id, agent_id)
        recent = [ts for ts in self._rpm_window[key] if now - ts < 60.0]
        if len(recent) >= max_per_minute:
            self._rpm_window[key] = recent
            return False
        recent.append(now)
        self._rpm_window[key] = recent
        return True

    def get_daily_action_count(self, tenant_id: str, agent_id: str, action: str) -> int:
        return self._daily_actions[(tenant_id, agent_id, action, self._today())]

    def record_action(self, tenant_id: str, agent_id: str, action: str) -> int:
        key = (tenant_id, agent_id, action, self._today())
        self._daily_actions[key] += 1
        return self._daily_actions[key]

    def record_llm_usage(
        self,
        tenant_id: str,
        *,
        tokens: int,
        cost_usd: float,
        new_conversation: bool = False,
        budgets: dict[str, Any] | None = None,
    ) -> list[str]:
        self._tokens[tenant_id] += tokens
        self._spend[tenant_id] = round(self._spend[tenant_id] + cost_usd, 6)
        if new_conversation:
            self._conversations[tenant_id] += 1

        new_alerts: list[str] = []
        if budgets:
            ratio = float(budgets.get("alert_threshold_ratio", 0.80))
            max_tok = int(budgets.get("monthly_tokens", 10_000_000))
            max_spend = float(budgets.get("monthly_spend_usd", 5000.0))
            if self._tokens[tenant_id] >= max_tok * ratio:
                msg = f"80% token budget alert: {self._tokens[tenant_id]:,} / {max_tok:,} tokens"
                if msg not in self._alerts[tenant_id]:
                    self._alerts[tenant_id].append(msg)
                    new_alerts.append(msg)
            if self._spend[tenant_id] >= max_spend * ratio:
                msg = f"80% spend budget alert: ${self._spend[tenant_id]:.2f} / ${max_spend:.2f}"
                if msg not in self._alerts[tenant_id]:
                    self._alerts[tenant_id].append(msg)
                    new_alerts.append(msg)
        return new_alerts

    def snapshot(self, tenant_id: str) -> UsageSnapshot:
        today = self._today()
        actions = {
            f"{agent}:{action}": count
            for (tid, agent, action, day), count in self._daily_actions.items()
            if tid == tenant_id and day == today
        }
        return UsageSnapshot(
            tenant_id=tenant_id,
            tokens_used=self._tokens[tenant_id],
            conversations=self._conversations[tenant_id],
            spend_usd=round(self._spend[tenant_id], 4),
            action_counts_today=actions,
            alerts=list(self._alerts[tenant_id]),
        )
