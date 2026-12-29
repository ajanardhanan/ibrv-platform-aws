<#
.SYNOPSIS
  Deploys Ibrv Platform (MSIV Intelligence Layer + Amazon Bedrock) to AWS Account 635891300000.
.DESCRIPTION
  1. Verifies active AWS CLI credentials belong to Account 635891300000.
  2. Creates ECR repository via Terraform target apply, builds & pushes Docker image.
  3. Runs full Terraform apply (VPC, ALB, ECS Fargate, Amazon Bedrock Guardrail, Per-Tenant KMS, S3 Object Lock Audit Ledger, DynamoDB).
  4. Forces ECS rollout and prints the live Ibrv URL.
#>
param(
  [string]$Region = "us-east-1",
  [string]$ExpectedAccountId = "635891300000",
  [string]$ImageTag = "latest"
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$tfDir = Join-Path $root "infra\terraform"

Write-Host "=== 1. Verifying AWS CLI identity (expected account: $ExpectedAccountId) ===" -ForegroundColor Cyan
$identity = aws sts get-caller-identity --output json | ConvertFrom-Json
if ($identity.Account -ne $ExpectedAccountId) {
  throw "Safety stop! Active AWS account is '$($identity.Account)', expected '$ExpectedAccountId'."
}
Write-Host "Authenticated as $($identity.Arn) in account $($identity.Account)." -ForegroundColor Green

Write-Host "=== 2. Initializing Terraform and creating ECR repository ===" -ForegroundColor Cyan
Push-Location $tfDir
terraform init
terraform apply -target=aws_ecr_repository.ibrv -auto-approve
$ecrUrl = (terraform output -raw ecr_repository_url)
Pop-Location

Write-Host "=== 3. Building & pushing Docker image to $ecrUrl`:$ImageTag ===" -ForegroundColor Cyan
aws ecr get-login-password --region $Region | docker login --username AWS --password-stdin "$ExpectedAccountId.dkr.ecr.$Region.amazonaws.com"
docker build -t "${ecrUrl}:${ImageTag}" $root
docker push "${ecrUrl}:${ImageTag}"

Write-Host "=== 4. Applying full Ibrv AWS Cell infrastructure ===" -ForegroundColor Cyan
Push-Location $tfDir
terraform apply -var="image_tag=$ImageTag" -auto-approve
$ibrvUrl = (terraform output -raw ibrv_url)
$cluster = (terraform output -raw ecs_cluster_name)
$service = (terraform output -raw ecs_service_name)
Pop-Location

Write-Host "=== 5. Rolling out ECS Fargate service & waiting for stability ===" -ForegroundColor Cyan
aws ecs update-service --cluster $cluster --service $service --force-new-deployment --region $Region | Out-Null
aws ecs wait services-stable --cluster $cluster --services $service --region $Region

Write-Host "`nIbrv Platform deployed cleanly to AWS Account $ExpectedAccountId!" -ForegroundColor Green
Write-Host "  Live Control Center UI : $ibrvUrl" -ForegroundColor Yellow
Write-Host "  OpenAPI Docs           : $ibrvUrl/docs" -ForegroundColor Yellow
Write-Host "  AWS & Bedrock Status   : $ibrvUrl/api/aws/status" -ForegroundColor Yellow
