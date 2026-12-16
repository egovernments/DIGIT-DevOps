variable "db_instance_name" {
  description = "Cloud SQL instance name"
  type        = string
}

variable "db_instance_tier" {
  description = "Cloud SQL machine tier, e.g. db-custom-2-7680"
  type        = string
}

variable "db_disk_size_gb" {
  description = "Disk size in GB"
  type        = number
}

variable "db_max_connections" {
  description = "Value of the max_connections database flag"
  type        = string
}

variable "region" {
  description = "GCP region"
  type        = string
}

variable "vpc_id" {
  description = "VPC self link / ID used for the private IP"
  type        = string
}

variable "db_name" {
  description = "Name of the database to create"
  type        = string
}

variable "db_username" {
  description = "Admin user name"
  type        = string
}

variable "db_password" {
  description = "Admin user password"
  type        = string
  sensitive   = true
}

variable "db_version" {
  description = "Cloud SQL database version, e.g. POSTGRES_15"
  type        = string

  validation {
    condition     = startswith(var.db_version, "POSTGRES_")
    error_message = "db_version must be a Cloud SQL PostgreSQL version, e.g. POSTGRES_15."
  }
}

variable "db_charset" {
  description = "Database charset"
  type        = string
  default     = "UTF8"
}

variable "db_collation" {
  description = "Database collation"
  type        = string
  default     = "en_US.UTF8"
}
