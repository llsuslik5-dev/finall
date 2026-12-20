"""HTTP API and central queue coordinator, port 18080."""
from urllib.parse import urlparse
from common import API_PORT, JSONHandler, serve, log
from queue_state import QueueState, LEASE_SECONDS

STATE = QueueState()
WORKERS = {"A", "B"}


class APIHandler(JSONHandler):
    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/health":
            self.reply(200, {"service": "api", "status": "ok", "lease_seconds": LEASE_SECONDS})
        elif path == "/tasks":
            self.reply(200, STATE.read_tasks())
        elif path.startswith("/tasks/"):
            task = STATE.read_task(path.split("/")[-1])
            self.reply(200, task) if task else self.reply(404, {"error": "task_not_found"})
        elif path == "/results":
            self.reply(200, STATE.read_results())
        else:
            self.reply(404, {"error": "not_found"})

    def do_POST(self):
        path = urlparse(self.path).path
        try:
            data = self.body()
            if path == "/tasks":
                text = data.get("text")
                duration = data.get("duration", 1)
                if not isinstance(text, str) or not text.strip() or len(text) > 500:
                    raise ValueError("text must have 1..500 characters")
                if type(duration) not in (int, float) or not 0 <= duration <= 3:
                    raise ValueError("duration must be 0..3 seconds")
                self.reply(201, STATE.create(text.strip(), duration))
            elif path == "/claim":
                worker = data.get("worker")
                if not isinstance(worker, str) or worker not in WORKERS:
                    raise ValueError("worker must be A or B")
                task = STATE.claim(worker)
                self.reply(200, task) if task else self.reply(204)
            elif path == "/complete":
                worker = data.get("worker")
                if not isinstance(worker, str) or worker not in WORKERS or not all(
                    isinstance(data.get(k), str) and data[k] for k in ("task_id", "lease_id", "result")
                ):
                    raise ValueError("worker, task_id, lease_id and result are required")
                self.reply(*STATE.complete(data["task_id"], worker, data["lease_id"], data["result"]))
            else:
                self.reply(404, {"error": "not_found"})
        except (ValueError, UnicodeError) as exc:
            self.reply(400, {"error": "invalid_request", "detail": str(exc)})


if __name__ == "__main__":
    log("API_STARTED", port=API_PORT, lease_seconds=LEASE_SECONDS)
    serve(APIHandler, API_PORT)
