"""Shared fixtures for the outbound-agent test suite.

Import the engine as a module by path (single-file, no package install) and
provide a temp config + migrated vault. Keep this file small: tests own their
own data, this owns only the plumbing.
"""
import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def _load_engine():
    spec = importlib.util.spec_from_file_location(
        "outbound_agent", ROOT / "outbound_agent.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


oa = _load_engine()


@pytest.fixture
def config(tmp_path):
    """A loaded Config over the shipped template with temp storage paths."""
    cfg_path = tmp_path / "outbound.toml"
    cfg_path.write_text((ROOT / "outbound.toml").read_text(encoding="utf-8"),
                        encoding="utf-8")
    cfg = oa.Config(str(cfg_path))
    cfg.load()
    cfg.values["vault_dir"] = str(tmp_path / "outbound_data")
    cfg.values["artifacts_dir"] = str(tmp_path / "artifacts")
    return cfg


@pytest.fixture
def vault(tmp_path, config):
    """A migrated vault at the configured path."""
    v = oa.Vault(str(Path(config.get("vault_dir")) / "vault.db"))
    v.migrate()
    yield v
    if v.conn is not None:
        v.conn.close()
