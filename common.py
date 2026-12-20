"""Small HTTP helpers shared by the three independent processes."""
import json
import urllib.request
import urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from datetime import datetime, timezone

HOST = "127.0.0.1"
API_PORT = 18080
WORKER_PORTS = {"A": 18081, "B": 18082}
API = f"http://{HOST}:{API_PORT}"
# Localhost traffic must not be sent through a system HTTP proxy.
LOCAL_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def log(event, **fields):
    print(json.dumps({"time": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
                      "event": event, **fields}, ensure_ascii=False), flush=True)


def request(base, method, path, data=None, timeout=2):
    body = None if data is None else json.dumps(data).encode()
    req = urllib.request.Request(base + path, data=body, method=method,
                                 headers={"Content-Type": "application/json"})
    try:
        response = LOCAL_OPENER.open(req, timeout=timeout)
    except urllib.error.HTTPError as exc:
        response = exc
    with response:
        raw = response.read()
        return response.code, json.loads(raw) if raw else None


class JSONHandler(BaseHTTPRequestHandler):
    def reply(self, status, data=None):
        body = b"" if data is None else json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def body(self):
        size = int(self.headers.get("Content-Length", "0"))
        if not 0 < size <= 65536:
            raise ValueError("Expected JSON body (1..65536 bytes)")
        value = json.loads(self.rfile.read(size))
        if not isinstance(value, dict):
            raise ValueError("Expected JSON object")
        return value

    def log_message(self, fmt, *args):
        pass  # domain events are logged explicitly


def serve(handler, port):
    server = ThreadingHTTPServer((HOST, port), handler)
    server.serve_forever()
