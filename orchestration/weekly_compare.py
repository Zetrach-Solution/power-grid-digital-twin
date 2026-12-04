#!/usr/bin/env python3
"""The weekly comparison (decision 0019 phase 0, IWA-147): score every registered
candidate (orchestration/research_candidates.yaml) against the frozen baseline, and
post a short markdown summary — the metric table, the delta against the baseline,
n, and the provenance line (file hash, scorer commit) for each. Full detail stays in
MLflow; this only summarizes it. No generated page (the project lead's standing
rule, 2026-09-17): the summary is a Linear comment, nothing else.

**Idempotent.** A rerun of the same week must not create a second MLflow run for an
unchanged candidate: before scoring, it asks scoring_service.find_existing_run() for
a run already recorded under this exact (file content hash, scorer commit) pair, and
reuses its metrics instead of rescoring. A candidate is rescored only when its file
or the scorer itself has changed since the last run.

**Fails loudly, never silently.** A candidate whose file is missing or unreadable
does not stop the others — every other registered candidate is still scored — but it
is named, with why, in the printed log and in the posted summary, and the whole run
exits non-zero. A silently-dropped candidate is exactly the failure mode this
guards against.

**Posting to Linear is not the only record.** `LINEAR_API_KEY` is a credential this
phase introduces and that does not exist on this host yet (the project lead is
provisioning one); until it does, and on any occasion the post itself fails, the run
must still be useful. `log_summary_artifact()` logs the same markdown summary as an
MLflow artifact *before* a post is even attempted, so a missing or bad key loses only
the Linear copy — the week's scoring runs and its summary are both already recorded.
**The reverse must hold too** (review of Zetrach-Solution/power-grid-dt-history#116): `main()` wraps the MLflow-artifact step
itself, so an MLflow outage does not also cost the Linear post — the opposite of what
this fallback exists for. If MLflow is unreachable, the summary still gets its one
surviving copy, on Linear.

Read-only throughout, same as scoring_service.py: nothing here writes to the
database, and nothing here writes to the Paper A workspace or anywhere the
candidates' files live.

Usage:
    DT_DB_CONTAINER=pgdt-db LINEAR_API_KEY=... python orchestration/weekly_compare.py
    python orchestration/weekly_compare.py --dry-run          # print the summary, do not post
    python orchestration/weekly_compare.py --issue IWA-147    # post somewhere other than IWA-147
"""
import argparse
import datetime
import os
import pathlib
import sys

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "orchestration"))

import scoring_service as svc  # noqa: E402
from post_to_linear import LinearError, post_comment  # noqa: E402

REGISTRY = ROOT / "orchestration" / "research_candidates.yaml"
DEFAULT_ISSUE = "IWA-148"   # "[research lane] Weekly method comparison (standing log)"


class CandidateFailure(Exception):
    """A single candidate's failure — caught per-candidate so the rest still run."""


def load_registry(path=REGISTRY):
    reg = yaml.safe_load(path.read_text(encoding="utf-8"))
    baseline_name = reg["baseline"]
    candidates = reg["candidates"]
    if baseline_name not in candidates:
        raise CandidateFailure(f"{path}: baseline {baseline_name!r} is not among the candidates")
    if candidates[baseline_name].get("role") != "baseline":
        raise CandidateFailure(f"{path}: {baseline_name!r} is named as the baseline but its own "
                               "role is not 'baseline'")
    return baseline_name, candidates


