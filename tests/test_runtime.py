"""What every call shares: sign-in headers, version pinning, errors, retries, idempotency keys, paging, jobs."""

from __future__ import annotations

import metricsensei
import pytest
from metricsensei import (
    ADMIN_API_VERSION,
    GATEWAY_API_VERSION,
    NOT_GIVEN,
    AdminClient,
    ApiConnectionError,
    ApiError,
    GatewayClient,
    JobFailedError,
    JobTimeoutError,
    MetricSensei,
    NotFoundError,
    RateLimitError,
)


def admin(transport, waits=None, **options) -> AdminClient:
    """An Admin API client on the fake transport."""
    sleep = (waits if waits is not None else []).append
    return AdminClient("msst_test", transport=transport, sleep=sleep, **options)


def gateway(transport, waits=None, **options) -> GatewayClient:
    """A gateway client on the fake transport."""
    sleep = (waits if waits is not None else []).append
    return GatewayClient("msst_test", transport=transport, sleep=sleep, **options)


def error(code: str, *, retryable: bool = False, **more) -> dict:
    """An error answer in the APIs' shared shape."""
    return {
        "error": {"code": code, "message": f"{code} happened", "request_id": "req-1", "retryable": retryable, **more}
    }


def test_sign_in_and_version_headers(transport):
    admin(transport).list_clients()
    sent = transport.sent[0]
    assert sent.method == "GET"
    assert sent.url == AdminClient.DEFAULT_BASE_URL + "/clients"
    assert sent.headers["Authorization"] == "Bearer msst_test"
    assert sent.headers["Metric-Sensei-Version"] == ADMIN_API_VERSION
    assert "Metric-Sensei-Client" not in sent.headers
    assert sent.headers["User-Agent"].startswith(f"metricsensei-python/{metricsensei.__version__}")


def test_gateway_names_the_client(transport):
    gateway(transport, client="acme").list_connections()
    sent = transport.sent[0]
    assert sent.url == GatewayClient.DEFAULT_BASE_URL + "/connections"
    assert sent.headers["Metric-Sensei-Client"] == "acme"
    assert sent.headers["Metric-Sensei-Version"] == GATEWAY_API_VERSION


def test_version_can_be_pinned_or_left_to_latest(transport):
    admin(transport, version="2030-01-01").list_clients()
    admin(transport, version=None).list_clients()
    assert transport.sent[0].headers["Metric-Sensei-Version"] == "2030-01-01"
    assert "Metric-Sensei-Version" not in transport.sent[1].headers


def test_base_url_must_be_https(transport):
    """A plain http address would send the token unencrypted, so only https (or this computer) is accepted."""
    for bad in ("http://api.metricsensei.com", "api.metricsensei.com", "ftp://x.example"):
        with pytest.raises(ValueError):
            AdminClient("t", transport=transport, base_url=bad)
    assert AdminClient("t", transport=transport, base_url="http://localhost:8000").base_url == "http://localhost:8000"


def test_token_can_be_a_function_and_base_url_changes(transport):
    tokens = iter(["first", "second"])
    client = AdminClient(lambda: next(tokens), transport=transport, base_url="https://api.stage.example/")
    client.list_clients()
    client.list_clients()
    assert [s.headers["Authorization"] for s in transport.sent] == ["Bearer first", "Bearer second"]
    assert transport.sent[0].url == "https://api.stage.example/clients"


def test_a_token_is_required():
    with pytest.raises(ValueError):
        AdminClient("")


def test_one_sign_in_for_both_apis(transport):
    ms = MetricSensei("msst_test", client="acme", transport=transport)
    ms.admin.list_clients()
    ms.gateway.list_connections()
    ms.for_client("other").gateway.list_connections()
    assert transport.sent[0].url.startswith(AdminClient.DEFAULT_BASE_URL)
    assert transport.sent[1].headers["Metric-Sensei-Client"] == "acme"
    assert transport.sent[2].headers["Metric-Sensei-Client"] == "other"


def test_arguments_left_out_are_not_sent_and_values_are_spelled_for_the_wire(transport):
    admin(transport).list_clients(limit=5, fields=NOT_GIVEN)
    assert transport.sent[0].query == {"limit": "5"}
    assert transport.sent[0].body is None


def test_path_values_are_escaped(transport):
    admin(transport).get_client("a/b c")
    assert transport.sent[0].url.endswith("/clients/a%2Fb%20c")
    with pytest.raises(ValueError):
        admin(transport).get_client("")


def test_an_error_answer_is_a_typed_exception(transport):
    transport.reply(404, error("not_found", field="client"), {"Metric-Sensei-Request-Id": "req-1"})
    with pytest.raises(NotFoundError) as caught:
        admin(transport).get_client("nope")
    found = caught.value
    assert isinstance(found, ApiError)
    assert (found.status, found.code, found.message) == (404, "not_found", "not_found happened")
    assert (found.request_id, found.field, found.retryable, found.provider_status) == ("req-1", "client", False, None)
    assert len(transport.sent) == 1  # not retryable: asked once


