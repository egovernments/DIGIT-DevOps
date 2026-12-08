# Vault auto-unseal with AWS KMS (backbone `vault` chart, server.seal.type: awskms).
# Vault unseals itself on every restart: no unseal keys to type in. It still has to be
# initialised once (`vault operator init` -> recovery keys + root token).
#
# The vault server's ServiceAccount (namespace backbone, name vault) assumes the IRSA role
# vault-unseal-<cluster> and may only use this key. In the env files:
#   vault.server.seal: {type: awskms, awskms: {region: <region>, kmsKeyId: alias/<cluster>-vault-unseal}}
#   vault.server.serviceAccount.annotations."eks.amazonaws.com/role-arn": <output vault_unseal_role_arn>
#     (the role name carries a random suffix: copy the output, do not guess it)

resource "aws_kms_key" "vault_unseal" {
  count                   = var.enable_vault_kms_unseal ? 1 : 0
  description             = "${var.cluster_name} Vault auto-unseal key"
  enable_key_rotation     = true # AWS-0065
  deletion_window_in_days = 30

  tags = {
    "KubernetesCluster" = var.cluster_name
    "Name"              = "${var.cluster_name}-vault-unseal"
  }
}

resource "aws_kms_alias" "vault_unseal" {
  count         = var.enable_vault_kms_unseal ? 1 : 0
  name          = "alias/${var.cluster_name}-vault-unseal"
  target_key_id = aws_kms_key.vault_unseal[0].key_id
}

resource "aws_iam_policy" "vault_unseal" {
  count       = var.enable_vault_kms_unseal ? 1 : 0
  name        = "${var.cluster_name}-vault-unseal"
  description = "Vault server: auto-unseal with the ${var.cluster_name} Vault KMS key"
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid      = "VaultUnseal"
      Effect   = "Allow"
      Action   = ["kms:Encrypt", "kms:Decrypt", "kms:DescribeKey"]
      Resource = aws_kms_key.vault_unseal[0].arn
    }]
  })
  tags = {
    "KubernetesCluster" = var.cluster_name
  }
}

module "vault_unseal_irsa" {
  count      = var.enable_vault_kms_unseal ? 1 : 0
  depends_on = [module.eks]
  source     = "terraform-aws-modules/iam/aws//modules/iam-role-for-service-accounts"
  version    = "6.6.1"
  name       = "vault-unseal-${var.cluster_name}"
  policies = {
    unseal = aws_iam_policy.vault_unseal[0].arn
  }
  oidc_providers = {
    this = {
      provider_arn               = module.eks.oidc_provider_arn
      namespace_service_accounts = ["backbone:vault"]
    }
  }
  tags = {
    "KubernetesCluster" = var.cluster_name
    "Name"              = var.cluster_name
  }
}
