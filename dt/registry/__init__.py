"""Run provenance: what went in, what was derived, what came out.

`lab_data.estimation_run` already existed as a registry, but what it stored under
`params` was a sentence someone wrote by hand — it claimed LF_real was 0.406 while
the pipeline was computing 0.4058, and it did not mention PLOAD_SCALE at all. A
registry that records intentions instead of facts is worse than none, because it
looks like evidence.
"""

from dt.registry import derived, fingerprint, reproduce

__all__ = ["derived", "fingerprint", "reproduce"]
