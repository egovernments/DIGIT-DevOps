data "azurerm_client_config" "current" {}

resource "azurerm_key_vault" "hub" {
  name                       = var.key_vault_name
  location                   = azurerm_resource_group.hub.location
  resource_group_name        = azurerm_resource_group.hub.name
  tenant_id                  = data.azurerm_client_config.current.tenant_id
  sku_name                   = "standard"
  rbac_authorization_enabled = true
  purge_protection_enabled   = false
  tags                       = var.tags
}

# The VM reads Slack tokens at boot.
resource "azurerm_role_assignment" "kv_vm_reader" {
  scope                = azurerm_key_vault.hub.id
  role_definition_name = "Key Vault Secrets User"
  principal_id         = azurerm_linux_virtual_machine.hub.identity[0].principal_id
}

# Whoever runs Terraform manages the secrets.
resource "azurerm_role_assignment" "kv_admin_writer" {
  scope                = azurerm_key_vault.hub.id
  role_definition_name = "Key Vault Secrets Officer"
  principal_id         = data.azurerm_client_config.current.object_id
}
