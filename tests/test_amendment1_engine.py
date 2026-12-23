"""Amendment 1 engine behavior: ICP extras, address provenance, draft hand-off,
queue show, export/purge, and the run budget.

Contract: spec/spec.md section 11 (3.69-3.91, AC-90..AC-108), D125-D183.
"""
import json
import os
from pathlib import Path

import pytest

from conftest import oa


def _config(tmp_path, **values):
    lines = [f'vault_dir = "{(tmp_path / "outbound_data").as_posix()}"',
             f'artifacts_dir = "{(tmp_path / "artifacts").as_posix()}"']
    lines += [f"{key} = {json.dumps(value)}" for key, value in values.items()]
    path = tmp_path / "outbound.toml"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def _open(tmp_path):
    cfg = oa.Config(str(tmp_path / "outbound.toml"))
    cfg.load()
    vault = oa.Vault(str(Path(cfg.get("vault_dir")) / "vault.db"))
    vault.migrate()
    return cfg, vault


def _seed_prospect(tmp_path, email="ada@example.com", tool=None, query=None,
                   target_type=None, source_text=None):
    """One migrated vault with one prospect (and optionally one stored source)."""
    _config(tmp_path)
    cfg, vault = _open(tmp_path)
    conn = vault.connect()
    pid = conn.execute(
        "INSERT INTO prospects (company, person, email, role, signals_json, "
        "source_tool, source_query, target_type, created_at, updated_at) "
        "VALUES ('Acme', 'Ada', ?, 'CTO', '[]', ?, ?, ?, 't', 't')",
        (email, tool, query, target_type)).lastrowid
    if source_text is not None:
        conn.execute(
            "INSERT INTO sources (origin, kind, content_sha256, text) "
            "VALUES ('https://acme.test/contact', 'page', 'x', ?)",
            (source_text,))
    conn.commit()
    return cfg, vault, pid


def _body(tmp_path, text="Hello Ada"):
    path = tmp_path / "body.md"
    path.write_text(text, encoding="utf-8")
    return str(path)


# --- ICP revision (AC-90) -------------------------------------------------

def test_ac90_icp_revision_keeps_extras_and_old_revisions(vault):
    builder = oa.ProfileBuilder(vault)
    base = {field: ["x"] for field in oa.ICP_FIELDS}
    extras = {
        "region": "Negros Occidental",
        "goal": "client",
        "target_type": "organization",
        "open_questions": [{"id": "Q1", "default_applied": "B",
                            "reason": "invalid answer"}],
        "recorded_defaults": {"Q1": "B"},
    }
    builder.set_kind("icp", {**base, **extras})
    stored = builder.current("icp")
    assert {key: stored[key] for key in extras} == extras

    builder.set_kind("icp", {**base, "region": "Cebu"})
    revisions = [row for row in builder.list_kinds() if row["kind"] == "icp"]
    assert [row["revision"] for row in revisions] == [1, 2]
    assert [row["is_current"] for row in revisions] == [0, 1]
    assert builder.current("icp")["region"] == "Cebu"

    with pytest.raises(oa.OutboundError, match="missing fields"):
        builder.set_kind("icp", {"target_industry": ["x"]})


# --- Address provenance (AC-92, AC-93) ------------------------------------

def test_ac92_draft_add_accepts_an_address_in_a_stored_source(vault, config, tmp_path):
    conn = vault.connect()
    pid = conn.execute(
        "INSERT INTO prospects (company, person, email, created_at, updated_at) "
        "VALUES ('Acme', 'Ada', 'ada@example.com', 't', 't')").lastrowid
    conn.execute(
        "INSERT INTO sources (origin, kind, content_sha256, text) "
        "VALUES ('https://acme.test/about', 'page', 'x', "
        "'Write to Ada at ada@example.com for work.')")
    conn.commit()

    draft_id = oa.DraftQueue(vault, config).add(pid, "Hello", _body(tmp_path))
    row = conn.execute("SELECT prospect_id, status FROM drafts WHERE id = ?",
                       (draft_id,)).fetchone()
    assert (row["prospect_id"], row["status"]) == (pid, "draft")
    assert conn.execute("SELECT status FROM prospects WHERE id = ?",
                        (pid,)).fetchone()[0] == "queued"


