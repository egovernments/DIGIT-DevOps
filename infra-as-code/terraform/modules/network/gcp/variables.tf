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

  validation {
    condition     = can(cidrhost(var.public_subnet_cidr, 0))
    error_message = "public_subnet_cidr must be a valid CIDR."
  }
}

variable "private_subnet_name" {
  description = "Private subnet name"
  type        = string
}

variable "private_subnet_cidr" {
  description = "Private subnet CIDR"
  type        = string

  validation {
    condition     = can(cidrhost(var.private_subnet_cidr, 0))
    error_message = "private_subnet_cidr must be a valid CIDR."
  }
}

# Not used by any resource yet; kept because the gcp root passes it.
# tflint-ignore: terraform_unused_declarations
variable "tags" {
  description = "Labels (currently unused)"
  type        = map(string)
  default     = {}
}

variable "project_id" {
  description = "GCP project ID (used by the peering cleanup on destroy)"
  type        = string
}

variable "force_peering_cleanup" {
  description = "Re-run the peering cleanup trigger on every apply"
  type        = bool
  default     = false
}

variable "flow_logs" {
  description = "Enable subnet flow logs (billed per GB)"
  type        = bool
  default     = false
}

variable "flow_logs_sampling" {
  description = "Flow log sampling rate, 0 to 1"
  type        = number
  default     = 0.5

  validation {
    condition     = var.flow_logs_sampling >= 0 && var.flow_logs_sampling <= 1
    error_message = "flow_logs_sampling must be between 0 and 1."
  }
}

variable "flow_logs_metadata" {
  description = "Flow log metadata setting"
  type        = string
  default     = "INCLUDE_ALL_METADATA"
}
