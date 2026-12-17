locals {
  # The five cluster-scaler Automation Accounts the hub is allowed to act on.
  automation_accounts = {
    "digit-lts"      = { rg = "digit-lts", name = "digit-lts-cluster-automation" }
    "unified-dev"    = { rg = "unified-dev-rg", name = "unified-dev-nodepool-automation" }
    "unified-qa"     = { rg = "unified-qa-rg", name = "unified-qa-nodepool-automation" }
    "unified-uat"    = { rg = "unified-uat-rg", name = "unified-uat-nodepool-automation" }
    "ng-central-dev" = { rg = "ng-central-dev-rg", name = "ng-central-dev-nodepool-automation" }
  }
}

resource "azurerm_resource_group" "hub" {
  name     = var.resource_group_name
  location = var.location
  tags     = var.tags
}

resource "azurerm_linux_virtual_machine" "hub" {
  name                  = var.vm_name
  resource_group_name   = azurerm_resource_group.hub.name
  location              = azurerm_resource_group.hub.location
  size                  = var.vm_size
  admin_username        = var.admin_username
  network_interface_ids = [azurerm_network_interface.hub.id]

  admin_ssh_key {
    username   = var.admin_username
    public_key = var.admin_ssh_public_key
  }

  identity {
    type = "SystemAssigned"
  }

  os_disk {
    caching              = "ReadWrite"
    storage_account_type = "StandardSSD_LRS"
    disk_size_gb         = 32
  }

  source_image_reference {
    publisher = "Canonical"
    offer     = "0001-com-ubuntu-server-jammy"
    sku       = "22_04-lts-gen2"
    version   = "latest"
  }

  custom_data = base64encode(file("${path.module}/cloud-init.yaml"))
  tags        = var.tags
}
