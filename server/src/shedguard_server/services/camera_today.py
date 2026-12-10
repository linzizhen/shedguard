"""摄像头今日状态：今天拍了几张、最后一次几点、画面里有没有守宫。

为什么单独做而不是让用户自己翻图片列表：
- 「没有提醒」有两种完全不同的原因：一切正常 vs 摄像头根本没在拍。
  用户分不清，就会把「坏了」当成「没事」。
- 这一个接口把三件事合在一起回答：拍了几张、最后一张什么时候、有没有看到守宫。

统计口径：
- 只算今天（服务端时区的本地日期），设备是 `camera-<id>`；
- `last_seen_at_utc` 取今天最后一张的拍摄时间；
- `gecko_seen` 看今天是否有任意一张的判定检出了守宫（检测框非空），
  而不是看分类结果——「拍到了但判不出状态」和「根本没拍到」要分开。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from shedguard_server.domain.camera import Camera, camera_device_id
from shedguard_server.domain.timeutil import local_date_of
from shedguard_server.infra.repository import CameraRepository
from shedguard_server.infra.tables import ImageRow, SheddingStateRow


@dataclass(frozen=True, slots=True)
class CameraToday:
    camera_id: str
    label: str
    status: str
    enabled: bool
    frames_today: int
    last_frame_at_utc: datetime | None
    gecko_seen: bool
    last_error: str | None


class CameraTodayService:
    def __init__(self, session: Session, cameras: CameraRepository, tz: ZoneInfo) -> None:
        self._session = session
        self._cameras = cameras
        self._tz = tz

    def local_today(self) -> date:
        return local_date_of(datetime.now(UTC), self._tz)

    def list_for_owner(self, owner_id: str) -> list[CameraToday]:
        today = self.local_today().isoformat()
        cameras: list[Camera] = self._cameras.list_for_owner(owner_id)

        result: list[CameraToday] = []
        for camera in cameras:
            device_id = camera_device_id(camera.id)
            frames = int(
                self._session.scalar(
                    select(func.count())
                    .select_from(ImageRow)
                    .where(ImageRow.device_id == device_id, ImageRow.local_date == today)
                )
                or 0
            )
            last: str | None = self._session.scalar(
                select(func.max(ImageRow.captured_at_utc)).where(
                    ImageRow.device_id == device_id, ImageRow.local_date == today
                )
            )
            gecko_seen = bool(
                self._session.scalar(
                    select(func.count())
                    .select_from(SheddingStateRow)
                    .join(ImageRow, ImageRow.id == SheddingStateRow.image_id)
                    .where(
                        ImageRow.device_id == device_id,
                        ImageRow.local_date == today,
                        SheddingStateRow.box_json.is_not(None),
                    )
                )
                or 0
            )
            result.append(
                CameraToday(
                    camera_id=camera.id,
                    label=camera.label,
                    status=camera.status,
                    enabled=camera.enabled,
                    frames_today=frames,
                    last_frame_at_utc=_parse(last),
                    gecko_seen=gecko_seen,
                    last_error=camera.last_error,
                )
            )
        return result


def _parse(raw: str | None) -> datetime | None:
    if not raw:
        return None
    try:
        return datetime.fromisoformat(raw)
    except ValueError:
        return None