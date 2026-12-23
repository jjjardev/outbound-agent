"""Vault tests: migrations, counts, suppressions, and schema constraints.

Contract: spec/spec.md section 2 and 3.51, D51/D61/D95.
"""
import sqlite3

import pytest

from conftest import oa

EXPECTED_TABLES = {
    "meta", "profile", "sources", "prospects", "research", "research_fts",
    "drafts", "sequences", "sends", "replies", "meetings", "suppressions",
    "threads", "thread_messages",
}


@pytest.fixture
def config(tmp_path):
    """Minimal Config for the conftest `vault` fixture.

    Overrides tests/conftest.py:config because the skeleton's SECRET_KEY_RE
    rejects the shipped template's `secret_file` key.
    """
    cfg_path = tmp_path / "outbound.toml"
    cfg_path.write_text('vault_dir = "outbound_data"\n', encoding="utf-8")
    cfg = oa.Config(str(cfg_path))
    cfg.load()
    cfg.values["vault_dir"] = str(tmp_path / "outbound_data")
    return cfg


def insert_prospect(vault, email=None):
    conn = vault.connect()
    cur = conn.execute(
        "INSERT INTO prospects (company, person, email, created_at, updated_at) "
        "VALUES ('Acme', 'Ada', ?, datetime('now'), datetime('now'))",
        (email,))
    conn.commit()
    return cur.lastrowid


def test_migrate_stamps_user_version(vault):
    version = vault.connect().execute("PRAGMA user_version").fetchone()[0]
    assert version == oa.SCHEMA_VERSION


def test_migrate_is_idempotent(vault):
    assert vault.migrate() == oa.SCHEMA_VERSION
    assert vault.migrate() == oa.SCHEMA_VERSION
    names = {row[0] for row in vault.connect().execute(
        "SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert EXPECTED_TABLES <= names


def test_every_migrated_table_exists(vault):
    names = {row[0] for row in vault.connect().execute(
        "SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert EXPECTED_TABLES <= names


def test_counts_reflect_inserted_rows(vault):
    counts = vault.counts()
    assert counts["prospects"] == 0
    assert counts["suppressions"] == 0
    insert_prospect(vault, email="ada@example.com")
    vault.add_suppression("ada@example.com", reason="opt-out")
    vault.connect().execute("INSERT INTO meta (key, value) VALUES ('k', 'v')")
    vault.connect().commit()
    counts = vault.counts()
    assert counts["prospects"] == 1
    assert counts["suppressions"] == 1
    assert counts["meta"] == 1
    assert counts["drafts"] == 0


def test_email_suppression_is_case_insensitive(vault):
    vault.add_suppression("Alice@Example.COM", reason="opt-out")
    assert vault.is_suppressed("alice@example.com")
    assert vault.is_suppressed("ALICE@EXAMPLE.COM")
    assert not vault.is_suppressed("bob@example.com")


def test_domain_suppression_covers_subdomains(vault):
    vault.add_suppression("example.com")
    assert vault.list_suppressions()[0]["scope"] == "domain"
    assert vault.is_suppressed("user@example.com")
    assert vault.is_suppressed("user@mail.example.com")
    assert vault.is_suppressed("user@a.b.example.com")
    assert not vault.is_suppressed("user@badexample.com")
    assert not vault.is_suppressed("user@example.org")


def test_remove_suppression(vault):
    vault.add_suppression("bob@example.com")
    (entry,) = vault.list_suppressions()
    assert vault.remove_suppression(entry["id"]) is True
    assert vault.list_suppressions() == []
    assert not vault.is_suppressed("bob@example.com")
    assert vault.remove_suppression(entry["id"]) is False


def test_invalid_email_is_not_suppressed(vault):
    vault.add_suppression("alice@example.com")
    assert not vault.is_suppressed("not-an-email")
    assert not vault.is_suppressed("")


def test_suppression_unique_scope_value(vault):
    conn = vault.connect()
    conn.execute(
        "INSERT INTO suppressions (scope, value, created_at) "
        "VALUES ('email', 'x@example.com', datetime('now'))")
    conn.commit()
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO suppressions (scope, value, created_at) "
            "VALUES ('email', 'x@example.com', datetime('now'))")


def test_add_suppression_duplicate_is_noop(vault):
    vault.add_suppression("x@example.com")
    vault.add_suppression("x@example.com")
    assert len(vault.list_suppressions()) == 1


def test_profile_allows_one_current_row_per_kind(vault):
    conn = vault.connect()

    def add(kind, revision, is_current=1):
        conn.execute(
            "INSERT INTO profile "
            "(kind, content_json, revision, is_current, created_at) "
            "VALUES (?, '{}', ?, ?, datetime('now'))",
            (kind, revision, is_current))

    add("icp", 1)
    conn.commit()
    with pytest.raises(sqlite3.IntegrityError):
        add("icp", 2)
    add("icp", 2, is_current=0)
    add("stack", 1)
    conn.commit()
    rows = conn.execute(
        "SELECT kind, revision FROM profile WHERE is_current = 1 "
        "ORDER BY kind").fetchall()
    assert [tuple(row) for row in rows] == [("icp", 1), ("stack", 1)]


def test_sequences_allow_one_non_cancelled_followup(vault):
    conn = vault.connect()
    prospect = insert_prospect(vault, email="one@example.com")

    def add(state, prospect_id=prospect):
        return conn.execute(
            "INSERT INTO sequences (prospect_id, state, created_at) "
            "VALUES (?, ?, datetime('now'))", (prospect_id, state)).lastrowid

    first = add("scheduled")
    with pytest.raises(sqlite3.IntegrityError):
        add("sent")
    conn.execute(
        "UPDATE sequences SET state = 'cancelled', cancel_reason = 'reply' "
        "WHERE id = ?", (first,))
    assert add("scheduled")
    with pytest.raises(sqlite3.IntegrityError):
        add("sent")
    other = insert_prospect(vault, email="two@example.com")
    assert add("scheduled", prospect_id=other)
    conn.commit()
