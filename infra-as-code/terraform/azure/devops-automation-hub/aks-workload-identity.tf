# Workload identity for Saarthi when it runs as a pod on AKS (unified-dev) instead of the VM.
# A user-assigned identity (the VM's system-assigned identity cannot be federated) holds the
# same least-privilege access as the VM, and a federated credential lets the pod's ServiceAccount
# exchange its projected token for this identity. DefaultAzureCredential in the pod then reads the
# Key Vault and calls the Automation API with no secret stored in the cluster.

resource "azurerm_user_assigned_identity" "saarthi" {
  name                = "saarthi-aks"
  resource_group_name = azurerm_resource_group.hub.name
  location            = azurerm_resource_group.hub.location
  tags                = var.tags
}

# Same toggle-schedules-and-run-the-runbook role the VM has, on the five scaler accounts.
resource "azurerm_role_assignment" "runbook_operator_saarthi" {
  for_each           = data.azurerm_automation_account.scaler
  scope              = each.value.id
  role_definition_id = azurerm_role_definition.runbook_operator.role_definition_resource_id
  principal_id       = azurerm_user_assigned_identity.saarthi.principal_id
}

# Read the Slack tokens from the hub Key Vault.
resource "azurerm_role_assignment" "kv_saarthi_reader" {
  scope                = azurerm_key_vault.hub.id
  role_definition_name = "Key Vault Secrets User"
  principal_id         = azurerm_user_assigned_identity.saarthi.principal_id
}

# Federate the AKS ServiceAccount (namespace:name) to this identity.
resource "azurerm_federated_identity_credential" "saarthi" {
  name                      = "saarthi-${var.saarthi_namespace}"
  user_assigned_identity_id = azurerm_user_assigned_identity.saarthi.id
  audience                  = ["api://AzureADTokenExchange"]
  issuer                    = var.aks_oidc_issuer_url
  subject                   = "system:serviceaccount:${var.saarthi_namespace}:${var.saarthi_service_account}"
}
