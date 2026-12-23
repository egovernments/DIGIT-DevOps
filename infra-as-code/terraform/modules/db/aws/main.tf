resource "aws_db_subnet_group" "db_subnet_group" {
  name       = "db-subnet-group-${var.environment}"
  subnet_ids = "${var.subnet_ids}"

    tags = "${
    tomap({
      "Name" = "db-subnet-group-${var.environment}",
      "environment" = "${var.environment}"
    })
  }"
}

# AWS-0177: deletion protection is opt-in (var.deletion_protection) because it
# makes `terraform destroy` of an environment fail until it is switched off again.
#trivy:ignore:AWS-0177
resource "aws_db_instance" "rds_postgres" {
  allocated_storage       = "${var.storage_gb}"
  max_allocated_storage   = var.max_storage_gb # 0 = no storage autoscaling
  apply_immediately       = var.apply_immediately
  storage_type            = "${var.storage_type}"
  engine                  = "postgres"
  db_name                 = "${var.db_name}"
  engine_version          = "${var.engine_version}"
  # Major version upgrades (15 -> 18) are refused by RDS unless this is set; see the variable.
  allow_major_version_upgrade = var.allow_major_version_upgrade
  instance_class          = "${var.instance_class}"
  identifier              = "${var.identifier}"
  availability_zone       = "${var.availability_zone}"
  username                = "${var.administrator_login}"
  password                = "${var.administrator_login_password}"
  vpc_security_group_ids  = "${var.vpc_security_group_ids}"
  backup_retention_period = "${var.backup_retention_days}"
  db_subnet_group_name    = "${aws_db_subnet_group.db_subnet_group.name}"
  storage_encrypted       = "true"
  copy_tags_to_snapshot   = "true"
  skip_final_snapshot     = "true"
  # AWS-0176: allows IAM token logins alongside the existing password login.
  iam_database_authentication_enabled = true
  deletion_protection                 = var.deletion_protection

    tags = "${
    tomap({
      "Name" =  "${var.environment}-db",
      "environment" = "${var.environment}"
      "KubernetesCluster" = "${var.environment}"
    })
  }"  
}

