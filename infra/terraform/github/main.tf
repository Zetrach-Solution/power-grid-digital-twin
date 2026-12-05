resource "github_repository" "this" {
  name       = var.repository
  visibility = "private"

  has_issues   = true
  has_projects = false
  has_wiki     = false

  # Merge commits only (decision 0059; the ruleset below allows the same).
  allow_merge_commit     = true
  allow_squash_merge     = false
  allow_rebase_merge     = false
  allow_auto_merge       = false
  delete_branch_on_merge = true

  vulnerability_alerts = true

  lifecycle {
    prevent_destroy = true
  }
}

resource "github_repository_ruleset" "main" {
  repository  = github_repository.this.name
  name        = "main"
  target      = "branch"
  enforcement = "active"

  conditions {
    ref_name {
      include = ["~DEFAULT_BRANCH"]
      exclude = []
    }
  }

  # The admin bypass applies in pull-request mode only: an administrator merges through a pull request, never pushes.
  bypass_actors {
    actor_id    = 5 # the repository admin role
    actor_type  = "RepositoryRole"
    bypass_mode = "pull_request"
  }

  rules {
    deletion         = true
    non_fast_forward = true

    pull_request {
      required_approving_review_count   = 1
      require_code_owner_review         = true
      dismiss_stale_reviews_on_push     = true
      require_last_push_approval        = false
      required_review_thread_resolution = false
      allowed_merge_methods             = ["merge"]
    }
  }
}

locals {
  labels = {
    "agent:work" = { color = "0e8a16", description = "Starts an agent job for this issue (added by a trusted account)" }
    "reserved"   = { color = "d93f0b", description = "The reviewer's doubt: the pull request waits for the project lead" }
  }

  environments = ["agent-job", "iac", "production", "staging"]
}

resource "github_issue_label" "this" {
  for_each    = local.labels
  repository  = github_repository.this.name
  name        = each.key
  color       = each.value.color
  description = each.value.description
}

resource "github_repository_environment" "this" {
  for_each    = toset(local.environments)
  repository  = github_repository.this.name
  environment = each.key
}
