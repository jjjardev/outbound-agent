"""FlareSolverr fallback: challenge detection, endpoint order, final URL (D124)."""
import contextlib
import http.server
import importlib.util
import json
import socket
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "outbound_agent", ROOT / "outbound_agent.py")
oa = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(oa)


class _Challenge(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        body = b"<html><title>Just a moment...</title></html>"
        self.send_response(403)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class _Solver(http.server.BaseHTTPRequestHandler):
    seen = []
    solution = {"response": "<html>solved page</html>"}

    def log_message(self, *args):
        pass

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        payload = json.loads(self.rfile.read(length) or b"{}")
        type(self).seen.append(payload)
        solution = dict(type(self).solution)
        solution.setdefault("url", payload.get("url"))
        body = json.dumps({"status": "ok", "solution": solution}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@contextlib.contextmanager
def serve(handler):
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{srv.server_address[1]}"
    finally:
        srv.shutdown()
        srv.server_close()


@pytest.fixture(autouse=True)
def _reset_solver():
    _Solver.seen = []
    _Solver.solution = {"response": "<html>solved page</html>"}
    yield


@pytest.fixture(autouse=True)
def _loopback_allowed(monkeypatch):
    real = oa._validated_addrs

    def allow_local(host, port=None):
        if host in ("127.0.0.1", "localhost"):
            return socket.getaddrinfo("127.0.0.1", port, type=socket.SOCK_STREAM)
        return real(host, port)

    monkeypatch.setattr(oa, "_validated_addrs", allow_local)


def test_solver_disabled_explains_the_flag():
    with serve(_Challenge) as target:
        with pytest.raises(oa.OutboundError, match="solver_enabled"):
            oa.fetch_url(target + "/")


def test_solver_answers_a_challenge():
    with serve(_Challenge) as target, serve(_Solver) as solver:
        cfg = {"solver_enabled": True, "solver_url": solver + "/v1",
               "solver_timeout": 5}
        final, body = oa.fetch_url(target + "/", config=cfg)
    assert final == target + "/"
    assert body == b"<html>solved page</html>"
    assert _Solver.seen[-1] == {"cmd": "request.get", "url": target + "/",
                               "maxTimeout": 5000}


def test_dead_endpoint_degrades_to_the_next():
    with serve(_Challenge) as target, serve(_Solver) as solver:
        cfg = {"solver_enabled": True, "solver_url": "http://127.0.0.1:1/v1",
               "solver_urls": solver + "/v1", "solver_timeout": 5}
        _final, body = oa.fetch_url(target + "/", config=cfg)
    assert body == b"<html>solved page</html>"


def test_solver_final_url_is_validated():
    _Solver.solution = {"response": "x", "url": "http://169.254.169.254/latest/"}
    with serve(_Challenge) as target, serve(_Solver) as solver:
        cfg = {"solver_enabled": True, "solver_url": solver + "/v1",
               "solver_timeout": 5}
        with pytest.raises(oa.OutboundError):
            oa.fetch_url(target + "/", config=cfg)


def test_all_endpoints_dead_is_a_clear_error():
    with serve(_Challenge) as target:
        cfg = {"solver_enabled": True, "solver_url": "http://127.0.0.1:1/v1",
               "solver_timeout": 1}
        with pytest.raises(oa.OutboundError, match="no solver endpoint succeeded"):
            oa.fetch_url(target + "/", config=cfg)


def test_ac95_unreachable_solver_is_catchable_and_disabled_keeps_exit_two():
    """3.76/D148: a configured-but-unreachable solver is a distinguishable,
    catchable refusal (the run warns once and skips the source); a disabled
    solver keeps AC-87's exit 2 with the flag named."""
    with serve(_Challenge) as target:
        dead = {"solver_enabled": True, "solver_url": "http://127.0.0.1:1/v1",
                "solver_timeout": 1}
        with pytest.raises(oa.OutboundError, match="no solver endpoint succeeded"):
            oa.fetch_url(target + "/", config=dead)
        with pytest.raises(oa.OutboundError, match="solver_enabled"):
            oa.fetch_url(target + "/")
