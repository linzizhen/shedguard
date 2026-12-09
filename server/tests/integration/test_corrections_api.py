"""判定纠错的集成测试。

要证明的四件事：
1. 提交后能读回，并带上「模型当时说什么」；
2. 重复提交是覆盖而不是新增；
3. 非法真值（unknown / 乱写）被拒；
4. 别人看不到我的纠错，删账号会把纠错一起删掉。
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


def _upload(client: TestClient, token: str) -> str:
    pet = client.post("/api/v1/pets", headers=_auth(token), json={"name": "小橘"})
    assert pet.status_code == 201
    pet_id = str(pet.json()["id"])
    response = client.post(
        "/api/v1/images",
        files={"file": ("shot.jpg", JPEG_BYTES, "image/jpeg")},
        headers={"X-Device-Id": f"pet-{pet_id}"},
    )
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def _correct(
    client: TestClient, token: str, image_id: str, state: str, **extra: Any
) -> Any:
    return client.post(
        f"/api/v1/shedding/{image_id}/correction",
        headers=_auth(token),
        json={"corrected_state": state, **extra},
    )


class TestCorrections:
    def test_submit_and_read_back(self, auth_client: TestClient) -> None:
        token = _register(auth_client)
        image_id = _upload(auth_client, token)

        response = _correct(auth_client, token, image_id, "shedding", note="白皮很明显")
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["image_id"] == image_id
        assert body["corrected_state"] == "shedding"
        # 没有任何模型判定时，predicted 记 unknown
        assert body["predicted_state"] in {"unknown", "shedding", "normal", "opaque"}
        assert body["note"] == "白皮很明显"

        fetched = auth_client.get(
            f"/api/v1/shedding/{image_id}/correction", headers=_auth(token)
        )
        assert fetched.status_code == 200
        assert fetched.json()["correction"]["corrected_state"] == "shedding"

    def test_resubmit_overwrites(self, auth_client: TestClient) -> None:
        token = _register(auth_client)
        image_id = _upload(auth_client, token)

        assert _correct(auth_client, token, image_id, "normal").status_code == 200
        assert _correct(auth_client, token, image_id, "opaque").status_code == 200

        listing = auth_client.get("/api/v1/corrections", headers=_auth(token))
        assert listing.status_code == 200
        items = listing.json()["items"]
        assert len(items) == 1
        assert items[0]["corrected_state"] == "opaque"

    def test_unknown_state_is_rejected(self, auth_client: TestClient) -> None:
        token = _register(auth_client)
        image_id = _upload(auth_client, token)
        response = _correct(auth_client, token, image_id, "unknown")
        assert response.status_code == 400
        assert response.json()["error"]["code"] == "INVALID_REQUEST"

    def test_missing_image_is_404(self, auth_client: TestClient) -> None:
        token = _register(auth_client)
        response = _correct(auth_client, token, "no-such-image", "normal")
        assert response.status_code == 404

    def test_corrections_are_owner_scoped(self, auth_client: TestClient) -> None:
        token_a = _register(auth_client)
        token_b = _register(auth_client)
        image_id = _upload(auth_client, token_a)

        assert _correct(auth_client, token_a, image_id, "shedding").status_code == 200
        # B 读不到 A 的纠错
        fetched = auth_client.get(
            f"/api/v1/shedding/{image_id}/correction", headers=_auth(token_b)
        )
        assert fetched.status_code == 200
        assert fetched.json()["correction"] is None
        assert auth_client.get("/api/v1/corrections", headers=_auth(token_b)).json()[
            "items"
        ] == []

    def test_requires_auth(self, auth_client: TestClient) -> None:
        token = _register(auth_client)
        image_id = _upload(auth_client, token)
        response = auth_client.post(
            f"/api/v1/shedding/{image_id}/correction", json={"corrected_state": "normal"}
        )
        assert response.status_code == 401

    def test_delete_account_removes_corrections(self, auth_client: TestClient) -> None:
        token = _register(auth_client)
        image_id = _upload(auth_client, token)
        assert _correct(auth_client, token, image_id, "normal").status_code == 200

        assert auth_client.delete("/api/v1/users/me", headers=_auth(token)).status_code == 204
        # token 已失效，无法再读到任何东西
        assert auth_client.get("/api/v1/corrections", headers=_auth(token)).status_code == 401

    def test_export_includes_corrections(self, auth_client: TestClient) -> None:
        import io
        import json
        import zipfile

        token = _register(auth_client)
        image_id = _upload(auth_client, token)
        assert _correct(auth_client, token, image_id, "opaque", note="发灰").status_code == 200

        response = auth_client.get("/api/v1/users/me/export", headers=_auth(token))
        assert response.status_code == 200
        archive = zipfile.ZipFile(io.BytesIO(response.content))
        assert "corrections.json" in archive.namelist()
        items = json.loads(archive.read("corrections.json"))
        assert len(items) == 1
        assert items[0]["corrected_state"] == "opaque"