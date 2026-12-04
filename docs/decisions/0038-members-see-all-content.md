# 0038. Members see all content, per-substation values included

- Date: 2026-10-27
- Decided by: project lead
- Status: accepted; point 2, and point 4 as far as the measured values go, are amended by 0039
- Amends:
  - 0019 point 1, the sentence "Derived substation-level estimates stay inside the lab, by
    institution policy. External material shows method, architecture and aggregates only."
    That boundary now includes signed-in members of the product, under the scope below;
  - 0020 point 1, the sensitivity class `lab`, in the same way;
  - 0020 point 3, for members only: which substations carry a held-back measurement (the
    designation) is no longer restricted from signed-in members. The mapping to the truth
    and the truth values themselves stay restricted (point 4);
  - 0030 is unchanged and stays the rule for the open, unauthenticated release pages.

## Context

0019 kept derived substation-level estimates inside the lab and allowed external material to
show method, architecture and aggregates only. 0030 widened "the lab" to the IIS internal
network for the release pages. The member product (0033: publication database, read-only API,
identity) is meant for paying members from April 2027, and the ESI phase-4 demo in early
December 2026 shows it.

Several defaults kept the member build narrower than the internal pages:
- members saw aggregates only (issue [Zetrach-Solution/power-grid-dt-history#495](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/495));
- flow-derived values were internal preview only, pending the utilities' terms (issue [Zetrach-Solution/power-grid-dt-history#479](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/479), D52);
- the member build hid which substations carry a held-back measurement, the reason a
  substation is left out of the counted set, the load side and basis marker of the headroom
  module, and the per-substation validation tier (D54).

On 2026-10-27, in the Lead session and in their decision panel, the project lead ruled on all
of these. Their own words are kept in `PGDT_state/lead/rulings/2026-10-27_panel_answers.md`,
outside the repository. Paraphrased:
- members may see all content;
- the boundary includes what the member build used to hide;
- consent will not be sought from TEPCO or Kansai.

## Decision

1. **Signed-in members see all content of the product,** per-substation hourly values
   included. This covers every module the member build serves. Members are signed in
   through 0033's identity gate; nothing here applies to an unauthenticated page.
2. **Members see the designation, not the answer key's values.** Members may see which
   substations carry a held-back measurement, why a substation is outside the counted set,
   the headroom module's load side and basis marker, and the validation tier per substation.
   They do not see the measured values at held-back substations: those are truth, not
   product content, and stay in the validation schema (point 4). The integrity of any
   hold-out (0036) comes from the engine fence: contract C17 and the hold-out contract. It
   never rests on members not knowing which substations are held out.
3. **The utilities' terms.** The project lead decided to show flow-derived values to members
   without seeking consent from TEPCO or Kansai, whose terms require prior written consent or
   a licence for redisplay. Copy presents this as the project lead's decision. It never says
   the terms allow it. Rows that summarise each publisher's terms keep reporting the
   publisher's page as it reads.
4. **What stays inside the platform:**
   - the truth itself: the measured values in the validation schema, and the answer-key
     mapping of 0020 point 4 (`validation.flow_truth_membership` and
     `validation.flow_truth_rule`, with the `flow_lt_truth` view over them). Only the
     designation of point 2 is widened. The station ladder's name-matching bridge
     (`validation.station_key_map`) holds no measured values and stays the basis of the
     member build;
   - the NDA smart-meter data and the licensed Zenrin data, and anything derived from them.
     No output derived from the NDA or Zenrin data reaches members through this record.

   **What does not change:**
   - the version and run-id rulings of 2026-10-23: members receive no run id, estimate
     version or build id;
   - the open, unauthenticated release pages keep 0030's scope;
   - the validation firewall (C17) and the hold-out rule (0036).
5. **Order of change.** Platform changes the disclosure middleware and its tests, and the
   Product Engineer changes the member-build tests, each in their own pull request after this
   record merges. The PM's copy pull request stays Draft until both have merged, and its body
   names their merge commits. The first member release that serves the widened content must
   carry that copy; its dry run checks it, so members never see held-back markers or
   flow-derived values without the copy that explains them, nor copy for content not served.

## Consequences

- [Zetrach-Solution/power-grid-dt-history#479](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/479) and [Zetrach-Solution/power-grid-dt-history#495](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/495) are closed as decided (2026-10-27). D54 (the validation tier on the card)
  becomes "show".
- 0019 cites an institution policy. Confirming that the policy allows members to see
  substation-level estimates is the project lead's step, outside the repository, before any
  showing of the member product outside the IIS network, the December 2026 ESI demo
  included, unless the project lead records that the demo goes ahead without it. This record
  states the decision; it does not state the institution's position.
- 0030 named a gap that still stands: no served-page check covers all three restricted
  classes (truth, NDA, Zenrin). The member build's disclosure check is where the widening of
  point 2 is enforced, and it must keep refusing the classes of point 4.
- Files on main that still state the old boundary (listed in the Reviewer's verdict on this
  record) are updated by their owners after it merges.
- The licence risk named in point 3 is accepted by the project lead. If a utility objects,
  the response is the project lead's, and the member build can drop flow-derived values for
  that utility without a change of method.
