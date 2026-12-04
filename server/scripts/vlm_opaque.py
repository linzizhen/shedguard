"""B 路：本地视觉语言模型对「蒙白期」候选逐张判读，并做稳定性与锚点检验。

定位：给人工复核提供**第二意见**，不是权威结论。脚本只读候选图，写出 CSV 与
原始输出；不改动任何业务代码，不联网下载图片。

用法（在仓库根目录、用项目 venv 执行）：

    # 跑第 1/2/3 遍（同义 prompt），候选 120 张
    .venv\\Scripts\\python.exe server/scripts/vlm_opaque.py run --run 1

    # 锚点图（reference_inat，文字明确涉及蜕皮）
    .venv\\Scripts\\python.exe server/scripts/vlm_opaque.py anchor --run 1

    # 汇总一致率、耗时、显存；锚点对错
    .venv\\Scripts\\python.exe server/scripts/vlm_opaque.py report

    # 解析器自检（不加载模型）
    .venv\\Scripts\\python.exe server/scripts/vlm_opaque.py selftest

环境变量：HF_HOME 建议指向仓库外的临时目录（项目约定 .tmp/hf），模型权重
只放那里，不进仓库。
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import statistics
import sys
import time
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
# 路径与常量
# ---------------------------------------------------------------------------

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data" / "opaque_review"
CAND_DIR = DATA / "candidates"
REF_DIR = DATA / "reference_inat"
OUT_DIR = DATA / "vlm"

DEFAULT_MODEL = (
    str(ROOT / ".tmp" / "models" / "Qwen2.5-VL-3B-Instruct")
    if (ROOT / ".tmp" / "models" / "Qwen2.5-VL-3B-Instruct" / "config.json").exists()
    else "Qwen/Qwen2.5-VL-3B-Instruct"
)
LABELS = ("normal", "opaque", "shedding", "unclear")
CSV_HEADER = ("编号", "文件", "label", "confidence", "reason", "seconds")

# 判定口径与 review.md 一致：蒙白 = 整体发白/发灰、图案对比度下降，但旧皮完整贴在身上；
# 「皮已经翘起/脱落」归 shedding，不能算蒙白。
PROMPTS: dict[int, str] = {
    1: (
        "你是爬宠饲养助手。请判断图中这只守宫（壁虎）是否处于「蒙白期」："
        "皮肤整体发白或发灰、花纹对比度下降，但旧皮还完整贴在身上。\n\n"
        "标签只能选以下一个：\n"
        "- normal：皮肤颜色正常，没有整体发白或发灰\n"
        "- opaque：蒙白期，旧皮还完整贴在身上\n"
        "- shedding：正在蜕皮、旧皮已经翘起或脱落，或者画面主体是蜕下的皮\n"
        "- unclear：看不清主体、主体太小，或者画面里没有守宫\n\n"
        "只输出一个 JSON 对象，不要解释、不要代码块、不要多余文字：\n"
        '{"label": "normal|opaque|shedding|unclear", "confidence": 0到1的小数, '
        '"reason": "20 字以内中文理由"}'
    ),
    2: (
        "下面是一张守宫（壁虎）的照片，我想知道它有没有进入「蒙白期」——"
        "表现是皮肤整体发白、发灰，花纹对比度变低，而旧皮仍然完整地贴在身上。\n\n"
        "请从这四个标签里挑一个：\n"
        "- normal：肤色正常\n"
        "- opaque：蒙白期\n"
        "- shedding：正在蜕皮、皮已翘起脱落，或主体是蜕下的皮\n"
        "- unclear：主体看不清、太小或不是守宫\n\n"
        '回答格式：仅一段 JSON，形如 {"label": "...", "confidence": 0.0, '
        '"reason": "..."}；reason 用中文，20 字以内。不要输出 JSON 以外的任何内容。'
    ),
    3: (
        "你在给爬宠主人做蜕皮监测，现在需要判读一张守宫（壁虎）照片的状态。"
        "判定口径：蒙白期指皮肤整体泛白发灰、花纹对比减弱，而旧皮尚未脱落、仍贴附在身上。\n\n"
        "标签定义（四选一）：\n"
        "normal = 肤色正常，无泛白发灰；\n"
        "opaque = 蒙白期（旧皮完整贴附）；\n"
        "shedding = 正在蜕皮、皮已翘起或脱落，或主体是蜕下的皮；\n"
        "unclear = 看不清、主体过小或没有守宫。\n\n"
        '请只返回 JSON：{"label": 标签, "confidence": 0~1, "reason": "20 字内中文"}。'
    ),
}

# 锚点图的人工地面对照（2026-11-30 逐张看图后确定，不看文字只看画面）。
# group 含义：
#   shed_skin    = 画面主体是蜕下的皮（非活体）
#   live_shedding = 活体，正在蜕皮/皮已翘起
#   non_shed     = 与蜕皮无关（卵、普通活体等，文字里的 shed 指棚屋）
ANCHOR_TRUTH: dict[str, dict[str, str]] = {
    "368596742.jpg": {
        "group": "shed_skin",
        "note": "手掌上的透明蜕皮碎片",
        "text": "Just a shed skin I thought was interesting",
    },
    "279625620.jpg": {
        "group": "shed_skin",
        "note": "绿叶上一整条白色蜕下的皮",
        "text": "what's shedding its skin up here",
    },
    "23730542.jpg": {
        "group": "shed_skin",
        "note": "树干上一段白色蜕皮",
        "text": "Shed gecko skin",
    },
    "2702522.jpg": {
        "group": "shed_skin",
        "note": "手指间的半透明蜕皮",
        "text": "shed skin",
    },
    "170621753.jpg": {
        "group": "live_shedding",
        "note": "活体，背上有翘起的白色旧皮",
        "text": "Tiny gecko ... Looks to be shedding skin",
    },
    "223934448.jpg": {
        "group": "live_shedding",
        "note": "活体，体色发暗/发灰，文字称 in shed",
        "text": "In shed",
    },
    "337269829.jpg": {
        "group": "non_shed",
        "note": "木缝里的壁虎卵（shed 指棚屋）",
        "text": "Mummified gecko and bark scorpion shed for scale",
    },
    "195243195.jpg": {
        "group": "non_shed",
        "note": "手里的单枚卵（shed 指棚屋）",
        "text": "They fell out of a box in the shed ...",
    },
    "45597176.jpg": {
        "group": "non_shed",
        "note": "硬币旁的干瘪卵（shed 指棚屋）",
        "text": "Old dried up eggs ... in an outside shed",
    },
    "21094284.jpg": {
        "group": "non_shed",
        "note": "砂石地上的活体，无蜕皮迹象",
        "text": "One was on a wall and the other in our shed",
    },
}


# ---------------------------------------------------------------------------
# 输出解析
# ---------------------------------------------------------------------------


@dataclass
class Verdict:
    """一次判读的结构化结果。"""

    label: str
    confidence: float
    reason: str
    parsed: bool
    raw: str = field(default="", repr=False)


def _coerce_confidence(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        number = float(value)
    elif isinstance(value, str):
        text = value.strip().replace("%", "")
        try:
            number = float(text)
        except ValueError:
            return None
        if value.strip().endswith("%"):
            number /= 100.0
    else:
        return None
    if number > 1.0 and number <= 100.0:
        # 模型偶尔写成 85 表示 85%
        number /= 100.0
    if number < 0.0 or number > 1.0:
        return None
    return round(number, 4)


def _strip_code_fence(text: str) -> str:
    cleaned = text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


def parse_verdict(raw: str) -> Verdict:
    """把模型输出解析成 Verdict；解析失败时降级为 unclear/0，不抛异常。"""
    cleaned = _strip_code_fence(raw)
    payload: dict[str, Any] | None = None
    match = re.search(r"\{.*\}", cleaned, flags=re.S)
    if match:
        try:
            candidate = json.loads(match.group(0))
        except json.JSONDecodeError:
            candidate = None
        if isinstance(candidate, dict):
            payload = candidate

    label: str | None = None
    confidence: float | None = None
    reason = ""

    if payload is not None:
        raw_label = str(payload.get("label", "")).strip().lower()
        raw_label = re.sub(r"[\s\"'`。，,.]", "", raw_label)
        aliases = {
            "normal": "normal",
            "normal状态": "normal",
            "opaque": "opaque",
            "蒙白": "opaque",
            "蒙白期": "opaque",
            "shedding": "shedding",
            "shed": "shedding",
            "蜕皮": "shedding",
            "unclear": "unclear",
            "看不清": "unclear",
            "unknown": "unclear",
        }
        label = aliases.get(raw_label)
        if label is None:
            for key, value in aliases.items():
                if key in raw_label:
                    label = value
                    break
        confidence = _coerce_confidence(payload.get("confidence"))
        reason = str(payload.get("reason") or "").strip()

    if label is None:
        # JSON 坏了，退回关键词扫描（以最先出现的标签为准）
        lowered = cleaned.lower()
        hits = [(lowered.find(name), name) for name in LABELS if name in lowered]
        if hits:
            label = min(hits)[1]

    if label is None:
        label = "unclear"

    if confidence is None:
        confidence = 0.0

    if not reason:
        reason = "模型未给出理由"

    reason = re.sub(r"\s+", " ", reason).strip()
    if len(reason) > 40:
        reason = reason[:40]

    return Verdict(
        label=label,
        confidence=confidence,
        reason=reason,
        parsed=payload is not None,
        raw=raw,
    )


# ---------------------------------------------------------------------------
# 模型推理
# ---------------------------------------------------------------------------


def _load_image(path: Path) -> Any:
    from PIL import Image

    with Image.open(path) as image:
        return image.convert("RGB")


def load_model(model_id: str) -> tuple[Any, Any, float]:
    """加载模型与 processor，返回 (model, processor, 加载秒数)。

    不用 device_map：项目 venv 没装 accelerate，先按默认精度加载再 .to(cuda)。
    """
    import torch
    from transformers import AutoModelForImageTextToText, AutoProcessor

    started = time.perf_counter()
    processor = AutoProcessor.from_pretrained(model_id)
    model = AutoModelForImageTextToText.from_pretrained(
        model_id,
        dtype=torch.bfloat16,
        attn_implementation="sdpa",
    )
    model.to("cuda:0")
    model.eval()
    elapsed = time.perf_counter() - started
    return model, processor, elapsed


def generate_one(model: Any, processor: Any, image: Any, prompt: str) -> str:
    """单图单问，返回模型原始文本。"""
    import torch

    messages = [
        {
            "role": "user",
            "content": [
                {"type": "image", "image": image},
                {"type": "text", "text": prompt},
            ],
        }
    ]
    chat = processor.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
    inputs = processor(text=[chat], images=[image], padding=True, return_tensors="pt")
    inputs = {
        key: (
            value.to(model.device, dtype=model.dtype)
            if value.is_floating_point()
            else value.to(model.device)
        )
        for key, value in inputs.items()
    }
    prompt_length = inputs["input_ids"].shape[1]
    with torch.inference_mode():
        output = model.generate(**inputs, max_new_tokens=128, do_sample=False)
    generated = output[:, prompt_length:]
    return processor.batch_decode(generated, skip_special_tokens=True)[0].strip()


@dataclass
class RunResult:
    """一遍运行的元数据。"""

    run: int
    image_count: int
    load_seconds: float
    total_seconds: float
    generate_seconds: list[float]
    peak_allocated_gb: float
    peak_reserved_gb: float
    parse_failures: int
    model_id: str


def run_set(
    *,
    run: int,
    image_dir: Path,
    out_csv: Path,
    model: Any,
    processor: Any,
    load_seconds: float,
    prompt: str,
    model_id: str,
    limit: int | None,
    raw_jsonl: Path | None,
) -> RunResult:
    """对目录内 *.jpg 逐张判读并写 CSV（含每行 reason 与 seconds）。"""
    import torch

    files = sorted(path for path in image_dir.glob("*.jpg") if path.name != "reference_sheet.jpg")
    if limit is not None:
        files = files[:limit]
    if not files:
        raise SystemExit(f"没有找到 jpg：{image_dir}")

    out_csv.parent.mkdir(parents=True, exist_ok=True)
    raw_handle = raw_jsonl.open("w", encoding="utf-8") if raw_jsonl else None
    seconds: list[float] = []
    parse_failures = 0
    torch.cuda.reset_peak_memory_stats()
    started = time.perf_counter()

    try:
        with out_csv.open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(CSV_HEADER)
            handle.flush()
            for index, path in enumerate(files, start=1):
                image = _load_image(path)
                tick = time.perf_counter()
                raw = generate_one(model, processor, image, prompt)
                elapsed = round(time.perf_counter() - tick, 3)
                verdict = parse_verdict(raw)
                if not verdict.parsed:
                    parse_failures += 1
                writer.writerow(
                    [
                        index,
                        path.name,
                        verdict.label,
                        f"{verdict.confidence:.2f}",
                        verdict.reason,
                        f"{elapsed:.2f}",
                    ]
                )
                handle.flush()
                seconds.append(elapsed)

                if raw_handle is not None:
                    raw_handle.write(
                        json.dumps(
                            {
                                "编号": index,
                                "文件": path.name,
                                "label": verdict.label,
                                "confidence": verdict.confidence,
                                "reason": verdict.reason,
                                "parsed": verdict.parsed,
                                "seconds": elapsed,
                                "raw": raw,
                            },
                            ensure_ascii=False,
                        )
                        + "\n"
                    )
                    raw_handle.flush()

                print(
                    f"[run{run}] {index:>3}/{len(files)} {path.name} -> "
                    f"{verdict.label:<8} {elapsed:.2f}s",
                    file=sys.stderr,
                )
    finally:
        if raw_handle is not None:
            raw_handle.close()

    total = time.perf_counter() - started
    peak_allocated = torch.cuda.max_memory_allocated() / 1024**3
    peak_reserved = torch.cuda.max_memory_reserved() / 1024**3
    return RunResult(
        run=run,
        image_count=len(files),
        load_seconds=round(load_seconds, 2),
        total_seconds=round(total, 2),
        generate_seconds=seconds,
        peak_allocated_gb=round(peak_allocated, 2),
        peak_reserved_gb=round(peak_reserved, 2),
        parse_failures=parse_failures,
        model_id=model_id,
    )


def write_run_meta(result: RunResult, out_path: Path, prompt_id: int, prompt: str) -> None:
    payload = {
        "run": result.run,
        "model": result.model_id,
        "prompt_id": prompt_id,
        "prompt": prompt,
        "image_count": result.image_count,
        "model_load_seconds": result.load_seconds,
        "total_seconds": result.total_seconds,
        "mean_seconds_per_image": round(statistics.fmean(result.generate_seconds), 3)
        if result.generate_seconds
        else None,
        "median_seconds_per_image": round(statistics.median(result.generate_seconds), 3)
        if result.generate_seconds
        else None,
        "peak_allocated_gb": result.peak_allocated_gb,
        "peak_reserved_gb": result.peak_reserved_gb,
        "parse_failures": result.parse_failures,
    }
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


# ---------------------------------------------------------------------------
# 统计
# ---------------------------------------------------------------------------


def load_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def fleiss_kappa(rows: list[tuple[str, ...]]) -> float | None:
    """Fleiss' kappa，rows 为每张图在各 rater 下的标签。"""
    if not rows:
        return None
    raters = len(rows[0])
    categories = sorted({label for row in rows for label in row})
    counts = {category: [0] * len(rows) for category in categories}
    for index, row in enumerate(rows):
        for label in row:
            counts[label][index] += 1
    total = len(rows) * raters
    p_i = []
    for index in range(len(rows)):
        numerator = sum(counts[category][index] ** 2 for category in categories) - raters
        p_i.append(numerator / (raters * (raters - 1)))
    p_bar = sum(p_i) / len(p_i)
    p_e = sum((sum(counts[category]) / total) ** 2 for category in categories)
    if p_e >= 1.0:
        return None
    return round((p_bar - p_e) / (1 - p_e), 4)


