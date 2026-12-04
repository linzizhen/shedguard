"""相对自身基线的时序变化检测（C 路验证脚本）。

不看单张「这张是不是蒙白」，只看「同一只守宫相对自己前几天的基线变白了多少」。
做法与线上 `domain/judgement.py` 一致：按天取指标中位数 → 前 N 天做中位数 + MAD
稳健基线 → 逐项算稳健 Z 分数 → 连续 2 天有 ≥2 项命中「变白 / 褪色」方向才告警。

和线上判定的区别只有一处：指标集换成 4 项体表白度信号，并额外算「白像素占比」，
其余（裁剪、曝光归一化、稳健 Z、连续性）都直接复用现成实现，避免两份公式漂移。

用法：

    # 1) 每日目录：文件名形如 YYYY-MM-DD_*.jpg，同一天多张取指标中位数
    .venv\\Scripts\\python.exe server\\scripts\\shed_trend.py ^
        --input .tmp\\shed_trend\\synthetic ^
        --out data\\opaque_review\\trend\\synthetic

    # 2) 同一场次视频抽帧：按帧序当「天」（时间戳只用于追溯，不代表真实日期）
    .venv\\Scripts\\python.exe server\\scripts\\shed_trend.py ^
        --input data\\collected\\bilibili --prefix BV1Cf4y1S7wW --mode frames ^
        --start-date 2026-11-01 ^
        --out data\\opaque_review\\trend\\real_bv1cf4y1s7wW

输出（都在 --out 目录）：

    trend.csv       长表：date, metric, value, z, status, hits, ...
    days.csv        宽表：每天一行，含 4 项指标、状态与命中项
    trend.png       4 个子图的折线图（基线中位数 ± 2·MAD 阴影，告警日红线）
    frames_map.csv  仅帧模式：虚拟日期 → 源文件 / 帧号 / 秒数

硬边界：只读输入图片；不写数据库；不改线上判定逻辑；产物只写 --out 指定目录。
"""

from __future__ import annotations

import argparse
import csv
import math
import re
import sys
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Final

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from shedguard_server.domain.detection import Detection
from shedguard_server.domain.imaging import ImageFrame
from shedguard_server.domain.judgement import median, robust_scale, robust_z
from shedguard_server.domain.metrics import (
    BOX_INSET_RATIO,
    _lab_lightness,
    _linear_to_srgb,
    _srgb_to_linear,
    compute_metrics,
    lstar_to_luminance,
)
from shedguard_server.domain.shedding import crop_box, crop_frame
from shedguard_server.infra.detector import OnnxDetector
from shedguard_server.infra.imaging import decode_image

REPO = Path(__file__).resolve().parents[2]
DEFAULT_MODEL = REPO / "ml" / "models" / "gecko-det.onnx"
DEFAULT_OUT = REPO / "data" / "opaque_review" / "trend"
IMAGE_SUFFIXES: Final = {".jpg", ".jpeg", ".png"}
DATE_PREFIX_RE: Final = re.compile(r"^(?P<day>\d{4}-\d{2}-\d{2})")
FRAME_RE: Final = re.compile(r"_f(?:rame)?_(?P<index>\d+)_(?P<seconds>\d+)s", re.IGNORECASE)

#: 参与判定的 4 项体表白度信号。顺序固定，输出按此顺序。
METRICS: Final[tuple[str, ...]] = (
    "lightness_mean",
    "saturation_mean",
    "high_light_ratio",
    "white_ratio",
)

#: 「变白 / 褪色」的预期方向：+1 升高，-1 降低。
#: 只认符合方向的越界，反向偏离（比如灯变暗）不算命中。
DIRECTIONS: Final[dict[str, int]] = {
    "lightness_mean": 1,
    "saturation_mean": -1,
    "high_light_ratio": 1,
    "white_ratio": 1,
}

METRIC_LABELS: Final[dict[str, str]] = {
    "lightness_mean": "L* mean",
    "saturation_mean": "Saturation mean",
    "high_light_ratio": "High-light ratio (L*>=80)",
    "white_ratio": "White-pixel ratio (L*>=85, S<=0.15)",
}

