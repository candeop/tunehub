# Fakenodo

Fakenodo is a small HTTP service that imitates the parts of the Zenodo API that
Tune Hub uses. It exists so development and automated tests can exercise the
Zenodo integration without a real Zenodo account, access token or network
dependency.

This document records why Fakenodo is a separate container instead of a Flask
feature, and how it is meant to be used.

## Why a separate container

The integration under test is an HTTP integration. Tune Hub sends requests to
`ZENODO_API_URL` and interprets Zenodo's status codes, response bodies, DOIs and
deposition identifiers. A fake that runs inside the same Flask process as the
application hides part of that contract: service discovery, proxying, timeouts,
container startup order and the difference between an external dependency and
application code.

### Option A: a Flask feature

A feature such as `app/features/fakenodo`, loaded through `features_dev`, would
be quick to scaffold and easy to drive from the Flask test client. It has real
drawbacks:

- `ZenodoService` would call the same Flask process that is handling the upload.
  This works only because the development server is threaded; it is not the
  boundary the production integration has.
- In-memory depositions disappear whenever the Flask reloader restarts the
  application.
- Fake API routes become part of the application surface in development.
- The fake is coupled to Flask, the application factory and, if it needs
  persistence, the application database.
- It cannot fail or restart independently from the application it is meant to
  imitate.

### Option B: a separate container

This is the chosen approach:

- The client is exercised across a real HTTP boundary.
- The service has its own lifecycle and state. Restarting it resets the fake
  data without touching the web container.
- No fake routes, models or feature registrations are added to the product.
- The same package can be started in a pytest fixture without Flask or
  MariaDB, so the DOI/version rules are cheap to test.
- It matches the DevOps responsibilities and container-based environments
  described in the project's Acta Fundacional.
- It is development-only: production Compose files and the production Zenodo
  configuration are untouched.

The trade-off is that development needs Docker Compose and the service must be
made reachable from both the web container and the browser. The web container
uses the Compose hostname `fakenodo`; browsers use the nginx path prefix
`/fakenodo/`. Both are handled by the development stack.

## Architecture

```text
Browser
  |-- /                     -> nginx -> web:5000
  |-- /fakenodo/records/... -> nginx -> fakenodo:8000
  |
web container
  |-- ZENODO_API_URL
  |   http://nginx/fakenodo/api/deposit/depositions
  `-------------------------> nginx -> fakenodo:8000/api/deposit/depositions
```

Only `ZENODO_API_URL` switches the application between Zenodo and Fakenodo.
There is no `FAKENODO_API_URL`, `USE_FAKENODO` or similar parallel variable.

## API

Fakenodo implements the endpoints the application calls today, plus the
metadata and new-version operations needed to model Zenodo's DOI rules:

| Method | Path | Response |
| --- | --- | --- |
| `GET` | `/api/deposit/depositions` | `200`, list of depositions |
| `POST` | `/api/deposit/depositions` | `201`, new draft with `id` and `conceptrecid` |
| `GET` | `/api/deposit/depositions/<id>` | `200`, deposition |
| `PUT` | `/api/deposit/depositions/<id>` | `200`, metadata updated; DOI unchanged |
| `DELETE` | `/api/deposit/depositions/<id>` | `204` |
| `POST` | `/api/deposit/depositions/<id>/files` | `201`, file recorded |
| `POST` | `/api/deposit/depositions/<id>/actions/publish` | `202`, published deposition with `doi` |
| `POST` | `/api/deposit/depositions/<id>/actions/newversion` | `201`, new draft version |
| `GET` | `/records/<id>` | `200`, simple HTML record page |

Access tokens are ignored. No token is required in development.

## DOI and version rules

Depositions belong to a concept family:

- Every deposition has a `conceptrecid` and a concept DOI shared by all of its
  versions.
- Publishing a draft mints the version DOI.
- Editing metadata through `PUT /<id>` updates the record in place and keeps
  the existing DOI.
- `POST /<id>/actions/newversion` creates a new draft linked to the same
  concept family.
- Publishing that draft mints a new version DOI. The concept DOI and
  `conceptrecid` stay the same.
- Files cannot be changed on a published deposition directly; a new version
  must be created first, as with Zenodo.

Fake DOIs use the reserved test prefix `10.5072/zenodo.<id>`.

## Running it

The normal development path is Docker Compose:

```bash
docker compose -f docker/docker-compose.dev.yml up -d --build
```

The development environment sets:

```dotenv
ZENODO_API_URL=http://nginx/fakenodo/api/deposit/depositions
```

To reset all fake depositions:

```bash
docker compose -f docker/docker-compose.dev.yml restart fakenodo
```

To use real Zenodo or the Zenodo sandbox again, override `ZENODO_API_URL` and
provide `ZENODO_ACCESS_TOKEN`. No application code changes are needed.

The service can also be run directly, which is what the pytest fixtures do:

```bash
python -m fakenodo --host 127.0.0.1 --port 8000
```

## State

The store is intentionally in memory and single-process. Fakenodo does not aim
to preserve data across restarts, to be highly available, or to be used outside
development and testing. Its purpose is to make Zenodo integration feedback
fast, deterministic and token-free.
