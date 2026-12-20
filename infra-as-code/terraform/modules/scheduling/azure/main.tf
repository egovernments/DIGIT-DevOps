locals {
  # First run is "tomorrow" at the configured wall-clock time in the given UTC offset.
  # Using tomorrow's date guarantees start_time is always in the future at apply
  # (Azure requires schedule start_time to be > 5 min in the future). The recurring
  # daily run time is taken from the time-of-day portion below.
  first_run_date   = formatdate("YYYY-MM-DD", timeadd(timestamp(), "24h"))
  scale_up_start   = "${local.first_run_date}T${var.scale_up_time}:00${var.schedule_utc_offset}"
  scale_down_start = "${local.first_run_date}T${var.scale_down_time}:00${var.schedule_utc_offset}"

  nodepools_param = length(var.node_pool_names) > 0 ? { nodepools = join(",", var.node_pool_names) } : {}
}

resource "azurerm_automation_account" "this" {
  name                = "${var.environment}-nodepool-automation"
  location            = var.location
  resource_group_name = var.resource_group
  sku_name            = "Basic"

  identity {
    type = "SystemAssigned"
  }

  tags = {
    Environment = var.environment
  }
}

# Let the Automation Account's managed identity manage (scale) the AKS node pools.
resource "azurerm_role_assignment" "automation_aks" {
  scope                = var.aks_cluster_id
  role_definition_name = "Azure Kubernetes Service Contributor Role"
  principal_id         = azurerm_automation_account.this.identity[0].principal_id
}

# The main node pool lives in a custom VNet subnet. Writing/scaling an agent pool in a
# custom subnet re-validates the linked action Microsoft.Network/virtualNetworks/subnets/join/action
# on that subnet. The AKS Contributor role has no Network permissions, so without this the
# scale fails with LinkedAuthorizationFailed. Network Contributor includes subnets/join.
resource "azurerm_role_assignment" "automation_subnet_join" {
  scope                = var.aks_subnet_id
  role_definition_name = "Network Contributor"
  principal_id         = azurerm_automation_account.this.identity[0].principal_id
}

# The runbook uses Az cmdlets, but Automation Accounts ship only the legacy AzureRM
# modules by default. Import Az.Accounts and Az.Aks (Az.Aks depends on Az.Accounts).
resource "azurerm_automation_module" "az_accounts" {
  name                    = "Az.Accounts"
  resource_group_name     = var.resource_group
  automation_account_name = azurerm_automation_account.this.name

  module_link {
    uri = "https://www.powershellgallery.com/api/v2/package/Az.Accounts"
  }
}

resource "azurerm_automation_module" "az_aks" {
  name                    = "Az.Aks"
  resource_group_name     = var.resource_group
  automation_account_name = azurerm_automation_account.this.name

  module_link {
    uri = "https://www.powershellgallery.com/api/v2/package/Az.Aks"
  }

  depends_on = [azurerm_automation_module.az_accounts]
}

# Hash of the runbook script. A content change REPLACES the runbook instead of
# updating it in place, because in-place updates always fail with azurerm 5.x (see
# the lifecycle note on the runbook).
resource "terraform_data" "runbook_content" {
  input = filesha256("${path.module}/runbook.ps1")
}

