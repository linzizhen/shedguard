"""构建清理后的蜕皮状态数据集 `gecko-state-v7`（P48-B 续整理）。

输入：`data/state-dataset-v7-curation.csv`（v4 人工清单剔除误筛目标外 / 不清晰项并补充新复核候选）。
处理：按 SHA-256、原始 base、Bilibili 视频 ID 与 dHash ≤ 8 合并分组 → 丢弃标签冲突组 → 每组建代表
→ 按组分层重划 train/valid/test。
输出：`ml/datasets/gecko-state-v7/`（图片、`labels.json`、`stats.json`、`manifest.csv`、
`dataset_card.md`、`README.md`），不覆盖历史数据集，不修改任何 L1 原始数据。
"""

from __future__ import annotations

import csv
import hashlib
import json
import random
import re
import shutil
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CURATION = PROJECT_ROOT / "data" / "state-dataset-v7-curation.csv"
TARGET = PROJECT_ROOT / "ml" / "datasets" / "gecko-state-v7"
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

    reps: list[int] = [choose_representative(items, members) for members in groups]
    rep_group_size = {choose_representative(items, members): len(members) for members in groups}

    rng = random.Random(SEED)
    split_of: dict[int, str] = {}
    for label in CLASS_ORDER:
        ids = sorted(i for i in reps if items[i].label == label)
        rng.shuffle(ids)
        n = len(ids)
        if n >= 3:
            n_test = max(1, round(n * 0.15))
            n_valid = max(1, round(n * 0.15))
            n_train = n - n_test - n_valid
            if n_train < 1:
                n_train, n_valid, n_test = 1, 1, n - 2
        else:
            n_train, n_valid, n_test = n, 0, 0
        for idx, i in enumerate(ids):
            if idx < n_test:
                split_of[i] = "test"
            elif idx < n_test + n_valid:
                split_of[i] = "valid"
            else:
                split_of[i] = "train"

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
        "version": "gecko-state-v7",
        "date": "2026-12-18",
        "source": {"curation": "data/state-dataset-v7-curation.csv"},
        "labels": list(CLASS_ORDER),
        "input_size": INPUT_SIZE,
        "grouping": ["sha256", "base_name", "bilibili_video_id", f"dhash<={DHASH_THRESHOLD}"],
        "dhash_threshold": DHASH_THRESHOLD,
        "split_seed": SEED,
        "curation_items": len(items),
        "skipped": skipped,
        "groups_before_dedup": len(groups),
        "dropped_label_conflict_groups": conflicts,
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

    card = f"""# gecko-state-v7 数据集卡

- 版本：v7（2026-12-18，P48-B 续整理 3）
- 用途：干燥型地栖守宫（豹纹 / 肥尾）蜕皮状态二分类（`normal` / `shedding`）的训练与评估
- 输入尺寸：{INPUT_SIZE}×{INPUT_SIZE}
- 划分：按分组隔离的 train / valid / test（seed={SEED}；同 SHA-256、同原始 base、同 Bilibili 视频 ID 或 dHash Hamming ≤ {DHASH_THRESHOLD} 归为同组）
- 样本量：train {counts['train']['normal']} normal / {counts['train']['shedding']} shedding；valid {counts['valid']['normal']} / {counts['valid']['shedding']}；test {counts['test']['normal']} / {counts['test']['shedding']}；合计 {stats['total']} 张
- 来源：`ml/datasets/gecko-state-v2` 中目标物种人工复核子集 + `data/collected_crops` 中经目标物种筛选并人工复核的图片；完整来源见 `manifest.csv`
- 标签口径：`shedding` = 画面中可见正在翘起 / 脱落的白色或半透明旧皮 / 皮屑；`normal` = 未见蜕皮迹象、皮肤外观完整。**不包含** `gecko-abnormal` 疾病 / 外伤图与非目标物种（变色龙、鬣蜥、鬃狮蜥、其他蜥蜴 / 其他壁虎等）。
- 相对 v6 的改动：
  1. 人工复核 v6 中 `agent_visual_review_v5` 新样本：剔除 3 张非目标 / 不清晰图（`v5-N113` 为冠纹守宫类、`v5-N024`、`v5-N119`）；将 5 张可见翘皮 / 脱皮的图片从 normal 纠正为 shedding（`v5-N013`、`v5-N004`、`v5-N133`、`v5-N134`、`v5-N115`，`label_source=manual_correction_v7`）；
  2. 其余分组与防泄漏规则继承 v6：同 SHA-256 / 原始 base / Bilibili 视频 ID / dHash ≤ 8 归同组，同视频不得跨 split；丢弃跨标签冲突组 `{len(conflicts)}` 个；
  3. 按标签分层、分组隔离重新划分 train / valid / test。
- 已知限制：
  - 数据仍全部来自网络（可见光），**没有真实饲养箱连续机位数据**；
  - 目标物种与标签由人工在拼图上复核，仍有误筛 / 误标风险，`label_source` 已逐条记录；
  - `shedding` 标签为静态帧判断，不等于产品需要的「前后多帧时序确认」，也不包含蒙白阶段；
  - 真实使用前需要收集用户真实机位带真值标签的照片做外部验证。
- 重建：`.venv\\Scripts\\python.exe ml\\build_state_dataset_v7.py`（读取 `data/state-dataset-v7-curation.csv`；不修改 v1–v6 与任何 L1 原始数据）。
"""
    (TARGET / "dataset_card.md").write_text(card, encoding="utf-8")

    readme = f"""# gecko-state-v7 数据目录说明

这是 P48 续整理后的豹纹 / 肥尾守宫蜕皮状态二分类数据集（`normal` / `shedding`），共 **{stats['total']} 张**。

## 目录结构

```text
gecko-state-v7/
├── train/
│   ├── normal/      {counts['train']['normal']} 张（正常，未见蜕皮）
│   └── shedding/    {counts['train']['shedding']} 张（正在蜕皮）
├── valid/
│   ├── normal/      {counts['valid']['normal']} 张
│   └── shedding/    {counts['valid']['shedding']} 张
├── test/
│   ├── normal/      {counts['test']['normal']} 张
│   └── shedding/    {counts['test']['shedding']} 张
├── manifest.csv      {stats['total']} 张逐图来源 / 标签来源 / 分组 / 尺寸 / dHash（可追溯）
├── stats.json        数量、来源、分组与剔除统计、dataset_hash
├── labels.json       类别顺序与输入尺寸（服务端 / 训练读取）
├── dataset_card.md   数据集卡（口径、清洗步骤、已知限制）
└── README.md         本文件
```

## 使用

- 训练：`ml/train_state_classifier.py --dataset ml/datasets/gecko-state-v7 --name <name>`
- 重建：`.venv\\Scripts\\python.exe ml\\build_state_dataset_v7.py`（读取 `data/state-dataset-v7-curation.csv`）
- 训练/评估不得使用 `test/` 调参；`valid/` 用于选 checkpoint。
- 图像统一为 JPEG，输入尺寸 {INPUT_SIZE}×{INPUT_SIZE}（训练脚本自行缩放）。

## 边界

- 只含目标物种，不含 `gecko-abnormal` 疾病 / 外伤图、其他爬宠、蒙白图。
- 全部为可见光网络图（真实饲养箱数据仍为零）；完整口径与限制见 `dataset_card.md`。
- 历史数据集 `gecko-state`（v1，作废）、`gecko-state-v2`（旧部署训练集）、`gecko-state-v3`（实验）、`gecko-state-v4`、`gecko-state-v5`、`gecko-state-v6` 保留在上级目录，新训练请用 v7。
"""
    (TARGET / "README.md").write_text(readme, encoding="utf-8")

    print(json.dumps(stats, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
