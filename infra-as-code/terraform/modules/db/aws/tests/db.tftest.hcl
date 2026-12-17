# Unit tests for modules/db/aws. Mocked provider: no AWS account or credentials
# needed, nothing is created. Run: terraform init -backend=false && terraform test

mock_provider "aws" {}

variables {
  environment                  = "ci"
  identifier                   = "ci-db"
  db_name                      = "egov"
  subnet_ids                   = ["subnet-aaa", "subnet-bbb"]
  vpc_security_group_ids       = ["sg-123"]
  availability_zone            = "ap-south-1a"
  instance_class               = "db.t4g.medium"
  engine_version               = "15.18"
  storage_type                 = "gp3"
  storage_gb                   = 20
  backup_retention_days        = 7
  administrator_login          = "egovadmin"
  administrator_login_password = "not-a-real-password"
}

run "secure_defaults" {
  command = plan

  assert {
    condition     = aws_db_instance.rds_postgres.engine == "postgres"
    error_message = "Engine must be postgres."
  }
  assert {
    condition     = aws_db_instance.rds_postgres.storage_encrypted == true
    error_message = "Storage must be encrypted."
  }
  assert {
    condition     = aws_db_instance.rds_postgres.iam_database_authentication_enabled == true
    error_message = "IAM database authentication must be enabled."
  }
  assert {
    condition     = aws_db_instance.rds_postgres.backup_retention_period == 7
    error_message = "Backup retention must follow backup_retention_days."
  }
  assert {
    condition     = aws_db_instance.rds_postgres.deletion_protection == false
    error_message = "Deletion protection is opt-in and must default to off."
  }
}

run "names_and_tags" {
  command = plan

  assert {
    condition     = aws_db_subnet_group.db_subnet_group.name == "db-subnet-group-ci"
    error_message = "Subnet group must be named db-subnet-group-<environment>."
  }
  assert {
    condition     = aws_db_instance.rds_postgres.db_subnet_group_name == "db-subnet-group-ci"
    error_message = "Instance must use the module's subnet group."
  }
  assert {
    condition     = aws_db_instance.rds_postgres.identifier == "ci-db" && aws_db_instance.rds_postgres.db_name == "egov"
    error_message = "Identifier and db_name must come from the inputs."
  }
  assert {
    condition     = aws_db_instance.rds_postgres.tags["KubernetesCluster"] == "ci" && aws_db_instance.rds_postgres.tags["Name"] == "ci-db"
    error_message = "Instance tags must carry the environment."
  }
}

run "deletion_protection_opt_in" {
  command = plan

  variables {
    deletion_protection = true
  }

  assert {
    condition     = aws_db_instance.rds_postgres.deletion_protection == true
    error_message = "deletion_protection = true must reach the instance."
  }
}

run "outputs_wired" {
  command = apply # mocked: computed attributes get fake values

  assert {
    condition     = output.db_instance_name == "egov"
    error_message = "db_instance_name output must return the database name."
  }
}

run "rejects_backup_retention_over_35" {
  command = plan

  variables {
    backup_retention_days = 40
  }

  expect_failures = [var.backup_retention_days]
}

run "rejects_storage_below_20gb" {
  command = plan

  variables {
    storage_gb = 10
  }

  expect_failures = [var.storage_gb]
}
