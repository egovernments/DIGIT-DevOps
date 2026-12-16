# Lower bounds only: the unified-dev roots do not pin these providers, so an
# upper bound here could block the version the live environment already uses.
terraform {
  required_version = ">= 1.3.0"

  required_providers {
    google = {
      source  = "hashicorp/google"
      version = ">= 5.0"
    }
    time = {
      source  = "hashicorp/time"
      version = ">= 0.9.0"
    }
  }
}
