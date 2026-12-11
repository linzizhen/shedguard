"""`/metrics` 的集成测试：端点可用、格式正确、标签不泄露原始路径。"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from shedguard_server.app import create_app
from shedguard_server.config import Settings


@pytest.fixture()
def client(workdir: Path) -> Iterator[TestClient]:
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        data_dir=workdir / "data",
        db_url=None,
        timezone="Asia/Shanghai",
        log_level="INFO",
        log_format="json",
        max_upload_bytes=1024,
        auth_enabled=False,
        health_monitor_enabled=False,
        portrait_enabled=False,
        contribution_enabled=False,
    )
    app = create_app(settings)
    with TestClient(app) as test_client:
        yield test_client
    engine: Engine = app.state.engine
    engine.dispose()


class TestMetricsEndpoint:
    def test_returns_prometheus_text(self, client: TestClient) -> None:
        response = client.get("/metrics")
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/plain")
        body = response.text
        assert "# TYPE shedguard_http_requests_total counter" in body
        assert "shedguard_disk_usage_bytes" in body
        assert "shedguard_database_size_bytes" in body

    def test_records_the_request_that_just_happened(self, client: TestClient) -> None:
        # /healthz 先打一次，再读指标：应该能看到这条序列。
        assert client.get("/healthz").status_code == 200
        body = client.get("/metrics").text
        assert 'route="/healthz",status="200"' in body

    def test_route_label_is_template_not_raw_path(self, client: TestClient) -> None:
        # 一个带 id 的 404 请求：标签必须是 unmatched 或路由模板，绝不能是原始路径。
        client.get("/api/v1/images/secret-user-file-id")
        body = client.get("/metrics").text
        assert "secret-user-file-id" not in body

    def test_metrics_not_rate_limited(self, client: TestClient) -> None:
        for _ in range(5):
            assert client.get("/metrics").status_code == 200