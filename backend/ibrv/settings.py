from __future__ import annotations

import json
import os
from pathlib import Path

from pydantic_settings import BaseSettings


class IbrvSettings(BaseSettings):
    app_name: str = "Ibrv Platform (AWS Bedrock Edition)"
    aws_account_id: str = "635891300000"
    aws_region: str = "us-east-1"
    cell_id: str = "cell-us-east-1"
    issuer: str = "ibrv-identity"
    jwt_secret: str = "ibrv-aws-dev-hs256-signing-key-override-via-secretsmanager"
    token_ttl_seconds: int = 900  # 15 minutes

    # Directories
    root_dir: Path = Path(__file__).resolve().parents[2]
    config_dir: Path = Path(__file__).resolve().parents[2] / "config"
    data_dir: Path = Path(__file__).resolve().parents[2] / "data"

    # Amazon Bedrock (uses IAM Task Role on ECS Fargate or AWS CLI profile locally)
    llm_provider: str = "bedrock"  # "bedrock" | "auto" | "mock" | "openai_compatible"
    bedrock_model_id: str = "us.amazon.nova-lite-v1:0"
    bedrock_guardrail_id: str = ""
    bedrock_guardrail_version: str = "DRAFT"
    llm_model: str = ""
    llm_base_url: str = ""
    gemini_api_key: str = ""
    anthropic_api_key: str = ""
    openai_api_key: str = ""

    # AWS Cloud Data Stores (when set on ECS, mirrors audit to S3 Object Lock + KMS and state to DynamoDB)
    audit_s3_bucket: str = ""
    workflows_ddb_table: str = ""
    approvals_ddb_table: str = ""
    tenant_kms_map_json: str = "{}"

    # MSIV Core Backend ("simulator" | "live" | "live_with_fallback")
    msiv_mode: str = "simulator"
    msiv_sandbox_base_url: str = "https://sandbox.msivlabs.io"
    msiv_docs_base_url: str = "https://developers.msiv.io/msiv-docs"
    msiv_server_key: str = ""
    msiv_server_secret: str = ""
    msiv_org_id: str = ""

    model_config = {
        "env_prefix": "IBRV_",
        "env_file": str(Path(__file__).resolve().parents[2] / ".env"),
        "extra": "ignore",
    }

    def tenant_kms_key(self, tenant_id: str) -> str:
        try:
            mapping = json.loads(self.tenant_kms_map_json or "{}")
            return str(mapping.get(tenant_id, ""))
        except Exception:
            return ""

    def effective_aws_region(self) -> str:
        return self.aws_region or os.getenv("AWS_REGION", "") or os.getenv("AWS_DEFAULT_REGION", "us-east-1")

    def effective_gemini_key(self) -> str:
        return self.gemini_api_key or os.getenv("GEMINI_API_KEY", "") or os.getenv("GOOGLE_API_KEY", "")

    def effective_anthropic_key(self) -> str:
        return self.anthropic_api_key or os.getenv("ANTHROPIC_API_KEY", "")

    def effective_openai_key(self) -> str:
        return self.openai_api_key or os.getenv("OPENAI_API_KEY", "")


settings = IbrvSettings()
settings.data_dir.mkdir(parents=True, exist_ok=True)
