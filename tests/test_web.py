"""Amendment 3 web UI tests (3.132-3.152): live socket, ephemeral port."""
import http.client
import json
import os
import re
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.parse
from pathlib import Path

import pytest

from conftest import oa

TOKEN = "test-token-123456"
FORM = {"Content-Type": "application/x-www-form-urlencoded"}


def _seed_prospect(vault, company, email=None, status="discovered", signals="[]"):
    conn = vault.connect()
    cur = conn.execute(
        "INSERT INTO prospects (company, person, email, role, signals_json, "
        "source_tool, source_query, status, created_at, updated_at) "
        "VALUES (?, NULL, ?, 'General', ?, 'mcp', 'q', ?, "
        "'2026-01-01T00:00:00', '2026-01-01T00:00:00')",
        (company, email, signals, status))
    conn.commit()
    return cur.lastrowid


def _seed_draft(vault, pid, subject="Hello", body="Body text.", status="draft"):
    conn = vault.connect()
    cur = conn.execute(
        "INSERT INTO drafts (prospect_id, sequence_no, subject, body_md, status, "
        "created_at) VALUES (?, 1, ?, ?, ?, '2026-01-01T00:00:00')",
        (pid, subject, body, status))
    conn.commit()
    return cur.lastrowid


@pytest.fixture
def webserver(config, vault, monkeypatch):
    monkeypatch.setenv("OUTBOUND_WEB_TOKEN", TOKEN)
    startup = oa._web_validate(dict(config.values), True)
    server = oa._make_web_server(vault, config, "127.0.0.1", 0, TOKEN, startup)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server, server.server_address[1], config, vault
    server.shutdown()
    server.server_close()


def _req(port, method, path, body=None, headers=None, cookie=True):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    hdrs = dict(headers or {})
    if cookie:
        hdrs.setdefault("Cookie", f"outbound_web={TOKEN}")
    conn.request(method, path, body=body, headers=hdrs)
    resp = conn.getresponse()
    data = resp.read().decode("utf-8", "replace")
    out = (resp.status, {k.lower(): v for k, v in resp.getheaders()}, data)
    conn.close()
    return out


def test_parser_serve_and_help():
    args = oa.build_parser().parse_args(["serve", "--port", "9000"])
    assert args.action == "serve" and args.port == 9000
    text = oa.build_parser().format_help()
    assert "serve" in text
    serve_help = subprocess.run(
        [sys.executable, str(Path(oa.__file__)), "serve", "--help"],
        capture_output=True, text=True, check=False, timeout=30)
    assert "web_preset" in serve_help.stdout


def test_auth_exchange_and_cookie(webserver):
    _srv, port, _cfg, _vault = webserver
    status, _h, _b = _req(port, "GET", "/", cookie=False)
    assert status == 401
    status, headers, _b = _req(
        port, "GET", f"/?q=x&token={TOKEN}", cookie=False)
    assert status == 302
    assert headers["location"] == "/?q=x"
    cookie = headers.get("set-cookie", "")
    assert "HttpOnly" in cookie and "SameSite=Strict" in cookie
    assert "Path=/" in cookie
    status, _h, body = _req(port, "GET", "/?token=wrong-token-12345", cookie=False)
    assert status == 401
    status, _h, body = _req(port, "GET", "/")
    assert status == 200 and TOKEN not in body


def test_non_get_param_auth_sets_cookie(webserver):
    _srv, port, _cfg, vault = webserver
    pid = _seed_prospect(vault, "Param Co", "p@param.example")
    did = _seed_draft(vault, pid)
    status, headers, _b = _req(
        port, "POST", f"/draft/{did}/approve?token={TOKEN}",
        body="", headers=FORM, cookie=False)
    assert status == 302 and headers["location"] == f"/p/{pid}"
    assert "outbound_web=" in headers.get("set-cookie", "")
    conn = vault.connect()
    assert conn.execute("SELECT status FROM drafts WHERE id = ?",
                        (did,)).fetchone()[0] == "approved"


