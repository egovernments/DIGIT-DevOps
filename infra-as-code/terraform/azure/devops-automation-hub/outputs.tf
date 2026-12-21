output "resource_group" {
  value = azurerm_resource_group.hub.name
}

output "vm_public_ip" {
  value = azurerm_public_ip.hub.ip_address
}

output "vm_identity_principal_id" {
  description = "System-assigned identity holding automation-runbook-operator on the scaler accounts."
  value       = azurerm_linux_virtual_machine.hub.identity[0].principal_id
}

output "key_vault_name" {
  value = azurerm_key_vault.hub.name
}

output "scaler_accounts" {
  value = { for k, a in data.azurerm_automation_account.scaler : k => a.id }
}

output "saarthi_identity_client_id" {
  description = "UAMI client-id for the Saarthi pod ServiceAccount annotation (chart value workloadIdentity.clientId)."
  value       = azurerm_user_assigned_identity.saarthi.client_id
}
