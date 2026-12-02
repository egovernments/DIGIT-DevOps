variable "environment" {
  description = "The environment tag for Azure resources"
  type        = string
  default     = "<environment>"
  validation {
    condition = (
      length(var.environment) >= 3 &&
      length(var.environment) <= 40 &&
      can(regex("^[a-z][a-z0-9-]*[a-z0-9]$", var.environment)) &&
      !can(regex("--", var.environment)) # no consecutive hyphens
    )
    error_message = <<EOT
Environment name must:
- Be 3 to 40 characters long
- Contain only lowercase letters, numbers, and hyphens
- Start with a lowercase letter
- Not start or end with a hyphen
- Not contain consecutive hyphens
EOT
  }
}

variable "resource_group" {
  description = "Azure Resource Group name"
  type        = string
  default     = "<resource_group>"

  validation {
    condition = (
      length(var.resource_group) >= 3 &&
      length(var.resource_group) <= 40 &&
      can(regex("^[a-z][a-z0-9-]*[a-z0-9]$", var.resource_group)) &&
      !can(regex("--", var.resource_group)) # no consecutive hyphens
    )
    error_message = <<EOT
Resource group name must:
- Be 3 to 40 characters long
- Contain only lowercase letters, numbers, and hyphens
- Start with a lowercase letter
- Not start or end with a hyphen
- Not contain consecutive hyphens
EOT
  }
}

variable "location" {
  description = "Azure region where resources will be deployed"
  default     = "<location>"
}

variable "db_extensions" {
  description = "Comma-separated PostgreSQL extensions to allow (azure.extensions), e.g. POSTGIS,UUID-OSSP"
  default     = ""
}

variable "db_version" {
  description = "PostgreSQL Flexible Server engine version"
  default     = "15"
}

variable "kubernetes_version" {
  description = "AKS version"
  default     = "1.35"
}

variable "db_user" {
  description = "Azure DB User name"
  type        = string
  default     = "<db_user>"

  validation {
    condition = (
      length(var.db_user) >= 3 &&
      length(var.db_user) <= 40 &&
      can(regex("^[a-z][a-z0-9-]*[a-z0-9]$", var.db_user)) &&
      !can(regex("--", var.db_user)) # no consecutive hyphens
    )
    error_message = <<EOT
DB User name must:
- Be 3 to 40 characters long
- Contain only lowercase letters & numbers
- Start with a lowercase letter
EOT
  }
}

variable "db_password" {
  description = "Azure DB password"
  type        = string

  validation {
    condition = (
    length(var.db_password) >= 6 &&
    length(var.db_password) <= 16 &&
    can(regex("^[a-z][a-zA-Z0-9@#]*$", var.db_password))
    )
    error_message = <<EOT
DB password must:
- Be 6 to 16 characters long
- Start with a lowercase letter
- Use only letters, numbers, and @ or # (no other symbols)
EOT
  }
}


variable "vnet_address_space" {
  description = "CIDR range for the Azure virtual network"
  default     = ["10.0.0.0/16"]
}

variable "aks_address_prefixes" {
  description = "CIDR range for the AKS subnet"
  default     = ["10.0.0.0/21"]
}

variable "postgres_address_prefixes" {
  description = "CIDR range for the PostgreSQL subnet"
  default     = ["10.0.8.0/21"]
}

# ---- Node pools ----
variable "system_vm_size" {
  description = "VM size for the small always-on System node pool (default_node_pool)"
  default     = "Standard_B2s" # 2 vCPU, 4 GiB
}

variable "system_node_count" {
  description = "Number of nodes in the always-on System node pool"
  default     = 1
}

variable "main_vm_size" {
  description = "VM size for the main User node pool that runs workloads"
  default     = "Standard_D4s_v3" # 4 vCPU, 16 GiB
}

variable "node_count" {
  description = "Desired number of nodes in the main User node pool (morning scale-up target)"
  default     = 3
}

variable "os_disk_size_gb" {
  description = "OS disk size in GB for AKS worker nodes"
  default     = 64
}

variable "db_sku_name" {
  description = "SKU name for the Azure PostgreSQL Flexible Server"
  default     = "B_Standard_B2ms"
}

