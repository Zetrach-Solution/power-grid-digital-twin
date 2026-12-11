# 0073. Pull-based deployment by the owning account: a runner per ESI account behind the promote gate, and a reconcile timer

- Date: 2026-12-11
- Decided by: project lead (four rulings of 2026-12-11, issue #795)
- Status: proposed (accepted when the pull request that carries it merges)
- Amends: 0051, slice 4 (where the gated deploy job runs), "Rules out" (a standing registry credential on the host), and its open S6
  (moving to new tags automatically)

## Context

On 2026-12-11 five releases were deployed by hand. After `promote.yml` cut each tag, the Lead session built a git bundle on Windows,
streamed it over ssh into `pgdt-svc`, ran a move script from `/tmp` there (`checkout --target clone` and `install_user_env.sh --role svc`),
then `host_tasks.py migrate`. None of these steps was in the repository's deploy path, and the pipeline waited on that session: 11
minutes after #779 merged, nothing had acted. Decision 0051 planned slice 4 as a job on the Windows `deploy` runner, which would deploy
into ESI from another host and account. A first route, a CI runner started by the runner pool's scaler (#761), crossed accounts and was
reverted (#765).

The project lead ruled on 2026-12-11:

1. A read-only deploy key or a read token on a service account is acceptable.
2. Event-driven automation needs a realtime event and a polling fallback.
3. The account that owns a database operates on it: no cross-account credential or port.
4. Buy before build: the homegrown glue goes.

## Decision

1. **One target.** What an ESI account runs is the target of the newest GitHub Deployment record that `conf/deploy/promote.py` wrote
   for that account's product (task `promote` or `rollback`, environment `production`): `promote.py current_target()`. Nothing else
   names a target. A rollback is a newer record naming the earlier tag, so it is deployed the same way.
2. **Two triggers, one entry point.** Both call `governance/host_tasks.py deploy --role <role>`, which is idempotent: at the target it
   exits 0 (`in sync`); otherwise it waits for the account's window, fetches, moves the clone, writes the units, migrates, restarts
   and checks health, and puts the previous commit back on any failure.
   - **The realtime trigger** is the job `deploy-svc` of `promote.yml`, after `record`, in the environment `production`, on a
     GitHub Actions runner registered under the target's own account (label `pgdt-svc`). It records the outcome with `finish`.
   - **The fallback** is that account's reconcile timer (`pgdt-svc-reconcile`, hourly). A run that applies a target the job missed
     fails its unit, so the miss is seen.
3. **The runner's own guard.** The runner's job-started hook (`orchestration/host/deploy_runner_hook.sh`) fails every job that is not
   `promote.yml` on `main` of this repository, started by `workflow_dispatch` or `workflow_run`. The runner sits in a runner group of
   its own, restricted to this repository and to that workflow. No job a pull request reaches may select a deploy runner's label
   (`governance/runner_labels.py`).
4. **Credentials.** Each service account holds one read-only git deploy key and one read token for the records (deployments and
   contents: read), mode 0600, named by a host setting. This replaces 0051's "Rules out ... a standing registry credential on the
   host" for these two. The deploy job holds nothing standing: it uses the job's `GITHUB_TOKEN`.
5. **0051 slice 4** runs on the target's own account, not on the Windows `deploy` runner. **0051's S6** is closed by this record for
   `pgdt-svc`; `pgdt-stg` and `pgdt-prd` follow once the images are published to GHCR (#497).
6. **Who approves is unchanged.** The Lead's `promote` dispatch and the `production` environment's reviewer stay the gate (SO-10 B;
   0051 point 3). There is no continuous deployment to production without that gate.

### Event delivery

The realtime event reaches the account without anything listening on the host. The runner keeps an outbound HTTPS long poll to GitHub
on port 443 ("the runner then starts listening for jobs via the message queue HTTP long poll"), so the university border needs no
inbound rule. GitHub keeps a queued job for 24 hours before it cancels it, so a runner that is down for less than that loses no event:
the job runs when the runner returns. For a longer outage the reconcile timer reads the same records and applies the same target within
the hour. A webhook receiver (Komodo's `/listener`, Portainer's and Doco-CD's webhooks) needs an inbound route and is not used.

## Mainstream equivalent

Pull-based continuous delivery by an in-environment agent behind a deployment-environment gate, with a reconcile loop as the fallback:
a GitOps controller (Argo CD or Flux on Kubernetes; Komodo, Doco-CD or Portainer on Compose). It is not used now, and is a row of
0059's "Deliberate deviations":

| Mainstream | What we use instead | Why not now | Revisit when |
|---|---|---|---|
| A GitOps controller (Argo CD or Flux on Kubernetes; Komodo, Doco-CD or Portainer on Compose) | a GitHub Actions runner per ESI account taking the gate's own job, plus a systemd reconcile timer (decision 0073) | ESI runs systemd units, not Compose stacks; the controllers' realtime path is an inbound webhook; a controller adds a control plane that commands other accounts | the services move to Kubernetes or to Compose stacks on more than one host, or the reconcile timer applies a target the runner missed more than once in a month |

The candidates compared (issue #795): Komodo tracks image digests or a Stack's `commit`, beside the records, and its Core commands every
account; Portainer CE has limits on rootless Docker and no host pre-deploy step; Doco-CD runs no host command, so `host_tasks.py
migrate` could not run before a deploy, and polls one fixed reference where each release is a new tag; Dockge has no git source.

## Consequences

- No hand step after the gate for `pgdt-svc`: the bundle, the ssh stream, the move script in `/tmp` and the hand `finish` go. The
  clone's hourly fetch timer goes too (the deploy fetches first), and so does `checkout --target clone --back` (a rollback is a redeploy).
- One process per account: the runner updates itself (GitHub's default) and is removed by GitHub after 14 days offline.
- The reconcile timer's ping waits for a Healthchecks slot: the free plan's 20 checks are all declared. Until then its failed unit is
  the signal (`systemctl --user --failed`).
- Rules out: a deploy runner in another account; an inbound listener for deploy events; a `pull_request` trigger on any job a deploy
  label can take; an ephemeral-runner scaler per account.

## Evidence

- Issue #795 (the rulings, the candidate table and its sources); #761 reverted by #765 (the cross-account route).
- `governance/host_tasks.py deploy` and its tests in `tests/unit/test_host_tasks.py`; the hook's tests there; the label rule in
  `tests/unit/test_runner_labels.py`.
