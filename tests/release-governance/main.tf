terraform {
  required_version = ">= 1.15.7"
  required_providers {
    github = {
      source  = "integrations/github"
      version = "~> 6.0"
    }
  }
}

# Fixture inputs are consumed when release policy source is copied into the test root.
# tflint-ignore: terraform_unused_declarations
variable "github_organization" {
  type    = string
  default = "release-contract-fixture"
}
