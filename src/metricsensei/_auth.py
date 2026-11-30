"""Signing in: a fixed token, or a key ID and secret (short-lived tokens that renew themselves, or signed requests).

Three ways to sign in, all handled here so the clients only ask "what headers does this try carry?":

* **A token** (``token="msst_..."`` or a function returning one): sent as ``Authorization: Bearer ...``.
* **A key ID and secret, short-lived tokens** (the default for keys): the secret is swapped at
  ``POST /oauth/token`` (OAuth 2.0 client credentials) for a token that lasts 15 to 60 minutes. The token is
  kept in memory, renewed about a minute before it runs out, and renewed once more if the API says it is no
  longer valid (code ``unauthorized``). The secret itself only ever goes to ``/oauth/token``.
* **A key ID and secret, signed requests** (``sign_requests=True``): every try of every request is signed with
  Signature Version 4 (service ``metricsensei``), so no reusable token travels at all. A changing request's
  signature works once, so a retry is always signed again.

One ``KeyCredentials`` can be shared by several clients (``MetricSensei`` does): they then share one token,
because a token works on both APIs.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import os
import threading
import time
from collections.abc import Callable, Mapping
from typing import Any
from urllib.parse import quote, quote_plus, urlsplit

#: The SigV4 service name both APIs check.
SIGNING_SERVICE = "metricsensei"
#: The region in a signature's scope: always ``metricsensei``, the only one the APIs accept.
DEFAULT_REGION = "metricsensei"
#: Renew a short-lived token this many seconds before it runs out.
RENEW_BEFORE = 60.0
#: Environment variables read when nothing else is given.
ENV_KEY_ID = "METRICSENSEI_KEY_ID"
ENV_SECRET = "METRICSENSEI_SECRET"
ENV_TOKEN = "METRICSENSEI_TOKEN"
#: Headers signed beside ``host``, ``x-amz-date`` and ``x-amz-content-sha256`` when a request carries them,
#: so nobody on the way can change which client, version or idempotency key a signed request names.
_SIGNED_EXTRA = ("content-type", "idempotency-key", "metric-sensei-client", "metric-sensei-version")


class BearerAuth:
    """A fixed token, or a function that returns a fresh one for each request."""

    signs = False
    exchanges = False

    def __init__(self, token: str | Callable[[], str]):
        if not token:
            raise ValueError("A token is required.")
        self._token = token

    def token(self) -> str:
        """The token to send now."""
        return self._token() if callable(self._token) else self._token


class KeyCredentials:
    """A key ID and its secret, with the short-lived token they were last swapped for.

    Args:
        key_id: the key's public ID (``msk_u_...`` user key, ``msk_s_...`` server key).
        secret: the secret shown once when the key was made or rotated.
        sign_requests: sign every request (Signature Version 4) instead of using short-lived tokens. A key
            made before signing existed must be rotated once first.
        region: the region in signatures' scope (leave it as ``metricsensei``).
        renew_before: renew a token this many seconds before it runs out.
        clock: the time now in seconds (tests pass a fake).
    """

    exchanges = True

    def __init__(
        self,
        key_id: str,
        secret: str,
        *,
        sign_requests: bool = False,
        region: str = DEFAULT_REGION,
        renew_before: float = RENEW_BEFORE,
        clock: Callable[[], float] = time.time,
    ):
        if not key_id or not secret:
            raise ValueError("Both a key ID and its secret are required.")
        self.key_id = key_id
        self._secret = secret
        self.signs = bool(sign_requests)
        self.exchanges = not self.signs
        self.region = region
        self.renew_before = renew_before
        self.clock = clock
        self._token: str | None = None
        self._until = 0.0
        self.lock = threading.Lock()
        self._async_lock: asyncio.Lock | None = None

    def __repr__(self) -> str:
        """Never shows the secret or the token."""
        return f"KeyCredentials(key_id={self.key_id!r}, sign_requests={self.signs})"

    @property
    def async_lock(self) -> asyncio.Lock:
        """The lock async clients hold while renewing (made on first use)."""
        if self._async_lock is None:
            self._async_lock = asyncio.Lock()
        return self._async_lock

    # ---- short-lived tokens ---------------------------------------------------------------------------------

    def current(self) -> str | None:
        """The kept token while it has more than ``renew_before`` seconds left, else None (time to renew)."""
        if self._token and self.clock() < self._until - self.renew_before:
            return self._token
        return None

    def forget(self, token: str | None = None) -> None:
        """Drop the kept token (only if it is still ``token``, so a token another thread just got is kept)."""
        if token is None or token == self._token:
            self._token = None
            self._until = 0.0

    def exchange_request(
        self, base_url: str, user_agent: str
    ) -> tuple[str, str, dict[str, str], list[tuple[str, str]], bytes]:
        """The ``POST /oauth/token`` request that swaps the secret for a token, on ``base_url``'s host.

        The key ID and secret go by HTTP Basic, each form-encoded first (RFC 6749 2.3.1)."""
        parts = urlsplit(base_url)
        basic = f"{quote_plus(self.key_id)}:{quote_plus(self._secret)}".encode()
        headers = {
            "Authorization": "Basic " + base64.b64encode(basic).decode("ascii"),
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json",
            "User-Agent": user_agent,
        }
        return "POST", f"{parts.scheme}://{parts.netloc}/oauth/token", headers, [], b"grant_type=client_credentials"

    def remember(self, answer: Any) -> str:
        """Keep the token from an exchange's answer and return it (ValueError for an answer without one)."""
        token = answer.get("access_token") if isinstance(answer, Mapping) else None
        if not isinstance(token, str) or not token:
            raise ValueError("The token answer has no access_token.")
        try:
            lasts = float(answer.get("expires_in") or 0)
        except (TypeError, ValueError):
            lasts = 0.0
        # A missing lifetime is read as the shortest the APIs give (15 minutes).
        self._token = token
        self._until = self.clock() + (lasts if lasts > 0 else 900.0)
        return token

    # ---- signed requests ------------------------------------------------------------------------------------

    def sign(
        self, method: str, url: str, headers: Mapping[str, str], body: bytes | None, now: float | None = None
    ) -> dict[str, str]:
        """``headers`` plus the SigV4 headers for this one try (``url`` holds the whole query string)."""
        return sigv4_headers(
            method, url, headers, body, self.key_id, self._secret, self.region, self.clock() if now is None else now
        )


