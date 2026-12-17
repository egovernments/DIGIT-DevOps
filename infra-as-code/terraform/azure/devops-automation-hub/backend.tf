terraform {
  backend "azurerm" {
    resource_group_name  = "devops-automation-rg"
    storage_account_name = "devopsautomationtfstate"
    container_name       = "devops-automation-container"
    key                  = "devops-automation-hub.tfstate"
  }
}
