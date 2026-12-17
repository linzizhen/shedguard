"""图片读取必须限制在当前账号名下。"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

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
        auto_process=False,
        auth_enabled=True,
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


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _register(client: TestClient) -> str:
    response = client.post("/api/v1/users/anonymous")
    assert response.status_code == 201
    return str(response.json()["token"])


def _owned_image(client: TestClient, token: str, name: str) -> str:
    pet = client.post("/api/v1/pets", headers=_auth(token), json={"name": name})
    assert pet.status_code == 201
    response = client.post(
        "/api/v1/images",
        files={"file": ("shot.jpg", JPEG_BYTES + name.encode(), "image/jpeg")},
        headers={"X-Device-Id": f"pet-{pet.json()['id']}"},
    )
    assert response.status_code == 201
    return str(response.json()["id"])


def test_image_list_only_contains_current_users_images(auth_client: TestClient) -> None:
    first_user = _register(auth_client)
    second_user = _register(auth_client)
    first_image = _owned_image(auth_client, first_user, "小橘")
    _owned_image(auth_client, second_user, "小蓝")

    response = auth_client.get("/api/v1/images", headers=_auth(first_user))

    assert response.status_code == 200
    assert [image["id"] for image in response.json()["items"]] == [first_image]
    assert response.json()["total"] == 1


def test_image_metadata_is_hidden_from_other_users(auth_client: TestClient) -> None:
    first_user = _register(auth_client)
    second_user = _register(auth_client)
    image_id = _owned_image(auth_client, first_user, "小橘")

    response = auth_client.get(
        f"/api/v1/images/{image_id}/metadata", headers=_auth(second_user)
    )

    assert response.status_code == 404

def test_original_image_is_hidden_from_other_users(auth_client: TestClient) -> None:
    first_user = _register(auth_client)
    second_user = _register(auth_client)
    image_id = _owned_image(auth_client, first_user, "小橘")

    response = auth_client.get(f"/api/v1/images/{image_id}", headers=_auth(second_user))

    assert response.status_code == 404


def test_media_token_cannot_read_another_users_image(auth_client: TestClient) -> None:
    first_user = _register(auth_client)
    second_user = _register(auth_client)
    image_id = _owned_image(auth_client, first_user, "小橘")
    media_token = auth_client.post(
        "/api/v1/users/me/media-token", headers=_auth(second_user)
    ).json()["media_token"]

    response = auth_client.get(
        f"/api/v1/images/{image_id}", params={"media_token": media_token}
    )

    assert response.status_code == 404
