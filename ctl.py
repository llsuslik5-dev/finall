"""Cross-platform CLI to demonstrate the HTTP contract."""
import argparse
import json
from common import API, HOST, WORKER_PORTS, request

p = argparse.ArgumentParser()
s = p.add_subparsers(dest="command", required=True)
c = s.add_parser("add")
c.add_argument("text")
c.add_argument("--duration", type=float, default=1)
s.add_parser("tasks")
s.add_parser("results")
s.add_parser("health")
for command in ("status", "pause", "resume", "delay", "repeat"):
    sub = s.add_parser(command)
    sub.add_argument("worker", choices=["A", "B"])
    if command == "delay":
        sub.add_argument("seconds", type=float)

a = p.parse_args()
if a.command == "add":
    code, body = request(API, "POST", "/tasks", {"text": a.text, "duration": a.duration})
elif a.command in ("tasks", "results", "health"):
    code, body = request(API, "GET", "/" + a.command)
else:
    base = f"http://{HOST}:{WORKER_PORTS[a.worker]}"
    if a.command == "status":
        code, body = request(base, "GET", "/status")
    elif a.command == "repeat":
        _, status = request(base, "GET", "/status")
        if not status["last_submission"]:
            p.error("worker has no previous submission")
        code, body = request(API, "POST", "/complete", status["last_submission"])
    else:
        payload = {"extra_delay": a.seconds} if a.command == "delay" else {"paused": a.command == "pause"}
        code, body = request(base, "POST", "/control", payload)
print(f"HTTP {code}")
print(json.dumps(body, indent=2, ensure_ascii=False))
