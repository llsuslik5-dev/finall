# Architecture and HTTP contract

## Service diagram

```mermaid
flowchart LR
    C[CLI / client] -->|POST tasks / GET tasks and results| API[API :18080\nQueue + result map + lease lock]
    A[Worker A :18081\nIndependent local state] -->|POST claim / complete| API
    B[Worker B :18082\nIndependent local state] -->|POST claim / complete| API
    C -->|GET status / POST control| A
    C -->|GET status / POST control| B
```

Both workers have identical logic but separate process memory, identity and network port. The API is authoritative. All calls use JSON over HTTP on 127.0.0.1.

## API table

| Service | Method and path | Request body | Success response | Errors |
|---|---|---|---|---|
| API | GET /health | none | 200 {service,status,lease_seconds} | — |
| API | POST /tasks | {text:"example",duration:1} | 201 task object (pending, task_id) | 400 invalid_request |
| API | GET /tasks | none | 200 array of task objects | — |
| API | GET /tasks/{task_id} | none | 200 task object | 404 task_not_found |
| API | GET /results | none | 200 array of result objects | — |
| API | POST /claim | {worker:"A"} | 200 task + lease_id, lease_seconds; 204 empty if none | 400 invalid_request |
| API | POST /complete | {task_id,worker,lease_id,result} | 201 {status:"stored",record}; 200 {status:"duplicate",record} | 400 invalid_request, 404 task_not_found, 409 stale_lease or already_completed |
| Workers | GET /health | none | 200 {service,worker,status} | — |
| Workers | GET /status | none | 200 local state | — |
| Workers | POST /control | {paused:true} and/or {extra_delay:7} | 200 updated local state | 400 invalid_request |

Unknown supported-method path: 404 not_found. HTTP transport failure is handled as a retry in the worker. Pausing stops new claims, not work already in progress. The extra delay applies to tasks started after setting it. Duration is optional and defaults to 1 second. Worker control operates only on the indicated process.

## Example messages

Create:
```json
{"text":"read notes","duration":1}
```
Response fields: task_id (UUID), text, duration, status, worker (null/A/B), attempts. States are pending, leased, completed. The claim response also includes a unique lease_id and lease_seconds=5.

Completion:
```json
{"task_id":"<UUID from claim>","worker":"A","lease_id":"<UUID from claim>","result":"READ NOTES"}
```

Result record has task_id, worker, lease_id, result and write_count=1. Read endpoints return the actual stored results. Error example: `{"error":"stale_lease"}`.

## Lease state machine

```mermaid
stateDiagram-v2
    [*] --> pending: task created
    pending --> leased: claim (token, 5 s)
    leased --> pending: deadline reached
    leased --> completed: matching valid completion
    completed --> completed: identical replay (no write)
```

1. The API holds a thread lock during all state changes.
2. Before a claim or completion, it expires leases whose monotonic deadline has passed.
3. A worker obtains a new token and increments attempts on every grant.
4. A completion is accepted only while the submitted lease is still current and valid.
5. Result check, insert, and completion state transition are performed within the same lock.
6. A replay of the winning result returns its existing record without an additional insertion; stale or conflicting results cannot overwrite it.

### Property scope

At most one committed result per task_id per coordinator lifetime, not exactly-once execution. Failover assumes the API remains available, another worker is active, and processing plus network overhead fits within the lease. A slow task may be executed again after lease expiration, which is why the computation is deliberately free of external side effects.
