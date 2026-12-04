"""把 120 张蒙白候选压成 30 张人工审阅包（A 路）。

只做四件事：按固定规则选 30 张 → 拷进包目录 → 拼一张 6x5 对照图 → 生成判读表。
**不做任何重新打分、不改 review.csv、不删已有文件。**

为什么需要它：人工审 120 张代价太高，而全交给模型又会把「拿不准」的样本藏起来。
这个脚本把 30 张按「最值得看」的理由挑出来，再交给人在一页拼图里判。

v1 选择规则（默认模式，输出 pack30/，全部按 review.csv 的数值排序，不随机）：

1. **白度前 15**：按 `白度` 降序，取前 15 张。
2. **不确定带 15**：在 `p_shedding` ∈ [0.3, 0.7] 且未入选的候选里，按
   `|p_shedding - 0.5|` 升序（越接近 0.5 越先）取 15 张；同分按白度降序、编号升序。
3. **同一位观察者最多 2 张**，超出的顺延到下一位（保证观察者多样）。

v2 选择规则（`--v2`，输出 pack30_v2/）：

1. **白度改成框内相对框外**：在原图上重新检测守宫框，框内算 white_fraction
   （CIELAB `L* > 0.62` 且饱和度 `< 0.22` 的像素占比），框外环带（框扩到 1.5 倍、
   裁到画面内、扣掉框内）算同一指标，主排序用 `delta = inside - outside`；
   白度只作次级参考。这样白底、白毛巾不会再赢。
2. **收紧门槛**：检测把握 ≥ 0.65、主体占比 ≥ 0.12、清晰度 ≥ 80。
3. **同一位观察者最多 2 张 + 同一观察者同一天最多 1 张**（去掉 #061/#062 这类连拍）。
4. 人工目视剔除（`V2_VISUAL_REJECTS`：空镜、字幕截图、主体看不清）后按 delta 顺延取 30 张。

输出（默认都在 data/opaque_review/pack30/ 与 pack30_v2/，均已被 .gitignore 忽略）：

    <文件>             30 张图，文件名沿用 candidates/ 里的「编号_观察号.jpg」
    sheet.jpg          6x5 拼图，每格 320px，左上角写 #编号
    selected.csv       v1 入选清单；v2 为 selected_v2.csv（多 inside/outside/delta 三列）
    verdicts.csv       判读表：编号 / 文件 / keep(y/n/?) / 备注（已存在则不覆盖）
    rubric.md          判读卡，由人写，脚本不碰

用法：

    .venv\\Scripts\\python.exe server\\scripts\\opaque_pack.py
    .venv\\Scripts\\python.exe server\\scripts\\opaque_pack.py --cell 360
    .venv\\Scripts\\python.exe server\\scripts\\opaque_pack.py --reset-verdicts
    .venv\\Scripts\\python.exe server\\scripts\\opaque_pack.py --v2

许可提醒：候选图多为 iNaturalist CC-BY-NC，只能内部验证，不能进对外交付物。
"""

from __future__ import annotations

import argparse
import csv
import re
import shutil
import sys
import time
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFont

REPO = Path(__file__).resolve().parents[2]
DATA = REPO / "data" / "opaque_review"
DEFAULT_REVIEW = DATA / "review.csv"
DEFAULT_PACK = DATA / "pack30"
DEFAULT_PACK_V2 = DATA / "pack30_v2"
DEFAULT_RAW = DATA / "inat" / "raw"
DETECTOR_MODEL = REPO / "ml" / "models" / "gecko-det.onnx"

#: 白度判定：CIELAB L*（归一化到 0-1）与 HSV 饱和度阈值，沿用 mine_opaque 的口径。
WHITE_LSTAR = 0.62
WHITE_SATURATION = 0.22

SHEET_COLUMNS = 6
SHEET_ROWS = 5
CELL = 320
LABEL_HEIGHT = 30
REASON_A = "A 白度前 15"
REASON_B = "B 不确定带 0.3-0.7"