def test_index_grouping(webserver):
    _srv, port, _cfg, vault = webserver
    conn = vault.connect()
    _seed_prospect(vault, "Suppressed Co", "s@sup.example")
    conn.execute(
        "INSERT INTO suppressions (scope, value, reason, created_at) "
        "VALUES ('email', 's@sup.example', 'no thanks', '2026-01-01T00:00:00')")
    p_reply = _seed_prospect(vault, "Reply Co", "r@reply.example")
    conn.execute(
        "INSERT INTO replies (prospect_id, intent, status) "
        "VALUES (?, 'interested', 'matched')", (p_reply,))
    p_ok = _seed_prospect(vault, "Approved Co", "a@ok.example")
    _seed_draft(vault, p_ok, "Approved subject", status="approved")
    p_draft = _seed_prospect(vault, "Draft Co", "d@draft.example")
    _seed_draft(vault, p_draft, "Draft subject")
    _seed_prospect(vault, "Waiting Co", "w@wait.example")
    conn.commit()
    status, _h, body = _req(port, "GET", "/")
    assert status == 200
    # group names also appear in the filter select; use heading positions
    heads = [body.index(f"<h2>{g}</h2>") for g in ("send", "reply", "wait", "suppress")]
    assert heads == sorted(heads)
    assert "Draft subject" in body and "Approved subject" in body
    for name in ("Suppressed Co", "Reply Co", "Approved Co", "Draft Co", "Waiting Co"):
        assert body.count(name) == 1


def test_detail_escape_controls_and_empty_states(webserver):
    _srv, port, _cfg, vault = webserver
    pid = _seed_prospect(vault, "Shady <script>alert(1)</script> Co", "x@x.example")
    did = _seed_draft(vault, pid, "Hi <b>there</b>", "Body <script>bad</script> text")
    status, _h, body = _req(port, "GET", f"/p/{pid}")
    assert status == 200
    assert "<script>alert(1)</script>" not in body
    assert "&lt;script&gt;" in body
    assert f"/draft/{did}/approve" in body and f"/draft/{did}/edit" in body
    assert 'id="body"' in body  # copyable selectable text (3.140)
    # newest skipped must not be displayed over an approved draft
    _seed_draft(vault, pid, "Newer skipped", status="skipped")
    status, _h, body = _req(port, "GET", f"/p/{pid}")
    assert "Hi <b>there</b>" not in body and "Newer skipped" not in body
    assert "Hi &lt;b&gt;there&lt;/b&gt;" in body
    # no-draft rendering
    pid2 = _seed_prospect(vault, "Empty Co", "e@empty.example")
    status, _h, body = _req(port, "GET", f"/p/{pid2}")
    assert "Subject: (none)" in body and "No draft." in body
    # suppressed with no draft: notice wins, Subject (none)
    conn = vault.connect()
    pid3 = _seed_prospect(vault, "Supp Empty", "se@supp.example")
    conn.execute(
        "INSERT INTO suppressions (scope, value, reason, created_at) "
        "VALUES ('email', 'se@supp.example', 'opted out', '2026-01-01T00:00:00')")
    conn.commit()
    status, _h, body = _req(port, "GET", f"/p/{pid3}")
    assert "Suppressed: se@supp.example (opted out)" in body
    assert "Subject: (none)" in body
    assert "/approve" not in body


