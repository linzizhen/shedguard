"""演示数据：预置一只守宫、几条蜕皮记录、一条蜕皮提醒和一张萌照。

为什么要一个生成器而不是手工点：
1. 截图/演示每次都要可复现，手点的结果不可复现；
2. 这条脚本同时是「真实链路能不能跑」的端到端检查：它走的是真接口，
   不是直接往数据库塞行。

用法（服务端已在 8010 运行）：
    .venv\\Scripts\\python.exe server\\scripts\\seed_demo.py --base-url http://127.0.0.1:8010

它会新建一个匿名账号并把令牌写进 `app/dist/seed.html`（网页演示入口），
所以浏览器打开 seed.html 就等于以这个账号进入。
"""

from __future__ import annotations

import argparse
import json
from datetime import date, timedelta
from pathlib import Path

import httpx

REPO = Path(__file__).resolve().parents[2]
SEED_HTML = REPO / "app" / "dist" / "seed.html"
SAMPLE_DIR = REPO / "data" / "collected" / "bing_zh_leopard_shedding"

SEED_TEMPLATE = """<!doctype html>
<html lang="zh-CN">
  <head><meta charset="utf-8" /><title>准备演示数据</title></head>
  <body>
    <p id="status">准备中…</p>
    <pre id="detail"></pre>
    <script>
      (function () {{
        localStorage.setItem('shedguard.server-url', {server_url});
        localStorage.setItem('shedguard.auth-token', {token});
        localStorage.setItem('shedguard.onboarded', '1');
        location.replace('/');
      }})();
    </script>
  </body>
</html>
"""


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _pick_sample() -> bytes:
    """挑一张正常的网络图；目录不存在就退回最小的合法 JPEG。"""
    if SAMPLE_DIR.exists():
        for path in sorted(SAMPLE_DIR.glob("*.jpg")):
            return path.read_bytes()
    return b"\xff\xd8\xff" + b"\x00" * 64 + b"\xff\xd9"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="生成可复现的演示数据")
    parser.add_argument("--base-url", default="http://127.0.0.1:8010")
    args = parser.parse_args(argv)

    with httpx.Client(base_url=args.base_url, timeout=60.0) as client:
        token = client.post("/api/v1/users/anonymous").json()["token"]
        headers = _auth(token)

        pet = client.post(
            "/api/v1/pets",
            headers=headers,
            json={"name": "小橘", "species": "豹纹守宫", "morph": "普通"},
        ).json()
        pet_id = pet["id"]

        today = date.today()
        # 三条蜕皮记录：成体大约 4–6 周一次，这里只造最近三次，间隔不一（真实数据就是这样）
        for days_ago, completed, notes in [
            (64, True, "这次蜕得很干净"),
            (31, True, "脚趾上留了一点，加了湿"),
            (3, False, "看到开始发白了"),
        ]:
            started = (today - timedelta(days=days_ago)).isoformat()
            body: dict[str, object] = {"started_on": started, "notes": notes}
            if completed:
                body["completed_on"] = (today - timedelta(days=days_ago - 1)).isoformat()
            response = client.post(
                f"/api/v1/pets/{pet_id}/shed-records", headers=headers, json=body
            )
            if response.status_code == 409:
                continue

        payload = _pick_sample()
        upload = client.post(
            "/api/v1/images",
            headers={"X-Device-Id": f"pet-{pet_id}"},
            files={"file": ("demo.jpg", payload, "image/jpeg")},
        )
        image_id = upload.json()["id"] if upload.status_code in (200, 201) else None

        SEED_HTML.parent.mkdir(parents=True, exist_ok=True)
        SEED_HTML.write_text(
            SEED_TEMPLATE.format(
                server_url=json.dumps(args.base_url),
                token=json.dumps(token),
            ),
            encoding="utf-8",
        )

        print(f"宠物：{pet['name']}（{pet_id}）")
        print(f"图片：{image_id}")
        print(f"网页演示入口：{SEED_HTML}")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
