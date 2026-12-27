#!/usr/bin/env python3
"""check_version.py: assert the engine version is consistent across the tree.

Maintainer gate, stdlib only. It asserts:
  1. outbound_agent.VERSION is semver (MAJOR.MINOR.PATCH).
  2. `outbound_agent.py version` prints exactly `outbound-agent <VERSION>`.
  3. Every `outbound-agent <X.Y.Z>` mention in tracked *.md/*.py/*.toml files
     matches VERSION. This script and its test are ignored: they carry version
     literals as fixtures.
  4. SKILL.md frontmatter version and the newest CHANGELOG release heading
     match VERSION.

Exit codes: 0 consistent, 1 inconsistent, 2 usage or IO error.
"""
from __future__ import annotations

import argparse
import importlib.util
import re
import subprocess
import sys
from pathlib import Path

SEMVER_RE = re.compile(
    r"^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)"
    r"(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?$")
MENTION_RE = re.compile(
    r"outbound-agent\s+([0-9]+\.[0-9]+\.[0-9]+(?:[-+][0-9A-Za-z.-]+)?)")
SCANNED_SUFFIXES = {".md", ".py", ".toml"}
IGNORED_FILES = {"tools/check_version.py", "tests/test_tools.py"}
SKIP_DIRS = {
    ".git", ".venv", "__pycache__", ".pytest_cache", ".ruff_cache",
    "outbound_data", "artifacts", "node_modules",
}


class CheckError(Exception):
    """IO or environment failure: exit 2."""


def default_root() -> Path:
    """The project root: this script lives in <root>/tools/."""
    return Path(__file__).resolve().parent.parent


def is_semver(value: str | None) -> bool:
    return isinstance(value, str) and bool(SEMVER_RE.fullmatch(value))


def load_engine(root: Path):
    """Import <root>/outbound_agent.py as a module (no package install)."""
    path = root / "outbound_agent.py"
    if not path.is_file():
        raise CheckError(f"engine not found: {path}")
    spec = importlib.util.spec_from_file_location("outbound_agent", path)
    if spec is None or spec.loader is None:
        raise CheckError(f"cannot load engine: {path}")
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
    except Exception as exc:
        raise CheckError(f"cannot import engine {path}: {exc}") from exc
    return module


def tracked_files(root: Path) -> list[Path]:
    """Git-tracked files, or every file when root is not a git work tree."""
    try:
        proc = subprocess.run(
            ["git", "-C", str(root), "ls-files", "-z"],
            capture_output=True, check=False, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        proc = None
    if proc is not None and proc.returncode == 0:
        names = proc.stdout.decode("utf-8", "surrogateescape").split("\0")
        return [root / name for name in names if name]
    try:
        return sorted(
            path for path in root.rglob("*")
            if path.is_file()
            and not SKIP_DIRS.intersection(path.relative_to(root).parts))
    except OSError as exc:
        raise CheckError(f"cannot walk {root}: {exc}") from exc


def check_version_command(root: Path, version: str) -> list[str]:
    """Assert the engine's `version` action prints exactly one expected line."""
    engine = root / "outbound_agent.py"
    try:
        proc = subprocess.run(
            [sys.executable, str(engine), "version"],
            capture_output=True, text=True, check=False, timeout=120,
            cwd=str(root))
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise CheckError(f"cannot run {engine} version: {exc}") from exc
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout).strip()
        return [f"engine version command exited {proc.returncode}: {detail}"]
    expected = f"outbound-agent {version}"
    lines = proc.stdout.splitlines()
    if lines != [expected]:
        got = " | ".join(lines) if lines else "<no output>"
        return [f"engine version output {got!r}, expected {expected!r}"]
    return []


def check_mentions(root: Path, version: str) -> list[str]:
    """Every `outbound-agent <X.Y.Z>` mention in tracked docs/code must match."""
    problems = []
    for path in tracked_files(root):
        rel = path.relative_to(root).as_posix()
        if rel in IGNORED_FILES or path.suffix not in SCANNED_SUFFIXES:
            continue
        if not path.is_file():
            continue  # tracked but deleted in the working tree
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise CheckError(f"cannot read {rel}: {exc}") from exc
        for lineno, line in enumerate(text.splitlines(), 1):
            for match in MENTION_RE.finditer(line):
                found = match.group(1)
                if found != version:
                    problems.append(
                        f"{rel}:{lineno}: mentions outbound-agent {found}, "
                        f"engine VERSION is {version}")
    return problems


def _read_optional(path: Path) -> str | None:
    if not path.is_file():
        return None
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise CheckError(f"cannot read {path}: {exc}") from exc


def check_skill_metadata(root: Path, version: str) -> list[str]:
    """SKILL.md's marketplace frontmatter version must match VERSION."""
    text = _read_optional(root / "SKILL.md")
    if text is None:
        return []
    front = re.match(r"^---\s*\n(.*?)\n---", text, re.DOTALL)
    if not front:
        return ["SKILL.md has no YAML frontmatter"]
    found = re.search(r"^[ \t]*version:\s*(\S+)\s*$", front.group(1),
                      re.MULTILINE)
    if not found:
        return ["SKILL.md frontmatter has no version field"]
    if found.group(1) != version:
        return [f"SKILL.md metadata version {found.group(1)}, "
                f"engine VERSION is {version}"]
    return []


def check_changelog_release(root: Path, version: str) -> list[str]:
    """The newest CHANGELOG release heading must match VERSION."""
    text = _read_optional(root / "CHANGELOG.md")
    if text is None:
        return []
    headings = re.findall(
        r"^## \[(\d+\.\d+\.\d+)\]", text, re.MULTILINE)
    if not headings:
        return []
    if headings[0] != version:
        return [f"CHANGELOG.md latest release {headings[0]}, "
                f"engine VERSION is {version}"]
    return []


def check(root: Path, engine=None) -> list[str]:
    """Return every inconsistency; an empty list means the tree is consistent."""
    root = Path(root).resolve()
    engine = load_engine(root) if engine is None else engine
    version = getattr(engine, "VERSION", None)
    if not is_semver(version):
        # Every dependent check compares against VERSION: report the root cause.
        return [f"VERSION {version!r} is not semver (MAJOR.MINOR.PATCH)"]
    problems = check_version_command(root, version)
    problems.extend(check_mentions(root, version))
    problems.extend(check_skill_metadata(root, version))
    problems.extend(check_changelog_release(root, version))
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="check_version",
        description="Assert outbound_agent.VERSION matches the version command "
                    "and every tracked mention.")
    parser.add_argument(
        "--root", type=Path, default=default_root(),
        help="project root (default: the parent of this script's directory)")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    try:
        engine = load_engine(root)
        problems = check(root, engine)
    except CheckError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    for problem in problems:
        print(f"INCONSISTENT: {problem}", file=sys.stderr)
    if problems:
        return 1
    print(f"ok: outbound-agent {engine.VERSION} is consistent")
    return 0


if __name__ == "__main__":
    sys.exit(main())
