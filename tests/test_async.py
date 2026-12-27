"""The async clients (``metricsensei.aio``): every method sends exactly what its blocking twin sends, and
retries, paging, jobs and closing work with ``await``. A fake transport answers; nothing calls the APIs and
no event loop library beyond ``asyncio`` is needed.
"""

from __future__ import annotations

import asyncio
import inspect
import json
from pathlib import Path
from typing import Any

import pytest
from conftest import FakeTransport
from metricsensei import AdminClient, ApiConnectionError, GatewayClient, JobFailedError, NotFoundError
from metricsensei.aio import AsyncAdminClient, AsyncGatewayClient, AsyncMetricSensei

OPERATIONS = json.loads((Path(__file__).parent / "operations.json").read_text(encoding="utf-8"))
PAIRS = {"admin": (AdminClient, AsyncAdminClient), "gateway": (GatewayClient, AsyncGatewayClient)}
CASES = [(api, entry) for api in ("admin", "gateway") for entry in OPERATIONS[api]]


class AsyncFake:
    """The blocking fake transport behind an ``async`` call, plus a note of whether it was closed."""

    def __init__(self, fake: FakeTransport | None = None):
        self.fake = fake or FakeTransport()
        self.closed = False

    async def __call__(self, *request: Any) -> Any:
        """Answer like the blocking fake does."""
        return self.fake(*request)

    async def aclose(self) -> None:
        """Remember that the client closed its connections."""
        self.closed = True


def run(coroutine: Any) -> Any:
    """Run one coroutine to its end."""
    return asyncio.run(coroutine)


def wire(sent: Any) -> tuple:
    """What a request put on the wire, with the idempotency key's random value left out."""
    headers = {k: v for k, v in sent.headers.items() if k != "Idempotency-Key"}
    return sent.method, sent.url, sent.params, sent.body, headers, "Idempotency-Key" in sent.headers


@pytest.mark.parametrize(("api", "entry"), CASES, ids=[f"{api}.{entry['name']}" for api, entry in CASES])
def test_each_async_method_sends_what_its_blocking_twin_sends(api, entry):
    blocking, waiting = PAIRS[api]
    arguments = {a["arg"]: a["sample"] for a in entry["args"]}
    plain, fake = FakeTransport(), AsyncFake()
    if entry.get("no_content"):
        plain.reply(204, None)
        fake.fake.reply(204, None)
    expected = getattr(blocking("msst_test", client="acme", transport=plain), entry["name"])(**arguments)
    method = getattr(waiting("msst_test", client="acme", transport=fake), entry["name"])
    assert inspect.iscoroutinefunction(method)
    assert run(method(**arguments)) == expected
    assert [wire(s) for s in fake.fake.sent] == [wire(s) for s in plain.sent]


def test_both_kinds_have_the_same_methods():
    for blocking, waiting in PAIRS.values():
        names = {n for n, _ in inspect.getmembers(blocking, inspect.isfunction) if not n.startswith("_")}
        async_names = {n for n, _ in inspect.getmembers(waiting, inspect.isfunction) if not n.startswith("_")}
        assert async_names - {"aclose"} == names


@pytest.mark.parametrize(("api", "entry"), [c for c in CASES if "iterator" in c[1]],
                         ids=[f"{api}.{e['iterator']}" for api, e in CASES if "iterator" in e])  # fmt: skip
def test_async_iterators_follow_the_cursor(api, entry):
    fake = AsyncFake()
    key = entry.get("list_key") or "items"
    fake.fake.reply(200, {key: [1, 2], "next_cursor": "next-page", "has_more": True})
    fake.fake.reply(200, {key: [3], "next_cursor": None, "has_more": False})
    client = PAIRS[api][1]("msst_test", client="acme", transport=fake)
    arguments = {a["arg"]: a["sample"] for a in entry["args"] if a["wire"] != "cursor"}

    async def walk() -> list:
        return [item async for item in getattr(client, entry["iterator"])(**arguments)]

    assert run(walk()) == [1, 2, 3]
    second = fake.fake.sent[1]
    assert (second.json["cursor"] if "tool" in entry else second.query["cursor"]) == "next-page"


