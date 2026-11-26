terraform {
  required_version = ">= 1.10.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.80"
    }
    archive = {
      source  = "hashicorp/archive"
      version = "~> 2.6"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.6"
    }
  }

  # Partial configuration: `terraform init -backend-config=backend.hcl`
  # (scripts/bootstrap-state.sh creates the bucket and the file). Using S3 for
  # state lets GitHub Actions and every teammate share one state.
  backend "s3" {}
}

provider "aws" {
  region = var.region

  default_tags {
    tags = {
      Project     = "smart-swap"
      Environment = var.environment
      ManagedBy   = "terraform"
    }
  }
}

data "aws_caller_identity" "current" {}

locals {
  name = "smartswap-${var.environment}"

  # AWS Academy Learner Lab does not allow creating IAM roles, so every service
  # (Lambda, Step Functions, EventBridge) assumes the pre-created LabRole.
  # In a real account we would create one least-privilege role per function.
  lab_role_arn = var.lab_role_arn != "" ? var.lab_role_arn : "arn:aws:iam::${data.aws_caller_identity.current.account_id}:role/LabRole"
}
