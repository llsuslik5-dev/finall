"""Coordinator state and atomic lease/result operations."""
import threading
import time
import uuid
from common import log

LEASE_SECONDS = 5.0


class QueueState:
    def __init__(self):
        self.lock = threading.RLock()
        self.tasks = {}
        self.results = {}

    def expire(self):
        # Called only while holding the lock. A lease expires on coordinator time.
        now = time.monotonic()
        for task in self.tasks.values():
            if task["status"] == "leased" and now >= task["deadline"]:
                log("LEASE_EXPIRED", task_id=task["task_id"], worker=task["worker"],
                    attempt=task["attempts"])
                task.update(status="pending", worker=None, lease_id=None, deadline=None)

    @staticmethod
    def public(task):
        return {k: v for k, v in task.items() if k not in ("deadline", "lease_id")}

    def create(self, text, duration):
        with self.lock:
            task_id = str(uuid.uuid4())
            task = dict(task_id=task_id, text=text, duration=duration, status="pending",
                        worker=None, attempts=0, deadline=None, lease_id=None)
            self.tasks[task_id] = task
            log("TASK_CREATED", task_id=task_id, text=text, duration=duration)
            return self.public(task)

    def claim(self, worker):
        with self.lock:
            self.expire()
            # Only one active lease per worker identity.
            if any(t["status"] == "leased" and t["worker"] == worker
                   for t in self.tasks.values()):
                return None
            for task in self.tasks.values():
                if task["status"] == "pending":
                    task.update(status="leased", worker=worker,
                                lease_id=str(uuid.uuid4()),
                                deadline=time.monotonic() + LEASE_SECONDS)
                    task["attempts"] += 1
                    log("LEASE_GRANTED", task_id=task["task_id"], worker=worker,
                        attempt=task["attempts"], lease_id=task["lease_id"],
                        lease_seconds=LEASE_SECONDS)
                    return {**self.public(task), "lease_id": task["lease_id"],
                            "lease_seconds": LEASE_SECONDS}
            return None

    def complete(self, task_id, worker, lease_id, result):
        with self.lock:
            self.expire()
            task = self.tasks.get(task_id)
            if task is None:
                return 404, {"error": "task_not_found"}
            saved = self.results.get(task_id)
            if saved is not None:
                if (saved["worker"], saved["lease_id"], saved["result"]) == (worker, lease_id, result):
                    log("DUPLICATE_IGNORED", task_id=task_id, worker=worker)
                    return 200, {"status": "duplicate", "record": saved.copy()}
                log("RESULT_REJECTED", task_id=task_id, worker=worker, reason="already_completed")
                return 409, {"error": "already_completed"}
            if (task["status"], task["worker"], task["lease_id"]) != ("leased", worker, lease_id):
                log("RESULT_REJECTED", task_id=task_id, worker=worker, reason="stale_lease")
                return 409, {"error": "stale_lease"}
            # Lock makes check + insert + task transition atomic.
            record = dict(task_id=task_id, worker=worker, lease_id=lease_id,
                          result=result, write_count=1)
            self.results[task_id] = record
            task.update(status="completed", deadline=None)
            log("RESULT_WRITTEN", **record)
            return 201, {"status": "stored", "record": record.copy()}

    def read_tasks(self):
        with self.lock:
            self.expire()
            return [self.public(t) for t in self.tasks.values()]

    def read_task(self, task_id):
        with self.lock:
            self.expire()
            task = self.tasks.get(task_id)
            return self.public(task) if task is not None else None

    def read_results(self):
        with self.lock:
            return [r.copy() for r in self.results.values()]
