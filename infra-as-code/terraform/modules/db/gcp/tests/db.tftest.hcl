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

run "flags_and_names" {
  command = plan

  assert {
    condition = contains(
      [for flag in google_sql_database_instance.postgres_instance.settings[0].database_flags : flag.value if flag.name == "max_connections"],
      "100"
    )
    error_message = "max_connections flag must follow db_max_connections."
  }
  assert {
    condition     = google_sql_user.postgres_admin.name == "egovadmin" && google_sql_database.custom_db.name == "egov"
    error_message = "User and database names must come from the inputs."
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
