"""Stdlib-only fake SMTP and IMAP servers for the test suite (D38).

Both servers bind an ephemeral port on 127.0.0.1 and are context managers:

    with FakeSMTPServer() as smtp:
        smtplib.SMTP(smtp.host, smtp.port).sendmail(...)
        raw = smtp.messages[0].data
    with FakeIMAPServer(smtp.messages) as imap:
        mailbox = imaplib.IMAP4(imap.host, imap.port)

`fake_mail_servers()` runs both and lets the IMAP side serve the live SMTP
capture list. These are fakes, not a mail system: plaintext only, LOGIN
accepts any credentials, and nothing leaves the process.
"""
from __future__ import annotations

import contextlib
import socketserver
import threading
from collections.abc import Iterator, Sequence
from dataclasses import dataclass


@dataclass
class CapturedMessage:
    """One accepted SMTP transaction: envelope plus the unstuffed DATA body."""

    mail_from: str
    rcpt_tos: list[str]
    data: bytes

    @property
    def text(self) -> str:
        return self.data.decode("utf-8", "replace")


# What the IMAP fake can serve: an SMTP capture, or raw/str message bytes.
MessageSource = CapturedMessage | bytes | str


def _raw_bytes(message: MessageSource) -> bytes:
    if isinstance(message, CapturedMessage):
        return message.data
    if isinstance(message, str):
        return message.encode("utf-8")
    return message


def _header_bytes(raw: bytes) -> bytes:
    """The header block including its terminating blank line, when present."""
    for separator in (b"\r\n\r\n", b"\n\n"):
        head, found, _ = raw.partition(separator)
        if found:
            return head + separator
    return raw


def _smtp_address(argument: str) -> str:
    """Extract the address from `FROM:<a@b> SIZE=1` or `TO:<a@b>`."""
    _, _, rest = argument.partition(":")
    start = rest.find("<")
    if start != -1:
        end = rest.find(">", start)
        if end != -1:
            return rest[start + 1:end].strip()
    tokens = rest.split()
    return tokens[0] if tokens else ""


def _parse_uid_set(spec: str, count: int) -> list[int]:
    """Expand an IMAP sequence set (`1`, `1:3,5`, `*`) to 1-based uids.

    Out-of-range ends are clamped to the mailbox like a real server; `*` is
    the highest uid. Raises ValueError on a malformed set.
    """
    if count == 0:
        return []
    wanted: list[int] = []
    for part in spec.split(","):
        start_text, separator, end_text = part.partition(":")
        start = count if start_text == "*" else int(start_text)
        end = (count if end_text == "*" else int(end_text)) if separator else start
        start = min(max(start, 1), count)
        end = min(max(end, 1), count)
        low, high = sorted((start, end))
        wanted.extend(range(low, high + 1))
    return list(dict.fromkeys(wanted))


class _ThreadedTCPServer(socketserver.ThreadingTCPServer):
    """One connection per thread; daemon threads never block process exit."""

    daemon_threads = True
    allow_reuse_address = True


class _FakeSMTPHost(_ThreadedTCPServer):
    def __init__(self, messages: list[CapturedMessage]) -> None:
        self.messages = messages
        self.lock = threading.Lock()
        super().__init__(("127.0.0.1", 0), _SMTPHandler)


class _FakeIMAPHost(_ThreadedTCPServer):
    def __init__(self, messages: Sequence[MessageSource]) -> None:
        self.messages = messages
        super().__init__(("127.0.0.1", 0), _IMAPHandler)


