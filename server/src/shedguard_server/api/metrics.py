"""进程内指标：计数请求、5xx、延迟与后台任务状态，用 Prometheus 文本格式输出。

为什么手写而不是引入 `prometheus_client`：
- 需要的只有四种东西（计数器、带桶的直方图、仪表、标签），核心逻辑约一百行；
- 少一个依赖就少一处版本冲突，且这个类可以完整单测。

线程安全：uvicorn 可能在多个线程里调用中间件，后台任务在事件循环里写状态，
所以所有读写都在同一把 `threading.Lock` 下（与限流器同一套理由，见 `api/ratelimit.py`）。

标签基数：只按「方法 + 路由模板」聚合，绝不把原始路径当标签
（`/api/v1/images/abc` 与 `/api/v1/images/def` 是同一条路由，否则基数会随用户数据爆炸）。
"""

from __future__ import annotations

import threading
import time
from collections import defaultdict

#: 延迟直方图的桶边界（秒）；覆盖局域网正常请求到明显卡顿。
LATENCY_BUCKETS: tuple[float, ...] = (0.01, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0)


def _escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


class Metrics:
    """最小的指标容器，`render()` 输出 Prometheus 文本格式。"""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._requests: dict[tuple[str, str, int], int] = defaultdict(int)
        self._latency_sum: dict[tuple[str, str], float] = defaultdict(float)
        self._latency_count: dict[tuple[str, str], int] = defaultdict(int)
        self._latency_buckets: dict[tuple[str, str], list[int]] = {}
        self._gauges: dict[tuple[str, str], float] = {}
        self._task_results: dict[tuple[str, str, str], int] = defaultdict(int)

    # ---- 写入 -------------------------------------------------------------

    def observe_request(
        self, method: str, route: str, status: int, seconds: float
    ) -> None:
        """记录一次请求：状态码计数 + 延迟直方图。"""
        with self._lock:
            self._requests[(method, route, status)] += 1
            key = (method, route)
            self._latency_sum[key] += seconds
            self._latency_count[key] += 1
            buckets = self._latency_buckets.setdefault(key, [0] * len(LATENCY_BUCKETS))
            # 累积计数：Prometheus 的 `_bucket` 语义是「≤ le 的总数」，
            # 所以每个请求要加到所有不小于它的桶上，而不是只加到第一个命中的桶。
            for index, bound in enumerate(LATENCY_BUCKETS):
                if seconds <= bound:
                    buckets[index] += 1
    def set_gauge(self, name: str, value: float, unit: str = "") -> None:
        """设置一个仪表值（磁盘占用、数据库大小等），名称带单位后缀便于阅读。"""
        label = f"{name}_{unit}" if unit else name
        with self._lock:
            self._gauges[("shedguard_" + label, "")] = float(value)

    def record_task(self, task: str, result: str) -> None:
        """记录一次后台任务的结果（ok / error），以及最近一次完成的时间。"""
        with self._lock:
            self._task_results[(task, result, "")] += 1
            self._gauges[("shedguard_background_last_run_seconds", f'task="{task}"')] = (
                time.time()
            )

    # ---- 读取 -------------------------------------------------------------

    @property
    def total_requests(self) -> int:
        with self._lock:
            return sum(self._requests.values())

    @property
    def error_requests(self) -> int:
        with self._lock:
            return sum(count for (_, _, status), count in self._requests.items() if status >= 500)

    def render(self) -> str:
        """Prometheus 文本格式（v0.0.4）。"""
        lines: list[str] = []
        with self._lock:
            lines.append("# HELP shedguard_http_requests_total 请求总数（按方法/路由/状态码）")
            lines.append("# TYPE shedguard_http_requests_total counter")
            for (method, route, status), count in sorted(self._requests.items()):
                lines.append(
                    f'shedguard_http_requests_total{{method="{_escape(method)}",'
                    f'route="{_escape(route)}",status="{status}"}} {count}'
                )

            lines.append("# HELP shedguard_http_request_duration_seconds 请求耗时")
            lines.append("# TYPE shedguard_http_request_duration_seconds histogram")
            for key in sorted(self._latency_count):
                method, route = key
                labels = f'method="{_escape(method)}",route="{_escape(route)}"'
                buckets = self._latency_buckets.get(key, [])
                for index, bound in enumerate(LATENCY_BUCKETS):
                    lines.append(
                        f"shedguard_http_request_duration_seconds_bucket{{{labels},"
                        f'le="{bound}"}} {buckets[index]}'
                    )
                lines.append(
                    f"shedguard_http_request_duration_seconds_bucket{{{labels},le=\"+Inf\"}} "
                    f"{self._latency_count[key]}"
                )
                lines.append(
                    f"shedguard_http_request_duration_seconds_sum{{{labels}}} "
                    f"{self._latency_sum[key]:.6f}"
                )
                lines.append(
                    f"shedguard_http_request_duration_seconds_count{{{labels}}} "
                    f"{self._latency_count[key]}"
                )

            lines.append("# HELP shedguard_background_task_total 后台任务执行结果")
            lines.append("# TYPE shedguard_background_task_total counter")
            for (task, result, _), count in sorted(self._task_results.items()):
                lines.append(
                    f'shedguard_background_task_total{{task="{_escape(task)}",'
                    f'result="{_escape(result)}"}} {count}'
                )
            lines.append("# HELP shedguard_background_last_run_seconds 后台任务最近完成时间")
            lines.append("# TYPE shedguard_background_last_run_seconds gauge")

            for (name, labels), value in sorted(self._gauges.items()):
                suffix = f"{{{labels}}}" if labels else ""
                lines.append(f"{name}{suffix} {value}")
        return "\n".join(lines) + "\n"