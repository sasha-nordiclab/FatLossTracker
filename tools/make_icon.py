#!/usr/bin/env python3
"""Рисует иконку приложения: assets/icon.png (1024 px) и assets/icon.icns.

Нужен Pillow (есть в окружении сборки) и системная утилита iconutil.
Готовые файлы лежат в репозитории, запускать нужно только при смене иконки.
"""
from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw

ASSETS = Path(__file__).resolve().parent.parent / "assets"
S = 4            # сглаживание: рисуем в 4 раза крупнее
N = 1024 * S


def px(v: float) -> int:
    return round(v * S)


def main() -> None:
    # фон: вертикальный градиент в скруглённом квадрате (поля как у иконок macOS)
    grad = Image.new("RGB", (1, N))
    top, bottom = (58, 141, 232), (22, 82, 170)
    for y in range(N):
        t = y / (N - 1)
        grad.putpixel((0, y), tuple(round(a + (b - a) * t) for a, b in zip(top, bottom)))
    grad = grad.resize((N, N))
    mask = Image.new("L", (N, N), 0)
    ImageDraw.Draw(mask).rounded_rectangle((px(100), px(100), px(924), px(924)), radius=px(185), fill=255)
    img = Image.new("RGBA", (N, N), (0, 0, 0, 0))
    img.paste(grad, (0, 0), mask)
    d = ImageDraw.Draw(img)

    # четыре недельных столбика — средний вес снижается от недели к неделе
    base, left, width, gap = 760, 232, 116, 32
    heights = (440, 372, 316, 268)
    for i, h in enumerate(heights):
        x = left + i * (width + gap)
        d.rounded_rectangle((px(x), px(base - h), px(x + width), px(base)), radius=px(22), fill=(255, 255, 255, 235))
        d.rectangle((px(x), px(base - 30), px(x + width), px(base)), fill=(255, 255, 255, 235))

    # линия тренда с точками взвешиваний
    pts = [(left + i * (width + gap) + width / 2, base - h - 78) for i, h in enumerate(heights)]
    orange = (255, 138, 61, 255)
    d.line([(px(x), px(y)) for x, y in pts], fill=orange, width=px(26), joint="curve")
    for x, y in pts:
        d.ellipse((px(x - 30), px(y - 30), px(x + 30), px(y + 30)), fill=(255, 255, 255, 255))
        d.ellipse((px(x - 19), px(y - 19), px(x + 19), px(y + 19)), fill=orange)

    img = img.resize((1024, 1024), Image.LANCZOS)
    ASSETS.mkdir(exist_ok=True)
    img.save(ASSETS / "icon.png")

    with tempfile.TemporaryDirectory() as tmp:
        iconset = Path(tmp) / "icon.iconset"
        iconset.mkdir()
        for size in (16, 32, 128, 256, 512):
            img.resize((size, size), Image.LANCZOS).save(iconset / f"icon_{size}x{size}.png")
            img.resize((size * 2, size * 2), Image.LANCZOS).save(iconset / f"icon_{size}x{size}@2x.png")
        subprocess.run(["iconutil", "-c", "icns", str(iconset), "-o", str(ASSETS / "icon.icns")], check=True)
    print("готово:", ASSETS / "icon.png", ASSETS / "icon.icns")


if __name__ == "__main__":
    main()
