variable "environment" {
  description = "The environment tag for Azure resources"
  type        = string
  default     = "unified-dev"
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
  default     = "unified-dev-rg"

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
  default     = "centralindia"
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
  default     = "unifieddev"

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
  description = "VM size for the always-on System node pool (default_node_pool). Hosts kube-system plus Kargo, ingress-nginx and the ARC controller/listeners 24/7. AMD for price/perf."
  default     = "Standard_D2as_v5" # 2 vCPU, 8 GiB (AMD EPYC)
}

variable "system_min_count" {
  description = "Minimum (and initial) node count of the autoscaled System pool"
  default     = 1
}

variable "system_max_count" {
  description = "Maximum node count of the autoscaled System pool"
  default     = 2
}

variable "main_vm_size" {
  description = "VM size for the main User node pool (the only workload pool). Changing it rotates the pool through tempmainpool and drains every node, so only change it in a planned window."
  default     = "Standard_D4as_v5" # 4 vCPU, 16 GiB (AMD EPYC)
}

variable "main_max_pods" {
  description = "max_pods for mainpool. Classic Azure CNI reserves max_pods + 1 subnet IPs per node, so keep it near real density (~22 pods/node on 2026-12-20). Changing it rotates the pool."
  default     = 50
}

variable "aks_main_address_prefixes" {
  description = "Address prefix of the mainpool subnet (inside vnet_address_space, clear of the aks and postgres subnets)"
  default     = ["10.0.16.0/20"]
}

variable "main_min_count" {
  description = "Cluster-autoscaler minimum for the main pool. Pods request ~34 vCPU / ~143 GiB (2026-12-20); a D4as_v5 has ~13.5 GiB allocatable, so the pool settles around 12-13 nodes."
  default     = 10
}

variable "main_max_count" {
  description = "Cluster-autoscaler maximum for the main pool. Bounded by the regional Standard DASv5 vCPU quota, shared with the runners pool (4 x D4as_v5) and other clusters in the subscription."
  default     = 16
}

variable "runners_vm_size" {
  description = "VM size for the ARC runner pool (3 runners of 1 CPU / 1 GiB request per node)"
  default     = "Standard_D4as_v5" # 4 vCPU, 16 GiB (AMD EPYC)
}

variable "runners_max_count" {
  description = "Maximum nodes of the scale-from-zero ARC runner pool. 0 disables the pool."
  default     = 4
}

variable "runners_os_disk_size_gb" {
  description = "OS disk size (GB) of runner nodes; dind image layers and build contexts live here"
  default     = 128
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
  description = "Allocated storage size in MB for the PostgreSQL Flexible Server. Must match the live server: storage can only grow, so a smaller value makes Terraform DELETE and recreate the server (data loss)."
  default     = "131072" # live value (grown from 65536 out of band)
}

variable "db_backup_retention_days" {
  description = "Number of days to retain PostgreSQL backups"
  default     = "7"
}

# ---- Scheduling (stop the cluster at night / start it in the morning) ----
variable "scheduled_node_pools" {
  description = "User node pools the schedule stops at night and starts in the morning. The System and runners pools stay up 24/7. Empty list = stop/start the whole cluster instead."
  type        = list(string)
  default     = ["mainpool"]
}

variable "scheduling" {
  description = "When true, create Azure Automation + runbook + schedules to stop the AKS cluster at night and start it in the morning. Cluster stop/start is used rather than draining the node pool to 0, because draining cannot satisfy the Elasticsearch PDBs."
  type        = bool
  default     = true
}

variable "subscription_id" {
  description = "Azure subscription ID (used by the scheduling runbook to select the context)"
  type        = string
  default     = "777e3e4b-0998-4759-adc2-e7b5b19a6b28"
}

variable "scale_up_time" {
  description = "Local wall-clock time (HH:MM) to start the cluster"
  type        = string
  default     = "08:30"
}

variable "scale_down_time" {
  description = "Local wall-clock time (HH:MM) to stop the cluster"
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
  description = "Days the start/stop schedules run on. Defaults to weekdays so the cluster stays stopped all weekend"
  type        = list(string)
  default     = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]
}



variable "saarthi_namespace" {
  description = "Kubernetes namespace of the Saarthi pod's ServiceAccount."
  type        = string
  default     = "saarthi"
}

variable "saarthi_service_account" {
  description = "Kubernetes ServiceAccount name the Saarthi pod runs as."
  type        = string
  default     = "saarthi"
}