def test_actions_approve_skip_edit_and_gates(webserver):
    _srv, port, _cfg, vault = webserver
    conn = vault.connect()
    pid = _seed_prospect(vault, "Action Co", "a@action.example")
    did = _seed_draft(vault, pid, "Old subject", "Old body")
    # GET mutation -> 405 + Connection: close
    status, headers, _b = _req(port, "GET", f"/draft/{did}/approve")
    assert status == 405 and headers.get("connection") == "close"
    # edit with a non-evidence URL is refused, draft unchanged
    form = "subject=New&body=See+https%3A%2F%2Funseen.example%2Fx"
    status, _h, _b = _req(port, "POST", f"/draft/{did}/edit", body=form, headers=FORM)
    assert status == 400
    assert conn.execute("SELECT subject FROM drafts WHERE id = ?",
                        (did,)).fetchone()[0] == "Old subject"
    # edit round-trip (charset parameter accepted)
    form = "subject=New+subject&body=New+body+text."
    status, _h, _b = _req(
        port, "POST", f"/draft/{did}/edit", body=form,
        headers={"Content-Type": "application/x-www-form-urlencoded; charset=UTF-8"})
    assert status == 302
    row = conn.execute("SELECT subject, body_md FROM drafts WHERE id = ?",
                       (did,)).fetchone()
    assert (row[0], row[1]) == ("New subject", "New body text.")
    # approve -> audit actor web; second approve -> 400 (no longer draft)
    status, _h, _b = _req(port, "POST", f"/draft/{did}/approve", body="", headers=FORM)
    assert status == 302
    audit = (vault.path.parent / "audit.jsonl").read_text(encoding="utf-8")
    assert '"actor": "web"' in audit and '"action": "approve"' in audit
    status, _h, _b = _req(port, "POST", f"/draft/{did}/approve", body="", headers=FORM)
    assert status == 400
    # skip an approved draft works; unknown draft -> 404; send route -> 404
    status, _h, _b = _req(port, "POST", f"/draft/{did}/skip", body="", headers=FORM)
    assert status == 302
    status, headers, _b = _req(port, "POST", "/draft/9999/approve", body="", headers=FORM)
    assert status == 404 and headers.get("connection") == "close"
    status, _h, _b = _req(port, "POST", "/send", body="", headers=FORM)
    assert status == 404
    # wrong content-type -> 400; oversized -> 413 with Connection: close
    pid2 = _seed_prospect(vault, "Gate Co", "g@gate.example")
    did2 = _seed_draft(vault, pid2)
    status, _h, _b = _req(port, "POST", f"/draft/{did2}/approve", body="x",
                          headers={"Content-Type": "text/plain"})
    assert status == 400
    # The 413 decision is made from Content-Length before the body is read
    # (3.137), so send headers + one byte: blasting the full oversized body
    # races the server's Connection: close and can BrokenPipe the client.
    http_conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    http_conn.putrequest("POST", f"/draft/{did2}/edit")
    http_conn.putheader("Content-Type", FORM["Content-Type"])
    http_conn.putheader("Cookie", f"outbound_web={TOKEN}")
    http_conn.putheader("Content-Length", str(oa._WEB_MAX_BODY + 1))
    http_conn.endheaders(b"x")
    resp = http_conn.getresponse()
    resp.read()
    assert resp.status == 413
    assert resp.getheader("Connection") == "close"
    http_conn.close()
    # suppressed prospect approve refused at the web layer
    conn.execute(
        "INSERT INTO suppressions (scope, value, reason, created_at) "
        "VALUES ('email', 'g@gate.example', 'no', '2026-01-01T00:00:00')")
    conn.commit()
    status, _h, _b = _req(port, "POST", f"/draft/{did2}/approve", body="", headers=FORM)
    assert status == 400


def test_search_sort_pagination(webserver):
    _srv, port, _cfg, vault = webserver
    for name in ("Alpha Co", "Alpine Co", "Beta Co", "Gamma Co", "Delta Co"):
        _seed_prospect(vault, name, f"{name.split()[0].lower()}@x.example")
    status, _h, body = _req(port, "GET", "/?q=alp")
    assert "Alpha Co" in body and "Alpine Co" in body and "Beta Co" not in body
    assert "Filter:" in body and "q=alp" in body
    status, _h, body = _req(port, "GET", "/?sort=company&page_size=2&page=2")
    assert status == 200 and ">next<" in body or "next" in body
    status, _h, body = _req(port, "GET", "/?page_size=2&page=99")
    assert status == 200 and "(none)" in body and "previous" in body
    status, _h, _b = _req(port, "GET", "/?page=abc")
    assert status == 400
    status, _h, _b = _req(port, "GET", "/?preset=nope")
    assert status == 400
    status, _h, body = _req(port, "GET", "/?preset=large-text")
    assert 'data-preset="large-text"' in body


