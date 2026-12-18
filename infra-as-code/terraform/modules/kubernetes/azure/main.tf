resource "azurerm_kubernetes_cluster" "aks" {
  name                = var.name
  location            = var.location
  resource_group_name = var.resource_group
  dns_prefix          = var.name
  kubernetes_version  = var.kubernetes_version

  # OIDC issuer + Workload Identity. Enabled out-of-band via `az aks update` so
  # the ArgoCD repo-server can decrypt Azure Key Vault-backed SOPS files. Pinned
  # here so Terraform does not revert it back to the provider default (false).
  oidc_issuer_enabled       = true
  workload_identity_enabled = true

  # Always-on SYSTEM node pool. AKS requires at least one System node running at
  # all times to host kube-system pods (CoreDNS, metrics-server, etc.), so this pool
  # is NEVER scaled to zero and is not touched by the night schedule.
  #
  # Tainted CriticalAddonsOnly=true:NoSchedule: when the User pools are stopped at
  # night their pods go Pending, and without the taint they would all try to land
  # here (and the autoscaler would grow this pool to fit them). Besides kube-system,
  # only the 24/7 CI/CD control plane tolerates the taint: Kargo, ingress-nginx
  # (kargo.digit.org) and the ARC controller + listeners. ARC runner pods do NOT
  # run here -- they have their own scale-from-zero `runners` pool below.
  default_node_pool {
    name                         = "systempool"
    only_critical_addons_enabled = true
    auto_scaling_enabled         = true
    min_count                    = var.system_min_count
    max_count                    = var.system_max_count
    node_count                   = var.system_min_count
    max_pods                     = 100
    vm_size                      = var.system_vm_size
    orchestrator_version         = var.kubernetes_version
    vnet_subnet_id               = var.vnet_subnet_id
    node_public_ip_enabled       = false
    temporary_name_for_rotation  = "tempsyspool"
    os_disk_size_gb              = var.os_disk_size_gb

    # Pinned to the live AKS defaults so Terraform does not churn this block to
    # null on every plan (azurerm re-applies a 10% surge default regardless).
    upgrade_settings {
      max_surge = "10%"
    }
  }

  identity {
    type = "SystemAssigned"
  }

  # Required by azurerm v5. "Manual" = you manage node pools yourself
  # (no AKS Node Auto Provisioning / Karpenter), preserving current behavior.
  node_provisioning_profile {
    mode = "Manual"
  }

  network_profile {
    network_plugin = "azure"
    outbound_type  = "userAssignedNATGateway" # Use NAT Gateway
    dns_service_ip = "10.2.0.10"
    service_cidr   = "10.2.0.0/16"
  }

  tags = {
    Environment = var.environment
  }

  # The autoscaler owns the System pool's node count.
  lifecycle {
    ignore_changes = [default_node_pool[0].node_count]
  }
}

# Main USER node pool (4 vCPU / 16 GiB by default) that runs the DIGIT workloads.
# The scheduling runbook stops this pool at night and starts it in the morning.
# It MUST be a User pool (System pools cannot be stopped).
resource "azurerm_kubernetes_cluster_node_pool" "main" {
  name                  = "mainpool"
  kubernetes_cluster_id = azurerm_kubernetes_cluster.aks.id
  mode                  = "User"
  vm_size               = var.main_vm_size
  # A vm_size change rotates the pool through a temporary pool instead of failing.
  # The rotation drains mainpool, which hosts Elasticsearch pods: their PDBs
  # (maxUnavailable 1) pace it, so apply a size change in a watched window.
  temporary_name_for_rotation = "tempmainpool"
  node_count                  = var.main_node_count
  max_pods                    = 100
  vnet_subnet_id              = var.vnet_subnet_id
  os_disk_size_gb             = var.os_disk_size_gb
  orchestrator_version        = var.kubernetes_version

  # Pinned to live so Terraform does not churn this block to null (see systempool).
  upgrade_settings {
    max_surge = "10%"
  }

  # The scheduling runbook changes node_count out-of-band (0 at night / desired in
  # the morning), so ignore it here to stop Terraform fighting the schedule.
  lifecycle {
    ignore_changes = [node_count]
  }

  tags = {
    Environment = var.environment
  }
}

# Dedicated security pool for the vulnerability dashboards (Deepfence
# ThreatMapper), tainted dedicated=security:NoSchedule. Created only when
# security_node_count > 0.
resource "azurerm_kubernetes_cluster_node_pool" "security" {
  count                 = var.security_node_count > 0 ? 1 : 0
  name                  = "securitypool"
  kubernetes_cluster_id = azurerm_kubernetes_cluster.aks.id
  mode                  = "User"
  vm_size               = var.security_vm_size
  node_count            = var.security_node_count
  max_pods              = 100
  vnet_subnet_id        = var.vnet_subnet_id
  os_disk_size_gb       = var.os_disk_size_gb
  orchestrator_version  = var.kubernetes_version

  node_labels = {
    dedicated = "security"
  }

  node_taints = [
    "dedicated=security:NoSchedule",
  ]

  upgrade_settings {
    max_surge = "10%"
  }

  tags = {
    Environment = var.environment
  }
}

# CI runner pool for the GitHub Actions (ARC) runner pods only. Autoscaled from
# zero: nodes exist only while workflow jobs run, day or night. Tainted and
# labelled dedicated=ci-runners so nothing else lands here; the ARC runner scale
# sets carry the matching toleration + nodeSelector. Runners request 1 CPU / 1 GiB
# (limit 3 CPU / 4 GiB), so a 4 vCPU node holds 3 runners; max_count 4 covers the
# 12 concurrent runners the two scale sets allow (egovernments 8 + digitnxt 4).
# Not in the night schedule: the autoscaler already takes it to 0 when idle.
resource "azurerm_kubernetes_cluster_node_pool" "runners" {
  count                 = var.runners_max_count > 0 ? 1 : 0
  name                  = "runners"
  kubernetes_cluster_id = azurerm_kubernetes_cluster.aks.id
  mode                  = "User"
  vm_size               = var.runners_vm_size
  auto_scaling_enabled  = true
  min_count             = 0
  max_count             = var.runners_max_count
  max_pods              = 50
  vnet_subnet_id        = var.vnet_subnet_id
  os_disk_size_gb       = var.runners_os_disk_size_gb
  orchestrator_version  = var.kubernetes_version

  node_labels = {
    dedicated = "ci-runners"
  }

  node_taints = [
    "dedicated=ci-runners:NoSchedule",
  ]

  upgrade_settings {
    max_surge = "10%"
  }

  # The autoscaler owns the node count.
  lifecycle {
    ignore_changes = [node_count]
  }

  tags = {
    Environment = var.environment
  }
}
