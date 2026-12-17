# Unit tests for modules/kubernetes/gcp. Mocked provider: no GCP project or
# credentials needed, nothing is created. Run: terraform init -backend=false && terraform test

mock_provider "google" {}

variables {
  project_id              = "ci-project"
  cluster_name            = "ci"
  zone                    = "asia-south1-a"
  k8s_version             = "1.35.8-gke.1225000"
  node_machine_type       = "e2-standard-4"
  desired_node_count      = 3
  min_node_count          = 3
  max_node_count          = 4
  node_disk_size_gb       = 50
  vpc_id                  = "projects/ci-project/global/networks/ci-vpc"
  subnet_id               = "ci-private-subnet"
  cluster_resource_labels = { environment = "ci" }
}

run "cluster_defaults" {
  command = plan

  assert {
    condition     = google_container_cluster.gke_cluster.remove_default_node_pool == true
    error_message = "The default node pool must be removed (nodes come from primary_nodes)."
  }
  assert {
    condition     = google_container_cluster.gke_cluster.workload_identity_config[0].workload_pool == "ci-project.svc.id.goog"
    error_message = "Workload Identity must be enabled for the project."
  }
  assert {
    condition     = google_container_cluster.gke_cluster.network == var.vpc_id && google_container_cluster.gke_cluster.subnetwork == "ci-private-subnet"
    error_message = "Cluster must sit in the given VPC and private subnet."
  }
  assert {
    condition     = length(google_container_cluster.gke_cluster.master_authorized_networks_config) == 0 && length(google_container_cluster.gke_cluster.network_policy) == 0
    error_message = "Control-plane restriction and network policy must be opt-in."
  }
}

run "node_pool_hardening" {
  command = plan

  assert {
    condition     = google_container_node_pool.primary_nodes.node_config[0].workload_metadata_config[0].mode == "GKE_METADATA"
    error_message = "Nodes must use the GKE metadata server (hides node credentials from pods)."
  }
  assert {
    condition     = google_container_node_pool.primary_nodes.node_config[0].metadata["disable-legacy-endpoints"] == "true"
    error_message = "Legacy metadata endpoints must be disabled."
  }
  assert {
    condition     = google_container_node_pool.primary_nodes.node_config[0].image_type == "COS_CONTAINERD"
    error_message = "Nodes must use Container-Optimized OS."
  }
  assert {
    condition     = google_container_node_pool.primary_nodes.management[0].auto_repair == true
    error_message = "Node auto-repair must be on."
  }
}

run "autoscaling" {
  command = plan

  assert {
    condition = (
      google_container_node_pool.primary_nodes.autoscaling[0].min_node_count == 3 &&
      google_container_node_pool.primary_nodes.autoscaling[0].max_node_count == 4 &&
      google_container_node_pool.primary_nodes.initial_node_count == 3
    )
    error_message = "Autoscaling bounds and initial size must follow the inputs."
  }
}

run "ingress_firewall_only_http_https" {
  command = plan

  assert {
    condition = alltrue([
      for a in google_compute_firewall.gke_lb_ingress.allow :
      a.protocol == "tcp" && toset(a.ports) == toset(["80", "443"])
    ])
    error_message = "The public firewall rule must only open tcp/80 and tcp/443."
  }
  assert {
    condition     = google_compute_firewall.gke_lb_ingress.target_tags == toset(["ci-gke-node"]) && google_container_node_pool.primary_nodes.node_config[0].tags == tolist(["ci-gke-node"])
    error_message = "The firewall must target exactly the node tag the node pool uses."
  }
}

run "hardening_opt_in" {
  command = plan

  variables {
    master_authorized_networks = ["203.0.113.10/32"]
    network_policy_enabled     = true
  }

  assert {
    condition     = length(google_container_cluster.gke_cluster.master_authorized_networks_config) == 1
    error_message = "master_authorized_networks must restrict the control plane."
  }
  assert {
    condition     = google_container_cluster.gke_cluster.network_policy[0].enabled == true && google_container_cluster.gke_cluster.network_policy[0].provider == "CALICO"
    error_message = "network_policy_enabled must turn on Calico."
  }
}

run "rejects_negative_min_nodes" {
  command = plan

  variables {
    min_node_count = -1
  }

  expect_failures = [var.min_node_count]
}
