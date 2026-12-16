# Unit tests for modules/network/gcp. Mocked providers: no GCP project or
# credentials needed, nothing is created. Run: terraform init -backend=false && terraform test

mock_provider "google" {}
mock_provider "null" {}

variables {
  region                = "asia-south1"
  vpc_name              = "ci-vpc"
  public_subnet_name    = "ci-public-subnet"
  public_subnet_cidr    = "10.10.1.0/24"
  private_subnet_name   = "ci-private-subnet"
  private_subnet_cidr   = "10.10.0.0/24"
  project_id            = "ci-project"
  force_peering_cleanup = false
}

run "vpc_and_subnets" {
  command = plan

  assert {
    condition     = google_compute_network.vpc_network.auto_create_subnetworks == false
    error_message = "VPC must be custom-mode (no auto subnets in every region)."
  }
  assert {
    condition     = google_compute_subnetwork.public_subnet.ip_cidr_range == "10.10.1.0/24" && google_compute_subnetwork.private_subnet.ip_cidr_range == "10.10.0.0/24"
    error_message = "Subnets must use the given CIDRs."
  }
  assert {
    condition     = google_compute_subnetwork.private_subnet.private_ip_google_access == true && google_compute_subnetwork.public_subnet.private_ip_google_access == false
    error_message = "Only the private subnet should reach Google APIs over private IP."
  }
}

run "nat_only_for_private_subnet" {
  command = plan

  assert {
    condition     = google_compute_router_nat.nat_gw.source_subnetwork_ip_ranges_to_nat == "LIST_OF_SUBNETWORKS"
    error_message = "NAT must be limited to listed subnets."
  }
  assert {
    condition     = [for s in google_compute_router_nat.nat_gw.subnetwork : s.name] == ["ci-private-subnet"]
    error_message = "NAT must cover only the private subnet."
  }
}

run "private_service_access_for_cloud_sql" {
  command = plan

  assert {
    condition = (
      google_compute_global_address.private_service_ip.purpose == "VPC_PEERING" &&
      google_compute_global_address.private_service_ip.address_type == "INTERNAL" &&
      google_compute_global_address.private_service_ip.prefix_length == 16
    )
    error_message = "A /16 internal range must be reserved for private service access (Cloud SQL private IP)."
  }
  assert {
    condition     = google_service_networking_connection.private_vpc_connection.service == "servicenetworking.googleapis.com"
    error_message = "VPC must peer with service networking."
  }
}

run "flow_logs_and_cleanup_off_by_default" {
  command = plan

  assert {
    condition     = length(google_compute_subnetwork.private_subnet.log_config) == 0
    error_message = "Flow logs must be opt-in (billed per GB)."
  }
  assert {
    condition     = null_resource.force_delete_peering.triggers["run_cleanup"] == "no-op"
    error_message = "Peering cleanup must not re-trigger unless force_peering_cleanup is true."
  }
}

run "flow_logs_on" {
  command = plan

  variables {
    flow_logs          = true
    flow_logs_sampling = 0.25
  }

  assert {
    condition     = google_compute_subnetwork.private_subnet.log_config[0].flow_sampling == 0.25
    error_message = "flow_logs_sampling must reach the subnet log config."
  }
}

run "rejects_invalid_subnet_cidr" {
  command = plan

  variables {
    private_subnet_cidr = "10.10.0.0/33"
  }

  expect_failures = [var.private_subnet_cidr]
}

run "rejects_sampling_above_1" {
  command = plan

  variables {
    flow_logs_sampling = 1.5
  }

  expect_failures = [var.flow_logs_sampling]
}
