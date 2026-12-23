"""Metric Sensei for Python, async: the same two APIs with ``await`` (needs ``httpx``: ``pip install httpx``).

    import asyncio
    from metricsensei.aio import AsyncMetricSensei

    async def main():
        async with AsyncMetricSensei("msst_...", client="acme") as ms:
            print(await ms.admin.get_my_access())
            async for client in ms.admin.iter_clients():
                print(client["client"])
            print(await ms.gateway.list_connections())

    asyncio.run(main())

Every method of ``AdminClient`` and ``GatewayClient`` is here with the same name and arguments; each one is
awaited, and each ``iter_...`` is walked with ``async for``. Errors, retries, idempotency keys, versions and
jobs work as in the blocking clients. This module is loaded only when imported, so the blocking clients never
need ``httpx``.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from ._admin_async import AsyncAdminClient
from ._aio import AsyncBaseClient, AsyncTransport, HttpxTransport
from ._auth import DEFAULT_REGION, BearerAuth, KeyCredentials, credentials_from
from ._base import NOT_GIVEN, NotGiven
from ._gateway_async import AsyncGatewayClient


class AsyncMetricSensei:
    """Both APIs behind one sign-in, async: ``.admin`` and ``.gateway``. They share the token, the retry
    settings and the transport (one connection pool); ``async with`` or ``await ms.aclose()`` closes it."""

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
        admin_url: str | None = None,
        gateway_url: str | None = None,
        admin_version: str | None | NotGiven = NOT_GIVEN,
        gateway_version: str | None | NotGiven = NOT_GIVEN,
        **options: Any,
    ):
        """
        Args:
            key_id, secret: an API key (``msk_u_...`` your own, ``msk_s_...`` a server key): the secret is
                swapped for a short-lived token that renews itself and works on both APIs.
            sign_requests: sign every request (Signature Version 4) instead of using tokens.
            region: the region in signatures' scope (leave it as ``metricsensei``).
            token: a token to send as it is (a short-lived ``msst_`` token or an OAuth access token); or a
                function that returns a fresh one.
            credentials: a ``KeyCredentials`` to share with other clients.
            With none of these, ``METRICSENSEI_KEY_ID`` + ``METRICSENSEI_SECRET`` (or ``METRICSENSEI_TOKEN``) are
            read from the environment.
            client: the client whose data the gateway reads (the ``Metric-Sensei-Client`` header).
            admin_url, gateway_url: the APIs' addresses, if not production.
            admin_version, gateway_version: the version of each API to pin (default: the ones this SDK
                was generated for; ``None`` follows the latest).
            options: ``max_retries``, ``timeout``, ``transport``, ``user_agent`` as on each client.
        """
        # One transport for both clients; closed by aclose only when it was made here.
        self._owns_transport = options.get("transport") is None
        if self._owns_transport:
            options["transport"] = HttpxTransport()
        # One sign-in for both clients: they share one short-lived token, which works on both APIs.
        self._auth = credentials_from(token, key_id, secret, sign_requests, region, credentials)
        self._settings = {
            "admin_url": admin_url,
            "gateway_url": gateway_url,
            "admin_version": admin_version,
            "gateway_version": gateway_version,
            **options,
        }
        self.admin = AsyncAdminClient(credentials=self._auth, base_url=admin_url, version=admin_version, **options)
        self.gateway = AsyncGatewayClient(
            credentials=self._auth, client=client, base_url=gateway_url, version=gateway_version, **options
        )

    def for_client(self, client: str) -> AsyncMetricSensei:
        """The same sign-in, settings and connections, with the gateway reading another client's data.
        Close the original (it owns the connections); the copy never closes them."""
        return AsyncMetricSensei(credentials=self._auth, client=client, **self._settings)

    async def __aenter__(self) -> AsyncMetricSensei:
        """``async with AsyncMetricSensei(...) as ms:`` closes the connections at the end."""
        return self

    async def __aexit__(self, *exc: object) -> None:
        """Close the connections."""
        await self.aclose()

    async def aclose(self) -> None:
        """Close the shared connections if this object opened them."""
        transport = self._settings.get("transport")
        if self._owns_transport and transport is not None and hasattr(transport, "aclose"):
            await transport.aclose()


__all__ = [
    "AsyncAdminClient",
    "AsyncBaseClient",
    "AsyncGatewayClient",
    "AsyncMetricSensei",
    "AsyncTransport",
    "HttpxTransport",
]
