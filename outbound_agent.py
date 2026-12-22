#!/usr/bin/env python3
"""outbound_agent.py: single-file engine for the outbound-agent skill.

The harness agent does judgment (pitch bodies, intent labels); this engine does
deterministic work with receipts. Interfaces are frozen by spec/spec.md -
change a signature only through a spec amendment (D25).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import sys
from pathlib import Path
from typing import ClassVar

VERSION = "0.1.0"
SCHEMA_VERSION = 1
DEFAULT_CONFIG = "outbound.toml"
INTENTS = ("interested", "meeting-request", "question", "objection",
           "not-now", "not-interested", "unsubscribe", "bounce", "other")
EXIT_OK, EXIT_PARTIAL, EXIT_USAGE = 0, 1, 2
SECRET_KEY_RE = re.compile(
    r"(password|token|secret|api[-_]?key|private[-_]?key|passphrase)",
    re.IGNORECASE)
# Path keys whose names merely contain a secret word: they hold a location,
# never a secret value (D62/D108).
NON_SECRET_KEYS = {"secret_file"}

# One schema authority: PRAGMA user_version plus this append-only dict (D51).
MIGRATIONS = {
    1: """
    CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT);
    CREATE TABLE profile (
        id INTEGER PRIMARY KEY, kind TEXT NOT NULL, content_json TEXT NOT NULL,
        evidence_refs TEXT, revision INTEGER NOT NULL, is_current INTEGER NOT NULL DEFAULT 1,
        created_at TEXT NOT NULL, UNIQUE (kind, revision));
    CREATE UNIQUE INDEX profile_current ON profile (kind) WHERE is_current = 1;
    CREATE TABLE sources (
        id INTEGER PRIMARY KEY, origin TEXT NOT NULL, kind TEXT NOT NULL,
        content_sha256 TEXT NOT NULL, fetched_at TEXT, text TEXT, meta_json TEXT);
    CREATE TABLE prospects (
        id INTEGER PRIMARY KEY, company TEXT, person TEXT, email TEXT, role TEXT,
        signals_json TEXT, source_tool TEXT, source_query TEXT,
        status TEXT NOT NULL DEFAULT 'discovered', created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL);
    CREATE UNIQUE INDEX prospect_email ON prospects (email) WHERE email IS NOT NULL;
    CREATE TABLE research (
        id INTEGER PRIMARY KEY, prospect_id INTEGER NOT NULL REFERENCES prospects (id),
        note_md TEXT NOT NULL, evidence_refs TEXT, created_at TEXT NOT NULL);
    CREATE VIRTUAL TABLE research_fts USING fts5 (note_md, content='research', content_rowid='id');
    CREATE TABLE drafts (
        id INTEGER PRIMARY KEY, prospect_id INTEGER NOT NULL REFERENCES prospects (id),
        sequence_no INTEGER NOT NULL DEFAULT 1, subject TEXT NOT NULL, body_md TEXT NOT NULL,
        context_ref TEXT, status TEXT NOT NULL DEFAULT 'draft', scheduled_at TEXT,
        created_at TEXT NOT NULL);
    CREATE TABLE sequences (
        id INTEGER PRIMARY KEY, prospect_id INTEGER NOT NULL REFERENCES prospects (id),
        draft_id INTEGER REFERENCES drafts (id), state TEXT NOT NULL DEFAULT 'scheduled',
        cancel_reason TEXT, created_at TEXT NOT NULL);
    CREATE UNIQUE INDEX one_followup ON sequences (prospect_id) WHERE state != 'cancelled';
    CREATE TABLE sends (
        id INTEGER PRIMARY KEY, draft_id INTEGER NOT NULL REFERENCES drafts (id),
        ts TEXT NOT NULL, provider TEXT, message_id TEXT UNIQUE,
        status TEXT NOT NULL DEFAULT 'pending', created_at TEXT NOT NULL);
    CREATE TABLE replies (
        id INTEGER PRIMARY KEY, message_id TEXT UNIQUE, prospect_id INTEGER REFERENCES prospects (id),
        raw_ref TEXT, received_at TEXT, intent TEXT, confidence REAL,
        classifier TEXT, suggested_action TEXT, status TEXT NOT NULL DEFAULT 'matched');
    CREATE TABLE meetings (
        id INTEGER PRIMARY KEY, reply_id INTEGER REFERENCES replies (id),
        slots_json TEXT, ics_path TEXT, status TEXT NOT NULL DEFAULT 'proposed');
    CREATE TABLE suppressions (
        id INTEGER PRIMARY KEY, scope TEXT NOT NULL, value TEXT NOT NULL,
        reason TEXT, created_at TEXT NOT NULL, UNIQUE (scope, value));
    """,
}


class OutboundError(Exception):
    """Usage, config, or hard error: exit 2."""


class Config:
    """TOML config with CLI > env > TOML > default precedence (D52)."""

    ENV_MAP: ClassVar[dict] = {
        "vault_dir": "OUTBOUND_VAULT", "artifacts_dir": "OUTBOUND_ARTIFACTS",
        "timezone": "OUTBOUND_TZ", "daily_limit": "OUTBOUND_DAILY_LIMIT",
        "hourly_limit": "OUTBOUND_HOURLY_LIMIT", "smtp_host": "OUTBOUND_SMTP_HOST",
        "smtp_port": "OUTBOUND_SMTP_PORT", "smtp_user": "OUTBOUND_SMTP_USER",
        "imap_host": "OUTBOUND_IMAP_HOST", "imap_port": "OUTBOUND_IMAP_PORT",
        "imap_user": "OUTBOUND_IMAP_USER", "imap_folder": "OUTBOUND_IMAP_FOLDER",
        "from_address": "OUTBOUND_FROM", "reply_to": "OUTBOUND_REPLY_TO",
        "list_unsubscribe": "OUTBOUND_LIST_UNSUBSCRIBE",
        "discovery_tool": "OUTBOUND_DISCOVERY_TOOL",
        "followup_delay_bd": "OUTBOUND_FOLLOWUP_DELAY_BD",
        "max_source_bytes": "OUTBOUND_MAX_SOURCE_BYTES",
        "secret_file": "OUTBOUND_SECRET_FILE", "mx_check": "OUTBOUND_MX_CHECK",
    }
    DEFAULTS_TEXT: ClassVar[str] = (
        '# outbound-agent config (created by first run)\n'
        'vault_dir = "outbound_data"\nartifacts_dir = "artifacts"\ntimezone = "UTC"\n'
        'daily_limit = 20\nhourly_limit = 5\n')

    def __init__(self, path: str = DEFAULT_CONFIG):
        self.path = Path(path)
        self.values: dict = {}

    def load(self, overrides: dict | None = None) -> dict:
        """Read the TOML (create a default when absent), apply env, then CLI.

        Precedence: default < TOML < environment < overrides (CLI flags).
        """
        import tomllib
        values: dict = {}
        if self.path.is_file():
            try:
                with open(self.path, "rb") as fh:
                    values = tomllib.load(fh)
            except (OSError, tomllib.TOMLDecodeError) as exc:
                raise OutboundError(f"cannot read config {self.path}: {exc}")
        else:
            try:
                self.path.write_text(self.DEFAULTS_TEXT, encoding="utf-8")
                print(f"warning: created default config at {self.path}",
                      file=sys.stderr)
            except OSError as exc:
                raise OutboundError(f"cannot create config {self.path}: {exc}")
            values = tomllib.loads(self.DEFAULTS_TEXT)  # continue with the defaults
        for key in values:
            if key not in NON_SECRET_KEYS and SECRET_KEY_RE.search(str(key)):
                raise OutboundError(
                    f"config key {key!r} looks secret; use the environment "
                    f"or secret_file (D62)")
        for key, env in self.ENV_MAP.items():
            if env in os.environ:
                values[key] = os.environ[env]
        for key, value in (overrides or {}).items():
            if value is not None:
                values[key] = value
        self.values = values
        return values

    def get(self, key: str, default=None):
        return self.values.get(key, default)


class Vault:
    """SQLite vault: connection pool, user_version migrations, data lifecycle."""

    def __init__(self, path: str):
        self.path = Path(path)
        self.conn: sqlite3.Connection | None = None

    def connect(self) -> sqlite3.Connection:
        if self.conn is None:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.conn = sqlite3.connect(str(self.path))
            self.conn.row_factory = sqlite3.Row
            self.conn.execute("PRAGMA journal_mode=WAL")
            self.conn.execute("PRAGMA foreign_keys=ON")
        return self.conn

    def migrate(self) -> int:
        """Apply MIGRATIONS up to SCHEMA_VERSION and stamp user_version."""
        conn = self.connect()
        current = conn.execute("PRAGMA user_version").fetchone()[0]
        for version in sorted(MIGRATIONS):
            if version > current:
                conn.executescript(MIGRATIONS[version])
                conn.execute(f"PRAGMA user_version={version}")
        conn.commit()
        return conn.execute("PRAGMA user_version").fetchone()[0]

    def counts(self) -> dict:
        conn = self.connect()
        out = {}
        for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' "
                "AND name NOT LIKE 'sqlite_%'"):
            out[row[0]] = conn.execute(f"SELECT COUNT(*) FROM {row[0]}").fetchone()[0]
        return out

    def export_records(self, out: str | None = None) -> dict:
        raise NotImplementedError

    def purge(self, include_suppressions: bool = False, apply: bool = False) -> dict:
        raise NotImplementedError

    def add_suppression(self, value: str, reason: str = "") -> int:
        conn = self.connect()
        scope = "email" if "@" in value else "domain"
        cur = conn.execute(
            "INSERT OR IGNORE INTO suppressions (scope, value, reason, created_at) "
            "VALUES (?, ?, ?, datetime('now'))", (scope, value.lower(), reason))
        conn.commit()
        return cur.lastrowid

    def list_suppressions(self) -> list[dict]:
        return [dict(r) for r in self.connect().execute(
            "SELECT * FROM suppressions ORDER BY id")]

    def remove_suppression(self, entry_id: int) -> bool:
        conn = self.connect()
        cur = conn.execute("DELETE FROM suppressions WHERE id = ?", (entry_id,))
        conn.commit()
        return cur.rowcount > 0

    def is_suppressed(self, email: str) -> bool:
        """Case-insensitive email match; domain entry covers subdomains (D61)."""
        email = (email or "").strip().lower()
        if "@" not in email:
            return False
        domain = email.split("@", 1)[1]
        for row in self.connect().execute("SELECT scope, value FROM suppressions"):
            if row["scope"] == "email" and row["value"] == email:
                return True
            if row["scope"] == "domain" and (
                    domain == row["value"] or domain.endswith("." + row["value"])):
                return True
        return False


class SourceIngestor:
    """Ingest portfolio URLs, local repos, and resume files with provenance."""

    def __init__(self, vault: Vault, config: Config):
        self.vault, self.config = vault, config

    def ingest_url(self, url: str) -> int:
        """Guarded fetch (per-hop SSRF validation, D45); store hash + provenance."""
        raise NotImplementedError

    def ingest_file(self, path: str, kind: str = "resume") -> int:
        raise NotImplementedError

    def ingest_repo(self, path: str) -> int:
        raise NotImplementedError


class ProfileBuilder:
    """Deterministic stack/project extraction; the agent supplies the ICP (D70)."""

    def __init__(self, vault: Vault):
        self.vault = vault

    def build(self) -> dict:
        raise NotImplementedError

    def set_kind(self, kind: str, data: dict) -> int:
        """Validate (ICP shape, D107), insert a new revision, move is_current."""
        raise NotImplementedError

    def list_kinds(self) -> list[dict]:
        raise NotImplementedError

    def current(self, kind: str) -> dict | None:
        raise NotImplementedError


class DiscoveryAdapter:
    """MCP results JSON first, CLI script second; no hardcoded provider (D14)."""

    def __init__(self, vault: Vault, config: Config):
        self.vault, self.config = vault, config

    def discover(self, query: str, tool: str | None = None,
                 results: str | None = None, limit: int | None = None) -> list[dict]:
        raise NotImplementedError


class Researcher:
    def __init__(self, vault: Vault, config: Config):
        self.vault, self.config = vault, config

    def research(self, prospect_id: int, urls: list[str] | None = None) -> str:
        """Guarded fetch; write a tagged note; a [V] needs a stored source (D43)."""
        raise NotImplementedError


class DraftQueue:
    def __init__(self, vault: Vault, config: Config):
        self.vault, self.config = vault, config

    def prepare(self, prospect_id: int) -> str:
        raise NotImplementedError

    def add(self, prospect_id: int, subject: str, body_file: str) -> int:
        """Queue a draft; refuse a body URL absent from the evidence (D43)."""
        raise NotImplementedError

    def schedule(self, prospect_id: int, delay_days: int | None = None) -> int:
        raise NotImplementedError

    def list(self) -> list[dict]:
        raise NotImplementedError

    def show(self, draft_id: int) -> dict:
        raise NotImplementedError

    def approve(self, ids: list[int]) -> list[int]:
        raise NotImplementedError

    def skip(self, ids: list[int]) -> list[int]:
        raise NotImplementedError

    def edit(self, draft_id: int, subject: str | None = None,
             body_file: str | None = None) -> int:
        """Edit resets an approved draft to draft (D98)."""
        raise NotImplementedError


class Mailer:
    def __init__(self, vault: Vault, config: Config):
        self.vault, self.config = vault, config

    def send(self, dry_run: bool = False, limit: int | None = None,
             reconcile: tuple[int, str] | None = None) -> dict:
        """Approved only; throttle under a vault lock; two-phase record (D47)."""
        raise NotImplementedError


class Mailbox:
    def __init__(self, vault: Vault, config: Config):
        self.vault, self.config = vault, config

    def poll(self) -> dict:
        """IMAP fetch; idempotent by message-id; UIDVALIDITY + UID cursor (D44)."""
        raise NotImplementedError

    def list(self) -> list[dict]:
        raise NotImplementedError

    def show(self, reply_id: int) -> dict:
        raise NotImplementedError

    def label(self, reply_id: int, intent: str, confidence: float | None = None) -> dict:
        raise NotImplementedError


class CalendarWriter:
    def __init__(self, vault: Vault, config: Config):
        self.vault, self.config = vault, config

    def propose(self, reply_id: int, slots: str | None = None,
                slots_file: str | None = None) -> str:
        raise NotImplementedError

    def mark(self, meeting_id: int, status: str) -> dict:
        raise NotImplementedError


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="outbound-agent", description=__doc__.splitlines()[0])
    p.add_argument("--config", default=DEFAULT_CONFIG)
    p.add_argument("--timezone", default=None)
    p.add_argument("--json", action="store_true")
    sub = p.add_subparsers(dest="action", required=True)

    def add(name: str) -> argparse.ArgumentParser:
        return sub.add_parser(name)

    pr = add("profile")
    pr.add_argument("verb", choices=["build", "set", "list"])
    pr.add_argument("--url", action="append")
    pr.add_argument("--repo", action="append")
    pr.add_argument("--resume", action="append")
    pr.add_argument("--kind")
    pr.add_argument("--file")

    di = add("discover")
    di.add_argument("--query", required=True)
    di.add_argument("--tool")
    di.add_argument("--results")
    di.add_argument("--limit", type=int)

    re_ = add("research")
    re_.add_argument("prospect_id", nargs="?")
    re_.add_argument("--all", action="store_true")
    re_.add_argument("--url", action="append")
    re_.add_argument("--limit", type=int)

    dr = add("draft")
    dr.add_argument("verb", choices=["prepare", "add", "schedule"])
    dr.add_argument("--prospect", type=int)
    dr.add_argument("--subject")
    dr.add_argument("--body-file")
    dr.add_argument("--delay", type=int)

    qu = add("queue")
    qu.add_argument("--list", action="store_true")
    qu.add_argument("--show", type=int)
    qu.add_argument("--approve", type=int, nargs="+")
    qu.add_argument("--skip", type=int, nargs="+")
    qu.add_argument("--edit", type=int)
    qu.add_argument("--subject")
    qu.add_argument("--body-file")

    se = add("send")
    se.add_argument("--dry-run", action="store_true")
    se.add_argument("--limit", type=int)
    se.add_argument("--reconcile", type=int)
    se.add_argument("--sent", action="store_true")
    se.add_argument("--failed", action="store_true")

    rp = add("replies")
    rp.add_argument("verb", nargs="?", choices=["poll", "list", "show", "label"])
    rp.add_argument("reply_id", nargs="?")
    rp.add_argument("intent", nargs="?")
    rp.add_argument("--confidence", type=float)

    ca = add("calendar")
    ca.add_argument("verb", choices=["propose", "mark"])
    ca.add_argument("target_id", nargs="?", type=int)
    ca.add_argument("--reply", type=int, help="reply id for propose")
    ca.add_argument("--slots")
    ca.add_argument("--slots-file")
    ca.add_argument("--status", choices=["booked", "declined"])

    su = add("suppress")
    su.add_argument("verb", choices=["add", "list", "remove"])
    su.add_argument("value", nargs="?")
    su.add_argument("--reason", default="")
    su.add_argument("--id", type=int)

    ex = add("export")
    ex.add_argument("--out")

    pu = add("purge")
    pu.add_argument("--apply", action="store_true")
    pu.add_argument("--include-suppressions", action="store_true")

    add("stats")
    ch = add("check")
    ch.add_argument("--repair", action="store_true")
    add("selftest")
    add("version")
    return p


DISPATCH = {
    "profile": "cmd_profile", "discover": "cmd_discover", "research": "cmd_research",
    "draft": "cmd_draft", "queue": "cmd_queue", "send": "cmd_send",
    "replies": "cmd_replies", "calendar": "cmd_calendar", "suppress": "cmd_suppress",
    "export": "cmd_export", "purge": "cmd_purge", "stats": "cmd_stats",
    "check": "cmd_check", "selftest": "cmd_selftest", "version": "cmd_version",
}


def _envelope(action: str, data=None, error: str | None = None) -> dict:
    if error is not None:
        return {"ok": False, "action": action, "error": {"code": "error", "message": error}}
    return {"ok": True, "action": action, "data": data}


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    wants_json = "--json" in argv
    try:
        args = build_parser().parse_args(argv)
    except SystemExit as exc:
        # D66/AC-65: a usage error under --json still emits one envelope.
        if exc.code == 2 and wants_json:
            print(json.dumps(_envelope("cli", error="usage error (see stderr)")))
        raise
    try:
        handler = globals()[DISPATCH[args.action]]
        return handler(args)
    except OutboundError as exc:
        if getattr(args, "json", False):
            print(json.dumps(_envelope(args.action, error=str(exc))))
        print(f"ERROR: {exc}", file=sys.stderr)
        return EXIT_USAGE
    except NotImplementedError:
        print(f"ERROR: {args.action} is not implemented yet (skeleton)", file=sys.stderr)
        return EXIT_USAGE


def cmd_profile(args): raise NotImplementedError
def cmd_discover(args): raise NotImplementedError
def cmd_research(args): raise NotImplementedError
def cmd_draft(args): raise NotImplementedError
def cmd_queue(args): raise NotImplementedError
def cmd_send(args): raise NotImplementedError
def cmd_replies(args): raise NotImplementedError
def cmd_calendar(args): raise NotImplementedError
def cmd_suppress(args): raise NotImplementedError
def cmd_export(args): raise NotImplementedError
def cmd_purge(args): raise NotImplementedError
def cmd_stats(args): raise NotImplementedError
def cmd_check(args): raise NotImplementedError
def cmd_selftest(args): raise NotImplementedError
def cmd_version(args):
    if getattr(args, "json", False):
        print(json.dumps(_envelope("version", data={"version": VERSION})))
    else:
        print(f"outbound-agent {VERSION}")
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