#: 白像素判定：够亮且几乎无色。两项都满足才算「白」，避免把浅黄高光算进来。
WHITE_L_MIN: Final = 85.0
WHITE_S_MAX: Final = 0.15

#: 曝光系数夹紧范围，与 `services/analysis.py` 保持一致。
MIN_EXPOSURE_SCALE: Final = 0.5
MAX_EXPOSURE_SCALE: Final = 2.0

STATUS_ALERT: Final = "alert"
STATUS_WATCH: Final = "watch"
STATUS_NORMAL: Final = "normal"
STATUS_INSUFFICIENT: Final = "insufficient"
STATUS_MISSING: Final = "missing"
STATUS_NO_DETECTION: Final = "no_detection"


@dataclass(frozen=True, slots=True)
class Measurement:
    """一张图在守宫裁剪区域内的白度信号。"""

    lightness_mean: float
    saturation_mean: float
    high_light_ratio: float
    white_ratio: float
    background_lightness: float
    detector_confidence: float
    box_area_ratio: float

    def values(self) -> dict[str, float]:
        return {name: float(getattr(self, name)) for name in METRICS}


@dataclass(slots=True)
class DaySample:
    """一天（或帧模式下的一个帧序位）的聚合结果与判定。"""

    day: date
    status: str
    values: dict[str, float] | None
    baseline: dict[str, tuple[float, float]] | None
    z: dict[str, float] | None
    hits: tuple[str, ...]
    baseline_samples: int
    image_count: int
    detected_count: int
    exposure_scale: float
    normalized: bool
    background_lightness: float | None
    detector_confidence: float | None = None
    box_area_ratio: float | None = None
    sources: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True, slots=True)
class InputGroup:
    """同一天（或同一帧序位）的一组图片。"""

    day: date
    paths: tuple[Path, ...]
    frame_meta: tuple[tuple[int, int], ...] = ()


def _load_inputs(input_dir: Path, prefix: str | None, mode: str) -> tuple[str, list[InputGroup]]:
    """扫描输入目录，返回实际模式与按时间排好的分组。"""
    if not input_dir.is_dir():
        raise SystemExit(f"输入目录不存在: {input_dir}")

    files = sorted(
        path
        for path in input_dir.iterdir()
        if path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES
    )
    if prefix:
        files = [path for path in files if path.name.startswith(prefix)]
    if not files:
        raise SystemExit(f"目录里没有可用图片: {input_dir}（prefix={prefix!r}）")

    dated = [path for path in files if DATE_PREFIX_RE.match(path.name)]
    framed = [path for path in files if FRAME_RE.search(path.stem)]

    resolved = mode
    if mode == "auto":
        if len(dated) >= len(framed) and dated:
            resolved = "daily"
        elif framed:
            resolved = "frames"
        else:
            raise SystemExit(
                "无法从文件名识别模式：既没有 YYYY-MM-DD 前缀，也没有 _f0001_0009s 帧号"
            )
    elif mode == "daily" and not dated:
        raise SystemExit("daily 模式要求文件名以 YYYY-MM-DD 开头")
    elif mode == "frames" and not framed:
        raise SystemExit("frames 模式要求文件名含 _f<帧号>_<秒数>s")

    if resolved == "daily":
        grouped: dict[date, list[Path]] = {}
        for path in dated:
            match = DATE_PREFIX_RE.match(path.name)
            assert match is not None
            try:
                day = date.fromisoformat(match.group("day"))
            except ValueError as exc:
                raise SystemExit(f"文件名日期非法: {path.name}") from exc
            grouped.setdefault(day, []).append(path)
        ignored = len(files) - len(dated)
        if ignored:
            print(f"[shed_trend] 忽略 {ignored} 个文件名不带日期的文件")
        # 补齐区间内的缺图日：从最早到最晚，中间没有图的日子也要留一行 missing，
        # 否则「连续 2 天」的规则会被跳过空白日直接接上。
        groups: list[InputGroup] = []
        cursor = min(grouped)
        last_day = max(grouped)
        while cursor <= last_day:
            groups.append(InputGroup(day=cursor, paths=tuple(sorted(grouped.get(cursor, [])))))
            cursor += timedelta(days=1)
        return resolved, groups

    # 帧模式：同一场次（同一个视频）才可比较，先按前缀收拢并拒绝混用。
    videos: dict[str, list[Path]] = {}
    for path in framed:
        videos.setdefault(path.name.split("_")[0], []).append(path)
    if len(videos) > 1:
        names = ", ".join(sorted(videos))
        raise SystemExit(
            f"帧模式要求同一条视频，当前混有 {len(videos)} 条（{names}），请加 --prefix"
        )
    video_name, video_paths = next(iter(videos.items()))

    def frame_key(path: Path) -> tuple[int, str]:
        match = FRAME_RE.search(path.stem)
        return (int(match.group("index")) if match else 0, path.name)

    ordered = sorted(video_paths, key=frame_key)
    groups = []
    for ordinal, path in enumerate(ordered):
        match = FRAME_RE.search(path.stem)
        index = int(match.group("index")) if match else ordinal
        seconds = int(match.group("seconds")) if match else 0
        groups.append(
            InputGroup(day=date(1970, 1, 1), paths=(path,), frame_meta=((index, seconds),))
        )
    print(
        f"[shed_trend] 帧模式：{video_name} 共 {len(groups)} 帧，按帧序当「天」，时间戳只用于追溯"
    )
    return resolved, groups


