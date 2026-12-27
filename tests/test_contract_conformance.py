"""Contract conformance fixes: JSON envelopes, exit codes, and safety gates.

Each test names the spec rule it pins so a regression fails loudly.
"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path

from conftest import oa
from fake_servers import FakeIMAPServer


def _config(tmp_path, **values):
    settings = {
        "vault_dir": str(tmp_path / "outbound_data"),
        "artifacts_dir": str(tmp_path / "artifacts"),
    }
    settings.update(values)
    path = tmp_path / "outbound.toml"
    path.write_text(
        "\n".join(f"{key} = {json.dumps(value)}"
                  for key, value in settings.items()) + "\n",
        encoding="utf-8")
    return path


def _open(path):
    cfg = oa.Config(str(path))
    cfg.load()
    vault = oa.Vault(str(Path(path).parent / "outbound_data" / "vault.db"))
    vault.migrate()
    return cfg, vault


def _seed_prospect(vault, email="ada@example.com", tool="mcp", query="q"):
    conn = vault.connect()
    pid = conn.execute(
        "INSERT INTO prospects (company, person, email, source_tool, "
        "source_query, created_at, updated_at) "
        "VALUES ('Acme', 'Ada', ?, ?, ?, 't', 't')",
        (email, tool, query)).lastrowid
    conn.commit()
    return pid


def _seed_draft(vault, pid, status="draft", body="Hello Ada", subject="Hi"):
    conn = vault.connect()
    did = conn.execute(
        "INSERT INTO drafts (prospect_id, subject, body_md, status, created_at) "
        "VALUES (?, ?, ?, ?, 't')", (pid, subject, body, status)).lastrowid
    conn.commit()
    return did


def _body(tmp_path, text="Hello Ada"):
    path = tmp_path / "body.md"
    path.write_text(text, encoding="utf-8")
    return str(path)


# --- global flags and JSON envelopes (3.3, 3.7, 5.2, 5.3) ----------------

def test_global_flags_are_accepted_after_the_action(tmp_path, capsys):
    path = _config(tmp_path)
    rc = oa.main(["stats", "--json", "--config", str(path),
                  "--timezone", "UTC"])
    assert rc == 0
    envelope = json.loads(capsys.readouterr().out)
    assert envelope["ok"] is True and envelope["action"] == "stats"


def test_selftest_json_is_a_single_envelope_with_checks(capsys):
    rc = oa.main(["--json", "selftest"])
    assert rc == 0
    out = capsys.readouterr().out
    assert out.count("\n") == 1
    assert json.loads(out) == {
        "ok": True, "action": "selftest", "data": {"checks": 25}}


def test_usage_error_envelope_names_the_action_not_an_option_value(capsys):
    rc = oa.main(["--json", "--config", "outbound.toml", "bogus"])
    assert rc == 2
    envelope = json.loads(capsys.readouterr().out)
    assert envelope["action"] == "bogus"


def test_discover_skips_an_invalid_address_with_a_warning(tmp_path, capsys):
    path = _config(tmp_path)
    results = tmp_path / "results.json"
    results.write_text(json.dumps([
        {"company": "Bad", "person": "Bo", "email": "not-an-address"},
        {"company": "Good", "person": "Ada", "email": "ada@example.com"},
    ]), encoding="utf-8")
    rc = oa.main(["--config", str(path), "--json", "discover",
                  "--query", "q", "--results", str(results)])
    assert rc == 0
    out, err = capsys.readouterr()
    data = json.loads(out)["data"]
    assert data["added"] == 1
    assert [p["email"] for p in data["prospects"]] == ["ada@example.com"]
    assert "invalid address" in err


def test_mx_lookup_failure_warns_and_still_queues(tmp_path, capsys,
                                                   monkeypatch):
    path = _config(tmp_path, mx_check=True)
    _cfg, vault = _open(path)
    pid = _seed_prospect(vault)
    vault.conn.close()
    monkeypatch.setattr(oa, "_mx_lookup",
                        lambda domain, timeout=5.0: (_ for _ in ()).throw(
                            OSError("dns down")))
    rc = oa.main(["--config", str(path), "--json", "draft", "add",
                  "--prospect", str(pid), "--subject", "Hi",
                  "--body-file", _body(tmp_path)])
    assert rc == 0
    _out, err = capsys.readouterr()
    assert "MX lookup failed" in err
    check = oa.Vault(str(tmp_path / "outbound_data" / "vault.db"))
    assert check.connect().execute("SELECT COUNT(*) FROM drafts").fetchone()[0] == 1
    check.conn.close()


def test_discover_reports_added_and_deduped_counts(tmp_path, capsys):
    path = _config(tmp_path)
    results = tmp_path / "results.json"
    results.write_text(json.dumps([
        {"company": "Acme", "person": "Ada", "email": "ada@example.com"},
        {"company": "Acme", "person": "Ada", "email": "ada@example.com"},
        {"company": "Beta", "person": "Bo", "email": "bo@example.com"},
    ]), encoding="utf-8")
    rc = oa.main(["--config", str(path), "--json", "discover",
                  "--query", "q", "--results", str(results)])
    assert rc == 0
    data = json.loads(capsys.readouterr().out)["data"]
    assert (data["added"], data["deduped"]) == (2, 1)
    rc = oa.main(["--config", str(path), "--json", "discover",
                  "--query", "q", "--results", str(results)])
    assert rc == 0
    data = json.loads(capsys.readouterr().out)["data"]
    assert (data["added"], data["deduped"]) == (0, 3)


def test_research_json_carries_evidence_tags(tmp_path, capsys, monkeypatch):
    path = _config(tmp_path)
    _cfg, vault = _open(path)
    pid = _seed_prospect(vault)
    vault.conn.close()
    monkeypatch.setattr(oa, "fetch_url", lambda *a, **k: (
        "https://acme.test/", b"Ada leads engineering at Acme."))
    rc = oa.main(["--config", str(path), "--json", "research", str(pid),
                  "--url", "https://acme.test/"])
    assert rc == 0
    data = json.loads(capsys.readouterr().out)["data"]
    assert data["prospect"] == pid
    assert "V#1" in data["tags"] and "E" in data["tags"]


def test_draft_schedule_json_includes_scheduled_at(tmp_path, capsys):
    path = _config(tmp_path, timezone="UTC")
    _cfg, vault = _open(path)
    pid = _seed_prospect(vault)
    did = _seed_draft(vault, pid, status="sent")
    vault.connect().execute(
        "INSERT INTO sends (draft_id, ts, provider, message_id, status, "
        "created_at) VALUES (?, '2026-12-01T00:00:00', 'test', '<m@x>', "
        "'confirmed', 't')", (did,))
    vault.connect().commit()
    vault.conn.close()
    rc = oa.main(["--config", str(path), "--json", "draft", "schedule",
                  "--prospect", str(pid), "--delay", "2"])
    assert rc == 0
    data = json.loads(capsys.readouterr().out)["data"]
    assert data["draft_id"] and data["scheduled_at"]


def test_calendar_propose_json_includes_slots(tmp_path, capsys):
    path = _config(tmp_path)
    _cfg, vault = _open(path)
    pid = _seed_prospect(vault)
    rid = vault.connect().execute(
        "INSERT INTO replies (message_id, prospect_id, received_at, intent, "
        "confidence, classifier, suggested_action, status) "
        "VALUES ('<r@x>', ?, 't', 'meeting-request', 1.0, 'agent', "
        "'reply-with-slots', 'matched')", (pid,)).lastrowid
    vault.connect().commit()
    vault.conn.close()
    slots = "2026-12-30T10:00,2026-12-30T11:00"
    rc = oa.main(["--config", str(path), "--json", "calendar", "propose",
                  "--reply", str(rid), "--slots", slots])
    assert rc == 0
    data = json.loads(capsys.readouterr().out)["data"]
    assert data["slots"] == ["2026-12-30T10:00", "2026-12-30T11:00"]
    assert data["ics_path"]


def test_replies_show_json_wraps_the_reply(tmp_path, capsys):
    path = _config(tmp_path)
    _cfg, vault = _open(path)
    rid = vault.connect().execute(
        "INSERT INTO replies (message_id, received_at, intent, confidence, "
        "classifier, suggested_action, status) VALUES ('<r@x>', 't', 'other', "
        "0.2, 'rule', 'review', 'quarantined')").lastrowid
    vault.connect().commit()
    vault.conn.close()
    rc = oa.main(["--config", str(path), "--json", "replies", "show", str(rid)])
    assert rc == 0
    data = json.loads(capsys.readouterr().out)["data"]
    assert data["reply"]["id"] == rid


# --- queue, send, and suppression gates -----------------------------------

def test_draft_add_refuses_invalid_and_suppressed_addresses(tmp_path, capsys):
    path = _config(tmp_path)
    _cfg, vault = _open(path)
    bad_pid = _seed_prospect(vault, email="not-an-address")
    sup_pid = _seed_prospect(vault, email="sup@example.com")
    vault.add_suppression("sup@example.com", "opt-out")
    no_email_pid = _seed_prospect(vault, email=None)
    vault.conn.close()
    body = _body(tmp_path)

    rc = oa.main(["--config", str(path), "--json", "draft", "add",
                  "--prospect", str(bad_pid), "--subject", "Hi",
                  "--body-file", body])
    assert rc == 2
    assert json.loads(capsys.readouterr().out)["ok"] is False

    rc = oa.main(["--config", str(path), "--json", "draft", "add",
                  "--prospect", str(sup_pid), "--subject", "Hi",
                  "--body-file", body])
    assert rc == 1
    envelope = json.loads(capsys.readouterr().out)
    assert envelope["error"]["code"] == "suppressed"

    rc = oa.main(["--config", str(path), "--json", "draft", "add",
                  "--prospect", str(no_email_pid), "--subject", "Hi",
                  "--body-file", body])
    assert rc == 2
    capsys.readouterr()
    check = oa.Vault(str(tmp_path / "outbound_data" / "vault.db"))
    assert check.connect().execute("SELECT COUNT(*) FROM drafts").fetchone()[0] == 0
    check.conn.close()


def test_send_with_no_approved_drafts_exits_one(tmp_path, capsys):
    path = _config(tmp_path, from_address="me@example.com")
    rc = oa.main(["--config", str(path), "--json", "send"])
    assert rc == 1
    data = json.loads(capsys.readouterr().out)["data"]
    assert data == {"sent": 0, "failed": 0, "skipped": 0, "throttled": False}


def test_send_refuses_unset_from_address_and_leaves_no_attempt(tmp_path, capsys):
    path = _config(tmp_path)
    _cfg, vault = _open(path)
    pid = _seed_prospect(vault)
    _seed_draft(vault, pid, status="approved")
    vault.conn.close()
    rc = oa.main(["--config", str(path), "--json", "send"])
    assert rc == 2
    envelope = json.loads(capsys.readouterr().out)
    assert "from_address" in envelope["error"]["message"]
    check = oa.Vault(str(tmp_path / "outbound_data" / "vault.db"))
    assert check.connect().execute("SELECT COUNT(*) FROM sends").fetchone()[0] == 0
    check.conn.close()


def test_send_smtp_failure_exits_two_and_keeps_the_attempt_pending(
        tmp_path, capsys, monkeypatch):
    path = _config(tmp_path, from_address="me@example.com")
    _cfg, vault = _open(path)
    pid = _seed_prospect(vault)
    did = _seed_draft(vault, pid, status="approved")
    vault.conn.close()

    class DownSMTP:
        def __init__(self, *args, **kwargs):
            raise OSError("connection refused")

    import smtplib
    monkeypatch.setattr(smtplib, "SMTP", DownSMTP)
    rc = oa.main(["--config", str(path), "--json", "send"])
    assert rc == 2
    assert json.loads(capsys.readouterr().out)["ok"] is False
    check = oa.Vault(str(tmp_path / "outbound_data" / "vault.db"))
    row = check.connect().execute(
        "SELECT status FROM sends WHERE draft_id = ?", (did,)).fetchone()
    assert row["status"] == "pending"
    assert check.connect().execute(
        "SELECT status FROM drafts WHERE id = ?", (did,)).fetchone()[0] == "approved"
    check.conn.close()


def test_send_partial_failure_exits_one_with_counts(tmp_path, capsys,
                                                    monkeypatch):
    path = _config(tmp_path, from_address="me@example.com",
                   jitter_min_s=0, jitter_max_s=0)
    _cfg, vault = _open(path)
    pid = _seed_prospect(vault)
    _seed_draft(vault, pid, status="approved", subject="One")
    _seed_draft(vault, pid, status="approved", subject="Two")
    vault.conn.close()

    class FlakySMTP:
        def __init__(self):
            self.calls = 0

        def send_message(self, msg):
            self.calls += 1
            if self.calls == 2:
                raise TimeoutError("timed out")

        def quit(self):
            pass

    fake = FlakySMTP()
    monkeypatch.setattr(oa.Mailer, "_smtp", lambda self: fake)
    rc = oa.main(["--config", str(path), "--json", "send", "--limit", "2"])
    assert rc == 1
    data = json.loads(capsys.readouterr().out)["data"]
    assert data["sent"] == 1 and data["failed"] == 0 and "error" in data


def test_send_suppressed_recipient_is_skipped_and_exits_one(tmp_path, capsys):
    path = _config(tmp_path, from_address="me@example.com")
    _cfg, vault = _open(path)
    pid = _seed_prospect(vault, email="blocked@example.com")
    _seed_draft(vault, pid, status="approved")
    vault.add_suppression("blocked@example.com", "opt-out")
    vault.conn.close()
    rc = oa.main(["--config", str(path), "--json", "send"])
    assert rc == 1
    data = json.loads(capsys.readouterr().out)["data"]
    assert data["skipped"] == 1 and data["sent"] == 0
    check = oa.Vault(str(tmp_path / "outbound_data" / "vault.db"))
    assert check.connect().execute("SELECT COUNT(*) FROM sends").fetchone()[0] == 0
    check.conn.close()


def test_send_throttle_exits_one_without_sending(tmp_path, capsys):
    path = _config(tmp_path, from_address="me@example.com", hourly_limit=5)
    _cfg, vault = _open(path)
    pid = _seed_prospect(vault)
    now = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime())
    conn = vault.connect()
    for i in range(5):
        did = _seed_draft(vault, pid, status="sent", subject=f"Old {i}")
        conn.execute(
            "INSERT INTO sends (draft_id, ts, provider, message_id, status, "
            "created_at) VALUES (?, ?, 'test', ?, 'confirmed', ?)",
            (did, now, f"<old{i}@x>", now))
    _seed_draft(vault, pid, status="approved", subject="New")
    conn.commit()
    vault.conn.close()
    rc = oa.main(["--config", str(path), "--json", "send"])
    assert rc == 1
    data = json.loads(capsys.readouterr().out)["data"]
    assert data["throttled"] is True and data["sent"] == 0


def test_concurrent_send_processes_send_a_draft_exactly_once(
        tmp_path, monkeypatch):
    path = _config(tmp_path, from_address="me@example.com",
                   jitter_min_s=0, jitter_max_s=0)
    _cfg, vault = _open(path)
    pid = _seed_prospect(vault)
    _seed_draft(vault, pid, status="approved")
    vault.conn.close()

    sent = []
    lock = threading.Lock()

    class RecordingSMTP:
        def send_message(self, msg):
            time.sleep(0.05)
            with lock:
                sent.append(msg["Message-ID"])

        def quit(self):
            pass

    monkeypatch.setattr(oa.Mailer, "_smtp", lambda self: RecordingSMTP())
    barrier = threading.Barrier(2)
    results = []
    errors = []

    def worker():
        cfg = oa.Config(str(path))
        cfg.load()
        v = oa.Vault(str(tmp_path / "outbound_data" / "vault.db"))
        v.migrate()
        barrier.wait()
        try:
            results.append(oa.Mailer(v, cfg).send())
        except Exception as exc:  # pragma: no cover - failure diagnostic
            errors.append(exc)
        finally:
            v.conn.close()

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=10)
    assert not errors
    assert len(sent) == 1
    assert sum(result["sent"] for result in results) == 1
    check = oa.Vault(str(tmp_path / "outbound_data" / "vault.db"))
    rows = check.connect().execute(
        "SELECT status FROM sends").fetchall()
    assert [row["status"] for row in rows] == ["confirmed"]
    check.conn.close()


def test_send_rejects_invalid_reconcile_combinations(tmp_path, capsys):
    path = _config(tmp_path, from_address="me@example.com")
    for argv in (["--reconcile", "1", "--sent", "--dry-run"],
                 ["--reconcile", "1", "--sent", "--failed"],
                 ["--reconcile", "1"]):
        rc = oa.main(["--config", str(path), "--json", "send", *argv])
        assert rc == 2
        capsys.readouterr()


def test_suppress_add_duplicate_is_a_noop_with_message_and_remove_positional(
        tmp_path, capsys):
    path = _config(tmp_path)
    assert oa.main(["--config", str(path), "suppress", "add",
                    "x@example.com", "--reason", "opt-out"]) == 0
    capsys.readouterr()
    assert oa.main(["--config", str(path), "suppress", "add",
                    "X@Example.com", "--reason", "again"]) == 0
    out = capsys.readouterr().out
    assert "already suppressed" in out and "no-op" in out
    rc = oa.main(["--config", str(path), "--json", "suppress", "list"])
    assert rc == 0
    assert len(json.loads(capsys.readouterr().out)["data"]["entries"]) == 1
    # positional remove (spec 5.2: `suppress remove ID`)
    rc = oa.main(["--config", str(path), "suppress", "remove", "1"])
    assert rc == 0
    assert "removed" in capsys.readouterr().out


# --- check integrity and exit codes (3.50) --------------------------------

def test_check_exit_code_tracks_audit_discrepancies_and_repair(tmp_path,
                                                               capsys):
    path = _config(tmp_path)
    _cfg, vault = _open(path)
    pid = _seed_prospect(vault)
    did = _seed_draft(vault, pid, status="sent")
    sid = vault.connect().execute(
        "INSERT INTO sends (draft_id, ts, provider, message_id, status, "
        "created_at) VALUES (?, '2026-01-01T00:00:00', 'test', '<m@x>', "
        "'confirmed', 't')", (did,)).lastrowid
    vault.connect().commit()
    audit = tmp_path / "outbound_data" / "audit.jsonl"
    audit.write_text(json.dumps(
        {"event_id": "extra", "action": "send", "payload": {"send": 999}})
        + "\n", encoding="utf-8")
    vault.conn.close()

    rc = oa.main(["--config", str(path), "--json", "check"])
    assert rc == 1
    data = json.loads(capsys.readouterr().out)["data"]
    assert data["audit_missing"] == 1 and data["audit_extra"] == 1

    rc = oa.main(["--config", str(path), "--json", "check", "--repair"])
    assert rc == 1  # extra remains after the missing event is replayed
    data = json.loads(capsys.readouterr().out)["data"]
    assert data["repaired"] == 1

    # Remove the extra event to prove a clean vault exits 0.
    events = [json.loads(line) for line in
              audit.read_text(encoding="utf-8").splitlines()]
    audit.write_text("\n".join(
        json.dumps(event) for event in events if event["event_id"] != "extra")
        + "\n", encoding="utf-8")
    rc = oa.main(["--config", str(path), "--json", "check"])
    assert rc == 0
    assert sid is not None
    assert capsys.readouterr().out.count("\n") == 1


def test_check_ignores_send_confirmations_tombstoned_by_purge(tmp_path, capsys):
    path = _config(tmp_path)
    _cfg, vault = _open(path)
    pid = _seed_prospect(vault)
    did = _seed_draft(vault, pid, status="sent")
    sid = vault.connect().execute(
        "INSERT INTO sends (draft_id, ts, provider, message_id, status, "
        "created_at) VALUES (?, '2026-01-01T00:00:00', 'test', '<m@x>', "
        "'confirmed', 't')", (did,)).lastrowid
    vault.connect().commit()
    oa.append_audit(vault, "agent", "send", {"send": sid})
    vault.conn.close()
    assert oa.main(["--config", str(path), "purge", "--apply"]) == 0
    capsys.readouterr()
    rc = oa.main(["--config", str(path), "--json", "check"])
    assert rc == 0
    data = json.loads(capsys.readouterr().out)["data"]
    assert data["audit_extra"] == 0 and data["audit_missing"] == 0


# --- replies: label defaults, suppression triggers, IMAP cursor ------------

def test_label_defaults_confidence_to_the_stored_classifier_value(config,
                                                                    vault):
    pid = _seed_prospect(vault)
    rid = vault.connect().execute(
        "INSERT INTO replies (message_id, prospect_id, received_at, intent, "
        "confidence, classifier, suggested_action, status) "
        "VALUES ('<r@x>', ?, 't', 'other', 0.2, 'rule', 'review', 'matched')",
        (pid,)).lastrowid
    vault.connect().commit()
    result = oa.Mailbox(vault, config).label(rid, "interested")
    assert result["confidence"] == 0.2
    row = vault.connect().execute(
        "SELECT classifier FROM replies WHERE id = ?", (rid,)).fetchone()
    assert row["classifier"] == "agent"


def test_label_and_confirm_unsubscribe_add_a_suppression(config, vault):
    pid = _seed_prospect(vault, email="ada@example.com")
    rid = vault.connect().execute(
        "INSERT INTO replies (message_id, prospect_id, received_at, intent, "
        "confidence, classifier, suggested_action, status) "
        "VALUES ('<r@x>', ?, 't', 'other', 0.2, 'rule', 'review', 'matched')",
        (pid,)).lastrowid
    vault.connect().commit()
    mb = oa.Mailbox(vault, config)
    mb.label(rid, "unsubscribe")
    assert vault.is_suppressed("ada@example.com")

    vault.remove_suppression(vault.list_suppressions()[0]["id"])
    vault.connect().execute("UPDATE prospects SET email = 'bo@example.com' "
                            "WHERE id = ?", (pid,))
    vault.connect().commit()
    paste = ("From: Bo <bo@example.com>\n"
             "Date: Tue, 23 Dec 2026 10:00:00 +0000\n"
             "Subject: Hello\n\nPlease stop\n")
    data = mb.paste(paste)
    mb.confirm(data["thread_id"], "unsubscribe")
    assert vault.is_suppressed("bo@example.com")


def test_poll_tracks_folder_uidvalidity_and_honors_list_unsubscribe(
        config, vault, monkeypatch):
    message = (
        "From: Ana <ana@example.com>\r\n"
        "To: me@example.com\r\n"
        "Subject: Newsletter\r\n"
        "Message-ID: <n1@example.com>\r\n"
        "List-Unsubscribe: <mailto:unsubscribe@example.com>\r\n"
        "Date: Tue, 22 Dec 2026 12:00:00 +0000\r\n"
        "\r\n"
        "Body.\r\n")
    monkeypatch.setenv("OUTBOUND_IMAP_PASSWORD", "test-only")
    with FakeIMAPServer([message]) as imap:
        config.values.update(
            imap_host=imap.host, imap_port=imap.port,
            imap_user="me@example.com", imap_folder="INBOX", imap_ssl=False)
        result = oa.Mailbox(vault, config).poll()
    assert result["new"] == 1
    meta = {row["key"]: row["value"] for row in
            vault.connect().execute("SELECT key, value FROM meta")}
    assert meta["imap_folder"] == json.dumps("INBOX")
    assert meta["imap_uidvalidity"] == json.dumps(1)
    assert json.loads(meta["imap_uid"]) == 1
    assert vault.is_suppressed("ana@example.com")


def test_unusable_vault_path_exits_two_with_path(tmp_path, capsys):
    bad = tmp_path / "vault_is_a_file"
    bad.write_text("not a directory", encoding="utf-8")
    path = _config(tmp_path, vault_dir=str(bad))
    rc = oa.main(["--config", str(path), "--json", "stats"])
    assert rc == 2
    envelope = json.loads(capsys.readouterr().out)
    assert envelope["ok"] is False
    assert str(bad) in envelope["error"]["message"]
