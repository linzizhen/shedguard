"""演示前排练：把一批图片跑过真实的「拍照查验」接口，打印状态与置信度。

用途有两个：
1. 上台前确认「这几张演示图模型判得对」，别在台上第一次见结果；
2. 演示后给观众看「同一套流水线、不同输入」的对照表。

用法（服务端已在 8010 运行）：

    .venv\\Scripts\\python.exe server\\scripts\\demo_check.py demo\\images\\*.jpg
    .venv\\Scripts\\python.exe server\\scripts\\demo_check.py --base-url <URL> a.jpg b.jpg

不写文件、不改数据库里的演示账号（每次新建一个匿名账号，跑完即弃）。
"""

from __future__ import annotations

import argparse
import glob
import mimetypes
import sys
from pathlib import Path

import httpx

STATE_LABELS = {
    "shedding": "正在蜕皮",
    "opaque": "蒙白（快蜕皮）",
    "normal": "未见蜕皮",
    "unknown": "看不清",
}

QUALITY_LABELS = {
    None: "",
    "too_blurry": "太糊",
    "too_dark": "太暗",
    "overexposed": "过曝",
    "no_subject": "没找到守宫",
}

HEADLINES = {
    "shedding": "它正在蜕皮",
    "opaque": "它可能快蜕皮了",
    "normal": "看起来还没到蜕皮",
    "unknown": "这张没看清",
}


def _headline(state: str, quality: str | None) -> str:
    """结论由状态推导，不依赖接口返回——接口只回状态码，文案在 App 侧。"""
    if quality:
        return f"看不清（{QUALITY_LABELS.get(quality, quality)}）"
    return HEADLINES.get(state, state)


def _expand(patterns: list[str]) -> list[Path]:
    files: list[Path] = []
    for pattern in patterns:
        matched = [Path(item) for item in glob.glob(pattern)]
        files.extend(matched if matched else [Path(pattern)])
    return [path for path in files if path.is_file()]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="演示图排练：跑真实 check-photo 接口")
    parser.add_argument("images", nargs="+", help="图片路径或通配符")
    parser.add_argument("--base-url", default="http://127.0.0.1:8010")
    parser.add_argument("--pet-name", default="演示守宫")
    args = parser.parse_args(argv)

    files = _expand(args.images)
    if not files:
        print("没有找到图片", file=sys.stderr)
        return 2

    with httpx.Client(base_url=args.base_url, timeout=60.0) as client:
        register = client.post("/api/v1/users/anonymous")
        register.raise_for_status()
        token = register.json()["token"]
        headers = {"Authorization": f"Bearer {token}"}

        pet = client.post("/api/v1/pets", headers=headers, json={"name": args.pet_name})
        pet.raise_for_status()
        pet_id = pet.json()["id"]

        print(f"服务：{args.base_url}    图片：{len(files)} 张\n")
        header = f"{'文件':<34}{'判定':<10}{'把握':>6}  {'质量问题':<10}结论"
        print(header)
        print("-" * len(header) * 2)

        failures = 0
        for path in files:
            mime = mimetypes.guess_type(path.name)[0] or "image/jpeg"
            with path.open("rb") as handle:
                response = client.post(
                    f"/api/v1/pets/{pet_id}/check-photo",
                    headers=headers,
                    files={"file": (path.name, handle.read(), mime)},
                )
            if response.status_code != 200:
                failures += 1
                print(f"{path.name:<34}HTTP {response.status_code}  {response.text[:80]}")
                continue
            body = response.json()
            state = str(body.get("state", "unknown"))
            confidence = body.get("confidence")
            quality = body.get("quality_reason")
            confidence_text = f"{confidence * 100:.0f}%" if isinstance(confidence, float) else "—"
            print(
                f"{path.name[:33]:<34}{STATE_LABELS.get(state, state):<10}"
                f"{confidence_text:>6}  {QUALITY_LABELS.get(quality, quality or ''):<10}"
                f"{_headline(state, quality)}"
            )

        print()
        if failures:
            print(f"有 {failures} 张请求失败，先排查服务端日志。")
            return 1
        print("全部完成。上台前请确认上面每一行的判定都符合预期。")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
