# SOPS key: a KMS key that encrypts the environment's secrets file (environments/<env>-secrets.yaml).
# Off by default (var.enable_sops_kms_key). When on:
#   - KMS key with yearly rotation, alias "alias/<cluster_name>-sops";
#   - the identity running Terraform can encrypt, decrypt and administer it: the IAM user that creates the
#     infra (for an assumed role it would be the role, not the temporary session);
#   - optional extra principals (var.sops_key_additional_principals) may encrypt and decrypt;
#   - optional IRSA role for Argo CD's repo-server (var.sops_argocd_irsa): decrypt only. Put its ARN in the
#     environment file: deployment.argocd.sops.awsRoleArn.
# Use the key in .sops.yaml:   kms: <output sops_kms_key_arn>

# The role behind an assumed-role session (or the user itself when not assumed).
data "aws_iam_session_context" "current" {
  arn = data.aws_caller_identity.current.arn
}

locals {
  sops_creator_arn = data.aws_iam_session_context.current.issuer_arn
  sops_users       = distinct(concat([local.sops_creator_arn], var.sops_key_additional_principals))
}

data "aws_iam_policy_document" "sops_key" {
  count = var.enable_sops_kms_key ? 1 : 0

  # Standard KMS default: the account may grant access through IAM policies. Keeps the key manageable
  # by account administrators even if a named principal below is deleted (no lockout).
  statement {
    sid       = "EnableIAMPolicies"
    effect    = "Allow"
    actions   = ["kms:*"]
    resources = ["*"]
    principals {
      type        = "AWS"
      identifiers = ["arn:aws:iam::${data.aws_caller_identity.current.account_id}:root"]
    }
  }

  # The identity that creates the infra administers the key.
  statement {
    sid    = "KeyAdministration"
    effect = "Allow"
    actions = [
      "kms:Describe*", "kms:Get*", "kms:List*",
      "kms:Create*", "kms:Put*", "kms:Update*", "kms:Enable*", "kms:Disable*",
      "kms:Revoke*", "kms:Delete*", "kms:TagResource", "kms:UntagResource",
      "kms:ScheduleKeyDeletion", "kms:CancelKeyDeletion", "kms:RotateKeyOnDemand",
    ]
    resources = ["*"]
    principals {
      type        = "AWS"
      identifiers = [local.sops_creator_arn]
    }
  }

  # Encrypt / decrypt the secrets file with sops: the creator and any extra principals.
  statement {
    sid    = "SopsEncryptDecrypt"
    effect = "Allow"
    actions = [
      "kms:Encrypt", "kms:Decrypt", "kms:ReEncrypt*",
      "kms:GenerateDataKey", "kms:GenerateDataKeyWithoutPlaintext", "kms:DescribeKey",
    ]
    resources = ["*"]
    principals {
      type        = "AWS"
      identifiers = local.sops_users
    }
  }
}

resource "aws_kms_key" "sops" {
  count                   = var.enable_sops_kms_key ? 1 : 0
  description             = "${var.cluster_name} SOPS key (environment secrets file)"
  enable_key_rotation     = true # AWS-0065
  deletion_window_in_days = 30
  policy                  = data.aws_iam_policy_document.sops_key[0].json

  tags = {
    "KubernetesCluster" = var.cluster_name
    "Name"              = "${var.cluster_name}-sops"
  }
}

resource "aws_kms_alias" "sops" {
  count         = var.enable_sops_kms_key ? 1 : 0
  name          = "alias/${var.cluster_name}-sops"
  target_key_id = aws_kms_key.sops[0].key_id
}

# Argo CD (repo-server) decrypts the secrets file in its helmfile sidecar: decrypt only.
resource "aws_iam_policy" "sops_argocd_decrypt" {
  count       = var.enable_sops_kms_key && var.sops_argocd_irsa ? 1 : 0
  name        = "${var.cluster_name}-sops-argocd-decrypt"
  description = "Argo CD repo-server: decrypt the ${var.cluster_name} SOPS secrets file"
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid      = "SopsDecrypt"
      Effect   = "Allow"
      Action   = ["kms:Decrypt", "kms:DescribeKey"]
      Resource = aws_kms_key.sops[0].arn
    }]
  })
  tags = {
    "KubernetesCluster" = var.cluster_name
  }
}

module "sops_argocd_irsa" {
  count      = var.enable_sops_kms_key && var.sops_argocd_irsa ? 1 : 0
  depends_on = [module.eks]
  source     = "terraform-aws-modules/iam/aws//modules/iam-role-for-service-accounts"
  version    = "6.6.1"
  name       = "argocd-sops-${var.cluster_name}"
  policies = {
    sops = aws_iam_policy.sops_argocd_decrypt[0].arn
  }
  oidc_providers = {
    this = {
      provider_arn               = module.eks.oidc_provider_arn
      namespace_service_accounts = ["argocd:argocd-repo-server"]
    }
  }
  tags = {
    "KubernetesCluster" = var.cluster_name
    "Name"              = var.cluster_name
  }
}
