"""摄像头今日状态：`GET /api/v1/cameras/today`。

单独一个路由文件而不是塞进 cameras.py，是为了让「抓拍/管理摄像头」与
「今天拍到了什么」两件事的改动互不影响；前缀挂在同一个 `/api/v1/cameras` 下。
"""

from __future__ import annotations

from typing import Annotated, Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from shedguard_server.api.dependencies import (
    get_camera_repository,
    get_current_user,
    get_session,
    get_settings,
)
from shedguard_server.config import Settings
from shedguard_server.domain.user import User
from shedguard_server.infra.repository import CameraRepository
from shedguard_server.services.camera_today import CameraToday, CameraTodayService

router = APIRouter(prefix="/api/v1/cameras/today", tags=["cameras"])


def get_camera_today_service(
    session: Annotated[Session, Depends(get_session)],
    cameras: Annotated[CameraRepository, Depends(get_camera_repository)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> CameraTodayService:
    return CameraTodayService(session, cameras, ZoneInfo(settings.timezone))


def serialize(item: CameraToday) -> dict[str, Any]:
    return {
        "camera_id": item.camera_id,
        "label": item.label,
        "status": item.status,
        "enabled": item.enabled,
        "frames_today": item.frames_today,
        "last_frame_at_utc": (
            item.last_frame_at_utc.isoformat() if item.last_frame_at_utc else None
        ),
        "gecko_seen": item.gecko_seen,
        "last_error": item.last_error,
    }


@router.get("")
def list_camera_today(
    service: Annotated[CameraTodayService, Depends(get_camera_today_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> dict[str, Any]:
    """每台摄像头今天的状态。

    `frames_today = 0` 与「一切正常」是两回事：前者说明今天没有画面，
    用户不该把「没提醒」当成「没蜕皮」。
    """
    return {"items": [serialize(item) for item in service.list_for_owner(user.id)]}