def score_one(name, entry, tracking_uri):
    """(summary dict with a "run_id" key, reused: bool) for one registered candidate.
    `run_id` is the MLflow run this candidate's numbers came from this week — reused or
    freshly logged — so the caller can name an immutable reference for it, never
    "latest" (the reviewer's must-fix 2 on IWA-147). Raises CandidateFailure, naming
    the candidate, on anything that stops it — a missing file, an unreadable one, or a
    scoring error.

    **Leaks nothing on a failure path** (the reviewer's must-fix 1): the only route by
    which a truth value or a truth-derived per-station number may leave this function is
    the summary dict on success. Any other exception's own text is discarded — only its
    type name is kept — because nothing here can prove in general that an underlying
    library's exception message is free of the data it was operating on when it failed;
    `str(e)` might quote it, `repr(e)` might quote it, and both are refused."""
    path = pathlib.Path(entry["path"])
    if not path.exists():
        raise CandidateFailure(f"{name}: file not found: {path}")
    try:
        sha = svc.content_hash(path)
        commit, dirty = svc.dt_validate_commit()
        svc_commit, svc_dirty = svc.service_commit()
        # Refused before find_existing_run() is even called (review of Zetrach-Solution/power-grid-dt-history#121, second
        # must-fix on IWA-155): a guard placed after the thing it protects is not a
        # guard — querying the idempotency key with a missing commit would query it
        # with exactly the untrustworthy value log_to_mlflow() below refuses to record.
        svc.refuse_missing_commits(commit, svc_commit)
        existing = svc.find_existing_run(tracking_uri, sha, commit, svc_commit)
        if existing is not None:
            m = existing.data.metrics
            return {"station_basis": existing.data.params.get("station_basis", svc.STATION_BASIS),
                   "n": int(m["n"]), "ape_median": m["ape_median"], "r_median": m["r_median"],
                   "cv_rmse_median": m["cv_rmse_median"], "run_id": existing.info.run_id,
                   "estimate_sha256": sha, "scorer_commit": commit,
                   "service_commit": existing.data.params.get("service_commit", svc_commit)}, True
        df, masked = svc.score_file(path)
        summary = svc.national_summary(df)
        run_id = svc.log_to_mlflow(tracking_uri, name, path, summary, commit, dirty, svc_commit, svc_dirty)
        return {**summary, "run_id": run_id, "estimate_sha256": sha, "scorer_commit": commit,
               "service_commit": svc_commit}, False
    except CandidateFailure:
        raise
    except FileNotFoundError as err:
        raise CandidateFailure(f"{name}: file not found: {path}") from err
    except svc.ScoringError as e:
        # scoring_service's own errors are hand-written by this codebase, never a
        # library's — safe to pass through verbatim (a refused frozen container, a
        # malformed export, or a dirty scorer commit; none of these can quote truth).
        raise CandidateFailure(f"{name}: {e}") from e
    except Exception as e:
        raise CandidateFailure(f"{name}: scoring failed ({type(e).__name__}); "
                               "detail withheld, since it may quote truth (review of IWA-147)") from None


def render_summary(baseline_name, rows, failures, generated_at):
    """rows: [(name, role, summary, reused)]. failures: [str].

    **Names the baseline by an immutable reference, never "latest"** (the reviewer's
    must-fix 2 on IWA-147): the exact MLflow run id the baseline's own numbers came
    from this week, so a comparison never quietly changes meaning between weeks if the
    scorer itself changes underneath the same "v6.5" label — the run id pins which
    scoring of it this table used. That claim needs both halves of the scorer named
    (IWA-155): `dt/validate`'s commit alone missed a change in the scoring service
    itself (its DSN parsing, its frozen-database guard, its summary), so the provenance
    line below also states `orchestration/scoring_service.py`'s own commit."""
    lines = [f"### Weekly research-lane comparison — {generated_at}", ""]
    base = next((s for n, r, s, _ in rows if n == baseline_name), None)
    if base is not None:
        lines.append(f"Baseline: **{baseline_name}**, MLflow run `{base['run_id']}` "
                     f"(estimate `{base['estimate_sha256'][:12]}`, scorer `{base['scorer_commit'][:12]}`, "
                     f"service `{base['service_commit'][:12]}`).")
        lines.append("")
    lines.append("| candidate | n | APE | Δ APE | r | Δ r | CV-RMSE | Δ CV-RMSE |")
    lines.append("|---|---|---|---|---|---|---|---|")
    for name, role, s, _ in rows:
        if role == "baseline" or base is None:
            d_ape = d_r = d_cv = "—"
        else:
            d_ape = f"{s['ape_median'] - base['ape_median']:+.1f}"
            d_r = f"{s['r_median'] - base['r_median']:+.3f}"
            d_cv = f"{s['cv_rmse_median'] - base['cv_rmse_median']:+.1f}"
        star = " (baseline)" if role == "baseline" else ""
        lines.append(f"| {name}{star} | {s['n']} | {s['ape_median']} | {d_ape} | "
                     f"{s['r_median']} | {d_r} | {s['cv_rmse_median']} | {d_cv} |")
    lines.append("")
    lines.append("Station basis: " + (base["station_basis"] if base else svc.STATION_BASIS)
                + ". Provenance per candidate:")
    for name, _role, s, reused in rows:
        note = " (reused: unchanged since the last run)" if reused else ""
        lines.append(f"- **{name}**: MLflow run `{s['run_id']}`, estimate `{s['estimate_sha256'][:12]}`, "
                     f"scorer `{s['scorer_commit'][:12]}`, service `{s['service_commit'][:12]}`{note}")
    if failures:
        lines.append("")
        lines.append("**Skipped, not silently:**")
        for f in failures:
            lines.append(f"- {f}")
    return "\n".join(lines) + "\n"


