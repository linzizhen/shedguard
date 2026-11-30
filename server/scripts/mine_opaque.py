"""从 iNaturalist（或本地目录）挖「疑似蒙白」候选图，供人工审阅。

只做三件事：取图 → 用现检测器裁出守宫 → 用现分类器与白度指标排序。
**不做任何训练、不写数据库、不上传。**

为什么需要它：公开数据集里不存在「蒙白」标注（见
docs/data-survey-opaque-2026-11-30.md），只能先用现模型把候选池缩小，
再靠人眼确认。这个脚本负责把几千张缩成几十张。

用法：

    # 1) 从 iNaturalist 拉豹纹守宫（默认 300 条观察，约 300 张图）
    .venv\\Scripts\\python.exe server\\scripts\\mine_opaque.py --limit 300

    # 2) 分析一个本地目录（例如手工下载的 Kaggle gecko-28000 子集）
    .venv\\Scripts\\python.exe server\\scripts\\mine_opaque.py --dir <目录>

输出（都在 data/opaque_review/ 下，已被 .gitignore 忽略）：

    inat/raw/            原始图（按观察号命名）
    candidates/          排好序的候选裁剪图（编号从 001 开始）
    sheets/              拼图，每张 20 格，带编号，方便快速翻
    review.csv           审阅表：编号 / 来源 / 许可 / 判定 / 概率 / 白度 / 清晰度
    review.md            怎么审阅的说明

许可提醒：iNaturalist 的图多为 CC-BY-NC，只能用于内部验证，不能进对外交付物。
脚本会把每张图的 license 写进 review.csv，后续筛商用数据时按它剔除。
"""

from __future__ import annotations

import argparse
import csv
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from shedguard_server.domain.detection import Detection
from shedguard_server.domain.quality import measure_quality
from shedguard_server.domain.shedding import crop_box, crop_frame
from shedguard_server.infra.classifier import OnnxStateClassifier
from shedguard_server.infra.detector import OnnxDetector
from shedguard_server.infra.imaging import decode_image

REPO = Path(__file__).resolve().parents[2]
OUT_ROOT = REPO / "data" / "opaque_review"
MODELS = REPO / "ml" / "models"
DETECTOR = MODELS / "gecko-det.onnx"
CLASSIFIER = MODELS / "gecko-state-v2.onnx"

INAT_API = "https://api.inaturalist.org/v1/observations"
UA = {"User-Agent": "shedguard-opaque-miner/0.1"}


def fetch_inat(limit: int) -> list[dict]:
    observations: list[dict] = []
    with httpx.Client(headers=UA, timeout=40) as client:
        page = 1
        while len(observations) < limit:
            resp = client.get(
                INAT_API,
                params={
                    "taxon_name": "Eublepharis macularius",
                    "photos": "true",
                    "per_page": 100,
                    "page": page,
                    "order_by": "observed_on",
                    "order": "desc",
                },
            )
            resp.raise_for_status()
            batch = resp.json().get("results", [])
            if not batch:
                break
            observations.extend(batch)
            page += 1
    return observations[:limit]


def download_photos(observations: list[dict], target: Path) -> list[dict]:
    target.mkdir(parents=True, exist_ok=True)
    jobs: list[tuple[dict, dict]] = []
    for obs in observations:
        photo = (obs.get("photos") or [None])[0]
        if not photo:
            continue
        jobs.append((obs, photo))

    def fetch(item: tuple[dict, dict]) -> dict | None:
        obs, photo = item
        url = str(photo.get("url", ""))
        if not url:
            return None
        medium = url.replace("/square.", "/medium.")
        name = f"{obs['id']}_{photo.get('id', 'x')}.jpg"
        path = target / name
        if not path.exists():
            try:
                with httpx.Client(headers=UA, timeout=40, follow_redirects=True) as client:
                    resp = client.get(medium)
                    resp.raise_for_status()
                    path.write_bytes(resp.content)
            except Exception:
                return None
        return {
            "path": path,
            "obs_id": obs.get("id"),
            "photo_id": photo.get("id"),
            "observer": (obs.get("user") or {}).get("login", ""),
            "license": photo.get("license_code") or obs.get("license_code") or "unknown",
            "observed_on": obs.get("observed_on") or "",
        }

    records: list[dict] = []
    with ThreadPoolExecutor(max_workers=8) as pool:
        for result in pool.map(fetch, jobs):
            if result:
                records.append(result)
    return records


