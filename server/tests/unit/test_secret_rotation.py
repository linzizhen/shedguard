"""密钥轮换的测试：新旧密钥并存时的读写行为，以及轮换脚本。

要证明的是「换密钥不会让用户重填密码」：
- 旧密文在新密钥 + 旧密钥的配置下仍能解开；
- 新写入的密文用新密钥；
- 脚本只在旧密钥可解时重写，任何一行解不开就整体中止。
"""

from __future__ import annotations

import importlib.util
import sqlite3
import sys
from pathlib import Path
from types import ModuleType

import pytest
from cryptography.fernet import Fernet

from shedguard_server.infra.crypto import (
    NullSecretBox,
    RotatingSecretBox,
    SecretBox,
    SecretBoxError,
    build_secret_box,
)

# tests/unit/<本文件> → parents[2] 是 server/，再上一级才是仓库根。
REPO = Path(__file__).resolve().parents[3]
SCRIPTS = REPO / "server" / "scripts"


def _load(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


class TestRotatingSecretBox:
    def test_old_ciphertext_still_readable_after_rotation(self) -> None:
        old = Fernet.generate_key().decode()
        new = Fernet.generate_key().decode()
        token = build_secret_box(old).encrypt({"password": "1234"})

        box = build_secret_box(new, old)
        assert isinstance(box, RotatingSecretBox)
        assert box.decrypt(token) == {"password": "1234"}

    def test_new_ciphertext_uses_current_key(self) -> None:
        old = Fernet.generate_key().decode()
        new = Fernet.generate_key().decode()
        box = build_secret_box(new, old)
        token = box.encrypt({"password": "5678"})

        # 只有新密钥、没有旧密钥时也能解开 → 说明确实用新密钥加密
        assert build_secret_box(new).decrypt(token) == {"password": "5678"}

    def test_unreadable_by_both_keys_gives_clear_error(self) -> None:
        old = Fernet.generate_key().decode()
        new = Fernet.generate_key().decode()
        stranger = build_secret_box(Fernet.generate_key().decode()).encrypt({"x": "y"})
        box = build_secret_box(new, old)
        with pytest.raises(SecretBoxError, match="新旧密钥都试过"):
            box.decrypt(stranger)

    def test_without_previous_returns_plain_box(self) -> None:
        assert isinstance(build_secret_box(Fernet.generate_key().decode()), SecretBox)

    def test_without_current_returns_null_box(self) -> None:
        assert isinstance(build_secret_box(""), NullSecretBox)

    def test_previous_without_current_is_rejected(self) -> None:
        with pytest.raises(SecretBoxError, match="当前密钥必须填写"):
            build_secret_box("", Fernet.generate_key().decode())


def _make_db(path: Path, tokens: list[str]) -> None:
    connection = sqlite3.connect(path)
    connection.executescript(
        """
        create table cameras (
            id varchar(36) primary key,
            label varchar(64) not null,
            secret_enc text
        );
        """
    )
    for index, token in enumerate(tokens):
        connection.execute(
            "insert into cameras values (?, ?, ?)", (f"cam{index}", f"摄像头{index}", token)
        )
    connection.commit()
    connection.close()


def _write_env(path: Path, current: str, previous: str) -> None:
    lines = [f"SHEDGUARD_SECRET_KEY={current}\n"]
    if previous:
        lines.append(f"SHEDGUARD_SECRET_KEY_PREVIOUS={previous}\n")
    path.write_text("".join(lines), encoding="utf-8")


class TestRotateScript:
    def test_dry_run_makes_no_changes(
        self, workdir: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        old = Fernet.generate_key().decode()
        new = Fernet.generate_key().decode()
        db = workdir / "shedguard.db"
        _make_db(db, [build_secret_box(old).encrypt({"p": "1"})])
        env = workdir / ".env"
        _write_env(env, new, old)

        rotate = _load("rotate_secret")
        assert rotate.main(["--db", str(db), "--env", str(env)]) == 0

        output = capsys.readouterr().out
        assert "需要重写（旧密钥可解）：1" in output
        assert "dry-run" in output
        # 库里还是旧密文
        connection = sqlite3.connect(db)
        token = connection.execute("select secret_enc from cameras").fetchone()[0]
        connection.close()
        with pytest.raises(SecretBoxError):
            build_secret_box(new).decrypt(token)

    def test_apply_rewrites_so_new_key_alone_works(self, workdir: Path) -> None:
        old = Fernet.generate_key().decode()
        new = Fernet.generate_key().decode()
        db = workdir / "shedguard.db"
        _make_db(db, [build_secret_box(old).encrypt({"p": "1"})])
        env = workdir / ".env"
        _write_env(env, new, old)

        rotate = _load("rotate_secret")
        assert rotate.main(["--db", str(db), "--env", str(env), "--apply"]) == 0

        connection = sqlite3.connect(db)
        token = connection.execute("select secret_enc from cameras").fetchone()[0]
        connection.close()
        # 只用新密钥就能解开 → 旧密钥可以退役
        assert build_secret_box(new).decrypt(token) == {"p": "1"}

    def test_unreadable_row_aborts_without_writing(self, workdir: Path) -> None:
        old = Fernet.generate_key().decode()
        new = Fernet.generate_key().decode()
        db = workdir / "shedguard.db"
        _make_db(
            db,
            [
                build_secret_box(old).encrypt({"p": "1"}),
                build_secret_box(Fernet.generate_key().decode()).encrypt({"p": "2"}),
            ],
        )
        env = workdir / ".env"
        _write_env(env, new, old)

        rotate = _load("rotate_secret")
        assert rotate.main(["--db", str(db), "--env", str(env), "--apply"]) == 1

        connection = sqlite3.connect(db)
        tokens = [row[0] for row in connection.execute("select secret_enc from cameras")]
        connection.close()
        # 一行都没被改写（整体中止）
        assert all(_fails_with(new, token) for token in tokens)

    def test_check_mode_confirms_after_rotation(self, workdir: Path) -> None:
        old = Fernet.generate_key().decode()
        new = Fernet.generate_key().decode()
        db = workdir / "shedguard.db"
        _make_db(db, [build_secret_box(old).encrypt({"p": "1"})])
        env = workdir / ".env"
        _write_env(env, new, old)

        rotate = _load("rotate_secret")
        assert rotate.main(["--db", str(db), "--env", str(env), "--apply"]) == 0
        # --check 不依赖旧密钥：只在 .env 里放新密钥
        _write_env(env, new, "")
        assert rotate.main(["--db", str(db), "--env", str(env), "--check"]) == 0


def _fails_with(key: str, token: str) -> bool:
    try:
        build_secret_box(key).decrypt(token)
    except SecretBoxError:
        return True
    return False