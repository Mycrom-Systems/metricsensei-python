"""The HTTP side both clients share: sign-in headers, version pinning, retries, paging and job polling.

``AdminClient`` and ``GatewayClient`` (generated from the APIs' contracts) are thin: each method names its
address and arguments and hands them to ``BaseClient._call`` here.
"""

from __future__ import annotations

import json
import random
import time
import uuid
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from typing import Any, Protocol
from urllib.parse import quote, urlsplit

from ._auth import DEFAULT_REGION, BearerAuth, KeyCredentials, credentials_from, signing_url
from .errors import ApiConnectionError, ApiError, JobFailedError, JobTimeoutError, error_for

VERSION_HEADER = "Metric-Sensei-Version"
CLIENT_HEADER = "Metric-Sensei-Client"
IDEMPOTENCY_HEADER = "Idempotency-Key"
# A job in one of these states is over.
FINISHED = ("done", "failed")
# Never wait longer than this for one retry, whatever Retry-After says.
MAX_RETRY_WAIT = 60.0
# Error codes after which the same try may work once it is signed in again: a short-lived token the API no
# longer knows (get a new one), a signed request the API saw before (sign it again).
RENEW_CODES = ("unauthorized",)
RESIGN_CODES = ("replayed_request",)


#: Hosts a plain ``http://`` address may name: a test server on this computer, which nobody else can listen in on.
_LOCAL_HOSTS = ("localhost", "127.0.0.1", "::1")


def _https_only(url: str) -> str:
    """Return ``url`` when it is an ``https://`` address (or ``http://`` on this computer), else raise ValueError:
    a plain http address would send the token and every answer unencrypted."""
    parts = urlsplit(url)
    if parts.hostname and (parts.scheme == "https" or (parts.scheme == "http" and parts.hostname in _LOCAL_HOSTS)):
        return url
    raise ValueError(f"The API address must start with https:// (got {url!r}).")


class NotGiven:
    """The default of an optional argument: "leave this out of the request".

    It is not ``None`` because ``None`` is a value some fields take (JSON ``null``, to clear something).
    """

    _instance: NotGiven | None = None

    def __new__(cls) -> NotGiven:
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __bool__(self) -> bool:
        return False

    def __repr__(self) -> str:
        return "NOT_GIVEN"


NOT_GIVEN = NotGiven()


@dataclass
class RawResponse:
    """What a transport returns: the status, the headers and the body as bytes."""

    status: int
    headers: Mapping[str, str]
    body: bytes


class Transport(Protocol):
    """Sends one HTTP request. The default uses ``requests``; tests pass a fake."""

    def __call__(
        self,
        method: str,
        url: str,
        headers: Mapping[str, str],
        params: list[tuple[str, str]],
        body: bytes | None,
        timeout: float,
    ) -> RawResponse:
        """Send the request and return the answer; raise ``ApiConnectionError`` if none came."""
        ...


class RequestsTransport:
    """The default transport: a ``requests.Session`` (pass your own to share connections or set proxies)."""

    def __init__(self, session: Any = None):
        import requests  # imported here so the package can be loaded (and tested) without it

        self._errors = requests.RequestException
        self.session = session or requests.Session()

    def __call__(
        self,
        method: str,
        url: str,
        headers: Mapping[str, str],
        params: list[tuple[str, str]],
        body: bytes | None,
        timeout: float,
    ) -> RawResponse:
        """Send one request with the session."""
        try:
            answer = self.session.request(
                method, url, headers=dict(headers), params=params, data=body, timeout=timeout, allow_redirects=False
            )
        except self._errors as exc:
            raise ApiConnectionError(str(exc)) from exc
        return RawResponse(answer.status_code, dict(answer.headers), answer.content)


