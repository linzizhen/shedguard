"""账号找回（恢复码）的集成测试。

要证明的是：换手机能拿回同一个账号，且「换回」这件事不会留下第二把钥匙。
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from shedguard_server.app import create_app
from shedguard_server.config import Settings


@pytest.fixture()
def auth_client(workdir: Path) -> Iterator[TestClient]:
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        data_dir=workdir / "data",
        db_url=None,
        timezone="Asia/Shanghai",
        log_level="INFO",
        log_format="json",
        max_upload_bytes=1024,
        auth_enabled=True,
        # 必须是合法 Fernet 密钥：后台摄像头循环会用同一把密钥解凭据。
        secret_key=Fernet.generate_key().decode("ascii"),
        health_monitor_enabled=False,
        portrait_enabled=False,
        contribution_enabled=False,
    )
    app = create_app(settings)
    with TestClient(app) as test_client:
        yield test_client
    engine: Engine = app.state.engine
    engine.dispose()


def _register(client: TestClient) -> dict[str, str]:
    response = client.post("/api/v1/users/anonymous")
    assert response.status_code == 201
    body: dict[str, str] = response.json()
    return body


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


class TestRecoveryCode:
    def test_register_returns_recovery_code(self, auth_client: TestClient) -> None:
        body = _register(auth_client)
        code = body["recovery_code"]
        groups = code.split("-")
        assert len(groups) == 3
        assert all(len(group) == 4 for group in groups)
        assert all(char.isalnum() for char in "".join(groups))

    def test_recover_returns_new_token_and_rotates_old_ones(
        self, auth_client: TestClient
    ) -> None:
        body = _register(auth_client)
        old_token, old_code = body["token"], body["recovery_code"]

        response = auth_client.post(
            "/api/v1/users/recover", json={"recovery_code": old_code}
        )
        assert response.status_code == 200, response.text
        recovered = response.json()
        assert recovered["user_id"] == body["user_id"]
        assert recovered["token"] != old_token
        assert recovered["recovery_code"] != old_code

        # 旧令牌失效，新令牌可用
        old_me = auth_client.get("/api/v1/users/me", headers=_auth(old_token))
        new_me = auth_client.get("/api/v1/users/me", headers=_auth(recovered["token"]))
        assert old_me.status_code == 401
        assert new_me.status_code == 200

        # 旧恢复码也失效，不能反复使用
        again = auth_client.post("/api/v1/users/recover", json={"recovery_code": old_code})
        assert again.status_code == 401

    def test_recover_accepts_lowercase_without_dashes(
        self, auth_client: TestClient
    ) -> None:
        body = _register(auth_client)
        messy = body["recovery_code"].replace("-", " ").lower()
        response = auth_client.post("/api/v1/users/recover", json={"recovery_code": messy})
        assert response.status_code == 200

    def test_wrong_code_is_rejected(self, auth_client: TestClient) -> None:
        _register(auth_client)
        response = auth_client.post(
            "/api/v1/users/recover", json={"recovery_code": "AAAA-BBBB-CCCC"}
        )
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "UNAUTHORIZED"

    def test_too_short_code_is_400(self, auth_client: TestClient) -> None:
        # 项目把 pydantic 校验错误统一映射成 400 + INVALID_REQUEST
        response = auth_client.post("/api/v1/users/recover", json={"recovery_code": "sh0rt"})
        assert response.status_code == 400
        assert response.json()["error"]["code"] == "INVALID_REQUEST"

    def test_issue_new_recovery_code_keeps_token_valid(
        self, auth_client: TestClient
    ) -> None:
        body = _register(auth_client)
        token = body["token"]
        old_code = body["recovery_code"]

        response = auth_client.post("/api/v1/users/me/recovery-code", headers=_auth(token))
        assert response.status_code == 200
        new_code = response.json()["recovery_code"]
        assert new_code != old_code

        # 令牌不受影响
        assert auth_client.get("/api/v1/users/me", headers=_auth(token)).status_code == 200
        # 旧码作废、新码可用
        assert (
            auth_client.post("/api/v1/users/recover", json={"recovery_code": old_code}).status_code
            == 401
        )
        assert (
            auth_client.post("/api/v1/users/recover", json={"recovery_code": new_code}).status_code
            == 200
        )

    def test_issue_recovery_code_requires_auth(self, auth_client: TestClient) -> None:
        assert auth_client.post("/api/v1/users/me/recovery-code").status_code == 401
