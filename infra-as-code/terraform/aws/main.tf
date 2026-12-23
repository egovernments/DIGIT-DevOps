terraform {
  backend "s3" {
    bucket = "unified-sandbox-state-s3-bucket"
    key    = "terraform-setup/terraform.tfstate"
    region = "ap-south-1"
    # The below line is optional depending on whether you are using DynamoDB for state locking and consistency
    dynamodb_table = "unified-sandbox-state-s3-bucket"
    # The below line is optional if your S3 bucket is encrypted
    encrypt = true
  }
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
    http = {
      source  = "hashicorp/http"
      version = "~> 3.0"
    }
    kubectl = {
      source  = "alekc/kubectl"
      version = ">= 2.0.2"
    }
    kubernetes = {
      source  = "hashicorp/kubernetes"
      version = "2.37.1"
    }
    helm = {
      source  = "hashicorp/helm"
      version = ">= 3.0.0"
    }
  }
}

locals {
  az_to_find          = var.availability_zones[0]
  az_index_in_network = index(var.network_availability_zones, local.az_to_find)
  ami_type_map = {
    x86_64 = "AL2023_x86_64_STANDARD"
    arm64  = "AL2023_ARM_64_STANDARD"
  }

  # Use user-specified instance_types if provided, else choose from map
  selected_instance_types = length(var.instance_types) > 0 ? var.instance_types : var.instance_types_map[var.architecture]
}

resource "aws_iam_user" "filestore_user" {
  name = "${var.cluster_name}-filestore-user"

  tags = {
    "KubernetesCluster" = var.cluster_name
    "Name"              = var.cluster_name
  }
}

resource "aws_iam_access_key" "filestore_key" {
  user = aws_iam_user.filestore_user.name
}

resource "kubernetes_namespace" "namespace" {
  metadata {
    name = var.filestore_namespace
  }
  # Argo CD (cluster-configs) also manages this namespace and adds its tracking annotation /
  # labels; without this every plan wants to strip them and Argo CD adds them back.
  lifecycle {
    ignore_changes = [metadata[0].annotations, metadata[0].labels]
  }
}

resource "kubernetes_secret" "egov-filestore" {
  depends_on = [kubernetes_namespace.namespace]
  metadata {
    name      = "egov-filestore"
    namespace = var.filestore_namespace # Change this as needed
  }

  data = {
    awssecretkey = aws_iam_access_key.filestore_key.secret
    awskey       = aws_iam_access_key.filestore_key.id
  }

  type = "Opaque"
}

# AWS-0132: objects are encrypted with S3-managed keys (SSE-S3, the S3 default).
# A customer-managed KMS key would also need kms:* grants for the filestore user
# and changes how presigned URLs are served, so it is left as an opt-in.
#trivy:ignore:AWS-0132
resource "aws_s3_bucket" "filestore_bucket" {
  bucket = "${var.cluster_name}-filestore-bucket"

  tags = {
    "KubernetesCluster" = var.cluster_name
    "Name"              = var.cluster_name
  }
}

