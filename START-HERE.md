# Start here

This is the Metric Sensei SDK for Python, version 2026.1205.12 (Admin API 2026-12-03, gateway
2026-12-05). Read this before changing anything.

## Every file here is generated
The platform's SDK generator writes this whole repository from the two APIs' published contracts at each
platform release, and removes any file it didn't write. An edit made here is lost at the next release: change the
generator instead (its templates are shared by all six SDKs, so a change to one language is made to all six).

## Tests

    pip install -e ".[dev]" && pytest

They use a fake network and never call the APIs. `.github/workflows/test.yml` runs them on every push.

## Releases
A `v<version>` tag publishes the package (`.github/workflows/publish.yml`, which runs the tests first). Tags are
made by the platform's release, never by hand. `README.md` is the user guide; `CHANGELOG.md` lists
what each version changed.
