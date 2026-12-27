"""Amendment 5 engine behavior: marks, tags, migration, export/purge, config.

Contract: spec/spec.md section 15 (3.156-3.175, AC-167..AC-275), D359-D381.
"""
from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path

import pytest

from conftest import oa


def _config(tmp_path, **values):
    settings = {
        "vault_dir": str(tmp_path / "outbound_data"),
        "artifacts_dir": str(tmp_path / "artifacts"),
        "outbox_dir": str(tmp_path / "outbox"),
    }
    settings.update(values)
    path = tmp_path / "outbound.toml"
    path.write_text("\n".join(
        f"{key} = {json.dumps(value)}" for key, value in settings.items())
        + "\n", encoding="utf-8")
    return path


def _open(path):
    cfg = oa.Config(str(path))
    cfg.load()
    vault = oa.Vault(str(Path(path).parent / "outbound_data" / "vault.db"))
    vault.migrate()
    return cfg, vault


def _seed(vault, company="Acme", email="ada@example.com", source_tool="mcp",
          source_query="local business"):
    conn = vault.connect()
    pid = conn.execute(
        "INSERT INTO prospects (company, person, email, source_tool, "
        "source_query, created_at, updated_at) "
        "VALUES (?, 'Ada', ?, ?, ?, '2026-01-01T00:00:00', "
        "'2026-01-01T00:00:00')",
        (company, email, source_tool, source_query)).lastrowid
    conn.commit()
    return pid


def _results(tmp_path, items):
    path = tmp_path / "results.json"
    path.write_text(json.dumps(items), encoding="utf-8")
    return path


def _discover(path, capsys, results, *extra):
    rc = oa.main(["--config", str(path), "--json", "discover",
                  "--query", "Local Business", "--results", str(results), *extra])
    out, err = capsys.readouterr()
    return rc, (json.loads(out) if out.strip() else None), err


# --- schema and backfill (AC-167, AC-168, AC-197, AC-263..266) -------------

def test_migration_4_creates_constrained_mark_and_tag_tables(tmp_path):
    path = _config(tmp_path)
    _cfg, vault = _open(path)
    conn = vault.connect()
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 4
    mark_cols = {r[1]: r for r in conn.execute("PRAGMA table_info(prospect_marks)")}
    assert set(mark_cols) == {"prospect_id", "mark", "marked_at"}
    assert mark_cols["prospect_id"][5] == 1  # PK
    assert mark_cols["mark"][3] == 1 and mark_cols["marked_at"][3] == 1
    tag_cols = {r[1]: r for r in conn.execute("PRAGMA table_info(prospect_tags)")}
    assert set(tag_cols) == {"prospect_id", "tag", "created_at"}
    assert tag_cols["tag"][5] == 2  # composite PK component
    assert tag_cols["created_at"][3] == 1
    indexes = {r[1] for r in conn.execute("PRAGMA index_list(prospect_tags)")}
    assert "prospect_tags_tag" in indexes
    mark_fks = list(conn.execute("PRAGMA foreign_key_list(prospect_marks)"))
    tag_fks = list(conn.execute("PRAGMA foreign_key_list(prospect_tags)"))
    assert any(fk[2] == "prospects" for fk in mark_fks)
    assert any(fk[2] == "prospects" for fk in tag_fks)
    pid = _seed(vault)
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO prospect_marks (prospect_id, mark, marked_at) "
            "VALUES (?, 'bogus', '2026-01-01T00:00:00Z')", (pid,))
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO prospect_tags (prospect_id, tag, created_at) "
            "VALUES (?, NULL, '2026-01-01T00:00:00Z')", (pid,))
    vault.conn.close()


