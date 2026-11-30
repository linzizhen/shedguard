"""统一错误契约：所有对外错误都走同一套错误码与响应体结构。"""

from __future__ import annotations

from enum import StrEnum
from typing import Any


class ErrorCode(StrEnum):
    """对外错误码，取值即响应体中的字符串。"""

    INVALID_REQUEST = "INVALID_REQUEST"
    UNSUPPORTED_MEDIA_TYPE = "UNSUPPORTED_MEDIA_TYPE"
    PAYLOAD_TOO_LARGE = "PAYLOAD_TOO_LARGE"
    EMPTY_PAYLOAD = "EMPTY_PAYLOAD"
    NOT_FOUND = "NOT_FOUND"
    CONFLICT = "CONFLICT"
    STORAGE_UNAVAILABLE = "STORAGE_UNAVAILABLE"
    MODEL_UNAVAILABLE = "MODEL_UNAVAILABLE"
    CAMERA_UNAVAILABLE = "CAMERA_UNAVAILABLE"
    UNAUTHORIZED = "UNAUTHORIZED"
    RATE_LIMITED = "RATE_LIMITED"
    SIGNING_UNAVAILABLE = "SIGNING_UNAVAILABLE"
    INTERNAL_ERROR = "INTERNAL_ERROR"


class ApiError(Exception):
    """业务错误基类；子类只覆盖 code 与 status_code。"""

    code: ErrorCode = ErrorCode.INTERNAL_ERROR
    status_code: int = 500

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class InvalidRequestError(ApiError):
    code = ErrorCode.INVALID_REQUEST
    status_code = 400


class UnsupportedMediaTypeError(ApiError):
    code = ErrorCode.UNSUPPORTED_MEDIA_TYPE
    status_code = 415


class PayloadTooLargeError(ApiError):
    code = ErrorCode.PAYLOAD_TOO_LARGE
    status_code = 413


class EmptyPayloadError(ApiError):
    code = ErrorCode.EMPTY_PAYLOAD
    status_code = 400


class NotFoundError(ApiError):
    code = ErrorCode.NOT_FOUND
    status_code = 404


class ConflictError(ApiError):
    """资源冲突：例如同一宠物同一天已有蜕皮记录。"""

    code = ErrorCode.CONFLICT
    status_code = 409


class StorageUnavailableError(ApiError):
    code = ErrorCode.STORAGE_UNAVAILABLE
    status_code = 503


class ModelUnavailableError(ApiError):
    """模型未配置、文件损坏或输出不合法；调用方应降级而不是猜。"""

    code = ErrorCode.MODEL_UNAVAILABLE
    status_code = 503


class UnauthorizedError(ApiError):
    """缺少或无效的令牌；只在需要身份的接口上出现。"""

    code = ErrorCode.UNAUTHORIZED
    status_code = 401


class CameraUnavailableError(ApiError):
    """摄像头暂时取不到画面：网络不通或设备正在重启，可稍后重试。"""

    code = ErrorCode.CAMERA_UNAVAILABLE
    status_code = 502


class RateLimitedError(ApiError):
    """请求超过配置速率；客户端应退避重试，而不是重放业务逻辑。"""

    code = ErrorCode.RATE_LIMITED
    status_code = 429


class SigningUnavailableError(ApiError):
    """未配置 `secret_key`，无法签发短时媒体令牌；此时不应退化成「不校验」。"""

    code = ErrorCode.SIGNING_UNAVAILABLE
    status_code = 503


class InternalError(ApiError):
    code = ErrorCode.INTERNAL_ERROR
    status_code = 500


def error_payload(error: ApiError, request_id: str | None) -> dict[str, Any]:
    """构造统一错误响应体。"""
    return {
        "error": {
            "code": error.code.value,
            "message": error.message,
            "request_id": request_id,
        }
    }