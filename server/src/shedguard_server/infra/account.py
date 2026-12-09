"""账号级数据清理：把「删我的全部数据」做成一次可审计、可测试的原子操作。

为什么单独一个仓储而不是复用各业务仓储：

- 账号删除要跨 12 张表按外键顺序删，逐表调用业务仓储容易漏
  （之前「撤回只删 jpg 不删 json」就是这么漏的）。
- 删除前必须先把**磁盘文件路径**收集出来，删完数据库行就再也找不到它们了。
- 这里只做「取路径 + 按顺序删行」，不判断业务规则；文件删除由 `services/account.py` 负责。

约定：所有查询都以 `owner_id` 为起点推导，绝不接受调用方传入的 id 列表
——否则一个参数错误就能删掉别人的数据。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, cast

from sqlalchemy import CursorResult, delete, or_, select
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnElement

from shedguard_server.domain.camera import camera_device_id
from shedguard_server.infra.tables import (
    AlertRow,
    CameraRow,
    ContributionExportRow,
    ContributionSampleRow,
    ContributionSettingRow,
    FrameMetricRow,
    ImageRow,
    PetRow,
    PortraitFeedbackRow,
    PortraitSettingRow,
    PortraitShotRow,
    PushDeviceRow,
    SheddingStateRow,
    ShedEventRow,
    ShedRecordRow,
    StateCorrectionRow,
    UserRow,
)

#: 拍照查验把图片挂在 `pet-<pet_id>` 这个虚拟设备下（见 `services/pets.py`）。
PET_DEVICE_PREFIX = "pet-"


@dataclass(frozen=True)
class AccountPurge:
    """一次账号删除的结果；`file_paths` 是删库前捞出来的磁盘相对路径。"""

    counts: dict[str, int] = field(default_factory=dict)
    file_paths: tuple[str, ...] = ()

    @property
    def total(self) -> int:
        return sum(self.counts.values())


@dataclass(frozen=True)
class ExportSnapshot:
    """导出用的只读快照；字段已序列化成可直接写进 JSON 的形态。"""

    pets: tuple[dict[str, Any], ...] = ()
    shed_records: tuple[dict[str, Any], ...] = ()
    alerts: tuple[dict[str, Any], ...] = ()
    images: tuple[dict[str, Any], ...] = ()
    corrections: tuple[dict[str, Any], ...] = ()


class AccountRepository:
    """按 owner 推导并删除该账号名下的一切。"""

    def __init__(self, session: Session) -> None:
        self._session = session

    # ---- 查询 -------------------------------------------------------------

    def _pet_ids(self, owner_id: str) -> list[str]:
        rows = self._session.scalars(select(PetRow.id).where(PetRow.owner_id == owner_id))
        return list(rows)

    def _camera_devices(self, owner_id: str) -> list[str]:
        """摄像头的帧在 `images.device_id` 里是 `camera-<id>`（见 domain/camera.py）。"""
        rows = self._session.scalars(
            select(CameraRow.id).where(CameraRow.owner_id == owner_id)
        )
        return [camera_device_id(camera_id) for camera_id in rows]

    def _device_ids(self, owner_id: str, pet_ids: list[str]) -> list[str]:
        """账号用过的全部设备标识：摄像头、绑定的采集器、拍照查验的虚拟设备。"""
        devices = set(self._camera_devices(owner_id))
        devices.update(f"{PET_DEVICE_PREFIX}{pet_id}" for pet_id in pet_ids)
        rows = self._session.scalars(
            select(PushDeviceRow.device_id).where(
                or_(PushDeviceRow.owner_id == owner_id, PushDeviceRow.pet_id.in_(pet_ids))
            )
        )
        devices.update(device for device in rows if device)
        return sorted(devices)

    def _image_ids(
        self, owner_id: str, pet_ids: list[str], device_ids: list[str]
    ) -> list[str]:
        image_ids: set[str] = set()

        if pet_ids:
            image_ids.update(
                image_id
                for image_id in self._session.scalars(
                    select(AlertRow.image_id).where(AlertRow.pet_id.in_(pet_ids))
                )
                if image_id
            )
            image_ids.update(
                image_id
                for image_id in self._session.scalars(
                    select(PortraitShotRow.source_image_id).where(
                        PortraitShotRow.pet_id.in_(pet_ids)
                    )
                )
                if image_id
            )
        image_ids.update(
            self._session.scalars(
                select(ContributionSampleRow.source_image_id).where(
                    ContributionSampleRow.owner_id == owner_id
                )
            )
        )
        if device_ids:
            image_ids.update(
                self._session.scalars(
                    select(ImageRow.id).where(ImageRow.device_id.in_(device_ids))
                )
            )
            image_ids.update(
                image_id
                for image_id in self._session.scalars(
                    select(AlertRow.image_id).where(AlertRow.device_id.in_(device_ids))
                )
                if image_id
            )
        return sorted(image_ids)

    def _file_paths(
        self,
        owner_id: str,
        pet_ids: list[str],
        image_ids: list[str],
    ) -> list[str]:
        paths: set[str] = set()
        if image_ids:
            paths.update(
                self._session.scalars(select(ImageRow.rel_path).where(ImageRow.id.in_(image_ids)))
            )
        if pet_ids:
            paths.update(
                self._session.scalars(
                    select(PortraitShotRow.rel_path).where(PortraitShotRow.pet_id.in_(pet_ids))
                )
            )
        for crop, full in self._session.execute(
            select(ContributionSampleRow.crop_rel_path, ContributionSampleRow.full_rel_path).where(
                ContributionSampleRow.owner_id == owner_id
            )
        ):
            paths.add(crop)
            if full:
                paths.add(full)
        paths.update(
            self._session.scalars(
                select(ContributionExportRow.rel_path).where(
                    ContributionExportRow.owner_id == owner_id
                )
            )
        )
        return sorted(path for path in paths if path)

    # ---- 导出 -------------------------------------------------------------

    def snapshot(self, owner_id: str) -> ExportSnapshot:
        """把该账号的数据整理成导出用的只读快照（不做任何写入）。"""
        pet_rows = self._session.execute(
            select(
                PetRow.id,
                PetRow.name,
                PetRow.species,
                PetRow.morph,
                PetRow.birth_date,
                PetRow.created_at_utc,
                PetRow.updated_at_utc,
            )
            .where(PetRow.owner_id == owner_id)
            .order_by(PetRow.created_at_utc)
        ).all()
        pets = tuple(
            {
                "id": row.id,
                "name": row.name,
                "species": row.species,
                "morph": row.morph,
                "birth_date": row.birth_date,
                "created_at_utc": row.created_at_utc,
                "updated_at_utc": row.updated_at_utc,
            }
            for row in pet_rows
        )

        pet_ids = self._pet_ids(owner_id)
        device_ids = self._device_ids(owner_id, pet_ids)
        image_ids = self._image_ids(owner_id, pet_ids, device_ids)

        records: tuple[dict[str, Any], ...] = ()
        if pet_ids:
            record_rows = self._session.execute(
                select(
                    ShedRecordRow.id,
                    ShedRecordRow.pet_id,
                    ShedRecordRow.started_on,
                    ShedRecordRow.completed_on,
                    ShedRecordRow.notes,
                    ShedRecordRow.created_at_utc,
                    ShedRecordRow.updated_at_utc,
                )
                .where(ShedRecordRow.pet_id.in_(pet_ids))
                .order_by(ShedRecordRow.started_on)
            ).all()
            records = tuple(
                {
                    "id": row.id,
                    "pet_id": row.pet_id,
                    "started_on": row.started_on,
                    "completed_on": row.completed_on,
                    "notes": row.notes,
                    "created_at_utc": row.created_at_utc,
                    "updated_at_utc": row.updated_at_utc,
                }
                for row in record_rows
            )

        alert_filter: ColumnElement[bool] = AlertRow.device_id.in_(device_ids)
        if pet_ids:
            alert_filter = or_(alert_filter, AlertRow.pet_id.in_(pet_ids))
        alert_rows = self._session.execute(
            select(
                AlertRow.id,
                AlertRow.device_id,
                AlertRow.pet_id,
                AlertRow.kind,
                AlertRow.local_date,
                AlertRow.state,
                AlertRow.image_id,
                AlertRow.confidence,
                AlertRow.created_at_utc,
                AlertRow.read_at_utc,
            )
            .where(alert_filter)
            .order_by(AlertRow.created_at_utc)
        ).all()
        alerts = tuple(
            {
                "id": row.id,
                "device_id": row.device_id,
                "pet_id": row.pet_id,
                "kind": row.kind,
                "local_date": row.local_date,
                "state": row.state,
                "image_id": row.image_id,
                "confidence": row.confidence,
                "created_at_utc": row.created_at_utc,
                "read_at_utc": row.read_at_utc,
            }
            for row in alert_rows
        )

        images: tuple[dict[str, Any], ...] = ()
        if image_ids:
            image_rows = self._session.execute(
                select(
                    ImageRow.id,
                    ImageRow.device_id,
                    ImageRow.rel_path,
                    ImageRow.byte_size,
                    ImageRow.sha256,
                    ImageRow.captured_at_utc,
                    ImageRow.local_date,
                )
                .where(ImageRow.id.in_(image_ids))
                .order_by(ImageRow.local_date, ImageRow.captured_at_utc)
            ).all()
            images = tuple(
                {
                    "id": row.id,
                    "device_id": row.device_id,
                    "local_date": row.local_date,
                    "captured_at_utc": row.captured_at_utc,
                    "sha256": row.sha256,
                    "byte_size": row.byte_size,
                    "rel_path": row.rel_path,
                }
                for row in image_rows
            )

        return ExportSnapshot(
            pets=pets,
            shed_records=records,
            alerts=alerts,
            images=images,
            corrections=self._corrections(owner_id),
        )

    def _corrections(self, owner_id: str) -> tuple[dict[str, Any], ...]:
        """用户对判定的纠错；导出时一并带走，销毁时一并删除。"""
        rows = self._session.execute(
            select(
                StateCorrectionRow.id,
                StateCorrectionRow.image_id,
                StateCorrectionRow.predicted_state,
                StateCorrectionRow.corrected_state,
                StateCorrectionRow.confidence,
                StateCorrectionRow.note,
                StateCorrectionRow.created_at_utc,
            )
            .where(StateCorrectionRow.owner_id == owner_id)
            .order_by(StateCorrectionRow.created_at_utc)
        ).all()
        return tuple(
            {
                "id": row.id,
                "image_id": row.image_id,
                "predicted_state": row.predicted_state,
                "corrected_state": row.corrected_state,
                "confidence": row.confidence,
                "note": row.note,
                "created_at_utc": row.created_at_utc,
            }
            for row in rows
        )

    # ---- 删除 -------------------------------------------------------------

    def _exec_delete(self, statement: Any) -> int:
        """执行 DELETE 并返回影响行数；`Result` 上取 rowcount 需要收窄成 CursorResult。"""
        result = cast("CursorResult[Any]", self._session.execute(statement))
        return int(result.rowcount or 0)

    def purge(self, owner_id: str) -> AccountPurge:
        pet_ids = self._pet_ids(owner_id)
        camera_devices = self._camera_devices(owner_id)
        device_ids = self._device_ids(owner_id, pet_ids)
        image_ids = self._image_ids(owner_id, pet_ids, device_ids)
        file_paths = self._file_paths(owner_id, pet_ids, image_ids)

        counts: dict[str, int] = {}

        def run(name: str, statement: Any) -> None:
            counts[name] = self._exec_delete(statement)

        # 先删引用方，再删被引用方；顺序错了 SQLite 的外键会直接拒绝。
        feedback_filter: ColumnElement[bool] = PortraitFeedbackRow.owner_id == owner_id
        if pet_ids:
            feedback_filter = or_(
                feedback_filter,
                PortraitFeedbackRow.shot_id.in_(
                    select(PortraitShotRow.id).where(PortraitShotRow.pet_id.in_(pet_ids))
                ),
            )
        run("portrait_feedback", delete(PortraitFeedbackRow).where(feedback_filter))

        if pet_ids:
            run(
                "portrait_shots",
                delete(PortraitShotRow).where(PortraitShotRow.pet_id.in_(pet_ids)),
            )
            run(
                "portrait_settings",
                delete(PortraitSettingRow).where(PortraitSettingRow.pet_id.in_(pet_ids)),
            )
            run("shed_records", delete(ShedRecordRow).where(ShedRecordRow.pet_id.in_(pet_ids)))
            run(
                "alerts",
                delete(AlertRow).where(
                    or_(AlertRow.pet_id.in_(pet_ids), AlertRow.device_id.in_(device_ids))
                ),
            )
            run(
                "push_devices",
                delete(PushDeviceRow).where(
                    or_(PushDeviceRow.owner_id == owner_id, PushDeviceRow.pet_id.in_(pet_ids))
                ),
            )
        else:
            run("alerts", delete(AlertRow).where(AlertRow.device_id.in_(device_ids)))
            run(
                "push_devices",
                delete(PushDeviceRow).where(PushDeviceRow.owner_id == owner_id),
            )

        run("shed_events", delete(ShedEventRow).where(ShedEventRow.device_id.in_(device_ids)))
        run(
            "contribution_samples",
            delete(ContributionSampleRow).where(ContributionSampleRow.owner_id == owner_id),
        )
        run(
            "contribution_exports",
            delete(ContributionExportRow).where(ContributionExportRow.owner_id == owner_id),
        )
        run(
            "contribution_settings",
            delete(ContributionSettingRow).where(ContributionSettingRow.owner_id == owner_id),
        )
        run("cameras", delete(CameraRow).where(CameraRow.owner_id == owner_id))
        # 纠错引用 images，必须在删图片之前清掉。
        run(
            "state_corrections",
            delete(StateCorrectionRow).where(StateCorrectionRow.owner_id == owner_id),
        )
        # 宠物在 alerts / portraits / records / devices 之后删。
        if pet_ids:
            run("pets", delete(PetRow).where(PetRow.owner_id == owner_id))

        if image_ids:
            run(
                "frame_metrics",
                delete(FrameMetricRow).where(FrameMetricRow.image_id.in_(image_ids)),
            )
            run(
                "shedding_states",
                delete(SheddingStateRow).where(SheddingStateRow.image_id.in_(image_ids)),
            )
            run("images", delete(ImageRow).where(ImageRow.id.in_(image_ids)))

        run("users", delete(UserRow).where(UserRow.id == owner_id))
        self._session.commit()

        # 摄像头凭据存在 cameras.secret_enc 里，已随后者删除，这里只核对设备数。
        counts["camera_devices"] = len(camera_devices)
        return AccountPurge(counts=counts, file_paths=tuple(file_paths))