def test_retries_wait_without_blocking_and_keep_the_idempotency_key():
    fake, waits = AsyncFake(), []

    async def sleep(seconds: float) -> None:
        waits.append(seconds)

    fake.fake.reply(503, {"error": {"code": "unavailable", "message": "try again"}}, {"Retry-After": "2"})
    fake.fake.fail()
    fake.fake.reply(201, {"client": "acme"})
    client = AsyncAdminClient("msst_test", transport=fake, sleep=sleep)
    assert run(client.create_client(client="acme", name="Acme")) == {"client": "acme"}
    keys = {s.headers["Idempotency-Key"] for s in fake.fake.sent}
    assert len(fake.fake.sent) == 3 and len(keys) == 1
    assert waits[0] == 2.0


def test_errors_are_the_same_exceptions():
    fake = AsyncFake()
    fake.fake.reply(404, {"error": {"code": "not_found", "message": "No such client", "request_id": "r"}})
    with pytest.raises(NotFoundError) as caught:
        run(AsyncAdminClient("msst_test", transport=fake).get_client("nope"))
    assert caught.value.request_id == "r"

    dropped = AsyncFake()
    for _ in range(3):
        dropped.fake.fail()

    async def no_wait(seconds: float) -> None:
        return None

    with pytest.raises(ApiConnectionError):
        run(AsyncAdminClient("msst_test", transport=dropped, sleep=no_wait).get_client("acme"))


def test_waiting_for_a_job():
    base = AdminClient.DEFAULT_BASE_URL

    def job(status: str) -> dict:
        return {"job": {"id": "r1", "status": status, "status_url": f"{base}/jobs/r1", "result_url": f"{base}/r"}}

    async def no_wait(seconds: float) -> None:
        return None

    fake = AsyncFake()
    fake.fake.reply(200, job("running"))
    fake.fake.reply(200, job("done"))
    fake.fake.reply(200, {"rows": 3})
    client = AsyncAdminClient("msst_test", transport=fake, sleep=no_wait)

    async def flow() -> Any:
        done = await client.wait_for_job(job("queued"))
        return await client.job_result(done)

    assert run(flow()) == {"rows": 3}
    fake.fake.reply(200, job("failed"))
    with pytest.raises(JobFailedError):
        run(client.wait_for_job(job("running")))


def test_both_apis_share_one_transport_and_close_only_what_they_opened():
    fake = AsyncFake()

    async def flow() -> None:
        async with AsyncMetricSensei("msst_test", client="acme", transport=fake) as ms:
            await ms.admin.get_my_access()
            await ms.gateway.list_connections()
            other = ms.for_client("globex")
            await other.gateway.list_connections()

    run(flow())
    assert [s.headers.get("Metric-Sensei-Client") for s in fake.fake.sent] == [None, "acme", "globex"]
    assert fake.closed is False  # passed in, so left open for its owner

    own = AsyncFake()
    client = AsyncAdminClient("msst_test", transport=own)
    client._owns_transport = True  # as if the client had made it itself
    run(client.aclose())
    assert own.closed is True


def test_the_default_transport_speaks_httpx():
    httpx = pytest.importorskip("httpx")
    from metricsensei.aio import HttpxTransport

    seen = []

    def answer(request: Any) -> Any:
        seen.append(request)
        return httpx.Response(200, json={"clients": []})

    transport = HttpxTransport(httpx.AsyncClient(transport=httpx.MockTransport(answer)))
    client = AsyncAdminClient("msst_test", transport=transport)

    async def flow() -> Any:
        try:
            return await client.list_clients(limit=1)
        finally:
            await transport.aclose()

    assert run(flow()) == {"clients": []}
    assert str(seen[0].url) == AdminClient.DEFAULT_BASE_URL + "/clients?limit=1"
    assert seen[0].headers["Authorization"] == "Bearer msst_test"


def test_a_query_already_in_the_address_is_sent():
    """A signed request and a job's status address carry their query in the address, with no params."""
    httpx = pytest.importorskip("httpx")
    from metricsensei.aio import HttpxTransport

    seen = []

    def answer(request: Any) -> Any:
        """Keep the address httpx would send."""
        seen.append(str(request.url))
        return httpx.Response(200, json={})

    transport = HttpxTransport(httpx.AsyncClient(transport=httpx.MockTransport(answer)))
    address = "https://api.example.com/clients?limit=5&cursor=abc"
    run(transport("GET", address, {}, [], None, 5.0))
    assert seen == [address]
