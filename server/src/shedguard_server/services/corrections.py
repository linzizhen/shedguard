"""判定纠错服务：记录「用户说其实是怎样」，并与模型当时的结论并列保存。"""

from __future__ import annotations

from datetime import UTC, datetime

from shedguard_server.domain.correction import (
    Correction,
    normalize_corrected_state,
    normalize_note,
)
from shedguard_server.domain.models import SheddingState
from shedguard_server.errors import NotFoundError
from shedguard_server.ids import new_request_id
from shedguard_server.infra.repository import (
    ImageRepository,
    SheddingStateRepository,
    StateCorrectionRepository,
)


class CorrectionService:
    def __init__(
        self,
        corrections: StateCorrectionRepository,
        images: ImageRepository,
        states: SheddingStateRepository,
    ) -> None:
        self._corrections = corrections
        self._images = images
        self._states = states

    def get(self, image_id: str, *, owner_id: str) -> Correction | None:
        return self._corrections.find(image_id, owner_id)

    def submit(
        self,
        image_id: str,
        *,
        owner_id: str,
        corrected_state: str,
        note: str | None = None,
    ) -> Correction:
        if self._images.find_by_id(image_id) is None:
            raise NotFoundError(f"图片不存在: {image_id}")

        state: SheddingState | None = self._states.find(image_id)
        predicted = state.state if state is not None else "unknown"
        correction = Correction(
            id=new_request_id(),
            image_id=image_id,
            owner_id=owner_id,
            predicted_state=predicted,
            corrected_state=normalize_corrected_state(corrected_state),
            confidence=state.confidence if state is not None else None,
            quality_reason=state.quality_reason if state is not None else None,
            pipeline_signature=(
                state.pipeline_signature if state is not None else None
            ),
            note=normalize_note(note),
            created_at_utc=datetime.now(UTC),
        )
        return self._corrections.upsert(correction)

    def list_for_owner(self, owner_id: str, *, limit: int = 100) -> list[Correction]:
        return self._corrections.list_for_owner(owner_id, limit=limit)