def test_reload_preset_last_good_and_startup_only(webserver):
    _srv, port, cfg, vault = webserver
    _seed_prospect(vault, "Header Co", "h@header.example")
    cfg_path = Path(cfg.path)
    original = cfg_path.read_text(encoding="utf-8")
    try:
        cfg_path.write_text(original + '\nweb_preset = "compact"\n',
                            encoding="utf-8")
        status, _h, body = _req(port, "GET", "/")
        assert status == 200 and 'data-preset="compact"' in body
        assert "preset=compact" in body  # footer (3.146)
        cfg_path.write_text(original + '\nweb_page_size = "abc"\nweb_preset = "compact"\n',
                            encoding="utf-8")
        status, _h, body = _req(port, "GET", "/")
        assert status == 200 and 'data-preset="compact"' in body  # last-good
        assert "last-good" in body
        cfg_path.write_text(original + '\nweb_port = 9999\n', encoding="utf-8")
        status, _h, body = _req(port, "GET", "/")
        assert "restart required" in body
        cfg_path.write_text(original + '\nweb_footer = false\n', encoding="utf-8")
        status, _h, body = _req(port, "GET", "/")
        assert "<footer>" not in body
        cfg_path.write_text(original + '\nweb_columns = "compact"\n', encoding="utf-8")
        status, _h, body = _req(port, "GET", "/")
        assert "<th>Company</th><th>Tags</th><th>Draft</th><th>Mark</th>" in body
        assert "<th>Updated</th>" not in body
    finally:
        cfg_path.write_text(original, encoding="utf-8")


def test_unknown_key_strict_and_lenient():
    with pytest.raises(oa.OutboundError, match="web_bogus"):
        oa._web_validate({"web_bogus": 1}, True)
    out = oa._web_validate({"web_bogus": 1}, False)
    assert out["web_preset"] == "bare"


def test_empty_env_token_is_ephemeral(config, monkeypatch):
    monkeypatch.setenv("OUTBOUND_WEB_TOKEN", "")
    token = oa._resolve_web_token(config)
    assert len(token) >= 16


def test_port_scan_and_explicit(config, vault):
    startup = oa._web_validate(dict(config.values), True)
    blocker = socket.socket()
    try:
        blocker.bind(("127.0.0.1", 8765))
    except OSError:
        pytest.skip("port 8765 unavailable in this environment")
    try:
        server = oa._bind_web_server(
            vault, config, "127.0.0.1", 8765, False, TOKEN, startup)
        try:
            assert server.server_address[1] > 8765
        finally:
            server.server_close()
        with pytest.raises(oa.OutboundError):
            oa._bind_web_server(vault, config, "127.0.0.1", 8765, True,
                                TOKEN, startup)
    finally:
        blocker.close()


def test_evidence_javascript_signal_is_text(webserver):
    _srv, port, _cfg, vault = webserver
    pid = _seed_prospect(
        vault, "Signal Co", "s@sig.example",
        signals='["javascript:alert(1)", "https://ok.example/x"]')
    status, _h, body = _req(port, "GET", f"/p/{pid}")
    assert status == 200
    assert 'href="javascript:' not in body
    assert 'href="https://ok.example/x"' in body


def test_forced_errors_sanitized(webserver, monkeypatch):
    _srv, port, _cfg, vault = webserver
    pid = _seed_prospect(vault, "Err Co", "e@err.example")
    did = _seed_draft(vault, pid)

    def boom_path(_ids):
        raise oa.OutboundError("failed /tmp/xyz/secret.txt badly")

    monkeypatch.setattr(oa.DraftQueue, "approve", lambda self, ids: boom_path(ids))
    status, _h, body = _req(port, "POST", f"/draft/{did}/approve", body="", headers=FORM)
    assert status == 400 and "secret.txt" in body and "/tmp/xyz" not in body

    def boom_runtime(_ids):
        raise RuntimeError("synthetic fault")

    monkeypatch.setattr(oa.DraftQueue, "approve", lambda self, ids: boom_runtime(ids))
    status, _h, body = _req(port, "POST", f"/draft/{did}/approve", body="", headers=FORM)
    assert status == 500 and "internal error" in body and "Traceback" not in body


def test_perf_500_prospects(webserver):
    _srv, port, _cfg, vault = webserver
    conn = vault.connect()
    conn.executemany(
        "INSERT INTO prospects (company, email, signals_json, source_tool, "
        "source_query, status, created_at, updated_at) "
        "VALUES (?, ?, '[]', 'mcp', 'q', 'discovered', "
        "'2026-01-01T00:00:00', '2026-01-01T00:00:00')",
        [(f"Co {i}", f"c{i}@x.example") for i in range(500)])
    conn.commit()
    start = time.time()
    status, _h, _b = _req(port, "GET", "/")
    assert status == 200 and time.time() - start < 5


