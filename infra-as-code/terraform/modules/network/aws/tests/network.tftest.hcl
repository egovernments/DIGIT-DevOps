# Unit tests for modules/network/aws. Mocked provider: no AWS account or
# credentials needed, nothing is created. Run: terraform init -backend=false && terraform test

mock_provider "aws" {}

variables {
  cluster_name       = "ci"
  vpc_cidr_block     = "10.0.0.0/16"
  availability_zones = ["ap-south-1a", "ap-south-1b", "ap-south-1c"]
}

run "vpc" {
  command = plan

  assert {
    condition     = aws_vpc.vpc.cidr_block == "10.0.0.0/16" && aws_vpc.vpc.enable_dns_hostnames == true && aws_vpc.vpc.enable_dns_support == true
    error_message = "VPC must use the given CIDR with DNS support and hostnames on."
  }
}

run "subnet_layout" {
  command = plan

  assert {
    condition     = length(aws_subnet.public_subnet) == 3 && length(aws_subnet.private_subnet) == 3
    error_message = "One public and one private subnet per availability zone."
  }
  assert {
    condition     = [for s in aws_subnet.public_subnet : s.cidr_block] == ["10.0.0.0/21", "10.0.8.0/21", "10.0.16.0/21"]
    error_message = "Public subnets must be the first /21s of the VPC."
  }
  assert {
    condition     = [for s in aws_subnet.private_subnet : s.cidr_block] == ["10.0.64.0/19", "10.0.96.0/19", "10.0.128.0/19"]
    error_message = "Private subnets must be the /19s starting at the third block."
  }
}

run "kubernetes_discovery_tags" {
  command = plan

  assert {
    condition     = alltrue([for s in aws_subnet.private_subnet : s.tags["kubernetes.io/role/internal-elb"] == "1" && s.tags["karpenter.sh/discovery"] == "ci"])
    error_message = "Private subnets must be tagged for internal ELBs and Karpenter discovery."
  }
  assert {
    condition     = alltrue([for s in aws_subnet.public_subnet : s.tags["kubernetes.io/role/elb"] == "1"])
    error_message = "Public subnets must be tagged for internet-facing ELBs."
  }
}

run "routes_and_db_sg" {
  command = plan

  assert {
    condition     = alltrue([for r in aws_route_table.public_route_table.route : r.cidr_block == "0.0.0.0/0"])
    error_message = "Public route table must route 0.0.0.0/0 to the internet gateway."
  }
  assert {
    condition     = aws_security_group.rds_db_sg.name == "db-ci"
    error_message = "DB security group must be db-<cluster_name>."
  }
}

run "rejects_invalid_cidr" {
  command = plan

  variables {
    vpc_cidr_block = "10.0.0.0"
  }

  expect_failures = [var.vpc_cidr_block]
}
