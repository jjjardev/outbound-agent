"""Reply handling helpers: hard-bounce suppression (D55, spec 3.42)."""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "outbound_agent", ROOT / "outbound_agent.py")
oa = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(oa)


def _prospect(vault, email):
    conn = vault.connect()
    conn.execute(
        "INSERT INTO prospects (company, person, email, created_at, updated_at) "
        "VALUES ('X', 'Y', ?, 'now', 'now')", (email,))
    conn.commit()


def test_hard_bounce_suppresses_the_matching_prospect(vault):
    _prospect(vault, "ana@bad.test")
    added = oa._handle_bounce(vault, vault.connect(), "Undelivered Mail",
                              "550 5.1.1 <ana@bad.test>: user unknown")
    assert added == 1
    assert vault.is_suppressed("ana@bad.test")


def test_soft_bounce_does_not_suppress(vault):
    _prospect(vault, "ana@bad.test")
    added = oa._handle_bounce(
        vault, vault.connect(), "Delivery delayed",
        "450 4.2.0 <ana@bad.test>: mailbox full, try again later")
    assert added == 0
    assert not vault.is_suppressed("ana@bad.test")


def test_bounce_for_an_unknown_address_adds_nothing(vault):
    assert oa._handle_bounce(vault, vault.connect(), "Undelivered",
                             "550 5.1.1 <no@one.test>: does not exist") == 0
    assert vault.list_suppressions() == []
