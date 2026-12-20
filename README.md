**мне помогал ии** (при подготовке кода, тестов, документации и презентации)

# Distributed Task Queue / To-Do List

**Distributed Systems Final Project**  
**Student:** Yerlanuly Abzal (individual project, permitted by lecturer according to student)  
**Repository:** https://github.com/llsuslik5-dev/finall  
**Final commit SHA:** run `git rev-parse HEAD` in the published repository (see submission checklist below).

## Goal

A small distributed system that keeps queued tasks available when a worker stops, and stores at most one accepted result for every `task_id`. Tasks are simple text to-do items; a worker processes a task by converting the text to uppercase after a configurable simulated processing time.

## Architecture

```text
               Client / CLI
                    |
                    | HTTP JSON: create, inspect
                    v
            +-------------------+
            | API :18080        |
            | Queue + results   |
            | Lease coordinator |
            +-------------------+
                ^           ^
                |           |
     claim/complete         claim/complete
                |           |
        +-------+--+     +--+-------+
        | Worker A |     | Worker B |
        | :18081   |     | :18082   |
        +----------+     +----------+
```

The three Python processes have independent memory and expose different HTTP ports. The CLI is only a client, not a fourth server. Workers communicate with the API over HTTP, never with each other. See [architecture and API contract](docs/architecture.md).

| Service | Port | Responsibilities | Own state |
|---|---:|---|---|
| API | 18080 | Accept tasks, grant and expire leases, store results | Tasks, lease tokens, results, attempt counts |
| Worker A | 18081 | Poll the API, process text, submit results | Current task, control settings, completion/rejection counters |
| Worker B | 18082 | Same independent role as A | Its own current task, settings, counters |

## Requirements

Functional:
1. Create a task with text and a processing duration (0–3 s).
2. List tasks, view a task by ID and list completed results.
3. Workers automatically claim, process and submit tasks.
4. Detect an expired lease and reassign the same task.
5. Ignore an identical repeated completion and reject stale/conflicting completion.

Testable properties:
- **Failover / liveness:** while API stays available, an expired task with bounded processing time is eligible for another active worker. T4 and T5 demonstrate reassignment.
- **At-most-one result / safety:** for each task_id, one accepted result record at most during an API process lifetime. T3, T4 and T5 check this.
- **Exclusive active lease:** the API serializes claim/complete under a lock, so only one current valid lease per task exists at a time. T2 demonstrates independent concurrent work.

## Run (Windows, macOS, Linux)

Requires Python 3.9+ (tested with Python 3.12) and, for publishing, Git. No pip packages, database or Docker are needed. If your system uses `python3` or `py` instead of `python`, substitute it in commands. All ports (18080, 18081, 18082) must be free. Defaults are defined in common.py. The tests check for occupied ports before starting and local HTTP calls bypass system proxies. Run every command from the project folder.

Open three terminals:

```bash
python api.py
```

```bash
python worker.py --name A
```

```bash
python worker.py --name B
```

Initial data: empty task and result dictionaries, both workers active. Every API restart resets the data. Use a fourth terminal as the client.

```bash
python ctl.py health
python ctl.py add "prepare slides" --duration 1
python ctl.py tasks
python ctl.py results
python ctl.py status A
python ctl.py status B
```

Wait a second or two before checking the result. A or B may receive the task when both are active.

## Mandatory demo (manual, deterministic assignment)

Stop the running three services with Ctrl+C and restart API. Start A normally and B **paused**:

```bash
python api.py
# Second terminal:
python worker.py --name A
# Third terminal:
python worker.py --name B --paused
```

In a fourth terminal, use:

```bash
python ctl.py delay A 20
python ctl.py add "recover my task" --duration 1
python ctl.py tasks
```

Verify task is `leased` to A. **Immediately terminate Worker A** by Ctrl+C in its terminal (the extra delay prevents a successful result before expiry; even if you take a little longer the task remains unfinished). Then run:

```bash
python ctl.py resume B
python ctl.py tasks
```

After about 5 seconds from the original lease and 1 second of processing, run:

```bash
python ctl.py tasks
python ctl.py results
python ctl.py repeat B
python ctl.py results
```

Expected: same task_id completed by B, attempts=2, one result with write_count=1. Repeat returns HTTP 200 with status duplicate; the results list does not change. Restart A with `python worker.py --name A` to demonstrate recovery. Pause B first if you want the next task assigned specifically to A and check `python ctl.py status A`.

## Automated tests and evidence

Stop all manually started servers before testing. Run:

```bash
python run_tests.py
```

This starts three real processes on ports 18080–18082, checks normal single/parallel processing, duplicate and conflicting messages, controlled delay, real worker termination, recovery and invalid input. It regenerates `test_report.md` and raw logs in `logs/`, then stops the services. A failure exits nonzero. The included logs are from an actual run in the development environment; run again on the defence machine.

## Mechanisms

- **Lease:** grant an exclusive lease for 5 seconds using a UUID token. Expiration is checked on request using the coordinator's monotonic clock. A subsequent claim can assign the same task_id with a new token and increment attempts.
- **Idempotent result write:** check result by task_id inside the lock. Accept only a current, unexpired matching lease. Identical replay of the winning submission returns the existing record with HTTP 200. Stale or conflicting completions receive HTTP 409. The worker may execute twice but only one result is recorded.

## Limitations

One computer; localhost HTTP, no authentication or TLS; in-memory state; API is a single coordinator and single point of failure; fixed lease duration with no renewal; worker names limited to A/B; no durable database, crash recovery of API, consensus or external-side-effect protection. Task creation is not idempotent: a repeated POST /tasks creates a new task. Expiration is lazy, checked on reads/claims/completions. The demo only guarantees the result stored by this API, not exactly-once computation or external effects.

## Submission and GitHub

Run `python publish.py` after checking the code and running tests. The script clones the configured repository to a separate folder, checks for collisions and publishes files in logical groups with separate commits. It never force-pushes, rewrites history, invents author identity or sets dates. It uses your normal Git configuration and authentication. See [publishing guide](docs/publishing.md).

After publication:
- Open the repository link and verify all files.
- Copy the final SHA printed by the script to the LMS submission (do not add it to a commit that would change the SHA).
- Confirm the mechanism choice / individual format at the checkpoint if required.
- Explain the full system and evidence at defence.
- Record your own real review, changes and testing as additional meaningful commits. The staged publication itself is not proof of independent work.

## Package

- `START_HERE_RU.md`: quick start in Russian.
- `api.py`, `queue_state.py`, `worker.py`, `common.py`, `ctl.py`: prototype.
- `run_tests.py`, `test_report.md`, `logs/`: tests and evidence.
- `docs/architecture.md`, `docs/checkpoint.md`, `team_tasks.md`: required documentation.
- `docs/defence_ru.md`: simple Russian defence guide.
- `presentation.pptx`: presentation (English).
- `publish.py`: staged Git publication script.

## Sources

Project topic and rubric supplied by the lecturer through the student; design uses course ideas (HTTP services, timeouts, retry/failure detection) from Labs 1–6. No exact earlier laboratory source file was provided or copied. The prototype uses Python's standard library (http.server, urllib.request, threading, uuid, subprocess and time). The included tests were executed in the development environment. The student should independently review, run, modify, and understand the system before submission. No external third-party code or assets were copied.
