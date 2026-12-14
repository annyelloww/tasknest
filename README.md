# TaskNest

TaskNest is a multi-tenant work request tracker built for Practical Works 5 and 6 in Cloud Computing. A library and a research institute share one FastAPI application and SQLite database. Each organisation can create, list, retrieve, close, and reopen its own requests.

The server identifies the organisation from a verified bearer token. Attempts to read or update another organisation’s request return HTTP 404. Creating or reopening a request uses one active slot, and closing a request frees one. An attempt to exceed the plan limit returns HTTP 403.

| Tenant | Organisation | Plan | Active request limit | Demo bearer token |
| --- | --- | --- | ---: | --- |
| A | Library | Free | 3 | `tasknest-library-demo` |
| B | Research Institute | Pro | 10 | `tasknest-institute-demo` |

## Run locally

Run these commands from the repository directory on a machine with Docker installed.

```bash
docker build -t tasknest:local .
docker run --rm --name tasknest-demo -p 127.0.0.1:8000:8000 tasknest:local
```

Wait for Uvicorn to report `Application startup complete`. On startup, TaskNest creates the SQLite database and sets up both demo tenants. A fresh container starts with no requests. The [interactive API documentation](http://127.0.0.1:8000/docs) is available on the machine running Docker.

## Run the acceptance checks

Open a second terminal in the repository directory. Run the checks with Python 3 before creating any requests manually.

```bash
python3 acceptance.py
```

The script saves the requests, responses, and expected and actual results to `evidence/acceptance.md`. To repeat the checks, stop the container and run the same `docker run` command to start with an empty database.

## Verified results

All three checks passed on an Ubuntu VM in VMware on 4 December 2026.

| Check | Observed result |
| --- | --- |
| Normal use | Both tenants created, listed, retrieved, and closed their own requests. Each list contained only its tenant’s request. |
| Tenant isolation | A received HTTP 404 when trying to read and update B’s request. B retrieved the same unchanged record afterwards. |
| Plan limit | A’s fourth creation attempt returned HTTP 403 and its list stayed unchanged at three active requests. B’s fourth creation returned HTTP 201 and B reached four active requests. |

## Try the API with curl

Start a fresh container for this example. Create a request as the library, then list requests as each tenant. Only the library’s list will contain the new request.

```bash
curl -i -X POST http://127.0.0.1:8000/requests \
  -H 'Authorization: Bearer tasknest-library-demo' \
  -H 'Content-Type: application/json' \
  -d '{"title":"Repair reading room lamp"}'

curl -i http://127.0.0.1:8000/requests \
  -H 'Authorization: Bearer tasknest-library-demo'

curl -i http://127.0.0.1:8000/requests \
  -H 'Authorization: Bearer tasknest-institute-demo'
```

See the [design brief](DESIGN-BRIEF.md) for the architecture diagram, plan rules, and acceptance criteria.


## Backup and recovery

See [Practical Works 7–8](BACKUP-RECOVERY.md) for reproduction instructions.