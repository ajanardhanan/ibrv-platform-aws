# ECR Repository, CloudWatch Logs, Application Load Balancer, and ECS Fargate Service

resource "aws_ecr_repository" "ibrv" {
  name                 = "${var.project_prefix}-platform"
  image_tag_mutability = "MUTABLE"
  force_delete         = true

  image_scanning_configuration {
    scan_on_push = true
  }
}

resource "aws_ecr_lifecycle_policy" "ibrv" {
  repository = aws_ecr_repository.ibrv.name
  policy = jsonencode({
    rules = [
      {
        rulePriority = 1
        description  = "Keep last 5 container images"
        selection = {
          tagStatus   = "any"
          countType   = "imageCountMoreThan"
          countNumber = 5
        }
        action = { type = "expire" }
      }
    ]
  })
}

resource "aws_cloudwatch_log_group" "ibrv" {
  name              = "/ecs/${var.project_prefix}-${var.environment}"
  retention_in_days = 14
}

resource "aws_lb" "ibrv" {
  name               = "${var.project_prefix}-${var.environment}-alb"
  internal           = false
  load_balancer_type = "application"
  security_groups    = [aws_security_group.alb.id]
  subnets            = aws_subnet.public[*].id
}

resource "aws_lb_target_group" "ibrv" {
  name        = "${var.project_prefix}-${var.environment}-tg"
  port        = 8000
  protocol    = "HTTP"
  vpc_id      = aws_vpc.ibrv_cell.id
  target_type = "ip"

  health_check {
    path                = "/api/health"
    interval            = 30
    timeout             = 5
    healthy_threshold   = 2
    unhealthy_threshold = 3
    matcher             = "200"
  }
}

resource "aws_lb_listener" "http" {
  load_balancer_arn = aws_lb.ibrv.arn
  port              = 80
  protocol          = "HTTP"

  default_action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.ibrv.arn
  }
}

resource "aws_ecs_cluster" "ibrv" {
  name = "${var.project_prefix}-${var.cell_id}-cluster"

  setting {
    name  = "containerInsights"
    value = "enabled"
  }
}

locals {
  tenant_kms_map = jsonencode({
    for k, v in aws_kms_key.tenant : k => v.arn
  })
  guardrail_id = var.enable_bedrock_guardrail ? aws_bedrock_guardrail.ibrv_guardrail[0].guardrail_id : ""
}

resource "aws_ecs_task_definition" "ibrv" {
  family                   = "${var.project_prefix}-${var.environment}"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = var.ecs_cpu
  memory                   = var.ecs_memory
  execution_role_arn       = aws_iam_role.ecs_execution.arn
  task_role_arn            = aws_iam_role.ecs_task.arn

  container_definitions = jsonencode([
    {
      name      = "ibrv-platform"
      image     = "${aws_ecr_repository.ibrv.repository_url}:${var.image_tag}"
      essential = true
      portMappings = [
        {
          containerPort = 8000
          hostPort      = 8000
          protocol      = "tcp"
        }
      ]
      environment = [
        { name = "IBRV_AWS_ACCOUNT_ID", value = var.aws_account_id },
        { name = "IBRV_AWS_REGION", value = var.aws_region },
        { name = "IBRV_CELL_ID", value = var.cell_id },
        { name = "IBRV_LLM_PROVIDER", value = "bedrock" },
        { name = "IBRV_BEDROCK_MODEL_ID", value = var.bedrock_model_id },
        { name = "IBRV_BEDROCK_GUARDRAIL_ID", value = local.guardrail_id },
        { name = "IBRV_BEDROCK_GUARDRAIL_VERSION", value = "DRAFT" },
        { name = "IBRV_AUDIT_S3_BUCKET", value = aws_s3_bucket.audit_ledger.bucket },
        { name = "IBRV_WORKFLOWS_DDB_TABLE", value = aws_dynamodb_table.workflows.name },
        { name = "IBRV_APPROVALS_DDB_TABLE", value = aws_dynamodb_table.approvals.name },
        { name = "IBRV_TENANT_KMS_MAP_JSON", value = local.tenant_kms_map },
        { name = "IBRV_MSIV_MODE", value = var.msiv_mode },
        { name = "IBRV_MSIV_SANDBOX_BASE_URL", value = var.msiv_sandbox_base_url }
      ]
      secrets = [
        {
          name      = "IBRV_JWT_SECRET"
          valueFrom = "${aws_secretsmanager_secret.ibrv_runtime.arn}:IBRV_JWT_SECRET::"
        }
      ]
      logConfiguration = {
        logDriver = "awslogs"
        options = {
          awslogs-group         = aws_cloudwatch_log_group.ibrv.name
          awslogs-region        = var.aws_region
          awslogs-stream-prefix = "ibrv"
        }
      }
    }
  ])
}

resource "aws_ecs_service" "ibrv" {
  name            = "${var.project_prefix}-${var.environment}-svc"
  cluster         = aws_ecs_cluster.ibrv.id
  task_definition = aws_ecs_task_definition.ibrv.arn
  desired_count   = var.desired_count
  launch_type     = "FARGATE"

  network_configuration {
    subnets          = aws_subnet.public[*].id
    security_groups  = [aws_security_group.ecs_tasks.id]
    assign_public_ip = true
  }

  load_balancer {
    target_group_arn = aws_lb_target_group.ibrv.arn
    container_name   = "ibrv-platform"
    container_port   = 8000
  }

  depends_on = [aws_lb_listener.http]
}
