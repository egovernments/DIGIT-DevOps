variable "project_id" {
  description = "GCP project ID (used for the Workload Identity pool)"
  type        = string
}

variable "cluster_name" {
  description = "GKE cluster name"
  type        = string
}

variable "zone" {
  description = "Zone of the cluster and node pool"
  type        = string
}

variable "k8s_version" {
  description = "Minimum master version"
  type        = string
}

variable "node_machine_type" {
  description = "Node machine type"
  type        = string
}

variable "desired_node_count" {
  description = "Initial node count of the node pool"
  type        = number
}

variable "min_node_count" {
  description = "Autoscaler minimum nodes"
  type        = number
}

variable "max_node_count" {
  description = "Autoscaler maximum nodes"
  type        = number
}

variable "node_disk_size_gb" {
  description = "Node boot disk size in GB"
  type        = number
}

variable "vpc_id" {
  description = "VPC network ID"
  type        = string
}

variable "subnet_id" {
  description = "Subnetwork ID"
  type        = string
}

variable "cluster_resource_labels" {
  description = "Labels applied to the cluster"
  type        = map(string)
}

variable "node_disk_type" {
  description = "Node boot disk type"
  type        = string
  default     = "pd-standard"
}

variable "boot_disk_kms_key" {
  description = "KMS key for node boot disks (null = Google-managed)"
  type        = string
  default     = null
}