def test_an_error_without_the_shared_object_still_raises(transport):
    transport.reply(418, None, {"metric-sensei-request-id": "req-9"})
    with pytest.raises(ApiError) as caught:
        admin(transport, max_retries=0).list_clients()
    assert (caught.value.status, caught.value.code, caught.value.request_id) == (418, "http_error", "req-9")


def test_provider_status_is_kept(transport):
    transport.reply(422, error("provider_refused", provider_status=403))
    with pytest.raises(ApiError) as caught:
        gateway(transport).call_tool("ga4_run_report", {})
    assert caught.value.provider_status == 403


def test_retryable_errors_are_tried_again(transport, waits):
    transport.reply(503, error("service_unavailable", retryable=True))
    transport.reply(200, {"clients": []})
    assert admin(transport, waits).list_clients() == {"clients": []}
    assert len(transport.sent) == 2
    assert len(waits) == 1 and 0 < waits[0] < 1


def test_rate_limit_waits_for_retry_after(transport, waits):
    transport.reply(429, error("rate_limited", retryable=True), {"Retry-After": "7"})
    transport.reply(200, {})
    admin(transport, waits).list_clients()
    assert waits == [7.0]


def test_retries_stop_at_the_limit(transport, waits):
    for _ in range(3):
        transport.reply(429, error("rate_limited", retryable=True), {"Retry-After": "1"})
    with pytest.raises(RateLimitError) as caught:
        admin(transport, waits).list_clients()
    assert caught.value.retry_after == 1.0
    assert len(transport.sent) == 3  # the call and two retries
    assert waits == [1.0, 1.0]


def test_a_dropped_connection_is_tried_again_then_raised(transport, waits):
    transport.fail()
    transport.reply(200, {"ok": True})
    assert admin(transport, waits).list_clients() == {"ok": True}
    for _ in range(2):
        transport.fail()
    with pytest.raises(ApiConnectionError):
        admin(transport, waits, max_retries=1).list_clients()


def test_creates_carry_an_idempotency_key_kept_across_retries(transport, waits):
    transport.reply(503, error("service_unavailable", retryable=True))
    transport.reply(201, {"client": "acme"})
    admin(transport, waits).create_client(client="acme")
    first, second = transport.sent
    assert first.method == "POST" and first.json == {"client": "acme"}
    assert first.headers["Content-Type"] == "application/json"
    assert len(first.headers["Idempotency-Key"]) >= 32
    assert second.headers["Idempotency-Key"] == first.headers["Idempotency-Key"]


def test_a_patch_without_a_key_is_sent_again_only_after_a_rate_limit(transport, waits):
    """A PATCH may add to what is there, so one that may have run (5xx, dropped connection) is never sent again
    without an Idempotency-Key; a 429 says nothing was done, so that one is."""
    transport.reply(503, error("service_unavailable", retryable=True))
    with pytest.raises(ApiError):
        admin(transport, waits).update_my_profile(name="Jo")
    assert len(transport.sent) == 1 and transport.sent[0].method == "PATCH"
    transport.fail()
    with pytest.raises(ApiConnectionError):
        admin(transport, waits).update_my_profile(name="Jo")
    assert len(transport.sent) == 2
    transport.reply(429, error("rate_limited", retryable=True), {"Retry-After": "1"})
    transport.reply(200, {})
    admin(transport, waits).update_my_profile(name="Jo")
    assert len(transport.sent) == 4


def test_your_own_idempotency_key_is_used_and_reads_have_none(transport):
    client = admin(transport)
    client.create_client(client="acme", idempotency_key="my-key")
    client.create_client(client="acme")
    client.list_clients()
    assert transport.sent[0].headers["Idempotency-Key"] == "my-key"
    assert transport.sent[1].headers["Idempotency-Key"] != "my-key"
    assert "Idempotency-Key" not in transport.sent[2].headers


def test_none_is_sent_as_null(transport):
    admin(transport).create_client(client="acme", name=None)
    assert transport.sent[0].json == {"client": "acme", "name": None}


def test_paging_walks_every_page(transport):
    transport.reply(200, {"clients": [{"client": "a"}, {"client": "b"}], "next_cursor": "c2", "has_more": True})
    transport.reply(200, {"clients": [{"client": "c"}], "next_cursor": None, "has_more": False})
    found = list(admin(transport).iter_clients(limit=2))
    assert [c["client"] for c in found] == ["a", "b", "c"]
    assert transport.sent[0].query == {"limit": "2"}
    assert transport.sent[1].query == {"limit": "2", "cursor": "c2"}


