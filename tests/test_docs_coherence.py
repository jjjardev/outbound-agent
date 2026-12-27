"""Docs coherence guards: revision, hash, schema, presets, and token rule.

Pins the human/agent documentation to the frozen contract and the engine's
own defaults so stale revision claims or missing §13.6 keys fail CI.
"""
from __future__ import annotations

import hashlib
import importlib.util
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPEC_PATH = ROOT / "spec" / "spec.md"
SPEC = SPEC_PATH.read_text(encoding="utf-8")


def _load_engine():
    spec = importlib.util.spec_from_file_location(
        "outbound_agent_docs", ROOT / "outbound_agent.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _contract_identity():
    rev = re.search(r"^\| Status \| FROZEN \(revision (\d+)\)", SPEC, re.MULTILINE)
    decisions = re.search(r"^\| Decisions \| (\d+) \(D1 to D", SPEC, re.MULTILINE)
    amendments = [int(n) for n in
                  re.findall(r"^## \d+\. Amendment (\d+)", SPEC, re.MULTILINE)]
    assert rev and decisions and amendments
    return int(rev.group(1)), int(decisions.group(1)), max(amendments)


def test_agents_and_readme_cite_the_current_contract():
    revision, decisions, amendments = _contract_identity()
    for name in ("AGENTS.md", "README.md"):
        text = (ROOT / name).read_text(encoding="utf-8")
        assert f"revision {revision}" in text, name
        assert f"Amendments 1-{amendments}" in text, name
    handoff = (ROOT / "HANDOFF.md").read_text(encoding="utf-8")
    assert f"revision {revision}" in handoff
    assert f"{decisions} decisions" in handoff


def test_handoff_contract_hash_matches_the_frozen_spec():
    revision, _decisions, _amendments = _contract_identity()
    handoff = (ROOT / "HANDOFF.md").read_text(encoding="utf-8")
    assert f"revision {revision}" in handoff
    match = re.search(r"SHA-256: `([0-9a-f]{64})`", handoff)
    assert match, "HANDOFF.md must record the spec SHA-256"
    actual = hashlib.sha256(SPEC_PATH.read_bytes()).hexdigest()
    assert match.group(1) == actual


def test_spec_13_6_keys_match_the_engine_defaults():
    oa = _load_engine()
    section = SPEC.split("### 13.6", 1)[1].split("### 13.7", 1)[0]
    documented = set(re.findall(
        r"^\| `(web_[a-z_]+)` \|", section, re.MULTILINE))
    assert documented == set(oa._WEB_DEFAULTS)
    assert set(oa._WEB_RELOADABLE) <= set(oa._WEB_DEFAULTS)
    assert set(oa._WEB_STARTUP_ONLY) <= set(oa._WEB_DEFAULTS)
    assert set(oa._WEB_RELOADABLE) | set(oa._WEB_STARTUP_ONLY) == set(
        oa._WEB_DEFAULTS)


def test_readme_skill_handbook_document_schema_presets_and_token():
    oa = _load_engine()
    for name in ("README.md", "skill.md", "HANDOFF.md"):
        text = (ROOT / name).read_text(encoding="utf-8")
        assert "OUTBOUND_WEB_TOKEN" in text, name
        assert "serve" in text, name
        for key in oa._WEB_DEFAULTS:
            assert key in text, f"{name} omits {key}"
        for preset in oa.WEB_PRESETS:
            assert preset in text, f"{name} omits preset {preset}"
    toml = (ROOT / "outbound.toml").read_text(encoding="utf-8")
    for key in oa._WEB_DEFAULTS:
        assert f"# {key} =" in toml, f"outbound.toml omits {key}"
    for preset in oa.WEB_PRESETS:
        assert preset in toml, f"outbound.toml omits preset {preset}"


def test_skill_manual_does_not_claim_no_web_ui():
    text = (ROOT / "skill.md").read_text(encoding="utf-8")
    assert "AC-104 - No web UI is added." not in text
    assert "scoped by 3.132" in text
