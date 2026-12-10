"""表定义。字段与类型见规格第 4.1 节。"""

from __future__ import annotations

from sqlalchemy import (
    Boolean,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """所有表的声明式基类。"""


class UserRow(Base):
    """匿名账号；只存令牌的 sha256 摘要，不存明文。"""

    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    recovery_hash: Mapped[str | None] = mapped_column(
        String(64), nullable=True, unique=True
    )
    created_at_utc: Mapped[str] = mapped_column(String(40), nullable=False)
    last_seen_at_utc: Mapped[str | None] = mapped_column(String(40), nullable=True)

    def __repr__(self) -> str:  # pragma: no cover - 仅调试用
        return f"UserRow(id={self.id!r})"


class ImageRow(Base):
    __tablename__ = "images"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    device_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    rel_path: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    byte_size: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    captured_at_utc: Mapped[str] = mapped_column(String(40), nullable=False)
    local_date: Mapped[str] = mapped_column(String(10), nullable=False, index=True)
    received_at_utc: Mapped[str] = mapped_column(String(40), nullable=False)

    __table_args__ = (
        Index("ix_images_date_device_captured", "local_date", "device_id", "captured_at_utc"),
    )

    def __repr__(self) -> str:  # pragma: no cover - 仅调试用
        return f"ImageRow(id={self.id!r}, sha256={self.sha256[:8]!r})"


class ShedEventRow(Base):
    __tablename__ = "shed_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    device_id: Mapped[str] = mapped_column(String(64), nullable=False)
    event_date: Mapped[str] = mapped_column(String(10), nullable=False, index=True)
    outcome: Mapped[str] = mapped_column(String(16), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at_utc: Mapped[str] = mapped_column(String(40), nullable=False)
    updated_at_utc: Mapped[str] = mapped_column(String(40), nullable=False)

    __table_args__ = (
        UniqueConstraint("device_id", "event_date", name="uq_shed_events_device_date"),
    )

    def __repr__(self) -> str:  # pragma: no cover - 仅调试用
        return f"ShedEventRow(id={self.id!r}, date={self.event_date!r})"


class FrameMetricRow(Base):
    """一天一帧的体表信号。字段与类型见核心链路规格第 5.3 节。"""

    __tablename__ = "frame_metrics"

    image_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("images.id"), primary_key=True
    )
    device_id: Mapped[str] = mapped_column(String(64), nullable=False)
    local_date: Mapped[str] = mapped_column(String(10), nullable=False)
    detected: Mapped[int] = mapped_column(Integer, nullable=False)
    box_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    detector_name: Mapped[str] = mapped_column(String(64), nullable=False)
    detector_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    normalized: Mapped[int] = mapped_column(Integer, nullable=False)
    exposure_scale: Mapped[float] = mapped_column(Float, nullable=False)
    lightness_mean: Mapped[float | None] = mapped_column(Float, nullable=True)
    lightness_std: Mapped[float | None] = mapped_column(Float, nullable=True)
    saturation_mean: Mapped[float | None] = mapped_column(Float, nullable=True)
    high_light_ratio: Mapped[float | None] = mapped_column(Float, nullable=True)
    edge_density: Mapped[float | None] = mapped_column(Float, nullable=True)
    color_entropy: Mapped[float | None] = mapped_column(Float, nullable=True)
    background_lightness: Mapped[float | None] = mapped_column(Float, nullable=True)
    computed_at_utc: Mapped[str] = mapped_column(String(40), nullable=False)
    metrics_version: Mapped[str] = mapped_column(String(16), nullable=False)

    __table_args__ = (
        Index("ix_frame_metrics_device_date", "device_id", "local_date"),
    )

    def __repr__(self) -> str:  # pragma: no cover - 仅调试用
        return f"FrameMetricRow(image_id={self.image_id!r}, date={self.local_date!r})"


class PetRow(Base):
    """App 端手动管理的宠物。"""

    __tablename__ = "pets"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    species: Mapped[str] = mapped_column(String(64), nullable=False)
    morph: Mapped[str | None] = mapped_column(String(64), nullable=True)
    birth_date: Mapped[str | None] = mapped_column(String(10), nullable=True)
    created_at_utc: Mapped[str] = mapped_column(String(40), nullable=False)
    updated_at_utc: Mapped[str] = mapped_column(String(40), nullable=False)
    owner_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id"), nullable=False, index=True
    )

    def __repr__(self) -> str:  # pragma: no cover - 仅调试用
        return f"PetRow(id={self.id!r}, name={self.name!r})"


