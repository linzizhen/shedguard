"""按服务端二态分类口径选 v10，仅用验证集锁定种子，再复测固定测试集。"""

from __future__ import annotations

import csv
import json
from collections.abc import Iterable
from pathlib import Path

from build_state_dataset_v10 import TARGET, V9, dataset_hash, inventory, sha
from eval_state_thresholds import PROJECT_ROOT, OnnxStateClassifier, load_frame
from shedguard_server.config import (
    DEFAULT_STATE_CROP_PADDING,
    DEFAULT_STATE_MIN_CONFIDENCE,
)
from shedguard_server.domain.imaging import ImageFrame
from shedguard_server.domain.shedding import crop_box, crop_frame

SEEDS = (42, 43, 44)
CANDIDATES = {seed: f"gecko-state-v10g-s{seed}" for seed in SEEDS}
BASELINES = (
    "gecko-state-v2",
    "gecko-state-v7",
    "gecko-state-v9g",
    "gecko-state-v9g-s43",
    "gecko-state-v9g-s44",
)
OUT = PROJECT_ROOT / "ml/runs/gecko-state-v10"
PI = PROJECT_ROOT / ".work/edge-spike/pi-results-retry2/pi-probe-retry2"
Frames = list[tuple[str, str, ImageFrame]]


def verdict(label: str, confidence: float) -> str:
    return label if confidence >= DEFAULT_STATE_MIN_CONFIDENCE else "unknown"


def metrics(pairs: Iterable[tuple[str, str]]) -> dict[str, int]:
    rows = list(pairs)
    return {
        "correct": sum(a == b for a, b in rows),
        "total": len(rows),
        "tp": rows.count(("shedding", "shedding")),
        "fp": rows.count(("normal", "shedding")),
        "fn": rows.count(("shedding", "normal")),
        "unknown": sum(b == "unknown" for _, b in rows),
        "unknown_positive": rows.count(("shedding", "unknown")),
    }


def choose(scores: dict[int, dict[str, int]]) -> int:
    def rank(seed: int) -> tuple[int, int, int, int]:
        r = scores[seed]
        return (r["correct"], r["tp"], -r["fp"], -seed)

    return max(scores, key=rank)


def load_split(split: str) -> Frames:
    if inventory(V9, split) != inventory(TARGET, split):
        raise ValueError(f"{split} 与 v9 不一致")
    paths = sorted((TARGET / split).glob("*/*.jpg"))
    return [
        (p.relative_to(TARGET).as_posix(), p.parent.name, load_frame(p)) for p in paths
    ]


def supplementary() -> dict[str, Frames]:
    groups: dict[str, Frames] = {}
    snapshot = TARGET / "remaining-review.csv"
    if snapshot.exists():
        stats = json.loads((TARGET / "stats.json").read_text(encoding="utf-8"))
        if sha(snapshot.read_bytes()) != stats["review_sha256"]:
            raise ValueError("审核快照已变化")
        with snapshot.open(encoding="utf-8-sig") as f:
            labels = {r["file"]: r["decision"] for r in csv.DictReader(f)}
        files = [r["file"] for r in stats["excluded"] if r["reason"] == "diagnostic"]
        groups["diagnostic"] = [
            (key, labels[key], load_frame(PROJECT_ROOT / key)) for key in files
        ]
    if (PI / "records.json").exists():
        truth = json.loads(
            (PI.parent / "ground-truth.json").read_text(encoding="utf-8")
        )["ground_truth"]["label"]
        groups["screen"] = []
        for r in json.loads((PI / "records.json").read_text(encoding="utf-8")):
            path = PI / f"raw_{r['i']:02d}.jpg"
            frame = load_frame(path)
            box = crop_box(
                tuple(r["box"]),
                width=frame.width,
                height=frame.height,
                padding=DEFAULT_STATE_CROP_PADDING,
            )
            groups["screen"].append((path.name, truth, crop_frame(frame, box)))
    return groups


def model_path(name: str) -> Path:
    return PROJECT_ROOT / "ml/models" / f"{name}.onnx"


def evaluate(
    name: str, groups: dict[str, Frames], predictions: list[dict]
) -> dict[str, dict[str, int]]:
    classifier = OnnxStateClassifier.from_path(model_path(name))
    scores = {}
    for split, frames in groups.items():
        pairs = []
        for file, truth, frame in frames:
            pred = classifier.classify(frame)
            state = verdict(pred.state.value, pred.confidence)
            predictions.append(
                {
                    "model": name,
                    "split": split,
                    "file": file,
                    "truth": truth,
                    "state": state,
                    "confidence": pred.confidence,
                    "p_shedding": pred.probabilities["shedding"],
                }
            )
            pairs.append((truth, state))
        scores[split] = metrics(pairs)
    return scores


def save(path: Path, payload: dict) -> None:
    path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    stats = json.loads((TARGET / "verification.json").read_text(encoding="utf-8"))
    if not stats["ok"] or dataset_hash(TARGET) != stats["dataset_hash"]:
        raise ValueError("数据集校验失败")
    predictions: list[dict] = []
    valid = {"valid": load_split("valid")}
    scores = {name: evaluate(name, valid, predictions) for name in CANDIDATES.values()}
    winner = choose({seed: scores[name]["valid"] for seed, name in CANDIDATES.items()})
    lock = {
        "selected": CANDIDATES[winner],
        "threshold": DEFAULT_STATE_MIN_CONFIDENCE,
        "valid": {name: score["valid"] for name, score in scores.items()},
        "dataset_hash": stats["dataset_hash"],
        "onnx_sha256": {
            name: sha(model_path(name).read_bytes()) for name in CANDIDATES.values()
        },
    }
    save(OUT / "selection.json", lock)
    print(json.dumps(lock, ensure_ascii=False), flush=True)
    groups = {"test": load_split("test"), **supplementary()}
    for name in CANDIDATES.values():
        scores[name].update(evaluate(name, groups, predictions))
    for name in BASELINES:
        scores[name] = evaluate(name, {**valid, **groups}, predictions)
    save(OUT / "evaluation.json", {"selection": lock, "models": scores})
    with (OUT / "predictions.csv").open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(predictions[0]))
        writer.writeheader()
        writer.writerows(predictions)
    for name, score in scores.items():
        print(name, score["test"])


if __name__ == "__main__":
    main()