class ClientCore:
    """What the blocking clients and the async ones (``metricsensei.aio``) share: their settings, the headers
    and building a request. Sending is each kind's own (``BaseClient`` here, ``AsyncBaseClient`` in ``_aio``)."""

    #: Filled in by each generated client: its API's production address and the version it was made for.
    DEFAULT_BASE_URL = ""
    API_VERSION: str | None = None
    #: True for the gateway: it takes the ``Metric-Sensei-Client`` header.
    SENDS_CLIENT = False

    def _setup(
        self,
        token: str | Callable[[], str] | None,
        client: str | None,
        base_url: str | None,
        version: str | None | NotGiven,
        max_retries: int,
        timeout: float,
        transport: Any,
        user_agent: str | None,
        sleep: Callable[[float], Any],
        key_id: str | None = None,
        secret: str | None = None,
        sign_requests: bool = False,
        region: str = DEFAULT_REGION,
        credentials: KeyCredentials | BearerAuth | None = None,
    ) -> None:
        """Keep the settings every client has (each kind's ``__init__`` documents them)."""
        self._auth: BearerAuth | KeyCredentials = credentials_from(
            token, key_id, secret, sign_requests, region, credentials
        )
        self.client = client
        self.base_url = _https_only((base_url or self.DEFAULT_BASE_URL).rstrip("/"))
        self.version = self.API_VERSION if isinstance(version, NotGiven) else version
        self.max_retries = max_retries
        self.timeout = timeout
        self._transport = transport
        self._user_agent = user_agent
        self._sleep = sleep

    @property
    def credentials(self) -> BearerAuth | KeyCredentials:
        """How this client signs in (never shows a secret or a token)."""
        return self._auth

    def _agent(self) -> str:
        """The User-Agent header: this package and its version, then yours."""
        from . import __version__

        agent = f"metricsensei-python/{__version__}"
        return f"{agent} {self._user_agent}" if self._user_agent else agent

    def _headers(self) -> dict[str, str]:
        """The headers every call carries apart from the sign-in (added for each try by ``_signed_in``): the
        pinned version, the client, who is calling."""
        headers = {"Accept": "application/json", "User-Agent": self._agent()}
        if self.version:
            headers[VERSION_HEADER] = self.version
        if self.SENDS_CLIENT and self.client:
            headers[CLIENT_HEADER] = self.client
        return headers

    def _prepare(
        self,
        method: str,
        template: str,
        path: Mapping[str, Any] | None,
        query: Mapping[str, Any] | None,
        headers: Mapping[str, Any] | None,
        body: Any,
        extra: Any,
        has_body: bool,
        takes_key: bool,
        idempotency_key: str | None,
    ) -> tuple[str, str, dict[str, str], list[tuple[str, str]], bytes | None]:
        """The request ``_call`` sends, worked out once: ``(method, url, headers, query pairs, body bytes)``.

        Kept apart from sending so the async clients (``metricsensei.aio``) build exactly the same requests.
        """
        url = self.base_url + _fill(template, path or {})
        params = _query(query or {})
        sent = self._headers()
        for name, value in (headers or {}).items():
            if not isinstance(value, NotGiven):
                sent[name] = str(value)
        data: bytes | None = None
        if has_body:
            if isinstance(body, Mapping):
                payload: Any = {k: v for k, v in body.items() if not isinstance(v, NotGiven)}
                if isinstance(extra, Mapping):
                    payload = {**extra, **payload}
            else:
                payload = None if isinstance(body, NotGiven) else body
            if payload is not None or not isinstance(body, NotGiven):
                data = json.dumps(payload).encode("utf-8")
                sent["Content-Type"] = "application/json"
        if takes_key:
            sent[IDEMPOTENCY_HEADER] = idempotency_key or str(uuid.uuid4())
        return method, url, sent, params, data

    def _status_request(self, url: str) -> tuple[str, str, dict[str, str], list[tuple[str, str]], None]:
        """The GET of an address the API gave us (a job's ``status_url``), which must be on this API's host:
        the token is never sent anywhere else."""
        if url.startswith("/"):
            url = _origin(self.base_url) + url
        if _origin(url) != _origin(self.base_url):
            raise ValueError(f"{url} is not on {_origin(self.base_url)}; refusing to send the token there.")
        return "GET", url, self._headers(), [], None

    def _signed_in(
        self,
        method: str,
        url: str,
        headers: Mapping[str, str],
        params: list[tuple[str, str]],
        data: bytes | None,
        token: str | None,
    ) -> tuple[str, dict[str, str], list[tuple[str, str]]]:
        """One try's ``(url, headers, query pairs)`` with its sign-in: ``token`` as a bearer token, or (signed
        requests) a fresh SigV4 signature, with the query written into the address exactly as it was signed."""
        if isinstance(self._auth, KeyCredentials) and self._auth.signs:
            full = signing_url(url, params)
            return full, self._auth.sign(method, full, headers, data), []
        return url, {**headers, "Authorization": f"Bearer {token}"}, params

    def _again(self, error: ApiError, token: str | None, renewed: bool) -> bool:
        """True when ``error`` says the sign-in, not the request, was the trouble and one more try signed in
        afresh can work (only once per call). A short-lived token is forgotten so the next try gets a new one."""
        if renewed or not isinstance(self._auth, KeyCredentials):
            return False
        if self._auth.signs:
            return error.code in RESIGN_CODES
        if error.code in RENEW_CODES:
            self._auth.forget(token)
            return True
        return False


