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
  description = "Subnet ID the node pools join"
  type        = string
}

variable "os_disk_size_gb" {
  description = "OS disk size in GB for every node pool"
  type        = number
}

variable "kubernetes_version" {
  description = "Kubernetes version for the control plane and node pools, e.g. 1.35"
  type        = string
}

variable "system_vm_size" {
  description = "VM size of the always-on System pool (default_node_pool)"
  type        = string
}

variable "system_node_count" {
  description = "Node count of the System pool"
  type        = number
}

variable "main_vm_size" {
  description = "VM size of the main User pool that runs workloads"
  type        = string
}

variable "main_node_count" {
  description = "Initial node count of the main User pool (later changed by the schedule; ignored after create)"
  type        = number
}

variable "jenkins_vm_size" {
  description = "VM size of the dedicated Jenkins pool"
  type        = string
}

variable "jenkins_node_count" {
  description = "Node count of the Jenkins pool; 0 = pool not created"
  type        = number
}

variable "security_vm_size" {
  description = "VM size of the dedicated security pool"
  type        = string
}

variable "security_node_count" {
  description = "Node count of the security pool; 0 = pool not created"
  type        = number
}
