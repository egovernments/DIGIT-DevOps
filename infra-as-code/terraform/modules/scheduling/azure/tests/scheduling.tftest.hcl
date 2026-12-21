# Unit tests for modules/scheduling/azure. Mocked provider: no Azure subscription
# or credentials needed, nothing is created. Run: terraform init -backend=false && terraform test

mock_provider "azurerm" {
  # Role assignments validate principal_id as a UUID.
  mock_resource "azurerm_automation_account" {
    defaults = {
      identity = {
        principal_id = "11111111-1111-1111-1111-111111111111"
        tenant_id    = "22222222-2222-2222-2222-222222222222"
      }
    }
  }
}

variables {
  environment         = "ci"
  resource_group      = "ci-rg"
  location            = "centralindia"
  subscription_id     = "00000000-0000-0000-0000-000000000000"
  aks_cluster_id      = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/ci-rg/providers/Microsoft.ContainerService/managedClusters/ci"
  aks_cluster_name    = "ci"
  node_pool_name      = "mainpool"
  aks_subnet_id       = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/ci-rg/providers/Microsoft.Network/virtualNetworks/ci-vnet/subnets/aks"
  desired_count       = 3
  scale_up_time       = "08:30"
  scale_down_time     = "20:00"
  schedule_timezone   = "Asia/Kolkata"
  schedule_utc_offset = "+05:30"
  schedule_week_days  = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]
}

run "automation_account_identity_and_roles" {
  command = plan

  assert {
    condition     = azurerm_automation_account.this.identity[0].type == "SystemAssigned" && azurerm_automation_account.this.name == "ci-nodepool-automation"
    error_message = "Automation account must use a system-assigned identity."
  }
  assert {
    condition = (
      azurerm_role_assignment.automation_aks.scope == var.aks_cluster_id &&
      azurerm_role_assignment.automation_aks.role_definition_name == "Azure Kubernetes Service Contributor Role"
    )
    error_message = "The identity must only get AKS Contributor, scoped to the cluster."
  }
  assert {
    condition = (
      azurerm_role_assignment.automation_subnet_join.scope == var.aks_subnet_id &&
      azurerm_role_assignment.automation_subnet_join.role_definition_name == "Network Contributor"
    )
    error_message = "Network Contributor must be scoped to the AKS subnet only (subnets/join for scaling)."
  }
}

run "runbook" {
  command = plan

  assert {
    condition     = azurerm_automation_runbook.scaler.runbook_type == "PowerShell72"
    error_message = "Runbook must run on PowerShell 7.2 (5.1 managed-identity login is broken)."
  }
  assert {
    condition     = azurerm_automation_runbook.scaler.content == file("${path.module}/runbook.ps1") && length(azurerm_automation_runbook.scaler.content) > 0
    error_message = "Runbook content must be the module's runbook.ps1."
  }
}

run "schedules" {
  command = plan

  assert {
    condition = alltrue([
      for s in [azurerm_automation_schedule.scale_up, azurerm_automation_schedule.scale_down] :
      s.frequency == "Week" && s.interval == 1 && s.timezone == "Asia/Kolkata" && s.week_days == toset(var.schedule_week_days)
    ])
    error_message = "Both schedules must run weekly on the given weekdays in the given timezone."
  }
}

run "job_parameters" {
  command = plan

  assert {
    condition = (
      azurerm_automation_job_schedule.scale_up.parameters["nodecount"] == "3" &&
      azurerm_automation_job_schedule.scale_down.parameters["nodecount"] == "0"
    )
    error_message = "Morning must scale to desired_count and evening to 0."
  }
  assert {
    condition = alltrue([
      for j in [azurerm_automation_job_schedule.scale_up, azurerm_automation_job_schedule.scale_down] :
      j.parameters["clustername"] == "ci" && j.parameters["nodepoolname"] == "mainpool" && j.parameters["resourcegroup"] == "ci-rg"
    ])
    error_message = "Both jobs must target the given cluster, node pool and resource group (lowercase keys)."
  }
}

run "start_times_use_local_time" {
  command = apply # start_time uses timestamp(), only known at apply (mocked)

  assert {
    condition     = endswith(azurerm_automation_schedule.scale_up.start_time, "T08:30:00+05:30") && endswith(azurerm_automation_schedule.scale_down.start_time, "T20:00:00+05:30")
    error_message = "Schedule start times must be the configured wall-clock times in the given UTC offset."
  }
}

run "rejects_bad_time_format" {
  command = plan

  variables {
    scale_up_time = "8:30"
  }

  expect_failures = [var.scale_up_time]
}

run "rejects_zero_desired_count" {
  command = plan

  variables {
    desired_count = 0
  }

  expect_failures = [var.desired_count]
}
