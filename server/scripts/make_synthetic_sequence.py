"""生成合成日序列，验证 shed_trend 的告警时机与误报。

为什么用「真实底图 + 合成光度变化」而不是纯渲染：
纯色块或程序画的守宫，现检测器不一定认得出，验证就会卡在检测环节，
而这条路线要验证的是**时序判定逻辑**（基线 → 稳健 Z → 连续 2 天 → 告警日），
不是检测精度。所以拿一张真实守宫照片当底图，只对检测框内的身体区域做可控的
变白 / 褪色，再加每天的整体曝光与颜色抖动，检测器每天看到的仍是同一只真守宫。

合成规则（默认参数，与任务书写法一致）：

    * 30 天：前 10 天正常；第 11–12 天身体区域整体变白 8%、饱和度降 15%；其余正常
    * 每天 2 张（模拟同一天多次抓拍，验证「同日取中位数」）
    * 每张图：整体亮度增益在 ±2% 内均匀随机（模拟灯光漂移）
    * 每张图：身体区域每个通道独立增益在 ±2% 内均匀随机（模拟白平衡 / 个体色差抖动）
    * 每张图：像素级高斯噪声 σ = 2% 动态范围

可选 `--lamp-drift "5:+0.12,9:-0.10"`：在第 5、9 天整体加亮 / 变暗，
用来验证曝光归一化不会把「灯变亮」误判成「守宫变白」。

用法：

    .venv\\Scripts\\python.exe server\\scripts\\make_synthetic_sequence.py ^
        --out .tmp\\shed_trend\\synthetic

    # 再生成一份「缺图日」变体：第 20 天没有任何图
    .venv\\Scripts\\python.exe server\\scripts\\make_synthetic_sequence.py ^
        --out .tmp\\shed_trend\\synthetic_missing --drop-days 20

    # 曝光漂移变体：验证背景曝光归一化
    .venv\\Scripts\\python.exe server\\scripts\\make_synthetic_sequence.py ^
        --out .tmp\\shed_trend\\synthetic_exposure --lamp-drift "5:+0.12,9:-0.10"

产物只有图片，写到 --out（默认在 .tmp 下，已被 .gitignore 忽略）。
底图默认取仓库里一张真实豹纹守宫照片；可用 --base-image 换成别的。
"""

from __future__ import annotations

import argparse
import sys
from datetime import date, timedelta
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from shedguard_server.infra.detector import OnnxDetector
from shedguard_server.infra.imaging import decode_image

REPO = Path(__file__).resolve().parents[2]
DEFAULT_MODEL = REPO / "ml" / "models" / "gecko-det.onnx"
DEFAULT_BASE = REPO / "data" / "collected" / "bing_zh_leopard_opaque" / "23b82c54bcf6.jpg"
DEFAULT_OUT = REPO / ".tmp" / "shed_trend" / "synthetic"


def _parse_days(raw: str | None) -> set[int]:
    if not raw:
        return set()
    return {int(token) for token in raw.replace(",", " ").split()}


def _parse_drift(raw: str | None) -> dict[int, float]:
    """解析 "5:+0.12,9:-0.10" 形式的整体曝光漂移。"""
    drift: dict[int, float] = {}
    if not raw:
        return drift
    for item in raw.replace(",", " ").split():
        day_text, gain_text = item.split(":")
        drift[int(day_text)] = float(gain_text)
    return drift


def _apply_whitening(body: np.ndarray, whiten: float, desat: float) -> np.ndarray:
    """身体区域整体变白 + 降饱和（float32 RGB，0–1）。"""
    faded = body * (1.0 - whiten) + whiten
    hsv = cv2.cvtColor(faded.astype(np.float32), cv2.COLOR_RGB2HSV)
    hsv[..., 1] *= 1.0 - desat
    return cv2.cvtColor(hsv, cv2.COLOR_HSV2RGB)


