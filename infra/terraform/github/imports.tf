# The live state, adopted once; `terraform plan` on the live repository shows no change.

import {
  to = github_repository.this
  id = var.repository
}

import {
  to = github_repository_ruleset.main
  id = "${var.repository}:28723514"
}

import {
  for_each = local.labels
  to       = github_issue_label.this[each.key]
  id       = each.key
}

import {
  for_each = toset(local.environments)
  to       = github_repository_environment.this[each.key]
  id       = "${var.repository}:${each.key}"
}
