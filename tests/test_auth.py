"""Signing in with a key ID and secret: short-lived tokens that renew themselves, and signed requests."""

from __future__ import annotations

import asyncio
import base64
import json
from pathlib import Path
from urllib.parse import unquote_plus

import pytest
from metricsensei import (
    AdminClient,
    AuthenticationError,
    GatewayClient,
    KeyCredentials,
    MetricSensei,
    PermissionDeniedError,
    sigv4_headers,
)
from metricsensei.aio import AsyncAdminClient

CASES = json.loads((Path(__file__).parent / "sigv4_cases.json").read_text(encoding="utf-8"))


class Clock:
    """A clock the test moves by hand."""

    def __init__(self, now: float = 1_000_000.0):
        self.now = now

    def __call__(self) -> float:
        """The time now."""
        return self.now


def keys(clock: Clock | None = None, **options) -> KeyCredentials:
    """A test key whose clock the test controls."""
    return KeyCredentials("msk_u_0123456789abcdef", "s3cret/with+chars=", clock=clock or Clock(), **options)


def token_answer(token: str, lasts: int = 1800) -> tuple:
    """What /oauth/token answers."""
    return 200, {"access_token": token, "token_type": "Bearer", "expires_in": lasts}


def error(code: str, status: int = 401) -> tuple:
    """An error answer in the APIs' shared shape."""
    return status, {"error": {"code": code, "message": f"{code} happened", "request_id": "r"}}


@pytest.mark.parametrize("case", CASES["cases"], ids=[c["name"] for c in CASES["cases"]])
def test_signatures_match_the_shared_cases(case):
    """The same signature botocore makes, for every case all the SDKs check."""
    signed = sigv4_headers(
        case["method"],
        case["url"],
        case["headers"],
        case["body"].encode(),
        CASES["key_id"],
        CASES["secret"],
        case["region"],
        CASES["now"],
    )
    assert signed["Authorization"] == case["authorization"]
    assert signed["X-Amz-Date"] == case["x_amz_date"]
    assert signed["X-Amz-Content-Sha256"] == case["content_sha256"]


def test_the_secret_is_swapped_for_a_token_once_and_kept(transport):
    clock = Clock()
    transport.reply(*token_answer("msst_one"))
    client = AdminClient(credentials=keys(clock), transport=transport)
    client.list_clients()
    client.list_clients()
    exchange, first, second = transport.sent
    assert exchange.method == "POST"
    assert exchange.url == AdminClient.DEFAULT_BASE_URL.rstrip("/") + "/oauth/token"
    assert exchange.body == b"grant_type=client_credentials"
    user, _, password = base64.b64decode(exchange.headers["Authorization"].split()[1]).decode().partition(":")
    assert (unquote_plus(user), unquote_plus(password)) == ("msk_u_0123456789abcdef", "s3cret/with+chars=")
    assert first.headers["Authorization"] == second.headers["Authorization"] == "Bearer msst_one"
    assert "s3cret" not in json.dumps([first.headers, second.headers])


def test_a_token_is_renewed_a_minute_before_it_runs_out(transport):
    clock = Clock()
    transport.reply(*token_answer("msst_one", lasts=900))
    client = AdminClient(credentials=keys(clock), transport=transport)
    client.list_clients()
    clock.now += 839  # 61 s left: still good
    client.list_clients()
    clock.now += 2  # 59 s left: renew first
    transport.reply(*token_answer("msst_two"))
    client.list_clients()
    used = [s.headers.get("Authorization") for s in transport.sent if not s.url.endswith("/oauth/token")]
    assert used == ["Bearer msst_one", "Bearer msst_one", "Bearer msst_two"]


def test_a_token_the_api_no_longer_knows_is_renewed_once_and_the_call_tried_again(transport):
    transport.reply(*token_answer("msst_one"))
    transport.reply(*error("unauthorized"))
    transport.reply(*token_answer("msst_two"))
    transport.reply(200, {"clients": []})
    assert AdminClient(credentials=keys(), transport=transport).list_clients() == {"clients": []}
    assert [s.url.endswith("/oauth/token") for s in transport.sent] == [True, False, True, False]
    assert transport.sent[3].headers["Authorization"] == "Bearer msst_two"


def test_only_one_renewal_per_call(transport):
    transport.reply(*token_answer("msst_one"))
    transport.reply(*error("unauthorized"))
    transport.reply(*token_answer("msst_two"))
    transport.reply(*error("unauthorized"))
    with pytest.raises(AuthenticationError) as caught:
        AdminClient(credentials=keys(), transport=transport).list_clients()
    assert caught.value.code == "unauthorized"
    assert len(transport.sent) == 4


@pytest.mark.parametrize("code", ["key_suspended", "key_expired", "key_retired", "bad_signature"])
def test_a_suspended_or_expired_key_is_never_retried(transport, code):
    transport.reply(*token_answer("msst_one"))
    transport.reply(*error(code))
    with pytest.raises(AuthenticationError) as caught:
        AdminClient(credentials=keys(), transport=transport).list_clients()
    assert caught.value.code == code
    assert len(transport.sent) == 2


