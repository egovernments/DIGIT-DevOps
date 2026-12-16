# Unit tests for modules/kubernetes/azure. Mocked provider: no Azure subscription
# or credentials needed, nothing is created. Run: terraform init -backend=false && terraform test

mock_provider "azurerm" {
  mock_resource "azurerm_kubernetes_cluster" {
    defaults = {
      # Node pools validate kubernetes_cluster_id as an AKS resource ID.
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/ci-rg/providers/Microsoft.ContainerService/managedClusters/ci"
      # The kube_config outputs index [0], so the mock must return one entry.
      kube_config = [{
        client_key             = "mock"
        client_certificate     = "mock"
        cluster_ca_certificate = "mock"
        username               = "mock"
        password               = "mock"
        host                   = "https://ci.example"
      }]
    }
  }
}

variables {
  name                = "ci"
  environment         = "ci"
  location            = "centralindia"
  resource_group      = "ci-rg"
  vnet_subnet_id      = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/ci-rg/providers/Microsoft.Network/virtualNetworks/ci-vnet/subnets/aks"
  os_disk_size_gb     = 64
  kubernetes_version  = "1.35"
  system_vm_size      = "Standard_B2s"
  system_node_count   = 1
  main_vm_size        = "Standard_D4s_v3"
  main_node_count     = 8
  jenkins_vm_size     = "Standard_D4s_v3"
  jenkins_node_count  = 2
  security_vm_size    = "Standard_D4as_v5"
  security_node_count = 1
}

run "cluster_settings" {
  command = plan

  assert {
    condition     = azurerm_kubernetes_cluster.aks.oidc_issuer_enabled == true && azurerm_kubernetes_cluster.aks.workload_identity_enabled == true
    error_message = "OIDC issuer and Workload Identity must stay on (Argo CD SOPS decryption depends on them)."
  }
  assert {
    condition     = azurerm_kubernetes_cluster.aks.identity[0].type == "SystemAssigned"
    error_message = "Cluster must use a system-assigned identity."
  }
  assert {
    condition = (
      azurerm_kubernetes_cluster.aks.network_profile[0].network_plugin == "azure" &&
      azurerm_kubernetes_cluster.aks.network_profile[0].outbound_type == "userAssignedNATGateway" &&
      azurerm_kubernetes_cluster.aks.network_profile[0].service_cidr == "10.2.0.0/16"
    )
    error_message = "Network profile must be Azure CNI behind the NAT gateway with service CIDR 10.2.0.0/16."
  }
  assert {
    condition     = azurerm_kubernetes_cluster.aks.node_provisioning_profile[0].mode == "Manual"
    error_message = "Node provisioning must stay Manual (no Node Auto Provisioning)."
  }
}

run "system_pool" {
  command = plan

  assert {
    condition     = azurerm_kubernetes_cluster.aks.default_node_pool[0].name == "systempool" && azurerm_kubernetes_cluster.aks.default_node_pool[0].node_count == 1
    error_message = "System pool must be 'systempool' with system_node_count nodes."
  }
  assert {
    condition     = azurerm_kubernetes_cluster.aks.default_node_pool[0].node_public_ip_enabled == false
    error_message = "Nodes must not get public IPs."
  }
}

run "user_pools" {
  command = plan

  assert {
    condition     = azurerm_kubernetes_cluster_node_pool.main.mode == "User" && azurerm_kubernetes_cluster_node_pool.main.name == "mainpool"
    error_message = "Main pool must be a User pool (so the schedule can take it to 0)."
  }
  assert {
    condition     = length(azurerm_kubernetes_cluster_node_pool.jenkins) == 1 && contains(azurerm_kubernetes_cluster_node_pool.jenkins[0].node_taints, "dedicated=egov-jenkins:NoSchedule")
    error_message = "Jenkins pool must exist and carry the dedicated=egov-jenkins:NoSchedule taint."
  }
  assert {
    condition     = length(azurerm_kubernetes_cluster_node_pool.security) == 1 && contains(azurerm_kubernetes_cluster_node_pool.security[0].node_taints, "dedicated=security:NoSchedule")
    error_message = "Security pool must exist and carry the dedicated=security:NoSchedule taint."
  }
}

run "optional_pools_off_at_zero" {
  command = plan

  variables {
    jenkins_node_count  = 0
    security_node_count = 0
  }

  assert {
    condition     = length(azurerm_kubernetes_cluster_node_pool.jenkins) == 0 && length(azurerm_kubernetes_cluster_node_pool.security) == 0
    error_message = "Jenkins and security pools must not be created when their count is 0."
  }
}

run "outputs_wired" {
  command = apply # mocked: computed attributes get fake values

  assert {
    condition     = output.aks_cluster_name == "ci" && output.main_node_pool_name == "mainpool" && output.jenkins_node_pool_name == "jenkins"
    error_message = "Name outputs must return the cluster and pool names."
  }
}
