"""给 expo export 生成的 index.html 补 PWA 需要的 <head> 标签。

为什么需要这一步：Expo 的静态导出只写 theme-color 与 favicon，
不会自动注入 manifest 链接与 iOS 的 apple-* 标签，而没有它们
「添加到主屏幕」在 Android/iOS 上都不会生效。

做法：幂等（重复跑不会重复插入），只改 app/dist/index.html。
用法：在 `npx expo export --platform web` 之后运行
    .venv\\Scripts\\python.exe server\\scripts\\inject_pwa_head.py
"""

from __future__ import annotations

from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
INDEX = REPO / "app" / "dist" / "index.html"

MARKER = "<!-- pwa-head -->"
TAGS = (
    MARKER,
    '<link rel="manifest" href="/manifest.webmanifest"/>',
    '<meta name="apple-mobile-web-app-capable" content="yes"/>',
    '<meta name="apple-mobile-web-app-status-bar-style" content="default"/>',
    '<meta name="apple-mobile-web-app-title" content="ShedGuard"/>',
    '<link rel="apple-touch-icon" href="/assets/icon-192.png"/>',
)


def inject(index: Path = INDEX) -> bool:
    """插入标签；已存在则不动。返回是否发生了修改。"""
    if not index.is_file():
        msg = f"找不到 {index}：先跑 expo export"
        raise SystemExit(msg)
    html = index.read_text(encoding="utf-8")
    if MARKER in html:
        return False
    block = "\n".join(TAGS)
    # 插在 </head> 之前，保持顺序稳定。
    html = html.replace("</head>", block + "\n</head>", 1)
    index.write_text(html, encoding="utf-8")
    return True


def main() -> int:
    changed = inject()
    print("已注入 PWA head 标签" if changed else "已存在，未修改")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
