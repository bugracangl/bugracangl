#!/usr/bin/env python3
"""Render an accessible, self-contained SVG terminal profile from public data."""

from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import textwrap
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from html import escape
from pathlib import Path

from PIL import Image, ImageFilter, ImageOps

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets"
THEMES = {
    "dark": dict(bg="#0b1619", header="#112227", border="#1f424a", text="#e8fbfc",
                 muted="#7eb3bc", accent="#2ce6d0", blue="#5ce1e6", portrait="#d8faf8"),
    "light": dict(bg="#0f1e22", header="#162b31", border="#28525c", text="#f0fdfd",
                  muted="#8ec2cb", accent="#38f2dc", blue="#6be8ed", portrait="#e0fcfb"),
}


def shorten(value: object, length: int) -> str:
    value = " ".join(str(value or "").split())
    return textwrap.shorten(value, width=length, placeholder="...") if len(value) > length else value


def make_portrait(url: str) -> dict:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https" or parsed.hostname != "avatars.githubusercontent.com":
        raise ValueError("Portrait source must be a public GitHub avatar URL")
    request = urllib.request.Request(url, headers={"User-Agent": "GitHub-Terminal-Profile"})
    with urllib.request.urlopen(request, timeout=25) as response:
        payload = response.read(5_000_001)
    if len(payload) > 5_000_000:
        raise ValueError("Avatar exceeds the 5 MB size limit")
    with Image.open(io.BytesIO(payload)) as image:
        image = ImageOps.fit(image.convert("RGB"), (672, 672), method=Image.Resampling.LANCZOS)
        image = image.resize((112, 70), Image.Resampling.LANCZOS)
        grayscale = ImageOps.autocontrast(ImageOps.grayscale(image), cutoff=1)
        grayscale = grayscale.filter(ImageFilter.UnsharpMask(radius=0.8, percent=150, threshold=2))
        edges = grayscale.filter(ImageFilter.FIND_EDGES)
        indexed = image.quantize(colors=16, method=Image.Quantize.MEDIANCUT)
        color_table = indexed.getpalette()
        colors = ["#197278", "#22a699", "#4adede", "#9ef5f2", "#ebffff"]
        color_indexes = []
        for index in range(16):
            original = color_table[index * 3:index * 3 + 3]
            luminance = sum(channel * weight for channel, weight in zip(original, (0.2126, 0.7152, 0.0722))) / 255
            color_indexes.append(min(4, int(luminance * 5)))
        ramp = " .,:;irsXA253hMHGS#9B&@"
        rows, color_rows = [], []
        for y in range(image.height):
            row, color_row = [], []
            for x in range(image.width):
                lightness = (grayscale.getpixel((x, y)) / 255) ** 0.88
                edge = edges.getpixel((x, y)) / 255 if 0 < x < 111 and 0 < y < 69 else 0
                density = min(1, 0.87 * lightness + 0.13 * edge)
                row.append(ramp[round(density * (len(ramp) - 1))])
                color_row.append(color_indexes[indexed.getpixel((x, y))])
            rows.append("".join(row))
            color_rows.append(color_row)
    return {"version": 2, "columns": 112, "lines": 70, "rows": rows, "colors": colors, "color_rows": color_rows}


