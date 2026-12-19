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


def svg_logo(svg: str) -> str:
    encoded = base64.b64encode(svg.encode("utf-8")).decode("ascii")
    return "data:image/svg+xml;base64," + urllib.parse.quote(encoded, safe="")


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
        @media (prefers-reduced-motion: reduce) {{
          .crt-boot, .crt-flash, .crt-boot-sweep, .crt-roll, .cursor {{
            animation: none !important;
          }}
          .crt-flash, .crt-boot-sweep {{ opacity: 0 !important; }}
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
        ("Stack", shorten(config.get("stack") or " / ".join(languages) or "SAP SF / SQL / Python", 55)),
        ("Uptime", f'{stats["account_age_days"]:,} days on GitHub'),
        ("Now", shorten(config.get("now", "SAP SuccessFactors & Godot"), 43)),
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

    prompt_str = str(config.get("prompt", "$ git status_"))
    if prompt_str.endswith("_"):
        fragments.append(
            f'<text x="{column_x}" y="{stats_y + 193}" font-size="15" fill="{palette["blue"]}" xml:space="preserve">'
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
        f'<rect x="1" y="1" width="{width-2}" height="{height-2}" rx="16" fill="none" stroke="{palette["border"]}"/>',
        '</svg>\n',
    ]
    return "\n".join(fragments)


def make_readme(config: dict, stats: dict) -> str:
    login = config["username"]

    def asset(name: str) -> str:
        revision = hashlib.sha256((ASSETS / name).read_bytes()).hexdigest()[:12]
        return f"https://raw.githubusercontent.com/{login}/{login}/main/assets/{name}?v={revision}"

    ec_logo = svg_logo(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="#5ce1e6">'
        '<rect x="8.5" y="2.5" width="7" height="5.5" rx="1.5"/>'
        '<rect x="11.2" y="8" width="1.6" height="4.5"/>'
        '<rect x="4.2" y="11.7" width="15.6" height="1.6"/>'
        '<rect x="4.2" y="12.5" width="1.6" height="3.2"/>'
        '<rect x="2" y="15.5" width="6" height="5.5" rx="1.5"/>'
        '<rect x="11.2" y="12.5" width="1.6" height="3.2"/>'
        '<rect x="9" y="15.5" width="6" height="5.5" rx="1.5"/>'
        '<rect x="18.2" y="12.5" width="1.6" height="3.2"/>'
        '<rect x="16" y="15.5" width="6" height="5.5" rx="1.5"/></svg>'
    )
    story_logo = svg_logo(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="#2ce6d0">'
        '<rect x="3" y="13" width="4" height="8" rx="1"/>'
        '<rect x="10" y="8" width="4" height="13" rx="1"/>'
        '<rect x="17" y="3" width="4" height="18" rx="1"/></svg>'
    )
    excel_logo = svg_logo(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="#5ce1e6">'
        '<path d="M4 3h16a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2zm0 4v3h5V7H4z'
        'm7 0v3h9V7h-9zm-7 5v3h5v-3H4zm7 0v3h9v-3h-9zm-7 5v2h5v-2H4zm7 0v2h9v-2h-9z"/></svg>'
    )
    gdscript_logo = svg_logo(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="#5ce1e6" fill-rule="evenodd">'
        '<path d="M11 5H3a2 2 0 0 0-2 2v10a2 2 0 0 0 2 2h8v-7H6v2.5h2.5v2H3.5v-9H11V5z'
        'M13 5h6a4 4 0 0 1 4 4v6a4 4 0 0 1-4 4h-6V5zm2.5 2.5v9H19a1.5 1.5 0 0 0 1.5-1.5V9A1.5 1.5 0 0 0 19 7.5h-3.5z"/></svg>'
    )
    csharp_logo = svg_logo(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="#2ce6d0">'
        '<path d="M12 2 3 7v10l9 5 9-5V7l-9-5zm-1.5 13.5c-2.2 0-3.8-1.5-3.8-3.5s1.6-3.5 3.8-3.5'
        'c1.3 0 2.3.5 2.9 1.4l-1.5 1c-.3-.4-.8-.7-1.4-.7-1.2 0-2 .8-2 1.8s.8 1.8 2 1.8'
        'c.6 0 1.1-.3 1.4-.7l1.5 1c-.6.9-1.6 1.4-2.9 1.4zm7.5-2.7h-.8v1.2h-1v-1.2h-1v1.2h-1v-1.2'
        'h-.7v-.9h.7v-.8h-.7v-.9h.7V9h1v1.1h1V9h1v1.1h.8v.9h-.8v.8h.8v.9zm-2.8-.9h1v-.8h-1v.8z"/></svg>'
    )

    alt = (f'{config["name"]} | {config["role"]}. Public GitHub stats: '
           f'{stats["public_repos"]} repositories, {stats["owned_stars"]} stars, '
           f'{stats["followers"]} followers.')

    lines = [
        '<!-- Generated by scripts/generate_profile.py. Edit profile.json or make_readme() to customize. -->',
        '<div align="center">',
        '  <picture>',
        f'    <source media="(max-width: 640px) and (prefers-color-scheme: dark)" srcset="{asset("profile-mobile-dark.svg")}">',
        f'    <source media="(max-width: 640px)" srcset="{asset("profile-mobile-light.svg")}">',
        f'    <source media="(prefers-color-scheme: dark)" srcset="{asset("profile-dark.svg")}">',
        f'    <img src="{asset("profile-light.svg")}" alt="{escape(alt, quote=True)}" width="1120">',
        '  </picture>',
        '  <br><br>',
        '  <img src="https://img.shields.io/badge/PATH-SAP_SUCCESSFACTORS-0b1619?style=for-the-badge&labelColor=112227&color=2ce6d0" alt="Path">',
        '  <img src="https://img.shields.io/badge/FOCUS-EMPLOYEE_CENTRAL_%E2%80%A2_STORY_REPORTS-0b1619?style=for-the-badge&labelColor=112227&color=5ce1e6" alt="Focus">',
        '</div>',
        '',
        f'### `>_` whoami — {config["name"]} (`@{login}`)',
        '',
        config["introduction"],
        '',
    ]

    if config.get("education"):
        lines += [f'> {config["education"]}', '']

    lines += [
        '### `>_` tech_stack',
        '',
        '**SAP SuccessFactors & HRIS**  ',
        '<p>',
        '  <img src="https://img.shields.io/badge/SAP_SuccessFactors-0b1619?style=for-the-badge&logo=sap&logoColor=2ce6d0" alt="SAP SuccessFactors">',
        f'  <img src="https://img.shields.io/badge/Employee_Central-0b1619?style=for-the-badge&logo={ec_logo}" alt="Employee Central">',
        f'  <img src="https://img.shields.io/badge/Story_Reports-0b1619?style=for-the-badge&logo={story_logo}" alt="Story Reports">',
        f'  <img src="https://img.shields.io/badge/Excel-0b1619?style=for-the-badge&logo={excel_logo}" alt="Excel">',
        '</p>',
        '',
        '**Data & Scripting**  ',
        '<p>',
        '  <img src="https://img.shields.io/badge/Python-0b1619?style=for-the-badge&logo=python&logoColor=2ce6d0" alt="Python">',
        '  <img src="https://img.shields.io/badge/PostgreSQL-0b1619?style=for-the-badge&logo=postgresql&logoColor=5ce1e6" alt="PostgreSQL">',
        '  <img src="https://img.shields.io/badge/SQLite-0b1619?style=for-the-badge&logo=sqlite&logoColor=2ce6d0" alt="SQLite">',
        '  <img src="https://img.shields.io/badge/MySQL-0b1619?style=for-the-badge&logo=mysql&logoColor=5ce1e6" alt="MySQL">',
        '</p>',
        '',
        '**Game Development**  ',
        '<p>',
        '  <img src="https://img.shields.io/badge/Godot_Engine-0b1619?style=for-the-badge&logo=godotengine&logoColor=2ce6d0" alt="Godot Engine">',
        f'  <img src="https://img.shields.io/badge/GDScript-0b1619?style=for-the-badge&logo={gdscript_logo}" alt="GDScript">',
        f'  <img src="https://img.shields.io/badge/C%23-0b1619?style=for-the-badge&logo={csharp_logo}" alt="C#">',
        '</p>',
        '',
        '**System, Terminal & Workflow**  ',
        '<p>',
        '  <img src="https://img.shields.io/badge/Linux-0b1619?style=for-the-badge&logo=linux&logoColor=2ce6d0" alt="Linux">',
        '  <img src="https://img.shields.io/badge/GNU_Bash-0b1619?style=for-the-badge&logo=gnubash&logoColor=5ce1e6" alt="GNU Bash">',
        '  <img src="https://img.shields.io/badge/Git-0b1619?style=for-the-badge&logo=git&logoColor=2ce6d0" alt="Git">',
        '  <img src="https://img.shields.io/badge/GitHub_Actions-0b1619?style=for-the-badge&logo=githubactions&logoColor=5ce1e6" alt="GitHub Actions">',
        '</p>',
        '',
    ]

    if config.get("projects"):
        lines += [
            '### `>_` projects_&_coursework',
            '',
            '| Project | Description |',
            '| :--- | :--- |',
        ]
        for project in config["projects"]:
            name = project["name"].replace("|", "\\|")
            if project.get("repository"):
                name = f'[{name}](https://github.com/{login}/{urllib.parse.quote(project["repository"])})'
            desc = project["description"].replace("|", "\\|")
            lines.append(f'| **{name}** | {desc} |')
        lines.append('')

    contact = config.get("contact", {})
    if contact:
        lines += [
            '### `>_` connect',
            '',
            '<p>',
        ]
        if contact.get("linkedin"):
            linkedin_logo = svg_logo(
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="#2ce6d0">'
                '<path d="M19 3a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h14'
                'm-.5 15.5v-5.3a3.26 3.26 0 0 0-3.26-3.26c-.85 0-1.84.52-2.28 1.3v-1.11h-2.79v8.37'
                'h2.79v-4.93c0-.77.62-1.4 1.39-1.4a1.4 1.4 0 0 1 1.4 1.4v4.93h2.75'
                'M6.88 8.56a1.68 1.68 0 0 0 1.68-1.68c0-.93-.75-1.69-1.68-1.69a1.69 1.69 0 0 0-1.69 1.69'
                'c0 .93.76 1.68 1.69 1.68m1.39 9.94v-8.37H5.5v8.37h2.77z"/></svg>'
            )
            lines.append(
                f'  <a href="{escape(contact["linkedin"], quote=True)}">'
                f'<img src="https://img.shields.io/badge/LinkedIn-0b1619?style=for-the-badge&logo={linkedin_logo}" alt="LinkedIn">'
                f'</a>'
            )
        if contact.get("kaggle"):
            lines.append(
                f'  <a href="{escape(contact["kaggle"], quote=True)}">'
                f'<img src="https://img.shields.io/badge/Kaggle-0b1619?style=for-the-badge&logo=kaggle&logoColor=5ce1e6" alt="Kaggle">'
                f'</a>'
            )
        if contact.get("discord"):
            discord_user = urllib.parse.quote(contact["discord"].replace("-", "--").replace("_", "__"))
            lines.append(
                f'  <img src="https://img.shields.io/badge/Discord_%7C_{discord_user}-0b1619?style=for-the-badge&logo=discord&logoColor=2ce6d0" alt="Discord: {escape(contact["discord"], quote=True)}">'
            )
        lines += [
            '</p>',
            '',
        ]

    if config.get("interests"):
        lines += [
            '---',
            f'<sub>`// away_from_keyboard:` {escape(config["interests"])}</sub><br>',
        ]
    else:
        lines.append('---')

    lines += [
        '<sub>`// system_status:` Stats cover owned public repositories. Uptime = GitHub account age. Refreshed daily via GitHub Actions.</sub>',
        '',
    ]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true", help="Render with the cached ASCII portrait")
    args = parser.parse_args()
    config = json.loads((ROOT / "profile.json").read_text(encoding="utf-8"))
    stats = json.loads((ASSETS / "stats.json").read_text(encoding="utf-8"))
    if stats["login"].lower() != config["username"].lower():
        raise ValueError("Stats belong to a different GitHub account")
    ASSETS.mkdir(exist_ok=True)
    cache = ASSETS / "ascii-portrait.json"
    portrait = None
    if not args.offline:
        try:
            portrait = make_portrait(stats["avatar_url"])
        except (OSError, ValueError, urllib.error.URLError) as error:
            if not cache.exists():
                raise
            print(f"Avatar refresh unavailable; using existing portrait ({type(error).__name__}).")
    if portrait is None:
        portrait = json.loads(cache.read_text(encoding="utf-8"))
    if portrait.get("version") != 2:
        raise ValueError("Refresh the portrait once without --offline to build the detailed color cache")
    cache.write_text(json.dumps(portrait, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    for mode in THEMES:
        for mobile in (False, True):
            name = f'profile-{"mobile-" if mobile else ""}{mode}.svg'
            (ASSETS / name).write_text(render(config, stats, portrait, mode, mobile), encoding="utf-8")
    (ROOT / "README.md").write_text(make_readme(config, stats), encoding="utf-8")
    print("Generated desktop/mobile SVG cards for dark/light themes and README.md.")


if __name__ == "__main__":
    main()
