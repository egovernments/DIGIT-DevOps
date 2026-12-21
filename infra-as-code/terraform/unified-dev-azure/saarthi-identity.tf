# Saarthi (Slack ChatOps bot) runs as a pod on this cluster and toggles the night
# scale-down / morning scale-up schedules on the five cluster Automation accounts.
# Workload identity lets its ServiceAccount authenticate to Azure (the Automation
# API) with no secret stored in the cluster; the Slack tokens live in a k8s Secret.
# Replaces the standalone devops-automation-hub VM + its Key Vault.

locals {
  saarthi_automation_accounts = {
    "digit-lts"      = { rg = "digit-lts", name = "digit-lts-cluster-automation" }
    "unified-dev"    = { rg = "unified-dev-rg", name = "unified-dev-nodepool-automation" }
    "unified-qa"     = { rg = "unified-qa-rg", name = "unified-qa-nodepool-automation" }
    "unified-uat"    = { rg = "unified-uat-rg", name = "unified-uat-nodepool-automation" }
    "ng-central-dev" = { rg = "ng-central-dev-rg", name = "ng-central-dev-nodepool-automation" }
  }
}

data "azurerm_automation_account" "saarthi_scaler" {
  for_each            = local.saarthi_automation_accounts
  name                = each.value.name
  resource_group_name = each.value.rg
}

resource "azurerm_user_assigned_identity" "saarthi" {
  name                = "saarthi"
  resource_group_name = var.resource_group
  location            = var.location
}

# Least-privilege: toggle schedules and start the scaler runbooks, nothing else.
resource "azurerm_role_definition" "saarthi_automation_operator" {
  name        = "saarthi-automation-operator"
  scope       = "/subscriptions/${var.subscription_id}"
  description = "Saarthi: toggle Automation schedules and start the cluster-scaler runbooks. No other access."

  permissions {
    actions = [
      "Microsoft.Automation/automationAccounts/read",
      "Microsoft.Automation/automationAccounts/schedules/read",
      "Microsoft.Automation/automationAccounts/schedules/write",
      "Microsoft.Automation/automationAccounts/schedules/delete",
      "Microsoft.Automation/automationAccounts/jobSchedules/read",
      "Microsoft.Automation/automationAccounts/jobSchedules/write",
      "Microsoft.Automation/automationAccounts/runbooks/read",
      "Microsoft.Automation/automationAccounts/jobs/read",
      "Microsoft.Automation/automationAccounts/jobs/write",
    ]
    not_actions = []
  }

  assignable_scopes = [for a in data.azurerm_automation_account.saarthi_scaler : a.id]
}

resource "azurerm_role_assignment" "saarthi_automation_operator" {
  for_each           = data.azurerm_automation_account.saarthi_scaler
  scope              = each.value.id
  role_definition_id = azurerm_role_definition.saarthi_automation_operator.role_definition_resource_id
  principal_id       = azurerm_user_assigned_identity.saarthi.principal_id
}

# Federate the pod's ServiceAccount to the identity via this cluster's OIDC issuer.
resource "azurerm_federated_identity_credential" "saarthi" {
  name                      = "saarthi-${var.saarthi_namespace}"
  user_assigned_identity_id = azurerm_user_assigned_identity.saarthi.id
  audience                  = ["api://AzureADTokenExchange"]
  issuer                    = module.kubernetes.oidc_issuer_url
  subject                   = "system:serviceaccount:${var.saarthi_namespace}:${var.saarthi_service_account}"
}
