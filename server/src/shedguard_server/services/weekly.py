"""每周小结：把一周的原始行数算成几句人话。

为什么放服务端而不是 App：
- 图片行、状态行、提醒、蜕皮记录分属四张表，App 要自己查四次再合并，逻辑会散在界面里；
- 同一个数字将来还要用于周报提醒与数据统计，只能有一个算法。

口径（与用户看到的文案一一对应）：
- 「拍到几天」= 该周有图片的不同本地日期数（不是张数，一天 48 张也只算一天）；
- 「看了几次」= 该周有状态判定的图片数（同一张图只算一次）；
- 「蜕了几次」= 该周开始、且已完成的蜕皮记录数（没完成的单独报「正在进行」）；
- 「提醒几条」= 该周创建的提醒数。

只统计 owner 自己的宠物与设备，不跨账号。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import ColumnElement, func, select
from sqlalchemy.orm import Session

from shedguard_server.domain.camera import camera_device_id
from shedguard_server.domain.timeutil import local_date_of
from shedguard_server.infra.tables import (
    AlertRow,
    CameraRow,
    ImageRow,
    PetRow,
    SheddingStateRow,
    ShedRecordRow,
)

#: 一周从周一开始，与中文语境一致。
WEEK_START_WEEKDAY = 0


@dataclass(frozen=True, slots=True)
class WeeklySummary:
    start: date
    end: date
    photo_days: int
    photos: int
    analysed: int
    sheds_completed: int
    sheds_in_progress: int
    alerts: int


def week_bounds(today: date) -> tuple[date, date]:
    """返回 `today` 所在周（周一→周日）的起止日期。"""
    start = today - timedelta(days=(today.weekday() - WEEK_START_WEEKDAY) % 7)
    return start, start + timedelta(days=6)


class WeeklyService:
    def __init__(self, session: Session, tz: ZoneInfo) -> None:
        self._session = session
        self._tz = tz

    def _pet_ids(self, owner_id: str) -> list[str]:
        return list(
            self._session.scalars(select(PetRow.id).where(PetRow.owner_id == owner_id))
        )

    def _device_ids(self, owner_id: str, pet_ids: list[str]) -> list[str]:
        """账号用过的设备标识：拍照查验 `pet-<id>`、摄像头 `camera-<id>`。"""
        devices = [f"pet-{pet_id}" for pet_id in pet_ids]
        devices.extend(
            camera_device_id(camera_id)
            for camera_id in self._session.scalars(
                select(CameraRow.id).where(CameraRow.owner_id == owner_id)
            )
        )
        return devices

    def summarize(self, owner_id: str, *, today: date) -> WeeklySummary:
        start, end = week_bounds(today)
        start_iso, end_iso = start.isoformat(), end.isoformat()
        pet_ids = self._pet_ids(owner_id)
        device_ids = self._device_ids(owner_id, pet_ids)

        photo_filter: ColumnElement[bool] = ImageRow.local_date.between(start_iso, end_iso)
        if device_ids:
            photo_filter = photo_filter & ImageRow.device_id.in_(device_ids)

        photos = int(
            self._session.scalar(select(func.count()).select_from(ImageRow).where(photo_filter))
            or 0
        )
        photo_days = int(
            self._session.scalar(
                select(func.count(func.distinct(ImageRow.local_date))).where(photo_filter)
            )
            or 0
        )

        image_ids = list(self._session.scalars(select(ImageRow.id).where(photo_filter)))
        analysed = 0
        if image_ids:
            analysed = int(
                self._session.scalar(
                    select(func.count())
                    .select_from(SheddingStateRow)
                    .where(SheddingStateRow.image_id.in_(image_ids))
                )
                or 0
            )

        sheds_completed = sheds_in_progress = 0
        if pet_ids:
            records = self._session.scalars(
                select(ShedRecordRow).where(
                    ShedRecordRow.pet_id.in_(pet_ids),
                    ShedRecordRow.started_on.between(start_iso, end_iso),
                )
            ).all()
            sheds_completed = sum(1 for row in records if row.completed_on)
            sheds_in_progress = len(records) - sheds_completed

        alert_filter: ColumnElement[bool] = AlertRow.local_date.between(start_iso, end_iso)
        if device_ids:
            alert_filter = alert_filter & AlertRow.device_id.in_(device_ids)
        alerts = int(
            self._session.scalar(
                select(func.count()).select_from(AlertRow).where(alert_filter)
            )
            or 0
        )

        return WeeklySummary(
            start=start,
            end=end,
            photo_days=photo_days,
            photos=photos,
            analysed=analysed,
            sheds_completed=sheds_completed,
            sheds_in_progress=sheds_in_progress,
            alerts=alerts,
        )

    def local_today(self) -> date:
        """当前本地日期；接口用它换算「本周」，避免 App 传错时区。"""
        return local_date_of(datetime.now(UTC), self._tz)