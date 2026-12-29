# Amazon Bedrock Guardrail + Least-Privilege IAM Roles for Ibrv ECS Fargate Tasks

resource "aws_bedrock_guardrail" "ibrv_guardrail" {
  count                     = var.enable_bedrock_guardrail ? 1 : 0
  name                      = "${var.project_prefix}-${var.environment}-guardrail"
  description               = "Ibrv defense-in-depth guardrail: PCI/PII redaction and prompt-attack protection"
  blocked_input_messaging   = "Blocked by Ibrv Bedrock Guardrail: policy or prompt-injection violation."
  blocked_outputs_messaging = "Blocked by Ibrv Bedrock Guardrail: sensitive output filtered."

  content_policy_config {
    filters_config {
      type            = "PROMPT_ATTACK"
      input_strength  = "HIGH"
      output_strength = "NONE"
    }
  }

  sensitive_information_policy_config {
    pii_entities_config {
      type   = "CREDIT_DEBIT_CARD_NUMBER"
      action = "ANONYMIZE"
    }
    pii_entities_config {
      type   = "CREDIT_DEBIT_CARD_CVV"
      action = "BLOCK"
    }
    pii_entities_config {
      type   = "US_SOCIAL_SECURITY_NUMBER"
      action = "ANONYMIZE"
    }
    pii_entities_config {
      type   = "EMAIL"
      action = "ANONYMIZE"
    }
  }
}

data "aws_iam_policy_document" "ecs_assume" {
  statement {
    effect = "Allow"
    principals {
      type        = "Service"
      identifiers = ["ecs-tasks.amazonaws.com"]
    }
    actions = ["sts:AssumeRole"]
  }
}

# ECS Task Execution Role (pulls ECR image, writes CloudWatch logs, reads Secrets Manager)
resource "aws_iam_role" "ecs_execution" {
  name               = "${var.project_prefix}-${var.environment}-ecs-exec-role"
  assume_role_policy = data.aws_iam_policy_document.ecs_assume.json
}

resource "aws_iam_role_policy_attachment" "ecs_execution_managed" {
  role       = aws_iam_role.ecs_execution.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
}

resource "aws_iam_role_policy" "ecs_execution_secrets" {
  name = "read-ibrv-runtime-secrets"
  role = aws_iam_role.ecs_execution.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = ["secretsmanager:GetSecretValue"]
        Resource = [aws_secretsmanager_secret.ibrv_runtime.arn]
      }
    ]
  })
}

# ECS Task Role (runtime identity for Ibrv -> Amazon Bedrock, S3 Audit, DynamoDB, Per-Tenant KMS)
resource "aws_iam_role" "ecs_task" {
  name               = "${var.project_prefix}-${var.environment}-ecs-task-role"
  assume_role_policy = data.aws_iam_policy_document.ecs_assume.json
}

resource "aws_iam_role_policy" "ecs_task_ibrv" {
  name = "ibrv-bedrock-and-data-policy"
  role = aws_iam_role.ecs_task.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid    = "AmazonBedrockConverseAndGuardrails"
        Effect = "Allow"
        Action = [
          "bedrock:InvokeModel",
          "bedrock:InvokeModelWithResponseStream",
          "bedrock:ApplyGuardrail",
          "bedrock:ListFoundationModels"
        ]
        Resource = ["*"]
      },
      {
        Sid    = "PerTenantKmsEncryption"
        Effect = "Allow"
        Action = [
          "kms:Encrypt",
          "kms:Decrypt",
          "kms:GenerateDataKey",
          "kms:DescribeKey"
        ]
        Resource = [for k in aws_kms_key.tenant : k.arn]
      },
      {
        Sid    = "S3AuditEvidenceWriteAndVerify"
        Effect = "Allow"
        Action = [
          "s3:PutObject",
          "s3:GetObject",
          "s3:ListBucket"
        ]
        Resource = [
          aws_s3_bucket.audit_ledger.arn,
          "${aws_s3_bucket.audit_ledger.arn}/*"
        ]
      },
      {
        Sid    = "DynamoDBWorkflowAndApprovalsState"
        Effect = "Allow"
        Action = [
          "dynamodb:PutItem",
          "dynamodb:GetItem",
          "dynamodb:UpdateItem",
          "dynamodb:Query"
        ]
        Resource = [
          aws_dynamodb_table.workflows.arn,
          aws_dynamodb_table.approvals.arn
        ]
      }
    ]
  })
}
