# Unit tests for modules/kubernetes/azure. Mocked provider: no Azure subscription
# or credentials needed, nothing is created. Run: terraform init -backend=false && terraform test

mock_provider "azurerm" {}

variables {
  name               = "ci"
  resource_group     = "ci-rg"
  location           = "centralindia"
  environment        = "ci"
  vnet_subnet_id     = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/ci-rg/providers/Microsoft.Network/virtualNetworks/ci-vnet/subnets/aks"
  os_disk_size_gb    = 64
  kubernetes_version = "1.35"
  system_vm_size     = "Standard_D2s_v5"
  system_node_count  = 1
  main_vm_size       = "Standard_D4s_v5"
  main_node_count    = 3
}

run "cluster_security_defaults" {
  command = plan

  assert {
    condition     = azurerm_kubernetes_cluster.aks.role_based_access_control_enabled == true
    error_message = "Kubernetes RBAC must be on."
  }
  assert {
    condition     = azurerm_kubernetes_cluster.aks.default_node_pool[0].node_public_ip_enabled == false
    error_message = "System nodes must not get public IPs."
  }
  assert {
    condition     = azurerm_kubernetes_cluster.aks.identity[0].type == "SystemAssigned"
    error_message = "Cluster must use a system-assigned managed identity."
  }
  assert {
    condition     = length(azurerm_kubernetes_cluster.aks.api_server_access_profile) == 0
    error_message = "API server must stay unrestricted unless api_server_authorized_ip_ranges is set (CI runners have no fixed IP)."
  }
  assert {
    condition     = length(azurerm_kubernetes_cluster.aks.oms_agent) == 0
    error_message = "Container Insights must be off unless a workspace is given (billed per GB)."
  }
}

run "networking" {
  command = plan

  assert {
    condition = (
      azurerm_kubernetes_cluster.aks.network_profile[0].network_plugin == "azure" &&
      azurerm_kubernetes_cluster.aks.network_profile[0].outbound_type == "userAssignedNATGateway"
    )
    error_message = "Cluster must use Azure CNI with egress through the NAT gateway."
  }
  assert {
    condition = (
      azurerm_kubernetes_cluster.aks.network_profile[0].service_cidr == "10.2.0.0/16" &&
      azurerm_kubernetes_cluster.aks.network_profile[0].dns_service_ip == "10.2.0.10"
    )
    error_message = "Service CIDR / DNS IP changed: this recreates the cluster and may overlap the VNet."
  }
  assert {
    condition     = azurerm_kubernetes_cluster.aks.default_node_pool[0].vnet_subnet_id == var.vnet_subnet_id && azurerm_kubernetes_cluster_node_pool.main.vnet_subnet_id == var.vnet_subnet_id
    error_message = "Both node pools must use the given subnet."
  }
}

run "node_pools" {
  command = plan

  assert {
    condition     = azurerm_kubernetes_cluster.aks.default_node_pool[0].name == "systempool" && azurerm_kubernetes_cluster.aks.default_node_pool[0].node_count == 1
    error_message = "System pool must be systempool with system_node_count nodes."
  }
  assert {
    condition     = azurerm_kubernetes_cluster_node_pool.main.mode == "User" && azurerm_kubernetes_cluster_node_pool.main.name == "mainpool"
    error_message = "Main pool must be the User pool 'mainpool' (the scheduling runbook scales it to 0)."
  }
  assert {
    condition     = azurerm_kubernetes_cluster_node_pool.main.node_count == 3 && azurerm_kubernetes_cluster_node_pool.main.orchestrator_version == "1.35"
    error_message = "Main pool must follow main_node_count and kubernetes_version."
  }
}

run "hardening_opt_in" {
  command = plan

  variables {
    api_server_authorized_ip_ranges = ["203.0.113.10/32"]
    network_policy                  = "calico"
    log_analytics_workspace_id      = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/ci-rg/providers/Microsoft.OperationalInsights/workspaces/ci"
  }

  assert {
    condition     = azurerm_kubernetes_cluster.aks.api_server_access_profile[0].authorized_ip_ranges == toset(["203.0.113.10/32"])
    error_message = "Authorized IP ranges must reach the API server profile."
  }
  assert {
    condition     = azurerm_kubernetes_cluster.aks.network_profile[0].network_policy == "calico"
    error_message = "network_policy must reach the network profile."
  }
  assert {
    condition     = length(azurerm_kubernetes_cluster.aks.oms_agent) == 1
    error_message = "Container Insights must turn on when a workspace is given."
  }
}

run "rejects_zero_system_nodes" {
  command = plan

  variables {
    system_node_count = 0
  }

  expect_failures = [var.system_node_count]
}

run "rejects_unknown_network_policy" {
  command = plan

  variables {
    network_policy = "weave"
  }

  expect_failures = [var.network_policy]
}
