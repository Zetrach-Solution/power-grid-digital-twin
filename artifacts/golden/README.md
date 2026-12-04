# Golden reference — the safety line for the restructuring

The `dt/` restructuring moves and rewrites most of this codebase. Exactly one
property must survive untouched: the numbers.

`fy2024.json` freezes what "unchanged" means, measured from a state that had
already passed contracts 20/20 and `verify.py` 6/6. Every refactor phase is held
to it:

```bash
DT_DB_CONTAINER=pgdt-db python governance/golden.py --check
```

Tolerance is zero. A refactor has no licence to move a digit. If a number must
change, that is a separate commit with its own argument — never a side effect of
moving a file.

## What it covers

| Group | Why it is in here |
|---|---|
| per-region rows / stations / Σnet / Σgross / ΣPV | the estimate itself |
| src layer composition (z1 / z1s / z2) | layer assignment is sensitive to level shifts |
| validation tiers (T1 / T2 / T3) | changes here mean the projection moved |
| annual capture vs EGC | the physical-band test, an independent yardstick |
| blind monthly validation | shape accuracy, independent of level |
| sha256 of the engine's required inputs | the numbers cannot change without one of these changing |
| published key numbers | what the outside world is told |

## Why zero tolerance is the right choice

In July 2026 a level file lost a calibration step during a repository migration.
Nothing failed; every contract still passed; the discrepancy was 3.8% and it went
unnoticed for eleven days, until someone re-ran the pipeline and compared. A
tolerance band would have hidden it. The reference exists so the next such shift
is caught within one command instead of eleven days.

## Re-freezing

Only after an intentional, argued numeric change — and then the commit that
re-freezes must explain what moved and why. Never re-freeze to make a failing
check pass.
