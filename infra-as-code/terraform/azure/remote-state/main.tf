provider "azurerm" {
  features {}
}

resource "azurerm_resource_group" "resource_group" {
  name     = var.resource_group
  location = var.location
  tags = {
    environment = var.environment
  }
}

# AZU-0012: Terraform reads/writes state from CI runners and laptops with no fixed
# IP, so a default-deny network rule would block every plan/apply. Blob public
# access is already disabled and the container is private.
#trivy:ignore:AZU-0012
resource "azurerm_storage_account" "tfstate" {
  name                            = var.storage_account_name
  resource_group_name             = azurerm_resource_group.resource_group.name
  location                        = azurerm_resource_group.resource_group.location
  account_tier                    = "Standard"
  account_replication_type        = "LRS"
  allow_nested_items_to_be_public = false

  tags = {
    environment = var.environment
  }

  depends_on = [azurerm_resource_group.resource_group]
}

resource "azurerm_storage_container" "tfstate" {
  name                  = "${var.environment}-container"
  storage_account_id    = azurerm_storage_account.tfstate.id
  container_access_type = "private"
}