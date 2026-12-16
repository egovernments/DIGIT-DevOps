variable "environment" {
  description = "Environment name, used in resource names and tags"
  type        = string
}

variable "resource_group" {
  description = "Resource group name"
  type        = string
}

variable "location" {
  description = "Azure region"
  type        = string
}

variable "subscription_id" {
  description = "Subscription ID passed to the runbook"
  type        = string
}

variable "aks_cluster_id" {
  description = "AKS cluster resource ID (scope of the AKS role assignment)"
  type        = string
}

variable "aks_cluster_name" {
  description = "AKS cluster name passed to the runbook"
  type        = string
}

# Unused since the runbook switched to cluster stop/start; root still passes it.
# tflint-ignore: terraform_unused_declarations
variable "node_pool_name" {
  description = "Not used since the runbook stops/starts the whole cluster; kept so the caller keeps working"
  type        = string
}

variable "aks_subnet_id" {
  description = "Subnet of the main node pool (scope of the subnets/join role assignment)"
  type        = string
}

# Unused since the runbook switched to cluster stop/start; root still passes it.
# tflint-ignore: terraform_unused_declarations
variable "desired_count" {
  description = "Not used since the runbook stops/starts the whole cluster; kept so the caller keeps working"
  type        = number
}

variable "scale_up_time" {
  description = "Morning start time, local HH:MM"
  type        = string

  validation {
    condition     = can(regex("^([01][0-9]|2[0-3]):[0-5][0-9]$", var.scale_up_time))
    error_message = "scale_up_time must be HH:MM (24h), e.g. 08:30."
  }
}

variable "scale_down_time" {
  description = "Evening stop time, local HH:MM"
  type        = string

  validation {
    condition     = can(regex("^([01][0-9]|2[0-3]):[0-5][0-9]$", var.scale_down_time))
    error_message = "scale_down_time must be HH:MM (24h), e.g. 08:30."
  }
}

variable "schedule_timezone" {
  description = "IANA timezone of the schedules, e.g. Asia/Kolkata"
  type        = string
}

variable "schedule_utc_offset" {
  description = "UTC offset matching the timezone, e.g. +05:30"
  type        = string

  validation {
    condition     = can(regex("^[+-][0-9]{2}:[0-9]{2}$", var.schedule_utc_offset))
    error_message = "schedule_utc_offset must look like +05:30."
  }
}

variable "schedule_week_days" {
  description = "Days the schedules run on"
  type        = list(string)
}
