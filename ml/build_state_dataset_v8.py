"""构建清理后的蜕皮状态数据集 `gecko-state-v8`（P48-B 续整理）。

输入：`data/state-dataset-v8-curation.csv`（v4 人工清单剔除误筛目标外 / 不清晰项并补充新复核候选）。
处理：按 SHA-256、原始 base、Bilibili 视频 ID 与 dHash ≤ 8 合并分组 → 丢弃标签冲突组 → 每组建代表
→ 按组分层重划 train/valid/test。
输出：`ml/datasets/gecko-state-v8/`（图片、`labels.json`、`stats.json`、`manifest.csv`、
`dataset_card.md`、`README.md`），不覆盖历史数据集，不修改任何 L1 原始数据。
"""

from __future__ import annotations

import csv
import hashlib
import json
import re
import shutil
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CURATION = PROJECT_ROOT / "data" / "state-dataset-v8-curation.csv"
TARGET = PROJECT_ROOT / "ml" / "datasets" / "gecko-state-v8"
V7_MANIFEST = PROJECT_ROOT / "ml" / "datasets" / "gecko-state-v7" / "manifest.csv"
NEW_SPLIT_HINTS = {
    "v8-T051": "test",
    "v8-T038": "test",
    "v8-T018": "test",
}
SPLITS = ("train", "valid", "test")
CLASS_ORDER = ("normal", "shedding")
INPUT_SIZE = 224
DHASH_THRESHOLD = 8
SEED = 20261218
JPEG_QUALITY = 95
BASE_RE = re.compile(r"_jpg\.rf\.[0-9a-f]+\.(jpg|jpeg|png)$", re.IGNORECASE)
VIDEO_RE = re.compile(r"(BV[0-9A-Za-z]+)")


@dataclass
class Item:
    pool_id: str
    origin: str
    source_rel: str
    origin_name: str
    label: str
    label_source: str
    species_screen: str
    note: str
    width: int
    height: int
    bytes: int
    sha256: str
    dhash: int
    base: str


def dhash_rgb(rgb: np.ndarray, size: int = 8) -> int:
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    small = cv2.resize(gray, (size + 1, size), interpolation=cv2.INTER_AREA)
    diff = small[:, 1:] > small[:, :-1]
    bits = 0
    for value in diff.flatten():
        bits = (bits << 1) | int(bool(value))
    return bits


def hamming(a: int, b: int) -> int:
    return (a ^ b).bit_count()


class UnionFind:
    def __init__(self, n: int) -> None:
        self.parent = list(range(n))

    def find(self, x: int) -> int:
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[rb] = ra


def load_items() -> tuple[list[Item], list[dict[str, str]]]:
    rows = list(csv.DictReader(CURATION.open(encoding="utf-8")))
    items: list[Item] = []
    skipped: list[dict[str, str]] = []
    for row in rows:
        if row["label"] not in CLASS_ORDER:
            continue
        path = PROJECT_ROOT / row["source_rel"]
        if not path.is_file():
            skipped.append({"pool_id": row["pool_id"], "reason": "missing_source"})
            continue
        raw = path.read_bytes()
        bgr = cv2.imdecode(np.frombuffer(raw, dtype=np.uint8), cv2.IMREAD_COLOR)
        if bgr is None:
            skipped.append({"pool_id": row["pool_id"], "reason": "decode_failed"})
            continue
        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        h, w = rgb.shape[:2]
        if min(h, w) < 32:
            skipped.append({"pool_id": row["pool_id"], "reason": "too_small"})
            continue
        items.append(
            Item(
                pool_id=row["pool_id"],
                origin=row["origin"],
                source_rel=row["source_rel"].replace("\\", "/"),
                origin_name=row["origin_name"],
                label=row["label"],
                label_source=row["label_source"],
                species_screen=row["species_screen"],
                note=row["note"],
                width=w,
                height=h,
                bytes=len(raw),
                sha256=hashlib.sha256(raw).hexdigest(),
                dhash=dhash_rgb(rgb),
                base=BASE_RE.sub("", row["origin_name"]) if row["origin"] == "gecko-state-v2" else row["origin_name"],
            )
        )
    return items, skipped