def consistency_report(out_dir: Path) -> dict[str, Any]:
    run_files = [out_dir / f"results_run{index}.csv" for index in (1, 2, 3)]
    missing = [str(path) for path in run_files if not path.exists()]
    if missing:
        raise SystemExit(f"缺少结果文件：{missing}")

    runs = []
    for path in run_files:
        rows = load_csv(path)
        runs.append({row["文件"]: row for row in rows})

    files = [row["文件"] for row in load_csv(run_files[0])]
    per_file = []
    rows_for_kappa: list[tuple[str, ...]] = []
    for name in files:
        labels = tuple(runs[index][name]["label"] for index in range(3))
        rows_for_kappa.append(labels)
        per_file.append({"文件": name, "labels": list(labels), "agree": len(set(labels)) == 1})

    all_agree = sum(1 for item in per_file if item["agree"])
    pairwise = {}
    for left, right in ((0, 1), (0, 2), (1, 2)):
        same = sum(1 for name in files if runs[left][name]["label"] == runs[right][name]["label"])
        pairwise[f"run{left + 1}-run{right + 1}"] = round(same / len(files), 4)

    opaque_candidates = [
        name for name in files if any(runs[index][name]["label"] == "opaque" for index in range(3))
    ]
    opaque_all_three = [
        name
        for name in opaque_candidates
        if all(runs[index][name]["label"] == "opaque" for index in range(3))
    ]

    label_distribution = {}
    for index, name in enumerate(f"run{number}" for number in (1, 2, 3)):
        label_distribution[name] = dict(Counter(runs[index][f]["label"] for f in files))

    per_file_csv = out_dir / "consistency.csv"
    with per_file_csv.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(("文件", "run1_label", "run2_label", "run3_label", "三遍一致"))
        for item in per_file:
            writer.writerow((item["文件"], *item["labels"], "y" if item["agree"] else "n"))

    return {
        "image_count": len(files),
        "all_three_agree": all_agree,
        "all_three_agree_rate": round(all_agree / len(files), 4),
        "pairwise_agreement": pairwise,
        "fleiss_kappa": fleiss_kappa(rows_for_kappa),
        "opaque_any_count": len(opaque_candidates),
        "opaque_all_three_count": len(opaque_all_three),
        "opaque_all_three_rate": round(len(opaque_all_three) / len(opaque_candidates), 4)
        if opaque_candidates
        else None,
        "label_distribution": label_distribution,
        "disagreements": [item for item in per_file if not item["agree"]],
        "consistency_csv": str(per_file_csv.relative_to(ROOT)),
    }