def test_migration_4_backfills_discovery_tags_and_handles_edge_cases(tmp_path):
    db = tmp_path / "outbound_data" / "vault.db"
    db.parent.mkdir(parents=True)
    conn = sqlite3.connect(str(db))
    conn.executescript(oa.MIGRATIONS[1] + "\n" + oa.MIGRATIONS[2] + "\n"
                        + oa.MIGRATIONS[3])
    conn.execute("PRAGMA user_version = 3")
    conn.executemany(
        "INSERT INTO prospects (company, person, email, source_tool, "
        "source_query, created_at, updated_at) "
        "VALUES (?, 'P', ?, ?, ?, 't', 't')",
        [
            ("A", "a@x.test", "mcp", "  Local   Business "),
            ("B", "b@x.test", None, "Global Business"),
            ("C", "c@x.test", "replies-paste", "pasted query"),
            ("D", "d@x.test", "mcp", "   "),
            ("E", "e@x.test", "mcp", "ALL"),
            ("F", "f@x.test", "mcp", None),
        ])
    conn.commit()
    conn.close()
    vault = oa.Vault(str(db))
    assert vault.migrate() == 4
    conn = vault.connect()
    rows = {r[0]: r for r in conn.execute(
        "SELECT p.company, t.tag, t.created_at FROM prospects p "
        "LEFT JOIN prospect_tags t ON t.prospect_id = p.id")}
    assert rows["A"][1] == "local business"
    assert rows["B"][1] == "global business"
    assert rows["C"][1] is None
    assert rows["D"][1] is None
    assert rows["E"][1] is None
    assert rows["F"][1] is None
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", rows["A"][2])
    assert vault.migrate() == 4  # idempotent, no duplicate tags
    assert conn.execute("SELECT COUNT(*) FROM prospect_tags").fetchone()[0] == 2
    vault.conn.close()


# --- discovery tagging (AC-199..AC-204, AC-235..AC-238, AC-241) -------------

def test_discover_tags_query_result_and_explicit_tag(tmp_path, capsys):
    path = _config(tmp_path)
    results = _results(tmp_path, [
        {"company": "Acme", "person": "Ada", "email": "ada@example.com"}])
    rc, envelope, _err = _discover(path, capsys, results)
    assert rc == 0 and envelope["data"]["tag"] == "local business"
    prospect = envelope["data"]["prospects"][0]
    assert prospect["tags"] == ["local business"]

    rc, envelope, _err = _discover(path, capsys, results,
                                   "--tag", "  Global   Business ")
    assert rc == 0 and envelope["data"]["tag"] == "global business"
    prospect = envelope["data"]["prospects"][0]
    assert prospect["tags"] == ["global business", "local business"]
    assert envelope["data"]["deduped"] == 1 and envelope["data"]["added"] == 0

    vault = oa.Vault(str(tmp_path / "outbound_data" / "vault.db"))
    conn = vault.connect()
    assert conn.execute("SELECT COUNT(*) FROM prospects").fetchone()[0] == 1
    created = conn.execute(
        "SELECT created_at FROM prospect_tags ORDER BY tag LIMIT 1").fetchone()[0]
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", created)
    vault.conn.close()


def test_discover_rejects_reserved_and_empty_tags_without_writes(tmp_path,
                                                                 capsys):
    path = _config(tmp_path)
    results = _results(tmp_path, [
        {"company": "Acme", "person": "Ada", "email": "ada@example.com"}])
    rc, _env, err = _discover(path, capsys, results, "--tag", " ")
    assert rc == 2 and "--tag" in err
    rc, _env, err = _discover(path, capsys, results, "--tag", "ALL")
    assert rc == 2 and "--tag" in err
    rc = oa.main(["--config", str(path), "--json", "discover",
                  "--query", "all", "--results", str(results)])
    out, err = capsys.readouterr()
    assert rc == 2 and "--query" in err
    assert json.loads(out)["ok"] is False
    rc = oa.main(["--config", str(path), "--json", "discover",
                  "--query", "   ", "--results", str(results)])
    envelope = json.loads(capsys.readouterr().out)
    assert rc == 0 and envelope["data"]["tag"] is None
    assert envelope["data"]["prospects"][0]["tags"] == []


