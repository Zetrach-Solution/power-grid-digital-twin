"""The done-check for the gateway: what a person and an anonymous caller each meet at the one origin. Standard library only.

    python conf/gateway/check_gateway.py https://<host>[:port] [--insecure] [--require-api]

with GATEWAY_CHECK_USER and GATEWAY_CHECK_PASSWORD naming an invited account (the one-time password must already have been changed: the check
signs in the way the web application does and cannot answer a "change your password" page). `--insecure` accepts the proxy's own
certificate and is for a dry run on 127.0.0.1 only. Exits 0 when every step holds; each failed step is printed. `--require-api` adds the step that calls /api/v1/version with the token and demands 200 (the API must be running).

Steps: an anonymous call to /api is refused (and a call with a malformed credential); the admin console and the master realm are not
reachable through the origin; the invited account signs in with the authorization code and PKCE; the token carries the API's audience, the
issuer and an `audience` claim (GATEWAY_CHECK_AUDIENCE, default internal); the code cannot be redeemed without the PKCE verifier; the password grant is refused; the token passes the gateway
to /api (what the API then answers is its own business, so only a 401/403 from the gateway itself fails here).
"""
import base64
import hashlib
import html
import http.cookiejar
import json
import os
import re
import secrets
import ssl
import sys
import urllib.error
import urllib.parse
import urllib.request

CLIENT = "pgdt-web"
REALM = "pgdt"
AUDIENCE = "pgdt-api"
REDIRECT = "/oidc/callback"


def pkce_pair():
    """A fresh (verifier, S256 challenge) pair, as RFC 7636 defines them."""
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode("ascii")
    return verifier, challenge


def login_form_action(page):
    """The `action` of the realm's login form, with HTML entities undone; None if the page has no such form."""
    m = re.search(r'<form[^>]*\bid="kc-form-login"[^>]*\baction="([^"]+)"', page) or re.search(r'<form[^>]*\baction="([^"]+)"[^>]*\bid="kc-form-login"', page)
    return html.unescape(m.group(1)) if m else None


def jwt_claims(token):
    body = token.split(".")[1]
    return json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


class Client:
    def __init__(self, origin, insecure):
        ctx = ssl.create_default_context()
        if insecure:
            ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE
        self.origin = origin.rstrip("/")
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(_NoRedirect, urllib.request.HTTPCookieProcessor(self.jar), urllib.request.HTTPSHandler(context=ctx))

    def call(self, method, url, data=None, headers=None):
        """(status, headers, body); an HTTP error status is a result, not an exception."""
        if not url.startswith("http"):
            url = self.origin + url
        req = urllib.request.Request(url, data=urllib.parse.urlencode(data).encode() if data is not None else None, method=method, headers=headers or {})
        try:
            with self.opener.open(req, timeout=20) as r:
                return r.status, r.headers, r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            return e.code, e.headers, e.read().decode("utf-8", "replace")


def api_verdict(status):
    """(ok, explanation) for the signed-in call to /api/v1/version. Pure. Each wrong status says what it points at."""
    if status == 200:
        return True, "the signed-in call to /api/v1/version through the origin is answered 200"
    why = {401: "the API refused the token (issuer, audience, signature or the JWKS it reads)", 403: "the API refused this audience",
           404: "the API does not serve /v1/version under that path (is the /api prefix stripped?)",
           502: "the proxy cannot reach the API (is it running, and is GATEWAY_API_UPSTREAM right?)", 503: "the API is up but not ready"}
    return False, f"the signed-in call to /api/v1/version through the origin was not answered 200 (got {status}): {why.get(status, 'unexpected')}"


