#!/usr/bin/env bash
# The job-started hook of an ESI account's deploy runner (decision 0073; RUNBOOK, "Deploying to an ESI account"): any exit but 0 fails the job before a step runs.
REPOSITORY=Zetrach-Solution/power-grid-digital-twin
refuse() { echo "deploy_runner_hook: refused: $1; this runner takes promote.yml on main of $REPOSITORY only (decision 0073)" >&2; exit 1; }
[ "${GITHUB_REPOSITORY:-}" = "$REPOSITORY" ] || refuse "the repository is '${GITHUB_REPOSITORY:-}'"
[[ "${GITHUB_EVENT_NAME:-}" =~ ^(workflow_dispatch|workflow_run)$ ]] || refuse "the event is '${GITHUB_EVENT_NAME:-}'"
[ "${GITHUB_REF:-}" = refs/heads/main ] || refuse "the ref is '${GITHUB_REF:-}'"
[ "${GITHUB_WORKFLOW_REF:-}" = "$REPOSITORY/.github/workflows/promote.yml@refs/heads/main" ] || refuse "the workflow is '${GITHUB_WORKFLOW_REF:-}'"
echo "deploy_runner_hook: accepted promote.yml on main ($GITHUB_EVENT_NAME)"