WEEKLY_EXPERIMENT_NAME = "pgdt-weekly-compare"


def log_summary_artifact(tracking_uri, generated_at, body):
    """Record this week's summary as an MLflow artifact, independent of whether it can
    also be posted to Linear (the project lead's ruling, 2026-09-17: LINEAR_API_KEY is a
    credential that does not exist on this host yet, and the weekly run must still be
    useful without it — nothing is lost when the post fails, because the scoring runs
    and this summary are already recorded before posting is even attempted). Returns the
    MLflow run id."""
    import mlflow
    mlflow.set_tracking_uri(tracking_uri)
    mlflow.set_experiment(WEEKLY_EXPERIMENT_NAME)
    with mlflow.start_run(run_name=f"weekly-{generated_at[:10]}") as run:
        mlflow.log_text(body, "summary.md")
        return run.info.run_id


def main(argv=None):
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--issue", default=DEFAULT_ISSUE, help=f"Linear issue to post to (default: {DEFAULT_ISSUE})")
    ap.add_argument("--tracking-uri", default=os.environ.get("MLFLOW_TRACKING_URI", "http://127.0.0.1:5500"))
    ap.add_argument("--registry", type=pathlib.Path, default=REGISTRY)
    ap.add_argument("--dry-run", action="store_true", help="print the summary; do not post it")
    a = ap.parse_args(argv)

    baseline_name, candidates = load_registry(a.registry)
    rows, failures = [], []
    for name, entry in candidates.items():
        role = entry.get("role", "candidate")
        try:
            summary, reused = score_one(name, entry, a.tracking_uri)
            rows.append((name, role, summary, reused))
            print(f"  {name:12} n={summary['n']:<6} ape={summary['ape_median']} "
                 f"r={summary['r_median']} cv_rmse={summary['cv_rmse_median']}"
                 + (" (reused)" if reused else ""))
        except CandidateFailure as e:
            print(f"  ★SKIPPED {e}", file=sys.stderr)
            failures.append(str(e))

    generated_at = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    body = render_summary(baseline_name, rows, failures, generated_at)
    print("\n" + body)

    if a.dry_run:
        print("(--dry-run: not posted, not logged)")
    else:
        # Logged before posting is even attempted: the scoring runs above and this
        # summary are both already recorded in MLflow regardless of whether the post
        # below succeeds, so a missing or bad LINEAR_API_KEY never loses the week's
        # result — only the Linear copy of it. This half is itself wrapped (review of
        # Zetrach-Solution/power-grid-dt-history#116): an MLflow outage must not also cost the Linear post, which is the
        # opposite of what this fallback exists for — if MLflow is unreachable, the
        # summary still gets its one surviving copy, on Linear.
        weekly_run_id = None
        try:
            weekly_run_id = log_summary_artifact(a.tracking_uri, generated_at, body)
            print(f"summary recorded: MLflow run {weekly_run_id} (experiment {WEEKLY_EXPERIMENT_NAME!r})")
        except Exception as e:
            print(f"★[weekly_compare] could not record the summary in MLflow ({type(e).__name__}); "
                 "posting to Linear anyway, since that is the only copy left", file=sys.stderr)
            failures.append(f"could not record the summary in MLflow: {type(e).__name__}")
        try:
            comment_id = post_comment(a.issue, body)
            print(f"posted comment {comment_id} on {a.issue}")
        except LinearError as e:
            print(f"★{e}", file=sys.stderr)
            if weekly_run_id:
                print(f"the summary is still recorded at MLflow run {weekly_run_id}; only the "
                     f"Linear post failed", file=sys.stderr)
            else:
                print("★the summary is recorded nowhere now: neither MLflow nor Linear has it", file=sys.stderr)
            failures.append(f"could not post to Linear: {e}")

    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
