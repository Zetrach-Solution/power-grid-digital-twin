"""Which audience a request is for, from the verified token (decision 0033; Control Plane's gateway, PGDT_state/control_plane/gateway_client_for_web.md).

The audience is set per user through a Keycloak group and arrives as one claim, `audience`, holding one string: internal, authenticated or partner.
The access token's `aud` includes `pgdt-api`. It is not set per client. Any other value, a missing claim, a list, or a token not meant for this API
resolves nobody, and the middleware answers 401.

This module only reads claims that something else has verified (issuer, signature, expiry). It never reads a header on its own.
"""

from collections.abc import Callable

from starlette.types import Scope

API_AUDIENCE = "pgdt-api"
CLAIM = "audience"
CLAIM_VALUES = ("internal", "authenticated", "partner")


def audience_from_claims(claims: object) -> str | None:
    """The audience name of a verified token's claims, or None. `aud` may be a string or a list; it must name this API."""
    if not isinstance(claims, dict):
        return None
    aud = claims.get("aud")
    names = [aud] if isinstance(aud, str) else (aud if isinstance(aud, list) else [])
    if API_AUDIENCE not in names:
        return None
    value = claims.get(CLAIM)
    return value if isinstance(value, str) and value in CLAIM_VALUES else None


def resolver_from_verified_claims(
    get_claims: Callable[[Scope], object],
) -> Callable[[Scope], str | None]:
    """An `resolve(scope)` for the middleware from a callable that returns a request's verified claims (or None / raises when it cannot verify)."""

    def resolve(scope: Scope) -> str | None:
        return audience_from_claims(get_claims(scope))

    return resolve
