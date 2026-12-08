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
  allow_auto_merge       = true # orchestration/agent_job/worker.py enables auto-merge on every ready pull request (E31); slice 3 of E18 decides whether it enqueues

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
      required_check {
        context        = "contracts, golden, imports (needs the database)"
        integration_id = 15368
      }
      required_check {
        context        = "guard of the result (C17 diff against the base)"
        integration_id = 15368
      }
      # Tiered gates (2026-12-08; RUNBOOK, "Tiered gates"): the database job and this check run their work in the merge queue only. On a pull request each one is
      # a job skipped by its `if` (or, here, a step that passes at once), and a skipped required check counts as passed, so a pull request waits for the unit
      # tests and the guard alone, and the queue waits for all four. Apply this after the workflows of the same change are on main: a required check that
      # no workflow reports would hold every pull request and every merge group.
      required_check {
        context        = "end-to-end (web/e2e)"
        integration_id = 15368
      }
    }

    merge_queue {
      merge_method = "MERGE" # the only method pull_request.allowed_merge_methods allows

      grouping_strategy = "ALLGREEN"

      # The database job runs on runners labelled esi-db and the scaler starts at most two:
      # MAX_DATABASE_RUNNERS = 2 in orchestration/runners/scaler.py (the --max-database-runners default).
      max_entries_to_build = 2
      max_entries_to_merge = 2 # the provider requires it; as many as are built at once

      min_entries_to_merge              = 1
      min_entries_to_merge_wait_minutes = 0

      # The longest timeout-minutes of a required job is 120 (the database job `gates` in gates.yml; guard-diff in
      # guard_diff.yml is 25). 150 leaves 30 minutes for a runner to start and for the status to be reported.
      check_response_timeout_minutes = 150
    }
  }
}

locals {
  labels = {
    "agent:work" = { color = "0e8a16", description = "Starts an agent job for this issue (added by a trusted account)" }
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
