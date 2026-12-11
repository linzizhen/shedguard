"""指标容器的单元测试：计数、5xx、直方图累积语义与文本格式。"""

from __future__ import annotations

from shedguard_server.api.metrics import LATENCY_BUCKETS, Metrics


class TestCounters:
    def test_requests_and_errors(self) -> None:
        metrics = Metrics()
        metrics.observe_request("GET", "/api/v1/pets", 200, 0.02)
        metrics.observe_request("GET", "/api/v1/pets", 500, 0.4)

        assert metrics.total_requests == 2
        assert metrics.error_requests == 1

    def test_same_route_with_different_ids_is_one_series(self) -> None:
        # 标签用路由模板，不用原始路径：否则基数随用户数据增长。
        metrics = Metrics()
        metrics.observe_request("GET", "/api/v1/images/{image_id}", 200, 0.01)
        metrics.observe_request("GET", "/api/v1/images/{image_id}", 200, 0.02)
        text = metrics.render()
        # 请求计数只有一条序列（直方图的多个桶不算在内）
        counter_lines = [
            line
            for line in text.splitlines()
            if line.startswith("shedguard_http_requests_total{")
        ]
        assert len(counter_lines) == 1
        assert counter_lines[0].endswith("} 2")


class TestHistogram:
    def test_buckets_are_cumulative(self) -> None:
        metrics = Metrics()
        metrics.observe_request("GET", "/x", 200, 0.005)  # ≤ 所有桶
        metrics.observe_request("GET", "/x", 200, 0.3)  # ≤ 0.5 及更大
        text = metrics.render()

        def bucket(le: str) -> int:
            for line in text.splitlines():
                if line.startswith(
                    f'shedguard_http_request_duration_seconds_bucket{{method="GET",route="/x",le="{le}"}}'
                ):
                    return int(line.rsplit(" ", 1)[1])
            raise AssertionError(f"缺少 le={le} 的桶")

        assert bucket("0.01") == 1
        assert bucket("0.25") == 1
        assert bucket("0.5") == 2
        assert bucket("+Inf") == 2

    def test_count_and_sum(self) -> None:
        metrics = Metrics()
        metrics.observe_request("GET", "/x", 200, 0.1)
        metrics.observe_request("GET", "/x", 200, 0.2)
        text = metrics.render()
        assert 'shedguard_http_request_duration_seconds_count{method="GET",route="/x"} 2' in text
        assert (
            'shedguard_http_request_duration_seconds_sum{method="GET",route="/x"} 0.300000'
            in text
        )

    def test_all_buckets_covered_by_largest(self) -> None:
        metrics = Metrics()
        big = LATENCY_BUCKETS[-1] + 5
        metrics.observe_request("GET", "/slow", 200, big)
        text = metrics.render()
        assert 'le="+Inf"} 1' in text
        assert f'le="{LATENCY_BUCKETS[0]}"' in text and '} 0' in text


class TestGaugesAndTasks:
    def test_gauge_renders_with_unit(self) -> None:
        metrics = Metrics()
        metrics.set_gauge("disk_usage", 1234567, unit="bytes")
        assert "shedguard_disk_usage_bytes 1234567.0" in metrics.render()

    def test_task_results_and_last_run(self) -> None:
        metrics = Metrics()
        metrics.record_task("health_scan", "ok")
        metrics.record_task("health_scan", "ok")
        metrics.record_task("camera_poll", "error")
        text = metrics.render()
        assert 'shedguard_background_task_total{task="health_scan",result="ok"} 2' in text
        assert 'shedguard_background_task_total{task="camera_poll",result="error"} 1' in text
        assert 'shedguard_background_last_run_seconds{task="camera_poll"}' in text

    def test_render_ends_with_newline_and_has_type_lines(self) -> None:
        metrics = Metrics()
        metrics.observe_request("GET", "/x", 200, 0.01)
        text = metrics.render()
        assert text.endswith("\n")
        assert "# TYPE shedguard_http_requests_total counter" in text
        assert "# TYPE shedguard_http_request_duration_seconds histogram" in text