def anchor_report(out_dir: Path) -> dict[str, Any]:
    """锚点判读 vs 人工地面对照，统计误判。"""
    runs = []
    for index in (1, 2, 3):
        path = out_dir / f"anchor_run{index}.csv"
        if not path.exists():
            raise SystemExit(f"缺少锚点结果：{path}")
        runs.append({row["文件"]: row for row in load_csv(path)})

    files = list(ANCHOR_TRUTH)
    rows = []
    for name in files:
        truth = ANCHOR_TRUTH[name]
        labels = [runs[index][name]["label"] for index in range(3)]
        verdicts = [runs[index][name] for index in range(3)]
        rows.append(
            {
                "文件": name,
                "group": truth["group"],
                "note": truth["note"],
                "run1": labels[0],
                "run2": labels[1],
                "run3": labels[2],
                "run1_reason": verdicts[0]["reason"],
                "run2_reason": verdicts[1]["reason"],
                "run3_reason": verdicts[2]["reason"],
            }
        )

    comparison_csv = out_dir / "anchor_comparison.csv"
    with comparison_csv.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    def summarize(predicate: str, expected: set[str]) -> dict[str, Any]:
        subset = [row for row in rows if row["group"] == predicate]
        errors = [
            row
            for row in subset
            for run_name in ("run1", "run2", "run3")
            if row[run_name] not in expected
        ]
        return {
            "group": predicate,
            "images": len(subset),
            "expected": sorted(expected),
            "runs": 3,
            "error_count": len(errors),
            "error_rate": round(len(errors) / (len(subset) * 3), 4) if subset else None,
            "errors": [
                {
                    "文件": row["文件"],
                    "run": run_name,
                    "label": row[run_name],
                    "reason": row[f"{run_name}_reason"],
                }
                for row in subset
                for run_name in ("run1", "run2", "run3")
                if row[run_name] not in expected
            ],
        }

    shed_skin = summarize("shed_skin", {"shedding"})
    live_shedding = summarize("live_shedding", {"shedding", "opaque"})
    non_shed = summarize("non_shed", {"normal", "unclear"})

    # 核心指标：把「蜕下的皮」判成蒙白（opaque）的次数
    shed_as_opaque = [
        {"文件": row["文件"], "run": run_name}
        for row in rows
        if row["group"] == "shed_skin"
        for run_name in ("run1", "run2", "run3")
        if row[run_name] == "opaque"
    ]
    # 非蜕皮图被判成蒙白（误报）
    non_shed_as_opaque = [
        {"文件": row["文件"], "run": run_name}
        for row in rows
        if row["group"] == "non_shed"
        for run_name in ("run1", "run2", "run3")
        if row[run_name] == "opaque"
    ]

    return {
        "anchor_count": len(files),
        "shed_skin": shed_skin,
        "live_shedding": live_shedding,
        "non_shed": non_shed,
        "shed_skin_as_opaque": shed_as_opaque,
        "shed_skin_as_opaque_count": len(shed_as_opaque),
        "non_shed_as_opaque": non_shed_as_opaque,
        "non_shed_as_opaque_count": len(non_shed_as_opaque),
        "comparison_csv": str(comparison_csv.relative_to(ROOT)),
        "rows": rows,
    }


