"""The errors this SDK raises.

Both Metric Sensei APIs answer every failure with one object::

    {"error": {"code": "...", "message": "...", "request_id": "...", "field": "...",
               "retryable": false, "provider_status": 403}}

``ApiError`` carries those fields. Its subclasses let you catch the common cases by name; ``code`` tells the
exact reason (``invalid_arguments``, ``read_only``, ``idempotency_key_reused`` ...).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any


class MetricSenseiError(Exception):
    """Every error this SDK raises."""


class ApiConnectionError(MetricSenseiError):
    """The API could not be reached (no network, DNS, a timeout), after the retries."""


class ApiError(MetricSenseiError):
    """The API answered with an error.

    Attributes:
        status: the HTTP status.
        code: the stable machine code (``not_found``, ``rate_limited`` ...).
        message: what went wrong, in plain English.
        request_id: identifies the call if you contact support.
        field: the argument that is wrong, when there is one.
        retryable: whether sending the same call again later can work.
        provider_status: the HTTP status of the outside provider that refused, when one did.
        body: the whole answer (some errors carry more beside ``error``).
        headers: the answer's headers, names in lower case.
    """

    def __init__(self, status: int, body: Any, headers: Mapping[str, str] | None = None):
        error = body.get("error") if isinstance(body, dict) else None
        if isinstance(error, str) and isinstance(body, dict):
            # The token address answers in OAuth's own shape: {"error": "invalid_client", "error_description": ...}.
            error = {"code": error, "message": body.get("error_description")}
        if not isinstance(error, dict):
            error = {}
        self.status = status
        self.code: str = str(error.get("code") or "http_error")
        self.message: str = str(error.get("message") or f"The API answered HTTP {status}.")
        self.request_id: str | None = error.get("request_id") or (headers or {}).get("metric-sensei-request-id")
        self.field: str | None = error.get("field")
        self.retryable: bool = bool(error.get("retryable"))
        self.provider_status: int | None = error.get("provider_status")
        self.body = body
        self.headers: dict[str, str] = dict(headers or {})
        super().__init__(f"{self.code} ({status}): {self.message}")


class BadRequestError(ApiError):
    """400: a missing or wrong argument (see ``field``), a bad cursor, an unknown version."""


class AuthenticationError(ApiError):
    """401: no token, or it is wrong, expired or revoked; a key ID and secret that don't match
    (``invalid_client``); a key that is suspended (``key_suspended``), expired (``key_expired``) or retired
    (``key_retired``); a bad signature (``bad_signature``)."""


class PaymentRequiredError(ApiError):
    """402: a charge failed or the client's services are paused."""


class PermissionDeniedError(ApiError):
    """403: your role or a read-only token doesn't allow this; the key isn't allowed from this address
    (``ip_not_allowed``); the client only takes signed requests (``signature_required``)."""


class NotFoundError(ApiError):
    """404: no such client, record, tool or address."""


class ConflictError(ApiError):
    """409: a conflict, for example an idempotency key reused with other input."""


class RateLimitError(ApiError):
    """429: too many calls. ``retry_after`` is how many seconds to wait, when the API said."""

    @property
    def retry_after(self) -> float | None:
        """Seconds to wait before the next call, from the ``Retry-After`` header (None without one)."""
        try:
            return float(self.headers.get("retry-after", ""))
        except ValueError:
            return None


class ServerError(ApiError):
    """5xx: the API or an outside provider failed; usually worth trying again later."""


class JobFailedError(MetricSenseiError):
    """Background work ended with the status ``failed``. ``job`` is the job object as last read."""

    def __init__(self, job: Mapping[str, Any]):
        self.job = dict(job)
        super().__init__(f"Job {job.get('id')} failed.")


class JobTimeoutError(MetricSenseiError):
    """Background work was still going when the wait ran out. ``job`` is the job object as last read."""

    def __init__(self, job: Mapping[str, Any]):
        self.job = dict(job)
        super().__init__(f"Job {job.get('id')} is still {job.get('status')}.")


_BY_STATUS = {
    400: BadRequestError,
    401: AuthenticationError,
    402: PaymentRequiredError,
    403: PermissionDeniedError,
    404: NotFoundError,
    409: ConflictError,
    429: RateLimitError,
}


def error_for(status: int, body: Any, headers: Mapping[str, str] | None = None) -> ApiError:
    """The right ``ApiError`` subclass for an error answer."""
    kind = _BY_STATUS.get(status) or (ServerError if status >= 500 else ApiError)
    return kind(status, body, headers)
