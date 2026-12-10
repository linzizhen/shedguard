"""蜕完检查（P39④）的集成测试。

它要证明的是：检查结果能落在这一次蜕皮记录上，并且不会被别的操作抹掉。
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
    )
    app = create_app(settings)
    with TestClient(app) as test_client:
        yield test_client
    engine: Engine = app.state.engine
    engine.dispose()


def _register(client: TestClient) -> tuple[str, str]:
    response = client.post("/api/v1/users/anonymous")
    assert response.status_code == 201
    body = response.json()
    return body["token"], body["user_id"]


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _pet(client: TestClient, token: str) -> str:
    response = client.post("/api/v1/pets", headers=_auth(token), json={"name": "小橘"})
    assert response.status_code == 201
    return str(response.json()["id"])


def _record(client: TestClient, token: str, pet_id: str, **body: Any) -> dict[str, Any]:
    payload = {"started_on": "2026-12-01", **body}
    response = client.post(
        f"/api/v1/pets/{pet_id}/shed-records", headers=_auth(token), json=payload
    )
    assert response.status_code == 201, response.text
    created: dict[str, Any] = response.json()
    return created


class TestShedRecordCheck:
    def test_check_is_saved_and_returned(self, auth_client: TestClient) -> None:
        token, _ = _register(auth_client)
        pet_id = _pet(auth_client, token)
        record = _record(auth_client, token, pet_id, completed_on="2026-12-02")
        assert record["check_clean"] is None  # 还没检查

        response = auth_client.put(
            f"/api/v1/pets/{pet_id}/shed-records/{record['id']}/check",
            headers=_auth(token),
            json={"clean": True, "toes": False, "stuck": True},
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["check_clean"] is True
        assert body["check_toes"] is False
        assert body["check_stuck"] is True
        assert body["checked_at_utc"] is not None

        # 列表里也带着检查结果
        listing = auth_client.get(
            f"/api/v1/pets/{pet_id}/shed-records", headers=_auth(token)
        ).json()
        assert listing["items"][0]["check_stuck"] is True

    def test_check_requires_completed_shed(self, auth_client: TestClient) -> None:
        token, _ = _register(auth_client)
        pet_id = _pet(auth_client, token)
        record = _record(auth_client, token, pet_id)  # 未完成
        response = auth_client.put(
            f"/api/v1/pets/{pet_id}/shed-records/{record['id']}/check",
            headers=_auth(token),
            json={"clean": True, "toes": True, "stuck": False},
        )
        assert response.status_code == 400
        assert response.json()["error"]["code"] == "INVALID_REQUEST"

    def test_editing_notes_keeps_check_result(self, auth_client: TestClient) -> None:
        token, _ = _register(auth_client)
        pet_id = _pet(auth_client, token)
        record = _record(auth_client, token, pet_id, completed_on="2026-12-02")
        auth_client.put(
            f"/api/v1/pets/{pet_id}/shed-records/{record['id']}/check",
            headers=_auth(token),
            json={"clean": True, "toes": True, "stuck": False},
        )

        updated = auth_client.put(
            f"/api/v1/pets/{pet_id}/shed-records/{record['id']}",
            headers=_auth(token),
            json={"started_on": "2026-12-01", "notes": "补记：蜕得挺干净"},
        )
        assert updated.status_code == 200
        body = updated.json()
        assert body["notes"] == "补记：蜕得挺干净"
        # 改备注不等于重新检查
        assert body["check_clean"] is True
        assert body["checked_at_utc"] is not None

    def test_other_users_record_is_404(self, auth_client: TestClient) -> None:
        token_a, _ = _register(auth_client)
        token_b, _ = _register(auth_client)
        pet_id = _pet(auth_client, token_a)
        record = _record(auth_client, token_a, pet_id, completed_on="2026-12-02")

        response = auth_client.put(
            f"/api/v1/pets/{pet_id}/shed-records/{record['id']}/check",
            headers=_auth(token_b),
            json={"clean": True, "toes": True, "stuck": False},
        )
        assert response.status_code == 404

    def test_requires_auth(self, auth_client: TestClient) -> None:
        token, _ = _register(auth_client)
        pet_id = _pet(auth_client, token)
        record = _record(auth_client, token, pet_id, completed_on="2026-12-02")
        response = auth_client.put(
            f"/api/v1/pets/{pet_id}/shed-records/{record['id']}/check",
            json={"clean": True, "toes": True, "stuck": False},
        )
        assert response.status_code == 401
