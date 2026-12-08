#!/usr/bin/env python3
"""Generates the profile README assets (clay-style SVGs, light + dark) and README.md.

Usage:
    GITHUB_TOKEN=... python scripts/generate.py          # live data from the GitHub API
    python scripts/generate.py --mock                    # fake numbers, for local previews

Design tokens mirror damiansempski.tech (Fredoka, 20px-ish radii, pastel peach/blue/mint/lilac,
soft "clay" shadows, light + dark palettes).
"""
import argparse
import base64
import datetime as dt
import io
import json
import os
import random
import sys
import zlib
import urllib.request
from html import escape
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
FONT_DIR = Path(__file__).resolve().parent / "fonts"
WEIGHT_FILES = {
    500: "fredoka-latin-500-normal.woff",
    600: "fredoka-latin-600-normal.woff",
    700: "fredoka-latin-700-normal.woff",
}
W = 830  # width of every full-width block (GitHub's README column is ~ 830px)

# --------------------------------------------------------------------------- tokens
PASTEL = {"peach": "#fdbcb4", "blue": "#add8e6", "mint": "#98ff98", "lilac": "#e6e6fa"}
# Slightly deeper variants used where the pure pastel would vanish into the panel colour.
TILE = {"peach": "#fdbcb4", "blue": "#add8e6", "mint": "#a6f5ae", "lilac": "#d9ccf7"}
INK = "#1e293b"  # text on pastel tiles, in both themes

LIGHT = dict(
    name="light", panel="#ede8f8", card="#ffffff", text="#1e293b", text2="#475569", muted="#64748b",
    border="#1e293b", border_op=0.12, shadow=0.14, card_hi=0.0, card_lo=0.05, role="#3e8fb0",
    empty="#dcd5f2", ramp=["#c6f0d0", "#93e4aa", "#58d083", "#27b361"],
    dots={"peach": "#f4a094", "blue": "#7bbfd6", "mint": "#5fd68a", "lilac": "#b7a2ee"},
)
DARK = dict(
    name="dark", panel="#161b22", card="#1c2331", text="#f1f5f9", text2="#94a3b8", muted="#7b8798",
    border="#ffffff", border_op=0.12, shadow=0.5, card_hi=0.06, card_lo=0.25, role="#add8e6",
    empty="#252d3d", ramp=["#1f4a35", "#2a7a4f", "#3fb36f", "#7cf0a9"],
    dots={"peach": "#fdbcb4", "blue": "#add8e6", "mint": "#98ff98", "lilac": "#c9b8f5"},
)
THEMES = [LIGHT, DARK]
LANG_COLORS = ["#7bbfd6", "#fdbcb4", "#7fe49a", "#c4b0f2", "#ffd89b"]

# --------------------------------------------------------------------------- fonts
_fonts = {w: TTFont(FONT_DIR / f) for w, f in WEIGHT_FILES.items()}
_cmaps = {w: f.getBestCmap() for w, f in _fonts.items()}
MISSING = set()


def tw(s, size, weight=600):
    """Rendered width of `s` in Fredoka (no kerning)."""
    f, cm = _fonts[weight], _cmaps[weight]
    upem, hm = f["head"].unitsPerEm, f["hmtx"]
    total = 0
    for ch in s:
        g = cm.get(ord(ch))
        if g is None:
            MISSING.add(ch)
            total += upem * 0.55
        else:
            total += hm[g][0]
    return total * size / upem


def font_b64(weight, chars):
    f = TTFont(FONT_DIR / WEIGHT_FILES[weight])
    opts = subset.Options()
    opts.layout_features = ["*"]
    opts.name_IDs = []
    opts.notdef_outline = False
    sub = subset.Subsetter(opts)
    sub.populate(text="".join(sorted(chars)))
    sub.subset(f)
    f.flavor = "woff"
    buf = io.BytesIO()
    f.save(buf)
    return base64.b64encode(buf.getvalue()).decode()


def wrap(text, size, weight, max_w):
    lines, cur = [], ""
    for word in text.split():
        trial = (cur + " " + word).strip()
        if tw(trial, size, weight) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


