variable "subscription_id" {
  description = "Azure subscription that holds the cluster Automation Accounts (githubopensourcefund)."
  type        = string
  default     = "777e3e4b-0998-4759-adc2-e7b5b19a6b28"
}

variable "location" {
  description = "Region for the hub resources."
  type        = string
  default     = "centralindia"
}

variable "resource_group_name" {
  type    = string
  default = "devops-automation-rg"
}

variable "vm_name" {
  type    = string
  default = "devops-automation-vm"
}

variable "vm_size" {
  type    = string
  default = "Standard_B2s"
}

variable "admin_username" {
  type    = string
  default = "azureuser"
}

variable "admin_ssh_public_key" {
  description = "SSH public key for the VM admin user."
  type        = string
}

variable "admin_source_cidr" {
  description = "CIDR allowed to SSH in (your VPN/office IP). Null adds no inbound SSH rule (Socket Mode needs none)."
  type        = string
  default     = null
}

variable "key_vault_name" {
  description = "Globally-unique Key Vault name (3-24 chars) for Slack tokens and the webhook."
  type        = string
  default     = "devops-automation-kv"
}

variable "aks_oidc_issuer_url" {
  description = "OIDC issuer URL of the AKS cluster that runs Saarthi (unified-dev), for the workload-identity federated credential."
  type        = string
  default     = "https://centralindia.oic.prod-aks.azure.com/593ce202-d1a9-4760-ba26-ae35417c00cb/66618056-d706-4e51-9a6f-dacdcd563292/"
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

variable "tags" {
  type = map(string)
  default = {
    project    = "devops-automation-hub"
    managed_by = "terraform"
    owner      = "devops"
  }
}
