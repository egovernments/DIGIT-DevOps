provider "azurerm" {
  features {}
  subscription_id = "<subscription_id>"
}

provider "kubernetes" {
  host                   = module.kubernetes.host
  client_certificate     = base64decode(module.kubernetes.client_certificate)
  client_key             = base64decode(module.kubernetes.client_key)
  cluster_ca_certificate = base64decode(module.kubernetes.cluster_ca_certificate)
}

terraform {
  required_version = ">= 1.3.0"

  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 5.0"
    }
    kubernetes = {
      source  = "hashicorp/kubernetes"
      version = "~> 2.0"
    }
  }

  backend "azurerm" {
    resource_group_name  = "<resource_group>"
    storage_account_name = "<storage_account_name>"
    container_name       = "<environment>-container"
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
  name                  = "${var.environment}VnetZone.com"
  private_dns_zone_id   = azurerm_private_dns_zone.db.id
  virtual_network_id    = azurerm_virtual_network.vnet.id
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

  # Small always-on System pool (default_node_pool)
  system_vm_size    = var.system_vm_size
  system_node_count = var.system_node_count

  # Main User pool that runs workloads and is scaled by the schedule
  main_vm_size    = var.main_vm_size
  main_node_count = var.node_count

  # Optional hardening; defaults keep today's behaviour (see variables.tf)
  api_server_authorized_ip_ranges = var.api_server_authorized_ip_ranges
  network_policy                  = var.network_policy
  log_analytics_workspace_id      = var.log_analytics_workspace_id
}

# Optional: Azure Automation + runbook + schedules to scale the main node pool
# down to 0 at night and back up to the desired count in the morning.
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
  extensions             = var.db_extensions
  delegated_subnet_id    = azurerm_subnet.postgres.id
  private_dns_zone_id    = azurerm_private_dns_zone.db.id
}
# egov-filestore blob storage
# AZU-0012: egov-filestore hands out SAS URLs that browsers fetch directly, and the
# public-assets container is served to anonymous users, so the account must stay
# reachable from the internet (network rules apply to SAS requests too).
# AZU-0057: Trivy only checks the legacy queue-service logging, which this account
# doesn't use; use Azure Monitor diagnostic settings for blob access logs.
# AZU-0060: encrypted with Microsoft-managed keys; a customer-managed key needs a
# Key Vault key and identity wiring per environment.
# AZU-0061: infrastructure (double) encryption can only be set when the account is
# created - changing it would replace the account and lose its data.
#trivy:ignore:AZU-0057
#trivy:ignore:AZU-0060
#trivy:ignore:AZU-0061
#trivy:ignore:AZU-0012
resource "azurerm_storage_account" "filestore" {
  name                            = var.filestore_storage_account_name
  resource_group_name             = var.resource_group
  location                        = var.location
  account_tier                    = "Standard"
  account_replication_type        = "LRS"
  allow_nested_items_to_be_public = true

  tags = {
    environment = var.environment
  }
}

resource "azurerm_storage_container" "filestore" {
  name                  = var.filestore_container_name
  storage_account_id    = azurerm_storage_account.filestore.id
  container_access_type = "private"
}

# AZU-0007: public-assets is anonymous-read by design (UI logos/static assets).
# Private files go to the "filestore" container above.
#trivy:ignore:AZU-0007
resource "azurerm_storage_container" "public_assets" {
  name                  = var.public_assets_container_name
  storage_account_id    = azurerm_storage_account.filestore.id
  container_access_type = "blob"
}

resource "kubernetes_namespace" "filestore" {
  metadata {
    name = var.filestore_namespace
  }
}

resource "kubernetes_secret" "egov_filestore" {
  depends_on = [kubernetes_namespace.filestore]
  metadata {
    name      = "egov-filestore"
    namespace = var.filestore_namespace
  }
  data = {
    account-name = azurerm_storage_account.filestore.name
    account-key  = azurerm_storage_account.filestore.primary_access_key
  }
  type = "Opaque"
}
