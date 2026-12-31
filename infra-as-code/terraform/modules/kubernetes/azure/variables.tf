variable "name" {}
variable "resource_group" {}
variable "location" {}
variable "environment" {}
variable "vnet_subnet_id" {}
variable "os_disk_size_gb" {}
variable "kubernetes_version" {}

# Always-on System node pool (default_node_pool), autoscaled min..max
variable "system_vm_size" {}
variable "system_min_count" {}
variable "system_max_count" {}

# Main User node pool that runs all workloads, autoscaled min..max (stopped at night by the schedule)
variable "main_vm_size" {}
variable "main_min_count" {}
variable "main_max_count" {}
variable "main_max_pods" {}
# Subnet for mainpool; the System and runners pools stay in var.vnet_subnet_id.
variable "main_vnet_subnet_id" {}

# Scale-from-zero pool for the ARC runner pods. Created only when runners_max_count > 0.
variable "runners_vm_size" {}
variable "runners_max_count" {}
variable "runners_os_disk_size_gb" {}

variable "network_policy" {
  description = "Network policy engine of the AKS cluster: calico, azure, cilium or null (none). Changing it from null replaces the cluster in Terraform: install the engine with `az aks update --network-policy` first."
  type        = string
  default     = null
}
