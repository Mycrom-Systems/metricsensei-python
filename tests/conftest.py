"""Shared test helpers: a fake transport, so no test ever calls the real APIs."""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from typing import Any

import pytest
from metricsensei import ApiConnectionError, RawResponse


class Sent:
    """One request the fake transport received."""

    def __init__(self, method: str, url: str, headers: Mapping[str, str], params: list, body: bytes | None):
        self.method = method
        self.url = url
        self.headers = dict(headers)
        self.params = list(params)
        self.body = body

    @property
    def json(self) -> Any:
        """The request body as parsed JSON (None without a body)."""
        return None if self.body is None else json.loads(self.body)

    @property
    def query(self) -> dict[str, str]:
        """The query arguments as a dict."""
        return dict(self.params)


class FakeTransport:
    """Answers requests from a queue of prepared answers and remembers what was sent.

    Queue an answer with ``reply(status, body, headers)``; with an empty queue every request gets
    ``200 {}``. ``fail()`` queues a request that gets no answer. ``answer_with(fn)`` lets a function
    decide (it gets the ``Sent`` request and returns ``(status, body)`` or ``(status, body, headers)``).
    """

    def __init__(self) -> None:
        self.sent: list[Sent] = []
        self._queue: list[Any] = []
        self._decide: Callable[[Sent], tuple] | None = None

    def reply(self, status: int = 200, body: Any = None, headers: Mapping[str, str] | None = None) -> None:
        """Queue one answer."""
        self._queue.append((status, body, dict(headers or {})))

    def fail(self) -> None:
        """Queue a request that gets no answer (a dropped connection)."""
        self._queue.append(None)

    def answer_with(self, decide: Callable[[Sent], tuple]) -> None:
        """Let ``decide`` answer every request once the queue is empty."""
        self._decide = decide

    def __call__(
        self, method: str, url: str, headers: Mapping[str, str], params: list, body: bytes | None, timeout: float
    ) -> RawResponse:
        """Record the request and return the next prepared answer."""
        request = Sent(method, url, headers, params, body)
        self.sent.append(request)
        if self._queue:
            answer = self._queue.pop(0)
            if answer is None:
                raise ApiConnectionError("connection dropped")
        elif self._decide is not None:
            answer = (*self._decide(request), {})[:3]
        else:
            answer = (200, {}, {})
        status, payload, extra = answer
        data = b"" if payload is None else json.dumps(payload).encode("utf-8")
        return RawResponse(status, extra, data)


@pytest.fixture
def transport() -> FakeTransport:
    """A fresh fake transport."""
    return FakeTransport()


@pytest.fixture
def waits() -> list[float]:
    """The waits the client asked for (the fake ``sleep`` only records them)."""
    return []