#: v2 人工目视剔除：编号 -> 原因。这些图在框内/框外指标上可能不差，但人眼看不清主体。
#: 剔除后由 delta 排序顺延补位，所以规则仍然是可复现的（每条都真的看过图）。
V2_VISUAL_REJECTS: dict[int, str] = {
    3: "清晰度 7.6，糊到无法判读",
    9: "带字幕的视频截图，画面里没有守宫",
    24: "守宫蜷在塑料盒里，被盒沿和反光遮住大半",
    47: "饲养箱边缘空镜，看不到守宫本体",
    61: "只露出尾部，身体藏在软木树皮下",
    62: "与 #061 同一观察者同一天连拍，画面重复",
    83: "只有头从躲避口探出来，身体看不见",
    102: "隔玻璃拍摄，守宫只占画面一小块，反光压暗细节",
    104: "只露出头部，身体藏在躲避洞里",
    111: "只露出头部，身体挡在石头后面",
}

SERVER_SRC = REPO / "server" / "src"
if str(SERVER_SRC) not in sys.path:
    sys.path.insert(0, str(SERVER_SRC))


@dataclass(frozen=True)
class Candidate:
    """review.csv 的一行，只保留选样需要的字段。"""

    index: int
    file: str
    observation: str
    observer: str
    license: str
    observed_on: str
    state: str
    p_shedding: float
    whiteness: float
    sharpness: float
    det_conf: float
    area_ratio: float


def load_candidates(path: Path) -> list[Candidate]:
    if not path.exists():
        raise FileNotFoundError(f"找不到 review.csv：{path}")
    rows: list[Candidate] = []
    with path.open("r", newline="", encoding="utf-8-sig") as handle:
        for row in csv.DictReader(handle):
            rows.append(
                Candidate(
                    index=int(row["编号"]),
                    file=row["文件"].strip(),
                    observation=row["观察"].strip(),
                    observer=row["观察者"].strip(),
                    license=row["许可"].strip(),
                    observed_on=row["拍摄日期"].strip(),
                    state=row["模型判定"].strip(),
                    p_shedding=float(row["p_shedding"]),
                    whiteness=float(row["白度"]),
                    sharpness=float(row["清晰度"]),
                    det_conf=float(row["检测把握"]),
                    area_ratio=float(row["主体占比"]),
                )
            )
    if not rows:
        raise ValueError(f"{path} 里没有数据行")
    return rows


def select(
    rows: list[Candidate],
    count_a: int = 15,
    count_b: int = 15,
    band: tuple[float, float] = (0.3, 0.7),
    per_observer: int = 2,
) -> list[tuple[Candidate, str]]:
    """按白度前 N + 不确定带 N 挑选，同观察者限次。返回 [(候选, 入选理由)]，按编号升序。"""

    chosen: dict[int, tuple[Candidate, str]] = {}
    observer_count: Counter[str] = Counter()

    def take(pool: list[Candidate], count: int, reason: str) -> None:
        taken = 0
        for candidate in pool:
            if taken >= count:
                break
            if candidate.index in chosen:
                continue
            if observer_count[candidate.observer] >= per_observer:
                continue
            chosen[candidate.index] = (candidate, reason)
            observer_count[candidate.observer] += 1
            taken += 1
        if taken < count:
            raise RuntimeError(f"可用候选不足：{reason} 只凑到 {taken}/{count} 张")

    by_whiteness = sorted(rows, key=lambda c: (-c.whiteness, c.index))
    take(by_whiteness, count_a, REASON_A)

    low, high = band
    uncertain = sorted(
        (c for c in rows if c.index not in chosen and low <= c.p_shedding <= high),
        key=lambda c: (abs(c.p_shedding - 0.5), -c.whiteness, c.index),
    )
    take(uncertain, count_b, REASON_B)
    return sorted(chosen.values(), key=lambda item: item[0].index)


def background_bucket(path: Path) -> str:
    """用裁剪图四边 6% 环带的中位亮度（0-1）粗分底色：暗 / 中 / 亮。"""

    with Image.open(path) as image:
        gray = np.asarray(image.convert("L"), dtype=np.float32) / 255.0
    height, width = gray.shape
    edge = max(1, int(min(height, width) * 0.06))
    ring = np.concatenate(
        [
            gray[:edge].ravel(),
            gray[-edge:].ravel(),
            gray[:, :edge].ravel(),
            gray[:, -edge:].ravel(),
        ]
    )
    median = float(np.median(ring))
    if median < 0.45:
        return "暗"
    if median < 0.60:
        return "中"
    return "亮"


