# Practical Work 5 TaskNest Design Brief

## Service idea

TaskNest is a shared service for tracking internal work requests. A public library uses it for facilities and equipment requests, while a research institute uses it for laboratory and office support. Staff at both organisations need a reliable way to log work, find outstanding requests, and mark completed work. An organisation can pay for the Pro plan to keep more requests active at the same time.

## Workflow and records

A staff member submits a request with a title and an optional description. TaskNest saves it as active and returns its ID. Staff can list their organisation’s requests, retrieve a request by ID, and close it when the work is done. A closed request can be reopened if the organisation has an available slot.

| HTTP action | Purpose |
| --- | --- |
| `POST /requests` | Create an active request |
| `GET /requests` | List the caller’s requests |
| `GET /requests/{id}` | Retrieve a request by ID |
| `PATCH /requests/{id}/status` | Close or reopen a request |

SQLite stores each tenant’s ID, organisation name, plan, and token digest. Each request stores its ID, owning tenant ID, title, description, and status.

## Architecture and tenant isolation

```text
Library (Free)           -- token A --> Shared FastAPI app
Research Institute (Pro) -- token B --> Shared FastAPI app

Shared FastAPI app --> Shared SQLite database (tenants, requests)
```

A tenant is a customer organisation with its own data. FastAPI verifies the bearer token against the stored token digest and uses the associated tenant ID for the request. The server assigns ownership on creation and uses that tenant ID for every lookup, list, status update, and quota count. A cross-tenant read or update returns HTTP 404. Missing or invalid credentials return HTTP 401.

## Plans and quota

| Organisation | Plan | Maximum active requests |
| --- | --- | ---: |
| Library (A) | Free | 3 |
| Research Institute (B) | Pro | 10 |

Creating or reopening a request uses one active slot. Closing a request frees a slot, and setting the same status again has no effect on usage. The server checks the tenant’s active request count and performs the write within the same SQLite transaction. If the tenant is already at its limit, the server returns HTTP 403 with the plan’s active request limit and leaves the stored records unchanged.

## Acceptance checks

| Check | Starting conditions | Action | Expected result |
| --- | --- | --- | --- |
| Normal use | Both test tenants have valid tokens and no requests. | Each tenant creates, lists, retrieves, and closes its own request. | Both receive HTTP 201 on creation and HTTP 200 on listing, retrieval, and closing. Each list contains only its own request, and both requests end closed. |
| Tenant isolation | B has created an active request and retrieved its original state. | A attempts to retrieve and close B’s request. B then retrieves it again. | Both of A’s requests return HTTP 404. B receives HTTP 200 and the complete record matches its original state. |
| Plan limit | Both tenants have zero active requests. | Create three requests for each tenant, then attempt a fourth for each. Compare A’s list before and after the rejection and count B’s active requests. | A’s first three creations return HTTP 201. Its fourth returns HTTP 403 and its list stays unchanged. B’s fourth returns HTTP 201 and B reaches four active requests. |