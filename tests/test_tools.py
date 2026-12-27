"""Tests for tools/check_version.py, the version-consistency gate."""
import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
CHECKER = ROOT / "tools" / "check_version.py"

FIXTURE_ENGINE = '''\
"""Minimal engine stand-in for checker fixtures."""
import sys

VERSION = "1.2.3"


def main(argv):
    if argv == ["version"]:
        print(f"outbound-agent {VERSION}")
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
'''


def _load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


check_version = _load(CHECKER, "check_version")


def run_checker(root: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(CHECKER), "--root", str(root)],
        capture_output=True, text=True, check=False, timeout=180)


def write_fixture(root: Path) -> None:
    (root / "outbound_agent.py").write_text(FIXTURE_ENGINE, encoding="utf-8")


def test_consistent_tree_passes():
    result = run_checker(ROOT)
    assert result.returncode == 0, result.stderr
    assert result.stdout.startswith("ok:")


def test_mismatched_hardcoded_version_exits_1(tmp_path):
    write_fixture(tmp_path)
    (tmp_path / "README.md").write_text(
        "Install outbound-agent 9.9.9 for the old release.\n", encoding="utf-8")
    (tmp_path / "NOTES.md").write_text(
        "Current release: outbound-agent 1.2.3.\n", encoding="utf-8")
    result = run_checker(tmp_path)
    assert result.returncode == 1, (result.stdout, result.stderr)
    assert "README.md" in result.stderr
    assert "9.9.9" in result.stderr
    assert "NOTES.md" not in result.stderr


def test_malformed_version_fails_cleanly(monkeypatch):
    engine = _load(ROOT / "outbound_agent.py", "outbound_agent_under_test")
    monkeypatch.setattr(engine, "VERSION", "not-a-semver")
    problems = check_version.check(ROOT, engine)
    assert len(problems) == 1
    assert "semver" in problems[0]


def test_missing_engine_exits_2(tmp_path):
    result = run_checker(tmp_path)
    assert result.returncode == 2
    assert "outbound_agent.py" in result.stderr


def test_skill_and_changelog_versions_are_checked(tmp_path):
    write_fixture(tmp_path)
    (tmp_path / "SKILL.md").write_text(
        "---\nname: x\nversion: 9.9.9\n---\nbody\n", encoding="utf-8")
    (tmp_path / "CHANGELOG.md").write_text(
        "# Changelog\n\n## [Unreleased]\n\n## [8.8.8] - 2026-01-01\n",
        encoding="utf-8")
    result = run_checker(tmp_path)
    assert result.returncode == 1
    assert "SKILL.md" in result.stderr and "9.9.9" in result.stderr
    assert "CHANGELOG.md" in result.stderr and "8.8.8" in result.stderr


def test_skill_and_changelog_matching_versions_pass(tmp_path):
    write_fixture(tmp_path)
    (tmp_path / "SKILL.md").write_text(
        "---\nname: x\nversion: 1.2.3\n---\nbody\n", encoding="utf-8")
    (tmp_path / "CHANGELOG.md").write_text(
        "# Changelog\n\n## [Unreleased]\n\n## [1.2.3] - 2026-01-01\n",
        encoding="utf-8")
    result = run_checker(tmp_path)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("value", ["0.1.0", "1.2.3-rc.1", "10.20.30+build.5"])
def test_semver_accepts(value):
    assert check_version.is_semver(value)


@pytest.mark.parametrize("value", ["", "1.2", "v1.2.3", "01.2.3", "1.2.3.4"])
def test_semver_rejects(value):
    assert not check_version.is_semver(value)
