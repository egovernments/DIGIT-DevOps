variable "project_id" {}
variable "cluster_name" {}
variable "zone" {}
variable "k8s_version" {}
variable "node_machine_type" {}
variable "desired_node_count" {}
variable "min_node_count" {}
variable "max_node_count" {}
variable "node_disk_size_gb" {}
variable "vpc_id" {}
variable "subnet_id" {}
variable "cluster_resource_labels" {}
variable "node_disk_type" {
  default = "pd-standard"
}
variable "boot_disk_kms_key" {
  default = null
}
variable "master_authorized_networks" {
  type    = list(string)
  default = []
}
variable "network_policy_enabled" {
  type    = bool
  default = false
}
variable "node_service_account" {
  type    = string
  default = null
}
