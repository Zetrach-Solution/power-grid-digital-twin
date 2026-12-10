# 0013. A method another researcher owns is reproduced faithfully, and its validity is theirs to claim

- Date: 2026-09-13
- Decided by: project lead
- Status: accepted; amended 2026-10-08 (point 3: the fitted outputs are fenced pre-emptively), and by 0069 (point 3: the fence is gone);
  that amendment's account of who decided D32 is corrected by 0028 point 3

## Context

The PV estimation method, whose outputs include the pv1 series (`pv1_k_monthly`,
`pv1_totalgen_regional`, `pv1_haihen_capacity`), belongs to another researcher. The
platform integrates it rather than developing it.

While scoping foundation ledger row 7, the estimation scientist found that `pv1_national`
fits its monthly coefficient in all ten areas against `public_data.occto_supply_demand`.
The validation firewall lists that table as an examiner statistic. pv1 is not the
engine's input (ledger row 10), but the map's PV layer and its net separation read it.
The question was whether the firewall discipline applies to such a method, and so
whether the map should retire pv1, relabel it or rebuild it.

## Decision

1. **Faithful reproduction.** A method another researcher owns, once integrated into the
   platform, is reproduced faithfully: the same method and the same inputs, including any
   calibration against statistics that PGDT's own estimate may not use. The platform does
   not alter, relabel or retire it on firewall grounds.
2. **The owner claims it.** The method's validity is claimed by its owner, not by PGDT.
   Where the platform shows or documents such a method, it attributes the method to its
   owner. That is a statement of provenance, not a caveat.
3. **The firewall governs PGDT's own estimate.** Discipline 1 of `CLAUDE.md` and contract
   C17 apply to PGDT's own estimate: the engine's import closure and the producers of the
   engine's required inputs. If an integrated method's output were to become a required
   input of the engine, the firewall would apply to it, and the change would stop for the
   project lead.
4. **Proved as any port is.** Faithful reproduction is proved by a check mode that
   reproduces the stored object, under the foundation ledger's rule.

**Amendment, 2026-10-08.** Point 3 waited for an integrated method's output to become a
required input before the firewall applied to it. For the PV method's fitted outputs, the
pv1 tables and files calibrated against `occto_supply_demand`, the firewall now applies
before that point: [Zetrach-Solution/power-grid-dt-history#199](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/199) put the pv1 output files on C17's FORBIDDEN list, and [Zetrach-Solution/power-grid-dt-history#198](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/198), merging in
the D4 database window, adds the pv1 tables, so the estimating side cannot read them at all. This only strengthens the firewall. Points 1, 2 and 4 are
unchanged: the method is still reproduced faithfully, and the map still shows pv1 as its
owner's. The project lead delegated this ruling (D32) to the lead assistant on 2026-10-08.

## Consequences

- The map keeps pv1 as it is. The options raised on IWA-112 (retire, relabel, rebuild
  without the fit) are closed.
- Ledger row 7 (7a merged as [Zetrach-Solution/power-grid-dt-history#71](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/71), and 7b) continues as a faithful port, the fit against
  `occto_supply_demand` included. The ported modules carry a provenance line naming the
  method's owner.
- The research claim, how far public data alone can reach, is about PGDT's estimate.
  Documents do not describe an integrated method's output as a public-data-only estimate
  of PGDT's.
- C17 needs no change. pv1 is outside the engine's closure today, and [Zetrach-Solution/power-grid-dt-history#71](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/71)'s review
  confirmed that it stays outside.

## Evidence

- The project lead said that the PV estimation method is another researcher's
  responsibility. That researcher did fit its parameters against METI data and other examiner
  statistics, but that does not matter, because defending the method's validity to
  outside readers is their job. What the platform has to do is reproduce their results
  faithfully, keeping their method exactly as it is, and integrate their workflow into the
  platform, which is also what the professor asked for (project lead, 2026-09-13, Lead
  session).
- The IWA-119 row 7 scoping comment (2026-09-13), IWA-112, and PR [Zetrach-Solution/power-grid-dt-history#71](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/71) with its review.
