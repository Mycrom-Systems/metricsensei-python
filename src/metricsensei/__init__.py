"""Metric Sensei for Python: the Admin API and the API/MCP Gateway.

    from metricsensei import MetricSensei

    ms = MetricSensei(key_id="msk_u_...", secret="...", client="acme")
    for client in ms.admin.iter_clients():          # Admin API: set things up
        print(client["client"], client["name"])
    print(ms.gateway.list_connections())             # gateway: read a client's data

``AdminClient`` and ``GatewayClient`` can also be made on their own. This package is generated from the two
APIs' contracts; ``ADMIN_API_VERSION`` and ``GATEWAY_API_VERSION`` are the versions it was made for and pins.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

__version__ = "2026.1205.16"

from ._auth import DEFAULT_REGION, BearerAuth, KeyCredentials, credentials_from, sigv4_headers  # noqa: E402
from ._base import NOT_GIVEN, NotGiven, RawResponse, RequestsTransport, Transport  # noqa: E402
from .admin import AdminClient  # noqa: E402
from .errors import (  # noqa: E402
    ApiConnectionError,
    ApiError,
    AuthenticationError,
    BadRequestError,
    ConflictError,
    JobFailedError,
    JobTimeoutError,
    MetricSenseiError,
    NotFoundError,
    PaymentRequiredError,
    PermissionDeniedError,
    RateLimitError,
    ServerError,
)
from .gateway import GatewayClient  # noqa: E402

ADMIN_API_VERSION = "2026-12-03"
GATEWAY_API_VERSION = "2026-12-05"


class MetricSensei:
    """Both APIs behind one sign-in: ``.admin`` (the Admin API) and ``.gateway`` (the API/MCP Gateway).

    The two clients share the sign-in (one short-lived token), the retry settings and the transport.
    """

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
        if options.get("transport") is None:
            options["transport"] = RequestsTransport()  # one connection pool for both
        # One sign-in for both clients: they share one short-lived token, which works on both APIs.
        self._auth = credentials_from(token, key_id, secret, sign_requests, region, credentials)
        self._settings = {
            "admin_url": admin_url,
            "gateway_url": gateway_url,
            "admin_version": admin_version,
            "gateway_version": gateway_version,
            **options,
        }
        self.admin = AdminClient(credentials=self._auth, base_url=admin_url, version=admin_version, **options)
        self.gateway = GatewayClient(
            credentials=self._auth, client=client, base_url=gateway_url, version=gateway_version, **options
        )

    def for_client(self, client: str) -> MetricSensei:
        """The same sign-in and settings, with the gateway reading another client's data."""
        return MetricSensei(credentials=self._auth, client=client, **self._settings)


__all__ = [
    "ADMIN_API_VERSION",
    "GATEWAY_API_VERSION",
    "NOT_GIVEN",
    "AdminClient",
    "ApiConnectionError",
    "ApiError",
    "AuthenticationError",
    "BadRequestError",
    "BearerAuth",
    "ConflictError",
    "GatewayClient",
    "JobFailedError",
    "JobTimeoutError",
    "KeyCredentials",
    "MetricSensei",
    "MetricSenseiError",
    "NotFoundError",
    "NotGiven",
    "PaymentRequiredError",
    "PermissionDeniedError",
    "RateLimitError",
    "RawResponse",
    "RequestsTransport",
    "ServerError",
    "Transport",
    "sigv4_headers",
]
