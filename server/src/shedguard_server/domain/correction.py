"""用户对判定的纠错。

只有「真的看过这只守宫」的人能给出真值，所以纠错天然带身份：
同一张图，不同用户可能给出不同结论（比如一个说正在蜕、一个说没在蜕），
两条都保留，统计时按用户分别看，不互相覆盖。

允许的真值只有三种：`normal` / `opaque` / `shedding`。
`unknown` 不是真值而是「我也看不出来」，把它当标签会把噪声写成事实。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from shedguard_server.domain.shedding import ShedState
from shedguard_server.errors import InvalidRequestError

#: 可以作为「真值」提交的状态；`unknown` 不在其中。
CORRECTABLE_STATES: frozenset[str] = frozenset(
    {ShedState.NORMAL.value, ShedState.OPAQUE.value, ShedState.SHEDDING.value}
)

#: 用户可选的说明，长度上限与备注一致。
MAX_NOTE_LENGTH = 200


@dataclass(frozen=True, slots=True)
class Correction:
    """一条纠错记录。"""

    id: str
    image_id: str
    owner_id: str
    predicted_state: str
    corrected_state: str
    confidence: float | None
    quality_reason: str | None
    pipeline_signature: str | None
    note: str | None
    created_at_utc: datetime


def normalize_corrected_state(raw: str) -> str:
    """校验并规范化用户提交的真值。"""
    value = raw.strip().lower()
    if value not in CORRECTABLE_STATES:
        allowed = " / ".join(sorted(CORRECTABLE_STATES))
        raise InvalidRequestError(f"corrected_state 只能是 {allowed}，收到 {raw!r}")
    return value


def normalize_note(raw: str | None) -> str | None:
    if raw is None:
        return None
    text = raw.strip()
    if not text:
        return None
    if len(text) > MAX_NOTE_LENGTH:
        raise InvalidRequestError(f"备注最多 {MAX_NOTE_LENGTH} 个字符")
    return text


def is_wrong(predicted: str, corrected: str) -> bool:
    """这次纠错是否说明模型判错了。

    模型给 `unknown`（看不清/没检出）而用户说是某一种具体状态，也算错——
    因为对用户来说「我明明看得出」而系统说看不清，就是一次失败。
    """
    return predicted != corrected