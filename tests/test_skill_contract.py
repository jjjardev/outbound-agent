"""Contract test: skill.md's action map must match the parser surface.

Rule 3.53 / AC-55 / D23 / D65: the manual maps every action and flag to the
CLI. skill.md is harness-owned documentation, so a mismatch is never edited
away here: the focused mismatch test is marked xfail (non-strict) and the gap
is declared in KNOWN_GAPS and in the build receipt.
"""
from __future__ import annotations

import argparse
import importlib.util
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SKILL_MD = ROOT / "skill.md"

# Declared manual/parser gaps. Each key is (kind, name); each value is the
# xfail reason. Any mismatch not listed here fails the suite.
KNOWN_GAPS = {
    ("action", "selftest"): (
        "manual/parser mismatch: parser has action 'selftest', "
        "skill.md's action map never mentions it"),
    ("action", "version"): (
        "manual/parser mismatch: parser has action 'version', "
        "skill.md's action map never mentions it"),
    ("flag", "--reply"): (
        "manual/parser mismatch: skill.md uses '--reply' for "
        "'calendar propose', but the parser takes a positional target_id "
        "and accepts no --reply"),
}


def _load_engine():
    """Import the single-file engine by path, as tests/conftest.py does."""
    spec = importlib.util.spec_from_file_location(
        "outbound_agent", ROOT / "outbound_agent.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


oa = _load_engine()


def _parser_surface() -> tuple[set[str], set[str]]:
    """Action names and long flags exposed by build_parser()."""
    parser = oa.build_parser()
    actions: set[str] = set()
    flags = {opt for act in parser._actions for opt in act.option_strings
             if opt.startswith("--")}
    for act in parser._actions:
        if not isinstance(act, argparse._SubParsersAction):
            continue
        for name, subparser in act.choices.items():
            actions.add(name)
            flags |= {opt for sub in subparser._actions
                      for opt in sub.option_strings if opt.startswith("--")}
    return actions, flags


def _action_map_commands() -> list[str]:
    """Backticked command snippets from skill.md's action-map table rows."""
    commands: list[str] = []
    for line in SKILL_MD.read_text(encoding="utf-8").splitlines():
        if not line.lstrip().startswith("|"):
            continue
        commands.extend(span.strip()
                        for span in re.findall(r"`([^`]+)`", line))
    return commands


def _manual_surface() -> tuple[set[str], set[str]]:
    """Action names and long flags skill.md's action map mentions."""
    actions: set[str] = set()
    flags: set[str] = set()
    for command in _action_map_commands():
        first = command.split()[0].strip("[]")
        if re.fullmatch(r"[a-z][a-z0-9-]*", first):
            actions.add(first)
        flags |= set(re.findall(r"--[a-z][a-z0-9-]*", command))
    return actions, flags


PARSER_ACTIONS, PARSER_FLAGS = _parser_surface()
MANUAL_ACTIONS, MANUAL_FLAGS = _manual_surface()


def _params(names: set[str], kind: str) -> list:
    """Parametrize names; a declared gap becomes a focused xfail test."""
    params = []
    for name in sorted(names):
        reason = KNOWN_GAPS.get((kind, name))
        marks = (pytest.mark.xfail(reason=reason, strict=False)
                 if reason else ())
        params.append(pytest.param(
            name, id=f"{kind}-{name.lstrip('-')}", marks=marks))
    return params


@pytest.mark.parametrize("action", _params(MANUAL_ACTIONS, "action"))
def test_documented_action_is_a_parser_action(action):
    assert action in PARSER_ACTIONS, (
        f"skill.md documents {action!r}, "
        "but build_parser() exposes no such action")


@pytest.mark.parametrize("action", _params(PARSER_ACTIONS, "action"))
def test_parser_action_is_documented(action):
    assert action in MANUAL_ACTIONS, (
        f"build_parser() exposes {action!r}, "
        "but skill.md's action map never mentions it")


@pytest.mark.parametrize("flag", _params(MANUAL_FLAGS, "flag"))
def test_documented_flag_is_accepted(flag):
    assert flag in PARSER_FLAGS, (
        f"skill.md uses {flag}, but no parser action accepts it")


def test_action_map_extraction_is_not_vacuous():
    """Guard the manual parser: a table reformat must not empty the sets."""
    assert {"profile", "discover", "research", "draft", "queue", "send",
            "replies", "calendar", "suppress", "export", "purge", "stats",
            "check"} <= MANUAL_ACTIONS
    assert {"--prospect", "--body-file", "--subject", "--slots",
            "--confidence", "--reason", "--status"} <= MANUAL_FLAGS


def test_no_undeclared_manual_parser_mismatches():
    actual = {("action", name) for name in MANUAL_ACTIONS ^ PARSER_ACTIONS}
    actual |= {("flag", name) for name in MANUAL_FLAGS - PARSER_FLAGS}
    undeclared = actual - set(KNOWN_GAPS)
    assert not undeclared, f"undeclared manual/parser mismatches: {sorted(undeclared)}"