# AWS-0090: keep previous versions of overwritten/deleted files for 30 days so
# accidental deletes can be recovered without unbounded storage growth.
resource "aws_s3_bucket_versioning" "filestore_bucket" {
  bucket = aws_s3_bucket.filestore_bucket.id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "filestore_bucket" {
  depends_on = [aws_s3_bucket_versioning.filestore_bucket]
  bucket     = aws_s3_bucket.filestore_bucket.id

  rule {
    id     = "expire-noncurrent-versions"
    status = "Enabled"
    filter {}
    noncurrent_version_expiration {
      noncurrent_days = 30
    }
    abort_incomplete_multipart_upload {
      days_after_initiation = 7
    }
  }
}

# The filestore bucket is private: clients open files only through presigned URLs that
# egov-filestore signs with its IAM user's keys. Public read (anonymous s3:GetObject) is
# opt-in via var.filestore_public_read, for setups whose filestore serves unsigned links.
resource "aws_s3_bucket_public_access_block" "filestore_bucket_access" {
  bucket = aws_s3_bucket.filestore_bucket.id

  block_public_acls       = true
  ignore_public_acls      = true
  block_public_policy     = !var.filestore_public_read
  restrict_public_buckets = !var.filestore_public_read
}

resource "aws_s3_bucket_policy" "filestore_bucket_policy" {
  count      = var.filestore_public_read ? 1 : 0
  depends_on = [aws_s3_bucket_public_access_block.filestore_bucket_access]
  bucket     = aws_s3_bucket.filestore_bucket.id
  policy     = data.aws_iam_policy_document.filestore_bucket_policy[0].json
}

data "aws_iam_policy_document" "filestore_bucket_policy" {
  count = var.filestore_public_read ? 1 : 0
  statement {
    sid = "PublicReadGetObject"
    principals {
      type        = "*"
      identifiers = ["*"]
    }
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.filestore_bucket.arn}/*"]
  }
}

resource "aws_iam_policy" "filestore_policy" {
  name        = "${var.cluster_name}-filestore_policy" # Replace with your desired policy name
  description = "Filestore Policy for S3 access"
  policy = jsonencode({
    "Version" = "2012-10-17"
    "Statement" = [
      {
        "Effect" = "Allow"
        "Action" = [
          "s3:GetBucketLocation",
          "s3:ListAllMyBuckets"
        ]
        "Resource" = "arn:aws:s3:::*"
      },
      {
        "Effect" = "Allow"
        # Bucket-level calls only (was s3:*, AWS-0345). egov-filestore uploads,
        # downloads and presigns objects; the S3/MinIO client also lists the bucket,
        # looks up its region and lists in-progress multipart uploads.
        "Action" = [
          "s3:ListBucket",
          "s3:GetBucketLocation",
          "s3:ListBucketMultipartUploads"
        ]
        "Resource" = "${aws_s3_bucket.filestore_bucket.arn}" # Allow access to the bucket
      },
      {
        "Effect" = "Allow"
        "Action" = [
          "s3:PutObject",
          "s3:PutObjectAcl",
          "s3:GetObject",
          "s3:DeleteObject",
          "s3:AbortMultipartUpload",
          "s3:ListMultipartUploadParts"
        ]
        "Resource" = "${aws_s3_bucket.filestore_bucket.arn}/*" # Allow access to objects in the bucket
      }
    ]
  })
}

resource "aws_iam_user_policy_attachment" "filestore_attachment" {
  user       = aws_iam_user.filestore_user.name    # Reference the IAM user
  policy_arn = aws_iam_policy.filestore_policy.arn # Reference the policy
}

module "network" {
  source             = "../modules/network/aws"
  flow_logs          = var.vpc_flow_logs
  vpc_cidr_block     = var.vpc_cidr_block
  cluster_name       = var.cluster_name
  availability_zones = var.network_availability_zones
}

# PostGres DB
module "db" {
  source                       = "../modules/db/aws"
  subnet_ids                   = module.network.private_subnets
  vpc_security_group_ids       = ["${module.network.rds_db_sg_id}"]
  availability_zone            = element(var.availability_zones, 0)
  instance_class               = var.db_instance_class ## postgres db instance type
  engine_version               = var.db_version        ## postgres version
  allow_major_version_upgrade  = var.db_allow_major_version_upgrade ## required to change the MAJOR version
  storage_type                 = "gp3"
  storage_gb                   = var.db_storage_gb     ## postgres disk size
  max_storage_gb               = var.db_max_storage_gb ## storage autoscaling ceiling
  apply_immediately            = var.db_apply_immediately
  backup_retention_days        = "7"
  administrator_login          = var.db_username
  administrator_login_password = var.db_password
  identifier                   = "${var.cluster_name}-db"
  db_name                      = var.db_name
  environment                  = var.cluster_name
  deletion_protection          = var.db_deletion_protection
}

data "aws_caller_identity" "current" {}

# AWS-0040/0041: the EKS API stays public (and private) so CI runners and
# operators without a fixed IP can reach it. Restrict it per environment with
# var.endpoint_public_access_cidrs (default 0.0.0.0/0 = current behaviour).
# AWS-0104: nodes need unrestricted egress (image pulls, AWS APIs, external
# integrations); this is the upstream EKS module's standard node rule.
#trivy:ignore:AWS-0040
#trivy:ignore:AWS-0041
#trivy:ignore:AWS-0104
module "eks" {
  source                                   = "terraform-aws-modules/eks/aws"
  version                                  = "~> 21.0"
  name                                     = var.cluster_name
  kubernetes_version                       = var.kubernetes_version
  vpc_id                                   = module.network.vpc_id
  enable_cluster_creator_admin_permissions = true
  endpoint_public_access                   = true
  endpoint_private_access                  = true
  endpoint_public_access_cidrs             = var.endpoint_public_access_cidrs
  authentication_mode                      = "API_AND_CONFIG_MAP"
  # Named humans/roles that may reach the EKS API (var.eks_access_entries). The Kubernetes
  # groups listed there carry no rights on their own; RoleBindings grant them per namespace.
  access_entries                           = var.eks_access_entries
  create_cloudwatch_log_group              = true
  # AWS-0038: the module default is api/audit/authenticator; add the other two.
  enabled_log_types                      = ["api", "audit", "authenticator", "controllerManager", "scheduler"]
  cloudwatch_log_group_retention_in_days = var.cloudwatch_eks_log_group_retention_in_days
  subnet_ids                             = concat(module.network.private_subnets, module.network.public_subnets)
  node_security_group_additional_rules = {
    ingress_self_ephemeral = {
      description = "Node to node communication"
      protocol    = "-1"
      from_port   = 0
      to_port     = 0
      type        = "ingress"
      self        = true
    }
  }
  addons = {
    vpc-cni = {
      most_recent    = true
      before_compute = true
      configuration_values = jsonencode({
        env = {
          # Reference docs https://docs.aws.amazon.com/eks/latest/userguide/cni-increase-ip-addresses.html
          ENABLE_PREFIX_DELEGATION = "true"
        }
      })
    }
  }
  compute_config = {
    enabled = false
  }
  node_security_group_tags = {
    "karpenter.sh/discovery" = var.cluster_name
  }
  tags = {
    "KubernetesCluster" = var.cluster_name
    "Name"              = var.cluster_name
  }
}

module "eks_managed_node_group" {
  source                     = "terraform-aws-modules/eks/aws//modules/eks-managed-node-group"
  version                    = "~> 21.0"
  name                       = "${var.cluster_name}-spot"
  ami_type                   = local.ami_type_map[var.architecture]
  cluster_name               = var.cluster_name
  kubernetes_version         = var.kubernetes_version
  subnet_ids                 = [module.network.private_subnets[local.az_index_in_network]]
  vpc_security_group_ids     = [module.eks.node_security_group_id]
  cluster_service_cidr       = module.eks.cluster_service_cidr
  use_custom_launch_template = true
  launch_template_name       = "${var.cluster_name}-lt"
  block_device_mappings = {
    xvda = {
      device_name = "/dev/xvda"
      ebs = {
        volume_size           = 100
        volume_type           = "gp3"
        delete_on_termination = true
      }
    }
  }
  min_size       = var.min_worker_nodes
  max_size       = var.max_worker_nodes
  desired_size   = var.desired_worker_nodes
  instance_types = local.selected_instance_types
  ebs_optimized  = "true"
  iam_role_additional_policies = {
    CSI_DRIVER_POLICY            = "arn:aws:iam::aws:policy/service-role/AmazonEBSCSIDriverPolicy"
    AmazonSSMManagedInstanceCore = "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"
    SQS_POLICY                   = "arn:aws:iam::aws:policy/AmazonSQSFullAccess"
  }
  update_config = {
    "max_unavailable_percentage" : 10
  }
  labels = {
    Environment = var.cluster_name
  }
  tags = {
    "KubernetesCluster" = var.cluster_name
    "Name"              = var.cluster_name
  }
}

module "ebs_csi_irsa" {
  depends_on            = [module.eks]
  source                = "terraform-aws-modules/iam/aws//modules/iam-role-for-service-accounts"
  version               = "6.6.1"
  name                  = "ebs-csi-driver-${var.cluster_name}"
  attach_ebs_csi_policy = true
  oidc_providers = {
    this = {
      provider_arn               = module.eks.oidc_provider_arn
      namespace_service_accounts = ["kube-system:ebs-csi-controller-sa"]
    }
  }
  tags = {
    "KubernetesCluster" = var.cluster_name
    "Name"              = var.cluster_name
  }
}

resource "aws_security_group_rule" "rds_db_ingress_workers" {
  description              = "Allow node groups to communicate with RDS database"
  from_port                = 5432
  to_port                  = 5432
  protocol                 = "tcp"
  security_group_id        = module.network.rds_db_sg_id
  source_security_group_id = module.eks.node_security_group_id
  type                     = "ingress"
}

# Fetching EKS Cluster Data after its creation
data "aws_eks_cluster" "cluster" {
  depends_on = [module.eks_managed_node_group]
  name       = var.cluster_name
}

data "aws_eks_cluster_auth" "cluster" {
  depends_on = [module.eks_managed_node_group]
  name       = var.cluster_name
}

data "aws_eks_addon_version" "kube_proxy" {
  addon_name         = "kube-proxy"
  kubernetes_version = var.kubernetes_version
  most_recent        = true
}
data "aws_eks_addon_version" "core_dns" {
  addon_name         = "coredns"
  kubernetes_version = var.kubernetes_version
  most_recent        = true
}
data "aws_eks_addon_version" "aws_ebs_csi_driver" {
  addon_name         = "aws-ebs-csi-driver"
  kubernetes_version = var.kubernetes_version
  most_recent        = true
}

resource "aws_eks_addon" "kube_proxy" {
  depends_on                  = [module.eks_managed_node_group]
  cluster_name                = var.cluster_name
  addon_name                  = "kube-proxy"
  addon_version               = data.aws_eks_addon_version.kube_proxy.version
  resolve_conflicts_on_create = "OVERWRITE"
  resolve_conflicts_on_update = "OVERWRITE"
}
resource "aws_eks_addon" "core_dns" {
  depends_on                  = [module.eks_managed_node_group]
  cluster_name                = var.cluster_name
  addon_name                  = "coredns"
  addon_version               = data.aws_eks_addon_version.core_dns.version
  resolve_conflicts_on_create = "OVERWRITE"
  resolve_conflicts_on_update = "OVERWRITE"
}
resource "aws_eks_addon" "aws_ebs_csi_driver" {
  depends_on                  = [module.eks_managed_node_group]
  cluster_name                = var.cluster_name
  addon_name                  = "aws-ebs-csi-driver"
  service_account_role_arn    = module.ebs_csi_irsa.arn
  addon_version               = data.aws_eks_addon_version.aws_ebs_csi_driver.version
  resolve_conflicts_on_create = "OVERWRITE"
  resolve_conflicts_on_update = "OVERWRITE"
}

resource "aws_eks_addon" "eks-pod-identity-agent" {
  count                       = var.enable_karpenter ? 1 : 0
  depends_on                  = [module.eks_managed_node_group]
  cluster_name                = var.cluster_name
  addon_name                  = "eks-pod-identity-agent"
  resolve_conflicts_on_create = "OVERWRITE"
  resolve_conflicts_on_update = "OVERWRITE"
}

provider "kubernetes" {
  host                   = module.eks.cluster_endpoint
  cluster_ca_certificate = base64decode(module.eks.cluster_certificate_authority_data)
  exec {
    api_version = "client.authentication.k8s.io/v1beta1"
    args        = ["eks", "get-token", "--cluster-name", var.cluster_name]
    command     = "aws"
  }
}

resource "kubernetes_storage_class" "ebs_csi_encrypted_gp3_storage_class" {
  metadata {
    name = "gp3"
    annotations = {
      "storageclass.kubernetes.io/is-default-class" : "true"
    }
  }

  storage_provisioner    = "ebs.csi.aws.com"
  reclaim_policy         = "Delete"
  allow_volume_expansion = true
  volume_binding_mode    = "Immediate"
  parameters = {
    fsType    = "ext4"
    encrypted = true
    type      = "gp3"
  }
}

provider "helm" {
  kubernetes = {
    host                   = data.aws_eks_cluster.cluster.endpoint
    cluster_ca_certificate = base64decode(data.aws_eks_cluster.cluster.certificate_authority[0].data)
    exec = {
      api_version = "client.authentication.k8s.io/v1beta1"
      args        = ["eks", "get-token", "--cluster-name", var.cluster_name]
      command     = "aws"
    }
  }
}

provider "kubectl" {
  host                   = data.aws_eks_cluster.cluster.endpoint
  cluster_ca_certificate = base64decode(data.aws_eks_cluster.cluster.certificate_authority[0].data)
  load_config_file       = false
  lazy_load              = true
  exec {
    api_version = "client.authentication.k8s.io/v1beta1"
    args        = ["eks", "get-token", "--cluster-name", var.cluster_name]
    command     = "aws"
  }
}

resource "aws_iam_role_policy" "karpenter_policy" {
  count      = var.enable_karpenter ? 1 : 0
  depends_on = [module.eks_managed_node_group]
  name       = "karpenter-policy"
  role       = module.eks_managed_node_group.iam_role_name
  policy = jsonencode({
    "Version" : "2012-10-17",
    "Statement" : [
      {
        "Effect" : "Allow",
        "Action" : [
          "ec2:DescribeSpotPriceHistory",
          "pricing:GetProducts",
          "ec2:DescribeInstanceTypeOfferings",
          "iam:CreateInstanceProfile",
          "iam:AddRoleToInstanceProfile",
          "ec2:DescribeImages",
          "iam:PassRole",
          "ec2:DescribeLaunchTemplates",
          "ec2:CreateLaunchTemplate",
          "iam:GetInstanceProfile",
          "iam:TagInstanceProfile",
          "ec2:CreateTags",
          "ec2:CreateFleet",
          "ec2:RunInstances",
          "ec2:DeleteLaunchTemplate",
          "ec2:TerminateInstances",
          "iam:RemoveRoleFromInstanceProfile",
          "iam:DeleteInstanceProfile"
        ],
        "Resource" : "*"
      }
    ]
  })
}

module "karpenter" {
  count        = var.enable_karpenter ? 1 : 0
  source       = "terraform-aws-modules/eks/aws//modules/karpenter"
  version      = "21.24.0"
  cluster_name = module.eks.cluster_name

  create_node_iam_role = false
  node_iam_role_arn    = module.eks_managed_node_group.iam_role_arn

  # Since the node group role will already have an access entry
  create_access_entry = false

  tags = {
    Environment         = var.cluster_name
    Terraform           = "true"
    "KubernetesCluster" = var.cluster_name
  }
}

resource "helm_release" "karpenter-crd" {
  count      = var.enable_karpenter ? 1 : 0
  namespace  = "kube-system"
  name       = "karpenter-crd"
  repository = "oci://public.ecr.aws/karpenter"
  chart      = "karpenter-crd"
  version    = "1.13.0"
  wait       = true
  values     = []
}

resource "helm_release" "karpenter" {
  count      = var.enable_karpenter ? 1 : 0
  depends_on = [helm_release.karpenter-crd]
  namespace  = "kube-system"
  name       = "karpenter"
  repository = "oci://public.ecr.aws/karpenter"
  chart      = "karpenter"
  version    = "1.13.0"
  wait       = false
  skip_crds  = true

  values = [
    <<-EOT
    logLevel: info
    serviceAccount:
      name: ${var.enable_karpenter ? module.karpenter[0].service_account : ""}
    settings:
      clusterName: ${module.eks.cluster_name}
      clusterEndpoint: ${module.eks.cluster_endpoint}
      interruptionQueue: ${var.enable_karpenter ? module.karpenter[0].queue_name : ""}
    EOT
  ]
}

resource "kubectl_manifest" "karpenter_node_class" {
  count     = var.enable_karpenter ? 1 : 0
  yaml_body = <<-YAML
    apiVersion: karpenter.k8s.aws/v1
    kind: EC2NodeClass
    metadata:
      name: default
    spec:
      amiFamily: ${var.ami_family.name}
      amiSelectorTerms:
      - alias: al2023@latest
      role: ${module.eks_managed_node_group.iam_role_name}
      subnetSelectorTerms:
        - tags:
            karpenter.sh/discovery: ${module.eks.cluster_name}
      securityGroupSelectorTerms:
        - tags:
            karpenter.sh/discovery: ${module.eks.cluster_name}
      blockDeviceMappings:
      - deviceName: /dev/xvda
        ebs:
          volumeSize: 100Gi
          volumeType: gp3
          encrypted: true
          deleteOnTermination: true
      tags:
        karpenter.sh/discovery: ${module.eks.cluster_name}
  YAML

  depends_on = [
    helm_release.karpenter
  ]
}

resource "kubectl_manifest" "karpenter_node_pool" {
  count     = var.enable_karpenter ? 1 : 0
  yaml_body = <<-YAML
    apiVersion: karpenter.sh/v1
    kind: NodePool
    metadata:
      name: default
    spec:
      template:
        spec:
          nodeClassRef:
            name: default
            group: karpenter.k8s.aws  # Updated since only a single version will be served
            kind: EC2NodeClass
          requirements:
            - key: "karpenter.k8s.aws/instance-category"
              operator: In
              values: ["r", "m"]
            - key: "karpenter.k8s.aws/instance-family"
              operator: In
              values: ["r6g", "r7g", "m6g", "m7g"]
            - key: "node.kubernetes.io/instance-type"
              operator: Exists
              values: ["m5ad.xlarge", "r5ad.xlarge"]
            - key: "karpenter.k8s.aws/instance-cpu"
              operator: In
              values: ["2", "4"]
            - key: "kubernetes.io/arch"
              operator: In
              values: ["arm64"]
            - key: "karpenter.sh/capacity-type"
              operator: In
              values: ["spot", "on-demand"]
            - key: "karpenter.k8s.aws/instance-generation"
              operator: Gt
              values: ["5"]
      disruption:
        consolidationPolicy: WhenEmptyOrUnderutilized
        consolidateAfter: 1m
        budgets:
        - nodes: "80%"
          reasons: 
          - "Empty"
          - "Drifted"
        - nodes: "80%"
          reasons: 
          - "Underutilized"
  YAML
  depends_on = [
    kubectl_manifest.karpenter_node_class
  ]
}

module "eks-cluster-autoscaler" {
  count                            = var.enable_ClusterAutoscaler ? 1 : 0
  source                           = "lablabs/eks-cluster-autoscaler/aws"
  version                          = "5.0.0"
  cluster_name                     = var.cluster_name
  cluster_identity_oidc_issuer     = module.eks.cluster_oidc_issuer_url
  cluster_identity_oidc_issuer_arn = module.eks.oidc_provider_arn
  irsa_role_name                   = var.cluster_name
  namespace                        = "autoscaler"
  service_account_name             = "cluster-autoscaler"
  service_account_namespace        = "autoscaler"
  values = yamlencode({
    extraArgs = {
      logtostderr : true
      stderrthreshold : "info"
      v : 4
      scale-down-utilization-threshold : 0.6
    }
  })
}
