#!/usr/bin/env bash
# The job-started hook of an ESI account's deploy runner (decision 0073): the runner's own guard, whatever a workflow file says.
#
#   ~/actions-runner/.env:  ACTIONS_RUNNER_HOOK_JOB_STARTED=/home/<account>/pgdt/repo/orchestration/host/deploy_runner_hook.sh
#
# The runner runs it before every job; GitHub's rule is that any exit code but 0 fails the job before a step runs. It accepts a job only
# when all four hold, and refuses (exit 1, the reason on standard error) otherwise:
#   GITHUB_REPOSITORY    is this repository (REPOSITORY; governance/host_tasks.py CLONE_ORIGIN_NAME, a test holds them equal);
#   GITHUB_EVENT_NAME    is workflow_dispatch or workflow_run (the Lead's dispatch of promote.yml; no pull request event);
#   GITHUB_REF           is refs/heads/main;
#   GITHUB_WORKFLOW_REF  is <REPOSITORY>/.github/workflows/promote.yml@refs/heads/main.
# It reads only those four variables and prints no other value.
set -u

REPOSITORY=Zetrach-Solution/power-grid-digital-twin
WORKFLOW=.github/workflows/promote.yml

refuse() {
  echo "deploy_runner_hook: refused: $1; this runner takes $WORKFLOW on main of $REPOSITORY only (decision 0073)" >&2
  exit 1
}

[ "${GITHUB_REPOSITORY:-}" = "$REPOSITORY" ] || refuse "the repository is '${GITHUB_REPOSITORY:-}'"
case "${GITHUB_EVENT_NAME:-}" in
  workflow_dispatch|workflow_run) ;;
  *) refuse "the event is '${GITHUB_EVENT_NAME:-}'" ;;
esac
[ "${GITHUB_REF:-}" = refs/heads/main ] || refuse "the ref is '${GITHUB_REF:-}'"
[ "${GITHUB_WORKFLOW_REF:-}" = "$REPOSITORY/$WORKFLOW@refs/heads/main" ] || refuse "the workflow is '${GITHUB_WORKFLOW_REF:-}'"
echo "deploy_runner_hook: accepted $WORKFLOW on main ($GITHUB_EVENT_NAME)"
