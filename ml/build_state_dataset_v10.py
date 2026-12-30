"""从统一人工审核表增量建集，原封保留 v9 的验证集和测试集。"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
from build_state_dataset_v8 import (
    BASE_RE,
    CLASS_ORDER,
    DHASH_THRESHOLD,
    PROJECT_ROOT,
    SPLITS,
    VIDEO_RE,
    dataset_hash,
    dhash_rgb,
    hamming,
)

V9 = PROJECT_ROOT / "ml/datasets/gecko-state-v9"
TARGET = V9.with_name("gecko-state-v10")
REVIEW = PROJECT_ROOT / "data/remaining-review.csv"
SUSPECTS = PROJECT_ROOT / ".work/species-filter/suspect-reviewed-nontarget.csv"


@dataclass(frozen=True)
class Sample:
    source: str
    split: str
    label: str
    base: str
    video: str
    digests: frozenset[str]
    hashes: frozenset[int]
    row: dict[str, str]
    data: bytes

    def collision(self, other: Sample) -> str:
        if self.video and self.video == other.video and self.split != other.split:
            return "same_video"
        if self.digests & other.digests or self.base == other.base:
            return "same_source"
        if any(
            hamming(a, b) <= DHASH_THRESHOLD for a in self.hashes for b in other.hashes
        ):
            return "near_duplicate"
        return ""


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def image_info(raw: bytes) -> tuple[int, int, int]:
    image = cv2.imdecode(np.frombuffer(raw, dtype=np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError("无法解码图片")
    return (
        image.shape[1],
        image.shape[0],
        dhash_rgb(cv2.cvtColor(image, cv2.COLOR_BGR2RGB)),
    )


def read_source(root: Path, key: str) -> bytes:
    path = (root / key).resolve()
    if not path.is_relative_to(root.resolve()) or path.suffix.lower() not in {
        ".jpg",
        ".jpeg",
    }:
        raise ValueError(f"非预期图片路径 {key}")
    return path.read_bytes()


def sample(
    root: Path, base: Path, key: str, label: str, old: dict[str, str] | None
) -> Sample:
    raw = read_source(root, key)
    digest = sha(raw)
    width, height, dh = image_info(raw)
    name = Path(key).name
    video = VIDEO_RE.search(name)
    source_base = BASE_RE.sub("", re.sub(r"^web_\d+_", "", name)).casefold()
    if old is not None:
        row = old.copy()
        if digest != row["sha256_source"]:
            raise ValueError(f"原图已变化 {key}")
        data = read_source(base, row["file"])
        if label != row["label"]:
            row["file"] = f"train/{label}/{Path(row['file']).name}"
            row["note"] = f"v9={row['label']}，按后续人工判定改标"
            row["label"] = label
            row["label_source"] = "user_manual_review_v10"
    else:
        data = raw
        uid = f"v10-{digest[:16]}"
        row = {
            "file": f"train/{label}/{uid}.jpg",
            "split": "train",
            "label": label,
            "group_id": video[1] if video else uid,
            "group_size": "1",
            "origin": Path(key).parent.name,
            "origin_name": name,
            "source_rel": key,
            "label_source": "user_manual_review_v10",
            "species_screen": "",
            "width": str(width),
            "height": str(height),
            "sha256_source": digest,
            "dhash": f"{dh:016x}",
            "note": "统一审核表补录",
        }
    # v9 的 JPEG 经过重编码，同时比较原图与模型实际读取的字节。
    disk_hash = image_info(data)[2] if data != raw else dh
    return Sample(
        key,
        row["split"],
        label,
        source_base,
        video[1] if video else "",
        frozenset((digest, sha(data))),
        frozenset((dh, disk_hash)),
        row,
        data,
    )


def inventory(folder: Path, split: str) -> dict[str, str]:
    return {
        p.relative_to(folder).as_posix(): sha(p.read_bytes())
        for p in (folder / split).rglob("*.jpg")
    }


def build(
    root: Path, base: Path, review: Path, target: Path, suspects: set[str]
) -> dict:
    if target.exists():
        raise FileExistsError(f"拒绝覆盖已有数据集 {target}")
    snapshot = review.read_bytes()
    decisions: dict[str, str] = {}
    for row in csv.DictReader(io.StringIO(snapshot.decode("utf-8-sig"))):
        key = row["file"]
        if not key or key in decisions:
            raise ValueError(f"审核表缺少文件名或键重复 {key}")
        decisions[key] = row["decision"]
    with (base / "manifest.csv").open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    prior = {r["source_rel"]: r for r in rows}
    if len(prior) != len(rows) or not prior.keys() <= decisions.keys():
        raise ValueError("v9 审核记录缺失或源图重复")
    if (
        dataset_hash(base)
        != json.loads((base / "stats.json").read_text(encoding="utf-8"))["dataset_hash"]
    ):
        raise ValueError("v9 图片与原始记录不一致")
    chosen: list[Sample] = []
    excluded: list[dict[str, str]] = []
    changed = []
    for key, row in prior.items():
        label = decisions[key]
        if row["split"] != "train" and label != row["label"]:
            raise ValueError(f"固定验证或测试标签已变化，请单独复核 {key}")
        if label not in CLASS_ORDER:
            excluded.append({"file": key, "reason": "withdrawn"})
            continue
        if label != row["label"]:
            changed.append(key)
        chosen.append(sample(root, base, key, label, row))

    for key in sorted(decisions.keys() - prior.keys()):
        label = decisions[key]
        if label not in CLASS_ORDER:
            continue
        if key.startswith("data/opaque_review/"):
            excluded.append({"file": key, "reason": "diagnostic"})
            continue
        if key in suspects or re.search(
            r"Anolis_|australian-barking-gecko", Path(key).name, re.IGNORECASE
        ):
            excluded.append({"file": key, "reason": "species_review"})
            continue
        candidate = sample(root, base, key, label, None)
        for existing in chosen:
            reason = candidate.collision(existing)
            if reason:
                excluded.append(
                    {"file": key, "reason": reason, "against": existing.source}
                )
                break
        else:
            chosen.append(candidate)

    for i, item in enumerate(chosen):
        for other in chosen[:i]:
            if item.split != other.split and item.collision(other):
                raise ValueError(f"跨划分泄漏 {item.source} / {other.source}")
    if len({s.row["file"] for s in chosen}) != len(chosen) or len(
        {sha(s.data) for s in chosen}
    ) != len(chosen):
        raise ValueError("输出文件重名或字节重复")
    grouped = Counter(s.video for s in chosen if s.video and s.split == "train")
    counts = {
        split: {
            label: sum(s.split == split and s.label == label for s in chosen)
            for label in CLASS_ORDER
        }
        for split in SPLITS
    }
    target.mkdir()
    (target / "remaining-review.csv").write_bytes(snapshot)
    for item in chosen:
        if item.video and item.split == "train":
            item.row.update(group_id=item.video, group_size=str(grouped[item.video]))
        path = target / item.row["file"]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(item.data)
    (target / "labels.json").write_bytes((base / "labels.json").read_bytes())
    with (target / "manifest.csv").open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(s.row for s in chosen)
    for split in ("valid", "test"):
        if inventory(base, split) != inventory(target, split):
            raise ValueError(f"固定划分 {split} 未原样保留")
    if any((target / s.row["file"]).read_bytes() != s.data for s in chosen):
        raise ValueError("数据集落盘校验失败")
    report = {
        "version": target.name,
        "review_sha256": sha(snapshot),
        "dataset_hash": dataset_hash(target),
        "total": len(chosen),
        "final_counts": counts,
        "train_added": sum(s.source not in prior for s in chosen),
        "relabeled": changed,
        "review_counts": Counter(decisions.values()),
        "exclusion_counts": Counter(e["reason"] for e in excluded),
        "train_videos": grouped,
        "fixed_valid_test": True,
        "cross_split_collisions": 0,
        "ok": True,
    }
    for filename, content in (
        ("verification.json", report),
        ("stats.json", {**report, "excluded": excluded}),
    ):
        (target / filename).write_text(
            json.dumps(content, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    (target / "dataset_card.md").write_text(
        f"# {target.name} 人工审核增量集\n\n"
        f"共 {len(chosen)} 张，训练集新增 {report['train_added']} 张，改标 {len(changed)} 张。"
        "验证与测试逐字节沿用 v9。仅使用人工二态标签，原图或裁图按审核时版本保留。"
        "同视频只能出现在同一划分，同一视频内的不同画面仍有相关性。"
        "仅供内部实验，不能替代真实饲养箱验收。详情见 stats.json。\n",
        encoding="utf-8",
    )
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--review", type=Path, default=REVIEW)
    parser.add_argument("--suspects", type=Path, default=SUSPECTS)
    args = parser.parse_args()
    with args.suspects.open(encoding="utf-8-sig") as f:
        suspects = {r["file"] for r in csv.DictReader(f)}
    result = build(PROJECT_ROOT, V9, args.review, TARGET, suspects)
    (TARGET / SUSPECTS.name).write_bytes(args.suspects.read_bytes())
    print(json.dumps(result, ensure_ascii=False, indent=2))