def test_discover_dedupe_tags_replies_paste_prospect_and_keeps_existing(
        tmp_path, capsys):
    path = _config(tmp_path)
    _cfg, vault = _open(path)
    pid = _seed(vault, source_tool="replies-paste", source_query="thread 1")
    vault.connect().execute(
        "INSERT INTO prospect_tags (prospect_id, tag, created_at) "
        "VALUES (?, 'keep me', '2026-01-01T00:00:00Z')", (pid,))
    vault.connect().commit()
    vault.conn.close()
    results = _results(tmp_path, [
        {"company": "Acme", "person": "Ada", "email": "ada@example.com"}])
    rc, envelope, _err = _discover(path, capsys, results)
    assert rc == 0
    assert envelope["data"]["deduped"] == 1
    assert envelope["data"]["prospects"][0]["tags"] == [
        "keep me", "local business"]


# --- marks class, export, purge, outbox, stats (AC-191..194, 224..258) -----

def test_prospect_marks_toggle_switch_timestamp_and_clear(tmp_path, monkeypatch):
    path = _config(tmp_path)
    _cfg, vault = _open(path)
    pid = _seed(vault)
    marks = oa.ProspectMarks(vault)
    stamps = iter(["2026-12-27T10:00:00Z", "2026-12-27T10:00:05Z"])
    monkeypatch.setattr(oa, "_now_z", lambda: next(stamps))
    first = marks.toggle(pid, "sent")
    assert first == {"action": "mark", "state": "sent", "previous": None}
    row = vault.connect().execute(
        "SELECT mark, marked_at FROM prospect_marks WHERE prospect_id = ?",
        (pid,)).fetchone()
    assert tuple(row) == ("sent", "2026-12-27T10:00:00Z")
    second = marks.toggle(pid, "skipped")
    assert second == {"action": "mark", "state": "skipped", "previous": "sent"}
    row = vault.connect().execute(
        "SELECT mark, marked_at FROM prospect_marks WHERE prospect_id = ?",
        (pid,)).fetchone()
    assert tuple(row) == ("skipped", "2026-12-27T10:00:05Z")
    audit = tmp_path / "outbound_data" / "audit.jsonl"
    assert not audit.exists()  # toggle is DB-only; the web layer audits
    cleared = marks.toggle(pid, "skipped")
    assert cleared == {"action": "unmark", "state": None, "previous": "skipped"}
    assert vault.connect().execute(
        "SELECT COUNT(*) FROM prospect_marks").fetchone()[0] == 0
    with pytest.raises(oa.OutboundError):
        marks.toggle(pid, "bogus")
    vault.conn.close()


def test_export_includes_mark_tags_and_null_empty_defaults(tmp_path):
    path = _config(tmp_path)
    _cfg, vault = _open(path)
    pid = _seed(vault)
    vault.connect().execute(
        "INSERT INTO prospect_tags (prospect_id, tag, created_at) "
        "VALUES (?, 'zeta', '2026-01-01T00:00:00Z')", (pid,))
    vault.connect().execute(
        "INSERT INTO prospect_tags (prospect_id, tag, created_at) "
        "VALUES (?, 'alpha', '2026-01-01T00:00:00Z')", (pid,))
    vault.connect().commit()
    record = vault.export_records()["records"][0]
    assert record["mark"] is None and record["tags"] == ["alpha", "zeta"]
    oa.ProspectMarks(vault).toggle(pid, "sent")
    record = vault.export_records()["records"][0]
    assert record["mark"]["state"] == "sent"
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ",
                        record["mark"]["marked_at"])
    vault.conn.close()


