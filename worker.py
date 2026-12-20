"""One worker process. Run twice with different identities and ports."""
import argparse
import threading
import time
from common import API, WORKER_PORTS, JSONHandler, request, serve, log


class Worker:
    def __init__(self, name, paused=False):
        self.name = name
        self.lock = threading.Lock()
        self.state = dict(worker=name, paused=paused, extra_delay=0, current_task=None,
                          completed=0, rejected=0, last_submission=None, last_response=None,
                          last_error=None)

    def snapshot(self):
        with self.lock:
            return self.state.copy()

    def update(self, **values):
        with self.lock:
            self.state.update(values)

    def loop(self):
        while True:
            if self.snapshot()["paused"]:
                time.sleep(0.15)
                continue
            try:
                code, task = request(API, "POST", "/claim", {"worker": self.name})
                if code == 204:
                    time.sleep(0.15)
                    continue
                if code != 200:
                    raise RuntimeError(f"claim returned {code}: {task}")
                self.update(current_task=task["task_id"], last_error=None)
                delay = self.snapshot()["extra_delay"]
                log("TASK_STARTED", worker=self.name, task_id=task["task_id"],
                    attempt=task["attempts"], extra_delay=delay)
                time.sleep(task["duration"] + delay)
                # A real but intentionally simple, deterministic operation.
                submission = dict(task_id=task["task_id"], worker=self.name,
                                  lease_id=task["lease_id"], result=task["text"].upper())
                self.update(last_submission=submission)
                # Retry identical POST on transport failure; server deduplicates.
                while True:
                    try:
                        code, response = request(API, "POST", "/complete", submission)
                        break
                    except (OSError, TimeoutError):
                        log("COMPLETE_RETRY", worker=self.name, task_id=task["task_id"])
                        time.sleep(0.3)
                self.update(last_response={"http": code, "body": response})
                with self.lock:
                    key = "completed" if code in (200, 201) else "rejected"
                    self.state[key] += 1
                log("COMPLETE_RESPONSE", worker=self.name, task_id=task["task_id"],
                    http=code, response=response)
            except (OSError, RuntimeError) as exc:
                self.update(last_error=str(exc))
                log("API_UNAVAILABLE", worker=self.name, error=str(exc))
                time.sleep(0.5)
            finally:
                self.update(current_task=None)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--name", required=True, choices=["A", "B"])
    parser.add_argument("--paused", action="store_true")
    args = parser.parse_args()
    worker = Worker(args.name, args.paused)
    port = WORKER_PORTS[args.name]

    class Handler(JSONHandler):
        def do_GET(self):
            if self.path == "/health":
                self.reply(200, {"service": "worker", "worker": args.name, "status": "ok"})
            elif self.path == "/status":
                self.reply(200, worker.snapshot())
            else:
                self.reply(404, {"error": "not_found"})

        def do_POST(self):
            if self.path != "/control":
                self.reply(404, {"error": "not_found"})
                return
            try:
                data = self.body()
                if not data or set(data) - {"paused", "extra_delay"}:
                    raise ValueError("Use paused and/or extra_delay")
                if "paused" in data and type(data["paused"]) is not bool:
                    raise ValueError("paused must be boolean")
                if "extra_delay" in data and (type(data["extra_delay"]) not in (int, float)
                                              or not 0 <= data["extra_delay"] <= 30):
                    raise ValueError("extra_delay must be 0..30 seconds")
                worker.update(**data)
                log("CONTROL_UPDATED", worker=args.name, **data)
                self.reply(200, worker.snapshot())
            except (ValueError, UnicodeError) as exc:
                self.reply(400, {"error": "invalid_request", "detail": str(exc)})

    log("WORKER_STARTED", worker=args.name, port=port, paused=args.paused)
    threading.Thread(target=worker.loop, daemon=True).start()
    serve(Handler, port)


if __name__ == "__main__":
    main()
