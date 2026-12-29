# Dedicated Ibrv Deployment Cell VPC (Separate blast radius from MSIV Core accounts)

data "aws_availability_zones" "available" {
  state = "available"
}

resource "aws_vpc" "ibrv_cell" {
  cidr_block           = "10.42.0.0/16"
  enable_dns_support   = true
  enable_dns_hostnames = true

  tags = {
    Name = "${var.project_prefix}-${var.cell_id}-vpc"
  }
}

resource "aws_internet_gateway" "ibrv_igw" {
  vpc_id = aws_vpc.ibrv_cell.id

  tags = {
    Name = "${var.project_prefix}-${var.cell_id}-igw"
  }
}

resource "aws_subnet" "public" {
  count                   = 2
  vpc_id                  = aws_vpc.ibrv_cell.id
  cidr_block              = cidrsubnet(aws_vpc.ibrv_cell.cidr_block, 8, count.index + 1)
  availability_zone       = data.aws_availability_zones.available.names[count.index]
  map_public_ip_on_launch = true

  tags = {
    Name = "${var.project_prefix}-${var.cell_id}-pub-${count.index + 1}"
  }
}

resource "aws_route_table" "public" {
  vpc_id = aws_vpc.ibrv_cell.id

  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.ibrv_igw.id
  }

  tags = {
    Name = "${var.project_prefix}-${var.cell_id}-pub-rt"
  }
}

resource "aws_route_table_association" "public" {
  count          = 2
  subnet_id      = aws_subnet.public[count.index].id
  route_table_id = aws_route_table.public.id
}

# ALB Security Group (Edge ingress)
resource "aws_security_group" "alb" {
  name        = "${var.project_prefix}-${var.environment}-alb-sg"
  description = "Allow HTTP inbound to Ibrv Edge ALB"
  vpc_id      = aws_vpc.ibrv_cell.id

  ingress {
    description = "HTTP inbound"
    from_port   = 80
    to_port     = 80
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }

  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

# ECS Fargate Security Group (strictly accepts port 8000 from ALB only)
resource "aws_security_group" "ecs_tasks" {
  name        = "${var.project_prefix}-${var.environment}-ecs-sg"
  description = "Allow Ibrv container port 8000 strictly from ALB"
  vpc_id      = aws_vpc.ibrv_cell.id

  ingress {
    description     = "From Ibrv Edge ALB only"
    from_port       = 8000
    to_port         = 8000
    protocol        = "tcp"
    security_groups = [aws_security_group.alb.id]
  }

  egress {
    description = "HTTPS egress to Amazon Bedrock, S3, DynamoDB, KMS, and MSIV Sandbox APIs"
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}