# ---------------------------------------------------------------------------
# 汇总报告
# ---------------------------------------------------------------------------


def _format_pct(value: float | None) -> str:
    return "-" if value is None else f"{value * 100:.1f}%"


def write_markdown(
    out_dir: Path,
    consistency: dict[str, Any],
    anchors: dict[str, Any],
    metas: dict[int, dict[str, Any]],
) -> Path:
    """把关键数字写成中文报告，供人工复核与选型引用。"""
    lines: list[str] = []
    lines.append("# B 路：本地 VLM 判读蒙白期（Qwen2.5-VL-3B-Instruct）")
    lines.append("")
    lines.append("> 本报告由 `server/scripts/vlm_opaque.py report` 自动生成；")
    lines.append("> VLM 输出只作人工复核的第二意见，不作权威结论。")
    lines.append("")

    lines.append("## 1. 运行环境与模型")
    lines.append("")
    model_id = next(iter(metas.values()))["model"] if metas else DEFAULT_MODEL
    lines.append(f"- 模型：`{model_id}`，bf16，`attn_implementation=sdpa`，加载后 `.to(cuda:0)`")
    lines.append("- 显卡：RTX 5070 12GB（torch 2.14.1+cu130）")
    lines.append(
        "- 输入：`data/opaque_review/candidates/*.jpg` 120 张（iNat medium，最长边 ≤500px）"
    )
    lines.append(
        "- 输出：`data/opaque_review/vlm/`（results_run1/2/3.csv、consistency.csv、anchor_*.csv）"
    )
    lines.append("")

    lines.append("## 2. 耗时与显存")
    lines.append("")
    lines.append(
        "| 遍 | prompt | 图片数 | 模型加载 s | 总耗时 s | 单张中位 s | 单张均值 s | 显存峰值 GB |"
    )
    lines.append("|---|---|---|---|---|---|---|---|")
    for index in (1, 2, 3):
        meta = metas.get(index)
        if not meta:
            continue
        lines.append(
            f"| {index} | P{index} | {meta['image_count']} | {meta['model_load_seconds']} | "
            f"{meta['total_seconds']} | {meta['median_seconds_per_image']} | "
            f"{meta['mean_seconds_per_image']} | {meta['peak_reserved_gb']} |"
        )
    lines.append("")

    lines.append("## 3. 三遍一致性（同义 prompt）")
    lines.append("")
    lines.append(
        f"- 三遍标签完全一致：**{consistency['all_three_agree']}/{consistency['image_count']}**"
        f"（{_format_pct(consistency['all_three_agree_rate'])}）"
    )
    pairs = "，".join(
        f"{name} {_format_pct(value)}" for name, value in consistency["pairwise_agreement"].items()
    )
    lines.append(f"- 两两一致率：{pairs}")
    kappa = consistency["fleiss_kappa"]
    lines.append(f"- Fleiss' kappa：{'-' if kappa is None else kappa}")
    lines.append(
        f"- 至少一遍判 opaque 的图：{consistency['opaque_any_count']} 张，"
        f"其中三遍都判 opaque：{consistency['opaque_all_three_count']} 张"
        f"（{_format_pct(consistency['opaque_all_three_rate'])}）"
    )
    lines.append("")
    lines.append("| 标签 | run1 | run2 | run3 |")
    lines.append("|---|---|---|---|")
    for label in LABELS:
        run_keys = [f"run{index}" for index in (1, 2, 3)]
        counts = [consistency["label_distribution"].get(key, {}).get(label, 0) for key in run_keys]
        lines.append(f"| {label} | {counts[0]} | {counts[1]} | {counts[2]} |")
    lines.append("")
    if consistency["disagreements"]:
        lines.append("不一致的图（逐张）：")
        lines.append("")
        lines.append("| 文件 | run1 | run2 | run3 |")
        lines.append("|---|---|---|---|")
        for item in consistency["disagreements"]:
            labels = item["labels"]
            lines.append(f"| {item['文件']} | {labels[0]} | {labels[1]} | {labels[2]} |")
        lines.append("")
    else:
        lines.append("三遍之间没有标签不一致的图。")
        lines.append("")

    lines.append("## 4. 锚点检验（reference_inat 10 张）")
    lines.append("")
    lines.append("锚点图分三组（看图定组，不只看文字）：")
    lines.append("")
    lines.append("- `shed_skin`：画面主体是蜕下的皮（4 张）→ 应判 `shedding`")
    lines.append("- `live_shedding`：活体正在蜕皮/皮已翘起（2 张）→ `shedding` 或 `opaque` 均可")
    lines.append(
        "- `non_shed`：文字里的 shed 指棚屋，画面是卵或普通活体（4 张）→ 应判 `normal`/`unclear`"
    )
    lines.append("")
    lines.append("| 文件 | 分组 | 画面 | run1 | run2 | run3 |")
    lines.append("|---|---|---|---|---|---|")
    for row in anchors["rows"]:
        lines.append(
            f"| {row['文件']} | {row['group']} | {row['note']} | "
            f"{row['run1']} | {row['run2']} | {row['run3']} |"
        )
    lines.append("")
    lines.append(
        f"- 把「蜕下的皮」误判成 `opaque`：**{anchors['shed_skin_as_opaque_count']} 次**"
        f"（共 {anchors['shed_skin']['images'] * 3} 次判读）"
    )
    lines.append(
        f"- 把非蜕皮图误判成 `opaque`：**{anchors['non_shed_as_opaque_count']} 次**"
        f"（共 {anchors['non_shed']['images'] * 3} 次判读）"
    )
    lines.append("")
    lines.append("逐次判读理由见 `anchor_comparison.csv`。")
    lines.append("")

    report_path = out_dir / "report.md"
    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return report_path


