provider "google" {
  project = var.project_id
  region  = var.region
}

# GCP-0077: access logging needs a second bucket; reads/writes of state are
# already captured by Cloud Audit Logs (enable Data Access logs for GCS).
#trivy:ignore:GCP-0077
resource "google_storage_bucket" "terraform_state" {
  name     = var.bucket_name
  location = var.region
  force_destroy = false

  versioning {
    enabled = true
  }

  uniform_bucket_level_access = true
}
