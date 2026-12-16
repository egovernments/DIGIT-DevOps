# Unit tests for modules/scheduling/azure. Mocked provider: no Azure subscription
# or credentials needed, nothing is created. Run: terraform init -backend=false && terraform test

mock_provider "azurerm" {}

variables {
  environment         = "ci"
  resource_group      = "ci-rg"
  location            = "centralindia"
  subscription_id     = "00000000-0000-0000-0000-000000000000"
  aks_cluster_id      = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/ci-rg/providers/Microsoft.ContainerService/managedClusters/ci"
  aks_cluster_name    = "ci"
  node_pool_name      = "mainpool"
  aks_subnet_id       = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/ci-rg/providers/Microsoft.Network/virtualNetworks/ci-vnet/subnets/aks"
  desired_count       = 8
  scale_up_time       = "08:30"
  scale_down_time     = "21:00"
  schedule_timezone   = "Asia/Kolkata"
  schedule_utc_offset = "+05:30"
  schedule_week_days  = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]
}

run "automation_account" {
  command = plan

  assert {
    condition     = azurerm_automation_account.this.name == "ci-nodepool-automation" && azurerm_automation_account.this.identity[0].type == "SystemAssigned"
    error_message = "Automation account must be <env>-nodepool-automation with a system-assigned identity."
  }
}

run "least_privilege_roles" {
  command = plan

  assert {
    condition     = azurerm_role_assignment.automation_aks.role_definition_name == "Azure Kubernetes Service Contributor Role" && azurerm_role_assignment.automation_aks.scope == var.aks_cluster_id
    error_message = "AKS role must be AKS Contributor scoped to the cluster only."
  }
  assert {
    condition     = azurerm_role_assignment.automation_subnet_join.role_definition_name == "Network Contributor" && azurerm_role_assignment.automation_subnet_join.scope == var.aks_subnet_id
    error_message = "Network role must be scoped to the AKS subnet only."
  }
}

run "runbook" {
  command = plan

  assert {
    condition     = azurerm_automation_runbook.scaler.runbook_type == "PowerShell72"
    error_message = "Runbook must run on PowerShell 7.2 (5.1 managed-identity login is broken)."
  }
  assert {
    condition     = azurerm_automation_runbook.scaler.content == file("${path.module}/runbook.ps1")
    error_message = "Runbook content must come from runbook.ps1."
  }
}

run "schedules" {
  command = plan

  assert {
    condition = alltrue([
      for s in [azurerm_automation_schedule.scale_up, azurerm_automation_schedule.scale_down] :
      s.frequency == "Week" && s.timezone == "Asia/Kolkata" && s.week_days == toset(var.schedule_week_days)
    ])
    error_message = "Both schedules must run weekly on the given days and timezone."
  }
  assert {
    condition     = azurerm_automation_job_schedule.scale_up.parameters["action"] == "Start" && azurerm_automation_job_schedule.scale_down.parameters["action"] == "Stop"
    error_message = "Morning job must Start and evening job must Stop the cluster."
  }
  assert {
    condition     = azurerm_automation_job_schedule.scale_down.parameters["clustername"] == "ci"
    error_message = "Jobs must target the given cluster."
  }
}

run "rejects_bad_time" {
  command = plan

  variables {
    scale_up_time = "8:30am"
  }

  expect_failures = [var.scale_up_time]
}

run "rejects_bad_utc_offset" {
  command = plan

  variables {
    schedule_utc_offset = "IST"
  }

  expect_failures = [var.schedule_utc_offset]
}