class BaseClient(ClientCore):
    """What every blocking client does the same way. Use ``AdminClient`` or ``GatewayClient``, not this."""

    def __init__(
        self,
        token: str | Callable[[], str] | None = None,
        *,
        key_id: str | None = None,
        secret: str | None = None,
        sign_requests: bool = False,
        region: str = DEFAULT_REGION,
        credentials: KeyCredentials | BearerAuth | None = None,
        client: str | None = None,
        base_url: str | None = None,
        version: str | None | NotGiven = NOT_GIVEN,
        max_retries: int = 2,
        timeout: float = 30.0,
        transport: Transport | None = None,
        user_agent: str | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ):
        """
        Args:
            token: a token to send as it is: a short-lived ``msst_...`` token or an OAuth access token. Pass a
                function instead to supply a fresh one for each call. Prefer ``key_id`` and ``secret``.
            key_id, secret: an API key (``msk_u_...`` your own, ``msk_s_...`` a server key). The secret is
                swapped for a short-lived token that renews itself; it never travels with your requests.
            sign_requests: sign every request instead (Signature Version 4, service ``metricsensei``), so no
                reusable token travels at all. Needs a key made or rotated since 30 November 2026.
            region: the region in signatures' scope (leave it as ``metricsensei``).
            credentials: a ``KeyCredentials`` to share with other clients (they then share one token).
            With none of these, ``METRICSENSEI_KEY_ID`` and ``METRICSENSEI_SECRET`` (or ``METRICSENSEI_TOKEN``)
            are read from the environment.
            client: the client whose data you want (gateway only; may be left out with a key limited to one
                client).
            base_url: the API's address, if not production (for example the stage address).
            version: the API version to pin, a date that the API still serves (its ``/versions`` address
                lists them). The default is the version this SDK was generated for; ``None`` follows the
                latest.
            max_retries: how many times a call is tried again after a retryable error.
            timeout: seconds to wait for each answer.
            transport: how requests are sent (default: ``requests``).
            user_agent: added to the ``User-Agent`` header.
            sleep: how to wait between tries (tests pass a fake).
        """
        self._setup(
            token,
            client,
            base_url,
            version,
            max_retries,
            timeout,
            transport,
            user_agent,
            sleep,
            key_id,
            secret,
            sign_requests,
            region,
            credentials,
        )

    # ---- requests -------------------------------------------------------------------------------------------

    def _call(
        self,
        method: str,
        template: str,
        *,
        path: Mapping[str, Any] | None = None,
        query: Mapping[str, Any] | None = None,
        headers: Mapping[str, Any] | None = None,
        body: Any = NOT_GIVEN,
        extra: Any = NOT_GIVEN,
        has_body: bool = False,
        takes_key: bool = False,
        idempotency_key: str | None = None,
    ) -> Any:
        """Run one operation and return its answer (parsed JSON; ``None`` when there is no content).

        ``template`` is the address with ``{names}`` filled from ``path``. Arguments left as ``NOT_GIVEN``
        are left out. ``body`` is the JSON body: a dict of fields (``extra`` adds further free fields) or
        the whole body as the caller gave it. ``takes_key`` marks a create or a send: it gets an
        ``Idempotency-Key`` (``idempotency_key``, or a new one), the same for every try, so a retry is
        never done twice.
        """
        request = self._prepare(
            method, template, path, query, headers, body, extra, has_body, takes_key, idempotency_key
        )
        return self._send(*request)

    def _send(
        self, method: str, url: str, headers: Mapping[str, str], params: list[tuple[str, str]], data: bytes | None
    ) -> Any:
        """Send a request, trying again after retryable errors, and return the parsed answer.

        Tried again: an answer whose error says ``retryable``, a 429, a 502, 503 or 504, and a request
        that got no answer. The wait is the ``Retry-After`` header when there is one, else it doubles
        from half a second.
        """
        transport = self._transport
        if transport is None:
            transport = self._transport = RequestsTransport()
        attempt = 0
        renewed = False
        guarded = _guarded(method, headers)
        while True:
            token = self._token_now()
            sent_url, sent, sent_params = self._signed_in(method, url, headers, params, data, token)
            try:
                answer = transport(method, sent_url, sent, sent_params, data, self.timeout)
            except ApiConnectionError:
                if attempt >= self.max_retries or not guarded:
                    raise
                self._sleep(_backoff(attempt))
                attempt += 1
                continue
            parsed, error = _outcome(answer)
            if error is None:
                return parsed
            if self._again(error, token, renewed):
                renewed = True
                continue
            if attempt >= self.max_retries or not _should_retry(error, guarded):
                raise error
            self._sleep(_wait(error, attempt))
            attempt += 1

    def _token_now(self) -> str | None:
        """The bearer token for the next try: the fixed one, the kept short-lived one, or a new one swapped for
        the secret at ``/oauth/token`` (one thread at a time; the others then use it). None for signed requests."""
        auth = self._auth
        if isinstance(auth, BearerAuth):
            return auth.token()
        if auth.signs:
            return None
        found = auth.current()
        if found:
            return found
        with auth.lock:
            found = auth.current()
            if found:
                return found
            return auth.remember(self._exchange(auth))

    def _exchange(self, auth: KeyCredentials) -> Any:
        """Swap the secret for a short-lived token: the answer of ``POST /oauth/token`` (tried again like any
        call after no answer, a 429 or a 5xx; a refused secret raises ``AuthenticationError`` at once)."""
        method, url, headers, params, data = auth.exchange_request(self.base_url, self._agent())
        attempt = 0
        while True:
            try:
                answer = self._transport(method, url, headers, params, data, self.timeout)
            except ApiConnectionError:
                if attempt >= self.max_retries:
                    raise
                self._sleep(_backoff(attempt))
                attempt += 1
                continue
            parsed, error = _outcome(answer)
            if error is None:
                return parsed
            if attempt >= self.max_retries or not _should_retry(error):
                raise error
            self._sleep(_wait(error, attempt))
            attempt += 1

    def _get_url(self, url: str) -> Any:
        """GET an address the API gave us (a job's ``status_url``) on this API's host (``_status_request``)."""
        return self._send(*self._status_request(url))

    # ---- paging ---------------------------------------------------------------------------------------------

    def _paginate(self, fetch: Callable[..., Any], key: str | None, arguments: dict[str, Any]) -> Iterator[Any]:
        """Every item of a list, fetching page after page (``cursor`` in, ``next_cursor`` out).

        ``key`` is the answer's field that holds the items; when the contract doesn't say, it is the one
        field that is a list.
        """
        arguments = dict(arguments)
        while True:
            page = fetch(**arguments) or {}
            yield from page.get(key or _list_field(page), [])
            cursor = page.get("next_cursor")
            if not cursor or page.get("has_more") is False:
                return
            arguments["cursor"] = cursor

    # ---- jobs -----------------------------------------------------------------------------------------------

    def wait_for_job(
        self,
        answer: Mapping[str, Any],
        *,
        timeout: float = 600.0,
        poll_interval: float = 2.0,
        raise_on_failure: bool = True,
    ) -> dict[str, Any]:
        """Wait for background work to finish and return its job object.

        Operations that start work which carries on after the answer (a report run, an import, a site
        audit) answer ``{"job": {"id", "status", "status_url", "result_url"}}``. Pass that answer (or the
        job itself). ``status_url`` is read every ``poll_interval`` seconds until the status is ``done``
        or ``failed``.

        Raises ``JobFailedError`` on ``failed`` (unless ``raise_on_failure`` is false) and
        ``JobTimeoutError`` after ``timeout`` seconds. Read the result with ``job_result``.
        """
        job = _job_of(answer)
        waited = 0.0
        while job.get("status") not in FINISHED:
            if waited >= timeout:
                raise JobTimeoutError(job)
            self._sleep(poll_interval)
            waited += poll_interval
            job = _job_update(job, self._get_url(job["status_url"]))
        if job.get("status") == "failed" and raise_on_failure:
            raise JobFailedError(job)
        return job

    def job_result(self, job: Mapping[str, Any]) -> Any:
        """The result of finished background work: what its ``result_url`` answers."""
        job = job.get("job") or job
        return self._get_url(job["result_url"])


