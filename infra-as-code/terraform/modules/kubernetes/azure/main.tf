# AZU-0041: the API server stays reachable from anywhere unless
# var.api_server_authorized_ip_ranges is set. The one-click workflow runs
# Terraform/helmfile from GitHub-hosted runners (no fixed egress IP), and the
# unified/demo clusters are operated the same way, so restricting by default
# would cut off the deploy path. Set the variable per environment to lock it down.
# AZU-0043: network policy is opt-in via var.network_policy. Turning it on for an
# existing cluster reimages every node pool, so the default keeps today's "none".
# AZU-0040: Container Insights is opt-in (var.log_analytics_workspace_id) because
# Log Analytics ingestion is billed per GB.
# AZU-0065: private clusters can't be enabled in place (the cluster is rebuilt)
# and need a jump host/VPN for CI; access is limited with authorized IPs instead.
#trivy:ignore:AZU-0040
#trivy:ignore:AZU-0041
#trivy:ignore:AZU-0043
#trivy:ignore:AZU-0065
resource "azurerm_kubernetes_cluster" "aks" {
  name                = var.name
  location            = var.location
  resource_group_name = var.resource_group
  dns_prefix          = var.name
  kubernetes_version  = var.kubernetes_version

  # Kubernetes RBAC (AZU-0042). This was already the provider default, so it is a
  # no-op for existing clusters; it is set explicitly so it can't be turned off.
  role_based_access_control_enabled = true

  # Restrict the public API server to these CIDRs (AZU-0041). Empty list = no
  # restriction (current behaviour). Remember to include the NAT gateway IP if
  # anything inside the cluster calls the public API endpoint.
  dynamic "api_server_access_profile" {
    for_each = length(var.api_server_authorized_ip_ranges) > 0 ? [1] : []
    content {
      authorized_ip_ranges = var.api_server_authorized_ip_ranges
    }
  }

  # Always-on SYSTEM node pool (small: 2 vCPU / 4 GiB by default).
  # AKS requires at least one System node running at all times to host kube-system
  # pods (CoreDNS, metrics-server, etc.), so this pool is NEVER scaled to zero.
  default_node_pool {
    name                        = "systempool"
    node_count                  = var.system_node_count
    max_pods                    = 100
    vm_size                     = var.system_vm_size
    vnet_subnet_id              = var.vnet_subnet_id
    node_public_ip_enabled      = false
    temporary_name_for_rotation = "tempsyspool"
    os_disk_size_gb             = var.os_disk_size_gb
  }

  identity {
    type = "SystemAssigned"
  }

  # Container Insights -> Log Analytics (AZU-0040). Off unless a workspace is given.
  dynamic "oms_agent" {
    for_each = var.log_analytics_workspace_id == null ? [] : [1]
    content {
      log_analytics_workspace_id = var.log_analytics_workspace_id
    }
  }

  # Required by azurerm v5. "Manual" = you manage node pools yourself
  # (no AKS Node Auto Provisioning / Karpenter), preserving current behavior.
  node_provisioning_profile {
    mode = "Manual"
  }

  network_profile {
    network_plugin = "azure"
    network_policy = var.network_policy       # null = none (current behaviour)
    outbound_type  = "userAssignedNATGateway" # Use NAT Gateway
    dns_service_ip = "10.2.0.10"
    service_cidr   = "10.2.0.0/16"
  }

  tags = {
    Environment = var.environment
  }
}

# Main USER node pool (4 vCPU / 16 GiB by default) that runs the DIGIT workloads.
# This is the pool the scheduling runbook scales to 0 at night and back to the
# desired count in the morning. It MUST be a User pool so it can reach 0 nodes.
resource "azurerm_kubernetes_cluster_node_pool" "main" {
  name                  = "mainpool"
  kubernetes_cluster_id = azurerm_kubernetes_cluster.aks.id
  mode                  = "User"
  vm_size               = var.main_vm_size
  node_count            = var.main_node_count
  max_pods              = 100
  vnet_subnet_id        = var.vnet_subnet_id
  os_disk_size_gb       = var.os_disk_size_gb
  orchestrator_version  = var.kubernetes_version
  # vm_size, os_disk_size_gb, max_pods, ... can only change by rotation: AKS adds this temporary
  # pool, moves the pods to it, rebuilds "mainpool" and removes the temporary pool again.
  temporary_name_for_rotation = "tempmainpool"

  # The scheduling runbook changes node_count out-of-band (0 at night / desired in
  # the morning), so ignore it here to stop Terraform fighting the schedule.
  lifecycle {
    ignore_changes = [node_count]
  }

  tags = {
    Environment = var.environment
  }
}
