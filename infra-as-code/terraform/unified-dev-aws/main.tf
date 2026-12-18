terraform {
  backend "s3" {
    bucket = "unified-env-remote-state"
    key    = "terraform-setup/terraform.tfstate"
    region = "ap-south-1"
    # The below line is optional depending on whether you are using DynamoDB for state locking and consistency
    dynamodb_table = "unified-env-remote-state"
    # The below line is optional if your S3 bucket is encrypted
    encrypt = true
  }
  required_providers {
    kubectl = {
      source  = "alekc/kubectl"
      version = ">= 2.0.2"
    }
    kubernetes = {
      source = "hashicorp/kubernetes"
      version = "2.37.1"
    }
    helm = {
      source  = "hashicorp/helm"
      version = ">= 3.0.0"
    }
  }
}

locals {
  az_to_find           = var.availability_zones[0] 
  az_index_in_network  = index(var.network_availability_zones, local.az_to_find)
  ami_type_map = {
    x86_64 = "AL2023_x86_64_STANDARD"
    arm64  = "AL2023_ARM_64_STANDARD"
  }

  # Use user-specified instance_types if provided, else choose from map
  selected_instance_types = length(var.instance_types) > 0 ? var.instance_types : var.instance_types_map[var.architecture]
}

module "network" {
  source             = "../modules/network/aws"
  vpc_cidr_block     = "${var.vpc_cidr_block}"
  cluster_name       = "${var.cluster_name}"
  availability_zones = "${var.network_availability_zones}"
}

# PostGres DB
module "db" {
  source                        = "../modules/db/aws"
  subnet_ids                    = "${module.network.private_subnets}"
  vpc_security_group_ids        = ["${module.network.rds_db_sg_id}"]
  availability_zone             = "${element(var.availability_zones, 0)}"
  instance_class                = "db.t4g.medium"  ## postgres db instance type
  engine_version                = "15.18"   ## postgres version
  storage_type                  = "gp3"
  storage_gb                    = "100"     ## postgres disk size
  backup_retention_days         = "7"
  administrator_login           = "${var.db_username}"
  administrator_login_password  = "${var.db_password}"
  identifier                    = "${var.cluster_name}-db-new"
  db_name                       = "${var.db_name}"
  environment                   = "${var.cluster_name}" 
}

data "aws_eks_cluster" "cluster" {
  name = var.cluster_name
}

data "aws_eks_cluster_auth" "cluster" {
  name = var.cluster_name
}

data "aws_iam_openid_connect_provider" "oidc_arn" {
  depends_on = [module.eks_managed_node_group]
  url = data.aws_eks_cluster.cluster.identity.0.oidc.0.issuer
}

provider "kubernetes" {
  host                   = data.aws_eks_cluster.cluster.endpoint
  cluster_ca_certificate = base64decode(data.aws_eks_cluster.cluster.certificate_authority[0].data)
  exec {
    api_version = "client.authentication.k8s.io/v1beta1"
    args        = ["eks", "get-token", "--cluster-name", var.cluster_name]
    command     = "aws"
  }
}