def _render(
    base: np.ndarray,
    box: tuple[int, int, int, int],
    *,
    whiten: float,
    desat: float,
    noise: float,
    lamp_gain: float,
    rng: np.random.Generator,
) -> np.ndarray:
    """一张合成图：身体变化 → 身体通道抖动 → 整体曝光 → 像素噪声。"""
    frame = base.copy()
    x1, y1, x2, y2 = box
    body = frame[y1:y2, x1:x2]

    if whiten > 0.0 or desat > 0.0:
        body = _apply_whitening(body, whiten, desat)

    # 每个通道独立的小增益：模拟白平衡与个体色差，让饱和度指标也有日间抖动。
    channel_gain = rng.uniform(1.0 - noise, 1.0 + noise, size=3).astype(np.float32)
    body = body * channel_gain
    frame[y1:y2, x1:x2] = body

    frame = frame * lamp_gain
    frame = frame + rng.normal(0.0, noise, size=frame.shape).astype(np.float32)
    return np.clip(frame, 0.0, 1.0)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="生成合成日序列（C 路时序验证用）")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="输出目录")
    parser.add_argument("--base-image", type=Path, default=DEFAULT_BASE, help="真实守宫底图")
    parser.add_argument("--model", type=Path, default=DEFAULT_MODEL, help="检测模型路径")
    parser.add_argument("--days", type=int, default=30, help="总天数（默认 30）")
    parser.add_argument("--start-date", default="2026-11-01", help="起始日期（默认 2026-11-01）")
    parser.add_argument("--frames-per-day", type=int, default=2, help="每天生成几张（默认 2）")
    parser.add_argument("--event-start", type=int, default=11, help="变白从第几天开始（默认 11）")
    parser.add_argument("--event-days", type=int, default=2, help="变白持续几天（默认 2）")
    parser.add_argument("--whiten", type=float, default=0.08, help="变白幅度（默认 0.08）")
    parser.add_argument("--desat", type=float, default=0.15, help="饱和度下降幅度（默认 0.15）")
    parser.add_argument("--noise", type=float, default=0.02, help="噪声幅度（默认 0.02）")
    parser.add_argument(
        "--drop-days", default=None, help="要制造缺图的日期序号，如 '20' 或 '20,25'"
    )
    parser.add_argument(
        "--lamp-drift", default=None, help="整体曝光漂移，如 '5:+0.12,9:-0.10'（验证归一化）"
    )
    parser.add_argument("--seed", type=int, default=7, help="随机种子（默认 7）")
    args = parser.parse_args(argv)

    if not args.base_image.is_file():
        raise SystemExit(f"底图不存在: {args.base_image}")
    if not args.model.is_file():
        raise SystemExit(f"检测模型不存在: {args.model}")

    base_frame = decode_image(args.base_image.read_bytes())
    detector = OnnxDetector.from_path(args.model)
    detection = detector.detect(base_frame)
    if detection is None:
        raise SystemExit("底图里检测不到守宫，换一张 --base-image")
    if detection.confidence < 0.5:
        raise SystemExit(f"底图检测置信度过低（{detection.confidence:.2f}），换一张 --base-image")

    base = base_frame.rgb.astype(np.float32) / 255.0
    box = detection.box
    drop_days = _parse_days(args.drop_days)
    lamp_drift = _parse_drift(args.lamp_drift)
    start = date.fromisoformat(args.start_date)
    event_days = set(range(args.event_start, args.event_start + args.event_days))
    rng = np.random.default_rng(args.seed)

    args.out.mkdir(parents=True, exist_ok=True)
    generated = 0
    for ordinal in range(1, args.days + 1):
        if ordinal in drop_days:
            print(f"[synthetic] 第 {ordinal} 天按 --drop-days 留空（缺图日）")
            continue
        day = start + timedelta(days=ordinal - 1)
        event_day = ordinal in event_days
        lamp_gain = 1.0 + lamp_drift.get(ordinal, 0.0)
        for shot in range(args.frames_per_day):
            frame = _render(
                base,
                box,
                whiten=args.whiten if event_day else 0.0,
                desat=args.desat if event_day else 0.0,
                noise=args.noise,
                lamp_gain=lamp_gain,
                rng=rng,
            )
            path = args.out / f"{day.isoformat()}_gecko_{shot:02d}.jpg"
            encoded = np.clip(frame * 255.0, 0.0, 255.0).astype(np.uint8)
            cv2.imwrite(path.as_posix(), cv2.cvtColor(encoded, cv2.COLOR_RGB2BGR))
            generated += 1

    print(f"[synthetic] 底图: {args.base_image.relative_to(REPO)}")
    print(
        f"[synthetic] 检测框: {box} 置信度 {detection.confidence:.2f} "
        f"（面积占比 {detection.area / (base_frame.width * base_frame.height):.2f}）"
    )
    print(
        f"[synthetic] 生成 {generated} 张 → {args.out}"
        f"（{args.days} 天 × {args.frames_per_day} 张/天）"
    )
    print(f"[synthetic] 变白日: {sorted(event_days)}；缺图日: {sorted(drop_days)}")
    print(
        f"[synthetic] 参数: whiten={args.whiten} desat={args.desat} "
        f"noise={args.noise} lamp_drift={lamp_drift}"
    )

    # 自查：变白日与正常日各抽一张，确认检测器仍能定位守宫。
    for ordinal in sorted({1, min(event_days) if event_days else 1}):
        day = start + timedelta(days=ordinal - 1)
        sample = args.out / f"{day.isoformat()}_gecko_00.jpg"
        if not sample.is_file():
            continue
        frame = decode_image(sample.read_bytes())
        found = detector.detect(frame)
        detail = "None" if found is None else f"{found.confidence:.2f} {found.box}"
        print(f"[synthetic] 自查检测 第{ordinal}天: {detail}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