class ShedRecordRow(Base):
    """一次手动记录的蜕皮。同一宠物同一天只能开始一次蜕皮。"""

    __tablename__ = "shed_records"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    pet_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("pets.id"), nullable=False, index=True
    )
    started_on: Mapped[str] = mapped_column(String(10), nullable=False)
    completed_on: Mapped[str | None] = mapped_column(String(10), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    # 蜕完检查（P39④）：蜕完之后问三件事，结果留在这条记录上。
    check_clean: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    check_toes: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    check_stuck: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    checked_at_utc: Mapped[str | None] = mapped_column(String(40), nullable=True)
    created_at_utc: Mapped[str] = mapped_column(String(40), nullable=False)
    updated_at_utc: Mapped[str] = mapped_column(String(40), nullable=False)

    __table_args__ = (
        UniqueConstraint("pet_id", "started_on", name="uq_shed_records_pet_started"),
    )

    def __repr__(self) -> str:  # pragma: no cover - 仅调试用
        return f"ShedRecordRow(id={self.id!r}, pet={self.pet_id!r})"


class SheddingStateRow(Base):
    """一张图的蜕皮状态。字段与类型见蜕皮状态规格第 6 节。

    `device_id` 与 `local_date` 是从 `images` 冗余过来的，和 `frame_metrics`
    同一做法：按设备与日期区间聚合是主要查询，不必每次回连大表。
    """

    __tablename__ = "shedding_states"

    image_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("images.id"), primary_key=True
    )
    device_id: Mapped[str] = mapped_column(String(64), nullable=False)
    local_date: Mapped[str] = mapped_column(String(10), nullable=False)
    state: Mapped[str] = mapped_column(String(16), nullable=False)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    probabilities_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    detector_name: Mapped[str] = mapped_column(String(64), nullable=False)
    classifier_name: Mapped[str] = mapped_column(String(64), nullable=False)
    box_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    computed_at_utc: Mapped[str] = mapped_column(String(40), nullable=False)
    state_version: Mapped[str] = mapped_column(String(16), nullable=False)
    quality_reason: Mapped[str | None] = mapped_column(String(16), nullable=True)
    pipeline_signature: Mapped[str | None] = mapped_column(String(64), nullable=True)

    __table_args__ = (
        Index("ix_shedding_states_device_date", "device_id", "local_date"),
    )

    def __repr__(self) -> str:  # pragma: no cover - 仅调试用
        return f"SheddingStateRow(image_id={self.image_id!r}, state={self.state!r})"


class PushDeviceRow(Base):
    """App 上报的推送目标；token 唯一，同一台手机重复上报时覆盖。"""

    __tablename__ = "push_devices"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    device_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    pet_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("pets.id"), nullable=True, index=True
    )
    expo_push_token: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    platform: Mapped[str] = mapped_column(String(16), nullable=False)
    created_at_utc: Mapped[str] = mapped_column(String(40), nullable=False)
    updated_at_utc: Mapped[str] = mapped_column(String(40), nullable=False)
    owner_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id"), nullable=True, index=True
    )

    def __repr__(self) -> str:  # pragma: no cover - 仅调试用
        return f"PushDeviceRow(id={self.id!r}, platform={self.platform!r})"


class AlertRow(Base):
    """一条蜕皮提醒。同一设备同一天同一类型只保留一条。"""

    __tablename__ = "alerts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    device_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    pet_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("pets.id"), nullable=True, index=True
    )
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    local_date: Mapped[str] = mapped_column(String(10), nullable=False)
    state: Mapped[str] = mapped_column(String(16), nullable=False)
    image_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("images.id"), nullable=True
    )
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at_utc: Mapped[str] = mapped_column(String(40), nullable=False)
    delivered_at_utc: Mapped[str | None] = mapped_column(String(40), nullable=True)
    read_at_utc: Mapped[str | None] = mapped_column(String(40), nullable=True)
    push_status: Mapped[str] = mapped_column(String(16), nullable=False)

    __table_args__ = (
        UniqueConstraint("device_id", "local_date", "kind", name="ux_alerts_device_date_kind"),
        Index("ix_alerts_device_date", "device_id", "local_date"),
    )

    def __repr__(self) -> str:  # pragma: no cover - 仅调试用
        return f"AlertRow(id={self.id!r}, kind={self.kind!r}, date={self.local_date!r})"


