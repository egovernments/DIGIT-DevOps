output "vpc_id" {
  value = module.network.vpc_id
}

output "private_subnets" {
  value = module.network.private_subnets
}

output "public_subnets" {
  value = module.network.public_subnets
}


output "cluster_endpoint" {
  description = "Endpoint for EKS control plane."
  value       = module.eks.cluster_endpoint
}

output "db_instance_endpoint" {
  value = module.db.db_instance_endpoint
}


output "db_instance_name" {
  description = "The database name"
  value       = module.db.db_instance_name
}

output "db_instance_username" {
  description = "The master username for the database"
  value       = module.db.db_instance_username
  sensitive   = true
}

output "db_instance_port" {
  description = "The database port"
  value       = module.db.db_instance_port
}

output "s3_filestore_bucket" {
  description = "Name of the filestore bucket"
  value       = aws_s3_bucket.filestore_bucket.id
}
output "sops_kms_key_arn" {
  description = "SOPS KMS key ARN: put it in .sops.yaml (kms: ...)"
  value       = var.enable_sops_kms_key ? aws_kms_key.sops[0].arn : null
}

output "sops_kms_key_alias" {
  value = var.enable_sops_kms_key ? aws_kms_alias.sops[0].name : null
}

output "sops_argocd_role_arn" {
  description = "IRSA role for Argo CD's repo-server: deployment.argocd.sops.awsRoleArn"
  value       = var.enable_sops_kms_key && var.sops_argocd_irsa ? module.sops_argocd_irsa[0].arn : null
}

output "argocd_admin_password_command" {
  description = "Initial Argo CD admin password"
  value       = var.enable_argocd ? "kubectl -n argocd get secret argocd-initial-admin-secret -o jsonpath='{.data.password}' | base64 -d" : null
}

output "vault_unseal_kms_alias" {
  description = "KMS alias for vault.server.seal.awskms.kmsKeyId"
  value       = var.enable_vault_kms_unseal ? aws_kms_alias.vault_unseal[0].name : null
}

output "vault_unseal_role_arn" {
  description = "IRSA role for the vault ServiceAccount (eks.amazonaws.com/role-arn)"
  value       = var.enable_vault_kms_unseal ? module.vault_unseal_irsa[0].arn : null
}