# ---------------------------------------------------------------------------
# 自检
# ---------------------------------------------------------------------------


def _selftest() -> None:
    cases = [
        ('{"label": "opaque", "confidence": 0.82, "reason": "整体发白"}', "opaque", 0.82),
        (
            '```json\n{"label": "normal", "confidence": 85, "reason": "肤色正常"}\n```',
            "normal",
            0.85,
        ),
        (
            '判断结果：{"label": "shedding", "confidence": "0.7", "reason": "皮已翘起"}',
            "shedding",
            0.7,
        ),
        ('{"label": "unclear", "confidence": 0.3}', "unclear", 0.3),
        ('{"label": "蒙白期", "confidence": 0.9, "reason": "发灰"}', "opaque", 0.9),
        ("标签是 opaque 但 JSON 坏了", "opaque", 0.0),
        ("完全无法解析的输出", "unclear", 0.0),
    ]
    for raw, expected_label, expected_conf in cases:
        verdict = parse_verdict(raw)
        assert verdict.label == expected_label, (raw, verdict.label, expected_label)
        assert abs(verdict.confidence - expected_conf) < 1e-6, (raw, verdict.confidence)
        assert verdict.reason, raw
    print("selftest 通过：7 条解析用例", file=sys.stderr)


# ---------------------------------------------------------------------------
# 入口
# ---------------------------------------------------------------------------