def build_groups(items: list[Item]) -> tuple[list[list[int]], list[str]]:
    uf = UnionFind(len(items))
    conflicts: list[str] = []
    # 1) exact sha / same base / same source video
    by_sha: dict[str, int] = {}
    by_base: dict[str, int] = {}
    by_video: dict[str, int] = {}
    for i, item in enumerate(items):
        if item.sha256 in by_sha:
            uf.union(i, by_sha[item.sha256])
        else:
            by_sha[item.sha256] = i
        if item.base in by_base:
            uf.union(i, by_base[item.base])
        else:
            by_base[item.base] = i
        match = VIDEO_RE.search(item.origin_name)
        if match:
            video = match.group(1)
            if video in by_video:
                uf.union(i, by_video[video])
            else:
                by_video[video] = i
    # 2) perceptual near-duplicate
    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            if hamming(items[i].dhash, items[j].dhash) <= DHASH_THRESHOLD:
                uf.union(i, j)
    grouped: dict[int, list[int]] = {}
    for i in range(len(items)):
        grouped.setdefault(uf.find(i), []).append(i)
    groups: list[list[int]] = []
    for members in grouped.values():
        labels = {items[i].label for i in members}
        if len(labels) > 1:
            conflicts.append(
                "conflict: " + " | ".join(f"{items[i].pool_id}({items[i].label})" for i in members)
            )
            continue
        groups.append(members)
    return groups, conflicts


def choose_representative(items: list[Item], members: list[int]) -> int:
    def score(i: int) -> tuple[int, int, int]:
        it = items[i]
        # 优先 v2 原裁剪（标签来自原始标注或既有复核），其次分辨率与字节数
        origin_rank = 1 if it.origin == "gecko-state-v2" else 0
        return (origin_rank, it.width * it.height, it.bytes)

    return max(members, key=score)


def dataset_hash(root: Path) -> str:
    digest = hashlib.sha256()
    for split in SPLITS:
        for label in CLASS_ORDER:
            for path in sorted((root / split / label).glob("*.jpg")):
                digest.update(f"{split}/{label}/{path.name}".encode())
                digest.update(path.read_bytes())
    return digest.hexdigest()


