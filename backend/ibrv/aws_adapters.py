from __future__ import annotations

import json
from typing import Any

import boto3
from botocore.exceptions import BotoCoreError, ClientError, NoCredentialsError

from ibrv.settings import settings


class AwsCloudAdapters:
    """
    AWS-native adapters for Ibrv Cell deployment in AWS Account 635891300000:
      - STS caller identity verification
      - S3 Object Lock (WORM) + per-tenant AWS KMS encryption for Audit Evidence
      - DynamoDB state mirroring for Durable Workflows & Approvals
      - Bedrock Foundation Model listing
    All methods degrade gracefully when running locally without AWS credentials.
    """

    def __init__(self) -> None:
        self._region = settings.effective_aws_region()

    @property
    def region(self) -> str:
        return settings.effective_aws_region()

    def get_caller_identity(self) -> dict[str, Any]:
        try:
            sts = boto3.client("sts", region_name=self.region)
            ident = sts.get_caller_identity()
            account = ident.get("Account", "")
            return {
                "authenticated": True,
                "account_id": account,
                "expected_account_id": settings.aws_account_id,
                "account_matches": account == settings.aws_account_id,
                "arn": ident.get("Arn", ""),
                "region": self.region,
            }
        except (NoCredentialsError, BotoCoreError, ClientError) as exc:
            return {
                "authenticated": False,
                "expected_account_id": settings.aws_account_id,
                "account_matches": False,
                "region": self.region,
                "error": str(exc),
            }

    def put_audit_evidence_s3(
        self,
        *,
        tenant_id: str,
        event_id: str,
        entry_hash: str,
        record_dict: dict[str, Any],
    ) -> dict[str, Any]:
        """Writes an immutable, KMS-encrypted JSON evidence object to S3 Object Lock bucket when configured."""
        bucket = settings.audit_s3_bucket.strip()
        if not bucket:
            return {"s3_enabled": False}

        key = f"tenants/{tenant_id}/audit/{event_id}.json"
        kms_key_id = settings.tenant_kms_key(tenant_id)
        put_kwargs: dict[str, Any] = {
            "Bucket": bucket,
            "Key": key,
            "Body": json.dumps(record_dict, sort_keys=True).encode("utf-8"),
            "ContentType": "application/json",
            "Metadata": {
                "tenant-id": tenant_id,
                "entry-hash": entry_hash,
                "ibrv-cell": settings.cell_id,
            },
        }
        if kms_key_id:
            put_kwargs["ServerSideEncryption"] = "aws:kms"
            put_kwargs["SSEKMSKeyId"] = kms_key_id

        try:
            s3 = boto3.client("s3", region_name=self.region)
            s3.put_object(**put_kwargs)
            return {
                "s3_enabled": True,
                "uploaded": True,
                "bucket": bucket,
                "key": key,
                "kms_encrypted": bool(kms_key_id),
            }
        except (NoCredentialsError, BotoCoreError, ClientError) as exc:
            return {"s3_enabled": True, "uploaded": False, "error": str(exc)}

    def put_workflow_dynamodb(self, run_dict: dict[str, Any]) -> dict[str, Any]:
        table_name = settings.workflows_ddb_table.strip()
        if not table_name:
            return {"ddb_enabled": False}
        try:
            ddb = boto3.resource("dynamodb", region_name=self.region)
            table = ddb.Table(table_name)
            table.put_item(
                Item={
                    "pk": f"TENANT#{run_dict['tenant_id']}",
                    "sk": f"WORKFLOW#{run_dict['workflow_id']}",
                    "workflow_id": run_dict["workflow_id"],
                    "tenant_id": run_dict["tenant_id"],
                    "journey_id": run_dict["journey_id"],
                    "status": run_dict["status"],
                    "plan_hash": run_dict["plan_hash"],
                    "payload_json": json.dumps(run_dict),
                    "updated_at": run_dict["updated_at"],
                }
            )
            return {"ddb_enabled": True, "saved": True, "table": table_name}
        except (NoCredentialsError, BotoCoreError, ClientError) as exc:
            return {"ddb_enabled": True, "saved": False, "error": str(exc)}

    def list_bedrock_models(self) -> dict[str, Any]:
        try:
            bedrock = boto3.client("bedrock", region_name=self.region)
            resp = bedrock.list_foundation_models(byOutputModality="TEXT")
            models = [
                {
                    "model_id": m.get("modelId"),
                    "provider": m.get("providerName"),
                    "name": m.get("modelName"),
                    "inference_types": m.get("inferenceTypesSupported", []),
                }
                for m in resp.get("modelSummaries", [])
                if "TEXT" in m.get("inputModalities", [])
            ]
            return {"ok": True, "region": self.region, "count": len(models), "models": models[:25]}
        except (NoCredentialsError, BotoCoreError, ClientError) as exc:
            return {"ok": False, "region": self.region, "error": str(exc), "models": []}
