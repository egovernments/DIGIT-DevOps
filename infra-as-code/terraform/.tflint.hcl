# TFLint config for infra-as-code/terraform (used by .github/workflows/terraform-modules-ci.yml).
# Run from a module folder: tflint --init --config "$(git rev-parse --show-toplevel)/infra-as-code/terraform/.tflint.hcl"
config {
  call_module_type = "none"
}

plugin "terraform" {
  enabled = true
  preset  = "recommended"
}

plugin "aws" {
  enabled = true
  version = "0.50.0"
  source  = "github.com/terraform-linters/tflint-ruleset-aws"
}

plugin "azurerm" {
  enabled = true
  version = "0.33.0"
  source  = "github.com/terraform-linters/tflint-ruleset-azurerm"
}

plugin "google" {
  enabled = true
  version = "0.41.0"
  source  = "github.com/terraform-linters/tflint-ruleset-google"
}

# The one-click "destroy" action must be able to delete the database, so
# prevent_destroy is not used. Deletion protection is opt-in per cloud instead.
rule "azurerm_resources_missing_prevent_destroy" {
  enabled = false
}
