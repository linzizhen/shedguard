"""验证 v10 的验证集选型和低置信度统计口径。"""

from eval_state_v10 import choose, metrics, verdict


def test_abstention_is_separate_from_false_negative() -> None:
    assert verdict("normal", 0.6) == "normal"
    assert verdict("shedding", 0.5999) == "unknown"
    result = metrics(
        [
            ("normal", "normal"),
            ("normal", "shedding"),
            ("normal", "unknown"),
            ("shedding", "normal"),
            ("shedding", "shedding"),
            ("shedding", "unknown"),
        ]
    )
    assert result == {
        "correct": 2,
        "total": 6,
        "tp": 1,
        "fp": 1,
        "fn": 1,
        "unknown": 2,
        "unknown_positive": 1,
    }


def test_selection_respects_validation_order() -> None:
    def row(correct: int, tp: int, fp: int) -> dict[str, int]:
        return {"correct": correct, "tp": tp, "fp": fp}

    assert choose({42: row(29, 5, 2), 43: row(28, 6, 2), 44: row(28, 8, 0)}) == 42
    assert choose({42: row(29, 5, 2), 43: row(29, 6, 3), 44: row(29, 6, 2)}) == 44
    assert choose({42: row(29, 5, 0), 44: row(29, 6, 2), 43: row(29, 6, 2)}) == 43