# --------------------------------------------------------------------------- colour helpers
def _rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def mix(a, b, t):
    ra, rb = _rgb(a), _rgb(b)
    return "#%02x%02x%02x" % tuple(round(x + (y - x) * t) for x, y in zip(ra, rb))


# --------------------------------------------------------------------------- icons (lucide, ISC)
ICONS = {
    "pin": '<path d="M20 10c0 6-8 12-8 12S4 16 4 10a8 8 0 0 1 16 0Z"/><circle cx="12" cy="10" r="3"/>',
    "check": '<circle cx="12" cy="12" r="10"/><path d="m9 12 2 2 4-4"/>',
    "book": '<path d="M4 19.5v-15A2.5 2.5 0 0 1 6.5 2H20v20H6.5a2.5 2.5 0 0 1 0-5H20"/>',
    "activity": '<polyline points="22 12 18 12 15 21 9 3 6 12 2 12"/>',
    "flame": '<path d="M8.5 14.5A2.5 2.5 0 0 0 11 12c0-1.38-.5-2-1-3-1.072-2.143-.224-4.054 2-6 .5 2.5 2 4.9 4 6.5 2 1.6 3 3.5 3 5.5a7 7 0 1 1-14 0c0-1.153.433-2.294 1-3a2.5 2.5 0 0 0 2.5 2.5z"/>',
    "eye": '<path d="M2 12s3-7 10-7 10 7 10 7-3 7-10 7-10-7-10-7Z"/><circle cx="12" cy="12" r="3"/>',
    "pr": '<circle cx="18" cy="18" r="3"/><circle cx="6" cy="6" r="3"/><path d="M13 6h3a2 2 0 0 1 2 2v7"/><line x1="6" x2="6" y1="9" y2="21"/>',
    "folder": '<path d="M20 20a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.9a2 2 0 0 1-1.69-.9L9.6 3.9A2 2 0 0 0 7.93 3H4a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2Z"/>',
    "users": '<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M22 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/>',
    "star": '<polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2"/>',
}


