#!/usr/bin/env python3
"""Generate the original brand icon in Home Assistant's required sizes."""

import math
from pathlib import Path

from PIL import Image, ImageDraw


ROOT = Path(__file__).resolve().parents[2]
BRAND_DIR = ROOT / "custom_components" / "bayrol_poolmanager" / "brand"


def _draw_icon(size: int) -> Image.Image:
    """Draw a neutral pool and controller symbol on a transparent canvas."""
    scale = size / 512
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)

    def points(values: list[tuple[int, int]]) -> list[tuple[int, int]]:
        return [(round(x * scale), round(y * scale)) for x, y in values]

    navy = "#14324A"
    cyan = "#00A8C6"
    turquoise = "#00C7B7"
    white = "#FFFFFF"

    draw.ellipse(
        (24 * scale, 24 * scale, 488 * scale, 488 * scale),
        fill=navy,
    )

    line_width = max(1, round(26 * scale))
    wave_1 = points(
        [(70, 300), (130, 270), (190, 300), (250, 270), (310, 300),
         (370, 270), (442, 300)]
    )
    wave_2 = points(
        [(70, 362), (130, 332), (190, 362), (250, 332), (310, 362),
         (370, 332), (442, 362)]
    )
    draw.line(wave_1, fill=cyan, width=line_width, joint="curve")
    draw.line(wave_2, fill=turquoise, width=line_width, joint="curve")

    center = (256 * scale, 190 * scale)
    outer = 92 * scale
    inner = 45 * scale
    tooth_width = max(1, round(22 * scale))
    for angle in range(0, 360, 45):
        radians = math.radians(angle)
        x1 = center[0] + (outer - 8 * scale) * math.cos(radians)
        y1 = center[1] + (outer - 8 * scale) * math.sin(radians)
        x2 = center[0] + (outer + 18 * scale) * math.cos(radians)
        y2 = center[1] + (outer + 18 * scale) * math.sin(radians)
        draw.line((x1, y1, x2, y2), fill=white, width=tooth_width)

    draw.ellipse(
        (
            center[0] - outer,
            center[1] - outer,
            center[0] + outer,
            center[1] + outer,
        ),
        outline=white,
        width=max(1, round(24 * scale)),
    )
    draw.ellipse(
        (
            center[0] - inner,
            center[1] - inner,
            center[0] + inner,
            center[1] + inner,
        ),
        fill=navy,
        outline=white,
        width=max(1, round(18 * scale)),
    )
    return image


def main() -> None:
    """Write normal and high-density icons."""
    BRAND_DIR.mkdir(parents=True, exist_ok=True)
    _draw_icon(256).save(BRAND_DIR / "icon.png", optimize=True)
    _draw_icon(512).save(BRAND_DIR / "icon@2x.png", optimize=True)


if __name__ == "__main__":
    main()
