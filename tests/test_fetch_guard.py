"""URL guard: refusals and a pinned happy path against a local server (D45)."""
import http.server
import importlib.util
import socket
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "outbound_agent", ROOT / "outbound_agent.py")
oa = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(oa)


class _Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path == "/ok":
            body = b"hello from the fixture"
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/redirect":
            self.send_response(302)
            self.send_header("Location", "http://169.254.169.254/latest/")
            self.end_headers()
        else:
            self.send_response(404)
            self.end_headers()


@pytest.fixture
def server():
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv
    srv.shutdown()
    srv.server_close()


def test_refuses_non_http_and_private_hosts():
    for bad in ("file:///etc/passwd", "http://localhost/",
                "http://169.254.169.254/", "http://[::1]/",
                "http://10.0.0.1/", "http://192.168.1.1/"):
        with pytest.raises(oa.OutboundError):
            oa.check_url(bad)


def test_pinned_fetch_happy_path(server, monkeypatch):
    monkeypatch.setattr(
        oa, "_validated_addrs",
        lambda host, port=None: socket.getaddrinfo(
            "127.0.0.1", port, type=socket.SOCK_STREAM))
    url = f"http://127.0.0.1:{server.server_address[1]}/ok"
    final, data = oa.fetch_url(url)
    assert final == url
    assert data == b"hello from the fixture"


def test_redirect_to_private_is_refused(server, monkeypatch):
    real = oa._validated_addrs
    calls = []

    def first_hop_only(host, port=None):
        calls.append(host)
        if len(calls) == 1:  # the local fixture server itself
            return socket.getaddrinfo("127.0.0.1", port, type=socket.SOCK_STREAM)
        return real(host, port)

    monkeypatch.setattr(oa, "_validated_addrs", first_hop_only)
    with pytest.raises(oa.OutboundError):
        oa.fetch_url(f"http://127.0.0.1:{server.server_address[1]}/redirect")
    assert len(calls) == 2  # the redirect target was re-validated
