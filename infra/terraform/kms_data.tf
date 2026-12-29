# Per-Tenant AWS KMS Keys, S3 Object Lock Audit Ledger, and DynamoDB State Tables

resource "random_id" "bucket_suffix" {
  byte_length = 3
}

locals {
  tenants = toset(["bank-123", "bank-456"])
}

# 1. Per-Tenant AWS KMS Keys (Isolation by construction)
resource "aws_kms_key" "tenant" {
  for_each                = local.tenants
  description             = "Ibrv per-tenant KMS key for ${each.key} in ${var.cell_id}"
  deletion_window_in_days = 7
  enable_key_rotation     = true

  tags = {
    Tenant = each.key
  }
}

resource "aws_kms_alias" "tenant" {
  for_each      = local.tenants
  name          = "alias/${var.project_prefix}-${var.environment}-${each.key}"
  target_key_id = aws_kms_key.tenant[each.key].key_id
}

# 2. Tamper-Evident S3 Audit & Evidence Ledger (Object Lock enabled)
resource "aws_s3_bucket" "audit_ledger" {
  bucket              = "${var.project_prefix}-audit-${var.aws_account_id}-${random_id.bucket_suffix.hex}"
  object_lock_enabled = true
  force_destroy       = true
}

resource "aws_s3_bucket_versioning" "audit_ledger" {
  bucket = aws_s3_bucket.audit_ledger.id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_public_access_block" "audit_ledger" {
  bucket                  = aws_s3_bucket.audit_ledger.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "audit_ledger" {
  bucket = aws_s3_bucket.audit_ledger.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

# 3. DynamoDB On-Demand Tables for Durable Workflows & Approvals
resource "aws_dynamodb_table" "workflows" {
  name         = "${var.project_prefix}-workflows-${var.environment}"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "pk"
  range_key    = "sk"

  attribute {
    name = "pk"
    type = "S"
  }
  attribute {
    name = "sk"
    type = "S"
  }

  server_side_encryption {
    enabled = true
  }

  point_in_time_recovery {
    enabled = true
  }
}

resource "aws_dynamodb_table" "approvals" {
  name         = "${var.project_prefix}-approvals-${var.environment}"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "pk"
  range_key    = "sk"

  attribute {
    name = "pk"
    type = "S"
  }
  attribute {
    name = "sk"
    type = "S"
  }

  server_side_encryption {
    enabled = true
  }
}

# 4. Secrets Manager placeholder for JWT signing key & optional MSIV Sandbox credentials
resource "random_password" "jwt_secret" {
  length  = 40
  special = false
}

resource "aws_secretsmanager_secret" "ibrv_runtime" {
  name                    = "${var.project_prefix}/${var.environment}/runtime-secrets-${random_id.bucket_suffix.hex}"
  recovery_window_in_days = 0
}

resource "aws_secretsmanager_secret_version" "ibrv_runtime" {
  secret_id = aws_secretsmanager_secret.ibrv_runtime.id
  secret_string = jsonencode({
    IBRV_JWT_SECRET         = random_password.jwt_secret.result
    IBRV_MSIV_SERVER_KEY    = ""
    IBRV_MSIV_SERVER_SECRET = ""
  })
}
