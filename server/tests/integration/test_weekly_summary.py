"""本周小结（P39⑤）的测试。

分成两层：
- 单元：`week_bounds` 的边界（周一是起点、周日属同一周、跨月跨年）；
- 集成：真库真接口，证明四个数字只算自己的、且口径不串。
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date
from pathlib import Path

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from shedguard_server.app import create_app
from shedguard_server.config import Settings
from shedguard_server.services.weekly import week_bounds


class TestWeekBounds:
    def test_thursday_belongs_to_monday_started_week(self) -> None:
        assert week_bounds(date(2026, 12, 10)) == (date(2026, 12, 7), date(2026, 12, 13))

    def test_monday_is_week_start(self) -> None:
        assert week_bounds(date(2026, 12, 7))[0] == date(2026, 12, 7)

    def test_sunday_stays_in_same_week(self) -> None:
        assert week_bounds(date(2026, 12, 13))[0] == date(2026, 12, 7)

    def test_crosses_month_and_year(self) -> None:
        assert week_bounds(date(2027, 1, 1)) == (date(2026, 12, 28), date(2027, 1, 3))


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


def _pet(client: TestClient, token: str, name: str = "小橘") -> str:
    response = client.post("/api/v1/pets", headers=_auth(token), json={"name": name})
    assert response.status_code == 201
    return str(response.json()["id"])


def _upload(client: TestClient, pet_id: str, when: str, salt: int = 0) -> None:
    # 不同 salt → 不同字节，否则会被 SHA-256 幂等去重（第二张返回 200 而不是 201）
    payload = b"\xff\xd8\xff" + bytes([salt % 256]) * 32 + b"\xff\xd9"
    response = client.post(
        "/api/v1/images",
        files={"file": ("shot.jpg", payload, "image/jpeg")},
        headers={"X-Device-Id": f"pet-{pet_id}", "X-Captured-At": when},
    )
    assert response.status_code == 201, response.text


class TestWeeklySummaryApi:
    def test_empty_account_returns_zeroes(self, auth_client: TestClient) -> None:
        token = _register(auth_client)
        response = auth_client.get("/api/v1/weekly-summary", headers=_auth(token))
        assert response.status_code == 200
        body = response.json()
        # 起止日期必须是同一周（周一 → 周日）
        start = date.fromisoformat(body["start"])
        assert start.weekday() == 0
        assert date.fromisoformat(body["end"]) == date.fromordinal(start.toordinal() + 6)
        for key in ("photo_days", "photos", "analysed", "sheds_completed", "sheds_in_progress"):
            assert body[key] == 0

    def test_counts_only_own_photos_and_days(
        self, auth_client: TestClient
    ) -> None:
        token_a = _register(auth_client)
        token_b = _register(auth_client)
        pet_a = _pet(auth_client, token_a, "小橘")
        pet_b = _pet(auth_client, token_b, "小灰")

        # 上周一与上周二，各一天多张：photo_days 应为 2，photos 为 3。
        last_week = auth_client.get(
            "/api/v1/weekly-summary?week_offset=-1", headers=_auth(token_a)
        ).json()
        first = last_week["start"]
        _upload(auth_client, pet_a, f"{first}T09:00:00Z", salt=1)
        _upload(auth_client, pet_a, f"{first}T10:00:00Z", salt=2)
        # 第二天
        second = (date.fromisoformat(first)).toordinal() + 1
        _upload(auth_client, pet_a, f"{date.fromordinal(second)}T09:00:00Z", salt=3)
        # 别人这周的图不计入
        _upload(auth_client, pet_b, f"{first}T09:00:00Z", salt=4)

        summary = auth_client.get(
            "/api/v1/weekly-summary?week_offset=-1", headers=_auth(token_a)
        ).json()
        assert summary["photos"] == 3
        assert summary["photo_days"] == 2

    def test_shed_records_split_completed_and_in_progress(
        self, auth_client: TestClient
    ) -> None:
        token = _register(auth_client)
        pet_id = _pet(auth_client, token)
        this_week = auth_client.get("/api/v1/weekly-summary", headers=_auth(token)).json()
        monday = this_week["start"]
        tuesday = date.fromordinal(date.fromisoformat(monday).toordinal() + 1).isoformat()

        done = auth_client.post(
            f"/api/v1/pets/{pet_id}/shed-records",
            headers=_auth(token),
            json={"started_on": monday, "completed_on": monday},
        )
        assert done.status_code == 201
        ongoing = auth_client.post(
            f"/api/v1/pets/{pet_id}/shed-records",
            headers=_auth(token),
            json={"started_on": tuesday},
        )
        assert ongoing.status_code == 201

        summary = auth_client.get("/api/v1/weekly-summary", headers=_auth(token)).json()
        assert summary["sheds_completed"] == 1
        assert summary["sheds_in_progress"] == 1

    def test_last_week_does_not_count_this_week(
        self, auth_client: TestClient
    ) -> None:
        token = _register(auth_client)
        pet_id = _pet(auth_client, token)
        this_week = auth_client.get("/api/v1/weekly-summary", headers=_auth(token)).json()
        monday = this_week["start"]
        _upload(auth_client, pet_id, f"{monday}T09:00:00Z", salt=5)

        current = auth_client.get("/api/v1/weekly-summary", headers=_auth(token)).json()
        previous = auth_client.get(
            "/api/v1/weekly-summary?week_offset=-1", headers=_auth(token)
        ).json()
        assert current["photos"] == 1
        assert previous["photos"] == 0

    def test_requires_auth(self, auth_client: TestClient) -> None:
        assert auth_client.get("/api/v1/weekly-summary").status_code == 401

    def test_bad_offset_is_400(self, auth_client: TestClient) -> None:
        token = _register(auth_client)
        response = auth_client.get("/api/v1/weekly-summary?week_offset=5", headers=_auth(token))
        assert response.status_code == 400