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

# Main User node pool that runs workloads (scaled 0 <-> desired by the schedule)
variable "main_vm_size" {}
variable "main_node_count" {}

# securitypool for the Deepfence ThreatMapper vulnerability dashboard. Created only when
# security_node_count > 0.
variable "security_vm_size" {}
variable "security_node_count" {}

# Scale-from-zero pool for the ARC runner pods. Created only when runners_max_count > 0.
variable "runners_vm_size" {}
variable "runners_max_count" {}
variable "runners_os_disk_size_gb" {}