# --------------------------------------------------------------------------- SVG builder
class Svg:
    def __init__(self, w, h, theme, label):
        self.w, self.h, self.t, self.label = w, h, theme, label
        self.body = []
        self.used = {500: set(), 600: set(), 700: set()}
        self._id = 0

    def uid(self, p="g"):
        self._id += 1
        return f"{p}{self._id}"

    def add(self, s):
        self.body.append(s)

    def text(self, x, y, s, size, weight=600, fill=None, anchor="start", opacity=None):
        self.used[weight].update(s)
        op = f' fill-opacity="{opacity}"' if opacity is not None else ""
        self.add(
            f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" font-weight="{weight}" '
            f'fill="{fill or self.t["text"]}" text-anchor="{anchor}"{op}>{escape(s)}</text>'
        )

    def icon(self, name, x, y, size, color, opacity=1.0, sw=2):
        sc = size / 24
        self.add(
            f'<g transform="translate({x:.1f} {y:.1f}) scale({sc:.3f})" fill="none" stroke="{color}" '
            f'stroke-opacity="{opacity}" stroke-width="{sw}" stroke-linecap="round" stroke-linejoin="round">'
            f"{ICONS[name]}</g>"
        )

    def panel(self, h=None, r=28):
        t = self.t
        self.add(
            f'<rect x="1" y="1" width="{self.w - 2}" height="{(h or self.h) - 2}" rx="{r}" fill="{t["panel"]}" '
            f'stroke="{t["border"]}" stroke-opacity="{t["border_op"]}" stroke-width="2"/>'
        )

    def clay(self, x, y, w, h, r, fill, hi=None, lo=None, shadow="sh", border=True):
        t = self.t
        hi = (0.45 if hi is None else hi)
        lo = (0.12 if lo is None else lo)
        self.add(f'<g filter="url(#{shadow})"><rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{r}" fill="{fill}"/></g>')
        if hi:
            self.add(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{r}" fill="url(#hi{round(hi * 100)})"/>')
        if lo:
            self.add(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{r}" fill="url(#lo{round(lo * 100)})"/>')
        if border:
            self.add(
                f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{r}" fill="none" '
                f'stroke="{t["border"]}" stroke-opacity="{t["border_op"]}" stroke-width="1.5"/>'
            )

    def card(self, x, y, w, h, r=20, shadow="sh"):
        self.clay(x, y, w, h, r, self.t["card"], hi=self.t["card_hi"], lo=self.t["card_lo"], shadow=shadow)

    def blob(self, cx, cy, r, color, seed, rot=0):
        rnd = random.Random(seed)
        a, b, c, d = (r * rnd.uniform(0.88, 1.06) for _ in range(4))
        k = 0.6
        path = (
            f"M{cx:.1f},{cy - a:.1f} C{cx + k * b:.1f},{cy - a:.1f} {cx + b:.1f},{cy - k * a:.1f} {cx + b:.1f},{cy:.1f} "
            f"C{cx + b:.1f},{cy + k * c:.1f} {cx + k * c:.1f},{cy + c:.1f} {cx:.1f},{cy + c:.1f} "
            f"C{cx - k * d:.1f},{cy + c:.1f} {cx - d:.1f},{cy + k * d:.1f} {cx - d:.1f},{cy:.1f} "
            f"C{cx - d:.1f},{cy - k * a:.1f} {cx - k * a:.1f},{cy - a:.1f} {cx:.1f},{cy - a:.1f}Z"
        )
        gid = self.uid("bl")
        light, deep = mix(color, "#ffffff", 0.55), mix(color, "#000000", 0.04)
        op = 1 if self.t["name"] == "light" else 0.92
        self.add(
            f'<radialGradient id="{gid}" cx=".3" cy=".25" r=".9"><stop offset="0" stop-color="{light}"/>'
            f'<stop offset=".6" stop-color="{color}"/><stop offset="1" stop-color="{deep}"/></radialGradient>'
            f'<g filter="url(#sh)" opacity="{op}" transform="rotate({rot} {cx:.1f} {cy:.1f})"><path d="{path}" fill="url(#{gid})"/></g>'
        )

    def defs(self):
        t = self.t
        stops = ""
        for v in sorted({0, 6, 45}):
            stops += (
                f'<linearGradient id="hi{v}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#fff" stop-opacity="{v / 100}"/>'
                f'<stop offset=".6" stop-color="#fff" stop-opacity="0"/></linearGradient>'
            )
        for v in sorted({0, 5, 12, 25}):
            stops += (
                f'<linearGradient id="lo{v}" x1="0" y1="0" x2="1" y2="1"><stop offset=".4" stop-color="#000" stop-opacity="0"/>'
                f'<stop offset="1" stop-color="#000" stop-opacity="{v / 100}"/></linearGradient>'
            )
        sh = t["shadow"]
        return (
            f'<defs><filter id="sh" x="-20%" y="-20%" width="140%" height="150%"><feDropShadow dx="3" dy="4" stdDeviation="4" '
            f'flood-color="#000" flood-opacity="{sh}"/></filter>'
            f'<filter id="shs" x="-20%" y="-30%" width="140%" height="190%"><feDropShadow dx="2" dy="3" stdDeviation="2.5" '
            f'flood-color="#000" flood-opacity="{sh}"/></filter>{stops}</defs>'
        )

    def render(self):
        faces = "".join(
            f"@font-face{{font-family:'Fredoka';font-weight:{w};src:url(data:font/woff;base64,{font_b64(w, ch)}) format('woff');}}"
            for w, ch in self.used.items() if ch
        )
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.w}" height="{self.h}" viewBox="0 0 {self.w} {self.h}" '
            f'role="img" aria-label="{escape(self.label, quote=True)}"><style>{faces}'
            f'text{{font-family:Fredoka,"Segoe UI",system-ui,sans-serif;font-kerning:none;font-feature-settings:"kern" 0}}</style>{self.defs()}{"".join(self.body)}</svg>'
        )


def fmt(n):
    return f"{int(n):,}"


# --------------------------------------------------------------------------- assets
def build_banner(T, cfg, _data):
    H = 336
    s = Svg(W, H, T, f'{cfg["greeting"]} {cfg["role"]}')
    s.panel()
    s.add(f'<clipPath id="pc"><rect x="1" y="1" width="{W - 2}" height="{H - 2}" rx="28"/></clipPath><g clip-path="url(#pc)">')
    s.blob(38, 44, 44, PASTEL["peach"], 1, -8)
    s.blob(742, 92, 62, PASTEL["blue"], 2, 12)
    s.blob(636, 52, 28, PASTEL["mint"], 3, -15)
    s.blob(800, 196, 38, PASTEL["peach"], 4, 20)
    s.blob(560, 168, 20, PASTEL["lilac"] if T["name"] == "light" else "#c9b8f5", 5, 5)
    s.add("</g>")
    s.text(48, 108, cfg["greeting"], 58, 700, T["text"])
    s.text(48, 154, cfg["role"], 28, 600, T["role"])
    y = 192
    for line in wrap(cfg["pitch"], 19, 500, 500):
        s.text(48, y, line, 19, 500, T["text2"])
        y += 25
    # info cards
    cards = cfg["info_cards"]
    widths = [max(tw(c["title"], 15, 700), tw(c["sub"], 13, 500)) + 56 + 22 for c in cards]
    gap = 14
    x = 28
    for c, w in zip(cards, widths):
        s.card(x, 246, w, 62, 20, "shs")
        s.icon(c["icon"], x + 18, 262, 22, T["role"])
        s.text(x + 52, 272, c["title"], 15, 700, T["text"])
        s.text(x + 52, 291, c["sub"], 13, 500, T["muted"])
        x += w + gap
    return s


def build_heading(T, text, color, note=None):
    s = Svg(W, 56, T, text)
    s.blob(24, 28, 13, PASTEL[color] if T["name"] == "light" else T["dots"][color], zlib.crc32(text.encode()) % 97, 8)
    s.text(50, 38, text, 30, 700, T["text"])
    if note:
        s.text(W - 6, 36, note, 14, 500, T["muted"], "end")
    return s


def build_subheading(T, text):
    s = Svg(W, 34, T, text)
    s.text(6, 24, text, 16, 600, T["muted"])
    return s


def build_linkchip(T, label, color):
    w = tw(label, 16, 700) + 48
    s = Svg(round(w + 10), 54, T, label)
    s.clay(4, 4, w, 40, 20, TILE[color], hi=0.45, lo=0.12, shadow="shs")
    s.text(4 + w / 2, 30, label, 16, 700, INK, "middle")
    return s


def build_chip(T, label, color):
    fs = 14
    w = 16 + 10 + 8 + tw(label, fs, 600) + 16
    s = Svg(round(w + 10), 46, T, label)
    s.card(4, 4, w, 34, 17, "shs")
    s.add(f'<circle cx="{4 + 20}" cy="21" r="5" fill="{T["dots"][color]}"/>')
    s.text(4 + 34, 26, label, fs, 600, T["text"])
    return s


def build_stack(T, cfg, _d):
    s = Svg(W, 100, T, "Tech stack")
    s.panel()
    pad, label_w, row_h, chip_h, gap = 28, 140, 42, 34, 10
    y = 26
    for grp in cfg["stack"]:
        x0 = pad + label_w
        x, rows = x0, 1
        placed = []
        for item in grp["items"]:
            w = 16 + 10 + 8 + tw(item, 14, 600) + 16
            if x + w > W - pad:
                x, rows = x0, rows + 1
            placed.append((item, x, rows - 1, w))
            x += w + gap
        s.text(pad, y + 23, grp["group"], 16, 700, T["text"])
        for item, px, r, w in placed:
            cy = y + r * row_h
            s.card(px, cy, w, chip_h, 17, "shs")
            s.add(f'<circle cx="{px + 20:.1f}" cy="{cy + 17}" r="5" fill="{T["dots"][grp["color"]]}"/>')
            s.text(px + 34, cy + 22, item, 14, 600, T["text"])
        y += rows * row_h + 8
    s.h = y + 14
    # panel was drawn with old height: redraw
    s.body[0] = (
        f'<rect x="1" y="1" width="{W - 2}" height="{s.h - 2}" rx="28" fill="{T["panel"]}" '
        f'stroke="{T["border"]}" stroke-opacity="{T["border_op"]}" stroke-width="2"/>'
    )
    return s


def build_oss_card(T, item, data):
    H = 108
    s = Svg(W, H, T, f'{item["title"]}: {item["text"]}')
    cx, cy, cw, ch = 6, 4, W - 12, 92
    s.card(cx, cy, cw, ch, 24)
    # monogram tile
    s.clay(cx + 22, cy + 18, 56, 56, 18, TILE[item["color"]], hi=0.45, lo=0.12, shadow="shs")
    s.text(cx + 50, cy + 54, item["monogram"], 22, 700, INK, "middle")
    # pill
    count = data.get("counts", {}).get(item["id"])
    if count is not None:
        pill_num, pill_label = fmt(count), item.get("count_label", "")
    elif "pill" in item:
        pill_num, pill_label = None, item["pill"]
    else:
        pill_num, pill_label = None, item.get("fallback_pill", "")
    pw = 0
    if pill_num:
        pw = tw(pill_num, 20, 700) + 8 + tw(pill_label, 14, 600) + 40
    elif pill_label:
        pw = tw(pill_label, 15, 700) + 40
    px = cx + cw - 24 - pw
    if pw:
        s.clay(px, cy + 26, pw, 40, 20, TILE[item["color"]], hi=0.45, lo=0.12, shadow="shs")
        if pill_num:
            s.text(px + 20, cy + 53, pill_num, 20, 700, INK)
            s.text(px + 20 + tw(pill_num, 20, 700) + 8, cy + 53, pill_label, 14, 600, INK, opacity=0.8)
        else:
            s.text(px + pw / 2, cy + 52, pill_label, 15, 700, INK, "middle")
    text_x = cx + 100
    max_w = (px if pw else cx + cw) - 24 - text_x
    lines = wrap(item["text"], 14.5, 500, max_w)[:2]
    block = 22 + 6 + len(lines) * 20
    top = cy + (ch - block) / 2
    s.text(text_x, top + 20, item["title"], 20, 700, T["text"])
    for i, ln in enumerate(lines):
        s.text(text_x, top + 20 + 26 + i * 20, ln, 14.5, 500, T["text2"])
    return s


def build_stats(T, cfg, d):
    H = 292
    s = Svg(W, H, T, "GitHub stats")
    s.panel()
    s.text(28, 50, "On GitHub", 26, 700, T["text"])
    s.text(W - 28, 48, f"redrawn every night · {d['date']}", 14, 500, T["muted"], "end")
    tiles = [
        ("blue", "activity", fmt(d["contributions"]), "contributions in the last year"),
        ("mint", "flame", fmt(d["streak"]), "day current streak"),
        ("peach", "eye", fmt(d["reviews"]), "pull requests reviewed"),
        ("lilac", "pr", fmt(d["prs"]), "pull requests opened"),
    ]
    gap, pad = 16, 28
    tw_ = (W - 2 * pad - 3 * gap) / 4
    for i, (color, icon, num, label) in enumerate(tiles):
        x, y = pad + i * (tw_ + gap), 76
        s.clay(x, y, tw_, 124, 22, TILE[color], hi=0.45, lo=0.12)
        s.icon(icon, x + tw_ - 42, y + 16, 24, INK, 0.55)
        s.text(x + 18, y + 64, num, 38, 700, INK)
        for j, ln in enumerate(wrap(label, 14, 600, tw_ - 36)):
            s.text(x + 18, y + 90 + j * 18, ln, 14, 600, INK, opacity=0.78)
    pills = [
        ("folder", fmt(d["repos"]), "public repos"),
        ("flame", fmt(d["longest"]), "day longest streak (past year)"),
        ("users", fmt(d["followers"]), "followers"),
    ]
    widths = [28 + 22 + tw(n, 18, 700) + 8 + tw(l, 14, 600) + 22 for _, n, l in pills]
    # distribute the leftover space evenly so the row spans the panel
    extra = (W - 2 * pad - sum(widths) - 2 * gap) / 3
    x = pad
    for (icon, num, label), w in zip(pills, widths):
        w += extra
        s.card(x, 218, w, 48, 20, "shs")
        s.icon(icon, x + 18, 218 + 13, 22, T["role"])
        s.text(x + 50, 218 + 31, num, 18, 700, T["text"])
        s.text(x + 50 + tw(num, 18, 700) + 8, 218 + 31, label, 14, 600, T["text2"])
        x += w + gap
    return s


def build_languages(T, cfg, d):
    langs = d["languages"]
    H = 70 + 36 * ((len(langs) + 2) // 3) + 30
    s = Svg(W, H, T, "Top languages")
    s.panel()
    s.text(28, 50, "Top languages", 22, 700, T["text"])
    s.text(W - 28, 48, "by code size · public repos", 14, 500, T["muted"], "end")
    bx, by, bw, bh = 28, 70, W - 56, 24
    cid = s.uid("lc")
    s.add(f'<clipPath id="{cid}"><rect x="{bx}" y="{by}" width="{bw}" height="{bh}" rx="12"/></clipPath>')
    s.add(f'<rect x="{bx}" y="{by}" width="{bw}" height="{bh}" rx="12" fill="{T["empty"]}"/>')
    s.add(f'<g clip-path="url(#{cid})">')
    x = bx
    for i, (name, pct) in enumerate(langs):
        w = bw * pct / 100
        s.add(f'<rect x="{x:.2f}" y="{by}" width="{w + 0.5:.2f}" height="{bh}" fill="{LANG_COLORS[i % 5]}"/>')
        x += w
    s.add("</g>")
    s.add(f'<rect x="{bx}" y="{by}" width="{bw}" height="{bh}" rx="12" fill="url(#hi45)" opacity=".5"/>')
    colw = (W - 56) / 3
    for i, (name, pct) in enumerate(langs):
        cx = 28 + (i % 3) * colw
        cy = by + bh + 34 + (i // 3) * 34
        s.add(f'<circle cx="{cx + 7:.1f}" cy="{cy - 5}" r="7" fill="{LANG_COLORS[i % 5]}"/>')
        s.text(cx + 22, cy, name, 16, 700, T["text"])
        s.text(cx + 22 + tw(name, 16, 700) + 8, cy, f"{pct:.1f}%", 15, 500, T["muted"])
    return s


# --------------------------------------------------------------------------- data
GQL = """
query($login:String!%(vars)s){
  user(login:$login){
    followers{totalCount}
    pullRequests{totalCount}
    repositories(ownerAffiliations:OWNER,isFork:false,privacy:PUBLIC,first:100,orderBy:{field:PUSHED_AT,direction:DESC}){
      totalCount
      nodes{ stargazerCount languages(first:8,orderBy:{field:SIZE,direction:DESC}){edges{size node{name}}} }
    }
    contributionsCollection{
      contributionCalendar{ totalContributions weeks{ contributionDays{ date contributionCount } } }
    }
  }
  %(searches)s
}
"""


def gql(query, variables, token):
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": query, "variables": variables}).encode(),
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json", "User-Agent": "profile-readme-generator"},
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        out = json.load(r)
    if out.get("errors"):
        raise RuntimeError(json.dumps(out["errors"]))
    return out["data"]


def shape(days, languages, base, cfg):
    """days: [(date, count)] sorted ascending. Builds everything the assets need."""
    counts = {d: c for d, c in days}
    ordered = sorted(counts)
    today = ordered[-1]
    i = len(ordered) - 1
    if counts[today] == 0:
        i -= 1
    streak = 0
    while i >= 0 and counts[ordered[i]] > 0:
        streak += 1
        i -= 1
    longest = run = 0
    for dstr in ordered:
        run = run + 1 if counts[dstr] > 0 else 0
        longest = max(longest, run)
    # last 26 weeks as Sunday-first columns
    cols, col = [], [None] * 7
    for dstr in ordered:
        day = dt.date.fromisoformat(dstr)
        wd = (day.weekday() + 1) % 7
        if wd == 0 and any(v is not None for v in col):
            cols.append(col)
            col = [None] * 7
        col[wd] = counts[dstr]
    cols.append(col)
    cols = cols[-26:]
    # month labels: find column whose Sunday starts a new month
    last_day = dt.date.fromisoformat(today)
    n = len(cols)
    sunday_last = last_day - dt.timedelta(days=(last_day.weekday() + 1) % 7)
    months, prev = [], None
    for ci in range(n):
        sun = sunday_last - dt.timedelta(weeks=n - 1 - ci)
        m = sun.strftime("%b")
        if m != prev and (not months or ci - months[-1][0] >= 3):
            months.append((ci, m))
        prev = m
    base.update(streak=streak, longest=longest, weeks=cols, months=months, languages=languages)
    return base


def fetch_live(cfg, token):
    queries = {it["id"]: it["count_query"] for it in cfg["open_source"] if "count_query" in it}
    queries["__reviews"] = f"is:pr reviewed-by:{cfg['login']} -author:{cfg['login']}"
    keys = list(queries)
    variables = {"login": cfg["login"]}
    vars_decl, searches = "", ""
    for i, k in enumerate(keys):
        variables[f"q{i}"] = queries[k]
        vars_decl += f",$q{i}:String!"
        searches += f"s{i}: search(query:$q{i}, type:ISSUE, first:1){{issueCount}}\n"
    data = gql(GQL % {"vars": vars_decl, "searches": searches}, variables, token)
    u = data["user"]
    cal = u["contributionsCollection"]["contributionCalendar"]
    days = [(d["date"], d["contributionCount"]) for w in cal["weeks"] for d in w["contributionDays"]]
    sizes, stars = {}, 0
    for repo in u["repositories"]["nodes"]:
        stars += repo["stargazerCount"]
        for e in repo["languages"]["edges"]:
            sizes[e["node"]["name"]] = sizes.get(e["node"]["name"], 0) + e["size"]
    for ex in cfg.get("exclude_languages", []):
        sizes.pop(ex, None)
    total = sum(sizes.values()) or 1
    langs = [(n, 100 * v / total) for n, v in sorted(sizes.items(), key=lambda kv: -kv[1])[:5]]
    counts = {k: data[f"s{i}"]["issueCount"] for i, k in enumerate(keys) if k != "__reviews"}
    base = dict(
        date=dt.date.today().strftime("%d %b %Y").lstrip("0"),
        contributions=cal["totalContributions"], followers=u["followers"]["totalCount"],
        repos=u["repositories"]["totalCount"], stars=stars, prs=u["pullRequests"]["totalCount"],
        reviews=data[f"s{keys.index('__reviews')}"]["issueCount"], counts=counts,
    )
    return shape(days, langs, base, cfg)


def fake(cfg):
    rnd = random.Random(7)
    start = dt.date(2026, 12, 8) - dt.timedelta(days=364)
    days = []
    for i in range(365):
        d = start + dt.timedelta(days=i)
        c = 0 if rnd.random() < 0.28 else int(rnd.expovariate(1 / 6)) + 1
        days.append((d.isoformat(), c))
    base = dict(
        date="8 Dec 2026", contributions=sum(c for _, c in days), followers=11, repos=40, stars=1, prs=321,
        reviews=187, counts={"tcsa": 14, "reviews": 112},
    )
    langs = [("C#", 71.6), ("HTML", 16.1), ("CSS", 3.9), ("TypeScript", 2.6), ("JavaScript", 2.5)]
    return shape(days, langs, base, cfg)


# --------------------------------------------------------------------------- README
def pic(name, alt, href=None, width=W):
    img = (
        f'<picture><source media="(prefers-color-scheme: dark)" srcset="assets/{name}-dark.svg">'
        f'<img alt="{escape(alt, quote=True)}" src="assets/{name}-light.svg" width="{width}"></picture>'
    )
    return f'<a href="{href}">{img}</a>' if href else img


def build_readme(cfg, sizes):
    out = []
    out.append(f'<p>{pic("banner", cfg["greeting"] + " " + cfg["role"])}</p>')
    out.append("<p>" + "&nbsp;".join(pic(f"link-{l['slug']}", l["label"], l["url"], sizes[f"link-{l['slug']}"]) for l in cfg["links"]) + "</p>")
    out.append(f'<p>{pic("h-opensource", "Open source")}</p>')
    for it in cfg["open_source"]:
        out.append(f'<p>{pic("oss-" + it["id"], it["title"] + ": " + it["text"], it["url"])}</p>')
    org = cfg["reviewed_org"]
    out.append(f'<p>{pic("sub-reviewed", "Projects I have reviewed")}</p>')
    chips = []
    for r in cfg["reviewed_repos"]:
        href = f"https://github.com/{org}/{r['repo']}/pulls?q=is%3Apr+reviewed-by%3A{cfg['login']}"
        chips.append(pic(f"rv-{r['slug']}", r["label"], href, sizes[f"rv-{r['slug']}"]))
    out.append("<p>" + "&nbsp;".join(chips) + "</p>")
    out.append(f'<p>{pic("h-stack", "Tech stack")}</p>')
    out.append(f'<p>{pic("stack", "Tech stack")}</p>')
    out.append(f'<p>{pic("h-github", "GitHub")}</p>')
    out.append(f'<p>{pic("stats", "GitHub stats")}</p>')
    out.append(f'<p>{pic("languages", "Top languages")}</p>')
    out.append(
        "<sub>The images above are generated by <a href=\"scripts/generate.py\">scripts/generate.py</a> "
        "from <a href=\"config.json\">config.json</a> and redrawn every night by a GitHub Action.</sub>"
    )
    return "\n\n".join(out) + "\n"


# --------------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mock", action="store_true")
    args = ap.parse_args()
    cfg = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
    if args.mock:
        data = fake(cfg)
    else:
        token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
        if not token:
            sys.exit("Set GITHUB_TOKEN (or GH_TOKEN), or pass --mock")
        data = fetch_live(cfg, token)  # raises on failure -> workflow fails, old assets stay
    ASSETS.mkdir(exist_ok=True)
    sizes = {}

    def emit(name, builder):
        for T in THEMES:
            svg = builder(T)
            (ASSETS / f"{name}-{T['name']}.svg").write_text(svg.render(), encoding="utf-8")
            sizes[name] = svg.w

    emit("banner", lambda T: build_banner(T, cfg, data))
    emit("h-opensource", lambda T: build_heading(T, "Open source", "blue"))
    emit("h-stack", lambda T: build_heading(T, "Tech stack", "peach"))
    emit("h-github", lambda T: build_heading(T, "GitHub", "mint"))
    emit("sub-reviewed", lambda T: build_subheading(T, "Projects I've reviewed (click to see my reviews)"))
    for l in cfg["links"]:
        emit(f"link-{l['slug']}", lambda T, l=l: build_linkchip(T, l["label"], l["color"]))
    for it in cfg["open_source"]:
        emit(f"oss-{it['id']}", lambda T, it=it: build_oss_card(T, it, data))
    for i, r in enumerate(cfg["reviewed_repos"]):
        color = ["blue", "peach", "mint", "lilac"][i % 4]
        emit(f"rv-{r['slug']}", lambda T, r=r, color=color: build_chip(T, r["label"], color))
    emit("stack", lambda T: build_stack(T, cfg, data))
    emit("stats", lambda T: build_stats(T, cfg, data))
    emit("languages", lambda T: build_languages(T, cfg, data))
    (ROOT / "README.md").write_text(build_readme(cfg, sizes), encoding="utf-8")
    if MISSING:
        print("warning: glyphs missing from Fredoka:", "".join(sorted(MISSING)))
    print("done:", len(list(ASSETS.glob("*.svg"))), "svg files")


if __name__ == "__main__":
    main()