def test_json_envelope_and_sigint(tmp_path, config):
    cfg_path = tmp_path / "outbound.toml"
    cfg_path.write_text(
        'vault_dir = "outbound_data"\nartifacts_dir = "artifacts"\n',
        encoding="utf-8")
    env = dict(os.environ, OUTBOUND_WEB_TOKEN=TOKEN)
    probe = socket.socket()
    probe.bind(("127.0.0.1", 0))
    free_port = probe.getsockname()[1]
    probe.close()
    proc = subprocess.Popen(
        [sys.executable, str(Path(oa.__file__)), "--config", str(cfg_path),
         "--json", "serve", "--host", "127.0.0.1", "--port", str(free_port)],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env,
        cwd=str(tmp_path))
    try:
        line = proc.stdout.readline()
        env_data = json.loads(line)["data"]
        assert env_data["port"] == free_port
        assert env_data["urls"] and all(f"token={TOKEN}" in u for u in env_data["urls"])
        status, _h, _b = _req(free_port, "GET", "/", cookie=False)
        assert status == 401
    finally:
        proc.send_signal(signal.SIGINT)
        rc = proc.wait(timeout=15)
    assert rc == 0


def test_night_preset(webserver):
    _srv, port, _cfg, _vault = webserver
    status, _h, body = _req(port, "GET", "/?preset=night")
    assert status == 200
    assert 'data-preset="night"' in body and "background:#121212" in body
    assert oa._web_validate({"web_preset": "night"}, True)["web_preset"] == "night"


def _seed_tag(vault, pid, tag):
    conn = vault.connect()
    conn.execute(
        "INSERT OR IGNORE INTO prospect_tags (prospect_id, tag, created_at) "
        "VALUES (?, ?, '2026-01-01T00:00:00Z')", (pid, tag))
    conn.commit()


def _seed_mark(vault, pid, mark, marked_at="2026-01-01T00:00:00Z"):
    conn = vault.connect()
    conn.execute(
        "INSERT OR REPLACE INTO prospect_marks (prospect_id, mark, marked_at) "
        "VALUES (?, ?, ?)", (pid, mark, marked_at))
    conn.commit()


def test_amendment5_index_columns_marks_tags_and_strikethrough(webserver):
    _srv, port, _cfg, vault = webserver
    p_marks = _seed_prospect(vault, "Marked Co", "m@x.example")
    _seed_tag(vault, p_marks, "zeta")
    _seed_tag(vault, p_marks, "alpha")
    _seed_mark(vault, p_marks, "sent")
    p_open = _seed_prospect(vault, "Open Co", "o@x.example")
    status, _h, body = _req(port, "GET", "/")
    assert status == 200
    full = ("<th>ID</th><th>Company</th><th>Contact</th><th>Role</th>"
            "<th>Group</th><th>Tags</th><th>Draft</th><th>Updated</th>"
            "<th>Mark</th>")
    assert full in body
    assert "alpha, zeta" in body
    assert "(none)" in body  # untagged Open Co
    assert 'class="marked"' in body
    # two rows, first marked, second unmarked
    assert body.count('aria-pressed="true"') == 1
    assert body.count('aria-pressed="false"') == 3
    assert 'action="/p/%d/mark"' % p_marks in body
    assert 'name="mark" value="sent"' in body
    assert 'name="mark" value="skipped"' in body
    for preset in oa.WEB_PRESETS:
        _s, _hh, preset_body = _req(port, "GET", f"/?preset={preset}")
        assert "tr.marked td{text-decoration:line-through}" in preset_body
    status, _h, compact_body = _req(port, "GET", "/?columns=compact")
    assert status == 200
    assert ("<th>Company</th><th>Tags</th><th>Draft</th><th>Mark</th>"
            in compact_body)
    status, _h, detail = _req(port, "GET", f"/p/{p_marks}")
    assert status == 200
    assert "Tags: alpha, zeta" in detail
    assert "/mark" not in detail
    status, _h, detail_open = _req(port, "GET", f"/p/{p_open}")
    assert "Tags: (none)" in detail_open


