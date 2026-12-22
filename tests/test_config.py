"""Config tests: TOML load, env overrides, default creation, secret refusal.

Contract: spec/spec.md 3.6, 3.46, 3.47 and D52/D62/D68.
"""
import re

import pytest

from conftest import ROOT, oa


@pytest.fixture(autouse=True)
def clean_outbound_env(monkeypatch):
    """Keep ambient OUTBOUND_* variables out of precedence assertions."""
    for env in oa.Config.ENV_MAP.values():
        monkeypatch.delenv(env, raising=False)


@pytest.fixture
def config(tmp_path):
    """Config over the shipped template, minus its `secret_file` line.

    The skeleton's SECRET_KEY_RE matches the template's own `secret_file`
    key, so the conftest fixture cannot load it; this keeps every other value.
    """
    template = (ROOT / "outbound.toml").read_text(encoding="utf-8")
    lines = [line for line in template.splitlines()
             if not line.strip().startswith("secret_file")]
    cfg_path = tmp_path / "outbound.toml"
    cfg_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    cfg = oa.Config(str(cfg_path))
    cfg.load()
    cfg.values["vault_dir"] = str(tmp_path / "outbound_data")
    cfg.values["artifacts_dir"] = str(tmp_path / "artifacts")
    return cfg


def test_toml_values_load(config):
    assert config.get("timezone") == "UTC"
    assert config.get("daily_limit") == 20
    assert config.get("hourly_limit") == 5
    assert config.get("smtp_port") == 587
    assert config.get("imap_ssl") is True
    assert config.get("mx_check") is False
    assert config.get("followup_delay_bd") == 3


def test_toml_loads_custom_values(config):
    config.path.write_text(
        'timezone = "Asia/Manila"\ndaily_limit = 3\n[custom]\nflag = true\n',
        encoding="utf-8")
    values = config.load()
    assert values["timezone"] == "Asia/Manila"
    assert values["daily_limit"] == 3
    assert values["custom"] == {"flag": True}


def test_env_overrides_toml(config, monkeypatch):
    assert config.get("daily_limit") == 20
    monkeypatch.setenv("OUTBOUND_DAILY_LIMIT", "7")
    config.load()
    # env values stay strings; consumers coerce them (D52)
    assert config.get("daily_limit") == "7"


def test_env_override_leaves_other_keys_alone(config, monkeypatch):
    monkeypatch.setenv("OUTBOUND_TZ", "Asia/Manila")
    config.load()
    assert config.get("timezone") == "Asia/Manila"
    assert config.get("hourly_limit") == 5


def test_missing_config_is_created_with_warning(tmp_path, capsys):
    path = tmp_path / "outbound.toml"
    oa.Config(str(path)).load()
    err = capsys.readouterr().err
    assert "warning: created default config" in err
    assert path.is_file()
    text = path.read_text(encoding="utf-8")
    assert 'vault_dir = "outbound_data"' in text
    # a later load reads the created defaults back
    reloaded = oa.Config(str(path)).load()
    assert reloaded["vault_dir"] == "outbound_data"
    assert reloaded["daily_limit"] == 20


@pytest.mark.parametrize("key", ["smtp_password", "imap_password", "api_key",
                                "github_token", "client_secret",
                                "private_key", "passphrase"])
def test_secret_shaped_key_raises(tmp_path, key):
    path = tmp_path / "outbound.toml"
    path.write_text(f'timezone = "UTC"\n{key} = "not-a-real-secret"\n',
                    encoding="utf-8")
    with pytest.raises(oa.OutboundError, match=re.escape(key)):
        oa.Config(str(path)).load()


def test_get_falls_back_to_default(config):
    assert config.get("no_such_key") is None
    assert config.get("no_such_key", "fallback") == "fallback"


@pytest.mark.xfail(reason="pending engine: CLI precedence", strict=False)
def test_cli_flag_overrides_env(config, monkeypatch):
    """D52/D94 require CLI > env, but Config.load accepts no CLI values yet."""
    monkeypatch.setenv("OUTBOUND_TZ", "Asia/Manila")
    config.load()
    args = oa.build_parser().parse_args(
        ["--timezone", "America/New_York", "version"])
    assert config.get("timezone") == args.timezone
