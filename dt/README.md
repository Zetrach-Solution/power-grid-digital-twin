# `dt/` — the computation kernel

The only package meant to be imported. Scripts under `pipelines/` and
`governance/` call into it; nothing here calls back out.

| package | what lives here | may import |
|---|---|---|
| `core/` | pure functions — naming, purification, bands. No IO. | nothing |
| `db/` | the only place that reaches the database | `core` |
| `ingest/` | fetching public data and loading it | `core`, `db` |
| `foundation/` | the grid's digital representation: roster, mesh, topology, PV siting | `core`, `db` |
| `calib/` | deriving coefficients in the calibration area | `core`, `db` |
| `engine/estimate/v6_5/` | the published engine | `core`, `db` |
| `validate/` | checking the estimate against evidence it never saw | `core`, `db` |
| `publish/` | projecting the SSOT onto the published contract. No computation. | `core`, `db` |

**`validate/` must never be imported by `engine/`.** The dependency runs one way
only; that is what keeps "validation data is the answer key" structural rather
than merely written down. Contract C17 checks the estimation side's reachable
set, and it checks it through files as well as imports — the engine receives
calibration results as CSV, so an import-only check would miss the path that
matters.

## Where things went

Files moved here from `analysis/unified/`, which held 106 modules in one flat
directory with no way to tell current work from abandoned work. The frozen modules
and the unpromoted experiments left main in 2026-12; git history keeps them.

`git log --follow <file>` still works: everything moved with `git mv`.

## Two rules worth stating

**Derived quantities are computed, printed and registered — never configured.**
A calibration constant that lives in a config file, or in a commit message, stops
being derived and becomes a number somebody once typed. That is how a 3.8% level
shift survived a repository migration unnoticed for eleven days.

**A version is frozen once published.** New method versions get a new directory
under `engine/estimate/`; the published one takes bug fixes only, and each carries
its own golden reference. Otherwise this becomes six half-dead engines.