def whiteness(frame) -> float:
    """「发白」的粗指标：亮度高且饱和度低的像素占比。蒙白是整体变白、褪色。"""
    rgb = frame.rgb.astype(np.float32) / 255.0
    maximum = rgb.max(axis=2)
    minimum = rgb.min(axis=2)
    saturation = np.where(maximum > 0, (maximum - minimum) / np.maximum(maximum, 1e-6), 0.0)
    luma = 0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]
    mask = (luma > 0.62) & (saturation < 0.22)
    return float(mask.mean())


def analyze(
    records: list[dict], detector: OnnxDetector, classifier: OnnxStateClassifier
) -> list[dict]:
    rows: list[dict] = []
    for record in records:
        payload = Path(record["path"]).read_bytes()
        try:
            frame = decode_image(payload)
        except Exception:
            continue
        detection: Detection | None = detector.detect(frame)
        if detection is None:
            continue
        # 只留「有把握 + 主体够大」的图：小目标与低置信度框裁出来都是背景，人工看不动。
        if detection.confidence < 0.5:
            continue
        area_ratio = detection.area / float(frame.width * frame.height)
        if area_ratio < 0.06:
            continue
        box = crop_box(detection.box, width=frame.width, height=frame.height, padding=0.08)
        crop = crop_frame(frame, box)
        try:
            metrics = measure_quality(crop, measure_size=224)
        except Exception:
            metrics = None
        prediction = classifier.classify(crop)
        row = {
            **record,
            "state": prediction.state.value,
            "p_shedding": round(float(prediction.probabilities.get("shedding", 0.0)), 4),
            "confidence": round(float(prediction.confidence), 4),
            "whiteness": round(whiteness(crop), 4),
            "sharpness": round(metrics.sharpness, 1) if metrics else -1.0,
            "det_conf": round(float(detection.confidence), 3),
            "area_ratio": round(area_ratio, 3),
            "crop": crop,
        }
        rows.append(row)
    return rows


def rank(rows: list[dict]) -> list[dict]:
    """候选排序：白度高优先；白度相近时，模型「拿不准是 shedding」的排前面。"""

    def key(row: dict) -> tuple[float, float]:
        uncertainty = 1.0 - abs(row["p_shedding"] - 0.5) * 2.0
        return (row["whiteness"], uncertainty)

    return sorted(rows, key=key, reverse=True)


def save_candidates(rows: list[dict], top: int) -> list[dict]:
    target = OUT_ROOT / "candidates"
    target.mkdir(parents=True, exist_ok=True)
    saved: list[dict] = []
    for index, row in enumerate(rows[:top], start=1):
        crop = row["crop"]
        image = Image.fromarray(crop.rgb)
        name = f"{index:03d}_{row['obs_id']}.jpg"
        image.save(target / name, quality=92)
        saved.append({**row, "index": index, "candidate": name})
    return saved


