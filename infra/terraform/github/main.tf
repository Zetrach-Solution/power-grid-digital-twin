resource "github_repository" "this" {
  name       = var.repository
  visibility = "public" # decisions 0056 and 0057

  has_issues   = true
  has_projects = true # the tracker lives in an org project
  has_wiki     = false

  # The ruleset below alone limits main to merge commits; the repository allows squash as live.
  allow_merge_commit     = true
  allow_squash_merge     = true
  allow_rebase_merge     = false
  allow_auto_merge       = true # claude.yml and claude_db.yml enable auto-merge on every agent pull request (decision 0066)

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

    required_status_checks {
      strict_required_status_checks_policy = false

      required_check {
        context        = "unit tests (no database)"
        integration_id = 15368 # GitHub Actions
      }
      # The only required check (issue #678): the database job runs on request only, and C17 is a contract the unit job runs.
      # The end-to-end specs are not a required check: e2e.yml runs on request only.
    }

    # No merge queue (the project lead, 2026-12-09): a pull request merges once its required checks pass. Every agent revision merges
    # the current main first (#620), the database job runs on request only (#656), and main is checked after the merge by
    # full_suite.yml, so a queue would only run the unit jobs a second time.
  }
}

locals {
  labels = {
    "agent:work" = { color = "0e8a16", description = "Starts an agent job for this issue (claude.yml; added by an account with write access)" }
    "agent:db"   = { color = "1d76db", description = "With agent:work: the agent job reads the development database (claude_db.yml)" }
    "reserved"   = { color = "d93f0b", description = "The reviewer's doubt: the pull request waits for the project lead" }
  }

  environments = ["agent-job", "production", "staging"]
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