def test_amendment5_mark_route_toggle_switch_clear_audit_and_validation(
        webserver, monkeypatch):
    _srv, port, _cfg, vault = webserver
    conn = vault.connect()
    pid = _seed_prospect(vault, "Route Co", "r@x.example")
    conn.execute("UPDATE prospects SET status = 'discovered', "
                 "updated_at = '2026-01-01T00:00:00' WHERE id = ?", (pid,))
    did = _seed_draft(vault, pid, "Subject", "Body", status="approved")
    conn.execute(
        "INSERT INTO sequences (prospect_id, draft_id, state, created_at) "
        "VALUES (?, ?, 'scheduled', 't')", (pid, did))
    conn.commit()
    audit_path = vault.path.parent / "audit.jsonl"
    before_tables = {
        t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
        for t in ("drafts", "sends", "sequences", "prospects", "replies")}

    status, headers, _b = _req(
        port, "POST", f"/p/{pid}/mark", body="mark=sent", headers=FORM)
    assert status == 302 and headers["location"] == "/"
    row = conn.execute(
        "SELECT mark, marked_at FROM prospect_marks WHERE prospect_id = ?",
        (pid,)).fetchone()
    assert row["mark"] == "sent"
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", row["marked_at"])
    assert conn.execute("SELECT status FROM drafts WHERE id = ?",
                        (did,)).fetchone()[0] == "approved"
    assert conn.execute("SELECT updated_at FROM prospects WHERE id = ?",
                        (pid,)).fetchone()[0] == "2026-01-01T00:00:00"
    assert conn.execute("SELECT state FROM sequences WHERE id = 1").fetchone()[0] \
        == "scheduled"
    assert before_tables == {
        t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
        for t in before_tables}

    # Switch directly; marked_at updates from the current clock.
    conn.execute("UPDATE prospect_marks SET marked_at = "
                 "'2000-01-01T00:00:00Z' WHERE prospect_id = ?", (pid,))
    conn.commit()
    status, _h, _b = _req(
        port, "POST", f"/p/{pid}/mark", body="mark=skipped", headers=FORM)
    assert status == 302
    row = conn.execute(
        "SELECT mark, marked_at FROM prospect_marks WHERE prospect_id = ?",
        (pid,)).fetchone()
    assert row["mark"] == "skipped"
    assert row["marked_at"] != "2000-01-01T00:00:00Z"

    # Clicking the active mark clears it with an unmark audit payload.
    status, _h, _b = _req(
        port, "POST", f"/p/{pid}/mark", body="mark=skipped", headers=FORM)
    assert status == 302
    assert conn.execute(
        "SELECT COUNT(*) FROM prospect_marks WHERE prospect_id = ?",
        (pid,)).fetchone()[0] == 0

    events = [json.loads(line) for line in
              audit_path.read_text(encoding="utf-8").splitlines()]
    assert [(e["actor"], e["action"], e["payload"]) for e in events] == [
        ("web", "mark", {"prospect": pid, "mark": "sent"}),
        ("web", "mark", {"prospect": pid, "mark": "skipped"}),
        ("web", "unmark", {"prospect": pid, "mark": "skipped"}),
    ]

    # Route validation and inherited error semantics.
    for body, code in (("mark=", 400), ("mark=bogus", 400),
                       ("other=sent", 400)):
        status, _h, _b = _req(
            port, "POST", f"/p/{pid}/mark", body=body, headers=FORM)
        assert status == code
    status, _h, _b = _req(
        port, "POST", "/p/9999/mark", body="mark=sent", headers=FORM)
    assert status == 404
    status, headers, _b = _req(port, "GET", f"/p/{pid}/mark")
    assert status == 405 and headers.get("connection") == "close"
    status, _h, _b = _req(
        port, "POST", f"/p/{pid}/mark", body="mark=sent",
        headers={"Content-Type": "text/plain"})
    assert status == 400
    status, headers, _b = _req(
        port, "POST", f"/p/{pid}/mark", body="mark=sent", headers=FORM,
        cookie=False)
    assert status == 401 and headers.get("connection") == "close"
    http_conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    http_conn.putrequest("POST", f"/p/{pid}/mark")
    http_conn.putheader("Content-Type", FORM["Content-Type"])
    http_conn.putheader("Cookie", f"outbound_web={TOKEN}")
    http_conn.putheader("Content-Length", str(oa._WEB_MAX_BODY + 1))
    http_conn.endheaders(b"x")
    resp = http_conn.getresponse()
    resp.read()
    assert resp.status == 413 and resp.getheader("Connection") == "close"
    http_conn.close()
    audit_lines = audit_path.read_text(encoding="utf-8").splitlines()
    assert len(audit_lines) == 3