def main() -> int:
    items, skipped = load_items()
    groups, conflicts = build_groups(items)
    print(f"curation items={len(items)} skipped={len(skipped)} groups={len(groups)} conflicts={len(conflicts)}")
    for line in conflicts[:20]:
        print(" ", line)

    v7_rows = list(csv.DictReader(V7_MANIFEST.open(encoding="utf-8")))
    v7_splits = {row["group_id"]: row["split"] for row in v7_rows}
    v7_label_by_id = {row["group_id"]: row["label"] for row in v7_rows}
    reps: list[int] = []
    rep_group_size: dict[int, int] = {}
    split_of: dict[int, str] = {}
    split_conflicts: list[str] = []
    for members in groups:
        v7_members = [i for i in members if items[i].pool_id in v7_splits]
        fixed_splits = {v7_splits[items[i].pool_id] for i in v7_members}
        if len(fixed_splits) > 1:
            split_conflicts.append(
                "split-conflict: " + " | ".join(f"{items[i].pool_id}({v7_splits[items[i].pool_id]})" for i in v7_members)
            )
            continue
        if v7_members:
            # 保留 v7 既有代表，确保 valid/test 图片集合与 v7 一致（仅允许显式修正的标签变化）
            rep = max(v7_members, key=lambda i: (choose_representative(items, [i]), items[i].bytes))
            fixed_split = next(iter(fixed_splits))
            fixed_label = v7_label_by_id[items[rep].pool_id]
            if items[rep].label != fixed_label and not items[rep].label_source.startswith("manual_correction"):
                split_conflicts.append(f"label-change-without-correction: {items[rep].pool_id} {fixed_label}->{items[rep].label}")
                continue
            split = fixed_split
        else:
            rep = choose_representative(items, members)
            hints = {NEW_SPLIT_HINTS.get(items[i].pool_id) for i in members if items[i].pool_id in NEW_SPLIT_HINTS}
            if len(hints) > 1:
                split_conflicts.append("hint-conflict: " + " | ".join(items[i].pool_id for i in members))
                continue
            split = next(iter(hints), "train")
        reps.append(rep)
        rep_group_size[rep] = len(members)
        split_of[rep] = split
    if split_conflicts:
        print(f"dropped split conflicts={len(split_conflicts)}")
        for line in split_conflicts[:20]:
            print(" ", line)

    if TARGET.exists():
        shutil.rmtree(TARGET)
    for split in SPLITS:
        for label in CLASS_ORDER:
            (TARGET / split / label).mkdir(parents=True, exist_ok=True)

    manifest_rows = []
    for i in sorted(reps, key=lambda k: (split_of[k], items[k].label, items[k].pool_id)):
        item = items[i]
        split = split_of[i]
        dst = TARGET / split / item.label / f"{item.pool_id}.jpg"
        with Image.open(PROJECT_ROOT / item.source_rel) as handle:
            handle.convert("RGB").save(dst, "JPEG", quality=JPEG_QUALITY)
        manifest_rows.append(
            {
                "file": f"{split}/{item.label}/{dst.name}",
                "split": split,
                "label": item.label,
                "group_id": item.pool_id,
                "group_size": rep_group_size.get(i, 1),
                "origin": item.origin,
                "origin_name": item.origin_name,
                "source_rel": item.source_rel,
                "label_source": item.label_source,
                "species_screen": item.species_screen,
                "width": item.width,
                "height": item.height,
                "sha256_source": item.sha256,
                "dhash": f"{item.dhash:016x}",
                "note": item.note,
            }
        )

    with (TARGET / "manifest.csv").open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(manifest_rows[0].keys()))
        writer.writeheader()
        writer.writerows(manifest_rows)

    counts: dict[str, dict[str, int]] = {}
    for split in SPLITS:
        counts[split] = {
            label: sum(1 for r in manifest_rows if r["split"] == split and r["label"] == label)
            for label in CLASS_ORDER
        }
    source_counts: dict[str, dict[str, int]] = {}
    for origin in sorted({it.origin for it in items}):
        source_counts[origin] = {
            label: sum(1 for r in manifest_rows if r["origin"] == origin and r["label"] == label)
            for label in CLASS_ORDER
        }
    label_source_counts: dict[str, int] = {}
    for row in manifest_rows:
        label_source_counts[row["label_source"]] = label_source_counts.get(row["label_source"], 0) + 1

    (TARGET / "labels.json").write_text(
        json.dumps({"labels": list(CLASS_ORDER), "input_size": INPUT_SIZE}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    stats = {
        "version": "gecko-state-v8",
        "date": "2026-12-18",
        "source": {"curation": "data/state-dataset-v8-curation.csv"},
        "split_protocol": "fixed_v7_valid_test_plus_new_test_hints",
        "fixed_split_from": "ml/datasets/gecko-state-v7/manifest.csv",
        "new_split_hints": NEW_SPLIT_HINTS,
        "split_conflicts": split_conflicts,
        "labels": list(CLASS_ORDER),
        "input_size": INPUT_SIZE,
        "grouping": ["sha256", "base_name", "bilibili_video_id", f"dhash<={DHASH_THRESHOLD}"],
        "dhash_threshold": DHASH_THRESHOLD,
        "split_seed": SEED,
        "curation_items": len(items),
        "skipped": skipped,
        "groups_before_dedup": len(groups),
        "dropped_label_conflict_groups": conflicts,
        "source_split_seed": SEED,
        "final_counts": counts,
        "total": sum(sum(v.values()) for v in counts.values()),
        "source_counts": source_counts,
        "label_source_counts": label_source_counts,
        "dedup_dropped_images": len(items) - len(reps),
        "dataset_hash": dataset_hash(TARGET),
    }
    (TARGET / "stats.json").write_text(
        json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    card = f"""# gecko-state-v8 数据集卡

- 版本：v8（2026-12-18，P48-B 续整理 4）
- 用途：干燥型地栖守宫（豹纹 / 肥尾）蜕皮状态二分类（`normal` / `shedding`）的训练与评估
- 输入尺寸：{INPUT_SIZE}×{INPUT_SIZE}
- 划分：**固定沿用 v7 的 valid / test 图片划分**，避免跨版本重划造成的泄漏；仅修正 test 中已确认标签错误（`v5-N001` normal→shedding）并剔除 1 张不清晰图（`col-S4-11`）；新增 3 张未用候选（`v8-T051`、`v8-T038`、`v8-T018`）进 test，其余新增候选进 train；valid 保持 v7 不变
- 样本量：train {counts['train']['normal']} normal / {counts['train']['shedding']} shedding；valid {counts['valid']['normal']} / {counts['valid']['shedding']}；test {counts['test']['normal']} / {counts['test']['shedding']}；合计 {stats['total']} 张
- 相对 v7 的改动：
  1. 修正 v7 test 标签错误：`v5-N001` 从 normal 纠正为 shedding；剔除 `col-S4-11`（无明显蜕皮证据）；
  2. 从未用采集池 Top80 人工复核新增 12 张：5 张蜕皮（`v8-T031`、`v8-T038`、`v8-T051`、`v8-T052`、`v8-T073`）+ 7 张正常（`v8-T018`、`v8-T019`、`v8-T036`、`v8-T037`、`v8-T061`、`v8-T062`、`v8-T080`）；
  3. 其中 `v8-T051`、`v8-T038`、`v8-T018` 作为新 test 候选（v7/v8 均未训练过），其余新增进 train；v7 的 valid/test 其余样本保持不变；
  4. 分组与防泄漏规则继承 v7：同 SHA-256、原始 base、Bilibili 视频 ID 或 dHash ≤ 8 归同组，同组不得跨 split；每组建代表，标签冲突组丢弃。
- 已知限制：
  - 数据仍主要来自网络（可见光），**没有真实饲养箱连续机位数据**；
  - test / valid 仍有少量网络图标签由人工在拼图上复核，存在残余误标风险；
  - 与旧版本（v4b/v5/v6）的跨版本对比不再有效，因为它们的训练集与 v7/v8 的 test 存在重叠；只使用本版本内 clean split 做模型比较；
  - `shedding` 标签为静态帧判断，不等于产品需要的「前后多帧时序确认」，也不包含蒙白阶段。
- 重建：`.venv\\Scripts\\python.exe ml\\build_state_dataset_v8.py`（读取 `data/state-dataset-v8-curation.csv`；不修改 v1–v7 与任何 L1 原始数据）。
"""
    (TARGET / "dataset_card.md").write_text(card, encoding="utf-8")

    readme = f"""# gecko-state-v8 数据目录说明

这是 P48 续整理后的豹纹 / 肥尾守宫蜕皮状态二分类数据集（`normal` / `shedding`），共 **{stats['total']} 张**。

## 划分策略

- **valid / test 固定沿用 v7 的图片划分**（另修正 test 标签与剔除 1 张不清晰图），避免每次重建重新随机划分导致跨版本泄漏；新增 3 张新候选进 test，其余进 train。
- 与旧版本模型的评估对比只能在**同一版本 clean split** 上比较：v4b / v5 / v6 曾训练过 v7/v8 test 部分图片，旧对比数字不可作为模型优劣依据。

## 目录结构

```text
gecko-state-v8/
├── train/
│   ├── normal/      {counts['train']['normal']} 张
│   └── shedding/    {counts['train']['shedding']} 张
├── valid/
│   ├── normal/      {counts['valid']['normal']} 张
│   └── shedding/    {counts['valid']['shedding']} 张
├── test/
│   ├── normal/      {counts['test']['normal']} 张
│   └── shedding/    {counts['test']['shedding']} 张
├── manifest.csv      {stats['total']} 张逐图来源 / 标签来源 / 分组 / 尺寸 / dHash
├── stats.json        数量、来源、分组与剔除统计、dataset_hash
├── labels.json       类别顺序与输入尺寸
├── dataset_card.md   数据集卡（口径、清洗步骤、已知限制）
└── README.md         本文件
```

## 使用

- 训练：`ml/train_state_classifier.py --dataset ml/datasets/gecko-state-v8 --name <name>`
- 重建：`.venv\\Scripts\\python.exe ml\\build_state_dataset_v8.py`
- 训练/评估不得使用 `test/` 调参；`valid/` 用于选 checkpoint。
"""
    (TARGET / "README.md").write_text(readme, encoding="utf-8")

    print(json.dumps(stats, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