def _parse_args(argv: Iterable[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="本地 VLM 判读蒙白期候选（B 路）")
    sub = parser.add_subparsers(dest="command", required=True)

    run_parser = sub.add_parser("run", help="对候选 120 张跑一遍")
    run_parser.add_argument(
        "--run", type=int, choices=(1, 2, 3), required=True, help="第几遍（对应同义 prompt）"
    )
    run_parser.add_argument("--model", default=DEFAULT_MODEL)
    run_parser.add_argument("--limit", type=int, default=None, help="只跑前 N 张（调试用）")
    run_parser.add_argument("--out-dir", type=Path, default=OUT_DIR)

    anchor_parser = sub.add_parser("anchor", help="对锚点 10 张跑一遍")
    anchor_parser.add_argument("--run", type=int, choices=(1, 2, 3), required=True)
    anchor_parser.add_argument("--model", default=DEFAULT_MODEL)
    anchor_parser.add_argument("--out-dir", type=Path, default=OUT_DIR)

    report_parser = sub.add_parser("report", help="汇总一致率与锚点对错")
    report_parser.add_argument("--out-dir", type=Path, default=OUT_DIR)

    sub.add_parser("selftest", help="只跑解析器自检，不加载模型")
    return parser.parse_args(list(argv) if argv is not None else None)


def main(argv: Iterable[str] | None = None) -> int:
    args = _parse_args(argv)
    if args.command == "selftest":
        _selftest()
        return 0

    if args.command == "report":
        out_dir: Path = args.out_dir
        consistency = consistency_report(out_dir)
        anchors = anchor_report(out_dir)
        metas: dict[int, dict[str, Any]] = {}
        for index in (1, 2, 3):
            meta_path = out_dir / f"meta_run{index}.json"
            if meta_path.exists():
                metas[index] = json.loads(meta_path.read_text(encoding="utf-8"))
        payload = {"consistency": consistency, "anchors": anchors, "metas": metas}
        report_json = out_dir / "report.json"
        report_json.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        markdown_path = write_markdown(out_dir, consistency, anchors, metas)
        print(
            json.dumps(
                {"report_json": str(report_json), "report_md": str(markdown_path)},
                ensure_ascii=False,
            )
        )
        return 0

    if args.command == "run":
        out_dir = args.out_dir
        out_dir.mkdir(parents=True, exist_ok=True)
        os.environ.setdefault("HF_HOME", str(ROOT / ".tmp" / "hf"))
        model, processor, load_seconds = load_model(args.model)
        prompt = PROMPTS[args.run]
        out_csv = out_dir / f"results_run{args.run}.csv"
        result = run_set(
            run=args.run,
            image_dir=CAND_DIR,
            out_csv=out_csv,
            model=model,
            processor=processor,
            load_seconds=load_seconds,
            prompt=prompt,
            model_id=args.model,
            limit=args.limit,
            raw_jsonl=out_dir / f"raw_run{args.run}.jsonl",
        )
        if args.run == 1 and args.limit is None:
            (out_dir / "results.csv").write_text(
                out_csv.read_text(encoding="utf-8-sig"), encoding="utf-8-sig"
            )
        write_run_meta(result, out_dir / f"meta_run{args.run}.json", args.run, prompt)
        print(
            f"完成 run{args.run}：{result.image_count} 张，"
            f"总耗时 {result.total_seconds}s，"
            f"单张中位 {statistics.median(result.generate_seconds):.2f}s，"
            f"显存峰值 {result.peak_reserved_gb}GB",
            file=sys.stderr,
        )
        return 0

    if args.command == "anchor":
        out_dir = args.out_dir
        out_dir.mkdir(parents=True, exist_ok=True)
        os.environ.setdefault("HF_HOME", str(ROOT / ".tmp" / "hf"))
        model, processor, load_seconds = load_model(args.model)
        prompt = PROMPTS[args.run]
        out_csv = out_dir / f"anchor_run{args.run}.csv"
        result = run_set(
            run=args.run,
            image_dir=REF_DIR,
            out_csv=out_csv,
            model=model,
            processor=processor,
            load_seconds=load_seconds,
            prompt=prompt,
            model_id=args.model,
            limit=None,
            raw_jsonl=out_dir / f"anchor_raw_run{args.run}.jsonl",
        )
        write_run_meta(result, out_dir / f"anchor_meta_run{args.run}.json", args.run, prompt)
        print(
            f"锚点完成 run{args.run}：{result.image_count} 张，{result.total_seconds}s",
            file=sys.stderr,
        )
        return 0

    raise SystemExit(f"未知命令：{args.command}")


if __name__ == "__main__":
    raise SystemExit(main())
