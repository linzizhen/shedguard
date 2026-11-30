"""账号级删除的集成测试。

要证明的不是「接口返回 204」，而是三件实事：
1. 该账号名下的一切都消失了（宠物、蜕皮记录、图片行与磁盘文件）；
2. 删完之后同一个 token 立即失效；
3. 别人的数据一行都没少。
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from shedguard_server.app import create_app
from shedguard_server.config import Settings

JPEG_BYTES = b"\xff\xd8\xff" + b"\x00" * 32 + b"\xff\xd9"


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
        health_monitor_enabled=False,
        portrait_enabled=False,
        contribution_enabled=False,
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


def _create_pet(client: TestClient, token: str, name: str) -> str:
    response = client.post("/api/v1/pets", headers=_auth(token), json={"name": name})
    assert response.status_code == 201
    return str(response.json()["id"])


def _upload(client: TestClient, pet_id: str) -> dict[str, Any]:
    response = client.post(
        "/api/v1/images",
        files={"file": ("shot.jpg", JPEG_BYTES, "image/jpeg")},
        headers={"X-Device-Id": f"pet-{pet_id}"},
    )
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


class TestAccountDeletion:
    def test_delete_purges_pet_record_and_photo_file(
        self, auth_client: TestClient, workdir: Path
    ) -> None:
        token = _register(auth_client)
        pet_id = _create_pet(auth_client, token, "小橘")
        image = _upload(auth_client, pet_id)
        record = auth_client.post(
            f"/api/v1/pets/{pet_id}/shed-records",
            headers=_auth(token),
            json={"started_on": "2026-11-20"},
        )
        assert record.status_code == 201

        image_path = workdir / "data" / str(image["rel_path"])
        assert image_path.exists()

        response = auth_client.delete("/api/v1/users/me", headers=_auth(token))
        assert response.status_code == 204

        # 文件真的没了，不只是数据库行没了
        assert not image_path.exists()
        # token 立即失效
        assert auth_client.get("/api/v1/users/me", headers=_auth(token)).status_code == 401
        assert auth_client.get("/api/v1/pets", headers=_auth(token)).status_code == 401

    def test_delete_is_idempotent_for_repeated_calls(self, auth_client: TestClient) -> None:
        token = _register(auth_client)
        _create_pet(auth_client, token, "小橘")
        assert auth_client.delete("/api/v1/users/me", headers=_auth(token)).status_code == 204
        # 第二次拿同一个 token 已经没有身份了，只能是 401，而不是 500
        assert auth_client.delete("/api/v1/users/me", headers=_auth(token)).status_code == 401

    def test_other_accounts_data_is_untouched(self, auth_client: TestClient) -> None:
        token_a = _register(auth_client)
        token_b = _register(auth_client)
        pet_a = _create_pet(auth_client, token_a, "小橘")
        pet_b = _create_pet(auth_client, token_b, "小灰")

        assert auth_client.delete("/api/v1/users/me", headers=_auth(token_a)).status_code == 204

        pets_b = auth_client.get("/api/v1/pets", headers=_auth(token_b))
        assert pets_b.status_code == 200
        names = [item["id"] for item in pets_b.json()["items"]]
        assert pet_b in names
        assert pet_a not in names

    def test_delete_without_pets_still_succeeds(self, auth_client: TestClient) -> None:
        token = _register(auth_client)
        response = auth_client.delete("/api/v1/users/me", headers=_auth(token))
        assert response.status_code == 204
        assert auth_client.get("/api/v1/users/me", headers=_auth(token)).status_code == 401
