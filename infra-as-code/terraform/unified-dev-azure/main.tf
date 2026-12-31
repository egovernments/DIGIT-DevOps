provider "azurerm" {
  features {}
  subscription_id = "777e3e4b-0998-4759-adc2-e7b5b19a6b28"
}

terraform {
  backend "azurerm" {
    resource_group_name  = "unified-dev-rg"
    storage_account_name = "tfstatee6xu8"
    container_name       = "unified-dev-container"
    key                  = "terraform.tfstate"
  }
}

resource "azurerm_virtual_network" "vnet" {
  name                = "${var.resource_group}-virtual-network"
  address_space       = var.vnet_address_space
  location            = var.location
  resource_group_name = var.resource_group
}

resource "azurerm_subnet" "aks" {
  name                 = "${var.resource_group}-aks-subnet"
  resource_group_name  = var.resource_group
  virtual_network_name = azurerm_virtual_network.vnet.name
  address_prefixes     = var.aks_address_prefixes
}

# Give AKS system-assigned identity permission to join the subnet
resource "azurerm_role_assignment" "aks_subnet_network_contributor" {
  principal_id         = module.kubernetes.aks_principal_id
  role_definition_name = "Network Contributor"
  scope                = azurerm_subnet.aks.id
}

# Subnet for mainpool only. The cluster uses classic Azure CNI, so every node
# reserves max_pods + 1 IPs, and AKS sizes a pool's reservation by its MAX node
# count + surge. The /21 aks subnet (2043 IPs) was already over-committed (2376
# reserved), so no new pool could be created there (InsufficientSubnetSize,
# 2026-12-20). A /20 holds mainpool at 16 nodes x 51 IPs twice over (rotation).
resource "azurerm_subnet" "aks_main" {
  name                 = "${var.resource_group}-aks-main-subnet"
  resource_group_name  = var.resource_group
  virtual_network_name = azurerm_virtual_network.vnet.name
  address_prefixes     = var.aks_main_address_prefixes
}

resource "azurerm_role_assignment" "aks_main_subnet_network_contributor" {
  principal_id         = module.kubernetes.aks_principal_id
  role_definition_name = "Network Contributor"
  scope                = azurerm_subnet.aks_main.id
}

resource "azurerm_subnet" "postgres" {
  name                 = "${var.resource_group}-postgres-subnet"
  resource_group_name  = var.resource_group
  virtual_network_name = azurerm_virtual_network.vnet.name
  address_prefixes     = var.postgres_address_prefixes
  service_endpoint {
    service = "Microsoft.Storage"
  }

  delegation {
    name = "fs"

    service_delegation {
      name    = "Microsoft.DBforPostgreSQL/flexibleServers"
      actions = ["Microsoft.Network/virtualNetworks/subnets/join/action"]
    }
  }
}

# Create Public IP for Internet Gateway
resource "azurerm_public_ip" "public_ip" {
  name                = "${var.environment}-public-ip"
  resource_group_name = var.resource_group
  location            = var.location
  allocation_method   = "Static"
  sku                 = "Standard"
}

# Create NAT Gateway (optional, for private subnet internet access)
resource "azurerm_nat_gateway" "nat" {
  name                = "${var.environment}-nat-gateway"
  location            = var.location
  resource_group_name = var.resource_group
  sku_name            = "Standard"
}

resource "azurerm_nat_gateway_public_ip_association" "nat_assoc" {
  nat_gateway_id       = azurerm_nat_gateway.nat.id
  public_ip_address_id = azurerm_public_ip.public_ip.id
}

# Associate NAT with private subnet (to give it outbound access)
resource "azurerm_subnet_nat_gateway_association" "nat_private" {
  subnet_id      = azurerm_subnet.aks.id
  nat_gateway_id = azurerm_nat_gateway.nat.id
}

resource "azurerm_subnet_nat_gateway_association" "nat_aks_main" {
  subnet_id      = azurerm_subnet.aks_main.id
  nat_gateway_id = azurerm_nat_gateway.nat.id
}

resource "azurerm_private_dns_zone_virtual_network_link" "db_net_link" {
  name                = "${var.environment}VnetZone.com"
  private_dns_zone_id = azurerm_private_dns_zone.db.id
  virtual_network_id  = azurerm_virtual_network.vnet.id
}

resource "azurerm_private_dns_zone" "db" {
  name                = "${var.environment}.postgres.database.azure.com"
  resource_group_name = var.resource_group
}

