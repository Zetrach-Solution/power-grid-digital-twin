# 0030. The grid product's release pages are open, read-only, to the IIS internal network

- Date: 2026-10-20
- Decided by: project lead
- Status: accepted
- Amends: 0019 point 1, the sentence "Derived substation-level estimates stay inside the
  lab, by institution policy". The lab's boundary for the grid product's release pages now
  includes the internal network of the Institute of Industrial Science (IIS), under the
  scope below. Nothing else in 0019 changes.

## Context

On 2026-10-20, in the Lead session, the project lead asked for a fixed home address that
the professors can open from the university network, and that shows each new release
without anything being sent to them. Until then the grid product (port 8765) was reachable
only from devices on the project lead's tailnet.

The lead assistant set out three routes, in this order:
1. invite the professors to the tailnet, which adds no exposure;
2. open a home-page-only view to the campus network;
3. open the full release pages to the campus network.

The reviewer's security review named the boundary that the third route crosses. The release
pages include per-substation hourly estimates. Three things bound where those may go: this
record's predecessor 0019, the utilities' terms on third-party display (D52), and the NDA
on outputs derived from licensed data.

The project lead chose to open the release pages directly to the IIS internal network, with
no password. Their reasons: the professors are all inside that network, and the network
belongs to the institute.

## Decision

1. **What is open.** The grid product's release pages are open: the same allowlisted pages
   that port 8765 serves, which are the release builds deployed there. They include the
   per-substation hourly estimate files (`/hourly_fy2024/`) and the hourly frame files
   (`/frames_fy2024/`) that the map and the panel read, so substation-level estimates are
   among what is opened.
   - The development preview (port 8767) is not opened.
   - The data console (port 8766) is not opened.
   - No raw data, database or file outside the serve allowlist is opened.
2. **To whom.** Only the IIS internal network, enforced by a Windows firewall rule whose
   remote scope is the IIS address range that the project lead confirms. Until the range is
   confirmed, the scope is the host's own campus subnet.
   - The listener binds to the host's campus address only, never to all interfaces. Today
     the server's bind guard refuses any address outside the tailnet range, so opening this
     listener means widening that guard for it alone, by a reviewed change.
3. **How.** Read-only, with no authentication.
   - The serve allowlist applies as it does on 8765. The hardening that does not depend on a
     password is required before the listener opens. Socket timeouts, a connection cap and
     an exclusive bind are new work: the server has none of them today. The server already
     logs requests, and those logs must stay free of secrets.
   - Closing it takes two steps, in this order: disable the rule, then stop the listener,
     because disabling a rule does not reliably drop connections already open.
4. **Unchanged.** The restricted zone of 0019 stays as it is: validation truth, the NDA
   smart-meter data and the licensed Zenrin data never reach a served page. The machine
   checks today are partial:
   - the served-page scan on 8765 looks for smart-meter identifiers;
   - C17 keeps validation truth out of the estimating side;
   - C12 and C13 check the smart-meter data in the database, not on pages;
   - no machine check covers the Zenrin data.
   A served-page check for all three is a gap that this record names; it is not claimed here.
   - Nothing here makes any page public or publishes a figure.
   - The internal-preview banner stays on every page.

## Consequences

- The pages' "internal preview" now means the IIS network, not only the lab's devices. Any
  wider audience, such as the whole university, sponsors or the public, needs a new record.
- The NDA and D52 questions for this audience are the project lead's, and they have
  answered them for the IIS network. They remain open for any audience beyond it.
- The host steps (firewall rule, listener, test and undo) go to the project lead's card,
  because a host change is theirs. The agents design and review the steps, and never apply
  them.
