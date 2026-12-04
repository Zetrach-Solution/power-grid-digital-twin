"""What a member is never shown: the pure part of the disclosure layer (decision 0033, design note section 14; widened by decision 0038).

No IO. The middleware calls `for_audience` on every JSON body, so a route cannot forget to: an endpoint returns the full record and this module
removes what the audience may not see, at every depth. The rules, written once:

- A signed-in member sees what decision 0038 point 2 names: the flag reason and the full reasons, the basis marker, the validation tier, the load side of
  headroom, and the reason a station is outside the counted set. Nothing here applies to an unauthenticated page (decision 0030).
- A member response never carries the engine layer (z1, z1s, z2: the engine's label, not the basis marker), the series basis (0038 does not name it), a run id,
  an estimate version, a build id, a main sha, the tier-notes hash, or the provenance block. The run-id and version rulings of 2026-10-23 stand.
- Truth values, the answer-key mapping, NDA smart-meter output and Zenrin output are not in any table the API reads (decision 0038 point 4): the schemas
  they live in carry no grant to the API roles (db/pub/grants.yml; migrate_pub_003 asserts the grant list).
"""

import json
from collections.abc import Set as AbstractSet
from typing import Any

MEMBER = "member"
INTERNAL = "internal"
AUDIENCES = (MEMBER, INTERNAL)

# The OpenAPI document's declaration of the tables a route's internal view reads beyond the member's (dt/api/app.py, `api.route`). The document is
# served on an open path, so always in the member view: a member is not told what schema pub_internal holds.
READS_INTERNAL_KEY = "x-reads-internal"

# Keys removed from a member response, wherever they appear.
MEMBER_HIDDEN = frozenset(
    {
        READS_INTERNAL_KEY,
        "seriesBasis",
        "layer",
        "mainSha",
        "tierNotesSha256",
        "runId",
        "estimateVersion",
        "buildId",
        "_provenance",
    }
)

# The one body a member gets for a headroom request whose kind is not one of the two the API knows. Fixed bytes: it does not depend on the station, the key or the run.
FIXED_404 = json.dumps({"code": "not-found", "message": "not found"}, separators=(",", ":")).encode(
    "utf-8"
)


def for_audience(body: Any, audience: str | None) -> Any:
    """The body as `audience` may see it. Internal gets it unchanged; anything that is not a known audience gets the member view (fail closed)."""
    if audience == INTERNAL:
        return body
    return _member(body)


def _member(node: Any) -> Any:
    if isinstance(node, dict):
        return {key: _member(value) for key, value in node.items() if key not in MEMBER_HIDDEN}
    if isinstance(node, list):
        return [_member(item) for item in node]
    return node


def hidden_paths(body: Any, hidden: AbstractSet[str] = MEMBER_HIDDEN) -> list[str]:
    """Every path at which a hidden key still appears: empty for a clean member body. The test helper, and a startup self-check."""
    found: list[str] = []

    def walk(node: Any, path: str) -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                if key in hidden:
                    found.append(f"{path}/{key}")
                walk(value, f"{path}/{key}")
        elif isinstance(node, list):
            for i, item in enumerate(node):
                walk(item, f"{path}/{i}")

    walk(body, "")
    return found