def _exposure_scale(
    background_lstar: float, reference_luminance: float | None
) -> tuple[float, bool]:
    """背景亮度相对基线的倍数，夹紧到 [0.5, 2.0]。语义与线上一致：比基线亮几倍就除几。"""
    if reference_luminance is None or reference_luminance <= 0.0 or background_lstar <= 0.0:
        return 1.0, False
    scale = lstar_to_luminance(background_lstar) / reference_luminance
    return min(max(scale, MIN_EXPOSURE_SCALE), MAX_EXPOSURE_SCALE), True


def _corrected_rgb(frame: ImageFrame, exposure_scale: float) -> np.ndarray:
    """还原曝光归一化后的 RGB，供白像素统计使用（公式与 domain.metrics 同源）。"""
    rgb = frame.rgb.astype(np.float32) / 255.0
    if exposure_scale > 0.0 and exposure_scale != 1.0:
        linear = _srgb_to_linear(rgb)
        rgb = _linear_to_srgb(np.clip(linear / exposure_scale, 0.0, 1.0))
    return rgb


def _white_ratio(frame: ImageFrame, detection: Detection, exposure_scale: float) -> float:
    """检测框内缩 10% 区域里「亮且几乎无色」像素的占比。"""
    box = crop_box(
        detection.box,
        width=frame.width,
        height=frame.height,
        padding=-BOX_INSET_RATIO,
    )
    body = crop_frame(frame, box)
    rgb = _corrected_rgb(body, exposure_scale)
    lightness = _lab_lightness(rgb)
    encoded = np.clip(rgb * 255.0, 0.0, 255.0).astype(np.uint8)
    hsv = cv2.cvtColor(encoded, cv2.COLOR_RGB2HSV)
    saturation = hsv[..., 1].astype(np.float32) / 255.0
    white = (lightness >= WHITE_L_MIN) & (saturation <= WHITE_S_MAX)
    return float(white.mean())


def _measure(
    frame: ImageFrame,
    detection: Detection,
    exposure_scale: float,
    background_lightness: float,
) -> Measurement:
    values = compute_metrics(frame, detection, exposure_scale=exposure_scale)
    return Measurement(
        lightness_mean=float(values.lightness_mean),
        saturation_mean=float(values.saturation_mean),
        high_light_ratio=float(values.high_light_ratio),
        white_ratio=_white_ratio(frame, detection, exposure_scale),
        background_lightness=float(background_lightness),
        detector_confidence=float(detection.confidence),
        box_area_ratio=float(detection.area / max(1, frame.width * frame.height)),
    )


def _detect_all(
    paths: tuple[Path, ...], detector: OnnxDetector
) -> list[tuple[Path, ImageFrame, Detection]]:
    """解码 + 检测一组图片；检测不到的直接丢弃。"""
    found: list[tuple[Path, ImageFrame, Detection]] = []
    for path in paths:
        try:
            frame = decode_image(path.read_bytes())
        except Exception as exc:  # 脚本宁可跳过坏图也不中断整条序列
            print(f"[shed_trend] 跳过无法解码的图: {path.name} ({exc})")
            continue
        detection = detector.detect(frame)
        if detection is None:
            print(f"[shed_trend] 检测不到守宫，跳过: {path.name}")
            continue
        found.append((path, frame, detection))
    return found


