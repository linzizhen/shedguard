"""匿名账号接口：换取令牌、查询当前身份。

没有注册/登录表单：App 首次启动调 `/anonymous` 拿 token，
之后所有需要身份的接口都用 `Authorization: Bearer <token>`。
"""

from __future__ import annotations

import contextlib
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Response
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field
from starlette.background import BackgroundTask

from shedguard_server.api.dependencies import (
    get_account_service,
    get_current_user,
    get_media_signer,
    get_user_repository,
)
from shedguard_server.domain.user import User
from shedguard_server.errors import SigningUnavailableError, UnauthorizedError
from shedguard_server.ids import new_request_id
from shedguard_server.infra.auth import (
    hash_recovery_code,
    hash_token,
    new_recovery_code,
    new_token,
)
from shedguard_server.infra.repository import UserRepository
from shedguard_server.infra.signing import MediaTokenSigner
from shedguard_server.services.account import AccountService

router = APIRouter(prefix="/api/v1/users", tags=["users"])


def serialize_user(user: User) -> dict[str, Any]:
    return {
        "user_id": user.id,
        "created_at_utc": user.created_at_utc.isoformat(),
        "last_seen_at_utc": (
            user.last_seen_at_utc.isoformat() if user.last_seen_at_utc else None
        ),
    }


@router.post("/anonymous", status_code=201)
def register_anonymous(
    users: Annotated[UserRepository, Depends(get_user_repository)],
) -> JSONResponse:
    """新建一个匿名账号；明文令牌与恢复码只在这里返回一次。"""
    token = new_token()
    recovery_code = new_recovery_code()
    user = User(id=new_request_id(), created_at_utc=datetime.now(UTC))
    users.add(user, hash_token(token), hash_recovery_code(recovery_code))
    return JSONResponse(
        {"user_id": user.id, "token": token, "recovery_code": recovery_code},
        status_code=201,
    )


class RecoverRequest(BaseModel):
    """用恢复码换回账号；`recovery_code` 允许带分隔符或小写。"""

    recovery_code: str = Field(min_length=8, max_length=64)


@router.post("/recover")
def recover_account(
    body: RecoverRequest,
    users: Annotated[UserRepository, Depends(get_user_repository)],
) -> dict[str, Any]:
    """用恢复码换发新令牌与新恢复码（旧的令牌与旧码同时失效）。

    为什么两个都换：恢复码一旦被使用，说明它已经离开过设备（抄写、截图、传阅），
    继续有效等于留一把备用钥匙。换发后旧码立即作废，用户拿到新的再保存一次。
    """
    user = users.find_by_recovery_hash(hash_recovery_code(body.recovery_code))
    if user is None:
        raise UnauthorizedError("恢复码无效")
    token = new_token()
    recovery_code = new_recovery_code()
    users.rotate_credentials(
        user.id,
        token_hash=hash_token(token),
        recovery_hash=hash_recovery_code(recovery_code),
    )
    return {
        "user_id": user.id,
        "token": token,
        "recovery_code": recovery_code,
    }


@router.post("/me/recovery-code")
def issue_recovery_code(
    user: Annotated[User, Depends(get_current_user)],
    users: Annotated[UserRepository, Depends(get_user_repository)],
) -> dict[str, Any]:
    """在已登录状态下生成新的恢复码；旧恢复码立即作废，令牌保持不变。"""
    recovery_code = new_recovery_code()
    users.set_recovery_hash(user.id, hash_recovery_code(recovery_code))
    return {"recovery_code": recovery_code}


@router.get("/me")
def get_me(user: Annotated[User, Depends(get_current_user)]) -> dict[str, Any]:
    return serialize_user(user)


@router.post("/me/media-token")
def issue_media_token(
    user: Annotated[User, Depends(get_current_user)],
    signer: Annotated[MediaTokenSigner, Depends(get_media_signer)],
) -> dict[str, Any]:
    """签发短时媒体令牌，供 `<img>` / `<Image>` 这类不能带请求头的场景放 URL。

    没有配置 `secret_key` 时返回 503，而不是退化成「不校验」。
    """
    if not signer.available:
        raise SigningUnavailableError(
            "服务端未配置 secret_key，暂时无法签发图片访问令牌；请用 Authorization 头访问图片。"
        )
    token, expires_at = signer.issue(user.id)
    return {"media_token": token, "expires_at": expires_at}


@router.get("/me/export")
def export_me(
    user: Annotated[User, Depends(get_current_user)],
    accounts: Annotated[AccountService, Depends(get_account_service)],
) -> FileResponse:
    """把当前账号的全部数据打包成 zip 下载。

    包含宠物档案、蜕皮记录、提醒、照片清单与原图。摄像头密码等凭据不导出——
    它们加密存储，导出一份密文对用户没有意义，反而是泄漏面。
    """
    path, filename = accounts.export_account(user.id)
    return FileResponse(
        path,
        media_type="application/zip",
        filename=filename,
        background=BackgroundTask(_remove_quietly, path),
    )


def _remove_quietly(path: Path) -> None:
    """响应发完后删掉临时包；删不掉也不能影响已经成功返回的下载。"""
    with contextlib.suppress(OSError):
        path.unlink(missing_ok=True)


@router.delete("/me", status_code=204)
def delete_me(
    user: Annotated[User, Depends(get_current_user)],
    accounts: Annotated[AccountService, Depends(get_account_service)],
) -> Response:
    """删除当前账号及其名下全部数据（含照片文件）。

    照片是「用户家里的画面」，所以这里不只删数据库行：宠物、蜕皮记录、提醒、
    推送设备、摄像头（含加密凭据）、萌照与反馈、贡献样本、这些数据关联的图片
    文件以及衍生指标与状态一并清掉。删完这个 token 立即失效（401）。
    """
    accounts.delete_account(user.id)
    return Response(status_code=204)
