# Unit tests for modules/db/azure. Mocked provider: no Azure subscription or
# credentials needed, nothing is created. Run: terraform init -backend=false && terraform test

mock_provider "azurerm" {
  # server_id on the database must look like a real resource ID.
  mock_resource "azurerm_postgresql_flexible_server" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/ci-rg/providers/Microsoft.DBforPostgreSQL/flexibleServers/ci-server"
    }
  }
}

variables {
  environment            = "ci"
  location               = "centralindia"
  resource_group         = "ci-rg"
  sku_name               = "B_Standard_B2ms"
  db_version             = "15"
  storage_mb             = 65536
  backup_retention_days  = 7
  administrator_login    = "egovadmin"
  administrator_password = "not-a-real-password"
  delegated_subnet_id    = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/ci-rg/providers/Microsoft.Network/virtualNetworks/ci-vnet/subnets/postgres"
  private_dns_zone_id    = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/ci-rg/providers/Microsoft.Network/privateDnsZones/ci.postgres.database.azure.com"
}

run "private_server_defaults" {
  command = plan

  assert {
    condition     = azurerm_postgresql_flexible_server.postgresql_server.name == "ci-server"
    error_message = "Server must be named <environment>-server."
  }
  assert {
    condition     = azurerm_postgresql_flexible_server.postgresql_server.public_network_access_enabled == false
    error_message = "Server must not be reachable from the public internet."
  }
  assert {
    condition     = azurerm_postgresql_flexible_server.postgresql_server.delegated_subnet_id == var.delegated_subnet_id
    error_message = "Server must sit in the delegated subnet."
  }
  assert {
    condition     = azurerm_postgresql_flexible_server.postgresql_server.storage_mb == 65536
    error_message = "storage_mb must follow the input."
  }
  assert {
    condition     = azurerm_postgresql_flexible_server.postgresql_server.tags["environment"] == "ci"
    error_message = "Server must be tagged with the environment."
  }
}

run "database" {
  command = plan

  assert {
    condition     = azurerm_postgresql_flexible_server_database.db.name == "ci-db" && azurerm_postgresql_flexible_server_database.db.charset == "UTF8"
    error_message = "Database must be <environment>-db with UTF8 charset."
  }
}

run "outputs_wired" {
  command = apply # mocked: computed attributes get fake values

  assert {
    condition     = output.postgresql_flexible_server_database_name == "ci-db"
    error_message = "Database name output must return <environment>-db."
  }
}

run "rejects_backup_retention_below_7" {
  command = plan

  variables {
    backup_retention_days = 3
  }

  expect_failures = [var.backup_retention_days]
}