def copy_images(
    selected: list[tuple[Candidate, str]], source: Path, target: Path
) -> tuple[int, int]:
    """把入选图拷进包目录。已存在的不覆盖、不删除。返回 (新拷贝, 已存在)。"""

    target.mkdir(parents=True, exist_ok=True)
    copied = skipped = 0
    for candidate, _ in selected:
        src = source / candidate.file
        if not src.exists():
            raise FileNotFoundError(f"候选图缺失：{src}")
        dst = target / candidate.file
        if dst.exists():
            skipped += 1
            continue
        shutil.copy2(src, dst)
        copied += 1
    return copied, skipped


def write_selected(selected: list[tuple[Candidate, str]], path: Path) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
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
                "入选理由",
            ]
        )
        for candidate, reason in selected:
            writer.writerow(
                [
                    candidate.index,
                    candidate.file,
                    candidate.observation,
                    candidate.observer,
                    candidate.license,
                    candidate.observed_on,
                    candidate.state,
                    candidate.p_shedding,
                    candidate.whiteness,
                    candidate.sharpness,
                    candidate.det_conf,
                    candidate.area_ratio,
                    reason,
                ]
            )


def write_verdicts(selected: list[tuple[Candidate, str]], path: Path, reset: bool) -> bool:
    """生成判读表。名单没变且未要求重置时不覆盖，避免抹掉用户已填的 keep。"""

    numbers = [candidate.index for candidate, _ in selected]
    if path.exists() and not reset:
        try:
            with path.open("r", newline="", encoding="utf-8") as handle:
                existing = [int(row["编号"]) for row in csv.DictReader(handle)]
        except (KeyError, ValueError, UnicodeDecodeError):
            existing = []
        if existing == numbers:
            return False
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["编号", "文件", "keep(y/n/?)", "备注"])
        for candidate, _ in selected:
            writer.writerow([candidate.index, candidate.file, "", ""])
    return True


def prune_stale(out: Path, selected: list[tuple[Candidate, str]]) -> list[str]:
    """删掉本脚本以前拷进来、但这次没入选的图（只认「3 位编号_*.jpg」，不碰其它文件）。"""

    wanted = {candidate.file for candidate, _ in selected}
    removed: list[str] = []
    if not out.exists():
        return removed
    for path in sorted(out.glob("*.jpg")):
        if path.name == "sheet.jpg" or path.name in wanted:
            continue
        if re.fullmatch(r"\d{3}_.+\.jpg", path.name):
            path.unlink()
            removed.append(path.name)
    return removed


