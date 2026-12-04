# Re-running the estimate

`analysis/unified/persist_stage2_fy2024.py` deletes and rewrites rows under the
default `run_id`. It is not a read-only reproduction, whatever the word
"idempotent" in its docstring suggests: it reproduces the previous numbers only
if the code and inputs are unchanged, and on 2026-07-31 they were not. Treat a
re-run as a write to the single source of truth, because that is what it is.

## Decide what you are actually doing

**Checking whether the code still reproduces the database — no writes.**
Compute in memory and compare. This answers the question without touching
anything:

```bash
DT_DB_CONTAINER=pgdt-db python governance/golden.py --check
```

That is the first thing to reach for. The July 2026 incident happened because a
write-path re-run was used to answer a read-only question.

**Trying a variant.** Route it to a separate run id so the baseline is untouched:

```bash
DT_RUN_PREFIX=trial_20260801_ python analysis/unified/persist_stage2_fy2024.py
```

The prefix must not begin with `stage2_pvaware` — fifteen consumers select with
`run_id LIKE 'stage2_pvaware%'` and would double-count. The script refuses such a
prefix.

> Consumers that do **not** filter by `run_id` at all will still be polluted by a
> trial run. `emitter/emit.py` in the web repository is one of them today: it
> aggregates `lab_data.estimated_demand_fy2024` with no run filter. Fix that
> before relying on trial runs, or the served product silently doubles.

**Updating the baseline.** Only when the numbers are meant to change, and you can
say why.

## Updating the baseline

```bash
# 1. Take a restore point and verify it is readable
docker exec -i "$PGDT_DB" pg_dump -U postgres -d lab_database -Fc \
  --table='lab_data.estimated_demand*' --table='lab_data.estimation_run' \
  > ../_dbdump/estimated_demand_$(date +%Y%m%d)_pre_rerun.dump
docker exec -i "$PGDT_DB" pg_restore --list < ../_dbdump/<file>.dump | head

# 2. Run, with the write made explicit
DT_DB_CONTAINER=pgdt-db ALLOW_DB_WRITE=1 \
  python analysis/unified/persist_stage2_fy2024.py

# 3. Project into the canonical layer — the map reads this, not lab_data
DT_DB_CONTAINER=pgdt-db python analysis/unified/sync_canonical.py

# 4. Compare against the reference and explain every difference
DT_DB_CONTAINER=pgdt-db python governance/golden.py --check

# 5. Only if the change was intended: regenerate the published numbers
DT_DB_CONTAINER=pgdt-db python dt/publish/gen_key_numbers.py

# 6. Gates
DT_DB_CONTAINER=pgdt-db python governance/check_contracts.py
DT_DB_CONTAINER=pgdt-db python governance/verify.py
```

An unverified dump is not a backup. Step 1 lists it for a reason.

## Notes that cost time to learn

- **A single non-TEPCO region cannot be run alone.** The engine computes TEPCO
  first as its fallback basis, so `... persist_stage2_fy2024.py OKINAWA` fails.
  Include TEPCO, or run everything.
- **Skipping step 3 leaves the map inconsistent.** The explorer build has its own
  contract that catches this and tells you to run `sync_canonical.py`; believe it.
- **Layer composition (z1 / z1s / z2) moves by a few stations between runs.**
  That is known and tolerated. Level shifts of a percent are not.
- Full national run: roughly 25–40 minutes, ~55 million rows.

## Afterwards

If the numbers changed on purpose, re-freeze the golden reference in the same
commit that argues for the change — never to make a failing check pass.

This file will fold into `RUNBOOK.md` when the restructuring reaches that phase.
