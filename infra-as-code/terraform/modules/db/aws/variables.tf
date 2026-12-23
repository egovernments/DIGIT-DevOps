variable "subnet_ids" {}
variable "vpc_security_group_ids" {}
variable "availability_zone" {}
variable "instance_class" {}    
variable "engine_version" {}
variable "storage_type" {}
variable "storage_gb" {}
variable "apply_immediately" {
  type    = bool
  default = false
}
variable "max_storage_gb" {
  type    = number
  default = 0
}
variable "backup_retention_days" {}
variable "administrator_login" {}
variable "administrator_login_password" {}
variable "db_name" {}
variable "identifier" {}
variable "environment" {}

variable "deletion_protection" {
  type    = bool
  default = false
}

# Required by RDS for any ENGINE MAJOR version change (e.g. 15.18 -> 18.7). Without it the
# apply fails with InvalidParameterCombination rather than upgrading. Left false so a major
# upgrade is always a deliberate, opt-in change and never a side effect of bumping db_version.
variable "allow_major_version_upgrade" {
  type    = bool
  default = false
}