def run(origin, user, password, insecure=False, require_api=False):
    failures = []

    def expect(ok, what):
        print(("ok    " if ok else "FAIL  ") + what)
        if not ok:
            failures.append(what)

    c = Client(origin, insecure)
    s, h, _ = c.call("GET", "/api/")
    expect(s == 401 and "bearer" in (h.get("WWW-Authenticate") or "").lower(), f"an anonymous call to /api is refused with 401 and a Bearer challenge (got {s})")
    s, _, _ = c.call("GET", "/api/v1/version")
    expect(s == 401, f"an anonymous call to a path that is not one of the two public documents is refused (got {s})")
    s, _, _ = c.call("POST", "/api/v1/copy")
    expect(s == 401, f"the public documents are open to GET only: an anonymous POST to /api/v1/copy is refused (got {s})")
    s, _, _ = c.call("GET", "/api/anything/below", headers={"Authorization": "Basic Zm9vOmJhcg=="})
    expect(s == 401, f"a call to /api with a non-bearer credential is refused (got {s})")
    s, _, _ = c.call("GET", "/api")
    expect(s == 401, f"/api without the trailing slash is refused too (got {s})")
    for path in ("/auth/admin/master/console/", "/auth/realms/master/.well-known/openid-configuration", "/auth/admin/realms/pgdt/users", "/auth/metrics",
                 "/auth/realms/master/protocol/openid-connect/token", "/auth/admin/realms/master/clients",
                 "/auth/realms/pgdt/../master/protocol/openid-connect/token", "/auth/realms/pgdt/%2e%2e/master/protocol/openid-connect/token",
                 "/auth/realms/pgdt/%2E%2E/master/protocol/openid-connect/token"):
        s, _, _ = c.call("GET", path)
        expect(s == 404, f"{path} is not reachable through the origin (got {s})")
    s, _, body = c.call("GET", "/")
    expect(s == 200 and "<" in body, f"the web application is served at / (got {s})")

    verifier, challenge = pkce_pair()
    state = secrets.token_urlsafe(12)
    redirect = c.origin + REDIRECT
    auth = f"/auth/realms/{REALM}/protocol/openid-connect/auth?" + urllib.parse.urlencode({
        "client_id": CLIENT, "response_type": "code", "scope": "openid", "redirect_uri": redirect, "state": state,
        "code_challenge": challenge, "code_challenge_method": "S256"})
    s, _, page = c.call("GET", auth)
    action = login_form_action(page) if s == 200 else None
    expect(action is not None, f"the realm's login page is served through the origin (got {s})")
    if action is None:
        return failures
    s, h, _ = c.call("POST", action, data={"username": user, "password": password, "credentialId": ""})
    loc = h.get("Location") or ""
    q = urllib.parse.parse_qs(urllib.parse.urlparse(loc).query)
    expect(s == 302 and loc.startswith(redirect) and q.get("state") == [state] and "code" in q, f"the invited account signs in and is sent back with a code (got {s} {loc[:60]!r})")
    if "code" not in q:
        return failures
    token_url = f"/auth/realms/{REALM}/protocol/openid-connect/token"
    grant = {"grant_type": "authorization_code", "client_id": CLIENT, "code": q["code"][0], "redirect_uri": redirect}
    s, _, body = c.call("POST", token_url, data={**grant, "code_verifier": secrets.token_urlsafe(48)})
    expect(s == 400, f"a code cannot be redeemed with the wrong PKCE verifier (got {s})")
    # the wrong try burned the first code; ask for another
    s, h, page = c.call("GET", auth)      # the sign-in left a session, so this answers with a code at once
    if s == 200 and login_form_action(page):
        s, h, _ = c.call("POST", login_form_action(page), data={"username": user, "password": password, "credentialId": ""})
    q = urllib.parse.parse_qs(urllib.parse.urlparse(h.get("Location") or "").query)
    if "code" not in q:
        expect(False, "a second authorization request for the redemption step")
        return failures
    s, _, body = c.call("POST", token_url, data={**grant, "code": q["code"][0], "code_verifier": verifier})
    expect(s == 200, f"the code is redeemed with the right verifier (got {s})")
    if s != 200:
        return failures
    token = json.loads(body)["access_token"]
    claims = jwt_claims(token)
    aud = claims.get("aud")
    expect(AUDIENCE in ([aud] if isinstance(aud, str) else aud or []), f"the access token's audience includes {AUDIENCE} (aud={aud})")
    expect(claims.get("iss") == f"{c.origin}/auth/realms/{REALM}", f"the issuer is the origin's realm (iss={claims.get('iss')})")
    want = os.environ.get("GATEWAY_CHECK_AUDIENCE", "internal")
    expect(claims.get("audience") == want, f"the token's `audience` claim is the account's group, one value ({want}) (audience={claims.get('audience')!r})")
    s, _, _ = c.call("POST", token_url, data={"grant_type": "password", "client_id": CLIENT, "username": user, "password": password, "scope": "openid"})
    expect(s in (400, 401), f"the password grant is refused for the web client (got {s})")
    s, _, _ = c.call("GET", "/api/", headers={"Authorization": "Bearer " + token})
    expect(s not in (401, 403), f"a call to /api with the token passes the gateway (got {s}; a 502 means the API is not running, which is not this check's business)")
    if require_api:
        s, _, body = c.call("GET", "/api/v1/version", headers={"Authorization": "Bearer " + token})
        ok, why = api_verdict(s)
        expect(ok, why)
        if ok:
            try:
                json.loads(body)
            except ValueError:
                expect(False, "/api/v1/version answered 200 but not with JSON")
    return failures


def main(argv):
    args = [a for a in argv if not a.startswith("--")]
    if len(args) != 1 or not (os.environ.get("GATEWAY_CHECK_USER") and os.environ.get("GATEWAY_CHECK_PASSWORD")):
        print(__doc__)
        return 2
    failures = run(args[0], os.environ["GATEWAY_CHECK_USER"], os.environ["GATEWAY_CHECK_PASSWORD"], insecure="--insecure" in argv, require_api="--require-api" in argv)
    print(f"\n{'PASS' if not failures else 'FAIL'}: {len(failures)} failed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