provider "helm" {
  kubernetes = {
    host                   = data.aws_eks_cluster.cluster.endpoint
    cluster_ca_certificate = base64decode(data.aws_eks_cluster.cluster.certificate_authority[0].data)
    exec  = {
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
  exec {
    api_version = "client.authentication.k8s.io/v1beta1"
    args        = ["eks", "get-token", "--cluster-name", var.cluster_name]
    command     = "aws"
  }
}

module "eks" {
  source          = "terraform-aws-modules/eks/aws"
  version         = "~> 21.0"
  name            = var.cluster_name
  kubernetes_version = var.kubernetes_version
  vpc_id          = module.network.vpc_id
  create_iam_role = false
  iam_role_arn    = "arn:aws:iam::349271159511:role/unified-dev20230314045530411500000005"
  endpoint_public_access  = true
  endpoint_private_access = true
  create_cloudwatch_log_group = false
  cloudwatch_log_group_retention_in_days = var.cloudwatch_eks_log_group_retention_in_days
  authentication_mode = "API_AND_CONFIG_MAP"
  subnet_ids      = concat(module.network.private_subnets, module.network.public_subnets)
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
  access_entries = {
    devops = {
      kubernetes_groups = []
      principal_arn     = "${var.iam_user_arn}"

      policy_associations = {
        devops = {
          policy_arn = "arn:aws:eks::aws:cluster-access-policy/AmazonEKSClusterAdminPolicy"
          access_scope = {
            type = "cluster"
          }
        }
      }
    },
    sunbirdrc = {
      kubernetes_groups = ["global-readonly"]
      principal_arn     = "arn:aws:iam::349271159511:user/sunbirdrc"
      user_name         = "sunbirdrc"
    },
    readonly = {
      kubernetes_groups = ["global-readonly"]
      principal_arn     = "arn:aws:iam::349271159511:user/egov-unified-dev-kube-user"
      user_name         = "egov-unified-dev-kube-user"
    }
  }
  # The Amazon VPC CNI as an EKS add-on, with its network policy agent on, so that
  # the cluster enforces Kubernetes NetworkPolicies. Without a policy engine, a
  # NetworkPolicy has no effect.
  #
  # WARNING, read before you apply:
  # - The DevOps team applies this change. Run `terraform plan` first.
  # - When the agent starts, the cluster also starts to enforce the NetworkPolicies
  #   that exist today. Charts in this repository have NetworkPolicy templates,
  #   for example defectdojo, minio, cert-manager, prometheus-operator, airflow,
  #   argo-cd, clickhouse, posthog and kafka-kraft. Most are off in the unified-dev
  #   values. Find the live ones with `kubectl get networkpolicy -A` before the
  #   apply, and test those workloads after it.
  # - Sherlog's fixer (monitoring-sherlog, fixer.enabled) runs code from GitHub.
  #   Its isolation is a NetworkPolicy. Do not merge the fixer before this agent
  #   is on.
  # - If the VPC CNI is the self-managed aws-node DaemonSet that EKS installs,
  #   OVERWRITE lets the add-on take it over (custom settings on aws-node are
  #   replaced). If vpc-cni is already an EKS add-on (aws eks describe-addon),
  #   import it into module.eks.aws_eks_addon.before_compute["vpc-cni"] first.
  # - Needs VPC CNI 1.14 or later (most_recent) and the node role's CNI policy.
  addons = {
    vpc-cni = {
      before_compute              = true
      most_recent                 = true
      resolve_conflicts_on_create = "OVERWRITE"
      configuration_values = jsonencode({
        enableNetworkPolicy = "true"
      })
    }
  }
  timeouts = {
    create = "30m"
    delete = "15m"
    update = "60m"
  }
  node_security_group_tags = {
    "karpenter.sh/discovery" = var.cluster_name
  }
  tags = {
    "KubernetesCluster"                    = var.cluster_name
    "Name"                                 = var.cluster_name
  }
  cluster_tags = {
    "KubernetesCluster"                    = var.cluster_name
    "Name"                                 = var.cluster_name
    "AWS.SSM.AppManager.EKS.Cluster.ARN"   = "arn:aws:eks:ap-south-1:349271159511:cluster/unified-dev"
    "kubernetes.io/cluster/unified-dev"    = "owned"
  }
}

module "eks_managed_node_group" {
  source = "terraform-aws-modules/eks/aws//modules/eks-managed-node-group"
  version         = "~> 21.0"
  name            = "${var.cluster_name}"
  ami_type        = local.ami_type_map[var.architecture]
  cluster_name    = var.cluster_name
  kubernetes_version = var.kubernetes_version
  subnet_ids      = [module.network.private_subnets[local.az_index_in_network]]
  vpc_security_group_ids  = [module.eks.node_security_group_id]
  cluster_service_cidr = module.eks.cluster_service_cidr
  use_custom_launch_template = true
  launch_template_name = "${var.cluster_name}-lt"
  pre_bootstrap_user_data = file("user-data.sh")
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
  min_size     = var.min_worker_nodes
  max_size     = var.max_worker_nodes
  desired_size = var.desired_worker_nodes
  instance_types = local.selected_instance_types
  ebs_optimized  = "true"
  iam_role_additional_policies = {
    CSI_DRIVER_POLICY = "arn:aws:iam::aws:policy/service-role/AmazonEBSCSIDriverPolicy"
    AmazonSSMManagedInstanceCore = "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"
    SQS_POLICY                   = "arn:aws:iam::aws:policy/AmazonSQSFullAccess"
  }
  update_config = {
    "max_unavailable_percentage": 10
  }
  /* taints = {
    dedicated = {
      key    = "dedicated"
      value  = "Karpenter"
      effect = "NO_SCHEDULE"
    }
  } */
  labels = {
    Environment = var.cluster_name
  }
  tags = {
    "KubernetesCluster" = var.cluster_name
    "Name"              = var.cluster_name
  }
}

resource "aws_security_group_rule" "rds_db_ingress_workers" {
  description              = "Allow worker nodes to communicate with RDS database" 
  from_port                = 5432
  to_port                  = 5432
  protocol                 = "tcp"
  security_group_id        = module.network.rds_db_sg_id
  source_security_group_id = module.eks.node_security_group_id
  type                     = "ingress"
}


resource "kubernetes_annotations" "gp2_default" {
  annotations = {
    "storageclass.kubernetes.io/is-default-class" : "false"
  }
  api_version = "storage.k8s.io/v1"
  kind        = "StorageClass"
  metadata {
    name = "gp2"
  }

  force = true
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

  depends_on = [kubernetes_annotations.gp2_default]
}

module "ebs_csi_irsa" {
  depends_on = [module.eks]
  source  = "terraform-aws-modules/iam/aws//modules/iam-role-for-service-accounts"
  version = "6.6.1"
  name = "ebs-csi-driver-${var.cluster_name}"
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

resource "aws_eks_addon" "aws_ebs_csi_driver" {
  depends_on = [module.eks_managed_node_group]
  cluster_name      = var.cluster_name
  addon_name        = "aws-ebs-csi-driver"
  service_account_role_arn = module.ebs_csi_irsa.arn
  resolve_conflicts_on_create = "OVERWRITE"
  resolve_conflicts_on_update = "OVERWRITE"
}

resource "aws_eks_addon" "eks_pod_identity_agent" {
  count             = var.enable_karpenter ? 1 : 0
  depends_on        = [module.eks_managed_node_group]
  cluster_name      = var.cluster_name
  addon_name        = "eks-pod-identity-agent"
  resolve_conflicts_on_create = "OVERWRITE"
}

module "eks-cluster-autoscaler" {
  count = var.enable_ClusterAutoscaler ? 1 : 0
  source  = "lablabs/eks-cluster-autoscaler/aws"
  version = "5.0.0"
  cluster_name = var.cluster_name
  cluster_identity_oidc_issuer = module.eks.cluster_oidc_issuer_url
  cluster_identity_oidc_issuer_arn = module.eks.oidc_provider_arn
  irsa_role_name = var.cluster_name
  namespace = "autoscaler"
  service_account_name = "cluster-autoscaler"
  service_account_namespace = "autoscaler"
  values = yamlencode({
    extraArgs = {
      logtostderr: true
      stderrthreshold: "info"
      v: 4
      scale-down-utilization-threshold: 0.6
    }
  })
}


