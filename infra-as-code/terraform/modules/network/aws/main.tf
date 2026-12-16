#
# VPC Resources
#  * VPC
#  * Subnets
#  * Internet Gateway
#  * Route Table
#
# AWS-0178: VPC flow logs are opt-in (var.flow_logs) because CloudWatch ingestion
# is billed per GB; see the aws_flow_log resource at the end of this file.
#trivy:ignore:AWS-0178
resource "aws_vpc" "vpc" {
  cidr_block           = var.vpc_cidr_block
  enable_dns_support   = true
  enable_dns_hostnames = true

  tags = (tomap({
    Name                                        = var.cluster_name
    "KubernetesCluster"                         = var.cluster_name
    "kubernetes.io/cluster/${var.cluster_name}" = "shared"
  }))
}

resource "aws_subnet" "public_subnet" {
  count = length(var.availability_zones)

  availability_zone = var.availability_zones[count.index]
  cidr_block        = cidrsubnet(var.vpc_cidr_block, 5, count.index)
  vpc_id            = aws_vpc.vpc.id

  tags = (tomap({
    Name                                        = "utility-${var.availability_zones[count.index]}-${var.cluster_name}"
    "kubernetes.io/cluster/${var.cluster_name}" = "shared"
    "kubernetes.io/role/elb"                    = 1
    "SubnetType"                                = "Utility"
    "KubernetesCluster"                         = var.cluster_name
  }))
}

resource "aws_subnet" "private_subnet" {
  count = length(var.availability_zones)

  availability_zone = var.availability_zones[count.index]
  cidr_block        = cidrsubnet(var.vpc_cidr_block, 3, 2 + count.index)
  vpc_id            = aws_vpc.vpc.id

  tags = (tomap({
    "Name"                                      = "${var.availability_zones[count.index]}-${var.cluster_name}"
    "kubernetes.io/cluster/${var.cluster_name}" = "shared"
    "kubernetes.io/role/internal-elb"           = 1
    "SubnetType"                                = "Private"
    "KubernetesCluster"                         = var.cluster_name
    "karpenter.sh/discovery"                    = var.cluster_name
  }))
}

resource "aws_internet_gateway" "internet_gateway" {
  vpc_id = aws_vpc.vpc.id

  tags = (tomap({
    "Name"                                      = var.cluster_name
    "kubernetes.io/cluster/${var.cluster_name}" = "shared"
    "KubernetesCluster"                         = var.cluster_name
  }))
}

resource "aws_route_table" "public_route_table" {
  vpc_id = aws_vpc.vpc.id

  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.internet_gateway.id
  }

  tags = (tomap({
    "Name"                                      = "public-${var.cluster_name}-rtb"
    "kubernetes.io/cluster/${var.cluster_name}" = "shared"
    "KubernetesCluster"                         = var.cluster_name
  }))
}

resource "aws_route_table_association" "public" {
  count = length(aws_subnet.public_subnet[*].id)

  subnet_id      = aws_subnet.public_subnet[count.index].id
  route_table_id = aws_route_table.public_route_table.id
}

resource "aws_eip" "eip" {
  domain     = "vpc"
  depends_on = [aws_internet_gateway.internet_gateway]

  tags = (tomap({
    "Name"                                      = "eip-${var.cluster_name}"
    "kubernetes.io/cluster/${var.cluster_name}" = "shared"
    "KubernetesCluster"                         = var.cluster_name
  }))

}

resource "aws_nat_gateway" "nat" {
  allocation_id = aws_eip.eip.id
  subnet_id     = element(aws_subnet.public_subnet[*].id, 0)

  depends_on = [aws_internet_gateway.internet_gateway]

  tags = (tomap({
    "Name"                                      = "nat-gw-${var.cluster_name}"
    "kubernetes.io/cluster/${var.cluster_name}" = "shared"
    "KubernetesCluster"                         = var.cluster_name
  }))
}


resource "aws_route_table" "private_route_table" {
  vpc_id = aws_vpc.vpc.id

  route {
    cidr_block     = "0.0.0.0/0"
    nat_gateway_id = aws_nat_gateway.nat.id
  }

  tags = (tomap({
    "Name"                                      = "private-${var.cluster_name}-rtb"
    "kubernetes.io/cluster/${var.cluster_name}" = "shared"
    "KubernetesCluster"                         = var.cluster_name
  }))
}

resource "aws_route_table_association" "private" {
  count = length(aws_subnet.private_subnet[*].id)

  subnet_id      = aws_subnet.private_subnet[count.index].id
  route_table_id = aws_route_table.private_route_table.id
}

resource "aws_security_group" "rds_db_sg" {
  name        = "db-${var.cluster_name}"
  description = "RDS Database security group"
  vpc_id      = aws_vpc.vpc.id

  tags = (tomap({
    "Name"              = "db-${var.cluster_name}"
    "KubernetesCluster" = var.cluster_name
  }))
}

# ---------------------------------------------------------------------------
# Optional VPC flow logs -> CloudWatch Logs (var.flow_logs, default off)
# ---------------------------------------------------------------------------
resource "aws_cloudwatch_log_group" "flow_logs" {
  count             = var.flow_logs ? 1 : 0
  name              = "/aws/vpc/${var.cluster_name}/flow-logs"
  retention_in_days = var.flow_logs_retention_days
}

data "aws_iam_policy_document" "flow_logs_assume" {
  count = var.flow_logs ? 1 : 0
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["vpc-flow-logs.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "flow_logs" {
  count              = var.flow_logs ? 1 : 0
  name               = "${var.cluster_name}-vpc-flow-logs"
  assume_role_policy = data.aws_iam_policy_document.flow_logs_assume[0].json
}

resource "aws_iam_role_policy" "flow_logs" {
  count = var.flow_logs ? 1 : 0
  name  = "write-flow-logs"
  role  = aws_iam_role.flow_logs[0].id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect = "Allow"
      Action = [
        "logs:CreateLogStream",
        "logs:PutLogEvents",
        "logs:DescribeLogGroups",
        "logs:DescribeLogStreams"
      ]
      Resource = "${aws_cloudwatch_log_group.flow_logs[0].arn}:*"
    }]
  })
}

resource "aws_flow_log" "vpc" {
  count           = var.flow_logs ? 1 : 0
  vpc_id          = aws_vpc.vpc.id
  traffic_type    = "ALL"
  iam_role_arn    = aws_iam_role.flow_logs[0].arn
  log_destination = aws_cloudwatch_log_group.flow_logs[0].arn
}
