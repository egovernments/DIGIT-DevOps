# State is local for review. Wire remote state to the environment's tfstate storage account
# before first apply, matching infra-as-code/terraform/azure/remote-state.
# terraform {
#   backend "azurerm" {
#     resource_group_name  = "<resource_group>"
#     storage_account_name = "<storage_account_name>"
#     container_name       = "<environment>-container"
#     key                  = "devops-automation-hub.tfstate"
#   }
# }
