output "resource_group" {
  value = var.resource_group
}

output "cluster_name" {
  value = var.environment
}

output "azurerm_postgresql_flexible_server" {
  value = module.postgres-db.azurerm_postgresql_flexible_server
}

output "postgresql_flexible_server_database_name" {
  value = module.postgres-db.postgresql_flexible_server_database_name
}

output "db_user" {
  value = var.db_user
}
output "saarthi_identity_client_id" {
  description = "UAMI client-id for the Saarthi pod ServiceAccount annotation (chart value workloadIdentity.clientId)."
  value       = azurerm_user_assigned_identity.saarthi.client_id
}
