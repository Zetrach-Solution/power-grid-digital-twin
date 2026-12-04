# Compatibility rules for the published contract

Once someone writes code against these artifacts, a field rename is a breaking
change no matter how obviously wrong the old name was. This file states what may
change without warning, what needs a version, and what must never happen.

## Versioning

The contract carries its own semantic version, **independent of the method
version**. Engine v6.5 becoming v6.6 changes the numbers; it does not change their
shape, and consumers should not have to react to it. Conversely a contract change
can happen with no change to the method at all.

Both versions appear in every delivery. Confusing them is the most likely source of
a false alarm on either side.

## Allowed without a major version

- adding a field
- adding an enum value where consumers are told to tolerate unknown values
- loosening a constraint (a field becoming optional)
- documentation and examples

## Requires a major version

- removing or renaming a field
- changing a type or a unit
- tightening a constraint (optional becoming required)
- changing the meaning of a value while keeping its name — the worst kind, because
  nothing downstream fails; it just becomes quietly wrong

## Never

- reusing a retired field name for a different meaning
- changing units without changing the field name
- publishing a value whose `evidence_class` is absent or wrong

## Support window

The previous major version stays available for one release cycle after a new one
appears (N-1). Announce in `CHANGELOG.md` before, not after.

## Units and identifiers

Power in MW, energy in MWh, timestamps in ISO 8601 with an offset. Station identity
is the normalised key documented in `docs/DATA_CONTRACT.md`; note that
normalisation deliberately loses information and that 22 keys nationally collide
across 45 stations. Anyone joining on it needs to know that.