def load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for name in ("arialbd.ttf", "arial.ttf", "segoeui.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size=size)


def build_sheet(
    selected: list[tuple[Candidate, str]],
    source: Path,
    path: Path,
    columns: int = SHEET_COLUMNS,
    rows: int = SHEET_ROWS,
    cell: int = CELL,
) -> None:
    """拼图：每格 cell 像素，左上角 #编号，图按比例缩放进格子里。"""

    sheet = Image.new("RGB", (columns * cell, rows * cell), "white")
    draw = ImageDraw.Draw(sheet)
    font = load_font(22)
    content_height = cell - LABEL_HEIGHT

    for position, (candidate, _) in enumerate(selected):
        column = position % columns
        row = position // columns
        x = column * cell
        y = row * cell
        draw.rectangle((x, y, x + cell - 1, y + cell - 1), outline=(205, 205, 205))
        draw.text((x + 8, y + 4), f"#{candidate.index:03d}", fill=(0, 0, 0), font=font)
        with Image.open(source / candidate.file) as image:
            thumb = image.convert("RGB")
            thumb.thumbnail((cell - 12, content_height - 12))
        sheet.paste(
            thumb,
            (
                x + (cell - thumb.width) // 2,
                y + LABEL_HEIGHT + (content_height - thumb.height) // 2,
            ),
        )

    sheet.save(path, quality=88)


@dataclass(frozen=True)
class V2Sample:
    """v2 指标：框内白占比 / 框外环带白占比 / 差值。"""

    candidate: Candidate
    inside: float
    outside: float
    delta: float
    background_luma: float


def white_mask(rgb: np.ndarray) -> np.ndarray:
    """返回「发白」像素：CIELAB L* > 0.62 且饱和度 < 0.22。rgb 形状 (h, w, 3)、uint8。"""

    array = rgb.astype(np.float32) / 255.0
    linear = np.where(array <= 0.04045, array / 12.92, ((array + 0.055) / 1.055) ** 2.4)
    luminance = 0.2126729 * linear[..., 0] + 0.7151522 * linear[..., 1] + 0.0721750 * linear[..., 2]
    f = np.where(
        luminance > 0.008856,
        np.cbrt(luminance),
        7.787 * luminance + 16.0 / 116.0,
    )
    lstar = (116.0 * f - 16.0) / 100.0
    maximum = array.max(axis=2)
    minimum = array.min(axis=2)
    saturation = np.where(maximum > 0, (maximum - minimum) / np.maximum(maximum, 1e-6), 0.0)
    return (lstar > WHITE_LSTAR) & (saturation < WHITE_SATURATION)


def measure_box(
    rgb: np.ndarray, box: tuple[int, int, int, int], ring_scale: float
) -> tuple[float, float | None, float | None]:
    """算框内白占比与框外环带白占比；环带为空时返回 None。

    环带 = 框按 ``ring_scale`` 倍向外扩（1.5 倍 = 每边多 25%），裁到画面内，再扣掉框内。
    """

    height, width = rgb.shape[:2]
    x1, y1, x2, y2 = box
    x1 = max(0, min(x1, width - 1))
    y1 = max(0, min(y1, height - 1))
    x2 = max(x1 + 1, min(x2, width))
    y2 = max(y1 + 1, min(y2, height))

    inside = float(white_mask(rgb[y1:y2, x1:x2]).mean())
    pad_x = round((x2 - x1) * (ring_scale - 1.0) / 2.0)
    pad_y = round((y2 - y1) * (ring_scale - 1.0) / 2.0)
    rx1, ry1 = max(0, x1 - pad_x), max(0, y1 - pad_y)
    rx2, ry2 = min(width, x2 + pad_x), min(height, y2 + pad_y)
    ring_rgb = rgb[ry1:ry2, rx1:rx2]
    if ring_rgb.size == 0:
        return inside, None, None

    ring_white = white_mask(ring_rgb)
    ring_valid = np.ones(ring_white.shape, dtype=bool)
    ring_valid[max(0, y1 - ry1) : max(0, y2 - ry1), max(0, x1 - rx1) : max(0, x2 - rx1)] = False
    if not ring_valid.any():
        return inside, None, None

    outside = float(ring_white[ring_valid].mean())
    luma = ring_rgb.mean(axis=2)[ring_valid] / 255.0
    return inside, outside, float(np.median(luma))


def find_raw(directory: Path, observation: str) -> Path | None:
    matches = sorted(directory.glob(f"{observation}_*.jpg"))
    return matches[0] if matches else None


def load_detector(model_path: Path) -> Any:
    from shedguard_server.infra.detector import OnnxDetector

    if not model_path.is_file():
        raise FileNotFoundError(f"检测模型缺失：{model_path}")
    return OnnxDetector.from_path(model_path)


def decode_frame(path: Path) -> Any:
    from shedguard_server.infra.imaging import decode_image

    return decode_image(path.read_bytes())


def select_v2(
    samples: list[V2Sample],
    *,
    count: int,
    per_observer: int,
    per_day: int,
    rejects: dict[int, str],
) -> list[tuple[V2Sample, str]]:
    """按 delta 降序取 count 张；跳过人工剔除、同观察者超额、同观察者同日重复。"""

    ranked = sorted(
        (s for s in samples if s.candidate.index not in rejects),
        key=lambda s: (-s.delta, -s.candidate.whiteness, s.candidate.index),
    )
    picked: list[tuple[V2Sample, str]] = []
    observer_count: Counter[str] = Counter()
    observer_days: Counter[tuple[str, str]] = Counter()
    for sample in ranked:
        if len(picked) >= count:
            break
        candidate = sample.candidate
        if observer_count[candidate.observer] >= per_observer:
            continue
        day_key = (candidate.observer, candidate.observed_on)
        if observer_days[day_key] >= per_day:
            continue
        rank = len(picked) + 1
        picked.append((sample, f"delta 排序第 {rank} 名（{sample.delta:+.3f}）"))
        observer_count[candidate.observer] += 1
        observer_days[day_key] += 1
    return sorted(picked, key=lambda item: item[0].candidate.index)


def write_selected_v2(picked: list[tuple[V2Sample, str]], path: Path) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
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
                "inside",
                "outside",
                "delta",
                "背景亮度",
                "入选理由",
            ]
        )
        for sample, reason in picked:
            candidate = sample.candidate
            writer.writerow(
                [
                    candidate.index,
                    candidate.file,
                    candidate.observation,
                    candidate.observer,
                    candidate.license,
                    candidate.observed_on,
                    candidate.state,
                    candidate.p_shedding,
                    candidate.whiteness,
                    candidate.sharpness,
                    candidate.det_conf,
                    candidate.area_ratio,
                    round(sample.inside, 4),
                    round(sample.outside, 4),
                    round(sample.delta, 4),
                    round(sample.background_luma, 4),
                    reason,
                ]
            )


