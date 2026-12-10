"""宠物与手动蜕皮日志的领域对象。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime


@dataclass(frozen=True, slots=True)
class Pet:
    """一只被记录的守宫。"""

    id: str
    name: str
    species: str
    morph: str | None
    birth_date: date | None
    created_at_utc: datetime
    updated_at_utc: datetime
    owner_id: str | None = None


@dataclass(frozen=True, slots=True)
class ShedRecord:
    """一次手动记录的蜕皮。"""

    id: str
    pet_id: str
    started_on: date
    completed_on: date | None
    notes: str | None
    created_at_utc: datetime
    updated_at_utc: datetime
    # 蜕完检查（P39④）：三项都为 True 才算「检查过且都没问题」；
    # None 表示还没检查，App 据此决定要不要提问。
    check_clean: bool | None = None
    check_toes: bool | None = None
    check_stuck: bool | None = None
    checked_at_utc: datetime | None = None


@dataclass(frozen=True, slots=True)
class ShedPrediction:
    """基于历史蜕皮记录的下次蜕皮窗口预测。

    `predictable` 为 False 时其余字段无意义，`reason` 解释原因。
    """

    predictable: bool
    reason: str
    median_interval_days: int | None = None
    mad_days: int | None = None
    next_window_start: date | None = None
    next_window_end: date | None = None
    based_on_cycles: int = 0


@dataclass(frozen=True, slots=True)
class PetCheckResult:
    """一次拍照查验的聚合结果。

    `quality_reason` 非空表示这张图被输入质量门拒了（太糊/太暗/过曝/没找到守宫），
    此时 `state` 恒为 `unknown`，且分类器根本没跑过。
    """

    image_id: str
    state: str
    confidence: float | None
    probabilities: dict[str, float] | None
    advice: str
    quality_reason: str | None = None
