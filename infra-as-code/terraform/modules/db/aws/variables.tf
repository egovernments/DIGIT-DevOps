variable "subnet_ids" {
  description = "Private subnet IDs for the DB subnet group"
  type        = list(string)
}

variable "vpc_security_group_ids" {
  description = "Security group IDs attached to the RDS instance"
  type        = list(string)
}

variable "availability_zone" {
  description = "Availability zone for the RDS instance"
  type        = string
}

variable "instance_class" {
  description = "RDS instance class, e.g. db.t4g.medium"
  type        = string
}

variable "engine_version" {
  description = "PostgreSQL engine version, e.g. 15.18"
  type        = string
}

variable "storage_type" {
  description = "RDS storage type, e.g. gp3"
  type        = string
}

variable "storage_gb" {
  description = "Allocated storage in GB"
  type        = number

  validation {
    condition     = var.storage_gb >= 20
    error_message = "storage_gb must be at least 20 (RDS PostgreSQL minimum)."
  }
}

variable "backup_retention_days" {
  description = "Days to keep automated backups"
  type        = number

  validation {
    condition     = var.backup_retention_days >= 0 && var.backup_retention_days <= 35
    error_message = "backup_retention_days must be between 0 and 35 (RDS limit)."
  }
}

variable "administrator_login" {
  description = "Master username"
  type        = string
}

variable "administrator_login_password" {
  description = "Master password"
  type        = string
  sensitive   = true
}

variable "db_name" {
  description = "Name of the database created on the instance"
  type        = string
}

variable "identifier" {
  description = "RDS instance identifier"
  type        = string
}

variable "environment" {
  description = "Environment name, used in names and tags"
  type        = string
}

variable "deletion_protection" {
  description = "Block deletion of the RDS instance (must be turned off before destroy)"
  type        = bool
  default     = false
}