def test_ac92_draft_add_accepts_adapter_provenance(vault, config, tmp_path):
    conn = vault.connect()
    pid = conn.execute(
        "INSERT INTO prospects (company, person, email, source_tool, source_query, "
        "created_at, updated_at) VALUES "
        "('Beta', 'Bo', 'bo@example.com', 'mcp', 'search', 't', 't')").lastrowid
    conn.commit()

    draft_id = oa.DraftQueue(vault, config).add(pid, "Hello", _body(tmp_path))
    assert conn.execute("SELECT id FROM drafts WHERE id = ?",
                        (draft_id,)).fetchone()


def test_ac92_ac93_fabricated_address_is_refused_and_queues_nothing(
        vault, config, tmp_path):
    conn = vault.connect()
    pid = conn.execute(
        "INSERT INTO prospects (company, person, email, created_at, updated_at) "
        "VALUES ('Gamma', 'Gus', 'gus@example.com', 't', 't')").lastrowid
    conn.execute(
        "INSERT INTO sources (origin, kind, content_sha256, text) "
        "VALUES ('https://gamma.test/', 'page', 'x', 'No address here.')")
    conn.commit()

    with pytest.raises(oa.OutboundError, match="provenance") as excinfo:
        oa.DraftQueue(vault, config).add(pid, "Hello", _body(tmp_path))
    message = str(excinfo.value)
    assert "gus@example.com" in message
    assert "stored source" in message
    assert "source_tool" in message and "source_query" in message
    assert conn.execute("SELECT COUNT(*) FROM drafts").fetchone()[0] == 0
    assert conn.execute("SELECT status FROM prospects WHERE id = ?",
                        (pid,)).fetchone()[0] == "discovered"


def test_draft_add_regression_still_guards_body_urls(vault, config, tmp_path):
    conn = vault.connect()
    pid = conn.execute(
        "INSERT INTO prospects (company, person, email, source_tool, source_query, "
        "created_at, updated_at) VALUES "
        "('Delta', 'Di', 'di@example.com', 'mcp', 'search', 't', 't')").lastrowid
    conn.commit()
    queue = oa.DraftQueue(vault, config)
    with pytest.raises(oa.OutboundError, match="not stored evidence"):
        queue.add(pid, "Hello", _body(tmp_path, "See https://nowhere.test/x"))
    assert conn.execute("SELECT COUNT(*) FROM drafts").fetchone()[0] == 0


# --- Draft prepare and queue show (AC-101) --------------------------------

def test_ac101_prepare_folds_identity_and_contacts_into_profile_evidence(tmp_path):
    cfg, vault, pid = _seed_prospect(tmp_path, target_type="organization")
    ref = oa.DraftQueue(vault, cfg).prepare(pid)
    vault.conn.close()

    text = Path(ref).read_text(encoding="utf-8")
    profile = text.index("## Profile evidence")
    identity = text.index("### Prospect identity and contacts")
    research = text.index("## Prospect research")
    assert profile < identity < research
    section = text[identity:research]
    assert "ada@example.com" in section
    assert "Acme" in section and "Ada" in section
    assert "organization" in section


def _seed_draft(tmp_path):
    _cfg, vault, pid = _seed_prospect(tmp_path)
    conn = vault.connect()
    draft_id = conn.execute(
        "INSERT INTO drafts (prospect_id, subject, body_md, status, created_at) "
        "VALUES (?, 'Hi', 'body', 'draft', 't')", (pid,)).lastrowid
    conn.commit()
    vault.conn.close()
    return pid, draft_id


