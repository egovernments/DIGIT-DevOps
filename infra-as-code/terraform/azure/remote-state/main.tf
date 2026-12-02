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
# AZU-0057: Trivy only checks the legacy queue-service logging, which this account
# doesn't use; use Azure Monitor diagnostic settings for blob access logs.
# AZU-0060: encrypted with Microsoft-managed keys; a customer-managed key needs a
# Key Vault key and identity wiring per environment.
# AZU-0061: infrastructure (double) encryption can only be set when the account is
# created - changing it would replace the account and lose its data.
#trivy:ignore:AZU-0057
#trivy:ignore:AZU-0060
#trivy:ignore:AZU-0061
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