def render(config: dict, stats: dict, portrait: dict, mode: str, mobile: bool = False) -> str:
    palette = THEMES[mode]
    width, height = (640, 1132) if mobile else (1120, 670)
    cx, cy = width // 2, height // 2
    rows = portrait["rows"]

    css = (
        'text {font-family:ui-monospace,SFMono-Regular,Consolas,"Liberation Mono",Menlo,monospace;}'
        + ''.join(f'.p{i}{{fill:{color};}}' for i, color in enumerate(portrait["colors"]))
        + f'''
        @keyframes crtPowerOn {{
          0%, 15% {{ transform: scale(0.02, 0.008); opacity: 0.4; }}
          32% {{ transform: scale(1, 0.012); opacity: 1; }}
          68% {{ transform: scale(1, 1.025); opacity: 1; }}
          84% {{ transform: scale(1, 0.992); opacity: 1; }}
          100% {{ transform: scale(1, 1); opacity: 1; }}
        }}
        @keyframes crtBootFlash {{
          0%, 15% {{ opacity: 0.95; transform: scale(0.03, 0.01); }}
          32% {{ opacity: 0.95; transform: scale(1, 0.012); }}
          68% {{ opacity: 0.35; transform: scale(1, 1); }}
          100% {{ opacity: 0; transform: scale(1, 1); }}
        }}
        @keyframes crtBootSweep {{
          0%, 28% {{ transform: translateY(0px); opacity: 0; }}
          34% {{ transform: translateY(0px); opacity: 0.95; }}
          90% {{ transform: translateY({height}px); opacity: 0.35; }}
          100% {{ transform: translateY({height}px); opacity: 0; }}
        }}
        @keyframes crtRoll {{
          0% {{ transform: translateY(-140px); }}
          100% {{ transform: translateY({height + 140}px); }}
        }}
        @keyframes cursorBlink {{
          0%, 49% {{ opacity: 1; }}
          50%, 100% {{ opacity: 0; }}
        }}
        .crt-boot {{
          transform-origin: {cx}px {cy}px;
          animation: crtPowerOn 1.75s cubic-bezier(0.22, 1, 0.36, 1) 1 forwards;
        }}
        .crt-flash {{
          transform-origin: {cx}px {cy}px;
          animation: crtBootFlash 1.75s cubic-bezier(0.22, 1, 0.36, 1) 1 forwards;
        }}
        .crt-boot-sweep {{
          animation: crtBootSweep 1.65s ease-out 1 forwards;
        }}
        .crt-roll {{
          animation: crtRoll 7s linear infinite;
        }}
        .cursor {{
          animation: cursorBlink 1.1s step-end infinite;
        }}
        '''
    )

    fragments = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" aria-labelledby="title desc">',
        f'<title id="title">{escape(config["name"])}: terminal-style GitHub profile</title>',
        '<desc id="desc">ASCII portrait, personal introduction and public GitHub statistics.</desc>',
        f'<style>{css}</style>',
        '<defs>',
        f'  <clipPath id="card-clip"><rect x="1" y="1" width="{width-2}" height="{height-2}" rx="16"/></clipPath>',
        '  <pattern id="crt-scanlines" width="4" height="4" patternUnits="userSpaceOnUse">'
        '    <rect x="0" y="0" width="4" height="2" fill="#000000" fill-opacity="0.34"/>'
        f'    <rect x="0" y="2" width="4" height="1" fill="{palette["accent"]}" fill-opacity="0.045"/>'
        '  </pattern>',
        '  <linearGradient id="crt-roll-grad" x1="0" y1="0" x2="0" y2="1">'
        f'    <stop offset="0%" stop-color="{palette["accent"]}" stop-opacity="0"/>'
        f'    <stop offset="50%" stop-color="{palette["accent"]}" stop-opacity="0.11"/>'
        f'    <stop offset="100%" stop-color="{palette["accent"]}" stop-opacity="0"/>'
        '  </linearGradient>',
        '  <radialGradient id="crt-vignette" cx="50%" cy="50%" r="72%">'
        '    <stop offset="62%" stop-color="#000000" stop-opacity="0"/>'
        '    <stop offset="100%" stop-color="#04090b" stop-opacity="0.46"/>'
        '  </radialGradient>',
        '</defs>',
        f'<rect x="1" y="1" width="{width-2}" height="{height-2}" rx="16" fill="#040a0c"/>',
        '<g clip-path="url(#card-clip)">',
        '  <g class="crt-boot">',
        f'    <rect x="1" y="1" width="{width-2}" height="{height-2}" rx="16" fill="{palette["bg"]}"/>',
        f'    <path d="M17 1H{width-17}Q{width-1} 1 {width-1} 17V57H1V17Q1 1 17 1Z" fill="{palette["header"]}"/>',
        f'    <path d="M1 57H{width-1}" stroke="{palette["border"]}"/>',
    ]

    def text(x: float, y: float, content: object, size: float = 15, color: str = "text", bold: bool = False, anchor: str = "start") -> None:
        fragments.append(f'<text x="{x}" y="{y}" font-size="{size}" fill="{palette[color]}" '
                         f'font-weight="{"700" if bold else "400"}" text-anchor="{anchor}">{escape(str(content))}</text>')

    for x, color in [(28, "#ff5f57"), (48, "#febc2e"), (68, "#28c840")]:
        fragments.append(f'<circle cx="{x}" cy="29" r="5.5" fill="{color}"/>')
    text(width / 2, 34, "~/" + config["username"] + " / neofetch", 12, "muted", anchor="middle")
    if mobile:
        portrait_x, portrait_y, portrait_step, portrait_size = 156, 98, 4.69, 4.7
        portrait_caption_y = 458
        column_x, title_y = 34, 530
        fragments.append('<rect x="144" y="80" width="352" height="356" rx="10" fill="#070f12"/>')
    else:
        portrait_x, portrait_y, portrait_step, portrait_size = 30, 145, 4.69, 4.7
        portrait_caption_y = 526
        column_x, title_y = 420, 113
        fragments.append('<rect x="20" y="114" width="348" height="386" rx="10" fill="#070f12"/>')
        fragments.append(f'<path d="M386 97V559" stroke="{palette["border"]}" stroke-dasharray="3 6"/>')

    for index, row in enumerate(rows):
        portrait_width = 328
        color_row = portrait["color_rows"][index]
        runs = []
        start = 0
        for end in range(1, len(row) + 1):
            if end == len(row) or color_row[end] != color_row[start]:
                runs.append(f'<tspan class="p{color_row[start]}">{escape(row[start:end])}</tspan>')
                start = end
        fragments.append(f'<text x="{portrait_x}" y="{portrait_y+index*portrait_step:.2f}" font-size="{portrait_size}" '
                         f'fill="{palette["portrait"]}" xml:space="preserve" textLength="{portrait_width}" '
                         f'lengthAdjust="spacingAndGlyphs">{"".join(runs)}</text>')
    center = 194 if not mobile else width / 2
    text(center, portrait_caption_y, config["name"], 21, "text", True, "middle")
    text(center, portrait_caption_y + 26, "@" + config["username"], 12, "muted", anchor="middle")
    text(column_x, title_y, config["username"] + "@github", 20, "accent", True)
    fragments.append(f'<path d="M{column_x} {title_y+20}H{width-36}" stroke="{palette["border"]}"/>')
    languages = [label.replace("Jupyter Notebook", "Jupyter") for label in list(stats.get("languages", {}))[:5]]
    details = [
        ("Role", shorten(config["role"], 43)),
        ("Focus", shorten(config["focus"], 43)),
        ("Stack", shorten(config.get("stack") or " / ".join(languages) or "Python / SQL / R", 55)),
        ("Uptime", f'{stats["account_age_days"]:,} days on GitHub'),
        ("Now", shorten(config.get("now", "Building data projects"), 43)),
    ]
    for index, (label, value) in enumerate(details):
        y = title_y + 63 + index * 33
        text(column_x, y, label, 14, "blue", True)
        text(column_x + 83, y, value, 14, "text")

    stats_y = title_y + 248
    text(column_x, stats_y, "// PUBLIC GITHUB STATS", 12, "muted")
    metrics = [
        (stats["public_repos"], "PUBLIC REPOS"), (stats["owned_stars"], "STARS EARNED"),
        (stats["followers"], "FOLLOWERS"), (stats["owned_forks"], "FORKS RECEIVED"),
        (stats["following"], "FOLLOWING"), (stats["created_at"][:4], "JOINED GITHUB"),
    ]
    available_width = width - column_x - 36
    for index, (value, label) in enumerate(metrics):
        x = column_x + (index % 3) * (available_width / 3)
        y = stats_y + 47 + (index // 3) * 68
        formatted = f"{value:,}" if isinstance(value, int) else value
        text(x, y, formatted, 27, "accent", True)
        text(x, y + 21, label, 10, "muted")

    prompt_str = str(config.get("prompt", "$ keep building_"))
    if prompt_str.endswith("_"):
        fragments.append(
            f'<text x="{column_x}" y="{stats_y + 193}" font-size="15" fill="{palette["blue"]}">'
            f'{escape(prompt_str[:-1])}<tspan class="cursor">_</tspan></text>'
        )
    else:
        text(column_x, stats_y + 193, prompt_str, 15, "blue")

    footer_y = height - 78
    fragments.append(f'<path d="M28 {footer_y}H{width-28}" stroke="{palette["border"]}"/>')
    text(32, footer_y + 30, shorten(config["tagline"], 68 if not mobile else 55), 12, "muted")
    fetched_at = datetime.fromisoformat(stats["fetched_at"].replace("Z", "+00:00"))
    offset = int(config.get("utc_offset", 3))
    refreshed = fetched_at.astimezone(timezone(timedelta(hours=offset))).strftime(f"%Y-%m-%d %H:%M UTC+{offset}")
    text(32, footer_y + 54, "PUBLIC DATA / DAILY REFRESH", 9, "muted")
    text(width - 32, footer_y + 54, "UPDATED " + refreshed, 9, "muted", anchor="end")

    fragments += [
        '  </g>',
        f'  <rect class="crt-flash" x="1" y="1" width="{width-2}" height="{height-2}" fill="{palette["accent"]}"/>',
        f'  <rect class="crt-boot-sweep" x="0" y="0" width="{width}" height="4" fill="{palette["text"]}"/>',
        f'  <rect class="crt-roll" x="0" y="0" width="{width}" height="120" fill="url(#crt-roll-grad)"/>',
        f'  <rect x="0" y="0" width="{width}" height="{height}" fill="url(#crt-scanlines)"/>',
        f'  <rect x="0" y="0" width="{width}" height="{height}" fill="url(#crt-vignette)"/>',
        '</g>',
