"""从备份恢复 SQLite 数据库，默认只做校验（--dry-run 思路：不给 --target 就不写）。

为什么默认不写：恢复是覆盖操作，一旦指错文件就毁掉现有数据。
所以脚本默认只做三件事：打开备份、跑完整性检查、对比表与行数，然后告诉你「恢复会得到什么」。

用法（在 D:\\shedguard 下）：

    # 只看这个备份能不能用、里面有什么
    .venv\\Scripts\\python.exe server\\scripts\\restore_backup.py --backup <备份文件>

    # 真正恢复：先把现有库另存一份，再覆盖
    .venv\\Scripts\\python.exe server\\scripts\\restore_backup.py --backup <文件> --target <库>
"""

from __future__ import annotations

import argparse
import shutil
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

#: 恢复前会检查的关键表；缺了就说明这个备份不是我们的库。
EXPECTED_TABLES = ("images", "pets", "users", "alembic_version")


def inspect(backup_file: Path) -> dict[str, int]:
    """打开备份并返回「表名 -> 行数」；同时跑完整性检查。"""
    if not backup_file.is_file():
        msg = f"备份文件不存在: {backup_file}"
        raise SystemExit(msg)
    connection = sqlite3.connect(f"file:{backup_file}?mode=ro", uri=True)
    try:
        try:
            integrity = connection.execute("PRAGMA integrity_check").fetchone()
        except sqlite3.DatabaseError as exc:
            msg = f"备份不是可用的 SQLite 数据库: {backup_file}（{exc}）"
            raise SystemExit(msg) from exc
        if not integrity or integrity[0] != "ok":
            msg = f"备份损坏（integrity_check = {integrity}）"
            raise SystemExit(msg)
        tables = [
            row[0]
            for row in connection.execute(
                "select name from sqlite_master where type='table' and name not like 'sqlite_%'"
            )
        ]
        counts = {
            table: connection.execute(f'select count(*) from "{table}"').fetchone()[0]
            for table in tables
        }
        version = (
            connection.execute("select version_num from alembic_version").fetchone()
            if "alembic_version" in counts
            else None
        )
        if version:
            print(f"迁移版本：{version[0]}")
        return counts
    finally:
        connection.close()


def restore(backup_file: Path, target: Path) -> Path:
    """把备份覆盖到目标库；先给现有库留一份带时间戳的副本。"""
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    safety: Path | None = None
    if target.is_file():
        safety = target.with_name(f"{target.stem}-before-restore-{stamp}{target.suffix}")
        shutil.copy2(target, safety)
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(backup_file, target)
    return safety if safety is not None else target


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="从备份恢复数据库（默认只校验）")
    parser.add_argument("--backup", type=Path, required=True)
    parser.add_argument("--target", type=Path, default=None, help="不给就只校验，不写任何文件")
    parser.add_argument("--yes", action="store_true", help="真正覆盖时必须显式确认")
    args = parser.parse_args(argv)

    counts = inspect(args.backup)
    missing = [table for table in EXPECTED_TABLES if table not in counts]
    if missing:
        print(f"警告：备份缺少关键表 {missing}，看起来不是 shedguard 的库。")

    total = sum(counts.values())
    print(f"备份可读：{len(counts)} 张表，共 {total} 行")
    for table in ("images", "pets", "users", "shed_records", "alerts"):
        if table in counts:
            print(f"  {table}: {counts[table]}")

    if args.target is None:
        print("\n只做了校验，没有写任何文件。加 --target <库路径> --yes 才会恢复。")
        return 0
    if not args.yes:
        print("\n恢复会覆盖目标库，请加 --yes 确认。")
        return 1

    safety = restore(args.backup, args.target)
    print(f"\n已恢复：{args.target}")
    print(f"恢复前的库已另存：{safety}")
    print("如果是服务端在用这个库，请重启服务（它会自动跑迁移到最新版本）。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
