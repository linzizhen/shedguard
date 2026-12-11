"""备份与恢复脚本的测试：备份必须一致、可校验，恢复必须默认不写。"""

from __future__ import annotations

import importlib.util
import sqlite3
import sys
from pathlib import Path
from types import ModuleType

import pytest

# tests/unit/<本文件> → parents[2] 是 server/，再上一级才是仓库根。
REPO = Path(__file__).resolve().parents[3]
SCRIPTS = REPO / "server" / "scripts"


def _load(name: str) -> ModuleType:
    """脚本不在包里，按文件路径加载。"""
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _make_db(path: Path) -> None:
    """造一个有表有数据的库，模拟真实库。"""
    connection = sqlite3.connect(path)
    connection.executescript(
        """
        create table alembic_version (version_num varchar(32) not null primary key);
        insert into alembic_version values ('0015');
        create table users (id varchar(36) primary key, token_hash varchar(64));
        create table pets (id varchar(36) primary key, name varchar(64));
        create table images (id varchar(36) primary key, rel_path text);
        insert into users values ('u1', 'hash1');
        insert into pets values ('p1', '小橘');
        insert into images values ('i1', 'images/2026-12-10/x.jpg');
        """
    )
    connection.commit()
    connection.close()


class TestBackup:
    def test_backup_is_consistent_and_keeps_rows(self, workdir: Path) -> None:
        backup_module = _load("backup_database")
        db = workdir / "shedguard.db"
        _make_db(db)

        target = backup_module.backup(db, keep=7)

        assert target.is_file()
        connection = sqlite3.connect(target)
        try:
            assert connection.execute("select count(*) from pets").fetchone()[0] == 1
            version = connection.execute("select version_num from alembic_version").fetchone()
            assert version[0] == "0015"
        finally:
            connection.close()

    def test_backup_prunes_to_keep(self, workdir: Path) -> None:
        backup_module = _load("backup_database")
        db = workdir / "shedguard.db"
        _make_db(db)
        backups = workdir / "backups"
        backups.mkdir()
        for index in range(5):
            (backups / f"shedguard-2026010{index}T000000Z.db").write_bytes(b"old")

        backup_module.backup(db, keep=3)

        remaining = sorted(path.name for path in backups.glob("shedguard-*.db"))
        # 3 份旧的保留 + 1 份新的
        assert len(remaining) == 3
        assert remaining[-1].startswith("shedguard-2026") and "old" not in (
            backups / remaining[-1]
        ).read_bytes().decode("latin-1", "ignore")

    def test_missing_db_is_a_clear_error(self, workdir: Path) -> None:
        backup_module = _load("backup_database")
        with pytest.raises(SystemExit, match="数据库不存在"):
            backup_module.backup(workdir / "nope.db")


class TestRestore:
    def test_inspect_reads_counts_without_writing(self, workdir: Path) -> None:
        backup_module = _load("backup_database")
        restore_module = _load("restore_backup")
        db = workdir / "shedguard.db"
        _make_db(db)
        target_backup = backup_module.backup(db, keep=7)

        counts = restore_module.inspect(target_backup)

        assert counts["pets"] == 1
        assert counts["users"] == 1
        assert counts["images"] == 1

    def test_cli_without_target_writes_nothing(
        self, workdir: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        backup_module = _load("backup_database")
        restore_module = _load("restore_backup")
        db = workdir / "shedguard.db"
        _make_db(db)
        target_backup = backup_module.backup(db, keep=7)

        exit_code = restore_module.main(["--backup", str(target_backup)])

        assert exit_code == 0
        output = capsys.readouterr().out
        assert "没有写任何文件" in output

    def test_restore_requires_yes(self, workdir: Path) -> None:
        backup_module = _load("backup_database")
        restore_module = _load("restore_backup")
        db = workdir / "shedguard.db"
        _make_db(db)
        target_backup = backup_module.backup(db, keep=7)

        exit_code = restore_module.main(
            ["--backup", str(target_backup), "--target", str(db)]
        )
        assert exit_code == 1

    def test_restore_keeps_a_copy_of_the_previous_db(self, workdir: Path) -> None:
        backup_module = _load("backup_database")
        restore_module = _load("restore_backup")
        db = workdir / "shedguard.db"
        _make_db(db)
        target_backup = backup_module.backup(db, keep=7)

        # 改坏现有库，再恢复
        connection = sqlite3.connect(db)
        connection.execute("delete from pets")
        connection.commit()
        connection.close()

        exit_code = restore_module.main(
            ["--backup", str(target_backup), "--target", str(db), "--yes"]
        )
        assert exit_code == 0

        connection = sqlite3.connect(db)
        try:
            assert connection.execute("select count(*) from pets").fetchone()[0] == 1
        finally:
            connection.close()
        safety = list(workdir.glob("shedguard-before-restore-*.db"))
        assert len(safety) == 1

    def test_corrupt_backup_is_refused(self, workdir: Path) -> None:
        restore_module = _load("restore_backup")
        broken = workdir / "broken.db"
        broken.write_bytes(b"this is not a sqlite file" * 10)

        with pytest.raises(SystemExit):
            restore_module.inspect(broken)
