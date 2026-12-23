#
# Variables Configuration. Check for REPLACE to substitute custom values. Check the description of each
# tag for more information
#

variable "cluster_name" {
  description = "Name of the Kubernetes cluster (EKS) and environment name"
  type        = string
  default     = "unified-sandbox" #REPLACE
  validation {
    condition = (
      length(var.cluster_name) >= 3 &&
      length(var.cluster_name) <= 40 &&
      can(regex("^[a-z][a-z0-9-]*[a-z0-9]$", var.cluster_name)) &&
      !can(regex("--", var.cluster_name)) # no consecutive hyphens
    )
    error_message = <<EOT
Cluster name must:
- Be 3 to 40 characters long
- Contain only lowercase letters, numbers, and hyphens
- Start with a lowercase letter and end with a letter or number
- Not contain consecutive hyphens
EOT
  }
}

variable "vpc_cidr_block" {
  description = "CIDR block"
  default = "10.30.0.0/16"
}

variable "network_availability_zones" {
  description = "Configure availability zones configuration for VPC. Leave as default for India. Recommendation is to have subnets in at least two availability zones"
  default = ["ap-south-1a", "ap-south-1b"] #REPLACE IF NEEDED
}

variable "availability_zones" {
  description = "Amazon EKS runs and scales the Kubernetes control plane across multiple AWS Availability Zones to ensure high availability. Specify a comma separated list to have a cluster spanning multiple zones. Note that this will have cost implications"
  default = ["ap-south-1b"] #REPLACE IF NEEDED
}

variable "kubernetes_version" {
  description = "kubernetes version"
  default = "1.35"
}

# PostgreSQL 18 is required by CREST: its migrations use uuidv7(), a built-in that does not
# exist before 18. RDS supports 15.18 -> 18.7 as a SINGLE-HOP major upgrade in ap-south-1
# (verified with: aws rds describe-db-engine-versions --engine postgres --engine-version 15.18
# --query 'DBEngineVersions[0].ValidUpgradeTarget[?IsMajorVersionUpgrade==`true`]').
#
# This instance is SHARED by every service on the sandbox (core, lpms, studio, keycloak), so
# changing this is a cluster-wide outage of 15-40 min and is only rolled back by restoring the
# pre-upgrade snapshot. Follow the runbook: snapshot -> set db_allow_major_version_upgrade
# -> apply -> verify -> re-pin. 18.6 is the conservative alternative to 18.7.
variable "db_version" {
  description = "DB version"
  default = "18.7"
}

# Opt-in guard for the major upgrade above. Keep false in normal operation; set true only for
# the single apply that performs the version change, then set it back.
variable "db_allow_major_version_upgrade" {
  description = "Allow an RDS MAJOR engine version upgrade on the next apply"
  type        = bool
  default     = false
}

variable "db_storage_gb" {
  description = "RDS allocated storage (GB). Sized for the digit-lts main database copy (~41 GB)."
  type        = number
  default     = 100
}

variable "db_max_storage_gb" {
  description = "RDS storage autoscaling ceiling (GB); 0 disables autoscaling."
  type        = number
  default     = 300
}

variable "db_apply_immediately" {
  description = "Apply RDS changes (storage, class, ...) now instead of in the next maintenance window."
  type        = bool
  default     = true
}

variable "db_instance_class" {
  description = "DB instance class"
  default = "db.t3.medium"
}

variable "architecture" {
  description = "Architecture for worker nodes (x86_64 or arm64)"
  type        = string
  default     = "x86_64"
  validation {
    condition     = contains(["x86_64", "arm64"], var.architecture)
    error_message = "Architecture must be either x86_64 or arm64."
  }
}

# Map of architecture → instance types
variable "instance_types_map" {
  description = "Map of instance types per architecture"
  type = map(list(string))
  default = {
    x86_64 = ["m5a.xlarge"]
    arm64  = ["t4g.xlarge"]
  }
}

# Optional override variable (if users want to specify directly)
variable "instance_types" {
  description = "List of instance types to use (optional — overrides architecture defaults)"
  type        = list(string)
  default     = []
}

variable "min_worker_nodes" {
  description = "eGov recommended below worker node counts as default for min nodes"
  default = "1" #REPLACE IF NEEDED
}

variable "desired_worker_nodes" {
  description = "eGov recommended below worker node counts as default for desired nodes"
  default = "3" #REPLACE IF NEEDED
}

variable "max_worker_nodes" {
  description = "eGov recommended below worker node counts as default for max nodes"
  default = "5" #REPLACE IF NEEDED
}

variable "db_name" {
  description = "RDS DB name. Make sure there are no hyphens or other special characters in the DB name. Else, DB creation will fail"
  type        = string
  default     = "sandboxdb" #REPLACE
  validation {
    condition = (
      length(var.db_name) >= 3 &&
      length(var.db_name) <= 40 &&
      can(regex("^[a-zA-Z][a-zA-Z0-9]*$", var.db_name))
    )
    error_message = <<EOT
DB name must:
- Be 3 to 40 characters long
- Contain only letters and numbers (no hyphens or special characters)
- Start with a letter
EOT
  }
}

