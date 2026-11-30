"""账号数据导出的集成测试。

导出是「数据可携带」的承诺，测三件事：
1. 包里确实有宠物、蜕皮记录、照片清单与原图（字节一致）；
2. 只含自己的数据，别人的一条都不进包；
3. 没有身份拿不到。
"""

from __future__ import annotations

import io
import json
import zipfile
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


def _upload(client: TestClient, pet_id: str) -> None:
    response = client.post(
        "/api/v1/images",
        files={"file": ("shot.jpg", JPEG_BYTES, "image/jpeg")},
        headers={"X-Device-Id": f"pet-{pet_id}"},
    )
    assert response.status_code == 201, response.text


def _open_zip(client: TestClient, token: str) -> zipfile.ZipFile:
    response = client.get("/api/v1/users/me/export", headers=_auth(token))
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "application/zip"
    assert "attachment" in response.headers["content-disposition"]
    return zipfile.ZipFile(io.BytesIO(response.content))


class TestAccountExport:
    def test_export_contains_pet_record_manifest_and_original_photo(
        self, auth_client: TestClient
    ) -> None:
        token = _register(auth_client)
        pet_id = _create_pet(auth_client, token, "小橘")
        _upload(auth_client, pet_id)
        record = auth_client.post(
            f"/api/v1/pets/{pet_id}/shed-records",
            headers=_auth(token),
            json={"started_on": "2026-11-20", "notes": "这次很干净"},
        )
        assert record.status_code == 201

        archive = _open_zip(auth_client, token)
        names = set(archive.namelist())
        assert {
            "README.txt",
            "pets.json",
            "shed_records.json",
            "alerts.json",
            "images.json",
        } <= names

        pets: list[dict[str, Any]] = json.loads(archive.read("pets.json"))
        assert [pet["name"] for pet in pets] == ["小橘"]
        records: list[dict[str, Any]] = json.loads(archive.read("shed_records.json"))
        assert records[0]["notes"] == "这次很干净"

        manifest: list[dict[str, Any]] = json.loads(archive.read("images.json"))
        assert len(manifest) == 1
        archived_as = manifest[0]["archived_as"]
        assert archived_as is not None
        assert archive.read(archived_as) == JPEG_BYTES

    def test_export_does_not_include_other_accounts(
        self, auth_client: TestClient
    ) -> None:
        token_a = _register(auth_client)
        token_b = _register(auth_client)
        _create_pet(auth_client, token_a, "小橘")
        _create_pet(auth_client, token_b, "小灰")

        archive = _open_zip(auth_client, token_b)
        pets: list[dict[str, Any]] = json.loads(archive.read("pets.json"))
        assert [pet["name"] for pet in pets] == ["小灰"]

    def test_export_requires_authentication(self, auth_client: TestClient) -> None:
        response = auth_client.get("/api/v1/users/me/export")
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "UNAUTHORIZED"

    def test_export_of_empty_account_is_still_valid_zip(
        self, auth_client: TestClient
    ) -> None:
        token = _register(auth_client)
        archive = _open_zip(auth_client, token)
        assert json.loads(archive.read("pets.json")) == []
        assert json.loads(archive.read("images.json")) == []
        assert "images/" not in archive.namelist()
