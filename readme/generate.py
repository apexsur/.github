#!/usr/bin/env python3
"""Write the organization page: profile/README.md and the images in profile/img.

GitHub's Markdown has no fonts, colours or columns, so the page is drawn as SVG,
once for light and once for dark, and every project is its own linked image.
Letters are drawn as outlines from geist.json, because an SVG shown as an image
cannot load a font.

The repository list comes from GitHub, so renames and new repositories appear on
the next run. config.toml holds the order, the names and the sentences.

Usage:
    python3 readme/generate.py          # write the page
    python3 readme/generate.py --check  # exit 1 if the page is out of date

Uses GITHUB_TOKEN, GH_TOKEN or `gh auth token` when there is one. The data is
public, so a token only raises the rate limit. Standard library only; needs
Python 3.11+.
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import subprocess
import sys
import tomllib
import urllib.request
from pathlib import Path
from typing import NamedTuple

HERE = Path(__file__).resolve().parent
OUT = HERE.parent / "profile"
FONT = json.loads((HERE / "geist.json").read_text(encoding="utf-8"))

# ink, grey, and the brand's own file for the mark
THEMES = {
    "light": ("#0a0a0a", "#595959", "mark-black.svg"),
    "dark": ("#f5f5f5", "#a3a8b0", "mark-white.svg"),
}

# Letter spacing, in ems.
TIGHT, NAME, LINE = -0.045, -0.03, -0.01

ROW_W, ROW_H = 364, 64
# The dots reach from 156.8 to 867.2 across and 86.4 to 937.6 down the mark's
# 1024-unit canvas, and the app icon's tile from 100 to 924 both ways. Showing
# just those boxes lines them up with the text.
MARK_BOX = (156.8, 86.4, 710.4, 851.2)
ICON_BOX = (100, 100, 824, 824)

# The mark floats left of the rows, which takes about 800px. GitHub has that on
# a desktop window. On narrower ones the app icon stands above the rows. It has
# its own background, so it needs no dark version. That matters: GitHub's theme
# setting reaches a plain (prefers-color-scheme: dark) source, but there is a
# report of it missing one that also asks for a width. Never combine the two.
#
# The icon's canvas is wide enough that no row fits beside it, counting the 20px
# GitHub adds to a floated image, and the phone's is narrow enough for the page.
MARK_W = 400
ICON_SIZES = {"medium": ("(max-width: 1279px)", 450), "phone": ("(max-width: 699px)", 270)}


# --------------------------------------------------------------------------
# Repositories


class Row(NamedTuple):
    id: int
    name: str
    line: str
    url: str


def rows(live: list[dict], cfg: dict) -> list[Row]:
    """Listed repositories in config order, then any others GitHub has."""
    live = [r for r in live if not r.get("private")]
    by_id = {r["id"]: r for r in live}
    by_name = {r["name"].lower(): r for r in live}
    out, seen = [], set()
    for entry in cfg["repos"]:
        repo = by_id.get(entry["id"]) if "id" in entry else by_name.get(entry["repo"].lower())
        if repo is None:
            print(f"warning: {entry['repo']} is not a public repository, left out", file=sys.stderr)
            continue
        seen.add(repo["id"])
        if not entry.get("hidden"):
            out.append(row(repo, entry))
    for repo in live:
        if repo["id"] not in seen and not repo["fork"] and not repo["archived"] and repo["name"] != ".github":
            out.append(row(repo, {}))
    return out


def row(repo: dict, entry: dict) -> Row:
    line = entry.get("line") or (repo["description"] or "").strip().removesuffix(".")
    return Row(repo["id"], entry.get("name", repo["name"]), line, repo["html_url"])


def fetch(org: str) -> list[dict]:
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "org-profile-readme"}
    if token := find_token():
        headers["Authorization"] = f"Bearer {token}"
    repos, page = [], 1
    while True:
        url = f"https://api.github.com/orgs/{org}/repos?type=public&sort=created&direction=asc&per_page=100&page={page}"
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=30) as resp:
            batch = json.load(resp)
        repos += batch
        if len(batch) < 100:
            return repos or sys.exit("error: GitHub listed no public repositories, so the page was left alone.")
        page += 1


def find_token() -> str | None:
    for name in ("GITHUB_TOKEN", "GH_TOKEN"):
        if os.environ.get(name):
            return os.environ[name]
    try:
        return subprocess.run(["gh", "auth", "token"], capture_output=True, text=True, check=True).stdout.strip() or None
    except (OSError, subprocess.CalledProcessError):
        return None


# --------------------------------------------------------------------------
# Text


def drawable(text: str) -> str:
    """The text without characters the font lacks, such as emoji."""
    return " ".join("".join(c for c in text if c in FONT["medium"]["glyphs"]).split())


def advances(text: str, size: float, weight: str, tracking: float) -> list[float]:
    """Where each letter starts, and where the last one ends."""
    font, x, out = FONT[weight], 0.0, [0.0]
    for i, c in enumerate(text):
        x += font["glyphs"][c][0] + font["kern"].get(text[i:i + 2], 0)
        x += tracking * font["units"] if i < len(text) - 1 else 0
        out.append(x * size / font["units"])
    return out


def width(text: str, size: float, weight: str, tracking: float = 0) -> float:
    return advances(text, size, weight, tracking)[-1]


def fit(text: str, size: float, weight: str, room: float, tracking: float = 0) -> str:
    """The text, cut between words and ended with "…" if it is wider than the room."""
    if width(text, size, weight, tracking) <= room:
        return text
    end = len(text)
    while end and width(text[:end].rstrip() + "…", size, weight, tracking) > room:
        end -= 1
    cut = text[:end]
    if " " in cut and text[end:end + 1] != " ":
        cut = cut[:cut.rindex(" ")]
    return cut.rstrip(" ,.;:") + "…"


def draw(text: str, x: float, y: float, size: float, weight: str, fill: str, tracking: float = 0) -> str:
    """One <path> with the text's left edge at x and its baseline at y."""
    font, out = FONT[weight], []
    scale = size / font["units"]
    for c, start in zip(text, advances(text, size, weight, tracking)):
        for op, args in re.findall(r"([A-Z])([^A-Z]*)", font["glyphs"][c][1]):
            nums = [int(n) for n in re.findall(r"-?\d+", args)]
            if op == "V":
                points = [y - n * scale for n in nums]
            elif op == "H":
                points = [x + start + n * scale for n in nums]
            else:
                points = [y - n * scale if i % 2 else x + start + n * scale for i, n in enumerate(nums)]
            out.append(op + " ".join(f"{p:.2f}".rstrip("0").rstrip(".") for p in points))
    return f'<path fill="{fill}" d="{"".join(out)}"/>'


