variable "vpc_cidr_block" {
  description = "VPC CIDR; public subnets are /+5 slices from index 0, private /+3 slices from index 2"
  type        = string
  default     = "10.0.0.0/16"

  validation {
    condition     = can(cidrhost(var.vpc_cidr_block, 0)) && tonumber(split("/", var.vpc_cidr_block)[1]) >= 16 && tonumber(split("/", var.vpc_cidr_block)[1]) <= 23
    error_message = "vpc_cidr_block must be a valid CIDR between /16 and /23 (public subnets are cut 5 bits smaller and AWS subnets must be /28 or larger)."
  }
}

variable "cluster_name" {
  description = "Cluster name, used in names and Kubernetes discovery tags"
  type        = string
}

variable "availability_zones" {
  description = "Availability zones; one public and one private subnet per zone"
  type        = list(string)
  default     = ["ap-south-1a", "ap-south-1b", "ap-south-1c"]

  validation {
    condition     = length(var.availability_zones) >= 1 && length(var.availability_zones) <= 6
    error_message = "availability_zones must list 1 to 6 zones (private subnets are 3-bit slices starting at slot 2, so at most 6 fit)."
  }
}

variable "flow_logs" {
  description = "Send VPC flow logs to CloudWatch (billed per GB)"
  type        = bool
  default     = false
}

variable "flow_logs_retention_days" {
  description = "CloudWatch retention for flow logs"
  type        = number
  default     = 30
}
