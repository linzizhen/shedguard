"""应用配置：全部经 pydantic-settings 校验，非法值在启动时即失败。"""

from __future__ import annotations

from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from cryptography.fernet import Fernet
from pydantic import Field, ValidationInfo, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from shedguard_server.api.forwarded import parse_trusted_proxies

DEFAULT_TIMEZONE = "Asia/Shanghai"
DEFAULT_MAX_UPLOAD_BYTES = 10 * 1024 * 1024
DEFAULT_CAPTURE_HOUR = 20
DEFAULT_CAPTURE_WINDOW_MINUTES = 180
DEFAULT_DETECT_MIN_CONFIDENCE = 0.35
DEFAULT_BACKGROUND_DAYS = 7
DEFAULT_BASELINE_DAYS = 14
DEFAULT_MIN_BASELINE_SAMPLES = 7
DEFAULT_ROBUST_Z_THRESHOLD = 2.0
DEFAULT_ALERT_MIN_SIGNALS = 2
DEFAULT_ALERT_CONSECUTIVE_DAYS = 2
DEFAULT_STATE_MIN_CONFIDENCE = 0.6
DEFAULT_STATE_CROP_PADDING = 0.08
DEFAULT_EXPO_PUSH_URL = "https://exp.host/--/api/v2/push/send"
DEFAULT_PUSH_TIMEOUT_SECONDS = 5.0
DEFAULT_ALERT_COOLDOWN_HOURS = 24
# 安全默认值（P40）：照片默认保留 90 天、接口默认每分钟 60 次。
# 两者都保留 =0 关闭的能力；理由见 docs/specs/2026-12-10-security-and-deployment-design.md §3.3。
DEFAULT_IMAGE_RETENTION_DAYS = 90
DEFAULT_RATE_LIMIT_PER_MINUTE = 60
DEFAULT_RATE_LIMIT_BURST = 60


