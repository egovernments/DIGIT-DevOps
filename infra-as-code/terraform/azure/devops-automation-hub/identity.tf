data "azurerm_automation_account" "scaler" {
  for_each            = local.automation_accounts
  name                = each.value.name
  resource_group_name = each.value.rg
}

# Least-privilege role: toggle schedules and start the scaler runbook, nothing else.
resource "azurerm_role_definition" "runbook_operator" {
  name        = "automation-runbook-operator"
  scope       = "/subscriptions/${var.subscription_id}"
  description = "Toggle Automation schedules and start the cluster-scaler runbooks. No other access."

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

  assignable_scopes = [for a in data.azurerm_automation_account.scaler : a.id]
}

resource "azurerm_role_assignment" "runbook_operator" {
  for_each           = data.azurerm_automation_account.scaler
  scope              = each.value.id
  role_definition_id = azurerm_role_definition.runbook_operator.role_definition_resource_id
  principal_id       = azurerm_linux_virtual_machine.hub.identity[0].principal_id
}