variable "db_username" {
  description = "RDS database user name"
  type        = string
  default     = "sandboxadmin" #REPLACE
  validation {
    condition = (
      length(var.db_username) >= 3 &&
      length(var.db_username) <= 40 &&
      can(regex("^[a-zA-Z][a-zA-Z0-9]*$", var.db_username))
    )
    error_message = <<EOT
DB user name must:
- Be 3 to 40 characters long
- Contain only letters and numbers (no hyphens or special characters)
- Start with a letter
EOT
  }
}

variable "ami_id" {
  description = "Provide the AMI ID that supports your eks version for karpenter"
  default = {
    id   = "" #Replace if needed
    name = "" #Replace if needed
  }
}

variable "ami_family" {
  description = "Provide the AMI Family which is compatible with your ami_id provisioned by karpenter"
  default = {
    name = "AL2023" #Replace if needed
  }
}

variable "filestore_namespace" {
  description = "Provide the namespace to create filestore secret"
  default = "egov" #REPLACE  
}

variable "enable_karpenter" {
  description = "Enable the karpenter."
  type        = bool
  default     = false
}

variable "enable_ClusterAutoscaler" {
  description = "Enable the Cluster Autoscaler."
  type        = bool
  default     = false
}

#DO NOT fill in here. This will be asked at runtime
variable "db_password" {
  description = "RDS master password (provided at plan/apply time via -var)"
  type        = string
  validation {
    condition = (
      length(var.db_password) >= 8 &&
      length(var.db_password) <= 16 &&
      can(regex("^[a-z][a-zA-Z0-9#]*$", var.db_password))
    )
    error_message = <<EOT
DB password must:
- Be 8 to 16 characters long
- Start with a lowercase letter
- Use only letters, numbers, and # (RDS does not allow @, /, quotes or spaces)
EOT
  }
}

variable cloudwatch_eks_log_group_retention_in_days {
  default = "7"
}

# CIDRs allowed to reach the public EKS API endpoint, e.g. ["203.0.113.10/32"].
# Default = anywhere (current behaviour). Whoever runs Terraform, helm or kubectl
# (including CI runners) must be inside these ranges.
variable "endpoint_public_access_cidrs" {
  description = "CIDRs allowed to reach the public EKS API endpoint."
  type        = list(string)
  default     = ["0.0.0.0/0"]
}

# Optional hardening. Defaults keep existing environments unchanged.

# Protect the RDS instance from deletion. While true, `terraform destroy` fails.
variable "db_deletion_protection" {
  description = "Enable RDS deletion protection."
  type        = bool
  default     = false
}

# Send VPC flow logs to CloudWatch (billed per GB ingested).
variable "vpc_flow_logs" {
  description = "Enable VPC flow logs to CloudWatch Logs."
  type        = bool
  default     = false
}

# SOPS key for the environment's secrets file (sops.tf). Off by default.
variable "enable_sops_kms_key" {
  description = "Create a KMS key (alias: cluster name + -sops) for SOPS; the identity running Terraform can use and administer it."
  type        = bool
  default     = true
}

# More IAM users/roles that may encrypt and decrypt the secrets file (e.g. other operators' roles).
variable "sops_key_additional_principals" {
  description = "Extra IAM principal ARNs allowed to encrypt/decrypt with the SOPS key."
  type        = list(string)
  default     = []
}

# IRSA role for Argo CD's repo-server (argocd/argocd-repo-server) to decrypt the secrets file.
# Set its ARN (output sops_argocd_role_arn) as deployment.argocd.sops.awsRoleArn in the environment file.
variable "sops_argocd_irsa" {
  description = "Create an IRSA role that lets Argo CD's repo-server decrypt with the SOPS key (needs enable_sops_kms_key)."
  type        = bool
  default     = true
}

# Argo CD installed by Terraform (argocd.tf); AppProjects / ApplicationSets live in Git (egovernments/DIGIT-DevOps).
# Keep deployment.argocd.enabled: false in the environment file (Terraform owns Argo CD).
variable "enable_argocd" {
  description = "Install Argo CD (with the digit-saas-helmfile plugin and the SOPS identity)."
  type        = bool
  default     = true
}

variable "argocd_chart_version" {
  description = "helm.digit.org digit3/backbone argo-cd chart version."
  type        = string
  default     = "3.0.0"
}

variable "argocd_domain" {
  description = "Serve the Argo CD UI at https://<domain>/argocd (empty = no ingress; use kubectl port-forward)."
  type        = string
  default     = "try.digit.org"
}

# age key of the secrets file, if it is age-encrypted (alone or next to the KMS key): the contents of the
# age key file. TF_VAR_argocd_sops_age_key="$(cat ~/.config/sops/age/<env>.txt)". Empty = KMS only.
variable "argocd_sops_age_key" {
  description = "age private key (key file contents) for SOPS in Argo CD; empty = KMS only."
  type        = string
  default     = "try.digit.org"
  sensitive   = true
}

