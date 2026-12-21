"""开发启动器只在 pytest 的临时目录操作。"""
import pytest

import main as launcher


@pytest.mark.parametrize("physical, expected", [
    (b"192.168.31.246\r\n", "192.168.31.246"),
    (b"", "10.0.0.2"),
])
def test_phone_address_prefers_physical_adapter(monkeypatch, physical, expected):
    from unittest.mock import MagicMock

    route = MagicMock()
    route.__enter__.return_value.getsockname.return_value = ("10.0.0.2", 1234)
    monkeypatch.setattr(launcher.sys, "platform", "win32")
    monkeypatch.setattr(launcher.subprocess, "check_output", lambda *a, **kw: physical)
    monkeypatch.setattr(launcher.socket, "socket", lambda *a: route)
    assert launcher.lan_ip() == expected


@pytest.fixture
def local(tmp_path, monkeypatch):
    monkeypatch.setattr(launcher, "ROOT", tmp_path)
    monkeypatch.setattr(launcher, "ENV_FILE", tmp_path / ".env")
    db = tmp_path / ".devdb"
    data = tmp_path / "backend" / "data"
    db.mkdir()
    (db / "PG_VERSION").write_text("16")
    (data / "media").mkdir(parents=True)
    (data / "media" / "sample").write_bytes(b"test")
    return db, data


def test_embedded_restart_refreshes_only_generated_dsn(local):
    db, data = local
    first = "postgresql://postgres:@127.0.0.1:51000/mytree"
    second = first.replace("51000", "51001")
    launcher.ensure_env_file({}, first, "initial", str(data))
    cur = launcher.read_env_file(launcher.ENV_FILE)
    assert launcher.database_mode(cur) == "embedded"
    launcher.ensure_env_file(cur, second, "unused", str(data))
    updated = launcher.read_env_file(launcher.ENV_FILE)
    assert updated == {**cur, "DATABASE_URL": second}
    legacy = launcher.ENV_FILE.read_text(encoding="utf-8").replace("DB_MODE=embedded\n", "")
    launcher.ENV_FILE.write_text(legacy, encoding="utf-8")
    assert launcher.database_mode(launcher.read_env_file(launcher.ENV_FILE)) == "embedded"
    launcher.ENV_FILE.write_text(f"DATABASE_URL={first}", encoding="utf-8")
    assert launcher.database_mode(launcher.read_env_file(launcher.ENV_FILE)) == "external"


def test_reset_refuses_external_custom_and_running(local, monkeypatch):
    db, data = local
    with pytest.raises(ValueError):
        launcher.reset_local({"DATABASE_URL": "postgresql://localhost/test"}, db, data, [])
    with pytest.raises(ValueError):
        launcher.reset_local({"DATA_DIR": str(data.parent)}, db, data, [])
    for d, m in [(db.parent, data), (db, data.parent)]:
        with pytest.raises(ValueError):
            launcher.reset_local({}, d, m, [])
    monkeypatch.setattr(launcher, "port_free", lambda port: False)
    with pytest.raises(ValueError):
        launcher.reset_local({}, db, data, [8000])
    (db / "postmaster.pid").touch()
    with pytest.raises(ValueError):
        launcher.reset_local({}, db, data, [])
    assert (data / "media" / "sample").read_bytes() == b"test"
    assert (db / "PG_VERSION").exists()


def test_reset_archives_both_and_leaves_other_data(local):
    db, data = local
    (data / "other").touch()
    launcher.reset_local({}, db, data, [])
    backup, = (launcher.ROOT / ".dev-backups").iterdir()
    assert (backup / "db" / "PG_VERSION").exists()
    assert (backup / "media" / "sample").read_bytes() == b"test"
    assert (data / "other").exists()
    assert not db.exists() and not (data / "media").exists()