resource "azurerm_automation_runbook" "scaler" {
  name                    = "${var.environment}-nodepool-scaler"
  location                = var.location
  resource_group_name     = var.resource_group
  automation_account_name = azurerm_automation_account.this.name
  log_verbose             = true
  log_progress            = true
  runbook_type            = "PowerShell72" # 5.1 sandbox: managed-identity login broken since 2026-11-24
  description             = "Stop the listed AKS node pools (or the whole cluster when none are listed) at night and start them in the morning. Pools are stopped (VMs deallocated), never drained, because draining cannot satisfy the Elasticsearch PDBs."

  content = file("${path.module}/runbook.ps1")

  # azurerm 5.x reads runbooks with API 2024-10-23, which reports a PowerShell 7.2
  # runbook as runbookType "PowerShell" (2023-11-01 still says "PowerShell72").
  # - Not ignoring runbook_type: every plan wants "PowerShell" -> "PowerShell72" and
  #   replaces the runbook (2026-12-19).
  # - Ignoring it: an in-place update then sends the read-back "PowerShell" and Azure
  #   rejects it with "Runbook Type cannot be modified" (2026-12-20).
  # So never update in place: ignore runbook_type AND content, and replace the
  # runbook when the script changes (create sends PowerShell72 from config). The job
  # schedules below are re-created with it (replace_triggered_by).
  lifecycle {
    ignore_changes       = [runbook_type, content]
    replace_triggered_by = [terraform_data.runbook_content]
  }

  depends_on = [azurerm_automation_module.az_aks]
}

# ---------------- Scale UP (morning) ----------------
resource "azurerm_automation_schedule" "scale_up" {
  name                    = "${var.environment}-scale-up"
  resource_group_name     = var.resource_group
  automation_account_name = azurerm_automation_account.this.name
  frequency               = "Week"
  interval                = 1
  week_days               = var.schedule_week_days
  timezone                = var.schedule_timezone
  start_time              = local.scale_up_start
  description             = "Start the scheduled node pools, or the whole cluster (weekday mornings). Pools return to their previous counts."

  # start_time is recomputed each plan (uses timestamp()); only the time-of-day
  # matters after creation, so ignore drift to avoid perpetual diffs / recreation.
  lifecycle {
    ignore_changes = [start_time]
  }
}

resource "azurerm_automation_job_schedule" "scale_up" {
  resource_group_name     = var.resource_group
  automation_account_name = azurerm_automation_account.this.name
  runbook_name            = azurerm_automation_runbook.scaler.name
  schedule_name           = azurerm_automation_schedule.scale_up.name

  # NOTE: Automation lowercases parameter names, so the keys here are lowercase.
  # No node count is passed: a started pool (or cluster) returns at its previous
  # count. nodepools is omitted when the list is empty -> whole-cluster mode.
  parameters = merge({
    subscriptionid = var.subscription_id
    resourcegroup  = var.resource_group
    clustername    = var.aks_cluster_name
    action         = "Start"
  }, local.nodepools_param)

  # Azure deletes a runbook's job schedules when the runbook is deleted, but Terraform
  # does not know that: recreate the link whenever the runbook is replaced or changed.
  lifecycle {
    replace_triggered_by = [azurerm_automation_runbook.scaler]
  }
}

# ---------------- Scale DOWN (night) ----------------
resource "azurerm_automation_schedule" "scale_down" {
  name                    = "${var.environment}-scale-down"
  resource_group_name     = var.resource_group
  automation_account_name = azurerm_automation_account.this.name
  frequency               = "Week"
  interval                = 1
  week_days               = var.schedule_week_days
  timezone                = var.schedule_timezone
  start_time              = local.scale_down_start
  description             = "Stop the scheduled node pools, or the whole cluster (weekday evenings; stays stopped over the weekend)."

  lifecycle {
    ignore_changes = [start_time]
  }
}

resource "azurerm_automation_job_schedule" "scale_down" {
  resource_group_name     = var.resource_group
  automation_account_name = azurerm_automation_account.this.name
  runbook_name            = azurerm_automation_runbook.scaler.name
  schedule_name           = azurerm_automation_schedule.scale_down.name

  parameters = merge({
    subscriptionid = var.subscription_id
    resourcegroup  = var.resource_group
    clustername    = var.aks_cluster_name
    action         = "Stop"
  }, local.nodepools_param)

  # Azure deletes a runbook's job schedules when the runbook is deleted, but Terraform
  # does not know that: recreate the link whenever the runbook is replaced or changed.
  lifecycle {
    replace_triggered_by = [azurerm_automation_runbook.scaler]
  }
}