class Settings(BaseSettings):
    """服务配置，来源优先级：构造参数 > 环境变量 > .env 文件 > 缺省值。"""

    model_config = SettingsConfigDict(
        env_prefix="SHEDGUARD_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    data_dir: Path = Path("./data")
    db_url: str | None = None
    host: str = "127.0.0.1"
    port: int = Field(default=8000, ge=1, le=65535)
    max_upload_bytes: int = Field(default=DEFAULT_MAX_UPLOAD_BYTES, gt=0)
    timezone: str = DEFAULT_TIMEZONE
    log_level: str = "INFO"
    log_format: Literal["json", "console"] = "json"
    capture_hour: int = Field(default=DEFAULT_CAPTURE_HOUR, ge=0, le=23)
    capture_window_minutes: int = Field(default=DEFAULT_CAPTURE_WINDOW_MINUTES, ge=0, le=720)
    detector_model: str = ""
    detect_min_confidence: float = Field(
        default=DEFAULT_DETECT_MIN_CONFIDENCE, ge=0.0, le=1.0
    )
    background_days: int = Field(default=DEFAULT_BACKGROUND_DAYS, ge=1, le=60)
    baseline_days: int = Field(default=DEFAULT_BASELINE_DAYS, ge=3, le=90)
    min_baseline_samples: int = Field(default=DEFAULT_MIN_BASELINE_SAMPLES, ge=3, le=90)
    robust_z_threshold: float = Field(default=DEFAULT_ROBUST_Z_THRESHOLD, ge=1.0, le=6.0)
    alert_min_signals: int = Field(default=DEFAULT_ALERT_MIN_SIGNALS, ge=1, le=6)
    alert_consecutive_days: int = Field(default=DEFAULT_ALERT_CONSECUTIVE_DAYS, ge=1, le=7)
    state_model: str = ""
    state_min_confidence: float = Field(
        default=DEFAULT_STATE_MIN_CONFIDENCE, ge=0.0, le=1.0
    )
    state_crop_padding: float = Field(
        default=DEFAULT_STATE_CROP_PADDING, ge=0.0, le=0.3
    )
    # 输入质量门：默认关闭。现有测试大量用纯色块当上传图（拉普拉斯方差恒为 0），
    # 一开门会集体失真；生产环境需在 .env 里显式设 SHEDGUARD_QUALITY_GATE_ENABLED=true。
    quality_gate_enabled: bool = False
    quality_min_sharpness: float = Field(default=25.0, ge=0.0)
    quality_min_lightness: float = Field(default=18.0, ge=0.0, le=100.0)
    quality_max_saturated: float = Field(default=0.20, ge=0.0, le=1.0)
    quality_measure_size: int = Field(default=224, ge=64, le=1024)
    auto_process: bool = True
    push_enabled: bool = True
    expo_push_url: str = DEFAULT_EXPO_PUSH_URL
    push_timeout_seconds: float = Field(default=DEFAULT_PUSH_TIMEOUT_SECONDS, gt=0.0, le=60.0)
    alert_cooldown_hours: int = Field(default=DEFAULT_ALERT_COOLDOWN_HOURS, ge=0, le=168)
    # 鉴权：默认开启；关闭后所有请求视为同一个本机账号（仅用于本地测试/开发）。
    auth_enabled: bool = True
    # 固件上传用的静态设备令牌；为空则不校验设备身份并记 WARNING。
    device_token: str = ""
    # 允许跨域的来源，逗号分隔；"*" 表示全部。为空则不加 CORS 头（生产默认）。
    # 仅网页版调试/局域网演示时设为 "*"。
    cors_origins: str = ""
    # 设备健康兜底扫描：离线或连续未检出时生成提醒。
    health_monitor_enabled: bool = True
    health_scan_minutes: int = Field(default=10, ge=1, le=1440)
    device_silence_hours: int = Field(default=6, ge=1, le=48)
    no_detection_streak: int = Field(default=5, ge=2, le=20)
    # 设备的活跃抓拍时段；静默提醒只在这个时段内判定。
    capture_start_hour: int = Field(default=8, ge=0, le=23)
    capture_end_hour: int = Field(default=20, ge=0, le=23)
    # 照片保留：0 表示永久保留（保持原行为）；大于 0 时后台按天清理过期图片。
    image_retention_days: int = Field(default=DEFAULT_IMAGE_RETENTION_DAYS, ge=0, le=3650)
    # 请求速率限制：0 表示关闭；开启后按「客户端 IP + 令牌摘要」分组限流。
    rate_limit_per_minute: int = Field(default=DEFAULT_RATE_LIMIT_PER_MINUTE, ge=0, le=6000)
    rate_limit_burst: int = Field(default=DEFAULT_RATE_LIMIT_BURST, ge=1, le=6000)
    # 前端构建产物目录：留空时按仓库布局探测 app/dist；目录不存在则不托管页面。
    web_dir: str = ""
    # 萌照：每天挑一张近景发出来；开关关掉时后台不扫描，接口照常可读。
    portrait_enabled: bool = True
    portrait_scan_minutes: int = Field(default=10, ge=1, le=1440)
    portrait_min_subject_ratio: float = Field(default=0.10, ge=0.0, le=1.0)
    portrait_min_detector_confidence: float = Field(default=0.45, ge=0.0, le=1.0)
    portrait_max_output_px: int = Field(default=640, ge=128, le=2048)
    portrait_jpeg_quality: int = Field(default=88, ge=40, le=100)
    # 数据贡献：默认关闭上传；开关打开后把用户勾选的照片自动写进收件箱仓库。
    contribution_enabled: bool = True
    contribution_upload_enabled: bool = False
    contribution_upload_repo: str = ""
    contribution_upload_token: str = ""
    contribution_upload_minutes: int = Field(default=30, ge=1, le=1440)
    contribution_per_event_limit: int = Field(default=3, ge=1, le=10)
    contribution_max_pending: int = Field(default=200, ge=10, le=5000)
    contribution_crop_padding: float = Field(default=0.08, ge=0.0, le=0.3)
    contribution_upload_batch: int = Field(default=20, ge=1, le=200)
    # 摄像头接入：定时从 RTSP / 厂商云取一帧，走与设备上传相同的流水线。
    camera_enabled: bool = True
    camera_poll_minutes: int = Field(default=30, ge=1, le=1440)
    camera_timeout_seconds: float = Field(default=15.0, gt=0.0, le=120.0)
    camera_max_failures: int = Field(default=3, ge=1, le=20)
    secret_key: str = ""
    # 密钥轮换的过渡期用：旧密钥只用于解密，签名与加密始终用 secret_key。
    # 用 scripts/rotate_secret.py 把旧密文全部重写后即可删除这一行。
    secret_key_previous: str = ""
    # 可信反向代理（逗号分隔的 IP 或网段，如 127.0.0.1,172.17.0.0/16）。
    # 只有直连地址在名单内时才采信 X-Forwarded-For；留空则完全忽略该头。
    trusted_proxies: str = ""

    @field_validator("secret_key_previous")
    @classmethod
    def _validate_previous_secret_key(cls, value: str, info: ValidationInfo) -> str:
        """旧密钥同样必须合法；且没有当前密钥时配置旧密钥是无意义的。"""
        if not value:
            return value
        try:
            Fernet(value.encode("ascii"))
        except (ValueError, TypeError) as exc:
            msg = "SHEDGUARD_SECRET_KEY_PREVIOUS 不是合法的 Fernet 密钥（44 位 base64）"
            raise ValueError(msg) from exc
        current = info.data.get("secret_key", "")
        if not current:
            msg = (
                "配置了 SHEDGUARD_SECRET_KEY_PREVIOUS 但没有 SHEDGUARD_SECRET_KEY；"
                "旧密钥只用于过渡期解密，当前密钥必须同时存在"
            )
            raise ValueError(msg)
        if current == value:
            # 两把一样说明没真正轮换，属于配置错误，早点说比默默跑着好。
            msg = "SHEDGUARD_SECRET_KEY_PREVIOUS 与 SHEDGUARD_SECRET_KEY 相同，没有轮换的意义"
            raise ValueError(msg)
        return value

    @field_validator("trusted_proxies")
    @classmethod
    def _validate_trusted_proxies(cls, value: str) -> str:
        """逐项解析成网段；写错（如 300.1.1.1）启动即失败，而不是悄悄不限流。"""
        try:
            parse_trusted_proxies(value.split(","))
        except ValueError as exc:
            msg = f"SHEDGUARD_TRUSTED_PROXIES 里有非法地址/网段: {value!r}（{exc}）"
            raise ValueError(msg) from exc
        return value

    @field_validator("secret_key")
    @classmethod
    def _validate_secret_key(cls, value: str) -> str:
        """密钥一旦填了就必须是合法的 Fernet 密钥，启动时就失败。

        为什么在配置层拦：摄像头接口要用它解凭证、媒体令牌要用它签名，
        填错了以前只会在真正调用接口时抛 500（本机就踩过：43 位普通随机串），
        用户看到的是「服务内部错误」。在这里拦住，启动日志会直接说清楚。
        """
        if not value:
            return value
        try:
            Fernet(value.encode("ascii"))
        except (ValueError, TypeError) as exc:
            msg = (
                "SHEDGUARD_SECRET_KEY 不是合法的 Fernet 密钥（需 44 位 base64）；"
                "生成方式：python -c \"from cryptography.fernet import Fernet; "
                "print(Fernet.generate_key().decode())\""
            )
            raise ValueError(msg) from exc
        return value

    @field_validator("timezone")
    @classmethod
    def _validate_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            msg = f"无法识别的时区: {value!r}"
            raise ValueError(msg) from exc
        return value

    @field_validator("log_level")
    @classmethod
    def _validate_log_level(cls, value: str) -> str:
        allowed = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        normalized = value.upper()
        if normalized not in allowed:
            msg = f"日志级别必须是 {sorted(allowed)} 之一，收到 {value!r}"
            raise ValueError(msg)
        return normalized

    @model_validator(mode="after")
    def _derive_db_url(self) -> Settings:
        if self.db_url is None:
            db_path = self.data_dir / "shedguard.db"
            self.db_url = f"sqlite:///{db_path.as_posix()}"
        return self

    @property
    def resolved_db_url(self) -> str:
        """已派生完成的数据库连接串。"""
        if self.db_url is None:  # pragma: no cover - 构造后不可能为 None
            msg = "db_url 未初始化"
            raise RuntimeError(msg)
        return self.db_url

    @property
    def cors_origin_list(self) -> list[str]:
        """解析后的允许来源列表；空表示不启用 CORS。"""
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]

    @property
    def tzinfo(self) -> ZoneInfo:
        return ZoneInfo(self.timezone)