def test_paging_is_lazy(transport):
    transport.reply(200, {"clients": [{"client": "a"}], "next_cursor": "c2", "has_more": True})
    pages = admin(transport).iter_clients()
    assert next(pages)["client"] == "a"
    assert len(transport.sent) == 1


def test_gateway_call_tool_and_typed_helpers(transport):
    client = gateway(transport, client="acme")
    transport.reply(200, {"rows": [1]})
    assert client.call_tool("ga4_run_report", {"connection": "main", "skip": NOT_GIVEN}) == {"rows": [1]}
    sent = transport.sent[0]
    assert (sent.method, sent.url) == ("POST", GatewayClient.DEFAULT_BASE_URL + "/tools/ga4_run_report")
    assert sent.json == {"connection": "main"}
    assert sent.headers["Idempotency-Key"]

    client.search_tools(query="orders", limit=5)
    assert transport.sent[1].url.endswith("/tools/search_tools")
    assert transport.sent[1].json == {"query": "orders", "limit": 5}

    client.describe_tool("data_query")
    assert transport.sent[2].url.endswith("/tools/describe_tool")
    assert transport.sent[2].json == {"name": "data_query"}

    client.data_query("ga4_traffic_daily", start_date="2026-01-01", end_date="2026-01-31")
    assert transport.sent[3].url.endswith("/tools/data_query")
    assert transport.sent[3].json == {
        "dataset": "ga4_traffic_daily",
        "start_date": "2026-01-01",
        "end_date": "2026-01-31",
    }


def test_gateway_helpers_page_too(transport):
    transport.reply(200, {"columns": ["day"], "rows": [{"day": 1}], "next_cursor": "n", "has_more": True})
    transport.reply(200, {"columns": ["day"], "rows": [{"day": 2}], "next_cursor": None, "has_more": False})
    rows = list(gateway(transport).iter_data_query("ga4_traffic_daily"))
    assert rows == [{"day": 1}, {"day": 2}]
    assert transport.sent[1].json == {"dataset": "ga4_traffic_daily", "cursor": "n"}

    transport.reply(200, {"connections": [{"name": "main"}], "next_cursor": None, "has_more": False})
    assert list(gateway(transport).iter_connections()) == [{"name": "main"}]


def job(status: str) -> dict:
    """An answer carrying the shared job object."""
    base = AdminClient.DEFAULT_BASE_URL
    return {
        "job": {"id": "r1", "status": status, "status_url": f"{base}/jobs/r1", "result_url": f"{base}/jobs/r1/result"}
    }


def test_waiting_for_a_job_polls_until_done(transport, waits):
    transport.reply(200, job("running"))
    transport.reply(200, job("done"))
    transport.reply(200, {"rows": 3})
    client = admin(transport, waits)
    done = client.wait_for_job(job("queued"), poll_interval=5)
    assert done["status"] == "done"
    assert [s.url for s in transport.sent] == [AdminClient.DEFAULT_BASE_URL + "/jobs/r1"] * 2
    assert waits == [5, 5]
    assert client.job_result(done) == {"rows": 3}
    assert transport.sent[2].url.endswith("/jobs/r1/result")
    assert transport.sent[2].headers["Authorization"] == "Bearer msst_test"


def test_a_finished_job_is_not_polled(transport):
    assert admin(transport).wait_for_job(job("done"))["status"] == "done"
    assert transport.sent == []


def test_a_failed_job_raises_unless_told_not_to(transport, waits):
    transport.reply(200, job("failed"))
    with pytest.raises(JobFailedError) as caught:
        admin(transport, waits).wait_for_job(job("running"))
    assert caught.value.job["id"] == "r1"
    assert admin(transport).wait_for_job(job("failed"), raise_on_failure=False)["status"] == "failed"


def test_a_job_that_takes_too_long_times_out(transport, waits):
    transport.answer_with(lambda request: (200, job("running")))
    with pytest.raises(JobTimeoutError):
        admin(transport, waits).wait_for_job(job("running"), timeout=10, poll_interval=5)
    assert len(transport.sent) == 2


def test_job_addresses_can_be_paths_but_never_another_host(transport, waits):
    relative = {"job": {"id": "r1", "status": "running", "status_url": "/jobs/r1", "result_url": "/jobs/r1"}}
    transport.reply(200, job("done"))
    admin(transport, waits).wait_for_job(relative)
    assert transport.sent[0].url == AdminClient.DEFAULT_BASE_URL + "/jobs/r1"

    elsewhere = {"job": {"id": "r1", "status": "running", "status_url": "https://evil.example/x", "result_url": ""}}
    with pytest.raises(ValueError):
        admin(transport, waits).wait_for_job(elsewhere)
    assert len(transport.sent) == 1  # the token went nowhere else


def test_an_answer_without_a_job_is_refused(transport):
    with pytest.raises(ValueError):
        admin(transport).wait_for_job({"ok": True})
