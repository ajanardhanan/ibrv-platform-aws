# Ibrv Platform — AWS & Amazon Bedrock Deployment Edition

Self-contained AWS-deployable edition of the **IBRV Intelligence Layer** for the **MSIV Deterministic Core**, pre-configured for personal AWS Account **`635891300000`** (region `us-east-1`, cell `cell-us-east-1`) with native **Amazon Bedrock Converse API** + **Bedrock Guardrails** + **Per-Tenant KMS** + **S3 Object Lock Audit Ledger** + **DynamoDB** + **ECS Fargate + ALB**.

## Architecture Documentation & Diagrams

![IBRV Platform Architecture Diagram](docs/ibrv-architecture-diagram.png)

- **Architecture Spec (Markdown):** [`docs/ibrv-architecture.md`](docs/ibrv-architecture.md)
- **Architecture Spec (Interactive HTML with all 9 vector diagrams):** [`docs/ibrv-architecture.html`](docs/ibrv-architecture.html)
- **System, Data Store & Deployment Cell Diagram:** [`docs/ibrv-architecture-diagram.svg`](docs/ibrv-architecture-diagram.svg) · [`docs/ibrv-architecture-diagram.html`](docs/ibrv-architecture-diagram.html) · [`docs/ibrv-architecture-diagram.png`](docs/ibrv-architecture-diagram.png)

## What Runs in AWS Account `635891300000`

| Layer | AWS Service | Terraform File |
| --- | --- | --- |
| **Deployment Cell Network** | Dedicated VPC (`10.42.0.0/16`), 2 AZ Subnets, ALB SG + strict ECS SG (port `8000` from ALB only) | `infra/terraform/network.tf` |
| **Compute & Edge** | Amazon ECR (`635891300000.dkr.ecr.us-east-1.amazonaws.com/ibrv-msiv-platform`), ECS Fargate (0.5 vCPU / 1 GB RAM), Application Load Balancer (`/api/health`), CloudWatch Logs | `infra/terraform/ecs_alb.tf` |
| **Live LLM (Zero Static Keys)** | **Amazon Bedrock Converse API** via ECS IAM Task Role (`us.amazon.nova-lite-v1:0` default; supports Nova Pro, Claude 3.5 Haiku/Sonnet, Llama 3.3) + **Amazon Bedrock Guardrail** (PCI/PII anonymization & `PROMPT_ATTACK=HIGH` filter) | `infra/terraform/bedrock_iam.tf`, `backend/ibrv/runtime/model_gateway.py` |
| **Per-Tenant Encryption** | Dedicated **AWS KMS CMKs** per tenant (`alias/ibrv-msiv-dev-bank-123`, `alias/ibrv-msiv-dev-bank-456`) with automatic rotation | `infra/terraform/kms_data.tf` |
| **Audit & Evidence Ledger** | **Amazon S3 with Object Lock** (WORM, encrypted per tenant KMS key) + SHA-256 hash chain | `infra/terraform/kms_data.tf`, `backend/ibrv/aws_adapters.py` |
| **Durable State & Secrets** | **Amazon DynamoDB** (On-Demand, PITR) for workflows/approvals + **AWS Secrets Manager** for JWT signing key | `infra/terraform/kms_data.tf` |

Safety lock: `infra/terraform/versions.tf` sets `allowed_account_ids = ["635891300000"]` so Terraform refuses to deploy to any other AWS account.

---

## Prerequisites for Deploying to AWS Account `635891300000`
1. **AWS CLI v2** authenticated to Account `635891300000` (`aws sts get-caller-identity` returns `"Account": "635891300000"`).
2. **Terraform >= 1.6** and **Docker Desktop** running locally.
3. **Amazon Bedrock model access** in `us-east-1` (`us.amazon.nova-lite-v1:0` is enabled automatically in most AWS accounts; for Claude models, enable access once in AWS Console → Amazon Bedrock → Model access).

---

## One-Command Deploy & Teardown

### Deploy to AWS (`635891300000`)
```powershell
cd C:\Anil\Projects\AgenticAI\ibrv-platform-aws
.\scripts\deploy-aws.ps1
```
This script verifies account `635891300000`, provisions ECR, builds & pushes the multi-stage Docker image, applies the full Terraform stack, rolls out ECS Fargate, and outputs your live `http://<alb-dns>` URL.

### Teardown (Avoid Ongoing ALB / Fargate Costs)
```powershell
cd C:\Anil\Projects\AgenticAI\ibrv-platform-aws
.\scripts\destroy-aws.ps1
```

---

## Run Locally Against AWS Bedrock (Using Your Local AWS CLI Profile)
```powershell
cd C:\Anil\Projects\AgenticAI\ibrv-platform-aws
$env:PYTHONPATH = "backend"
$env:IBRV_LLM_PROVIDER = "bedrock"
$env:IBRV_AWS_REGION = "us-east-1"
.\.venv\Scripts\python.exe -m uvicorn ibrv.main:app --host 127.0.0.1 --port 8001
```
Run tests (offline — mocks Bedrock, S3 Object Lock, KMS, and DynamoDB):
```powershell
cd C:\Anil\Projects\AgenticAI\ibrv-platform-aws
.\.venv\Scripts\pytest.exe -v
```
