variable "aws_account_id" {
  description = "Target AWS Account ID (safety-locked via allowed_account_ids)"
  type        = string
  default     = "635891300000"
}

variable "aws_region" {
  description = "AWS Region for the Ibrv deployment cell and Amazon Bedrock"
  type        = string
  default     = "us-east-1"
}

variable "environment" {
  description = "Deployment environment label"
  type        = string
  default     = "dev"
}

variable "cell_id" {
  description = "Ibrv regional deployment cell identifier"
  type        = string
  default     = "cell-us-east-1"
}

variable "project_prefix" {
  description = "Naming prefix for AWS resources"
  type        = string
  default     = "ibrv-msiv"
}

variable "bedrock_model_id" {
  description = "Amazon Bedrock model or inference profile ID (Converse API)"
  type        = string
  default     = "us.amazon.nova-lite-v1:0"
}

variable "enable_bedrock_guardrail" {
  description = "Provision an Amazon Bedrock Guardrail for PII/prompt-injection defense in depth"
  type        = bool
  default     = true
}

variable "ecs_cpu" {
  description = "ECS Fargate task CPU units (512 = 0.5 vCPU, cost-friendly for personal AWS)"
  type        = number
  default     = 512
}

variable "ecs_memory" {
  description = "ECS Fargate task memory in MiB"
  type        = number
  default     = 1024
}

variable "desired_count" {
  description = "Number of ECS Fargate tasks to run"
  type        = number
  default     = 1
}

variable "image_tag" {
  description = "Docker image tag in ECR"
  type        = string
  default     = "latest"
}

variable "msiv_mode" {
  description = "MSIV Core mode: simulator | live_with_fallback | live"
  type        = string
  default     = "simulator"
}

variable "msiv_sandbox_base_url" {
  description = "MSIV Sandbox API host URL"
  type        = string
  default     = "https://sandbox.msivlabs.io"
}
