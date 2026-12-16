variable "project_id" {
  description = "GCP project ID (used for the Workload Identity pool)"
  type        = string
}

variable "cluster_name" {
  description = "GKE cluster name"
  type        = string
}

variable "zone" {
  description = "Zone for the cluster and node pool"
  type        = string
}

variable "k8s_version" {
  description = "GKE version, e.g. 1.35.8-gke.1225000"
  type        = string
}

variable "node_machine_type" {
  description = "Machine type of the nodes"
  type        = string
}

variable "desired_node_count" {
  description = "Initial node count of the node pool"
  type        = number
}

variable "min_node_count" {
  description = "Autoscaler minimum nodes"
  type        = number

  validation {
    condition     = var.min_node_count >= 0
    error_message = "min_node_count cannot be negative."
  }
}

variable "max_node_count" {
  description = "Autoscaler maximum nodes"
  type        = number

  validation {
    condition     = var.max_node_count >= 1
    error_message = "max_node_count must be at least 1."
  }
}

variable "node_disk_size_gb" {
  description = "Boot disk size in GB"
  type        = number
}

variable "vpc_id" {
  description = "VPC network ID"
  type        = string
}

variable "subnet_id" {
  description = "Subnetwork name for the cluster"
  type        = string
}

variable "cluster_resource_labels" {
  description = "Labels on the cluster resource"
  type        = map(string)
}

variable "node_disk_type" {
  description = "Boot disk type"
  type        = string
  default     = "pd-standard"
}

variable "boot_disk_kms_key" {
  description = "KMS key for boot disk encryption; null = Google-managed"
  type        = string
  default     = null
}

variable "master_authorized_networks" {
  description = "CIDRs allowed to reach the control plane; empty = unrestricted"
  type        = list(string)
  default     = []
}

variable "network_policy_enabled" {
  description = "Enable Calico network policy (recreates nodes)"
  type        = bool
  default     = false
}

variable "node_service_account" {
  description = "Node service account email; null = Compute Engine default"
  type        = string
  default     = null
}