def run_v2(args: argparse.Namespace) -> int:
    started = time.perf_counter()
    out = args.out or DEFAULT_PACK_V2
    rows = load_candidates(args.review)
    detector = load_detector(args.det_model)

    samples: list[V2Sample] = []
    metric_skipped: list[tuple[int, str]] = []
    for candidate in rows:
        raw = find_raw(args.raw, candidate.observation)
        if raw is None:
            metric_skipped.append((candidate.index, "缺原图"))
            continue
        frame = decode_frame(raw)
        detection = detector.detect(frame)
        if detection is None:
            metric_skipped.append((candidate.index, "原图未检出守宫"))
            continue
        inside, outside, luma = measure_box(frame.rgb, detection.box, args.ring_scale)
        if outside is None or luma is None:
            metric_skipped.append((candidate.index, "检测框贴满画面，框外环带为空"))
            continue
        samples.append(V2Sample(candidate, inside, outside, inside - outside, luma))

    gated = [
        sample
        for sample in samples
        if sample.candidate.det_conf >= args.min_det
        and sample.candidate.area_ratio >= args.min_area
        and sample.candidate.sharpness >= args.min_sharp
    ]
    gated_ids = {sample.candidate.index for sample in gated}
    gate_dropped = [sample for sample in samples if sample.candidate.index not in gated_ids]

    picked = select_v2(
        gated,
        count=SHEET_COLUMNS * SHEET_ROWS,
        per_observer=2,
        per_day=1,
        rejects=V2_VISUAL_REJECTS,
    )
    if len(picked) < SHEET_COLUMNS * SHEET_ROWS:
        print(f"合格候选不足：只凑到 {len(picked)} 张", file=sys.stderr)
        return 1

    pairs = [(sample.candidate, reason) for sample, reason in picked]
    copied, skipped = copy_images(pairs, args.candidates, out)
    removed = prune_stale(out, pairs)
    write_selected_v2(picked, out / "selected_v2.csv")
    verdicts_written = write_verdicts(pairs, out / "verdicts_v2.csv", args.reset_verdicts)
    build_sheet(pairs, out, out / "sheet.jpg", cell=args.cell)

    deltas = np.array([sample.delta for sample, _ in picked], dtype=np.float64)
    bright = [sample for sample, _ in picked if sample.background_luma >= 0.6]
    numbers = " ".join(f"{sample.candidate.index:03d}" for sample, _ in picked)
    elapsed = time.perf_counter() - started

    print(f"候选 {len(rows)} 张，算出指标 {len(samples)} 张（跳过 {len(metric_skipped)}）")
    print(f"门槛后 {len(gated)} 张；目视剔除 {len(V2_VISUAL_REJECTS)} 张 -> 选出 {len(picked)} 张")
    print(f"编号：{numbers}")
    print(f"图片：新拷贝 {copied}，已存在 {skipped} -> {out}")
    if removed:
        print(f"清理上次留下但本次未入选的旧图 {len(removed)} 张：{' '.join(removed)}")
    print(f"拼图：{out / 'sheet.jpg'}（6x5，格 {args.cell}px）")
    print(f"清单：{out / 'selected_v2.csv'}")
    verdicts_state = "新建，keep 待填" if verdicts_written else "已存在，未覆盖"
    print(f"判读表：{out / 'verdicts_v2.csv'}（{verdicts_state}）")
    print(
        "delta 分布："
        f"中位 {float(np.median(deltas)):.3f}，"
        f"最大 {float(deltas.max()):.3f}，"
        f"最小 {float(deltas.min()):.3f}"
    )
    bright_text = " ".join(f"{s.candidate.index:03d}" for s in bright)
    print(f"亮背景（框外中位亮度 ≥ 0.6）仍入选 {len(bright)} 张：{bright_text or '无'}")
    if gate_dropped:
        dropped_text = " ".join(
            f"{s.candidate.index:03d}({s.candidate.det_conf:.2f}/{s.candidate.area_ratio:.2f}/{s.candidate.sharpness:.0f})"
            for s in gate_dropped
        )
        print(f"门槛剔除示例（编号/检测把握/主体占比/清晰度）：{dropped_text}")
    if metric_skipped:
        print(f"指标跳过：{metric_skipped}")
    print(f"耗时 {elapsed:.2f}s")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="生成 30 张蒙白审阅包")
    parser.add_argument("--review", type=Path, default=DEFAULT_REVIEW, help="review.csv 路径")
    parser.add_argument("--candidates", type=Path, default=DATA / "candidates", help="候选图目录")
    parser.add_argument(
        "--out", type=Path, default=None, help="输出包目录（默认 pack30 / pack30_v2）"
    )
    parser.add_argument("--count-a", type=int, default=15, help="白度前 N 张")
    parser.add_argument("--count-b", type=int, default=15, help="不确定带 N 张")
    parser.add_argument("--band-low", type=float, default=0.3, help="不确定带下界")
    parser.add_argument("--band-high", type=float, default=0.7, help="不确定带上界")
    parser.add_argument("--cell", type=int, default=CELL, help="拼图格子边长（像素）")
    parser.add_argument("--reset-verdicts", action="store_true", help="覆盖已存在的判读表")
    parser.add_argument("--v2", action="store_true", help="v2：框内相对框外白度 + 收紧门槛")
    parser.add_argument("--raw", type=Path, default=DEFAULT_RAW, help="原图目录（v2 用）")
    parser.add_argument("--det-model", type=Path, default=DETECTOR_MODEL, help="检测模型（v2 用）")
    parser.add_argument("--ring-scale", type=float, default=1.5, help="框外环带扩张倍数（v2 用）")
    parser.add_argument("--min-det", type=float, default=0.65, help="检测把握下限（v2 用）")
    parser.add_argument("--min-area", type=float, default=0.12, help="主体占比下限（v2 用）")
    parser.add_argument("--min-sharp", type=float, default=80.0, help="清晰度下限（v2 用）")
    args = parser.parse_args(argv)

    if args.cell < 300:
        print(f"--cell 至少 300，收到 {args.cell}", file=sys.stderr)
        return 2
    if args.v2:
        return run_v2(args)
    if args.count_a + args.count_b != SHEET_COLUMNS * SHEET_ROWS:
        print("本次拼图固定 6x5，count-a + count-b 必须等于 30", file=sys.stderr)
        return 2

    started = time.perf_counter()
    rows = load_candidates(args.review)
    selected = select(
        rows,
        count_a=args.count_a,
        count_b=args.count_b,
        band=(args.band_low, args.band_high),
    )
    out = args.out or DEFAULT_PACK
    copied, skipped = copy_images(selected, args.candidates, out)
    write_selected(selected, out / "selected.csv")
    verdicts_written = write_verdicts(selected, out / "verdicts.csv", args.reset_verdicts)
    build_sheet(selected, out, out / "sheet.jpg", cell=args.cell)

    buckets = Counter(background_bucket(out / candidate.file) for candidate, _ in selected)
    observers = {candidate.observer for candidate, _ in selected}
    reasons = Counter(reason for _, reason in selected)
    elapsed = time.perf_counter() - started

    numbers = " ".join(f"{candidate.index:03d}" for candidate, _ in selected)
    print(
        f"候选 {len(rows)} 张 -> 选出 {len(selected)} 张"
        f"（{reasons[REASON_A]} / {reasons[REASON_B]}）"
    )
    print(f"编号：{numbers}")
    print(f"图片：新拷贝 {copied}，已存在 {skipped} -> {out}")
    print(f"拼图：{out / 'sheet.jpg'}（{SHEET_COLUMNS}x{SHEET_ROWS}，格 {args.cell}px）")
    print(f"清单：{out / 'selected.csv'}")
    verdicts_state = "新建，keep 待填" if verdicts_written else "已存在，未覆盖"
    print(f"判读表：{out / 'verdicts.csv'}（{verdicts_state}）")
    bucket_text = " / ".join(f"{key} {value}" for key, value in sorted(buckets.items()))
    print(f"多样性：观察者 {len(observers)} 位，底色分布 {bucket_text}")
    print(f"耗时 {elapsed:.2f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
