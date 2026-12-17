# Unit tests for modules/db/gcp. Mocked providers: no GCP project or credentials
# needed, nothing is created. Run: terraform init -backend=false && terraform test

mock_provider "google" {}
mock_provider "time" {}

variables {
  db_instance_name   = "ci-db"
  db_instance_tier   = "db-custom-2-7680"
  db_disk_size_gb    = 10
  db_max_connections = "100"
  region             = "asia-south1"
  vpc_id             = "projects/ci/global/networks/ci-vpc"
  db_name            = "egov"
  db_username        = "egovadmin"
  db_password        = "not-a-real-password"
  db_version         = "POSTGRES_15"
}

run "private_ip_only" {
  command = plan

  assert {
    condition     = google_sql_database_instance.postgres_instance.settings[0].ip_configuration[0].ipv4_enabled == false
    error_message = "Instance must not get a public IP."
  }
  assert {
    condition     = google_sql_database_instance.postgres_instance.settings[0].ip_configuration[0].private_network == var.vpc_id
    error_message = "Instance must be attached to the given VPC."
  }
}

run "backups_and_logging" {
  command = plan

  assert {
    condition     = google_sql_database_instance.postgres_instance.settings[0].backup_configuration[0].enabled == true
    error_message = "Automated backups must be enabled."
  }
  assert {
    condition = alltrue([
      for f in ["log_connections", "log_disconnections", "log_checkpoints", "log_lock_waits"] :
      contains([for flag in google_sql_database_instance.postgres_instance.settings[0].database_flags : flag.name if flag.value == "on"], f)
    ])
    error_message = "Connection, checkpoint and lock-wait logging flags must be on."
  }
  assert {
    condition = contains(
      [for flag in google_sql_database_instance.postgres_instance.settings[0].database_flags : flag.value if flag.name == "max_connections"],
      "100"
    )
    error_message = "max_connections flag must follow db_max_connections."
  }
}

run "instance_user_and_database" {
  command = plan

  assert {
    condition     = google_sql_database_instance.postgres_instance.name == "ci-db" && google_sql_database_instance.postgres_instance.database_version == "POSTGRES_15"
    error_message = "Instance name and version must come from the inputs."
  }
  assert {
    condition     = google_sql_user.postgres_admin.name == "egovadmin"
    error_message = "Admin user must be db_username."
  }
  assert {
    condition     = google_sql_database.custom_db.name == "egov" && google_sql_database.custom_db.charset == "UTF8"
    error_message = "Database must be db_name with UTF8 charset."
  }
}

run "outputs_wired" {
  command = apply # mocked: computed attributes get fake values

  assert {
    condition     = output.db_name == "egov" && output.db_username == "egovadmin"
    error_message = "db_name and db_username outputs must return the inputs."
  }
}

run "rejects_non_postgres_version" {
  command = plan

  variables {
    db_version = "MYSQL_8_0"
  }

  expect_failures = [var.db_version]
}