module "kubernetes" {
  depends_on         = [azurerm_nat_gateway_public_ip_association.nat_assoc]
  source             = "../modules/kubernetes/azure"
  environment        = var.environment
  name               = var.environment
  location           = var.location
  resource_group     = var.resource_group
  vnet_subnet_id     = azurerm_subnet.aks.id
  os_disk_size_gb    = var.os_disk_size_gb
  kubernetes_version = var.kubernetes_version

  # Calico enforces Kubernetes NetworkPolicies. Without an engine, a NetworkPolicy
  # has no effect. Sherlog (monitoring-sherlog) needs it: its NetworkPolicy keeps
  # the agent away from Loki, Prometheus and Jaeger, so all data goes through the
  # redacting proxy.
  #
  # WARNING, read before you apply:
  # - Install Calico OUT-OF-BAND FIRST, the same way as OIDC above:
  #     az aks update -g unified-dev-rg -n <cluster> --network-policy calico
  #   This reimages all node pools at the same time (like a version upgrade).
  #   Only then apply this line. From no policy, azurerm REPLACES the cluster
  #   to set network_policy: `terraform plan` must show an in-place update or no
  #   change for the cluster, never "must be replaced".
  # - When Calico starts, the cluster also enforces the NetworkPolicies that exist
  #   today. Find them with `kubectl get networkpolicy -A` before the update, and
  #   test those workloads after it.
  # - Do not remove this line later: from calico to null also replaces the
  #   cluster. Upgrading calico -> cilium is in place (azurerm and az aks update).
  network_policy = "calico"

  # Always-on System pool (default_node_pool), tainted CriticalAddonsOnly. Also
  # hosts the 24/7 CI/CD control plane: Kargo, ingress-nginx, ARC controller/listeners.
  system_vm_size   = var.system_vm_size
  system_min_count = var.system_min_count
  system_max_count = var.system_max_count

  # The only workload pool (DIGIT, backbone, Argo CD, ThreatMapper), autoscaled;
  # stopped at night by the schedule
  main_vm_size        = var.main_vm_size
  main_min_count      = var.main_min_count
  main_max_count      = var.main_max_count
  main_max_pods       = var.main_max_pods
  main_vnet_subnet_id = azurerm_subnet.aks_main.id

  # ARC runner pods only, autoscaled 0..max, tainted dedicated=ci-runners:NoSchedule
  runners_vm_size         = var.runners_vm_size
  runners_max_count       = var.runners_max_count
  runners_os_disk_size_gb = var.runners_os_disk_size_gb
}

# Optional: Azure Automation + runbook + schedules that stop the workload node
# pool at night and start it in the morning, leaving the cluster, the System
# pool (Kargo, ingress-nginx, ARC controller, security-dashboard) and the runners
# pool up 24/7. A pool stop cordons and DRAINS the nodes (respecting PDBs) before
# deallocating them, so unified-dev runs without workload PDBs (Elasticsearch,
# ClickHouse, CNPG Postgres): a PDB there blocks the stop (2026-12-19).
# Set scheduled_node_pools = [] to go back to whole-cluster stop/start.
# Created only when var.scheduling = true.
module "scheduling" {
  count  = var.scheduling ? 1 : 0
  source = "../modules/scheduling/azure"

  environment     = var.environment
  resource_group  = var.resource_group
  location        = var.location
  subscription_id = var.subscription_id

  aks_cluster_id   = module.kubernetes.aks_cluster_id
  aks_cluster_name = module.kubernetes.aks_cluster_name
  node_pool_names  = var.scheduled_node_pools
  # The runbook only writes mainpool, and agent-pool writes re-check subnets/join
  # on that pool's subnet.
  aks_subnet_id = azurerm_subnet.aks_main.id

  desired_count       = var.main_min_count
  scale_up_time       = var.scale_up_time
  scale_down_time     = var.scale_down_time
  schedule_timezone   = var.schedule_timezone
  schedule_utc_offset = var.schedule_utc_offset
  schedule_week_days  = var.schedule_week_days
}

module "postgres-db" {
  source                 = "../modules/db/azure"
  environment            = var.environment
  resource_group         = var.resource_group
  location               = var.location
  sku_name               = var.db_sku_name
  storage_mb             = var.db_storage_mb
  backup_retention_days  = var.db_backup_retention_days
  administrator_login    = var.db_user
  administrator_password = var.db_password
  db_version             = var.db_version
  delegated_subnet_id    = azurerm_subnet.postgres.id
  private_dns_zone_id    = azurerm_private_dns_zone.db.id
}