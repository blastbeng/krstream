from __future__ import annotations

from pathlib import Path

from krstream.__main__ import main

BASE_ENV = {
    "KRSTREAM_API_TOKEN": "x" * 24,
    "KRSTREAM_PRIMARY_BASE_URL": "https://source.invalid",
}


def test_migrate_only_creates_the_file_and_is_idempotent(tmp_path, monkeypatch) -> None:
    db_path = tmp_path / "data" / "krstream.sqlite3"
    monkeypatch.setenv("KRSTREAM_DB_PATH", str(db_path))
    for key, value in BASE_ENV.items():
        monkeypatch.setenv(key, value)

    assert main(["--migrate-only"]) == 0
    assert db_path.exists()
    size = Path(db_path).stat().st_size

    assert main(["--migrate-only"]) == 0
    assert Path(db_path).stat().st_size >= size


def test_configuration_error_exits_before_touching_the_database(
    tmp_path, monkeypatch, capsys
) -> None:
    monkeypatch.setenv("KRSTREAM_DB_PATH", str(tmp_path / "krstream.sqlite3"))
    monkeypatch.delenv("KRSTREAM_API_TOKEN", raising=False)

    assert main(["--migrate-only"]) == 2
    assert "configuration error" in capsys.readouterr().err
    assert not (tmp_path / "krstream.sqlite3").exists()
