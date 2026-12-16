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

  # Always-on combined System + CI pool (default_node_pool). Hosts kube-system
  # and the GitHub Actions (ARC) runner pods on one always-on node.
  system_vm_size    = var.system_vm_size
  system_node_count = var.system_node_count

  # Main User pool that runs workloads and is scaled by the schedule
  main_vm_size    = var.main_vm_size
  main_node_count = var.node_count

  # Dedicated Jenkins pool, tainted dedicated=egov-jenkins:NoSchedule
  jenkins_vm_size    = var.jenkins_vm_size
  jenkins_node_count = var.jenkins_node_count

  # Dedicated security pool for the vulnerability dashboards, tainted dedicated=security:NoSchedule
  security_vm_size    = var.security_vm_size
  security_node_count = var.security_node_count
}

# Optional: Azure Automation + runbook + schedules to stop the AKS cluster at
# night and start it again in the morning. Cluster stop/start is used rather
# than draining the main node pool to 0: draining evicts pods, and eviction can
# never satisfy the Elasticsearch PDBs (3 masters, maxUnavailable 1), which is
# what broke the nightly job on 2026-08-21.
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
  node_pool_name   = module.kubernetes.main_node_pool_name
  aks_subnet_id    = azurerm_subnet.aks.id

  desired_count       = var.node_count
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