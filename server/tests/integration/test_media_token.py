"""短时媒体令牌的集成测试：接口签发、图片读取、无密钥时的行为。"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from shedguard_server.app import create_app
from shedguard_server.config import Settings

JPEG_BYTES = b"\xff\xd8\xff" + b"\x00" * 32 + b"\xff\xd9"


def _make_client(workdir: Path, *, secret_key: str) -> Iterator[TestClient]:
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        data_dir=workdir / "data",
        db_url=None,
        timezone="Asia/Shanghai",
        log_level="INFO",
        log_format="json",
        max_upload_bytes=1024,
        auth_enabled=True,
        secret_key=secret_key,
        health_monitor_enabled=False,
        portrait_enabled=False,
        contribution_enabled=False,
    )
    app = create_app(settings)
    with TestClient(app) as test_client:
        yield test_client
    engine: Engine = app.state.engine
    engine.dispose()


@pytest.fixture()
def auth_client(workdir: Path) -> Iterator[TestClient]:
    # 必须是合法 Fernet 密钥：配置层启动时就会校验，非法值直接报错。
    yield from _make_client(workdir, secret_key=Fernet.generate_key().decode("ascii"))


@pytest.fixture()
def no_secret_client(workdir: Path) -> Iterator[TestClient]:
    yield from _make_client(workdir, secret_key="")


def _register(client: TestClient) -> str:
    response = client.post("/api/v1/users/anonymous")
    assert response.status_code == 201
    return str(response.json()["token"])


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _upload(client: TestClient, pet_id: str) -> str:
    response = client.post(
        "/api/v1/images",
        files={"file": ("shot.jpg", JPEG_BYTES, "image/jpeg")},
        headers={"X-Device-Id": f"pet-{pet_id}"},
    )
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


class TestMediaTokenApi:
    def test_issue_media_token_returns_token_and_expiry(self, auth_client: TestClient) -> None:
        token = _register(auth_client)
        response = auth_client.post("/api/v1/users/me/media-token", headers=_auth(token))
        assert response.status_code == 200
        body: dict[str, Any] = response.json()
        assert body["media_token"].count(".") == 2
        assert body["expires_at"] > 0

    def test_image_is_readable_with_media_token(self, auth_client: TestClient) -> None:
        token = _register(auth_client)
        pet = auth_client.post("/api/v1/pets", headers=_auth(token), json={"name": "小橘"})
        image_id = _upload(auth_client, str(pet.json()["id"]))
        media = auth_client.post(
            "/api/v1/users/me/media-token", headers=_auth(token)
        ).json()["media_token"]

        # 不带任何令牌：401
        assert auth_client.get(f"/api/v1/images/{image_id}").status_code == 401
        # 带 media_token：200，字节一致
        response = auth_client.get(f"/api/v1/images/{image_id}?media_token={media}")
        assert response.status_code == 200
        assert response.content == JPEG_BYTES

    def test_tampered_media_token_is_rejected(self, auth_client: TestClient) -> None:
        token = _register(auth_client)
        pet = auth_client.post("/api/v1/pets", headers=_auth(token), json={"name": "小橘"})
        image_id = _upload(auth_client, str(pet.json()["id"]))
        media = auth_client.post(
            "/api/v1/users/me/media-token", headers=_auth(token)
        ).json()["media_token"]
        user_id, expires_at, signature = media.split(".")
        # 保证真的改了一个字符（末位恰好是 A 时，[:-1] + "A" 还是原签名）。
        flipped = ("B" if signature[0] != "B" else "C") + signature[1:]
        broken = f"{user_id}.{expires_at}.{flipped}"
        assert auth_client.get(f"/api/v1/images/{image_id}?media_token={broken}").status_code == 401

    def test_portrait_route_accepts_media_token(self, auth_client: TestClient) -> None:
        token = _register(auth_client)
        media = auth_client.post(
            "/api/v1/users/me/media-token", headers=_auth(token)
        ).json()["media_token"]
        # 不存在的萌照应回 404（通过鉴权之后才会查不到），而不是 401
        response = auth_client.get(f"/api/v1/portraits/not-a-shot/image?media_token={media}")
        assert response.status_code == 404

    def test_issue_media_token_without_secret_is_503(
        self, no_secret_client: TestClient
    ) -> None:
        token = _register(no_secret_client)
        response = no_secret_client.post("/api/v1/users/me/media-token", headers=_auth(token))
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "SIGNING_UNAVAILABLE"

    def test_issue_media_token_requires_auth(self, auth_client: TestClient) -> None:
        assert auth_client.post("/api/v1/users/me/media-token").status_code == 401
