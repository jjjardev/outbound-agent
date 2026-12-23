"""Discover target type and batch limit (Amendment 1).

Contract: spec/spec.md 3.70, 3.81, 3.85, AC-98, AC-103, D127, D154.
"""
import json
import sqlite3

import pytest

from conftest import oa


def _config(tmp_path, **values):
    lines = [f'vault_dir = "{(tmp_path / "outbound_data").as_posix()}"',
             f'artifacts_dir = "{(tmp_path / "artifacts").as_posix()}"']
    lines += [f"{key} = {json.dumps(value)}" for key, value in values.items()]
    path = tmp_path / "outbound.toml"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def _results(tmp_path, items):
    path = tmp_path / "results.json"
    path.write_text(json.dumps(items), encoding="utf-8")
    return path


def _items(count):
    return [{"company": f"Co{i}", "person": f"Person {i}",
             "email": f"p{i}@example.com"} for i in range(1, count + 1)]


def _discover(tmp_path, capsys, results, *extra):
    config = _config(tmp_path)
    code = oa.main(["--config", str(config), "--json", "discover",
                    "--query", "acme", "--results", str(results), *extra])
    out, err = capsys.readouterr()
    return code, out, err


def _vault(tmp_path):
    vault = oa.Vault(str(tmp_path / "outbound_data" / "vault.db"))
    vault.migrate()
    return vault


def test_schema_v2_adds_target_type_and_leaves_existing_rows_null(tmp_path):
    db = tmp_path / "vault.db"
    conn = sqlite3.connect(str(db))
    conn.executescript(oa.MIGRATIONS[1])
    conn.execute("PRAGMA user_version = 1")
    conn.execute(
        "INSERT INTO prospects (company, person, email, created_at, updated_at) "
        "VALUES ('Acme', 'Ada', 'ada@example.com', 't', 't')")
    conn.commit()
    conn.close()

    vault = oa.Vault(str(db))
    assert vault.migrate() == oa.SCHEMA_VERSION
    # Amendment 2 raised the version to 3; migration 2 still adds target_type.
    assert oa.SCHEMA_VERSION >= 2
    columns = {r[1] for r in vault.connect().execute("PRAGMA table_info(prospects)")}
    assert "target_type" in columns
    row = vault.connect().execute(
        "SELECT email, target_type FROM prospects").fetchone()
    assert (row["email"], row["target_type"]) == ("ada@example.com", None)
    vault.conn.close()


@pytest.mark.parametrize(("given", "stored"),
                         [("organization", "organization"), ("Person", "person")])
def test_ac98_target_type_is_stored_lowercase_in_json_and_export(
        tmp_path, capsys, given, stored):
    results = _results(tmp_path, [{"company": "Acme", "person": "Ada",
                                   "email": "ada@example.com"}])
    code, out, err = _discover(tmp_path, capsys, results, "--target-type", given)
    assert code == 0, err
    prospect = json.loads(out)["data"]["prospects"][0]
    assert prospect["target_type"] == stored

    vault = _vault(tmp_path)
    record = vault.export_records()["records"][0]
    assert record["prospect"]["target_type"] == stored
    vault.conn.close()


def test_ac98_unknown_target_type_exits_two(tmp_path, capsys):
    results = _results(tmp_path, _items(1))
    code, _out, err = _discover(tmp_path, capsys, results, "--target-type", "robot")
    assert code == 2
    assert "target type" in err
    assert "organization" in err and "person" in err


def test_ac103_discover_defaults_to_a_ten_prospect_batch(tmp_path, capsys):
    code, out, _err = _discover(tmp_path, capsys, _results(tmp_path, _items(12)))
    assert code == 0
    assert len(json.loads(out)["data"]["prospects"]) == 10


def test_ac103_limit_overrides_the_default_batch(tmp_path, capsys):
    code, out, _err = _discover(tmp_path, capsys, _results(tmp_path, _items(12)),
                               "--limit", "3")
    assert code == 0
    assert len(json.loads(out)["data"]["prospects"]) == 3


def test_discover_regression_dedupes_and_records_source(tmp_path, capsys):
    items = [
        {"company": "Acme", "person": "Ada", "email": "ada@example.com"},
        {"company": "Acme", "person": "Ada", "email": "ada@example.com"},
        {"company": "Acme", "person": "Ada", "email": None},
        {"company": "Beta", "person": "Bo", "email": "bo@example.com"},
    ]
    code, out, _err = _discover(tmp_path, capsys, _results(tmp_path, items))
    assert code == 0
    prospects = json.loads(out)["data"]["prospects"]
    assert [(p["company"], p["person"]) for p in prospects] == [
        ("Acme", "Ada"), ("Beta", "Bo")]
    assert all(p["source_tool"] == "mcp" and p["source_query"] == "acme"
               for p in prospects)


def test_target_type_never_backfills_an_existing_prospect(tmp_path, capsys):
    results = _results(tmp_path, _items(1))
    assert _discover(tmp_path, capsys, results)[0] == 0
    assert _discover(tmp_path, capsys, results, "--target-type", "person")[0] == 0
    vault = _vault(tmp_path)
    rows = vault.connect().execute("SELECT target_type FROM prospects").fetchall()
    assert [row["target_type"] for row in rows] == [None]
    vault.conn.close()
