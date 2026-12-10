"""摄像头今日状态（P39⑥）的集成测试。

要证明的是：这个接口能把「今天没画面」和「一切正常」分开，且只算自己的。
"""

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
        secret_key=Fernet.generate_key().decode("ascii"),
        health_monitor_enabled=False,
        portrait_enabled=False,
        contribution_enabled=False,
        auto_process=False,
    )
    app = create_app(settings)
    with TestClient(app) as test_client:
        yield test_client
    engine: Engine = app.state.engine
    engine.dispose()


def _register(client: TestClient) -> str:
    response = client.post("/api/v1/users/anonymous")
    assert response.status_code == 201
    return str(response.json()["token"])


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _camera(client: TestClient, token: str, label: str) -> str:
    response = client.post(
        "/api/v1/cameras",
        headers=_auth(token),
        json={
            "provider": "rtsp",
            "label": label,
            "config": {"url": "rtsp://127.0.0.1:8554/demo"},
            "password": "secret",
        },
    )
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


class TestCameraToday:
    def test_camera_without_frames_is_zero_not_ok(self, auth_client: TestClient) -> None:
        token = _register(auth_client)
        _camera(auth_client, token, "客厅")

        response = auth_client.get("/api/v1/cameras/today", headers=_auth(token))
        assert response.status_code == 200
        items = response.json()["items"]
        assert len(items) == 1
        item = items[0]
        assert item["frames_today"] == 0
        assert item["last_frame_at_utc"] is None
        assert item["gecko_seen"] is False
        # 状态字段来自摄像头本身（还没试过），与「今天有没有画面」是两件事
        assert item["status"] == "never_tested"

    def test_frames_today_counts_uploads(
        self, auth_client: TestClient
    ) -> None:
        token = _register(auth_client)
        camera_id = _camera(auth_client, token, "客厅")
        payload = b"\xff\xd8\xff" + b"\x11" * 32 + b"\xff\xd9"
        upload = auth_client.post(
            "/api/v1/images",
            files={"file": ("shot.jpg", payload, "image/jpeg")},
            headers={"X-Device-Id": f"camera-{camera_id}"},
        )
        assert upload.status_code == 201, upload.text

        item = auth_client.get("/api/v1/cameras/today", headers=_auth(token)).json()[
            "items"
        ][0]
        assert item["frames_today"] == 1
        assert item["last_frame_at_utc"] is not None

    def test_other_users_camera_not_listed(self, auth_client: TestClient) -> None:
        token_a = _register(auth_client)
        token_b = _register(auth_client)
        _camera(auth_client, token_a, "客厅")

        items_b: list[dict[str, Any]] = auth_client.get(
            "/api/v1/cameras/today", headers=_auth(token_b)
        ).json()["items"]
        assert items_b == []

    def test_requires_auth(self, auth_client: TestClient) -> None:
        assert auth_client.get("/api/v1/cameras/today").status_code == 401
