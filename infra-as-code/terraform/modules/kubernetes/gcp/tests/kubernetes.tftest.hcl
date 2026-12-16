# Unit tests for modules/kubernetes/gcp. Mocked provider: no GCP project or
# credentials needed, nothing is created. Run: terraform init -backend=false && terraform test

mock_provider "google" {}

variables {
  project_id              = "ci-project"
  cluster_name            = "ci"
  zone                    = "asia-south1-a"
  k8s_version             = "1.33"
  node_machine_type       = "e2-standard-4"
  desired_node_count      = 3
  min_node_count          = 1
  max_node_count          = 5
  node_disk_size_gb       = 50
  vpc_id                  = "projects/ci-project/global/networks/ci-vpc"
  subnet_id               = "projects/ci-project/regions/asia-south1/subnetworks/ci-private"
  cluster_resource_labels = { env = "ci" }
}

run "cluster_settings" {
  command = plan

  assert {
    condition     = google_container_cluster.gke_cluster.remove_default_node_pool == true
    error_message = "Default node pool must be removed (the module manages its own)."
  }
  assert {
    condition     = google_container_cluster.gke_cluster.workload_identity_config[0].workload_pool == "ci-project.svc.id.goog"
    error_message = "Workload Identity pool must be <project>.svc.id.goog."
  }
}

run "node_pool_hardening" {
  command = plan

  assert {
    condition     = google_container_node_pool.primary_nodes.node_config[0].workload_metadata_config[0].mode == "GKE_METADATA"
    error_message = "Nodes must use the GKE metadata server (Workload Identity)."
  }
  assert {
    condition     = google_container_node_pool.primary_nodes.node_config[0].metadata["disable-legacy-endpoints"] == "true"
    error_message = "Legacy metadata endpoints must be disabled."
  }
  assert {
    condition     = google_container_node_pool.primary_nodes.autoscaling[0].min_node_count == 1 && google_container_node_pool.primary_nodes.autoscaling[0].max_node_count == 5
    error_message = "Autoscaling bounds must follow the inputs."
  }
}

run "lb_firewall_only_http_https" {
  command = plan

  assert {
    condition = alltrue([
      for rule in google_compute_firewall.gke_lb_ingress.allow :
      rule.protocol == "tcp" && toset(rule.ports) == toset(["80", "443"])
    ])
    error_message = "LB firewall must only open TCP 80 and 443."
  }
  assert {
    condition     = google_compute_firewall.gke_lb_ingress.target_tags == toset(["ci-gke-node"])
    error_message = "LB firewall must only target the cluster's nodes."
  }
}
