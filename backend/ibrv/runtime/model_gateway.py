from __future__ import annotations

import asyncio
import time
from typing import Any

import boto3
import httpx
from botocore.exceptions import BotoCoreError, ClientError, NoCredentialsError

from ibrv.settings import settings
from ibrv.trust.limits import LimitsAndMeteringService
from ibrv.trust.protection import redact_sensitive


RECOMMENDED_BEDROCK_MODELS: list[dict[str, str]] = [
    {"id": "us.amazon.nova-lite-v1:0", "label": "Amazon Nova Lite (Fast · Low Cost · Instant Access)"},
    {"id": "us.amazon.nova-pro-v1:0", "label": "Amazon Nova Pro (Balanced Reasoning)"},
    {"id": "us.anthropic.claude-3-5-haiku-20241022-v1:0", "label": "Anthropic Claude 3.5 Haiku on Bedrock"},
    {"id": "us.anthropic.claude-3-5-sonnet-20241022-v2:0", "label": "Anthropic Claude 3.5 Sonnet v2 on Bedrock"},
    {"id": "us.meta.llama3-3-70b-instruct-v1:0", "label": "Meta Llama 3.3 70B Instruct on Bedrock"},
]


class ModelGateway:
    """
    AWS Bedrock-first Ibrv Model Gateway:
      - Uses Amazon Bedrock Converse API (`boto3.client("bedrock-runtime")`) with IAM Task Role auth
        (zero static API keys on ECS Fargate, zero data retention in-region).
      - Optional native Amazon Bedrock Guardrails (`guardrailConfig`).
      - Pre-call PII/PCI redaction before any bytes leave the cell.
      - Real token & latency metering per tenant.
      - Seamless fallback to deterministic local mode when running offline without AWS creds.
    """

    def __init__(self, limits: LimitsAndMeteringService) -> None:
        self._limits = limits
        self.last_status: dict[str, Any] = {"live_verified": False, "last_error": None}

    def active_provider(self) -> str:
        pref = settings.llm_provider.lower().strip()
        if pref and pref != "auto":
            return pref
        if settings.bedrock_model_id:
            return "bedrock"
        if settings.llm_base_url:
            return "openai_compatible"
        return "mock"

    def active_model(self, provider: str | None = None) -> str:
        prov = provider or self.active_provider()
        if prov == "bedrock":
            return settings.bedrock_model_id.strip() or "us.amazon.nova-lite-v1:0"
        if prov == "mock":
            return "ibrv-deterministic-local"
        return settings.llm_model.strip() or "gpt-4o-mini"

    def status_summary(self) -> dict[str, Any]:
        prov = self.active_provider()
        return {
            "configured_provider": settings.llm_provider,
            "active_provider": prov,
            "active_model": self.active_model(prov),
            "aws_account_id": settings.aws_account_id,
            "aws_region": settings.effective_aws_region(),
            "bedrock_guardrail_id": settings.bedrock_guardrail_id,
            "bedrock_guardrail_version": settings.bedrock_guardrail_version,
            "recommended_bedrock_models": RECOMMENDED_BEDROCK_MODELS,
            "custom_base_url": settings.llm_base_url,
            "last_status": self.last_status,
        }

    def _invoke_bedrock_sync(self, *, model_id: str, system_prompt: str, safe_user: str) -> tuple[str, int, str]:
        client = boto3.client("bedrock-runtime", region_name=settings.effective_aws_region())
        kwargs: dict[str, Any] = {
            "modelId": model_id,
            "system": [{"text": system_prompt}],
            "messages": [{"role": "user", "content": [{"text": safe_user}]}],
            "inferenceConfig": {"maxTokens": 900, "temperature": 0.2},
        }
        if settings.bedrock_guardrail_id.strip():
            kwargs["guardrailConfig"] = {
                "guardrailIdentifier": settings.bedrock_guardrail_id.strip(),
                "guardrailVersion": settings.bedrock_guardrail_version.strip() or "DRAFT",
            }
        resp = client.converse(**kwargs)
        content_blocks = resp.get("output", {}).get("message", {}).get("content", [])
        text = "\n".join(b["text"] for b in content_blocks if "text" in b).strip()
        usage = resp.get("usage", {})
        tokens = int(usage.get("totalTokens", 0)) or (
            int(usage.get("inputTokens", 0)) + int(usage.get("outputTokens", 0))
        )
        return text, tokens or max(120, (len(safe_user) + len(text)) // 4), f"bedrock:{model_id}"

    async def _call_live_provider(
        self,
        *,
        provider: str,
        model: str,
        system_prompt: str,
        safe_user: str,
    ) -> tuple[str, int, str]:
        if provider == "bedrock":
            return await asyncio.to_thread(
                self._invoke_bedrock_sync,
                model_id=model,
                system_prompt=system_prompt,
                safe_user=safe_user,
            )

        if provider == "openai_compatible":
            base_url = (settings.llm_base_url or "http://localhost:11434/v1").rstrip("/")
            headers: dict[str, str] = {"content-type": "application/json"}
            api_key = settings.effective_openai_key()
            if api_key:
                headers["Authorization"] = f"Bearer {api_key}"
            async with httpx.AsyncClient(timeout=25.0) as client:
                r = await client.post(
                    f"{base_url}/chat/completions",
                    headers=headers,
                    json={
                        "model": model,
                        "messages": [
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": safe_user},
                        ],
                    },
                )
                r.raise_for_status()
                body = r.json()
                text = body["choices"][0]["message"]["content"]
                tokens = int(body.get("usage", {}).get("total_tokens", 0)) or max(120, (len(safe_user) + len(text)) // 4)
                return text, tokens, f"openai_compatible:{model}"

        raise RuntimeError(f"Unsupported live provider: {provider}")

    async def test_connection(self, prompt: str = "Confirm Ibrv AWS Bedrock connectivity in one short sentence.") -> dict[str, Any]:
        provider = self.active_provider()
        model = self.active_model(provider)
        t0 = time.perf_counter()
        if provider == "mock":
            return {
                "ok": True,
                "mode": "mock",
                "provider": "ibrv-deterministic-local",
                "model": model,
                "region": settings.effective_aws_region(),
                "latency_ms": round((time.perf_counter() - t0) * 1000, 2),
                "response_preview": "Deterministic local mode active. Switch provider to 'bedrock' on AWS (Account 635891300000) for live Bedrock inference.",
            }
        try:
            safe_prompt = str(redact_sensitive(prompt))
            text, tokens, label = await self._call_live_provider(
                provider=provider,
                model=model,
                system_prompt="You are the Ibrv Model Gateway running on Amazon Bedrock. Reply concisely.",
                safe_user=safe_prompt,
            )
            latency_ms = round((time.perf_counter() - t0) * 1000, 2)
            self.last_status = {
                "live_verified": True,
                "last_error": None,
                "provider": label,
                "region": settings.effective_aws_region(),
                "latency_ms": latency_ms,
            }
            return {
                "ok": True,
                "mode": "live",
                "provider": label,
                "model": model,
                "region": settings.effective_aws_region(),
                "tokens": tokens,
                "latency_ms": latency_ms,
                "response_preview": text[:400],
            }
        except (NoCredentialsError, BotoCoreError, ClientError, Exception) as exc:
            latency_ms = round((time.perf_counter() - t0) * 1000, 2)
            self.last_status = {"live_verified": False, "last_error": str(exc), "provider": provider}
            return {
                "ok": False,
                "mode": "live",
                "provider": provider,
                "model": model,
                "region": settings.effective_aws_region(),
                "latency_ms": latency_ms,
                "error": str(exc),
            }

    async def complete(
        self,
        *,
        tenant_id: str,
        agent_id: str,
        system_prompt: str,
        user_prompt: str,
        fallback_response: str,
        tenant_budgets: dict[str, Any] | None = None,
        new_conversation: bool = False,
    ) -> dict[str, Any]:
        safe_user = str(redact_sensitive(user_prompt))
        provider = self.active_provider()
        model = self.active_model(provider)
        t0 = time.perf_counter()

        text = fallback_response
        used_provider = "ibrv-deterministic-local"
        est_tokens = max(120, (len(system_prompt) + len(safe_user) + len(text)) // 4)
        live_error: str | None = None

        if provider != "mock":
            try:
                text, est_tokens, used_provider = await self._call_live_provider(
                    provider=provider,
                    model=model,
                    system_prompt=system_prompt,
                    safe_user=safe_user,
                )
                self.last_status = {"live_verified": True, "last_error": None, "provider": used_provider}
            except Exception as exc:
                live_error = str(exc)
                used_provider = f"ibrv-deterministic-local (fallback from {provider})"
                self.last_status = {"live_verified": False, "last_error": live_error, "provider": provider}

        latency_ms = round((time.perf_counter() - t0) * 1000, 2)
        est_cost = round(est_tokens * 0.0000015, 6)
        alerts = self._limits.record_llm_usage(
            tenant_id,
            tokens=est_tokens,
            cost_usd=est_cost,
            new_conversation=new_conversation,
            budgets=tenant_budgets,
        )

        return {
            "provider": used_provider,
            "agent_id": agent_id,
            "text": text,
            "tokens": est_tokens,
            "cost_usd": est_cost,
            "latency_ms": latency_ms,
            "live_error": live_error,
            "alerts": alerts,
        }