def credentials_from(
    token: str | Callable[[], str] | None,
    key_id: str | None,
    secret: str | None,
    sign_requests: bool,
    region: str,
    credentials: KeyCredentials | BearerAuth | None,
) -> BearerAuth | KeyCredentials:
    """The sign-in a client was given: ``credentials``, else a key ID and secret, else a token, else the
    environment (``METRICSENSEI_KEY_ID`` + ``METRICSENSEI_SECRET``, or ``METRICSENSEI_TOKEN``)."""
    if credentials is not None:
        return credentials
    if key_id or secret:
        return KeyCredentials(key_id or "", secret or "", sign_requests=sign_requests, region=region)
    if token:
        return BearerAuth(token)
    if os.environ.get(ENV_KEY_ID) and os.environ.get(ENV_SECRET):
        return KeyCredentials(
            os.environ[ENV_KEY_ID], os.environ[ENV_SECRET], sign_requests=sign_requests, region=region
        )
    if os.environ.get(ENV_TOKEN):
        return BearerAuth(os.environ[ENV_TOKEN])
    raise ValueError("Sign in with key_id and secret (or a token): none was given.")


# ---- Signature Version 4 ------------------------------------------------------------------------------------


def _uri_encode(value: str) -> str:
    """RFC 3986 encoding as SigV4 wants it: everything but ``A-Z a-z 0-9 - _ . ~`` as ``%XX``."""
    return quote(value, safe="-_.~")


def canonical_query(query: str) -> str:
    """A query string in SigV4's canonical form: each name and value decoded, then encoded again, sorted."""
    from urllib.parse import unquote

    pairs = []
    for item in query.split("&") if query else []:
        if not item:
            continue
        name, _, value = item.partition("=")
        pairs.append((_uri_encode(unquote(name.replace("+", " "))), _uri_encode(unquote(value.replace("+", " ")))))
    return "&".join(f"{name}={value}" for name, value in sorted(pairs))


def sigv4_headers(
    method: str,
    url: str,
    headers: Mapping[str, str],
    body: bytes | None,
    key_id: str,
    secret: str,
    region: str,
    now: float,
) -> dict[str, str]:
    """``headers`` plus ``X-Amz-Date``, ``X-Amz-Content-Sha256`` and the SigV4 ``Authorization`` header.

    The canonical request follows AWS's rules for services other than S3: the path is encoded once more (the
    APIs accept it encoded once or twice, so curl and Postman both work), the query is decoded, re-encoded and
    sorted, and the payload hash is the real body's SHA-256 (never ``UNSIGNED-PAYLOAD``, which is refused)."""
    parts = urlsplit(url)
    amz_date = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime(now))
    day = amz_date[:8]
    payload = hashlib.sha256(body or b"").hexdigest()
    host = parts.hostname or ""
    if (
        parts.port
        and not (parts.scheme == "https" and parts.port == 443)
        and not (parts.scheme == "http" and parts.port == 80)
    ):
        host = f"{host}:{parts.port}"
    out = {k: v for k, v in headers.items() if k.lower() not in ("authorization", "x-amz-date", "x-amz-content-sha256")}
    out["X-Amz-Date"] = amz_date
    out["X-Amz-Content-Sha256"] = payload
    signed: dict[str, str] = {"host": host, "x-amz-date": amz_date, "x-amz-content-sha256": payload}
    for name, value in out.items():
        if name.lower() in _SIGNED_EXTRA:
            signed[name.lower()] = " ".join(str(value).split())
    names = sorted(signed)
    canonical = "\n".join(
        [
            method.upper(),
            quote(parts.path or "/", safe="/~"),
            canonical_query(parts.query),
            "".join(f"{name}:{signed[name]}\n" for name in names),
            ";".join(names),
            payload,
        ]
    )
    scope = f"{day}/{region}/{SIGNING_SERVICE}/aws4_request"
    to_sign = "\n".join(["AWS4-HMAC-SHA256", amz_date, scope, hashlib.sha256(canonical.encode()).hexdigest()])
    key = ("AWS4" + secret).encode()
    for part in (day, region, SIGNING_SERVICE, "aws4_request"):
        key = hmac.new(key, part.encode(), hashlib.sha256).digest()
    signature = hmac.new(key, to_sign.encode(), hashlib.sha256).hexdigest()
    out["Authorization"] = (
        f"AWS4-HMAC-SHA256 Credential={key_id}/{scope}, SignedHeaders={';'.join(names)}, Signature={signature}"
    )
    return out


def signing_url(url: str, params: list[tuple[str, str]]) -> str:
    """``url`` with ``params`` written into it, encoded exactly as the signature reads them, so what is sent
    is byte for byte what was signed (a transport encoding the query its own way could differ)."""
    if not params:
        return url
    query = "&".join(f"{_uri_encode(str(k))}={_uri_encode(str(v))}" for k, v in params)
    return url + ("&" if "?" in url else "?") + query
