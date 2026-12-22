"""Round-trip proof for the fake SMTP/IMAP fixtures (AC-67, D38).

The first block proves the fakes themselves with the stdlib clients; the
last block wires the engine's Mailer/Mailbox seams to them and is expected
to fail until those seams are implemented.
"""
from __future__ import annotations

import email
import importlib.util
import imaplib
import smtplib
from pathlib import Path

import pytest

from fake_servers import FakeIMAPServer, FakeSMTPServer, fake_mail_servers

ROOT = Path(__file__).resolve().parent.parent

MESSAGE = (
    "From: Alice <alice@example.test>\r\n"
    "To: Bob <bob@example.test>\r\n"
    "Subject: hello from the fake\r\n"
    "Message-ID: <m1@example.test>\r\n"
    "Date: Tue, 22 Dec 2026 12:00:00 +0000\r\n"
    "\r\n"
    "Body line one.\r\n"
    "Body line two.\r\n"
)


def _fetch_literals(data: list) -> bytes:
    return b"".join(part[1] for part in data if isinstance(part, tuple))


def test_servers_bind_ephemeral_loopback_ports():
    with FakeSMTPServer() as smtp, FakeIMAPServer() as imap:
        assert smtp.host == imap.host == "127.0.0.1"
        assert 0 < smtp.port < 65536
        assert 0 < imap.port < 65536
        assert smtp.port != imap.port


def test_port_is_unavailable_before_start():
    with pytest.raises(RuntimeError):
        _ = FakeSMTPServer().port
    with pytest.raises(RuntimeError):
        _ = FakeIMAPServer().port


def test_smtp_captures_sent_message():
    with FakeSMTPServer() as smtp:
        with smtplib.SMTP(smtp.host, smtp.port, timeout=5) as client:
            refused = client.sendmail(
                "alice@example.test",
                ["bob@example.test", "carol@example.test"],
                MESSAGE,
            )
        assert refused == {}
        assert len(smtp.messages) == 1
        captured = smtp.messages[0]
        assert captured.mail_from == "alice@example.test"
        assert captured.rcpt_tos == ["bob@example.test", "carol@example.test"]
        assert b"Subject: hello from the fake" in captured.data
        assert b"Body line two." in captured.data
        assert captured.text.startswith("From: Alice")


def test_smtp_unstuffs_dot_lines():
    tricky = "Subject: dots\r\n\r\n.\r\n..\r\n"
    with FakeSMTPServer() as smtp:
        with smtplib.SMTP(smtp.host, smtp.port, timeout=5) as client:
            client.sendmail("alice@example.test", ["bob@example.test"], tricky)
        assert smtp.messages[0].data == tricky.encode("ascii")


def test_message_sent_over_smtp_fetches_back_over_imap():
    with fake_mail_servers() as (smtp, imap):
        with smtplib.SMTP(smtp.host, smtp.port, timeout=5) as client:
            client.sendmail("alice@example.test", ["bob@example.test"], MESSAGE)
        mailbox = imaplib.IMAP4(imap.host, imap.port)
        try:
            assert mailbox.login("bob@example.test", "secret")[0] == "OK"
            assert mailbox.select("INBOX")[0] == "OK"
            status, data = mailbox.uid("SEARCH", None, "ALL")
            assert status == "OK"
            assert data == [b"1"]
            status, data = mailbox.uid("FETCH", "1", "(RFC822)")
            assert status == "OK"
            fetched = email.message_from_bytes(_fetch_literals(data))
        finally:
            mailbox.logout()
    assert fetched["Subject"] == "hello from the fake"
    assert fetched["Message-ID"] == "<m1@example.test>"
    assert fetched.get_payload() == "Body line one.\r\nBody line two.\r\n"


def test_imap_fetches_header_only():
    with FakeIMAPServer([MESSAGE]) as imap:
        mailbox = imaplib.IMAP4(imap.host, imap.port)
        try:
            mailbox.login("bob@example.test", "secret")
            mailbox.select("INBOX")
            status, data = mailbox.uid("FETCH", "1", "(BODY.PEEK[HEADER])")
            assert status == "OK"
            raw = _fetch_literals(data)
        finally:
            mailbox.logout()
    assert b"Subject: hello from the fake" in raw
    assert b"Body line one." not in raw


def test_imap_uid_set_fetches_multiple_messages():
    second = MESSAGE.replace("<m1@example.test>", "<m2@example.test>")
    with FakeIMAPServer([MESSAGE, second]) as imap:
        mailbox = imaplib.IMAP4(imap.host, imap.port)
        try:
            mailbox.login("bob@example.test", "secret")
            mailbox.select("INBOX")
            status, data = mailbox.uid("SEARCH", None, "ALL")
            assert status == "OK"
            assert data == [b"1 2"]
            status, data = mailbox.uid("FETCH", "1:2", "(RFC822.HEADER)")
            assert status == "OK"
            raw = _fetch_literals(data)
        finally:
            mailbox.logout()
    assert raw.count(b"Subject: hello from the fake") == 2
    assert b"<m2@example.test>" in raw


def _engine():
    spec = importlib.util.spec_from_file_location(
        "outbound_agent_fake_servers", ROOT / "outbound_agent.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.xfail(reason="pending engine: Mailer.send is not implemented",
                   strict=False)
def test_engine_mailer_sends_through_fake_smtp(config, vault):
    oa = _engine()
    with FakeSMTPServer() as smtp:
        config.values.update(
            smtp_host=smtp.host,
            smtp_port=smtp.port,
            from_address="alice@example.test",
        )
        result = oa.Mailer(vault, config).send()
        assert isinstance(result, dict)


@pytest.mark.xfail(reason="pending engine: Mailbox.poll is not implemented",
                   strict=False)
def test_engine_mailbox_polls_fake_imap(config, vault):
    oa = _engine()
    with FakeIMAPServer([MESSAGE]) as imap:
        config.values.update(
            imap_host=imap.host,
            imap_port=imap.port,
            imap_user="bob@example.test",
            imap_folder="INBOX",
        )
        result = oa.Mailbox(vault, config).poll()
        assert isinstance(result, dict)
