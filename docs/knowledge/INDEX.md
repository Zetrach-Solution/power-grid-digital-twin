# Knowledge index

Twenty-five notes exported from working memory. They are a record of what was
true when written, **not a guarantee about now** — several describe a directory
layout that no longer exists, or a defect that has since been fixed.

`status` is the first thing to check. A `superseded` note is kept because the
reasoning in it is still worth reading; its conclusions are not.

Any `file:line` claim must be checked against the current code before use.

A note marked *(pgdt-ops)* lives with the agents' operating space in the private repository
`pgdt-ops`, at `$PGDT_OPS/docs/knowledge/` under the same file name.

| note | status | what it covers |
|---|---|---|
| `feedback_deliverable_language.md` (pgdt-ops) | current | A deliverable's language: conceive it from the concept as a native speaker of that language would (never translate); documents and interface alike; a two-step gate |
| `feedback_env.md` (pgdt-ops) | current | The Python runtime environment (uv + venv) and package versions |
| `feedback_method_uniformity.md` (pgdt-ops) | current | When an improvement is adopted: generality is recognised only if it applies in a majority of areas; single-area exceptions are withdrawn (the Hokuriku degree-day factor as precedent); unification is all-or-nothing |
| `feedback_no_loo.md` (pgdt-ops) | current | Leave-one-out and any leakage are banned in accuracy evaluation, nationally. The project lead's standing order (2026-07) |
| `feedback_trustworthiness.md` (pgdt-ops) | current | Trustworthiness as a product comes first. Work that raises accuracy, consistency, scientific rigour or reliability may proceed autonomously (order of 2026-07) |
| `feedback_ux_global_consistency.md` (pgdt-ops) | current | Global attributes (map rendering, colours, zoom behaviour) are implemented consistently across every variable, tab and state. A partial implementation splits the UX and fails |
| `feedback_validation_firewall.md` (pgdt-ops) | **superseded** | Validation data is the answer key: not read on the estimating side, not injected to make figures fit; write the pass criterion before the experiment and accept a no |
| `feedback_verification_discipline.md` (pgdt-ops) | current | Verification discipline for reading, parsing, searching and reading images: never assert done or not found without evidence |
| `feedback_visual_proof_loop.md` (pgdt-ops) | current | Deliverables (paper PDF, slides, figures) are rendered to images and inspected page by page, in full; never judged from the tex or the code alone. No skimping on resolution (150 dpi or more; 300 dpi to inspect a figure) |
| [project_dt_backlog.md](project_dt_backlog.md) | **superseded** | Queue of the DT's autonomous development loop (tasks in priority order, each with its done condition). The live STATE that dt-dev-loop read and updated on every iteration |
| [project_dt_product_roadmap.md](project_dt_product_roadmap.md) | current | Where the project stands as an enterprise / government-grade DT (maturity L2.5-3 of 6), proposals A-F (decision-driven, trust layer, scenario algebra, federation, operations, governance), a three-stage roadmap, and what to stop doing |
| [project_macro_constraint.md](project_macro_constraint.md) | current | Part 4, the macro constraint = Σdistribution substations/EGC(high+low) ≈ 1.02-1.08, calibrated on TEPCO truth (full year 1.035); subtracting a PV term from the denominator is wrong; now, after the P1 level closure, 3/10 in the physical band (TEPCO 104 = matches truth); all 10 areas [95,113] |
| [project_methodology.md](project_methodology.md) | current | One estimation methodology (started 2026-07-09), a 3-way classification policy (pure residual / residual + bundling / other), full-year validation, and the answer to accuracy × generality (a universal procedure × local parameters) |
| [project_national_unification.md](project_national_unification.md) | current | Proposal for a national unified architecture (a CIM-aligned canonical data layer + one estimation method + one validation protocol + a 3-axis classification) and its staged roadmap. To start once the rollout to every area is complete |
| [project_stage2_accuracy.md](project_stage2_accuracy.md) | current | Stage 2 accuracy, the figures of record. "Improved across the board" was wrong; the old TEPCO shape came from LT (a breach of the masking agreement); accuracy splits into two tiers, z1 (23%) and z2 (77%); night-time under-estimation is the systematic error |
| [README.md](README.md) | current | `docs/knowledge/`: knowledge for handover (an export of working memory) |

## Why these are superseded

- **feedback_validation_firewall.md** — the meti_knn leak it cites vanished with the migration; the firewall is now contract C17
- **project_dt_backlog.md** — items 10 and 11 are closed; the three-worktree layout it assumes was retired 2026-07-30

Nine notes were taken out of the public tree on 2026-12-03, before the repository was published: they described states that no longer exist (the clean-room migration, portability, the TEPCO rules now in CLAUDE.md, the front-end decision, the lab database of June 2026, the July modernisation and FY2024 operations records, the retired explorer's design guidance, the June data-source reconnaissance). They remain in the private history repository.
