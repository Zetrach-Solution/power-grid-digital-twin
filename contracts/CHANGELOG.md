# Contract changelog

Every entry is a promise to whoever consumes these artifacts. Rules in
`COMPATIBILITY.md`.

## 1.0.0 — 2026-08-01

First stated contract. Until now the shape of a delivered value existed only as
whatever the map builder happened to emit, which meant it could change without
anyone noticing — including us.

- `publish.yaml`: one delivered value
- **`evidence_class` is required and has no default.** Measured, estimated and
  simulated are different kinds of claim; a consumer that cannot tell them apart
  will use a projection as if it were a reconstruction.
- `tier` carries how far validation actually reaches for that station
- `confidence` may be absent. Absent is honest — most areas have no interval yet.
  Reporting zero uncertainty because none was computed would be worse than silence.
