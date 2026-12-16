# Unit tests for modules/network/gcp. Mocked providers: no GCP project or
# credentials needed, nothing is created. Run: terraform init -backend=false && terraform test

mock_provider "google" {}
mock_provider "null" {}

variables {
  region                = "asia-south1"
  vpc_name              = "ci-vpc"
  public_subnet_name    = "ci-public"
  public_subnet_cidr    = "10.10.0.0/24"
  private_subnet_name   = "ci-private"
  private_subnet_cidr   = "10.10.16.0/20"
  tags                  = {}
  project_id            = "ci-project"
  force_peering_cleanup = false
}

run "vpc_and_subnets" {
  command = plan

  assert {
    condition     = google_compute_network.vpc_network.auto_create_subnetworks == false
    error_message = "VPC must not auto-create subnets."
  }
  assert {
    condition     = google_compute_subnetwork.private_subnet.private_ip_google_access == true && google_compute_subnetwork.public_subnet.private_ip_google_access == false
    error_message = "Only the private subnet gets Private Google Access."
  }
  assert {
    condition     = google_compute_subnetwork.private_subnet.ip_cidr_range == "10.10.16.0/20"
    error_message = "Private subnet CIDR must follow the input."
  }
}

run "flow_logs_off_by_default" {
  command = plan

  assert {
    condition     = length(google_compute_subnetwork.private_subnet.log_config) == 0
    error_message = "Flow logs must be off unless flow_logs = true."
  }
}

run "flow_logs_on" {
  command = plan

  variables {
    flow_logs = true
  }

  assert {
    condition     = length(google_compute_subnetwork.private_subnet.log_config) == 1 && length(google_compute_subnetwork.public_subnet.log_config) == 1
    error_message = "flow_logs = true must enable flow logs on both subnets."
  }
}

run "nat_and_peering" {
  command = plan

  assert {
    condition     = google_compute_router_nat.nat_gw.source_subnetwork_ip_ranges_to_nat == "LIST_OF_SUBNETWORKS"
    error_message = "NAT must only cover listed subnets."
  }
  assert {
    condition     = alltrue([for s in google_compute_router_nat.nat_gw.subnetwork : s.name == "ci-private"])
    error_message = "NAT must only cover the private subnet."
  }
  assert {
    condition     = google_compute_global_address.private_service_ip.purpose == "VPC_PEERING" && google_compute_global_address.private_service_ip.prefix_length == 16
    error_message = "Private service access range must be a /16 for VPC peering."
  }
}