def test_a_refused_secret_raises_with_oauths_own_error(transport):
    transport.reply(401, {"error": "invalid_client", "error_description": "That key ID and secret don't match."})
    with pytest.raises(AuthenticationError) as caught:
        AdminClient(credentials=keys(), transport=transport).list_clients()
    assert caught.value.code == "invalid_client"
    assert "don't match" in caught.value.message
    assert len(transport.sent) == 1


def test_both_apis_share_one_token(transport):
    transport.reply(*token_answer("msst_one"))
    ms = MetricSensei(key_id="msk_u_0123456789abcdef", secret="s", client="acme", transport=transport)
    ms.admin.list_clients()
    ms.gateway.list_connections()
    ms.for_client("other").gateway.list_connections()
    assert sum(s.url.endswith("/oauth/token") for s in transport.sent) == 1
    assert transport.sent[2].headers["Authorization"] == "Bearer msst_one"
    assert transport.sent[2].headers["Metric-Sensei-Client"] == "acme"
    assert transport.sent[3].headers["Metric-Sensei-Client"] == "other"


def test_signed_requests_carry_no_token_and_sign_every_try(transport, waits):
    clock = Clock(CASES["now"])
    transport.reply(503, {"error": {"code": "unavailable", "message": "x", "retryable": True}})
    client = GatewayClient(
        credentials=keys(clock, sign_requests=True),
        client="acme",
        transport=transport,
        sleep=lambda s: (waits.append(s), setattr(clock, "now", clock.now + 1)),
    )
    client.list_connections()
    first, second = transport.sent
    for sent in (first, second):
        assert sent.headers["Authorization"].startswith("AWS4-HMAC-SHA256 Credential=msk_u_0123456789abcdef/")
        assert "metric-sensei-client" in sent.headers["Authorization"]
        assert sent.headers["X-Amz-Content-Sha256"] == CASES["cases"][0]["content_sha256"]
    assert first.headers["X-Amz-Date"] != second.headers["X-Amz-Date"]
    assert not any(s.url.endswith("/oauth/token") for s in transport.sent)


def test_a_signed_request_puts_the_query_in_the_address_as_signed(transport):
    client = AdminClient(credentials=keys(Clock(CASES["now"]), sign_requests=True), transport=transport)
    client.list_clients(limit=5, cursor="a/b c")
    sent = transport.sent[0]
    assert sent.params == []
    assert sent.url.endswith("/clients?limit=5&cursor=a%2Fb%20c")
    plain = {k: v for k, v in sent.headers.items() if not k.lower().startswith(("authorization", "x-amz-"))}
    expected = sigv4_headers(
        "GET", sent.url, plain, b"", CASES["key_id"], CASES["secret"], "metricsensei", CASES["now"]
    )
    assert sent.headers["Authorization"] == expected["Authorization"]
    assert "metric-sensei-version" in sent.headers["Authorization"]


def test_a_replayed_signature_is_signed_again_once(transport):
    clock = Clock(CASES["now"])
    transport.reply(*error("replayed_request"))
    transport.reply(200, {"ok": True})
    client = AdminClient(credentials=keys(clock, sign_requests=True), transport=transport)
    assert client.list_clients() == {"ok": True}
    assert len(transport.sent) == 2


def test_signature_required_is_raised_as_it_is(transport):
    transport.reply(*token_answer("msst_one"))
    transport.reply(*error("signature_required", 403))
    with pytest.raises(PermissionDeniedError) as caught:
        AdminClient(credentials=keys(), transport=transport).list_clients()
    assert caught.value.code == "signature_required"


def test_keys_come_from_the_environment(transport, monkeypatch):
    monkeypatch.setenv("METRICSENSEI_KEY_ID", "msk_s_0011223344556677")
    monkeypatch.setenv("METRICSENSEI_SECRET", "from-env")
    transport.reply(*token_answer("msst_env"))
    AdminClient(transport=transport).list_clients()
    assert transport.sent[1].headers["Authorization"] == "Bearer msst_env"


def test_no_sign_in_at_all_is_refused(monkeypatch):
    for name in ("METRICSENSEI_KEY_ID", "METRICSENSEI_SECRET", "METRICSENSEI_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(ValueError):
        AdminClient()
    with pytest.raises(ValueError):
        AdminClient(key_id="msk_u_1")


def test_the_secret_is_never_shown():
    credentials = keys()
    assert "s3cret" not in repr(credentials)
    assert "s3cret" not in repr(AdminClient(credentials=credentials).credentials)


def test_async_clients_renew_too():
    """The async clients swap the secret and renew exactly as the blocking ones do."""
    answers = [token_answer("msst_one"), error("unauthorized"), token_answer("msst_two"), (200, {"clients": []})]
    seen: list[dict] = []

    async def fake(method, url, headers, params, body, timeout):
        from metricsensei import RawResponse

        seen.append(dict(headers))
        status, payload = answers.pop(0)
        return RawResponse(status, {}, json.dumps(payload).encode())

    async def run():
        async def no_wait(_seconds):
            return None

        client = AsyncAdminClient(credentials=keys(), transport=fake, sleep=no_wait)
        return await client.list_clients()

    assert asyncio.run(run()) == {"clients": []}
    assert seen[3]["Authorization"] == "Bearer msst_two"