def _day_measurements(
    detected: list[tuple[Path, ImageFrame, Detection]],
    reference_luminance: float | None,
) -> tuple[list[Measurement], float, bool, float | None]:
    """一天内先估曝光、再算指标；返回（各图指标, 曝光系数, 是否归一化, 背景亮度）。"""
    if not detected:
        return [], 1.0, False, None

    backgrounds = [
        float(compute_metrics(frame, detection).background_lightness)
        for _, frame, detection in detected
    ]
    background = float(np.median(backgrounds))
    scale, normalized = _exposure_scale(background, reference_luminance)
    measurements = [
        _measure(frame, detection, scale, background) for _, frame, detection in detected
    ]
    return measurements, scale, normalized, background


def _aggregate(measurements: list[Measurement]) -> dict[str, float]:
    """同一天多张图，逐项取中位数。"""
    return {
        name: float(np.median([measurement.values()[name] for measurement in measurements]))
        for name in METRICS
    }


def _judge(
    groups: list[InputGroup],
    detector: OnnxDetector,
    *,
    baseline_days: int,
    min_samples: int,
    z_threshold: float,
    min_signals: int,
    consecutive: int,
) -> list[DaySample]:
    """逐日计算基线、稳健 Z 分数与状态。基线只用当天之前的样本，绝不看未来。"""
    samples: list[DaySample] = []
    streak = 0

    for group in groups:
        detected = _detect_all(group.paths, detector)
        window_start = group.day - timedelta(days=baseline_days)
        history = [
            sample
            for sample in samples
            if sample.values is not None and window_start <= sample.day < group.day
        ]
        history_backgrounds = [
            lstar_to_luminance(sample.background_lightness)
            for sample in history
            if sample.background_lightness is not None
        ]
        reference = float(np.median(history_backgrounds)) if history_backgrounds else None

        if not group.paths:
            streak = 0
            samples.append(
                DaySample(
                    day=group.day,
                    status=STATUS_MISSING,
                    values=None,
                    baseline=None,
                    z=None,
                    hits=(),
                    baseline_samples=0,
                    image_count=0,
                    detected_count=0,
                    exposure_scale=1.0,
                    normalized=False,
                    background_lightness=None,
                )
            )
            continue

        if not detected:
            streak = 0
            samples.append(
                DaySample(
                    day=group.day,
                    status=STATUS_NO_DETECTION,
                    values=None,
                    baseline=None,
                    z=None,
                    hits=(),
                    baseline_samples=len(history),
                    image_count=len(group.paths),
                    detected_count=0,
                    exposure_scale=1.0,
                    normalized=False,
                    background_lightness=None,
                    sources=tuple(path.name for path in group.paths),
                )
            )
            continue

        measurements, scale, normalized, background = _day_measurements(detected, reference)
        values = _aggregate(measurements)
        sources = tuple(path.name for path, _, _ in detected)
        confidence = float(np.median([item.detector_confidence for item in measurements]))
        box_ratio = float(np.median([item.box_area_ratio for item in measurements]))

        if len(history) < min_samples:
            streak = 0
            samples.append(
                DaySample(
                    day=group.day,
                    status=STATUS_INSUFFICIENT,
                    values=values,
                    baseline=None,
                    z=None,
                    hits=(),
                    baseline_samples=len(history),
                    image_count=len(group.paths),
                    detected_count=len(detected),
                    exposure_scale=scale,
                    normalized=normalized,
                    background_lightness=background,
                    detector_confidence=confidence,
                    box_area_ratio=box_ratio,
                    sources=sources,
                )
            )
            continue

        history_values = [sample.values for sample in history if sample.values is not None]
        baseline = {
            name: (
                median([item[name] for item in history_values]),
                robust_scale([item[name] for item in history_values]),
            )
            for name in METRICS
        }
        z = {
            name: robust_z(values[name], [item[name] for item in history_values])
            for name in METRICS
        }
        hits = tuple(name for name in METRICS if z[name] * DIRECTIONS[name] >= z_threshold)

        if len(hits) >= min_signals:
            streak += 1
        else:
            streak = 0

        if streak >= consecutive:
            status = STATUS_ALERT
        elif streak >= 1:
            status = STATUS_WATCH
        else:
            status = STATUS_NORMAL

        samples.append(
            DaySample(
                day=group.day,
                status=status,
                values=values,
                baseline=baseline,
                z=z,
                hits=hits,
                baseline_samples=len(history),
                image_count=len(group.paths),
                detected_count=len(detected),
                exposure_scale=scale,
                normalized=normalized,
                background_lightness=background,
                detector_confidence=confidence,
                box_area_ratio=box_ratio,
                sources=sources,
            )
        )

    return samples