class _SMTPHandler(socketserver.StreamRequestHandler):
    """The SMTP dialogue smtplib.sendmail needs: EHLO/HELO, MAIL, RCPT, DATA, QUIT."""

    timeout = 10

    def handle(self) -> None:
        self._reply("220 fake SMTP ready")
        mail_from = ""
        rcpt_tos: list[str] = []
        try:
            while True:
                line = self.rfile.readline()
                if not line:
                    return
                text = line.decode("utf-8", "replace").strip()
                if not text:
                    continue
                command, _, argument = text.partition(" ")
                command = command.upper()
                if command == "EHLO":
                    self._reply(
                        "250-fake SMTP",
                        "250-SIZE 33554432",
                        "250-8BITMIME",
                        "250 HELP",
                    )
                elif command == "HELO":
                    self._reply("250 fake SMTP")
                elif command == "MAIL":
                    mail_from = _smtp_address(argument)
                    rcpt_tos = []
                    self._reply("250 OK")
                elif command == "RCPT":
                    rcpt_tos.append(_smtp_address(argument))
                    self._reply("250 OK")
                elif command == "DATA":
                    self._reply("354 End data with <CR><LF>.<CR><LF>")
                    data = self._read_data()
                    with self.server.lock:
                        self.server.messages.append(
                            CapturedMessage(mail_from, list(rcpt_tos), data))
                    mail_from, rcpt_tos = "", []
                    self._reply("250 OK queued")
                elif command == "RSET":
                    mail_from, rcpt_tos = "", []
                    self._reply("250 OK")
                elif command == "NOOP":
                    self._reply("250 OK")
                elif command == "QUIT":
                    self._reply("221 Bye")
                    return
                else:
                    self._reply("500 Unknown command")
        except (ConnectionError, TimeoutError, OSError):
            return

    def _read_data(self) -> bytes:
        """Read DATA until the dot terminator, undoing dot-stuffing."""
        chunks: list[bytes] = []
        while True:
            line = self.rfile.readline()
            if not line or line in (b".\r\n", b".\n"):
                break
            if line.startswith(b".."):
                line = line[1:]
            chunks.append(line)
        return b"".join(chunks)

    def _reply(self, *lines: str) -> None:
        for text in lines:
            self.wfile.write(text.encode("utf-8") + b"\r\n")
        self.wfile.flush()


class _IMAPHandler(socketserver.StreamRequestHandler):
    """The IMAP4rev1 subset imaplib needs to read captured mail back."""

    timeout = 10

    def handle(self) -> None:
        self._reply("* OK [CAPABILITY IMAP4rev1] fake IMAP ready")
        try:
            while True:
                line = self.rfile.readline()
                if not line:
                    return
                text = line.decode("utf-8", "replace").rstrip("\r\n")
                if not text:
                    continue
                tag, _, rest = text.partition(" ")
                command, _, arguments = rest.partition(" ")
                command = command.upper()
                if not tag or not command:
                    continue
                if command == "CAPABILITY":
                    self._reply("* CAPABILITY IMAP4rev1")
                    self._tagged(tag, "OK", "CAPABILITY completed")
                elif command == "NOOP":
                    self._tagged(tag, "OK", "NOOP completed")
                elif command == "LOGIN":
                    self._tagged(tag, "OK", "LOGIN completed")
                elif command in ("SELECT", "EXAMINE"):
                    self._select(tag, read_only=command == "EXAMINE")
                elif command == "LIST":
                    self._reply('* LIST (\\HasNoChildren) "/" "INBOX"')
                    self._tagged(tag, "OK", "LIST completed")
                elif command == "STATUS":
                    self._status(tag)
                elif command == "UID":
                    subcommand, _, sub_args = arguments.partition(" ")
                    subcommand = subcommand.upper()
                    if subcommand == "SEARCH":
                        self._search(tag)
                    elif subcommand == "FETCH":
                        self._fetch(tag, sub_args, use_uid=True)
                    else:
                        self._tagged(tag, "BAD", f"UID {subcommand} unsupported")
                elif command == "FETCH":
                    self._fetch(tag, arguments, use_uid=False)
                elif command == "CLOSE":
                    self._tagged(tag, "OK", "CLOSE completed")
                elif command == "LOGOUT":
                    self._reply("* BYE fake IMAP logging out")
                    self._tagged(tag, "OK", "LOGOUT completed")
                    return
                else:
                    self._tagged(tag, "BAD", f"unknown command {command}")
        except (ConnectionError, TimeoutError, OSError):
            return

    def _select(self, tag: str, read_only: bool = False) -> None:
        count = len(self.server.messages)
        self._reply(
            "* FLAGS (\\Seen \\Answered \\Flagged \\Deleted \\Draft)",
            f"* {count} EXISTS",
            "* 0 RECENT",
            "* OK [UIDVALIDITY 1] UIDs valid",
            f"* OK [UIDNEXT {count + 1}] Predicted next UID",
            "* OK [PERMANENTFLAGS (\\Seen \\Deleted)] Limited",
        )
        mode = "READ-ONLY" if read_only else "READ-WRITE"
        verb = "EXAMINE" if read_only else "SELECT"
        self._tagged(tag, "OK", f"[{mode}] {verb} completed")

    def _status(self, tag: str) -> None:
        count = len(self.server.messages)
        self._reply(f'* STATUS "INBOX" (MESSAGES {count} UIDNEXT {count + 1} '
                    f"UIDVALIDITY 1 UNSEEN {count})")
        self._tagged(tag, "OK", "STATUS completed")

    def _search(self, tag: str) -> None:
        # Search criteria are accepted but not interpreted: every message is
        # returned, which is all a fake needs for a poll-all cursor.
        uids = range(1, len(self.server.messages) + 1)
        self._reply("* SEARCH" + "".join(f" {uid}" for uid in uids))
        self._tagged(tag, "OK", "SEARCH completed")

    def _fetch(self, tag: str, arguments: str, use_uid: bool) -> None:
        uid_spec, _, item_spec = arguments.partition(" ")
        try:
            wanted = _parse_uid_set(uid_spec, len(self.server.messages))
        except ValueError:
            self._tagged(tag, "BAD", "invalid message set")
            return
        item = item_spec.strip().strip("()").strip()
        upper = item.upper()
        header_only = "HEADER" in upper
        if header_only:
            label = "RFC822.HEADER"
        elif "BODY" in upper:
            label = upper.replace(".PEEK", "")
        else:
            label = "RFC822"
        for uid in wanted:
            raw = _raw_bytes(self.server.messages[uid - 1])
            payload = _header_bytes(raw) if header_only else raw
            uid_part = f"UID {uid} " if use_uid else ""
            # The literal count must be exact: imaplib reads precisely that
            # many octets after the CRLF, then resumes parsing the line.
            prefix = f"* {uid} FETCH ({uid_part}{label} {{{len(payload)}}}\r\n"
            self.wfile.write(prefix.encode("utf-8") + payload + b")\r\n")
            self.wfile.flush()
        self._tagged(tag, "OK", "FETCH completed")

    def _reply(self, *lines: str) -> None:
        for text in lines:
            self.wfile.write(text.encode("utf-8") + b"\r\n")
        self.wfile.flush()

    def _tagged(self, tag: str, status: str, message: str) -> None:
        self._reply(f"{tag} {status} {message}")


