from __future__ import annotations

import sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

out_dir = Path(sys.argv[1])
out_dir.mkdir(parents=True, exist_ok=True)


def draw_icon(size: int) -> Image.Image:
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    pad = int(size * 0.06)
    radius = int(size * 0.22)
    # Espresso dark rounded square background
    draw.rounded_rectangle(
        [pad, pad, size - pad, size - pad],
        radius=radius,
        fill=(24, 20, 18, 255),
        outline=(212, 150, 83, 180),
        width=max(1, size // 64),
    )

    # Warm amber inner border glow
    inner_pad = int(size * 0.14)
    inner_radius = int(size * 0.16)
    draw.rounded_rectangle(
        [inner_pad, inner_pad, size - inner_pad, size - inner_pad],
        radius=inner_radius,
        outline=(212, 150, 83, 70),
        width=max(1, size // 128),
    )

    # Bold "H" monogram drawn cleanly with geometry (no font dependency)
    bar_w = max(2, int(size * 0.12))
    bar_h = int(size * 0.48)
    cross_h = max(2, int(size * 0.10))
    top_y = (size - bar_h) // 2
    left_x = int(size * 0.28)
    right_x = size - left_x - bar_w
    mid_y = (size - cross_h) // 2

    amber = (212, 150, 83, 255)
    cream = (245, 239, 230, 255)
    draw.rounded_rectangle([left_x, top_y, left_x + bar_w, top_y + bar_h], radius=max(1, bar_w // 5), fill=cream)
    draw.rounded_rectangle([right_x, top_y, right_x + bar_w, top_y + bar_h], radius=max(1, bar_w // 5), fill=cream)
    draw.rectangle([left_x + bar_w // 2, mid_y, right_x + bar_w // 2, mid_y + cross_h], fill=amber)
    return img


base_1024 = draw_icon(1024)
sizes = [
    ("icon_16x16.png", 16),
    ("icon_16x16@2x.png", 32),
    ("icon_32x32.png", 32),
    ("icon_32x32@2x.png", 64),
    ("icon_128x128.png", 128),
    ("icon_128x128@2x.png", 256),
    ("icon_256x256.png", 256),
    ("icon_256x256@2x.png", 512),
    ("icon_512x512.png", 512),
    ("icon_512x512@2x.png", 1024),
]
for name, sz in sizes:
    resized = base_1024.resize((sz, sz), Image.Resampling.LANCZOS)
    resized.save(out_dir / name, format="PNG")