def test_ac101_queue_show_prints_to_and_the_newest_dossier(tmp_path, capsys):
    pid, draft_id = _seed_draft(tmp_path)
    artifacts = tmp_path / "artifacts"
    old, new = artifacts / "2026-12-22", artifacts / "2026-12-23"
    for folder in (old, new):
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"dossier-{pid}.md").write_text("dossier", encoding="utf-8")
    os.utime(old / f"dossier-{pid}.md", (1_000_000, 1_000_000))
    os.utime(new / f"dossier-{pid}.md", (2_000_000, 2_000_000))

    code = oa.main(["--config", str(tmp_path / "outbound.toml"),
                    "queue", "--show", str(draft_id)])
    out = capsys.readouterr().out
    assert code == 0
    assert "To: ada@example.com" in out
    assert f"Dossier: {new / f'dossier-{pid}.md'}" in out

    code = oa.main(["--config", str(tmp_path / "outbound.toml"), "--json",
                    "queue", "--show", str(draft_id)])
    data = json.loads(capsys.readouterr().out)["data"]
    assert code == 0
    assert "dossier" not in data


def test_ac101_queue_show_dossier_is_none_without_a_match(tmp_path, capsys):
    _pid, draft_id = _seed_draft(tmp_path)
    code = oa.main(["--config", str(tmp_path / "outbound.toml"),
                    "queue", "--show", str(draft_id)])
    out = capsys.readouterr().out
    assert code == 0
    assert "To: ada@example.com" in out
    assert "Dossier: none" in out


# --- Export and purge (AC-100) --------------------------------------------

def test_ac100_export_keeps_the_address_and_purge_removes_vault_and_dossiers(
        tmp_path):
    _cfg, vault, pid = _seed_prospect(tmp_path)
    records = vault.export_records()["records"]
    assert records[0]["prospect"]["email"] == "ada@example.com"
    assert records[0]["prospect"]["target_type"] is None
    vault.conn.close()

    dossier = tmp_path / "artifacts" / "2026-12-23" / f"dossier-{pid}.md"
    dossier.parent.mkdir(parents=True)
    dossier.write_text("dossier", encoding="utf-8")

    assert oa.main(["--config", str(tmp_path / "outbound.toml"),
                    "purge", "--apply"]) == 0
    assert not dossier.exists()
    assert not (tmp_path / "artifacts").exists()
    check = oa.Vault(str(tmp_path / "outbound_data" / "vault.db"))
    check.migrate()
    assert check.counts()["prospects"] == 0
    check.conn.close()


# --- Run budget (AC-108) --------------------------------------------------

@pytest.mark.parametrize(("batch", "budget"),
                         [(0, 600), (1, 600), (10, 600), (15, 600),
                          (16, 640), (50, 2000)])
def test_run_budget_formula(batch, budget):
    assert oa.run_budget_default(batch) == budget


def test_ac108_run_budget_precedence_environment_over_toml_over_formula(
        tmp_path, monkeypatch):
    monkeypatch.delenv("OUTBOUND_RUN_BUDGET", raising=False)
    _config(tmp_path)
    cfg = oa.Config(str(tmp_path / "outbound.toml"))
    cfg.load()
    assert oa.resolve_run_budget(cfg, 10) == 600
    assert oa.resolve_run_budget(cfg, 50) == 2000

    _config(tmp_path, run_budget_s=900)
    cfg.load()
    assert oa.resolve_run_budget(cfg, 10) == 900

    monkeypatch.setenv("OUTBOUND_RUN_BUDGET", "1200")
    cfg.load()
    assert oa.resolve_run_budget(cfg, 10) == 1200


def test_run_budget_rejects_a_non_integer(tmp_path):
    _config(tmp_path, run_budget_s="soon")
    cfg = oa.Config(str(tmp_path / "outbound.toml"))
    cfg.load()
    with pytest.raises(oa.OutboundError, match="run_budget_s"):
        oa.resolve_run_budget(cfg, 10)
