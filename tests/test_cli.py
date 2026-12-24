"""CLI surface tests: the D28 action set, exit codes, and the global --json flag.

The parser and ``main`` are the frozen interface (spec 3.1-3.5, 5.2,
AC-74/AC-75). Behavior the contract requires but the skeleton does not
implement yet is marked xfail (strict=False) with a "pending engine" reason,
never skipped.
"""
import argparse
import json

import pytest

from conftest import oa

# The exact action set frozen by D28 / spec 3.5.
D28_ACTIONS = (
    "profile", "discover", "research", "draft", "queue", "send", "replies",
    "calendar", "suppress", "export", "purge", "stats", "check", "selftest",
    "version",
)

# Amendment 2 (D208/D228, AC-129): the base set plus `outbox`; Amendment 3
# (D289/D317, AC-139) adds `serve` cumulatively.
AMENDED_ACTIONS = D28_ACTIONS + ("outbox", "serve")

# Minimal argv that must parse for each action (spec 5.2 syntax column).
MINIMAL_ARGV = {
    "profile": ["profile", "build"],
    "discover": ["discover", "--query", "acme"],
    "research": ["research", "1"],
    "draft": ["draft", "prepare", "--prospect", "1"],
    "queue": ["queue", "--list"],
    "send": ["send"],
    "replies": ["replies", "poll"],
    "calendar": [
        "calendar", "propose", "1",
        "--slots", "2026-12-23T10:00:00Z,2026-12-23T11:00:00Z",
    ],
    "suppress": ["suppress", "add", "dev@example.com", "--reason", "opt-out"],
    "export": ["export"],
    "purge": ["purge"],
    "stats": ["stats"],
    "check": ["check"],
    "selftest": ["selftest"],
    "version": ["version"],
    "outbox": ["outbox", "render"],
    "serve": ["serve"],
}

# Documented forms from the spec 5.2 CLI appendix that must keep parsing.
SPEC_FORMS = [
    ["profile", "build", "--url", "https://example.com", "--repo", "repo",
     "--resume", "cv.md"],
    ["profile", "set", "--kind", "icp", "--file", "icp.json"],
    ["profile", "list"],
    ["discover", "--query", "q", "--tool", "adapter", "--results", "mcp.json",
     "--limit", "3"],
    ["research", "1", "--url", "https://example.com", "--limit", "2"],
    ["research", "--all"],
    ["draft", "add", "--prospect", "1", "--subject", "S", "--body-file", "body.md"],
    ["draft", "schedule", "--prospect", "1", "--delay", "3"],
    ["queue", "--show", "1"],
    ["queue", "--approve", "1", "2"],
    ["queue", "--skip", "1"],
    ["queue", "--edit", "1", "--subject", "S", "--body-file", "body.md"],
    ["send", "--dry-run", "--limit", "1"],
    ["send", "--reconcile", "1", "--sent"],
    ["replies", "list"],
    ["replies", "show", "1"],
    ["replies", "label", "1", "interested", "--confidence", "0.8"],
    ["replies", "paste", "--file", "thread.txt"],
    ["replies", "confirm", "1", "--intent", "interested", "--confidence", "0.9"],
    ["outbox", "render"],
    ["serve", "--host", "127.0.0.1", "--port", "9000"],
    ["calendar", "propose", "1", "--slots-file", "slots.txt"],
    ["calendar", "mark", "1", "--status", "booked"],
    ["suppress", "list"],
    ["suppress", "remove", "1"],
    ["export", "--out", "export.jsonl"],
    ["purge", "--apply", "--include-suppressions"],
    ["check", "--repair"],
]


def _subparser_choices(parser):
    actions = [a for a in parser._actions
               if isinstance(a, argparse._SubParsersAction)]
    assert len(actions) == 1
    return actions[0].choices


def test_action_set_is_exactly_d28():
    choices = _subparser_choices(oa.build_parser())
    assert set(choices) == set(AMENDED_ACTIONS)  # AC-139: D28+outbox+serve
    assert set(D28_ACTIONS) <= set(choices)  # AC-74 stays scoped to the base set
    assert "sequence" not in choices  # AC-59: scheduling lives in draft schedule


@pytest.mark.parametrize("action", AMENDED_ACTIONS)
def test_each_action_parses_with_minimal_arguments(action):
    args = oa.build_parser().parse_args(MINIMAL_ARGV[action])
    assert args.action == action
    assert args.json is False


@pytest.mark.parametrize("action", AMENDED_ACTIONS)
def test_global_json_before_action_is_accepted(action):
    args = oa.build_parser().parse_args(["--json", *MINIMAL_ARGV[action]])
    assert args.action == action
    assert args.json is True


def test_global_timezone_flag_is_accepted():
    args = oa.build_parser().parse_args(["--timezone", "Europe/Paris", "version"])
    assert args.timezone == "Europe/Paris"


def test_help_lists_every_action(capsys):
    assert oa.main(["--help"]) == 0
    out = capsys.readouterr().out
    for action in AMENDED_ACTIONS:
        assert action in out


def test_help_lists_paste_and_confirm(capsys):
    assert oa.main(["replies", "--help"]) == 0
    out = capsys.readouterr().out
    assert "paste" in out and "confirm" in out
    assert oa.main(["outbox", "--help"]) == 0
    assert "render" in capsys.readouterr().out


def test_main_version_returns_zero_and_prints_version_line(capsys):
    assert oa.main(["version"]) == 0
    captured = capsys.readouterr()
    assert captured.out == f"outbound-agent {oa.VERSION}\n"
    assert captured.err == ""


@pytest.mark.parametrize("argv", [["bogus"], ["sequence"]],
                         ids=["bogus", "sequence"])
def test_unknown_action_exits_two(argv, capsys):
    assert oa.main(argv) == 2
    assert "invalid choice" in capsys.readouterr().err


def test_no_action_exits_two():
    assert oa.main([]) == 2


def test_discover_without_query_exits_two(capsys):
    assert oa.main(["discover"]) == 2
    assert "--query" in capsys.readouterr().err


def test_queue_approve_without_ids_is_a_usage_error():
    # AC-19 / spec 3.28: a bare approve-all is not allowed.
    with pytest.raises(SystemExit) as excinfo:
        oa.build_parser().parse_args(["queue", "--approve"])
    assert excinfo.value.code == 2


@pytest.mark.parametrize("argv", SPEC_FORMS, ids=lambda argv: " ".join(argv))
def test_spec_appendix_forms_parse(argv):
    assert oa.build_parser().parse_args(argv).action == argv[0]


def test_json_usage_error_emits_envelope(capsys):
    rc = oa.main(["--json", "discover"])  # missing required --query
    assert rc == 2
    envelope = json.loads(capsys.readouterr().out)
    assert envelope["ok"] is False
    assert envelope["action"] == "discover"


def test_json_version_emits_envelope(capsys):
    assert oa.main(["--json", "version"]) == 0
    envelope = json.loads(capsys.readouterr().out)
    assert envelope == {"ok": True, "action": "version",
                        "data": {"version": oa.VERSION}}


def test_calendar_propose_accepts_reply_flag():
    args = oa.build_parser().parse_args(
        ["calendar", "propose", "--reply", "1",
         "--slots", "2026-12-23T10:00:00Z"])
    assert args.action == "calendar"