class PortraitSettingRow(Base):
    """一只宠物的萌照偏好；没这行时用代码默认值。"""

    __tablename__ = "portrait_settings"

    pet_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("pets.id"), primary_key=True
    )
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False)
    per_day: Mapped[int] = mapped_column(Integer, nullable=False)
    start_hour: Mapped[int] = mapped_column(Integer, nullable=False)
    end_hour: Mapped[int] = mapped_column(Integer, nullable=False)
    updated_at_utc: Mapped[str] = mapped_column(String(40), nullable=False)

    def __repr__(self) -> str:  # pragma: no cover - 仅调试用
        return f"PortraitSettingRow(pet_id={self.pet_id!r}, per_day={self.per_day!r})"


class PortraitShotRow(Base):
    """一张已生成的萌照。同一设备同一天同一槽位只会生成一次。"""

    __tablename__ = "portrait_shots"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    device_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    pet_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("pets.id"), nullable=True, index=True
    )
    local_date: Mapped[str] = mapped_column(String(10), nullable=False)
    slot: Mapped[int] = mapped_column(Integer, nullable=False)
    source_image_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("images.id"), nullable=True
    )
    rel_path: Mapped[str] = mapped_column(String(255), nullable=False)
    width: Mapped[int] = mapped_column(Integer, nullable=False)
    height: Mapped[int] = mapped_column(Integer, nullable=False)
    score: Mapped[float] = mapped_column(Float, nullable=False)
    dhash: Mapped[str] = mapped_column(String(16), nullable=False)
    created_at_utc: Mapped[str] = mapped_column(String(40), nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "device_id", "local_date", "slot", name="ux_portrait_shots_device_date_slot"
        ),
        Index("ix_portrait_shots_pet_date", "pet_id", "local_date"),
    )

    def __repr__(self) -> str:  # pragma: no cover - 仅调试用
        return (
            f"PortraitShotRow(id={self.id!r}, date={self.local_date!r}, slot={self.slot!r})"
        )


class PortraitFeedbackRow(Base):
    """用户对萌照的反馈；`crop_head` 会额外带一个人工框。"""

    __tablename__ = "portrait_feedback"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    shot_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("portrait_shots.id"), nullable=False, index=True
    )
    owner_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id"), nullable=True, index=True
    )
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    crop_box: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at_utc: Mapped[str] = mapped_column(String(40), nullable=False)

    __table_args__ = (
        UniqueConstraint("shot_id", "kind", name="ux_portrait_feedback_shot_kind"),
    )

    def __repr__(self) -> str:  # pragma: no cover - 仅调试用
        return f"PortraitFeedbackRow(id={self.id!r}, kind={self.kind!r})"


class ContributionSettingRow(Base):
    """一个用户的「帮助改进识别」偏好；没这行时按默认值（关闭）处理。"""

    __tablename__ = "contribution_settings"

    owner_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id"), primary_key=True
    )
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False)
    include_full: Mapped[bool] = mapped_column(Boolean, nullable=False)
    created_at_utc: Mapped[str] = mapped_column(String(40), nullable=False)
    updated_at_utc: Mapped[str] = mapped_column(String(40), nullable=False)

    def __repr__(self) -> str:  # pragma: no cover - 仅调试用
        return f"ContributionSettingRow(owner_id={self.owner_id!r}, enabled={self.enabled!r})"


