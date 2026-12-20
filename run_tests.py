"""Start 3 real processes, run reproducible integration tests, capture evidence."""
import json
from pathlib import Path
import subprocess
import socket
import sys
import time
from common import API, API_PORT, HOST, WORKER_PORTS, request, log

ROOT = Path(__file__).resolve().parent
LOGS = ROOT / "logs"
LOGS.mkdir(exist_ok=True)
BASE = {w: f"http://{HOST}:{p}" for w, p in WORKER_PORTS.items()}

# Refuse to start if any service port is already occupied; preserve previous evidence.
for port in (API_PORT, *WORKER_PORTS.values()):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind((HOST, port))
        except OSError as exc:
            raise SystemExit(f"Port {port} is unavailable: {exc}. Stop the other service and retry.")
processes = {}
handles = []
rows = []
test_output = (LOGS / "tests.jsonl").open("w", encoding="utf-8")


def evidence(test, event, **fields):
    line = json.dumps(dict(test=test, event=event, **fields), ensure_ascii=False)
    print(line, flush=True)
    test_output.write(line + "\n")
    test_output.flush()


def wait_for(predicate, timeout=12):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        try:
            value = predicate()
            if value:
                return value
        except OSError:
            pass
        time.sleep(0.08)
    raise AssertionError("Timed out waiting for expected state")


def get(base, path):
    code, body = request(base, "GET", path)
    assert code == 200, (code, body)
    return body


def post(base, path, payload, expected=200):
    code, body = request(base, "POST", path, payload)
    assert code == expected, (code, body)
    return body


def control(w, **kwargs):
    return post(BASE[w], "/control", kwargs)


def start(name, restart=False):
    path = LOGS / (("worker_" + name if name in BASE else "api") + ("_restart" if restart else "") + ".jsonl")
    handle = path.open("w", encoding="utf-8")
    handles.append(handle)
    args = ["api.py"] if name == "API" else ["worker.py", "--name", name, "--paused"]
    process = subprocess.Popen([sys.executable, "-u", *args], cwd=ROOT,
                               stdout=handle, stderr=subprocess.STDOUT)
    processes[name] = process
    def ready():
        if process.poll() is not None:
            raise AssertionError(f"{name} failed to start; check {path}")
        health = get(API if name == "API" else BASE[name], "/health")
        expected = "api" if name == "API" else "worker"
        assert isinstance(health, dict) and health.get("service") == expected and health.get("status") == "ok", f"Unexpected service at {name}: {health}"
        if name in BASE:
            assert health.get("worker") == name, health
        return health
    wait_for(ready, 8)


def stop(name):
    process = processes.pop(name)
    process.terminate()
    try:
        process.wait(3)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()


def add(text, duration=0.5):
    return post(API, "/tasks", {"text": text, "duration": duration}, 201)["task_id"]


def task(id):
    return get(API, "/tasks/" + id)


def leased(id, worker):
    return wait_for(lambda: (t if (t := task(id))["status"] == "leased" and t["worker"] == worker else None))


def done(id, worker, attempts):
    t = wait_for(lambda: (t if (t := task(id))["status"] == "completed" else None))
    assert (t["worker"], t["attempts"]) == (worker, attempts), t
    records = [r for r in get(API, "/results") if r["task_id"] == id]
    assert len(records) == 1 and records[0]["write_count"] == 1, records
    return t, records[0]


def run(name, expected, fn):
    evidence(name, "START", expected=expected)
    try:
        actual = fn()
        rows.append((name, expected, actual, "PASS"))
        evidence(name, "PASS", actual=actual)
    except Exception as exc:
        rows.append((name, expected, str(exc).replace("|", "/"), "FAIL"))
        evidence(name, "FAIL", error=repr(exc))
        raise


def normal1():
    a = add("check email")
    control("A", paused=False)
    t, r = done(a, "A", 1)
    assert r["result"] == "CHECK EMAIL"
    evidence("T1", "RESULT", task=t, record=r)
    control("A", paused=True)
    return "A completed CHECK EMAIL; attempts=1, records=1"


def normal2():
    a = add("prepare slides", 2)
    control("A", paused=False)
    leased(a, "A")
    b = add("review notes", 2)
    control("B", paused=False)
    leased(b, "B")
    assert task(a)["status"] == "leased"
    evidence("T2", "PARALLEL", a=task(a), b=task(b))
    for id, w, expected in [(a, "A", "PREPARE SLIDES"), (b, "B", "REVIEW NOTES")]:
        t, r = done(id, w, 1)
        assert r["result"] == expected
        evidence("T2", "RESULT", task=t, record=r)
    control("A", paused=True)
    control("B", paused=True)
    return "A and B held different leases concurrently; both results stored once"


