# 0006. PV curtailment from the area supply-demand files is a documented exception

- Date: 2026-09-11
- Decided by: project lead
- Status: accepted, amended by 0069 (point 2: the exception is recorded in the model card; the permission table is gone)

## Context

The platform engineer's input audit (IWA-83) found an input nobody had ruled on.
The engine subtracts PV curtailment in every area (`engine.py:145-147`). The
figures come from `public_data.pv_curtailment_fy2024`, which was built from the
utilities' area supply-demand files (the eria_jukyu format).

The firewall counts area supply-demand among the examiner statistics that may
not enter the estimate outside TEPCO (`CLAUDE.md`, discipline 1;
`governance/firewall_scope.py`). The curtailment path runs through a database
table, so contract C17 could not see it.

Curtailment is a control action the grid operator takes on the supply side. It
is not a measure of demand. Validation scores demand, and the estimate reads only
the curtailment column. That separates this case from the Okinawa anchor retired
in `docs/REJECTED.md`, which fitted a factor to demand taken from the same data.

## Decision

1. **What is allowed.** The curtailment column of the utilities' area
   supply-demand files may enter the estimate in every area, as a documented
   exception. Nothing else from those files may: no demand, generation or
   interchange column, and no factor fitted on any of them.
2. **Recorded and enforced.** The exception goes into the permission table in
   `governance/firewall_scope.py`, citing this record. The table-provenance
   contract (IWA-83) enforces it:
   - the producer of `public_data.pv_curtailment_fy2024` may read only the
     curtailment column of that family of files;
   - no other engine input may read that family at all.
3. **Checkable.** The producer of `public_data.pv_curtailment_fy2024` is brought
   into the repository.
4. **A preferred alternative.** If the utilities publish curtailment records
   separately from the supply-demand files, switching to those needs no further
   ruling, and it is preferred.

## Consequences

- The paper's method section states this exception and its reason.
- The professor hears of it at the next meeting. A contrary ruling from the
  professor supersedes this record.
- Until points 2 and 3 are in place, the exception is recorded but not enforced.

## Evidence

- IWA-83: the platform engineer's input audit, 2026-09-11.
- The estimation scientist's method view, requested on IWA-83.
- `dt/engine/estimate/v6_5/engine.py:145-147`.