def _hits_text(sample: DaySample) -> str:
    return ";".join(sample.hits)


def _write_outputs(
    samples: list[DaySample],
    out_dir: Path,
    *,
    title: str,
    mode: str,
    frame_rows: list[tuple[date, Path, int, int]],
) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)

    trend_path = out_dir / "trend.csv"
    with trend_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            [
                "date",
                "metric",
                "value",
                "z",
                "status",
                "hits",
                "baseline_samples",
                "exposure_scale",
                "images",
            ]
        )
        for sample in samples:
            if sample.status == STATUS_MISSING:
                writer.writerow(
                    [sample.day.isoformat(), "missing", "", "", STATUS_MISSING, "", 0, "", 0]
                )
                continue
            if sample.status == STATUS_NO_DETECTION:
                writer.writerow(
                    [
                        sample.day.isoformat(),
                        "no_detection",
                        "",
                        "",
                        STATUS_NO_DETECTION,
                        "",
                        sample.baseline_samples,
                        f"{sample.exposure_scale:.3f}",
                        sample.image_count,
                    ]
                )
                continue
            assert sample.values is not None
            for name in METRICS:
                z_value = "" if sample.z is None else f"{sample.z[name]:.3f}"
                writer.writerow(
                    [
                        sample.day.isoformat(),
                        name,
                        f"{sample.values[name]:.5f}",
                        z_value,
                        sample.status,
                        _hits_text(sample),
                        sample.baseline_samples,
                        f"{sample.exposure_scale:.3f}",
                        sample.image_count,
                    ]
                )

    days_path = out_dir / "days.csv"
    with days_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            [
                "date",
                "status",
                "hits",
                "baseline_samples",
                "images",
                "detected",
                "exposure_scale",
                "background_lightness",
                "detector_confidence",
                "box_area_ratio",
                *METRICS,
            ]
        )
        for sample in samples:
            values = sample.values or {}
            background = sample.background_lightness
            confidence = sample.detector_confidence
            box_ratio = sample.box_area_ratio
            writer.writerow(
                [
                    sample.day.isoformat(),
                    sample.status,
                    _hits_text(sample),
                    sample.baseline_samples,
                    sample.image_count,
                    sample.detected_count,
                    f"{sample.exposure_scale:.3f}",
                    "" if background is None else f"{background:.2f}",
                    "" if confidence is None else f"{confidence:.3f}",
                    "" if box_ratio is None else f"{box_ratio:.3f}",
                    *["" if name not in values else f"{values[name]:.5f}" for name in METRICS],
                ]
            )

    if mode == "frames" and frame_rows:
        frames_path = out_dir / "frames_map.csv"
        with frames_path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(["virtual_date", "file", "frame_index", "seconds"])
            for day, path, index, seconds in frame_rows:
                writer.writerow([day.isoformat(), path.name, index, seconds])

    _plot(samples, out_dir / "trend.png", title=title)