class ContributionSampleRow(Base):
    """一张待分享/已分享的照片；同一帧对同一用户只入队一次。"""

    __tablename__ = "contribution_samples"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    owner_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id"), nullable=False, index=True
    )
    device_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    pet_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("pets.id"), nullable=True
    )
    source_image_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("images.id"), nullable=False
    )
    state: Mapped[str] = mapped_column(String(16), nullable=False)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    local_date: Mapped[str] = mapped_column(String(10), nullable=False, index=True)
    crop_rel_path: Mapped[str] = mapped_column(String(255), nullable=False)
    full_rel_path: Mapped[str | None] = mapped_column(String(255), nullable=True)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    upload_status: Mapped[str] = mapped_column(String(16), nullable=False)
    upload_attempts: Mapped[int] = mapped_column(Integer, nullable=False)
    remote_crop_path: Mapped[str | None] = mapped_column(String(255), nullable=True)
    remote_full_path: Mapped[str | None] = mapped_column(String(255), nullable=True)
    uploaded_at_utc: Mapped[str | None] = mapped_column(String(40), nullable=True)
    created_at_utc: Mapped[str] = mapped_column(String(40), nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "source_image_id", "owner_id", name="ux_contribution_samples_image_owner"
        ),
    )

    def __repr__(self) -> str:  # pragma: no cover - 仅调试用
        return (
            f"ContributionSampleRow(id={self.id!r}, status={self.upload_status!r}, "
            f"date={self.local_date!r})"
        )


class ContributionExportRow(Base):
    """本地打包留档（离线补交/排查用，不是主通路）。"""

    __tablename__ = "contribution_exports"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    owner_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id"), nullable=False, index=True
    )
    filename: Mapped[str] = mapped_column(String(128), nullable=False)
    rel_path: Mapped[str] = mapped_column(String(255), nullable=False)
    sample_count: Mapped[int] = mapped_column(Integer, nullable=False)
    byte_size: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at_utc: Mapped[str] = mapped_column(String(40), nullable=False)

    def __repr__(self) -> str:  # pragma: no cover - 仅调试用
        return f"ContributionExportRow(id={self.id!r}, filename={self.filename!r})"


class StateCorrectionRow(Base):
    """用户对某张图的判定纠错：用户自认为的真值，与模型输出分开存。

    为什么不直接改 `shedding_states`：那一列是「模型当时说了什么」的事实记录，
    改掉就再也算不出模型准不准。纠错是另一层事实——「用户说其实是怎样」，
    两者并存才能既统计准确率、又把纠错样本喂给训练。
    """

    __tablename__ = "state_corrections"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    image_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("images.id"), nullable=False, index=True
    )
    owner_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id"), nullable=False, index=True
    )
    predicted_state: Mapped[str] = mapped_column(String(16), nullable=False)
    corrected_state: Mapped[str] = mapped_column(String(16), nullable=False)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    quality_reason: Mapped[str | None] = mapped_column(String(16), nullable=True)
    pipeline_signature: Mapped[str | None] = mapped_column(String(64), nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at_utc: Mapped[str] = mapped_column(String(40), nullable=False)

    __table_args__ = (
        # 同一用户对同一张图只保留一条纠错；再提交就是覆盖（改了主意）。
        UniqueConstraint("image_id", "owner_id", name="ux_state_corrections_image_owner"),
    )

    def __repr__(self) -> str:  # pragma: no cover - 仅调试用
        return (
            f"StateCorrectionRow(image={self.image_id!r}, "
            f"{self.predicted_state!r}->{self.corrected_state!r})"
        )


class CameraRow(Base):
    """用户添加的摄像头（数据来源之一，与 ESP32 设备同构）。

    `config_json` 只存非敏感配置；密码/密钥一律在 `secret_enc` 里加密。
    """

    __tablename__ = "cameras"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    owner_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id"), nullable=False, index=True
    )
    pet_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("pets.id"), nullable=True, index=True
    )
    provider: Mapped[str] = mapped_column(String(16), nullable=False)
    label: Mapped[str] = mapped_column(String(64), nullable=False)
    config_json: Mapped[str] = mapped_column(Text, nullable=False)
    secret_enc: Mapped[str] = mapped_column(Text, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    last_error: Mapped[str | None] = mapped_column(String(200), nullable=True)
    last_frame_at_utc: Mapped[str | None] = mapped_column(String(40), nullable=True)
    consecutive_failures: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at_utc: Mapped[str] = mapped_column(String(40), nullable=False)
    updated_at_utc: Mapped[str] = mapped_column(String(40), nullable=False)

    def __repr__(self) -> str:  # pragma: no cover - 仅调试用
        return (
            f"CameraRow(id={self.id!r}, provider={self.provider!r}, "
            f"status={self.status!r}, enabled={self.enabled!r})"
        )
