output "aws_account_id" {
  value = var.aws_account_id
}

output "aws_region" {
  value = var.aws_region
}

output "ibrv_url" {
  description = "Public URL of the Ibrv Platform Control Center & API on AWS"
  value       = "http://${aws_lb.ibrv.dns_name}"
}

output "ecr_repository_url" {
  value = aws_ecr_repository.ibrv.repository_url
}

output "ecs_cluster_name" {
  value = aws_ecs_cluster.ibrv.name
}

output "ecs_service_name" {
  value = aws_ecs_service.ibrv.name
}

output "audit_s3_bucket" {
  value = aws_s3_bucket.audit_ledger.bucket
}

output "workflows_dynamodb_table" {
  value = aws_dynamodb_table.workflows.name
}

output "tenant_kms_key_arns" {
  value = { for k, v in aws_kms_key.tenant : k => v.arn }
}

output "bedrock_model_id" {
  value = var.bedrock_model_id
}

output "bedrock_guardrail_id" {
  value = var.enable_bedrock_guardrail ? aws_bedrock_guardrail.ibrv_guardrail[0].guardrail_id : ""
}
