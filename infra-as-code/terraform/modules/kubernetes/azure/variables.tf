variable "name" {
  description = "AKS cluster name (also the DNS prefix)"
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

variable "environment" {
  description = "Environment name, used in tags"
  type        = string
}

variable "vnet_subnet_id" {
  description = "Subnet ID for both node pools"
  type        = string
}

variable "os_disk_size_gb" {
  description = "OS disk size in GB for every node"
  type        = number
}

variable "kubernetes_version" {
  description = "Kubernetes version, e.g. 1.35"
  type        = string
}

# Small always-on System node pool (default_node_pool)
variable "system_vm_size" {
  description = "VM size of the always-on system pool"
  type        = string
}

variable "system_node_count" {
  description = "Node count of the system pool (never 0)"
  type        = number

  validation {
    condition     = var.system_node_count >= 1
    error_message = "system_node_count must be at least 1: AKS needs a running System node."
  }
}

# Main User node pool that runs workloads (scaled 0 <-> desired by the schedule)
variable "main_vm_size" {
  description = "VM size of the main user pool"
  type        = string
}

variable "main_node_count" {
  description = "Node count of the main user pool"
  type        = number

  validation {
    condition     = var.main_node_count >= 0
    error_message = "main_node_count cannot be negative."
  }
}

# Optional hardening (defaults keep existing clusters unchanged)
variable "api_server_authorized_ip_ranges" {
  description = "CIDRs allowed to reach the API server; empty = unrestricted"
  type        = list(string)
  default     = []
}

variable "network_policy" {
  description = "AKS network policy (azure, calico or cilium); null = none"
  type        = string
  default     = null

  validation {
    condition     = var.network_policy == null ? true : contains(["azure", "calico", "cilium"], var.network_policy)
    error_message = "network_policy must be null, azure, calico or cilium."
  }
}

variable "log_analytics_workspace_id" {
  description = "Log Analytics workspace for Container Insights; null = off"
  type        = string
  default     = null
}