variable "db_storage_mb" {
  description = "Allocated storage size in MB for the PostgreSQL Flexible Server"
  default     = "65536"
}

variable "db_backup_retention_days" {
  description = "Number of days to retain PostgreSQL backups"
  default     = "7"
}

# ---- Scheduling (night scale-to-0 / morning scale-up of the main node pool) ----
variable "scheduling" {
  description = "When true, create Azure Automation + runbook + schedules to scale the main node pool to 0 at night and up to node_count in the morning"
  type        = bool
  default     = true
}

variable "subscription_id" {
  description = "Azure subscription ID (used by the scheduling runbook to select the context)"
  type        = string
  default     = "777e3e4b-0998-4759-adc2-e7b5b19a6b28"
}

variable "scale_up_time" {
  description = "Local wall-clock time (HH:MM) to scale the main node pool UP to node_count"
  type        = string
  default     = "08:30"
}

variable "scale_down_time" {
  description = "Local wall-clock time (HH:MM) to scale the main node pool DOWN to 0"
  type        = string
  default     = "21:00"
}

variable "schedule_timezone" {
  description = "IANA timezone the schedules run in (e.g. Asia/Kolkata)"
  type        = string
  default     = "Asia/Kolkata"
}

variable "schedule_utc_offset" {
  description = "UTC offset of schedule_timezone, used to build the first run time (e.g. +05:30 for IST)"
  type        = string
  default     = "+05:30"
}

variable "schedule_week_days" {
  description = "Days the scale up/down schedules run on. Defaults to weekdays so nodes stay down all weekend"
  type        = list(string)
  default     = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]
}

# ---- egov-filestore blob storage ----
variable "filestore_storage_account_name" {
  description = "Globally-unique Azure Storage Account name for egov-filestore blob storage (separate from the Terraform-state account). Holds the private 'filestore' container and the public 'public-assets' container."
  type        = string
  default     = "<filestore_storage_account_name>"
  validation {
    condition = (
      length(var.filestore_storage_account_name) >= 3 &&
      length(var.filestore_storage_account_name) <= 24 &&
      can(regex("^[a-z0-9]+$", var.filestore_storage_account_name))
    )
    error_message = <<EOT
Filestore storage account name must follow Azure naming rules:
- Be 3 to 24 characters long
- Contain only lowercase letters and numbers (no hyphens, underscores or uppercase)
- Be globally unique across all of Azure
EOT
  }
}

variable "filestore_namespace" {
  description = "Kubernetes namespace the egov-filestore secret is created in"
  type        = string
  default     = "egov"
}

variable "filestore_container_name" {
  description = "Private blob container egov-filestore reads/writes (maps to FIXED_CONTAINER_NAME in the chart)"
  type        = string
  default     = "filestore"
}

variable "public_assets_container_name" {
  description = "Public (anonymous blob read) container for public assets"
  type        = string
  default     = "public-assets"
}

# ---------------------------------------------------------------------------
# Optional security hardening. Defaults keep existing clusters unchanged.
# ---------------------------------------------------------------------------

# CIDRs allowed to reach the AKS API server, e.g. ["203.0.113.10/32"].
# Empty = reachable from anywhere (current behaviour). Whoever runs Terraform,
# helmfile or kubectl (including CI runners) must be inside these ranges.
variable "api_server_authorized_ip_ranges" {
  description = "CIDRs allowed to reach the AKS API server. Empty = unrestricted."
  type        = list(string)
  default     = []
}

# Network policy engine: "calico", "azure" or "cilium" (cilium also needs
# the Cilium dataplane). null = none (current behaviour). Enabling it on an
# existing cluster reimages all node pools - plan a maintenance window.
variable "network_policy" {
  description = "AKS network policy engine (calico/azure/cilium). null = none."
  type        = string
  default     = null
}

# Log Analytics workspace resource ID for AKS Container Insights, e.g.
# "/subscriptions/<sub>/resourceGroups/<rg>/providers/Microsoft.OperationalInsights/workspaces/<name>".
# null = no Azure Monitor agent (current behaviour). Ingestion is billed per GB.
variable "log_analytics_workspace_id" {
  description = "Log Analytics workspace ID for AKS Container Insights. null = off."
  type        = string
  default     = null
}
