# Unit tests for modules/db/azure. Mocked provider: no Azure subscription or
# credentials needed, nothing is created. Run: terraform init -backend=false && terraform test

mock_provider "azurerm" {
  # server_id on the configuration resources must look like a real resource ID.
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
  sku_name               = "GP_Standard_D2ds_v5"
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
    condition     = azurerm_postgresql_flexible_server.postgresql_server.backup_retention_days == 7
    error_message = "Backup retention must follow backup_retention_days."
  }
  assert {
    condition     = azurerm_postgresql_flexible_server.postgresql_server.tags["environment"] == "ci"
    error_message = "Server must be tagged with the environment."
  }
}

run "database" {
  command = plan

  assert {
    condition     = azurerm_postgresql_flexible_server_database.db.name == "ci-db"
    error_message = "Database must be named <environment>-db."
  }
  assert {
    condition     = azurerm_postgresql_flexible_server_database.db.charset == "UTF8"
    error_message = "Database charset must be UTF8."
  }
}

run "logging_and_throttling_on" {
  command = plan

  assert {
    condition = alltrue([
      azurerm_postgresql_flexible_server_configuration.log_connections.value == "on",
      azurerm_postgresql_flexible_server_configuration.log_checkpoints.value == "on",
      azurerm_postgresql_flexible_server_configuration.connection_throttling.value == "on",
    ])
    error_message = "log_connections, log_checkpoints and connection throttling must be on."
  }
}

run "no_extensions_by_default" {
  command = plan

  assert {
    condition     = length(azurerm_postgresql_flexible_server_configuration.extensions) == 0
    error_message = "azure.extensions must not be set when extensions is empty."
  }
}

run "extensions_allow_list" {
  command = plan

  variables {
    extensions = "POSTGIS,UUID-OSSP"
  }

  assert {
    condition     = azurerm_postgresql_flexible_server_configuration.extensions[0].value == "POSTGIS,UUID-OSSP"
    error_message = "extensions must be written to azure.extensions."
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
