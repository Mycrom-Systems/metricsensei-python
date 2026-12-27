"""The HTTP side of the async clients (``metricsensei.aio``): sending, retries, paging and job polling with ``await``.

Requests are built exactly as the blocking clients build them (``ClientCore._prepare`` in ``_base``), so both
kinds send the same headers, bodies, idempotency keys and versions; only waiting differs. The default transport
uses ``httpx`` (``pip install httpx``); tests pass a fake.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from typing import Any, Protocol

from ._auth import DEFAULT_REGION, BearerAuth, KeyCredentials
from ._base import (
    FINISHED,
    NOT_GIVEN,
    ClientCore,
    NotGiven,
    RawResponse,
    _backoff,
    _guarded,
    _job_of,
    _job_update,
    _list_field,
    _outcome,
    _should_retry,
    _wait,
)
from .errors import ApiConnectionError, JobFailedError, JobTimeoutError


class AsyncTransport(Protocol):
    """Sends one HTTP request without blocking. The default uses ``httpx``; tests pass a fake."""

    async def __call__(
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


class HttpxTransport:
    """The default async transport: an ``httpx.AsyncClient`` (pass your own to share connections or set
    proxies). Close it with ``await transport.aclose()``, or use the client as ``async with``."""

    def __init__(self, client: Any = None):
        try:
            import httpx  # imported here: only the async clients need it
        except ImportError as exc:  # pragma: no cover - depends on what is installed
            raise ImportError(
                'The async clients need httpx: pip install httpx (or pass transport=).'
            ) from exc
        self._errors = httpx.HTTPError
        self.client = client or httpx.AsyncClient(follow_redirects=False)

    async def __call__(
        self,
        method: str,
        url: str,
        headers: Mapping[str, str],
        params: list[tuple[str, str]],
        body: bytes | None,
        timeout: float,
    ) -> RawResponse:
        """Send one request with the client."""
        # httpx types its query pairs' values more widely. Given any list, even an empty one, it replaces the
        # address's own query (a signed request's, a job's status address), so none is given as None.
        query: list[tuple[str, Any]] = list(params)
        try:
            answer = await self.client.request(
                method, url, headers=dict(headers), params=query or None, content=body, timeout=timeout
            )
        except self._errors as exc:
            raise ApiConnectionError(str(exc)) from exc
        return RawResponse(answer.status_code, dict(answer.headers), answer.content)

    async def aclose(self) -> None:
        """Close the connections."""
        await self.client.aclose()


class AsyncBaseClient(ClientCore):
    """What every async client does the same way. Use ``AsyncAdminClient`` or ``AsyncGatewayClient``."""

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
        transport: AsyncTransport | None = None,
        user_agent: str | None = None,
        sleep: Callable[[float], Awaitable[Any]] = asyncio.sleep,
    ):
        """
        Args:
            token, key_id, secret, sign_requests, region, credentials: how to sign in, as on
                ``metricsensei.AdminClient`` (a key ID and secret is the usual way).
            client: the client whose data you want (gateway only; may be left out with a key limited to one
                client).
            base_url: the API's address, if not production (for example the stage address).
            version: the API version to pin, a date that the API still serves (its ``/versions`` address
                lists them). The default is the version this SDK was generated for; ``None`` follows the
                latest.
            max_retries: how many times a call is tried again after a retryable error.
            timeout: seconds to wait for each answer.
            transport: how requests are sent (default: ``httpx``).
            user_agent: added to the ``User-Agent`` header.
            sleep: how to wait between tries (default ``asyncio.sleep``; tests pass a fake).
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
        # True when this client made its own transport, so ``aclose`` closes it (never one passed in).
        self._owns_transport = transport is None

    async def __aenter__(self) -> AsyncBaseClient:
        """``async with AsyncAdminClient(...) as admin:`` closes the connections at the end."""
        return self

    async def __aexit__(self, *exc: object) -> None:
        """Close the connections this client opened."""
        await self.aclose()

    async def aclose(self) -> None:
        """Close the connections this client opened (a transport you passed in is left open)."""
        if self._owns_transport and self._transport is not None and hasattr(self._transport, "aclose"):
            await self._transport.aclose()
            self._transport = None

    # ---- requests -------------------------------------------------------------------------------------------

    async def _call(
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
        """Run one operation and return its answer; the same arguments as ``BaseClient._call``."""
        request = self._prepare(
            method, template, path, query, headers, body, extra, has_body, takes_key, idempotency_key
        )
        return await self._send(*request)

    async def _send(
        self, method: str, url: str, headers: Mapping[str, str], params: list[tuple[str, str]], data: bytes | None
    ) -> Any:
        """Send a request, trying again after retryable errors, and return the parsed answer (the same rules
        as ``BaseClient._send``: ``retryable``, 429, 502, 503, 504 and no answer; ``Retry-After`` honoured)."""
        transport = self._transport
        if transport is None:
            transport = self._transport = HttpxTransport()
        attempt = 0
        renewed = False
        guarded = _guarded(method, headers)
        while True:
            token = await self._token_now()
            sent_url, sent, sent_params = self._signed_in(method, url, headers, params, data, token)
            try:
                answer = await transport(method, sent_url, sent, sent_params, data, self.timeout)
            except ApiConnectionError:
                if attempt >= self.max_retries or not guarded:
                    raise
                await self._sleep(_backoff(attempt))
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
            await self._sleep(_wait(error, attempt))
            attempt += 1

    async def _token_now(self) -> str | None:
        """The bearer token for the next try (see ``BaseClient._token_now``); one task renews at a time."""
        auth = self._auth
        if isinstance(auth, BearerAuth):
            return auth.token()
        if auth.signs:
            return None
        found = auth.current()
        if found:
            return found
        async with auth.async_lock:
            found = auth.current()
            if found:
                return found
            return auth.remember(await self._exchange(auth))

    async def _exchange(self, auth: KeyCredentials) -> Any:
        """Swap the secret for a short-lived token (see ``BaseClient._exchange``)."""
        method, url, headers, params, data = auth.exchange_request(self.base_url, self._agent())
        attempt = 0
        while True:
            try:
                answer = await self._transport(method, url, headers, params, data, self.timeout)
            except ApiConnectionError:
                if attempt >= self.max_retries:
                    raise
                await self._sleep(_backoff(attempt))
                attempt += 1
                continue
            parsed, error = _outcome(answer)
            if error is None:
                return parsed
            if attempt >= self.max_retries or not _should_retry(error):
                raise error
            await self._sleep(_wait(error, attempt))
            attempt += 1

    async def _get_url(self, url: str) -> Any:
        """GET an address the API gave us (a job's ``status_url``) on this API's host (``_status_request``)."""
        return await self._send(*self._status_request(url))

    # ---- paging ---------------------------------------------------------------------------------------------

    async def _paginate(
        self, fetch: Callable[..., Awaitable[Any]], key: str | None, arguments: dict[str, Any]
    ) -> AsyncIterator[Any]:
        """Every item of a list, fetching page after page (``async for item in client.iter_...()``)."""
        arguments = dict(arguments)
        while True:
            page = await fetch(**arguments) or {}
            for item in page.get(key or _list_field(page), []):
                yield item
            cursor = page.get("next_cursor")
            if not cursor or page.get("has_more") is False:
                return
            arguments["cursor"] = cursor

    # ---- jobs -----------------------------------------------------------------------------------------------

    async def wait_for_job(
        self,
        answer: Mapping[str, Any],
        *,
        timeout: float = 600.0,
        poll_interval: float = 2.0,
        raise_on_failure: bool = True,
    ) -> dict[str, Any]:
        """Wait for background work to finish and return its job object (see ``BaseClient.wait_for_job``).

        Raises ``JobFailedError`` on ``failed`` (unless ``raise_on_failure`` is false) and
        ``JobTimeoutError`` after ``timeout`` seconds.
        """
        job = _job_of(answer)
        waited = 0.0
        while job.get("status") not in FINISHED:
            if waited >= timeout:
                raise JobTimeoutError(job)
            await self._sleep(poll_interval)
            waited += poll_interval
            job = _job_update(job, await self._get_url(job["status_url"]))
        if job.get("status") == "failed" and raise_on_failure:
            raise JobFailedError(job)
        return job

    async def job_result(self, job: Mapping[str, Any]) -> Any:
        """The result of finished background work: what its ``result_url`` answers."""
        job = job.get("job") or job
        return await self._get_url(job["result_url"])