def duplicate():
    status = wait_for(lambda: (s if (s := get(BASE["B"], "/status"))["current_task"] is None and s["last_response"] else None))
    submission = status["last_submission"]
    before = get(API, "/results")
    result = post(API, "/complete", submission)
    assert result["status"] == "duplicate"
    conflict = post(API, "/complete", {**submission, "result": "DIFFERENT"}, 409)
    after = get(API, "/results")
    assert after == before
    evidence("T3", "REPEATED_POST", submission=submission, response=result,
             conflicting_response=conflict, total_before=len(before), total_after=len(after))
    return f"HTTP 200 duplicate; HTTP 409 for conflicting result; {len(before)} total records unchanged"


def delay():
    control("A", extra_delay=7, paused=False)
    id = add("slow task", 0.5)
    evidence("T4", "LEASED_A", task=leased(id, "A"))
    control("B", paused=False)
    t, r = done(id, "B", 2)
    rejected = wait_for(lambda: (s if (s := get(BASE["A"], "/status"))["rejected"] >= 1 else None))
    assert rejected["last_response"]["http"] == 409
    evidence("T4", "REASSIGNED", task=t, record=r, old_response=rejected["last_response"])
    control("A", paused=True, extra_delay=0)
    control("B", paused=True)
    return "B completed attempt 2 after 5 s lease expiry; late A result rejected (409); one record"


def failure():
    id = add("recover stopped worker", 2)
    control("A", paused=False)
    evidence("T5", "BEFORE_STOP", task=leased(id, "A"))
    stop("A")
    evidence("T5", "PROCESS_TERMINATED", worker="A")
    try:
        request(BASE["A"], "GET", "/health", timeout=0.5)
    except OSError as exc:
        evidence("T5", "HEALTH_FAILED", error=str(exc))
    else:
        raise AssertionError("Worker A still responds")
    control("B", paused=False)
    t, r = done(id, "B", 2)
    evidence("T5", "REASSIGNED", task=t, record=r)
    control("B", paused=True)
    return "A process terminated and health failed; B completed attempt 2; one record"


def recovery():
    start("A", restart=True)
    id = add("back to normal")
    control("A", paused=False)
    t, r = done(id, "A", 1)
    evidence("T6", "RECOVERED", health=get(BASE["A"], "/health"), task=t, record=r)
    return "Restarted A responds to health and completes a new task on attempt 1"


def invalid():
    code, body = request(API, "POST", "/tasks", {"text": "", "duration": 100})
    assert code == 400
    assert request(API, "GET", "/tasks/unknown")[0] == 404
    code2, body2 = request(API, "POST", "/complete", dict(task_id="unknown", worker="A", lease_id="x", result="x"))
    assert code2 == 404
    evidence("T7", "ERRORS", invalid=body, unknown=body2)
    return "Invalid task returned 400; unknown task and result returned 404"


def write_report():
    lines = ["# Integration test report", "", "Actual results from executing `python run_tests.py`.",
             "The test runner starts real independent processes, uses HTTP, and terminates Worker A in T5.",
             "", "| Test | Expected result | Actual result | Status | Evidence |",
             "|---|---|---|---|---|"]
    for name, exp, act, status in rows:
        lines.append(f"| {name} | {exp} | {act} | {status} | [tests.jsonl](logs/tests.jsonl) ({name}) |")
    lines += ["", f"**Passed: {sum(r[3] == 'PASS' for r in rows)}/{len(rows)}.**",
              "", "Raw logs: [API](logs/api.jsonl), [Worker A](logs/worker_A.jsonl), "
              "[Worker B](logs/worker_B.jsonl), [restarted A](logs/worker_A_restart.jsonl).",
              "", "The guarantee applies to the stored result, not exactly-once execution. "
              "The API stores state in memory, so an API restart loses tasks and records.",
              "Re-run the tests on the defence computer and keep the resulting logs."]
    (ROOT / "test_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


try:
    start("API")
    start("A")
    start("B")
    run("T1", "One task processed and written once", normal1)
    run("T2", "Two workers process different tasks concurrently", normal2)
    run("T3", "Identical replay changes nothing; conflicting result rejected", duplicate)
    run("T4", "Expired lease is reassigned; late write rejected", delay)
    run("T5", "Stopped A loses lease; B completes task and writes once", failure)
    run("T6", "Restarted A processes a new task", recovery)
    run("T7", "Invalid and unknown requests return documented errors", invalid)
finally:
    for name in list(processes):
        stop(name)
    write_report()
    test_output.close()