# --------------------------------------------------------------------------
# Images


def svg(w: float, h: float, *parts: str) -> str:
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">\n' + "\n".join(parts) + "\n</svg>\n"


def mark(source: str, w: float) -> tuple[str, float]:
    """The brand's dots, exactly as in its file, and their height."""
    x, y, bw, bh = MARK_BOX
    h = w * bh / bw
    dots = "".join(re.findall(r"<circle[^>]*>(?:</circle>)?", (HERE / source).read_text(encoding="utf-8")))
    return f'<svg width="{w}" height="{h:.2f}" viewBox="{x} {y} {bw} {bh}">{dots}</svg>', h


def quote_images(cfg: dict, theme: str) -> dict[str, str]:
    """The quote, and who said it apart from it, so a phone can shrink one and not the other."""
    ink, grey, _ = THEMES[theme]
    size = 116
    lines = [draw(text, -size * 0.035, 98 + i * size * 0.98, size, "medium", ink, TIGHT)
             for i, text in enumerate(cfg["quote"]["lines"])]
    return {
        f"img/quote-{theme}.svg": svg(800, round(len(lines) * size * 0.98) + 12, *lines),
        f"img/quote-by-{theme}.svg": svg(310, 92, draw(cfg["quote"]["by"], 0, 30, 17, "regular", grey, LINE)),
    }


def chat_image(cfg: dict, theme: str) -> str:
    """The invite, underlined, because an image does not look like a link."""
    ink, line = THEMES[theme][0], cfg["chat"]["line"]
    w = width(line, 22, "medium", NAME)
    return svg(round(w) + 2, 52, draw(line, 0, 22, 22, "medium", ink, NAME),
               f'<path stroke="{ink}" stroke-width="1.5" d="M0 30H{w:.2f}"/>')


def mark_image(count: int, theme: str) -> str:
    ink, _, source = THEMES[theme]
    dots, dots_h = mark(source, 277.5)
    # At least as tall as the rows, or the last ones would slide under it. The
    # wordmark sits on the last row's baseline.
    h = max(count * ROW_H, round(dots_h) + 120)
    return svg(MARK_W, h, dots, draw("apex.sur", -3, h - 20, 72, "medium", ink, TIGHT))