def test_amendment5_mark_route_failure_paths(webserver, monkeypatch, capsys):
    _srv, port, _cfg, vault = webserver
    conn = vault.connect()
    pid = _seed_prospect(vault, "Fail Co", "f@x.example")
    conn.commit()
    audit_path = vault.path.parent / "audit.jsonl"

    def boom_toggle(_self, _pid, _mark):
        raise oa.OutboundError("database down")

    monkeypatch.setattr(oa.ProspectMarks, "toggle", boom_toggle)
    status, _h, body = _req(
        port, "POST", f"/p/{pid}/mark", body="mark=sent", headers=FORM)
    assert status == 400 and "database down" in body
    assert not audit_path.exists()

    monkeypatch.undo()
    monkeypatch.setattr(oa, "append_audit", lambda *a, **k: (_ for _ in ()).throw(
        OSError("audit disk full")))
    status, _h, body = _req(
        port, "POST", f"/p/{pid}/mark", body="mark=sent", headers=FORM)
    assert status == 500 and "internal error" in body
    assert "audit disk full" not in body
    assert "audit disk full" in capsys.readouterr().err
    assert conn.execute(
        "SELECT mark FROM prospect_marks WHERE prospect_id = ?",
        (pid,)).fetchone()["mark"] == "sent"


def test_amendment5_tag_filter_sort_config_reload_and_escaping(webserver):
    _srv, port, cfg, vault = webserver
    conn = vault.connect()
    p1 = _seed_prospect(vault, "Alpha Co", "a@x.example")
    p2 = _seed_prospect(vault, "Alpine Co", "al@x.example")
    p3 = _seed_prospect(vault, "Beta Co", "b@x.example")
    p4 = _seed_prospect(vault, "Gamma Co", "g@x.example")
    for pid, tags in (
            (p1, ("local business", "retail")),
            (p2, ("local business",)),
            (p3, ("global business",)),
            (p4, ())):
        for tag in tags:
            conn.execute(
                "INSERT INTO prospect_tags (prospect_id, tag, created_at) "
                "VALUES (?, ?, '2026-01-01T00:00:00Z')", (pid, tag))
    conn.commit()
    status, _h, body = _req(port, "GET", "/?tag=Local++Business")
    assert status == 200
    assert "Alpha Co" in body and "Alpine Co" in body
    assert "Beta Co" not in body and "Gamma Co" not in body
    assert "tag=local business" in body
    status, _h, body = _req(port, "GET", "/?tag=unknown")
    assert status == 200 and "(none)" in body and "Alpha Co" not in body
    assert "tag=unknown" in body
    status, _h, body = _req(port, "GET", "/?tag=all")
    assert all(name in body for name in ("Alpha Co", "Beta Co", "Gamma Co"))
    status, _h, body = _req(port, "GET", "/?tag=")
    assert "Alpha Co" in body and "Gamma Co" in body
    # Dropdown options: all plus sorted distinct tags.
    option_values = re.findall(r'<option value="([^"]*)"', body)
    assert "all" in option_values
    assert "global business" in option_values
    assert "local business" in option_values
    assert "retail" in option_values
    status, _h, body = _req(port, "GET", "/?sort=tag")
    positions = [body.index(name) for name in
                 ("Beta Co", "Alpha Co", "Alpine Co", "Gamma Co")]
    assert positions == sorted(positions)  # global < local, id tie, untagged last

    # Combined q, group, tag, sort, page_size, page ordering.
    status, _h, body = _req(
        port, "GET",
        "/?q=al&group=wait&tag=local+business&sort=company&page_size=1&page=2")
    assert status == 200 and "Alpine Co" in body and "Alpha Co" not in body

    # Config default tag applies on load, query overrides for one visit.
    cfg_path = Path(cfg.path)
    original = cfg_path.read_text(encoding="utf-8")
    try:
        cfg_path.write_text(original + '\nweb_default_tag = "global business"\n',
                            encoding="utf-8")
        status, _h, body = _req(port, "GET", "/")
        assert "Beta Co" in body and "Alpha Co" not in body
        assert "tag=global business" in body
        status, _h, body = _req(port, "GET", "/?tag=local+business")
        assert "Alpha Co" in body and "Beta Co" not in body
        status, _h, body = _req(port, "GET", "/")
        assert "Beta Co" in body and "Alpha Co" not in body
        cfg_path.write_text(original + "\nweb_default_tag = 123\n",
                            encoding="utf-8")
        status, _h, body = _req(port, "GET", "/")
        assert status == 200 and "last-good" in body
    finally:
        cfg_path.write_text(original, encoding="utf-8")

    # Escaping across index cell, dropdown, filter line, detail page.
    evil = "<script>alert(1)</script> \"quoted\""
    pe = _seed_prospect(vault, "Evil Co", "e@x.example")
    conn.execute(
        "INSERT INTO prospect_tags (prospect_id, tag, created_at) "
        "VALUES (?, ?, '2026-01-01T00:00:00Z')", (pe, evil))
    conn.commit()
    evil_query = urllib.parse.quote(evil, safe="")
    status, _h, body = _req(
        port, "GET", f"/?tag={evil_query}&columns=full")
    assert status == 200 and "<script>alert(1)</script>" not in body
    assert "Evil Co" in body
    assert body.count("&lt;script&gt;alert(1)&lt;/script&gt;") >= 3
    assert "tag=" in body
    status, _h, detail = _req(port, "GET", f"/p/{pe}")
    assert status == 200 and "&lt;script&gt;alert(1)&lt;/script&gt;" in detail
    assert "<script>alert(1)</script>" not in detail
    status, _h, _b = _req(port, "POST", f"/p/{p1}/tag", body="tag=x",
                          headers=FORM)
    assert status == 404


