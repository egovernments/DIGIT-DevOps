variable "sku_name" {
  description = "Flexible Server SKU, e.g. GP_Standard_D2ds_v5"
  type        = string
}

variable "location" {
  description = "Azure region"
  type        = string
}

variable "resource_group" {
  description = "Resource group name"
  type        = string
}

variable "storage_mb" {
  description = "Allocated storage in MB"
  type        = number
}

variable "backup_retention_days" {
  description = "Days to keep backups"
  type        = number

  validation {
    condition     = var.backup_retention_days >= 7 && var.backup_retention_days <= 35
    error_message = "backup_retention_days must be between 7 and 35 (Flexible Server limit)."
  }
}

variable "administrator_login" {
  description = "Administrator username"
  type        = string
}

variable "administrator_password" {
  description = "Administrator password"
  type        = string
  sensitive   = true
}

variable "environment" {
  description = "Environment name; server is <environment>-server and database <environment>-db"
  type        = string
}

variable "db_version" {
  description = "PostgreSQL major version, e.g. 15"
  type        = string
}

variable "delegated_subnet_id" {
  description = "Subnet delegated to Microsoft.DBforPostgreSQL/flexibleServers"
  type        = string
}

variable "private_dns_zone_id" {
  description = "Private DNS zone ID for the server"
  type        = string
}

variable "extensions" {
  description = "Comma-separated azure.extensions allow-list, e.g. POSTGIS,UUID-OSSP (empty = server default)"
  type        = string
  default     = ""
}