def icon_image(canvas: int, tile: int = 112) -> str:
    x, y, w, h = ICON_BOX
    icon = re.sub(r"<svg[^>]*>", f'<svg width="{tile}" height="{tile}" viewBox="{x} {y} {w} {h}" overflow="visible">',
                  (HERE / "app-icon.svg").read_text(encoding="utf-8").strip(), count=1)
    return svg(canvas, tile + 40, icon)


def row_image(r: Row, theme: str) -> str:
    ink, grey, _ = THEMES[theme]
    parts = [draw(fit(drawable(r.name), 22, "medium", ROW_W, NAME), 0, 22, 22, "medium", ink, NAME)]
    if line := drawable(r.line):
        parts.append(draw(fit(line, 16, "regular", ROW_W, LINE), 0, 44.5, 16, "regular", grey, LINE))
    return svg(ROW_W, ROW_H, *parts)


# --------------------------------------------------------------------------
# Page


# Without "top", GitHub leaves a few pixels under each row.
LEFT, TOP = ' align="left"', ' align="top"'


def picture(url: str, alt: str, attrs: str = "", narrow: str = "") -> str:
    """An image that follows the theme. `narrow` holds sources for smaller windows."""
    return (f'<picture>{narrow}<source media="(prefers-color-scheme: dark)" srcset="{url}-dark.svg">'
            f'<img{attrs} alt="{html.escape(alt)}" src="{url}-light.svg"></picture>')


def slugs(items: list[Row]) -> list[str]:
    """A file name per row, from its shown name so that a rename keeps the file."""
    used, out = {"quote", "quote-by", "chat", "mark", *(f"icon-{size}" for size in ICON_SIZES)}, []
    for r in items:
        slug = re.sub(r"[^a-z0-9._-]+", "-", r.name.lower()).strip("-.") or "repo"
        if slug in used:
            slug += f"-{r.id}"
        used.add(slug)
        out.append(slug)
    return out


def build(live: list[dict], cfg: dict) -> dict[str, str]:
    """Every generated file, by its path inside profile/."""
    items = rows(live, cfg)
    names = slugs(items)
    files = {f"img/icon-{size}.svg": icon_image(canvas) for size, (_, canvas) in ICON_SIZES.items()}
    for theme in THEMES:
        files |= quote_images(cfg, theme)
        files[f"img/chat-{theme}.svg"] = chat_image(cfg, theme)
        files[f"img/mark-{theme}.svg"] = mark_image(len(items), theme)
        files |= {f"img/{name}-{theme}.svg": row_image(r, theme) for name, r in zip(names, items)}

    img = f"https://raw.githubusercontent.com/{cfg['org']}/.github/main/profile/img/"
    # Smallest first: the browser takes the first source that matches.
    icons = "".join(f'<source media="{media}" srcset="{img}icon-{size}.svg">'
                    for size, (media, _) in reversed(ICON_SIZES.items()))
    quote = picture(img + "quote", " ".join(cfg["quote"]["lines"]))
    page = [
        "<!-- Generated by readme/generate.py from readme/config.toml. Edits made here are overwritten. -->",
        f'<p>{quote}<br>{picture(img + "quote-by", cfg["quote"]["by"])}</p>',
        f'<p><a href="{html.escape(cfg["chat"]["url"])}">{picture(img + "chat", cfg["chat"]["line"])}</a></p>',
        f'<p>{picture(img + "mark", "apex.sur", LEFT, icons)}',
    ]
    for name, r in zip(names, items):
        alt = f"{r.name}: {r.line}" if r.line else r.name
        page.append(f'<a href="{html.escape(r.url)}">{picture(img + name, alt, TOP)}</a><br>')
    page.append("</p>")
    return {"README.md": "\n".join(page) + "\n"} | files


def on_disk() -> dict[str, str]:
    paths = [OUT / "README.md", *(OUT / "img").glob("*.svg")]
    return {p.relative_to(OUT).as_posix(): p.read_text(encoding="utf-8") for p in paths if p.exists()}


def write(files: dict[str, str]) -> None:
    (OUT / "img").mkdir(parents=True, exist_ok=True)
    for stale in on_disk().keys() - files.keys():
        (OUT / stale).unlink()
    for name, text in files.items():
        (OUT / name).write_text(text, encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="exit 1 if the page is out of date")
    args = parser.parse_args()

    cfg = tomllib.loads((HERE / "config.toml").read_text(encoding="utf-8"))
    files = build(fetch(cfg["org"]), cfg)
    if files == on_disk():
        print("The page is up to date.", file=sys.stderr)
    elif args.check:
        print("The page is out of date. Run readme/generate.py.", file=sys.stderr)
        return 1
    else:
        write(files)
        print("Page written.", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