def test_amendment5_serve_help_lists_tag_keys():
    serve_help = subprocess.run(
        [sys.executable, str(Path(oa.__file__)), "serve", "--help"],
        capture_output=True, text=True, check=False, timeout=30)
    assert "web_default_tag=all" in serve_help.stdout
    assert "tag" in serve_help.stdout


def test_serve_sh_launcher(tmp_path):
    """AC-160..163: the skill-root one-command launcher (Amendment 4)."""
    script = Path(oa.__file__).resolve().parent / "serve.sh"
    assert script.is_file() and os.access(script, os.X_OK)
    assert subprocess.run(["bash", "-n", str(script)], check=False,
                          capture_output=True, timeout=30).returncode == 0
    bad = subprocess.run([str(script), "--bogus-flag"], check=False, cwd=str(tmp_path),
                         capture_output=True, text=True, timeout=60)
    assert bad.returncode == 2 and "--bogus-flag" in bad.stderr
    probe = socket.socket()
    probe.bind(("127.0.0.1", 0))
    free_port = probe.getsockname()[1]
    probe.close()
    (tmp_path / "outbound.toml").write_text(
        f'vault_dir = "outbound_data"\nartifacts_dir = "artifacts"\n'
        f'web_port = {free_port}\nweb_host = "127.0.0.1"\n', encoding="utf-8")
    root_cfg = Path(oa.__file__).resolve().parent / "outbound.toml"
    cfg_bytes_before = root_cfg.read_bytes()
    proc = subprocess.Popen(
        [str(script)],
        cwd=str(tmp_path), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True)
    try:
        banner = ""
        for _ in range(5):
            banner = proc.stderr.readline()
            if "token=" in banner:
                break
        assert "token=" in banner
        status, _h, _b = _req(free_port, "GET", "/", cookie=False)
        assert status == 401
    finally:
        proc.send_signal(signal.SIGINT)
        rc = proc.wait(timeout=15)
    assert rc == 0
    assert root_cfg.read_bytes() == cfg_bytes_before  # AC-166: caller config won
