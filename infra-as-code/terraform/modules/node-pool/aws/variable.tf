variable "cluster_name" {
  description = "EKS cluster name"
  type        = string
}

variable "node_group_name" {
  description = "Node group name"
  type        = string
}

variable "subnet" {
  description = "Subnet IDs for the node group"
  type        = list(string)
}

variable "instance_types" {
  description = "Spot instance types"
  type        = list(string)
  default     = ["r5a.large", "r5ad.large", "r5d.large", "t3a.xlarge", "m4.xlarge"]
}

variable "kubernetes_version" {
  description = "Kubernetes version used to pick the EKS worker AMI"
  type        = string
}

variable "security_groups" {
  description = "Security groups for the node network interface"
  type        = list(string)
}

variable "node_group_max_size" {
  description = "Maximum nodes"
  type        = number

  validation {
    condition     = var.node_group_max_size >= 1
    error_message = "node_group_max_size must be at least 1 (min_size is fixed at 1)."
  }
}

variable "node_group_desired_size" {
  description = "Desired nodes"
  type        = number

  validation {
    condition     = var.node_group_desired_size >= 1
    error_message = "node_group_desired_size must be at least 1 (min_size is fixed at 1)."
  }
}
