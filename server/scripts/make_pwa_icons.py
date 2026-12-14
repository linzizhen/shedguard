"""生成 PWA 图标（192 / 512 / maskable 512）到 app/public/assets/。

为什么要脚本而不是手放图片：
- 尺寸必须精确，否则浏览器会拒绝 manifest 里的图标；
- maskable 图标要求主体落在中心 80% 的安全区内，否则 Android 会裁掉边缘；
- 以后换图标只需重跑，不用记三个尺寸。

用法：.venv\\Scripts\\python.exe server\\scripts\\make_pwa_icons.py
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image

REPO = Path(__file__).resolve().parents[2]
SOURCE = REPO / "app" / "assets" / "icon.png"
TARGET = REPO / "app" / "public" / "assets"
BACKGROUND = (251, 249, 246)  # #FBF9F6，与 --background 一致


def _icon(source: Image.Image, size: int, *, maskable: bool) -> Image.Image:
    canvas = Image.new("RGBA", (size, size), (*BACKGROUND, 255))
    if maskable:
        # 安全区：内容只占中心 80%，四周留背景，避免被裁成圆形时切到主体。
        inner = int(size * 0.8)
        art = source.copy()
        art.thumbnail((inner, inner), Image.LANCZOS)
        offset = ((size - art.width) // 2, (size - art.height) // 2)
    else:
        art = source.copy()
        art.thumbnail((size, size), Image.LANCZOS)
        offset = ((size - art.width) // 2, (size - art.height) // 2)
    if art.mode == "RGBA":
        canvas.alpha_composite(art, offset)
    else:
        canvas.paste(art, offset)
    return canvas.convert("RGB")


def main() -> int:
    source = Image.open(SOURCE)
    TARGET.mkdir(parents=True, exist_ok=True)
    for name, size, maskable in [
        ("icon-192.png", 192, False),
        ("icon-512.png", 512, False),
        ("icon-maskable-512.png", 512, True),
    ]:
        path = TARGET / name
        _icon(source, size, maskable=maskable).save(path, "PNG")
        print(f"{path.name}: {path.stat().st_size // 1024} KB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
