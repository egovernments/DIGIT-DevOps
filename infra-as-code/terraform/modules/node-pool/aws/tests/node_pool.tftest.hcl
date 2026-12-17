# Unit tests for modules/node-pool/aws. Mocked provider: no AWS account or
# credentials needed, nothing is created. Run: terraform init -backend=false && terraform test

mock_provider "aws" {
  override_data {
    target = data.aws_ami.eks_worker
    values = {
      id = "ami-0123456789abcdef0"
    }
  }
}

variables {
  cluster_name            = "ci"
  node_group_name         = "ci-spot"
  subnet                  = ["subnet-aaa", "subnet-bbb"]
  kubernetes_version      = "1.35"
  security_groups         = ["sg-123"]
  node_group_max_size     = 4
  node_group_desired_size = 2
}

run "spot_node_group" {
  command = plan

  assert {
    condition     = aws_eks_node_group.ng.capacity_type == "SPOT"
    error_message = "Node group must use spot capacity."
  }
  assert {
    condition = (
      aws_eks_node_group.ng.scaling_config[0].min_size == 1 &&
      aws_eks_node_group.ng.scaling_config[0].desired_size == 2 &&
      aws_eks_node_group.ng.scaling_config[0].max_size == 4
    )
    error_message = "Scaling must be min 1, desired/max from the inputs."
  }
  assert {
    condition     = toset(aws_eks_node_group.ng.subnet_ids) == toset(["subnet-aaa", "subnet-bbb"])
    error_message = "Node group must use the given subnets."
  }
}

run "dedicated_taint_and_labels" {
  command = plan

  assert {
    condition = alltrue([
      for t in aws_eks_node_group.ng.taint : t.key == "dedicated" && t.value == "ci-spot" && t.effect == "NO_SCHEDULE"
    ])
    error_message = "Nodes must carry the dedicated=<node_group_name>:NoSchedule taint."
  }
  assert {
    condition     = aws_eks_node_group.ng.labels["lifecycle"] == "spot"
    error_message = "Nodes must be labelled lifecycle=spot."
  }
}

run "worker_role_policies" {
  command = plan

  assert {
    condition = alltrue([
      aws_iam_role_policy_attachment.worker_nodes_AmazonEKSWorkerNodePolicy.policy_arn == "arn:aws:iam::aws:policy/AmazonEKSWorkerNodePolicy",
      aws_iam_role_policy_attachment.worker_nodes_AmazonEKS_CNI_Policy.policy_arn == "arn:aws:iam::aws:policy/AmazonEKS_CNI_Policy",
      aws_iam_role_policy_attachment.worker_nodes_AmazonEC2ContainerRegistryReadOnly.policy_arn == "arn:aws:iam::aws:policy/AmazonEC2ContainerRegistryReadOnly",
    ])
    error_message = "Worker role must have exactly the three standard EKS worker policies."
  }
  assert {
    condition     = jsondecode(aws_iam_role.ec2_iam.assume_role_policy).Statement[0].Principal.Service == "ec2.amazonaws.com"
    error_message = "Worker role must only be assumable by EC2."
  }
}

run "launch_template" {
  command = plan

  assert {
    condition     = aws_launch_template.launch_template.image_id == "ami-0123456789abcdef0" && aws_launch_template.launch_template.ebs_optimized == "true"
    error_message = "Launch template must use the EKS worker AMI and be EBS-optimized."
  }
  assert {
    condition     = strcontains(base64decode(aws_launch_template.launch_template.user_data), "/etc/eks/bootstrap.sh \"ci\"")
    error_message = "User data must bootstrap the node into the cluster."
  }
  assert {
    condition     = aws_launch_template.launch_template.block_device_mappings[0].ebs[0].volume_size == 50
    error_message = "Root volume must be 50 GB."
  }
}

run "rejects_zero_desired_nodes" {
  command = plan

  variables {
    node_group_desired_size = 0
  }

  expect_failures = [var.node_group_desired_size]
}
