# Metric Sensei for Python

The official Python SDK for the two Metric Sensei APIs:

- the **Admin API** (`AdminClient`): clients, people, data sources, connections, tracking, billing views and
  the paid services' operations;
- the **API/MCP Gateway** (`GatewayClient`): a client's connected data, read through tools.

It is generated from the APIs' own contracts (Admin API 2026-12-28, gateway
2026-12-05), so every operation has a method with the same name, and it pins those versions
so an API change never surprises your code. Python 3.11 or newer; the only dependency is `requests` (`httpx` for the optional async clients).

## Install

The package is not on PyPI yet, so install it from this repository:

    pip install "metricsensei @ git+https://github.com/Mycrom-Systems/metricsensei-python@v2026.1228.2"

## Five-minute quickstart

1. **Create a key.** Sign in to the admin page, open your account menu (your picture at the top right),
   choose **API Keys**, then **Create API key**. Copy its key ID (`msk_u_...`) and secret: the secret is shown only once.

2. **Make a call** (with the key in `METRICSENSEI_KEY_ID` and `METRICSENSEI_SECRET`, `MetricSensei()` finds
   it by itself).

   ```python
   import os
   from metricsensei import MetricSensei

   ms = MetricSensei(key_id=os.environ["METRICSENSEI_KEY_ID"], secret=os.environ["METRICSENSEI_SECRET"])
   print(ms.admin.get_my_access())  # your clients, your role in each, the token you called with

   for client in ms.admin.iter_clients(fields="client,name"):
       print(client["client"], client["name"])
   ```

3. **Read a client's data.** The Admin API sets things up; the gateway reads a client's data. The same key
   works on both: on the gateway, name the client.

   ```python
   acme = ms.for_client("acme")

   for connection in acme.gateway.iter_connections():  # what is connected
       print(connection)

   found = acme.gateway.search_tools(query="search console top queries")  # which tools read it
   print(acme.gateway.describe_tool("list_connections"))  # what one takes

   answer = acme.gateway.call_tool("list_connections", {})  # run any tool by name: the answer is the data
   ```

## What the SDK does for you

- **Sign-in with a key.** `key_id=` + `secret=`: the SDK swaps the secret at `/oauth/token` (OAuth 2.0 client
  credentials) for a token that lasts 15 to 60 minutes, keeps it in memory, renews it a minute before it runs
  out and once more if the API says it is no longer valid, then tries the call again. The secret only ever goes
  to `/oauth/token`, and `repr()` never shows it. Both APIs share one token, across threads and async tasks.
- **Signed requests.** `sign_requests=True` signs every request instead (Signature Version 4, service and
  region `metricsensei`), so no reusable token travels at all. Every try is
  signed again, and a signature the API saw already is signed again once. A key made before signing existed
  must be rotated once first.
- **Other ways in.** `token=` takes a short-lived `msst_...` token or an OAuth access token (or a function
  returning a fresh one for each call). A retired credential is answered `401 key_retired`. The gateway also
  gets `Metric-Sensei-Client` from `client=` (a key limited to one client may leave it out).
- **Versions.** Each client sends `Metric-Sensei-Version` with the version this SDK was generated for.
  `version="2026-12-28"` pins a version explicitly, `version=None` follows the latest. Each API lists
  the versions it still serves at `/versions` (for example https://api.metricsensei.com/versions).
- **Errors.** Every failure is an `ApiError` with the API's own fields: `code`, `message`, `request_id`,
  `field`, `retryable`, `provider_status`, and `status`. Subclasses name the common ones
  (`NotFoundError`, `PermissionDeniedError`, `RateLimitError` ...).

  ```python
  from metricsensei import ApiError

  try:
      ms.admin.get_client("nope")
  except ApiError as error:
      print(error.code, error.message, error.request_id)
  ```
- **Paging.** Every list takes `limit` and `cursor` and answers `next_cursor` and `has_more`. Each list
  also has an `iter_...` method that walks all pages: `ms.admin.iter_clients()`.
- **Safe retries.** Creates and sends carry an `Idempotency-Key` (yours, via `idempotency_key=`, or a new
  one), the same on every try, so a retry is never done twice. Calls are tried again (twice by default,
  `max_retries=`) after an error marked `retryable`, a `429` (waiting for `Retry-After`) or a `502`/`503`/`504`.
- **Background work.** Operations that start work which finishes later answer a `job`. Wait for it:

  ```python
  started = ms.admin.run_report("acme", "weekly")  # {"job": {"id", "status", "status_url", ...}}
  job = ms.admin.wait_for_job(started)  # polls until done; raises JobFailedError
  result = ms.admin.job_result(job)
  ```
- **Leaving things out.** Optional arguments default to `NOT_GIVEN` and are left out of the request. `None`
  is sent as JSON `null` where a field takes it.
- **Types.** Answers and arguments are typed with `TypedDict` (`metricsensei.admin_types`,
  `metricsensei.gateway_types`); at run time they are plain dicts. The package passes `mypy --strict`.

## Async

The same two APIs with `await`, for asyncio code. Install the extra (it adds `httpx`):

    pip install "metricsensei[async] @ git+https://github.com/Mycrom-Systems/metricsensei-python@v2026.1228.2"

```python
import asyncio
import os

from metricsensei.aio import AsyncMetricSensei


async def main():
    async with AsyncMetricSensei(os.environ["MS_TOKEN"], client="acme") as ms:
        print(await ms.admin.get_my_access())
        async for client in ms.admin.iter_clients():
            print(client["client"])
        print(await ms.gateway.call_tool("list_connections", {}))


asyncio.run(main())
```

`AsyncAdminClient` and `AsyncGatewayClient` have every method of the blocking clients, with the same names
and arguments. Each one is awaited (`wait_for_job` and `job_result` too), and each `iter_...` is walked with
`async for`. Errors, retries, idempotency keys and versions work the same way. `async with` (or
`await ms.aclose()`) closes the connections.

## Other addresses

    MetricSensei(key_id=key_id, secret=secret, admin_url="https://api.stage.metricsensei.com",
                 gateway_url="https://gateway.api.stage.metricsensei.com")

## Tests

    pip install -e ".[dev]" && pytest

The tests use a fake transport; they never call the APIs.

## Without an SDK

Both APIs answer plain HTTPS, so anything that sends a request works. With curl (7.75 or later signs the
request itself, no token to keep):

```sh
curl -s https://api.metricsensei.com/me --aws-sigv4 "aws:amz:metricsensei:metricsensei" --user "$METRICSENSEI_KEY_ID:$METRICSENSEI_SECRET"
curl -s https://gateway.api.metricsensei.com/connections --aws-sigv4 "aws:amz:metricsensei:metricsensei" \
  --user "$METRICSENSEI_KEY_ID:$METRICSENSEI_SECRET" -H "Metric-Sensei-Client: acme"
```

Postman: import https://api.metricsensei.com/docs/postman.json (Admin API) and https://gateway.api.metricsensei.com/docs/postman.json
(gateway). Each collection signs in with your key by itself.

## Changes

[CHANGELOG.md](CHANGELOG.md) lists what changed in each API version, newest first. It is made from the same
change notes the APIs serve at `/versions`.

## Reference

Every operation, argument and answer: https://api.metricsensei.com/docs (Admin API) and https://gateway.api.metricsensei.com/docs (gateway).

The SDKs for Python, JavaScript and TypeScript, Go, PHP, Java and .NET are made by one generator from the same
contracts and published together, with the same version number, after each release of the APIs. This package
is generated; changes belong in the generator, not in these files.
