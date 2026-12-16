variable "environment" {
  description = "Environment name, used in resource names"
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

# From the kubernetes module
variable "aks_cluster_id" {
  description = "AKS cluster ID (scope of the AKS Contributor role)"
  type        = string
}

variable "aks_cluster_name" {
  description = "AKS cluster name passed to the runbook"
  type        = string
}

variable "node_pool_name" {
  description = "Node pool the runbook scales"
  type        = string
}

# Subnet the main node pool is attached to (needed for subnets/join permission)
variable "aks_subnet_id" {
  description = "AKS subnet ID (scope of the Network Contributor role)"
  type        = string
}

# Morning target for the main node pool
variable "desired_count" {
  description = "Node count set by the morning scale-up"
  type        = number

  validation {
    condition     = var.desired_count >= 1
    error_message = "desired_count must be at least 1, otherwise scale-up would leave the pool empty."
  }
}

# Schedule times (local wall-clock, HH:MM) and timezone
variable "scale_up_time" {
  description = "Morning scale-up time, HH:MM"
  type        = string

  validation {
    condition     = can(regex("^([01][0-9]|2[0-3]):[0-5][0-9]$", var.scale_up_time))
    error_message = "scale_up_time must be HH:MM (24h)."
  }
}

variable "scale_down_time" {
  description = "Evening scale-down time, HH:MM"
  type        = string

  validation {
    condition     = can(regex("^([01][0-9]|2[0-3]):[0-5][0-9]$", var.scale_down_time))
    error_message = "scale_down_time must be HH:MM (24h)."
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
    error_message = "schedule_utc_offset must look like +05:30 or -04:00."
  }
}

# Days the schedules run on (weekdays only -> down over the weekend)
variable "schedule_week_days" {
  description = "Days the schedules run on"
  type        = list(string)
}
