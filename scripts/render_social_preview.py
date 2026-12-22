#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Render the 1280x640 four-pillar social preview card (docs/assets/social-preview.png).

Usage: python3 scripts/render_social_preview.py [--out docs/assets/social-preview.png]
Requires Pillow. Output is a flat RGB PNG with no metadata chunks.
"""
from __future__ import annotations

import argparse
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

W, H = 1280, 640
BG, PANEL, BORDER = (15, 23, 42), (30, 41, 59), (51, 65, 85)
TEXT, MUTED, ACCENT = (241, 245, 249), (148, 163, 184), (96, 165, 250)
PILLAR_COLORS = ((96, 165, 250), (52, 211, 153), (251, 191, 36), (192, 132, 252))
SANS = "/usr/share/fonts/google-noto/NotoSans-Regular.ttf"
SANS_BOLD = "/usr/share/fonts/google-noto/NotoSans-Bold.ttf"
MONO_BOLD = "/usr/share/fonts/google-noto/NotoSansMono-Bold.ttf"

PILLARS = (
    ("01", "Remote Bridge & Leases", "Per-chat nxl_ leases, Passkeys, IDE steering"),
    ("02", "Wave & Session Guardrails", "Numbered handoffs, clean seams, Efficiency"),
    ("03", "Zero-Pool API Audit & Plan", "Read-only review, visual QA & plan on API"),
    ("04", "6-Tab Cockpit & Client Billing", "Analytics, Billing Metrics, Docs, Git Tree, 5h/7d pacers"),
)
PILLS = (
    "28 MCP Tools · 3 Skills · 13 Agents",
    "Passkeys & 1:1:1 Leases",
    "API Review, Audit & Plan",
    "4-Tab Settings & Notifications",
)


def font(path: str, size: int) -> ImageFont.FreeTypeFont:
    try:
        return ImageFont.truetype(path, size)
    except OSError:
        return ImageFont.load_default()


def wrap(draw: ImageDraw.ImageDraw, text: str, fnt: ImageFont.FreeTypeFont, width: int) -> list[str]:
    lines: list[str] = []
    cur = ""
    for word in text.split():
        trial = f"{cur} {word}".strip()
        if draw.textlength(trial, font=fnt) <= width:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def draw_left(draw: ImageDraw.ImageDraw) -> None:
    draw.text((56, 56), "AGY-NEXUS MCP", font=font(MONO_BOLD, 22), fill=ACCENT)
    y = 100
    for line in ("Steer your coding", "workstation from Gemini"):
        draw.text((56, y), line, font=font(SANS_BOLD, 44), fill=TEXT)
        y += 56
    sub = "Remote control, wave guardrails, API code review, and 6-tab Git + client billing in one calm studio."
    for line in wrap(draw, sub, font(SANS, 22), 520):
        draw.text((56, y + 8), line, font=font(SANS, 22), fill=MUTED)
        y += 30
    y += 34
    pill_font = font(SANS_BOLD, 18)
    for i, label in enumerate(PILLS):
        tw = int(draw.textlength(label, font=pill_font))
        draw.rounded_rectangle((56, y, 56 + tw + 48, y + 36), radius=18, fill=PANEL, outline=BORDER, width=1)
        draw.ellipse((68, y + 14, 76, y + 22), fill=PILLAR_COLORS[i % 4])
        draw.text((86, y + 6), label, font=pill_font, fill=TEXT)
        y += 46
    draw.text((56, H - 54), "v5.5.0 · AGPL-3.0 · projects.oaworkbench.org/agy-nexus-mcp", font=font(SANS, 16), fill=MUTED)


def draw_bento(draw: ImageDraw.ImageDraw) -> None:
    x0, y0, gap = 640, 56, 20
    cw, ch = (W - 56 - x0 - gap) // 2, (H - 112 - gap) // 2
    for i, (num, title, blurb) in enumerate(PILLARS):
        cx = x0 + (i % 2) * (cw + gap)
        cy = y0 + (i // 2) * (ch + gap)
        col = PILLAR_COLORS[i]
        draw.rounded_rectangle((cx, cy, cx + cw, cy + ch), radius=18, fill=PANEL, outline=BORDER, width=1)
        draw.rounded_rectangle((cx, cy + 18, cx + 5, cy + ch - 18), radius=3, fill=col)
        draw.text((cx + 28, cy + 22), num, font=font(MONO_BOLD, 34), fill=col)
        ty = cy + 78
        for line in wrap(draw, title, font(SANS_BOLD, 24), cw - 56):
            draw.text((cx + 28, ty), line, font=font(SANS_BOLD, 24), fill=TEXT)
            ty += 31
        for line in wrap(draw, blurb, font(SANS, 17), cw - 56):
            draw.text((cx + 28, ty + 6), line, font=font(SANS, 17), fill=MUTED)
            ty += 24


def render(out: Path) -> Path:
    img = Image.new("RGB", (W, H), BG)
    draw = ImageDraw.Draw(img)
    draw_left(draw)
    draw_bento(draw)
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out, format="PNG", optimize=True)
    return out


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", default=str(root / "docs" / "assets" / "social-preview.png"))
    args = ap.parse_args()
    path = render(Path(args.out))
    with Image.open(path) as im:
        print(f"{path} {im.size[0]}x{im.size[1]} info={dict(im.info)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
