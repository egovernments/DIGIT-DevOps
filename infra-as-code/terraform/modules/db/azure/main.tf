resource "azurerm_postgresql_flexible_server" "postgresql_server" {
  name                = "${var.environment}-server"
  location             = "${var.location}"
  resource_group_name  = "${var.resource_group}"

  administrator_login              = "${var.administrator_login}"
  administrator_password     = "${var.administrator_password}"

  sku_name                         = "${var.sku_name}"
  version                          = "${var.db_version}"
  storage_mb                       = "${var.storage_mb}"

  backup_retention_days            = "${var.backup_retention_days}"
  geo_redundant_backup_enabled     = false
  public_network_access_enabled    = false

  delegated_subnet_id       = "${var.delegated_subnet_id}"
  private_dns_zone_id       = "${var.private_dns_zone_id}"

  tags = {
    environment = "${var.environment}"
  }

  # Azure auto-assigns an availability zone at creation and won't allow it to be
  # changed in place (only swapped with an HA standby zone). Ignore drift on zone
  # so Terraform doesn't try to modify it on subsequent applies.
  lifecycle {
    ignore_changes = [zone]
  }
}

resource "azurerm_postgresql_flexible_server_database" "db" {
  name                = "${var.environment}-db"
  server_id           = azurerm_postgresql_flexible_server.postgresql_server.id
  charset             = "UTF8"
  collation           = "en_US.utf8"
  lifecycle {
    prevent_destroy = false
  }
}

# Extensions the applications may CREATE (Azure allow-list). Empty = leave the server default.
resource "azurerm_postgresql_flexible_server_configuration" "extensions" {
  count     = var.extensions == "" ? 0 : 1
  name      = "azure.extensions"
  server_id = azurerm_postgresql_flexible_server.postgresql_server.id
  value     = var.extensions
}

# Logging / brute-force protection parameters (AZU-0019, AZU-0021, AZU-0024).
# All three are dynamic (no restart). log_connections and log_checkpoints are
# already "on" by default on Flexible Server; connection throttling is new and
# only slows down repeated failed logins from the same IP.
resource "azurerm_postgresql_flexible_server_configuration" "log_connections" {
  name      = "log_connections"
  server_id = azurerm_postgresql_flexible_server.postgresql_server.id
  value     = "on"
}

resource "azurerm_postgresql_flexible_server_configuration" "log_checkpoints" {
  name      = "log_checkpoints"
  server_id = azurerm_postgresql_flexible_server.postgresql_server.id
  value     = "on"
}

resource "azurerm_postgresql_flexible_server_configuration" "connection_throttling" {
  name      = "connection_throttle.enable"
  server_id = azurerm_postgresql_flexible_server.postgresql_server.id
  value     = "on"
}