def _fill(template: str, values: Mapping[str, Any]) -> str:
    """An address with each ``{name}`` replaced by its value, escaped as one URL segment."""
    out = template
    for name, value in values.items():
        text = str(value)
        if not text:
            raise ValueError(f"{name} must not be empty.")
        out = out.replace("{" + name + "}", quote(text, safe=""))
    return out


def _query(values: Mapping[str, Any]) -> list[tuple[str, str]]:
    """Query arguments as text pairs: left-out ones dropped, true/false in lower case, a list comma-joined,
    a dict spread as further arguments."""
    out: list[tuple[str, str]] = []
    for name, value in values.items():
        if isinstance(value, NotGiven) or value is None:
            continue
        if isinstance(value, Mapping):
            out.extend(_query(value))
        elif isinstance(value, bool):
            out.append((name, "true" if value else "false"))
        elif isinstance(value, (list, tuple)):
            out.append((name, ",".join(str(v) for v in value)))
        else:
            out.append((name, str(value)))
    return out


def _parse(body: bytes, headers: Mapping[str, str]) -> Any:
    """An answer's body: parsed JSON, ``None`` when empty, the text itself when it isn't JSON."""
    if not body:
        return None
    text = body.decode("utf-8", errors="replace")
    try:
        return json.loads(text)
    except ValueError:
        return text


