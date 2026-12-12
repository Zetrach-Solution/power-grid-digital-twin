terraform {
  required_version = ">= 1.9.0, < 2.0.0" # import blocks with for_each (1.7), and -exclude for the first apply (1.9; RUNBOOK)

  required_providers {
    healthchecksio = {
      source  = "kristofferahl/healthchecksio"
      version = "= 2.0.0"
    }
  }

  # The state lives on the ESI development Postgres, as infra/terraform/github's does, in a schema of its own so the two
  # configurations never share a state. It holds the ping URLs: the connection string is never in the repository, export
  # PG_CONN_STR (the pg backend reads it) before `init`.
  backend "pg" {
    schema_name = "terraform_healthchecks"
  }
}

provider "healthchecksio" {
  api_key = var.healthchecks_api_key
}
