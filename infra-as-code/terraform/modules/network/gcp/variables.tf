variable "region" {
  description = "GCP region"
  type        = string
}

variable "vpc_name" {
  description = "VPC network name"
  type        = string
}

variable "public_subnet_name" {
  description = "Public subnet name"
  type        = string
}

variable "public_subnet_cidr" {
  description = "Public subnet CIDR"
  type        = string
}

variable "private_subnet_name" {
  description = "Private subnet name"
  type        = string
}

variable "private_subnet_cidr" {
  description = "Private subnet CIDR"
  type        = string
}

# Kept for backward compatibility with callers that pass it.
# tflint-ignore: terraform_unused_declarations
variable "tags" {
  description = "Not used by any resource; kept so existing callers keep working"
  type        = any
}

variable "project_id" {
  description = "GCP project ID (used by the peering cleanup on destroy)"
  type        = string
}

variable "force_peering_cleanup" {
  description = "Re-run the gcloud peering cleanup on every apply"
  type        = bool
}

variable "flow_logs" {
  description = "Enable VPC flow logs on both subnets"
  type        = bool
  default     = false
}

variable "flow_logs_sampling" {
  description = "Flow log sampling rate (0-1)"
  type        = number
  default     = 0.5
}

variable "flow_logs_metadata" {
  description = "Flow log metadata setting"
  type        = string
  default     = "INCLUDE_ALL_METADATA"
}