def _outcome(answer: RawResponse) -> tuple[Any, ApiError | None]:
    """An answer as ``(parsed body, None)`` when it succeeded, else ``(parsed body, the error to raise)``."""
    lowered = {str(k).lower(): str(v) for k, v in answer.headers.items()}
    parsed = _parse(answer.body, lowered)
    if 200 <= answer.status < 300:
        return parsed, None
    return parsed, error_for(answer.status, parsed, lowered)


def _job_of(answer: Mapping[str, Any]) -> dict[str, Any]:
    """The job object of an answer that started background work (or of the job itself)."""
    job = dict(answer.get("job") or answer)
    if "status_url" not in job:
        raise ValueError("This answer has no job (no status_url).")
    return job


def _job_update(job: dict[str, Any], latest: Any) -> dict[str, Any]:
    """``job`` with what its status address answered merged in. An answer without a job means no work is
    running any more: nothing left to wait for, so the job counts as done."""
    found = latest.get("job") if isinstance(latest, dict) else None
    if not isinstance(found, dict):
        return {**job, "status": "done"}
    return {**job, **found}


def _should_retry(error: ApiError, guarded: bool = True) -> bool:
    """True for an error that sending the same call again may get past. An unguarded call (``_guarded``: a
    PATCH with no Idempotency-Key) is tried again only after a 429, which says nothing was done."""
    if not guarded:
        return error.status == 429
    return error.retryable or error.status in (429, 502, 503, 504)


def _guarded(method: str, headers: Mapping[str, str]) -> bool:
    """Whether sending this request twice is safe: anything but a PATCH, or a PATCH carrying an Idempotency-Key.
    A PATCH may add to what is there, so without a key one that may have run is never sent again."""
    return method.upper() != "PATCH" or any(name.lower() == "idempotency-key" for name in headers)


def _backoff(attempt: int) -> float:
    """Seconds before try number ``attempt + 2``: 0.5, 1, 2 ... with a little spread so callers don't
    all come back at once."""
    return min(MAX_RETRY_WAIT, 0.5 * (2.0**attempt)) * (1 + random.random() / 4)  # noqa: S311 - not for security


def _wait(error: ApiError, attempt: int) -> float:
    """How long to wait before trying again: what ``Retry-After`` says (in seconds), else the back-off."""
    try:
        asked = float(error.headers.get("retry-after", ""))
    except ValueError:
        return _backoff(attempt)
    return max(0.0, min(asked, MAX_RETRY_WAIT))


def _origin(url: str) -> str:
    """``https://host`` of an address."""
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}"


def _list_field(page: Mapping[str, Any]) -> str:
    """The one field of a page that is a list."""
    lists = [name for name, value in page.items() if isinstance(value, list)]
    if len(lists) != 1:
        raise ValueError(f"Can't tell which field holds the items (lists: {lists}); page through it yourself.")
    return lists[0]