class FakeSMTPServer:
    """Context manager running a fake SMTP server that captures messages."""

    host = "127.0.0.1"

    def __init__(self) -> None:
        self.messages: list[CapturedMessage] = []
        self._server: _FakeSMTPHost | None = None
        self._thread: threading.Thread | None = None

    @property
    def port(self) -> int:
        if self._server is None:
            raise RuntimeError("SMTP server is not running")
        return int(self._server.server_address[1])

    def __enter__(self) -> FakeSMTPServer:
        server = _FakeSMTPHost(self.messages)
        self._server = server
        self._thread = threading.Thread(
            target=server.serve_forever, kwargs={"poll_interval": 0.02},
            daemon=True)
        self._thread.start()
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    def close(self) -> None:
        """Stop the accept loop; safe to call when already stopped."""
        server, thread = self._server, self._thread
        self._server, self._thread = None, None
        if server is not None:
            server.shutdown()
            server.server_close()
        if thread is not None:
            thread.join(timeout=5)


class FakeIMAPServer:
    """Context manager running a fake IMAP server over a message sequence.

    The sequence is served as-is, so passing `FakeSMTPServer.messages` (a
    live list) makes mail sent later visible to IMAP polls.
    """

    host = "127.0.0.1"

    def __init__(self, messages: Sequence[MessageSource] | None = None) -> None:
        self.messages: Sequence[MessageSource] = messages if messages is not None else []
        self._server: _FakeIMAPHost | None = None
        self._thread: threading.Thread | None = None

    @property
    def port(self) -> int:
        if self._server is None:
            raise RuntimeError("IMAP server is not running")
        return int(self._server.server_address[1])

    def __enter__(self) -> FakeIMAPServer:
        server = _FakeIMAPHost(self.messages)
        self._server = server
        self._thread = threading.Thread(
            target=server.serve_forever, kwargs={"poll_interval": 0.02},
            daemon=True)
        self._thread.start()
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    def close(self) -> None:
        """Stop the accept loop; safe to call when already stopped."""
        server, thread = self._server, self._thread
        self._server, self._thread = None, None
        if server is not None:
            server.shutdown()
            server.server_close()
        if thread is not None:
            thread.join(timeout=5)


@contextlib.contextmanager
def fake_mail_servers() -> Iterator[tuple[FakeSMTPServer, FakeIMAPServer]]:
    """Run both fakes; IMAP serves whatever SMTP captures, including later mail."""
    with FakeSMTPServer() as smtp:
        with FakeIMAPServer(smtp.messages) as imap:
            yield smtp, imap
