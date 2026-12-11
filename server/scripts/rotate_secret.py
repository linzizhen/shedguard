"""把已保存的密文用新密钥重写一遍（密钥轮换的第 2 步）。

为什么需要：`SHEDGUARD_SECRET_KEY` 同时用于摄像头凭据加密与媒体令牌签名。
直接换掉密钥，旧密文就再也解不开。正确流程是三步：

1. 在 `server/.env` 里同时配置新密钥与旧密钥：
       SHEDGUARD_SECRET_KEY=<新>
       SHEDGUARD_SECRET_KEY_PREVIOUS=<旧>
   重启服务（此时读取用「新→旧」回退，一切正常）。
2. 运行本脚本：用旧密钥解出每一条密文，再用新密钥重新加密写回。
3. 再运行一次并加 `--check`：确认所有密文都能用**当前密钥**解开，
   然后才可以把 `SHEDGUARD_SECRET_KEY_PREVIOUS` 删掉。

安全性：
- 默认只打印计划（dry-run），`--apply` 才写库；
- 只有「旧密钥能解、新密钥解不开」的行才会被重写；
- 任何一行新旧都解不开时**整体中止**，不写一半；
- 脚本读的是 `server/.env`（已被 gitignore），不会打印密钥本身。
"""

from __future__ import annotations

import argparse
import sqlite3
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

REPO = Path(__file__).resolve().parents[2]
ENV_FILE = REPO / "server" / ".env"
DEFAULT_DB = REPO / "data" / "shedguard.db"


def read_keys(env_file: Path) -> tuple[str, str]:
    """从 .env 读出（当前密钥，旧密钥）；只认这两个键，其余忽略。"""
    if not env_file.is_file():
        msg = f"找不到 {env_file}，请先配置 SHEDGUARD_SECRET_KEY"
        raise SystemExit(msg)
    values: dict[str, str] = {}
    for line in env_file.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, _, value = stripped.partition("=")
        values[key.strip()] = value.strip()
    current = values.get("SHEDGUARD_SECRET_KEY", "")
    previous = values.get("SHEDGUARD_SECRET_KEY_PREVIOUS", "")
    if not current:
        msg = "server/.env 里没有 SHEDGUARD_SECRET_KEY"
        raise SystemExit(msg)
    return current, previous


def _decrypt(key: str, token: str) -> bytes | None:
    try:
        return Fernet(key.encode("ascii")).decrypt(token.encode("ascii"))
    except (InvalidToken, ValueError):
        return None


def _encrypt(key: str, payload: bytes) -> str:
    return Fernet(key.encode("ascii")).encrypt(payload).decode("ascii")


def plan_and_apply(db: Path, current: str, previous: str, *, apply: bool) -> int:
    connection = sqlite3.connect(db)
    connection.row_factory = sqlite3.Row
    try:
        rows = connection.execute(
            "select id, label, secret_enc from cameras "
            "where secret_enc is not null and secret_enc != ''"
        ).fetchall()
        print(f"共 {len(rows)} 条带凭据的摄像头记录")

        reencrypt: list[tuple[str, str]] = []
        unreadable: list[str] = []
        already_current = 0
        for row in rows:
            token = row["secret_enc"]
            plain = _decrypt(current, token)
            if plain is not None:
                already_current += 1
                continue
            plain = _decrypt(previous, token) if previous else None
            if plain is None:
                unreadable.append(f"{row['id']}（{row['label']}）")
                continue
            reencrypt.append((row["id"], _encrypt(current, plain)))

        print(f"  已经是当前密钥：{already_current}")
        print(f"  需要重写（旧密钥可解）：{len(reencrypt)}")
        print(f"  两把都解不开：{len(unreadable)}")
        for item in unreadable:
            print(f"    ✗ {item}")

        if unreadable:
            print("\n有记录两把密钥都解不开，已中止，未写入任何改动。")
            print("请先确认旧密钥是否正确（这些行可能是更早的密钥加密的）。")
            return 1
        if not reencrypt:
            print("\n没有需要重写的记录：所有密文都能用当前密钥解开。")
            return 0
        if not apply:
            print("\n这是预演（dry-run）。加 --apply 才会写库。")
            return 0

        with connection:  # 事务：全部成功或全部回滚
            connection.executemany(
                "update cameras set secret_enc = ? where id = ?",
                [(token, camera_id) for camera_id, token in reencrypt],
            )
        print(f"\n已重写 {len(reencrypt)} 条。请再运行一次 --check 确认，然后删掉旧密钥配置。")
        return 0
    finally:
        connection.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="用新密钥重写已保存的密文")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--env", type=Path, default=ENV_FILE)
    parser.add_argument("--apply", action="store_true", help="真正写库（默认只预演）")
    parser.add_argument(
        "--check", action="store_true", help="只确认全部密文都能用当前密钥解开（不依赖旧密钥）"
    )
    args = parser.parse_args(argv)

    if not args.db.is_file():
        msg = f"数据库不存在: {args.db}"
        raise SystemExit(msg)
    current, previous = read_keys(args.env)
    if args.check:
        return plan_and_apply(args.db, current, "", apply=False)
    if not previous:
        print(
            "还没有配置 SHEDGUARD_SECRET_KEY_PREVIOUS。\n"
            "轮换流程：先把旧密钥写到这一行、重启服务，再运行本脚本。\n"
            "如果你已经重写过、只想确认，请加 --check。"
        )
        return 1
    return plan_and_apply(args.db, current, previous, apply=args.apply)


if __name__ == "__main__":
    raise SystemExit(main())