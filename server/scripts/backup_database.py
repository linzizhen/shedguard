"""SQLite 在线备份与恢复。

为什么不能直接复制 .db 文件：运行中的 SQLite 可能正处于 WAL / 回滚日志的中间状态，
直接复制会得到损坏的库。正确做法是调用 SQLite 自己的备份 API（`Connection.backup`），
它会拿一把读锁、按页复制，得到的一定是一致的快照。

用法（在 D:\\shedguard 下）：

    .venv\\Scripts\\python.exe server\\scripts\\backup_database.py
    .venv\\Scripts\\python.exe server\\scripts\\backup_database.py --db <库文件> --keep 7
    .venv\\Scripts\\python.exe server\\scripts\\restore_backup.py --backup <文件>
    .venv\\Scripts\\python.exe server\\scripts\\restore_backup.py --backup <文件> --target <库>

备份放在数据库同目录的 backups/ 下，文件名带 UTC 时间戳；默认保留最近 7 份。
照片目录不在这里备份（太大），文档里说明要用户自己拷到外部硬盘。
"""

from __future__ import annotations

import argparse
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def default_db() -> Path:
    """默认库位置：data/shedguard.db（与配置的 data_dir 默认值一致）。"""
    return REPO / "data" / "shedguard.db"


def backup(db: Path, *, keep: int = 7) -> Path:
    if not db.is_file():
        msg = f"数据库不存在: {db}"
        raise SystemExit(msg)
    target_dir = db.parent / "backups"
    target_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    target = target_dir / f"{db.stem}-{stamp}.db"

    source = sqlite3.connect(db)
    destination = sqlite3.connect(target)
    try:
        source.backup(destination)
    finally:
        destination.close()
        source.close()

    # 校验：备份必须能打开且通过完整性检查，否则宁可报错也不要留一个坏备份。
    check = sqlite3.connect(target)
    try:
        result = check.execute("PRAGMA integrity_check").fetchone()
    finally:
        check.close()
    if not result or result[0] != "ok":
        target.unlink(missing_ok=True)
        msg = f"备份完整性检查失败: {result}"
        raise SystemExit(msg)

    _prune(target_dir, db.stem, keep)
    return target


def _prune(target_dir: Path, stem: str, keep: int) -> list[Path]:
    """只保留最近 `keep` 份；返回被删掉的。keep<=0 表示不清理。"""
    if keep <= 0:
        return []
    backups = sorted(target_dir.glob(f"{stem}-*.db"), key=lambda path: path.name)
    removed: list[Path] = []
    for old in backups[:-keep]:
        old.unlink(missing_ok=True)
        removed.append(old)
    return removed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="SQLite 在线备份")
    parser.add_argument("--db", type=Path, default=default_db())
    parser.add_argument("--keep", type=int, default=7, help="保留最近几份（0 = 不清理）")
    args = parser.parse_args(argv)

    target = backup(args.db, keep=args.keep)
    size = target.stat().st_size
    print(f"备份完成：{target}（{size / 1024:.1f} KB）")
    print("注意：照片文件不在备份里，请把 data/images 单独拷到外部硬盘。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