def test_purge_counts_tombstones_order_and_idempotence_for_new_tables(
        tmp_path, capsys):
    path = _config(tmp_path)
    _cfg, vault = _open(path)
    pid = _seed(vault)
    conn = vault.connect()
    conn.execute(
        "INSERT INTO prospect_marks (prospect_id, mark, marked_at) "
        "VALUES (?, 'sent', '2026-01-01T00:00:00Z')", (pid,))
    conn.execute(
        "INSERT INTO prospect_tags (prospect_id, tag, created_at) "
        "VALUES (?, 'local business', '2026-01-01T00:00:00Z')", (pid,))
    conn.commit()
    vault.conn.close()
    rc = oa.main(["--config", str(path), "--json", "purge"])
    assert rc == 0
    data = json.loads(capsys.readouterr().out)["data"]
    assert data["deleted"]["prospect_marks"] == 1
    assert data["deleted"]["prospect_tags"] == 1
    rc = oa.main(["--config", str(path), "--json", "purge", "--apply"])
    assert rc == 0
    data = json.loads(capsys.readouterr().out)["data"]
    assert data["deleted"]["prospect_marks"] == 1
    check = oa.Vault(str(tmp_path / "outbound_data" / "vault.db"))
    conn = check.connect()
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM prospect_marks").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM prospect_tags").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM prospects").fetchone()[0] == 0
    check.conn.close()
    audit = tmp_path / "outbound_data" / "audit.jsonl"
    events = [json.loads(line) for line in audit.read_text().splitlines()]
    tables = {e["payload"]["table"] for e in events
              if e.get("action") == "tombstone"}
    assert {"prospect_marks", "prospect_tags"} <= tables
    for event in events:
        if event.get("payload", {}).get("table") in (
                "prospect_marks", "prospect_tags"):
            assert set(event["payload"]) == {"table", "rows"}
    rc = oa.main(["--config", str(path), "--json", "purge", "--apply"])
    data = json.loads(capsys.readouterr().out)["data"]
    assert data["deleted"]["prospect_marks"] == 0
    assert data["deleted"]["prospect_tags"] == 0


def test_stats_counts_include_new_tables(tmp_path, capsys):
    path = _config(tmp_path)
    _cfg, vault = _open(path)
    pid = _seed(vault)
    vault.connect().execute(
        "INSERT INTO prospect_tags (prospect_id, tag, created_at) "
        "VALUES (?, 'local business', '2026-01-01T00:00:00Z')", (pid,))
    vault.connect().commit()
    vault.conn.close()
    rc = oa.main(["--config", str(path), "--json", "stats"])
    assert rc == 0
    counts = json.loads(capsys.readouterr().out)["data"]["counts"]
    assert "prospect_marks" in counts and "prospect_tags" in counts
    assert counts["prospect_marks"] == 0 and counts["prospect_tags"] == 1


def test_outbox_output_is_unchanged_with_marks_and_tags(tmp_path):
    path = _config(tmp_path)
    _cfg, vault = _open(path)
    pid = _seed(vault)
    before = oa.Outbox(vault, _cfg).render()
    files_before = {
        str(p.relative_to(tmp_path / "outbox")): p.read_bytes()
        for p in (tmp_path / "outbox").rglob("*") if p.is_file()}
    conn = vault.connect()
    conn.execute(
        "INSERT INTO prospect_marks (prospect_id, mark, marked_at) "
        "VALUES (?, 'sent', '2026-01-01T00:00:00Z')", (pid,))
    conn.execute(
        "INSERT INTO prospect_tags (prospect_id, tag, created_at) "
        "VALUES (?, 'local business', '2026-01-01T00:00:00Z')", (pid,))
    conn.commit()
    after = oa.Outbox(vault, _cfg).render()
    files_after = {
        str(p.relative_to(tmp_path / "outbox")): p.read_bytes()
        for p in (tmp_path / "outbox").rglob("*") if p.is_file()}
    assert files_before == files_after
    assert before["files"] == after["files"]
    vault.conn.close()


# --- config surface (AC-210, AC-212, AC-253, AC-254, AC-261) ----------------

def test_web_default_tag_and_tag_sort_config_validation():
    out = oa._web_validate({"web_default_tag": "  Local   Business  ",
                            "web_sort": "tag"}, True)
    assert out["web_default_tag"] == "local business"
    assert out["web_sort"] == "tag"
    out = oa._web_validate({"web_default_tag": "  ", "web_sort": "id"}, True)
    assert out["web_default_tag"] == "all"
    with pytest.raises(oa.OutboundError, match="web_default_tag"):
        oa._web_validate({"web_default_tag": 123}, True)
    assert oa.Config.ENV_MAP["web_default_tag"] == "OUTBOUND_WEB_DEFAULT_TAG"