def _plot(samples: list[DaySample], path: Path, *, title: str) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.dates as mdates
    import matplotlib.pyplot as plt

    figure, axes = plt.subplots(len(METRICS), 1, figsize=(13, 3.0 * len(METRICS)), sharex=True)
    figure.suptitle(title, fontsize=12)

    for axis, name in zip(axes, METRICS, strict=True):
        xs = [sample.day for sample in samples if sample.values is not None]
        ys = [sample.values[name] for sample in samples if sample.values is not None]
        if xs:
            axis.plot(
                xs,
                ys,
                color="#1f77b4",
                marker="o",
                markersize=3,
                linewidth=1.4,
                label="daily value",
            )

        baseline_xs = [sample.day for sample in samples if sample.baseline]
        baseline_medians = [sample.baseline[name][0] for sample in samples if sample.baseline]
        baseline_lows = [
            sample.baseline[name][0] - 2.0 * sample.baseline[name][1]
            for sample in samples
            if sample.baseline
        ]
        baseline_highs = [
            sample.baseline[name][0] + 2.0 * sample.baseline[name][1]
            for sample in samples
            if sample.baseline
        ]
        if baseline_xs:
            axis.plot(
                baseline_xs,
                baseline_medians,
                color="0.45",
                linestyle="--",
                linewidth=1.0,
                label="baseline median",
            )
            axis.fill_between(
                baseline_xs,
                baseline_lows,
                baseline_highs,
                color="0.75",
                alpha=0.3,
                label="median +/- 2*MAD",
            )

        for sample in samples:
            if sample.status == STATUS_ALERT:
                axis.axvline(sample.day, color="#d62728", linewidth=1.6, alpha=0.85)
            elif sample.status in (STATUS_MISSING, STATUS_NO_DETECTION):
                axis.axvspan(
                    sample.day - timedelta(hours=12),
                    sample.day + timedelta(hours=12),
                    color="0.9",
                    alpha=0.9,
                )

        axis.set_ylabel(METRIC_LABELS[name], fontsize=9)
        axis.grid(alpha=0.25)
        axis.legend(fontsize=7, loc="upper left")

    axes[-1].xaxis.set_major_formatter(mdates.DateFormatter("%m-%d"))
    axes[-1].set_xlabel("date (frames mode maps frame order to virtual dates)")
    for label in axes[-1].get_xticklabels():
        label.set_rotation(45)
        label.set_ha("right")
    figure.tight_layout()
    figure.savefig(path, dpi=150)
    plt.close(figure)


def _ranks(values: list[float]) -> list[float]:
    order = sorted(range(len(values)), key=lambda index: values[index])
    ranks = [0.0] * len(values)
    position = 0
    while position < len(order):
        end = position
        while end + 1 < len(order) and values[order[end + 1]] == values[order[position]]:
            end += 1
        average = (position + end) / 2.0 + 1.0
        for index in order[position : end + 1]:
            ranks[index] = average
        position = end + 1
    return ranks


def _pearson(xs: list[float], ys: list[float]) -> float:
    mean_x = sum(xs) / len(xs)
    mean_y = sum(ys) / len(ys)
    covariance = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys, strict=True))
    var_x = sum((x - mean_x) ** 2 for x in xs)
    var_y = sum((y - mean_y) ** 2 for y in ys)
    if var_x <= 0.0 or var_y <= 0.0:
        return 0.0
    return covariance / math.sqrt(var_x * var_y)


def _spearman(values: list[float], order: list[int]) -> float:
    if len(values) < 3:
        return 0.0
    return _pearson(_ranks(values), _ranks([float(item) for item in order]))


def _write_clip_summary(samples: list[DaySample], out_dir: Path) -> None:
    """帧模式：报告各指标随帧序的走向（前 1/3 中位数 → 后 1/3 中位数 + Spearman）。"""
    usable = [sample for sample in samples if sample.values is not None]
    if len(usable) < 6:
        print("[shed_trend] 有效帧不足 6 个，跳过走向汇总")
        return
    third = max(1, len(usable) // 3)
    order = list(range(len(usable)))
    rows = []
    for name in METRICS:
        series = [sample.values[name] for sample in usable if sample.values is not None]
        first = float(np.median(series[:third]))
        last = float(np.median(series[-third:]))
        rho = _spearman(series, order)
        rows.append((name, first, last, last - first, rho))

    summary_path = out_dir / "clip_summary.csv"
    with summary_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            ["metric", "first_third_median", "last_third_median", "delta", "spearman_rho"]
        )
        for name, first, last, delta, rho in rows:
            writer.writerow([name, f"{first:.5f}", f"{last:.5f}", f"{delta:.5f}", f"{rho:.3f}"])

    print("[shed_trend] 帧序走向（前 1/3 中位数 → 后 1/3 中位数，Spearman rho）：")
    for name, first, last, delta, rho in rows:
        print(f"  {name:<18} {first:8.4f} -> {last:8.4f}  delta={delta:+8.4f}  rho={rho:+.3f}")