def build_sheets(rows: list[dict], per_sheet: int = 20, cell: int = 240) -> list[Path]:
    target = OUT_ROOT / "sheets"
    target.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    columns, rows_per_sheet = 4, 5
    for start in range(0, len(rows), per_sheet):
        chunk = rows[start : start + per_sheet]
        sheet = Image.new("RGB", (columns * cell, rows_per_sheet * cell), "white")
        draw = ImageDraw.Draw(sheet)
        for position, row in enumerate(chunk):
            image = Image.open(OUT_ROOT / "candidates" / row["candidate"]).convert("RGB")
            image.thumbnail((cell - 8, cell - 24))
            x = (position % columns) * cell
            y = (position // columns) * cell
            sheet.paste(image, (x + 4, y + 20))
            draw.text((x + 6, y + 4), f"#{row['index']:03d}", fill="black")
        path = target / f"sheet_{start // per_sheet + 1:02d}.jpg"
        sheet.save(path, quality=88)
        paths.append(path)
    return paths


def write_review(rows: list[dict], sheets: list[Path]) -> None:
    csv_path = OUT_ROOT / "review.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            [
                "编号",
                "文件",
                "观察",
                "观察者",
                "许可",
                "拍摄日期",
                "模型判定",
                "p_shedding",
                "白度",
                "清晰度",
                "检测把握",
                "主体占比",
                "keep",
            ]
        )
        for row in rows:
            writer.writerow(
                [
                    row["index"],
                    row["candidate"],
                    row["obs_id"],
                    row["observer"],
                    row["license"],
                    row["observed_on"],
                    row["state"],
                    row["p_shedding"],
                    row["whiteness"],
                    row["sharpness"],
                    row["det_conf"],
                    row["area_ratio"],
                    "",
                ]
            )

    review = OUT_ROOT / "review.md"
    lines = [
        "# 蒙白候选人工审阅",
        "",
        f"共 {len(rows)} 张候选，拼图 {len(sheets)} 张（`sheets/`，每张 20 格，左上角是编号）。",
        "",
        "## 怎么审",
        "",
        "1. 打开 `sheets/sheet_01.jpg` 起逐张翻，编号对应 `candidates/` 下的文件。",
        "2. 对每张判断：**是不是蒙白**（整体发白/发灰、图案对比度下降，但皮还完整贴在身上）。",
        "3. 在 `review.csv` 的 `keep` 列写：",
        "   - `y` = 确认蒙白",
        "   - `n` = 不是（正常体色 / 已经在掉皮 / 白化基因 / 看不清）",
        "   - `?` = 拿不准，想再看原图（原图在 `inat/raw/`）",
        "4. 只填 `y`，其余留空也行——留空的会被当成「未审」。",
        "",
        "## 提醒",
        "",
        "- iNaturalist 的图多为 CC-BY-NC，**只能内部验证**，不能进对外交付物。",
        "- 白化 / 暴雪基因的个体天生偏白，不等于蒙白；这类请标 `n` 并在备注里写原因。",
        "- 判断标准是「皮还完整、只是发白」，不是「皮已经翘起来」。",
    ]
    review.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="挖疑似蒙白候选")
    parser.add_argument("--limit", type=int, default=300, help="iNaturalist 观察条数")
    parser.add_argument("--dir", default="", help="改为分析本地图片目录")
    parser.add_argument("--top", type=int, default=120, help="保留多少张候选")
    args = parser.parse_args(argv)

    if not DETECTOR.exists() or not CLASSIFIER.exists():
        print(f"模型缺失：{DETECTOR} / {CLASSIFIER}", file=sys.stderr)
        return 2

    detector = OnnxDetector.from_path(DETECTOR)
    classifier = OnnxStateClassifier.from_path(CLASSIFIER)

    if args.dir:
        directory = Path(args.dir)
        photos = sorted(directory.rglob("*.jpg")) + sorted(directory.rglob("*.jpeg"))
        records = [
            {
                "path": path,
                "obs_id": path.stem,
                "photo_id": "",
                "observer": "local",
                "license": "local",
                "observed_on": "",
            }
            for path in photos
        ]
        print(f"本地目录：{directory}，{len(records)} 张")
    else:
        print(f"拉取 iNaturalist 观察（上限 {args.limit} 条）…")
        observations = fetch_inat(args.limit)
        print(f"拿到 {len(observations)} 条观察，开始下载…")
        records = download_photos(observations, OUT_ROOT / "inat" / "raw")
        print(f"下载成功 {len(records)} 张")

    if not records:
        print("没有可分析的图片", file=sys.stderr)
        return 1

    analyzed = analyze(records, detector, classifier)
    print(f"检出守宫 {len(analyzed)} / {len(records)} 张")
    ranked = rank(analyzed)
    saved = save_candidates(ranked, args.top)
    sheets = build_sheets(saved)
    write_review(saved, sheets)

    print(f"\n候选 {len(saved)} 张 -> {OUT_ROOT / 'candidates'}")
    print(f"拼图 {len(sheets)} 张 -> {OUT_ROOT / 'sheets'}")
    print(f"审阅表 -> {OUT_ROOT / 'review.csv'}")
    print(f"说明 -> {OUT_ROOT / 'review.md'}")
    if saved:
        whiteness_values = [row["whiteness"] for row in saved]
        print(
            f"候选白度：中位 {np.median(whiteness_values):.3f}，"
            f"最高 {max(whiteness_values):.3f}，最低 {min(whiteness_values):.3f}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
