"""本周小结路由：一次请求返回一周的四个数字。

`GET /api/v1/weekly-summary`（本周）与 `?week_offset=-1`（上周）都用同一条查询，
App 只负责把数字翻成人话。
"""

from __future__ import annotations

from datetime import timedelta
from typing import Annotated, Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from shedguard_server.api.dependencies import get_current_user, get_session, get_settings
from shedguard_server.config import Settings
from shedguard_server.domain.user import User
from shedguard_server.services.weekly import WeeklyService, WeeklySummary, week_bounds

router = APIRouter(prefix="/api/v1/weekly-summary", tags=["weekly"])


def get_weekly_service(
    session: Annotated[Session, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> WeeklyService:
    return WeeklyService(session, ZoneInfo(settings.timezone))


def serialize(summary: WeeklySummary) -> dict[str, Any]:
    return {
        "start": summary.start.isoformat(),
        "end": summary.end.isoformat(),
        "photo_days": summary.photo_days,
        "photos": summary.photos,
        "analysed": summary.analysed,
        "sheds_completed": summary.sheds_completed,
        "sheds_in_progress": summary.sheds_in_progress,
        "alerts": summary.alerts,
    }


@router.get("")
def get_weekly_summary(
    service: Annotated[WeeklyService, Depends(get_weekly_service)],
    user: Annotated[User, Depends(get_current_user)],
    week_offset: Annotated[int, Query(ge=-52, le=0)] = 0,
) -> dict[str, Any]:
    """本周（默认）或之前某一周的统计；`week_offset=-1` 即上周。

    日期按服务端配置的时区算，App 不需要知道时区。
    """
    today = service.local_today() + timedelta(weeks=week_offset)
    summary = service.summarize(user.id, today=today)
    return serialize(summary)


#: 供测试与文档引用的周起止计算。
__all__ = ["get_weekly_summary", "router", "serialize", "week_bounds"]