# Unit tests for modules/network/aws. Mocked provider: no AWS account or
# credentials needed, nothing is created. Run: terraform init -backend=false && terraform test

mock_provider "aws" {
  override_data {
    target = data.aws_iam_policy_document.flow_logs_assume
    values = {
      json = "{\"Version\":\"2012-10-17\",\"Statement\":[]}"
    }
  }
}

variables {
  vpc_cidr_block     = "10.30.0.0/16"
  cluster_name       = "ci"
  availability_zones = ["ap-south-1a", "ap-south-1b"]
}

run "vpc" {
  command = plan

  assert {
    condition     = aws_vpc.vpc.cidr_block == "10.30.0.0/16"
    error_message = "VPC must use vpc_cidr_block."
  }
  assert {
    condition     = aws_vpc.vpc.enable_dns_support == true && aws_vpc.vpc.enable_dns_hostnames == true
    error_message = "DNS support and hostnames must be on (EKS and RDS endpoints need them)."
  }
}

run "subnet_layout" {
  command = plan

  assert {
    condition     = length(aws_subnet.public_subnet) == 2 && length(aws_subnet.private_subnet) == 2
    error_message = "One public and one private subnet per availability zone."
  }
  assert {
    condition     = [for s in aws_subnet.public_subnet : s.cidr_block] == ["10.30.0.0/21", "10.30.8.0/21"]
    error_message = "Public subnets must be /21 slices from the start of the VPC."
  }
  assert {
    condition     = [for s in aws_subnet.private_subnet : s.cidr_block] == ["10.30.64.0/19", "10.30.96.0/19"]
    error_message = "Private subnets must be /19 slices starting at 10.30.64.0 (no overlap with public)."
  }
  assert {
    condition     = tolist([for s in aws_subnet.private_subnet : s.availability_zone]) == var.availability_zones
    error_message = "Private subnets must be spread over the given zones in order."
  }
}

run "private_subnets_not_public" {
  command = plan

  assert {
    condition     = alltrue([for s in aws_subnet.private_subnet : s.map_public_ip_on_launch != true])
    error_message = "Instances in private subnets must not get public IPs."
  }
  assert {
    condition = alltrue([
      for r in aws_route_table.private_route_table.route : r.cidr_block == "0.0.0.0/0" && (r.gateway_id == null || r.gateway_id == "")
    ])
    error_message = "Private route table must not route to the internet gateway (egress goes through NAT)."
  }
}

run "kubernetes_discovery_tags" {
  command = plan

  assert {
    condition     = alltrue([for s in aws_subnet.public_subnet : s.tags["kubernetes.io/role/elb"] == "1"])
    error_message = "Public subnets must be tagged for internet-facing load balancers."
  }
  assert {
    condition     = alltrue([for s in aws_subnet.private_subnet : s.tags["kubernetes.io/role/internal-elb"] == "1" && s.tags["karpenter.sh/discovery"] == "ci"])
    error_message = "Private subnets must be tagged for internal load balancers and Karpenter discovery."
  }
}

run "flow_logs_off_by_default" {
  command = plan

  assert {
    condition     = length(aws_flow_log.vpc) == 0 && length(aws_cloudwatch_log_group.flow_logs) == 0
    error_message = "Flow logs must be opt-in (CloudWatch is billed per GB)."
  }
}

run "flow_logs_on" {
  command = plan

  variables {
    flow_logs                = true
    flow_logs_retention_days = 14
  }

  assert {
    condition     = aws_flow_log.vpc[0].traffic_type == "ALL"
    error_message = "Flow logs must capture all traffic."
  }
  assert {
    condition     = aws_cloudwatch_log_group.flow_logs[0].retention_in_days == 14 && aws_cloudwatch_log_group.flow_logs[0].name == "/aws/vpc/ci/flow-logs"
    error_message = "Log group name/retention must follow the inputs."
  }
}

run "rejects_too_small_vpc" {
  command = plan

  variables {
    vpc_cidr_block = "10.30.0.0/24"
  }

  expect_failures = [var.vpc_cidr_block]
}

run "rejects_invalid_cidr" {
  command = plan

  variables {
    vpc_cidr_block = "10.300.0.0/16"
  }

  expect_failures = [var.vpc_cidr_block]
}

run "rejects_too_many_zones" {
  command = plan

  variables {
    availability_zones = ["a", "b", "c", "d", "e", "f", "g"]
  }

  expect_failures = [var.availability_zones]
}