# Tools the repo-server downloads at start for Helm sources with secrets:// values files (as on digit-lts).
variable "argocd_sops_version" {
  description = "sops version for the Argo CD repo-server (helm-secrets)."
  type        = string
  default     = "3.9.3"
}

variable "argocd_helm_secrets_version" {
  description = "helm-secrets plugin version for the Argo CD repo-server."
  type        = string
  default     = "4.7.7"
}

variable "argocd_oauth2_proxy_auth_url" {
  description = "nginx auth-url gating the Argo CD UI (oauth2-proxy, as on test-lts). Empty = no gate."
  type        = string
  default     = "http://oauth2-proxy.backbone.svc.cluster.local:4180/oauth2/auth"
}

variable "enable_vault_kms_unseal" {
  description = "Create the KMS key + IRSA role (backbone:vault) for Vault auto-unseal (vault.tf)."
  type        = bool
  default     = true
}

variable "filestore_public_read" {
  description = "Make the filestore bucket publicly readable (anonymous s3:GetObject). Default false: files are served only through presigned URLs signed by egov-filestore."
  type        = bool
  default     = false
}

# GitHub login inside Argo CD (Dex). Callback: https://<argocd_domain>/argocd/api/dex/callback
# (a GitHub OAuth App whose callback URL is https://<argocd_domain>/ covers it). Empty client id = off.
variable "argocd_github_client_id" {
  description = "GitHub OAuth App client ID for Argo CD SSO (Dex). Empty = no GitHub login in Argo CD."
  type        = string
  default     = ""
}

variable "argocd_github_client_secret" {
  description = "GitHub OAuth App client secret for Argo CD SSO. Pass as TF_VAR_argocd_github_client_secret."
  type        = string
  default     = ""
  sensitive   = true
}

variable "argocd_github_org" {
  description = "GitHub organisation whose teams may log in to Argo CD."
  type        = string
  default     = "egovernments"
}

variable "argocd_github_team_roles" {
  description = "GitHub team slug -> Argo CD built-in role (admin | readonly)."
  type        = map(string)
  default = {
    "micro-service-devops" = "admin"
    "digit-lts"            = "readonly"
    "esmagico"             = "readonly"
    # CREST UAT. readonly is the BASE role (it is also what lets Dex load the team at all --
    # this map is the `orgs.teams` allow-list for the GitHub connector). Project-scoped write
    # on the crest apps comes from role:crest-uat in argocd_extra_rbac_policy_csv below;
    # Argo CD unions the permissions of every role a user holds.
    "crest"                = "readonly"
  }
}

# Extra policy.csv lines appended after the team -> built-in role bindings. Argo CD's built-in
# roles are all-or-nothing (admin or readonly), so anything scoped to ONE project has to be a
# custom role defined here.
#
# role:crest-uat = manage the CREST UAT applications and nothing else: sync, restart/refresh
# actions, rollback and pod logs/exec within the `crest` AppProject. No access to core, lpms,
# studio, backbone or security apps, and no cluster/repo/account administration.
variable "argocd_extra_rbac_policy_csv" {
  description = "Extra Argo CD policy.csv lines (custom project-scoped roles and their group bindings)."
  type        = string
  default     = <<-EOT
    p, role:crest-uat, applications, get, crest/*, allow
    p, role:crest-uat, applications, sync, crest/*, allow
    p, role:crest-uat, applications, action/*, crest/*, allow
    p, role:crest-uat, applications, override, crest/*, allow
    p, role:crest-uat, logs, get, crest/*, allow
    p, role:crest-uat, exec, create, crest/*, allow
    p, role:crest-uat, projects, get, crest, allow
    g, egovernments:crest, role:crest-uat
  EOT
}

# EKS access entries: IAM principal ARN -> Kubernetes groups (authentication_mode is
# API_AND_CONFIG_MAP, so these are honoured). The group name is what the in-cluster
# RoleBinding binds; namespace-scoped permissions themselves live in
# argocd/rbac/crest-team-access.yaml, NOT here -- an access entry only establishes identity.
#
# Deliberately empty by default: fill in the real principals, e.g.
#   eks_access_entries = {
#     nikhil   = { principal_arn = "arn:aws:iam::349271159511:user/nikhil",   kubernetes_groups = ["crest-uat"] }
#     priyanga = { principal_arn = "arn:aws:iam::349271159511:user/priyanga", kubernetes_groups = ["crest-uat"] }
#     alisha   = { principal_arn = "arn:aws:iam::349271159511:user/alisha",   kubernetes_groups = ["crest-uat"] }
#   }
# None of these IAM users exist in account 349271159511 yet -- create them (or map an existing
# SSO role) before applying. See the runbook.
variable "eks_access_entries" {
  description = "EKS access entries keyed by a short name: {principal_arn, kubernetes_groups}."
  type        = any
  default     = {}
}

variable "argocd_admin_enabled" {
  description = "Keep Argo CD's local admin account (break-glass). Set false once GitHub login works."
  type        = bool
  default     = true
}
