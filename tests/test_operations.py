"""Every generated method, called once: it must send its operation's method, address and arguments.

``operations.json`` (written by the generator beside this file) lists each operation of both APIs with a
made-up value for every argument.
"""

from __future__ import annotations

import inspect
import json
from pathlib import Path

import pytest
from conftest import FakeTransport
from metricsensei import AdminClient, GatewayClient

OPERATIONS = json.loads((Path(__file__).parent / "operations.json").read_text(encoding="utf-8"))
CLIENTS = {"admin": AdminClient, "gateway": GatewayClient}
CASES = [(api, entry) for api in ("admin", "gateway") for entry in OPERATIONS[api]]


def expected_query(value) -> str:
    """A query value as the client spells it on the wire."""
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


@pytest.mark.parametrize(("api", "entry"), CASES, ids=[f"{api}.{entry['name']}" for api, entry in CASES])
def test_method_sends_its_operation(api, entry):
    transport = FakeTransport()
    if entry.get("no_content"):
        transport.reply(204, None)
    client = CLIENTS[api]("msst_test", client="acme", transport=transport)
    arguments = {a["arg"]: a["sample"] for a in entry["args"]}
    answer = getattr(client, entry["name"])(**arguments)
    assert len(transport.sent) == 1
    sent = transport.sent[0]
    if "tool" in entry:
        # A gateway tool's typed helper: the arguments are the body of POST /tools/<tool>.
        assert (sent.method, sent.url) == ("POST", f"{client.base_url}/tools/{entry['tool']}")
        assert sent.json == {a["wire"]: a["sample"] for a in entry["args"]}
        return
    path = entry["path"]
    for a in entry["args"]:
        if a["where"] == "path":
            path = path.replace("{" + a["wire"] + "}", a["sample"])
    assert sent.method == entry["method"]
    assert sent.url == client.base_url + path
    assert sent.query == {a["wire"]: expected_query(a["sample"]) for a in entry["args"] if a["where"] == "query"}
    for a in entry["args"]:
        if a["where"] == "header":
            assert sent.headers[a["wire"]] == str(a["sample"])
    whole = [a for a in entry["args"] if a["where"] == "body_whole"]
    fields = {a["wire"]: a["sample"] for a in entry["args"] if a["where"] == "body"}
    extra = [a for a in entry["args"] if a["where"] == "body_extra"]
    if whole:
        assert sent.json == whole[0]["sample"]
    elif fields or extra:
        assert sent.json == {**(extra[0]["sample"] if extra else {}), **fields}
    else:
        assert sent.body is None
    assert ("Idempotency-Key" in sent.headers) == entry["takes_key"]
    assert answer is None if entry.get("no_content") else answer == {}


@pytest.mark.parametrize(("api", "entry"), [c for c in CASES if "iterator" in c[1]],
                         ids=[f"{api}.{e['iterator']}" for api, e in CASES if "iterator" in e])  # fmt: skip
def test_list_has_an_iterator_that_follows_the_cursor(api, entry):
    transport = FakeTransport()
    key = entry.get("list_key") or "items"
    transport.reply(200, {key: [1, 2], "next_cursor": "next-page", "has_more": True})
    transport.reply(200, {key: [3], "next_cursor": None, "has_more": False})
    client = CLIENTS[api]("msst_test", client="acme", transport=transport)
    arguments = {a["arg"]: a["sample"] for a in entry["args"] if a["wire"] != "cursor"}
    assert list(getattr(client, entry["iterator"])(**arguments)) == [1, 2, 3]
    second = transport.sent[1]
    cursor = second.json["cursor"] if "tool" in entry else second.query["cursor"]
    assert cursor == "next-page"


def test_no_method_is_missing_from_the_list():
    """Every public method of a client is an operation, an iterator, or one of the shared helpers."""
    shared = {"wait_for_job", "job_result", "call_tool"}
    for api, kind in CLIENTS.items():
        known = {e["name"] for e in OPERATIONS[api]} | {e["iterator"] for e in OPERATIONS[api] if "iterator" in e}
        methods = {name for name, _ in inspect.getmembers(kind, inspect.isfunction) if not name.startswith("_")}
        assert methods - shared == known