def _summarize(samples: list[DaySample]) -> None:
    counts: dict[str, int] = {}
    for sample in samples:
        counts[sample.status] = counts.get(sample.status, 0) + 1
    print(
        f"[shed_trend] 共 {len(samples)} 天："
        + "，".join(f"{key}={value}" for key, value in sorted(counts.items()))
    )
    for sample in samples:
        if sample.status in (STATUS_ALERT, STATUS_WATCH):
            hits = ";".join(sample.hits) if sample.hits else "-"
            z_text = ""
            if sample.z:
                z_text = (
                    " z=["
                    + ", ".join(f"{name}:{sample.z[name]:+.2f}" for name in sample.hits)
                    + "]"
                )
            print(f"  [{sample.status.upper()}] {sample.day.isoformat()} hits={hits}{z_text}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="相对自身基线的时序变化检测（C 路验证脚本）")
    parser.add_argument("--input", type=Path, required=True, help="图片目录")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="输出目录")
    parser.add_argument(
        "--mode",
        choices=("auto", "daily", "frames"),
        default="auto",
        help="daily=文件名 YYYY-MM-DD_ 前缀；frames=同一视频抽帧",
    )
    parser.add_argument("--prefix", default=None, help="只取文件名以该前缀开头的图片")
    parser.add_argument("--start-date", default=None, help="帧模式虚拟起始日期（默认 2026-11-01）")
    parser.add_argument("--baseline-days", type=int, default=7, help="基线窗口天数（默认 7）")
    parser.add_argument("--min-samples", type=int, default=3, help="基线最少样本天数（默认 3）")
    parser.add_argument("--z", type=float, default=2.0, help="稳健 Z 阈值（默认 2.0）")
    parser.add_argument("--min-signals", type=int, default=2, help="单日最少命中指标数（默认 2）")
    parser.add_argument("--consecutive", type=int, default=2, help="连续命中天数才告警（默认 2）")
    parser.add_argument("--model", type=Path, default=DEFAULT_MODEL, help="检测模型路径")
    parser.add_argument("--title", default=None, help="图标题")
    args = parser.parse_args(argv)

    mode, groups = _load_inputs(args.input, args.prefix, args.mode)
    if not args.model.is_file():
        raise SystemExit(f"检测模型不存在: {args.model}")
    detector = OnnxDetector.from_path(args.model)

    frame_rows: list[tuple[date, Path, int, int]] = []
    if mode == "frames":
        start = date.fromisoformat(args.start_date) if args.start_date else date(2026, 11, 1)
        remapped: list[InputGroup] = []
        for ordinal, group in enumerate(groups):
            index, seconds = group.frame_meta[0]
            virtual_day = start + timedelta(days=ordinal)
            remapped.append(
                InputGroup(day=virtual_day, paths=group.paths, frame_meta=group.frame_meta)
            )
            frame_rows.append((virtual_day, group.paths[0], index, seconds))
        groups = remapped
    elif args.start_date:
        raise SystemExit("--start-date 只用于 frames 模式")

    samples = _judge(
        groups,
        detector,
        baseline_days=args.baseline_days,
        min_samples=args.min_samples,
        z_threshold=args.z,
        min_signals=args.min_signals,
        consecutive=args.consecutive,
    )

    title = args.title or f"{args.input.name} — whitening trend vs rolling baseline"
    _write_outputs(samples, args.out, title=title, mode=mode, frame_rows=frame_rows)
    _summarize(samples)
    if mode == "frames":
        _write_clip_summary(samples, args.out)

    alert_days = [sample.day.isoformat() for sample in samples if sample.status == STATUS_ALERT]
    print(f"[shed_trend] 告警日: {', '.join(alert_days) if alert_days else '无'}")
    print(f"[shed_trend] 输出: {args.out / 'trend.csv'}  {args.out / 'trend.png'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
