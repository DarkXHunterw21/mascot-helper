#!/usr/bin/env python3
"""
Kiko 4 - a full-body anime desktop companion who lives on your screen, talks with
you, learns from you and dresses for the weather (original character).

WHAT SHE DOES
  * Stands on your taskbar, walks, sits with her legs swinging, hops onto the
    title bar of the window you're using and rides along when you move it.
    Close/minimize it and she falls off. Guards the close button.
  * Pick her up and THROW her - she flies, bounces off screen edges and lands.
  * Types along with you, cheers you on, sleeps when you're away.
  * DRESSES FOR THE WEATHER (live, from Open-Meteo):
        hot  -> straw sun hat, T-shirt, shorts      cold -> coat, scarf, beanie, mittens
        rain -> raincoat, rain boots, umbrella (she floats down with it!)
        snow -> winter clothes + falling snowflakes
  * TALK TO HER: double-click her (or right-click > Talk to Kiko).
        - solves math: "12*7", "15% of 360", "sqrt 144", "solve 2x+3=11", "x^2-5x+6=0"
        - converts units: "10 km to miles", "100 f to c"
        - reminders: "remind me in 10 minutes to stretch"
        - time, date, weather, jokes
        - LEARNS: "my name is ...", "remember that ...", "I like ...",
          "when I say good morning, say good morning sunshine!"
          and if she doesn't know an answer she asks you to teach her.
        - optional AI brain for any question: Claude (API key) or Ollama (free, local).
  * Remembers how you treat her: head pats make her like you more (she blushes
    and gets affectionate), too many pokes and throws make her grumpy.

CONTROLS
  Drag body = pick up / throw.    Stroke her head = pat.     Double-click = chat.
  Ctrl + mouse wheel over her = resize.                       Right-click = menu.

Needs only Python 3.8+ (tkinter ships with Python). Best on Windows 10/11.
Run:   python kiko_mascot.py          (Windows: rename to .pyw for no console)
Her memory is saved in  ~/.kiko_memory.json  (delete it to start fresh).
"""
import ast
import base64
import datetime
import difflib
import json
import math
import os
import random
import re
import shutil
import subprocess
import sys
import threading
import time
import queue
import urllib.error
import urllib.parse
import urllib.request

import functools

try:
    import tkinter as tk
except ImportError:
    tk = None
try:                                    # optional: "pip install pillow" gives the smooth, soft-shaded look
    from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont
    try:
        from PIL import ImageTk
    except Exception:
        ImageTk = None
    HAVE_PIL = True
except Exception:
    HAVE_PIL = False
try:                                    # optional: kiko3d.py next to this file gives her a real 3D body
    import kiko3d
    KIKO3D_ERR = None
except Exception as _e:
    kiko3d, KIKO3D_ERR = None, str(_e)
    ImageTk = None

WIN = sys.platform.startswith("win")
MAC = sys.platform == "darwin"

if WIN:
    import ctypes
    from ctypes import wintypes
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass

NAME = "Kiko"
SETTINGS_PATH = os.path.join(os.path.expanduser("~"), ".kiko_mascot4.json")
MEMORY_PATH = os.path.join(os.path.expanduser("~"), ".kiko_memory.json")
KEY = "#fe01fe"
INK = "#3d2a36"
SKIN = "#ffe9dc"
BLUSH = "#ff9fb6"
WHITE = "#ffffff"
MOUTH = "#a8344f"
FONT = "Segoe UI" if WIN else ("Helvetica" if MAC else "DejaVu Sans")

# character space: x 0..320 (centre 160), y 0..770. The hip is the anchor point.
OFFX, TOP_PAD = 20, 30
BASE_W, CHAR_H = 360, 770
HIP_Y, FOOT_Y = 430, 742
FOOT = FOOT_Y - HIP_Y
HEAD_K, HEAD_PY = 0.74, 212          # the head is drawn at 74% size, pivoting at the chin
SIZES = {"Small": 0.45, "Medium": 0.6, "Large": 0.75, "Huge": 0.95, "Giant": 1.2}
SLEEPY_AFTER, SLEEP_AFTER = 90, 180
GRAVITY = 2600.0
REGIONS = ("hat_item", "eyewear_item", "umbrella_item", "ahoge", "hand", "cheek", "face", "headtop", "hair",
           "body")
CRAWL_G = 108          # how far below the hip her hands/knees touch the ground when crawling
# window layouts per pose: (width, height, x offset, y offset) in character units
VIEWS = {"stand": (BASE_W, CHAR_H + TOP_PAD, OFFX, TOP_PAD), "lie": (800, 340, 290, -282),
         "crawl+": (690, 350, 90, -250), "crawl-": (690, 350, 280, -250),
         "swim+": (790, 480, 120, -200), "swim-": (790, 480, 330, -200),
         "big": (1100, 950, 390, 90),
         "3d": (640, 1140, 160, 170), "3dbig": (1500, 1140, 590, 170)}       # windows for the 3D body         # roomy: turning over, flips, cartwheels, sword swings
CART_T = 1.0                                 # seconds for one cartwheel
GROUNDED = ("stand", "walk", "run", "dance", "katana", "stretch")
SPECIAL_MODES = ("lie", "crawl", "pushup", "swim", "katana", "cartwheel", "run", "stretch", "custom")
DIRECT_POSES = ("crawl", "pushup", "swim", "katana", "katana2")      # hand targets worked out per frame
MOVE_SPEED = {"walk": 170, "crawl": 55, "run": 430, "swim": 120, "cartwheel": 290}
# katana routine: (time, hand x, hand y, blade angle [0 = up, clockwise], body lean, two hands?, slashing?)
KATANA_KEYS = [
    (0.00, 236, 300, 150, 0, 0, 0), (0.35, 240, 250, 20, -2, 0, 0), (0.80, 258, 156, 30, -7, 0, 0),
    (0.98, 124, 366, -130, 10, 1, 1), (1.35, 124, 366, -128, 8, 1, 0), (1.65, 84, 300, -90, -8, 1, 0),
    (1.83, 286, 292, -270, 9, 1, 1), (2.25, 286, 292, -272, 6, 1, 0), (2.60, 176, 128, -360, -5, 1, 0),
    (2.76, 176, 384, -180, 13, 1, 1), (3.20, 176, 384, -180, 10, 1, 0), (3.60, 244, 290, -315, 0, 0, 0),
    (4.10, 236, 300, -210, 0, 0, 0)]
KATANA_T = KATANA_KEYS[-1][0]
DANCE_MOVES = [("up", "up"), ("hips", "up"), ("up", "hips"), ("wave", "hips"), ("hips", "wave"),
               ("peace", "peace"), ("cheek", "cheek"), ("flail", "flail")]
DANCE_FACES = ["happy", "wink", "excited", "cheerful", "love"]
EYEWEAR = {"none": "No glasses", "round": "Round glasses", "square": "Square glasses", "sun": "Sunglasses",
           "heart": "Heart sunglasses", "star": "Star glasses"}


# =========================================================================== helpers
def ease(t):
    t = 0.0 if t < 0 else 1.0 if t > 1 else t
    return t * t * (3 - 2 * t)


def clamp(v, a, b):
    return a if v < a else b if v > b else v


@functools.lru_cache(maxsize=8192)
def blend(c1, c2, t):
    t = clamp(t, 0.0, 1.0)
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


_SPL = {}


def spline(pts, closed=False, n=6):
    """Smooth curve through the points (Catmull-Rom)."""
    p = list(pts)
    m = len(p)
    if m < 3:
        return p
    w = _SPL.get(n)
    if w is None:
        w = _SPL[n] = [((-t + 2 * t * t - t ** 3) / 2, (2 - 5 * t * t + 3 * t ** 3) / 2,
                        (t + 4 * t * t - 3 * t ** 3) / 2, (-t * t + t ** 3) / 2) for t in (k / n for k in range(n))]
    out = []
    ap = out.append
    for i in (range(m) if closed else range(m - 1)):
        x0, y0 = p[i - 1] if (closed or i > 0) else p[i]
        x1, y1 = p[i]
        x2, y2 = p[(i + 1) % m]
        x3, y3 = p[(i + 2) % m] if (closed or i + 2 < m) else p[i + 1]
        for b0, b1, b2, b3 in w:
            ap((b0 * x0 + b1 * x1 + b2 * x2 + b3 * x3, b0 * y0 + b1 * y1 + b2 * y2 + b3 * y3))
    if not closed:
        out.append(p[-1])
    return out


def ellipse_pts(cx, cy, rx, ry, ang=0.0, n=28):
    c, s = math.cos(ang), math.sin(ang)
    out = []
    for i in range(n):
        t = 2 * math.pi * i / n
        x, y = math.cos(t) * rx, math.sin(t) * ry
        out.append((cx + x * c - y * s, cy + x * s + y * c))
    return out


def star_pts(cx, cy, r, inner=0.45, n=5):
    return [(cx + math.cos(-math.pi / 2 + i * math.pi / n) * (r if i % 2 == 0 else r * inner),
             cy + math.sin(-math.pi / 2 + i * math.pi / n) * (r if i % 2 == 0 else r * inner)) for i in range(n * 2)]


def heart_pts(cx, cy, s):
    pts = []
    for i in range(28):
        t = 2 * math.pi * i / 28
        x = 16 * math.sin(t) ** 3
        y = -(13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t))
        pts.append((cx + x * s / 17, cy + y * s / 17))
    return pts


def sparkle_pts(x, y, s):
    k = s * 0.22
    return [(x, y - s), (x + k, y - k), (x + s, y), (x + k, y + k), (x, y + s), (x - k, y + k), (x - s, y), (x - k, y - k)]


def ik(sh, target, l1, l2, pref):
    dx, dy = target[0] - sh[0], target[1] - sh[1]
    d0 = math.hypot(dx, dy) or 1e-6
    ux, uy = dx / d0, dy / d0
    d = clamp(d0, abs(l1 - l2) + 2, l1 + l2 - 0.5)
    hand = (sh[0] + ux * d, sh[1] + uy * d)
    a = (l1 * l1 - l2 * l2 + d * d) / (2 * d)
    h = math.sqrt(max(0.0, l1 * l1 - a * a))
    bx, by = sh[0] + ux * a, sh[1] + uy * a
    e1, e2 = (bx - uy * h, by + ux * h), (bx + uy * h, by - ux * h)
    s1 = (e1[0] - sh[0]) * pref[0] + (e1[1] - sh[1]) * pref[1]
    s2 = (e2[0] - sh[0]) * pref[0] + (e2[1] - sh[1]) * pref[1]
    return (e1 if s1 >= s2 else e2), hand


def capsule_pts(a, b, ra, rb, n=6):
    """Outline of a tapered tube from a (radius ra) to b (radius rb) with round ends."""
    ang = math.atan2(b[1] - a[1], b[0] - a[0])
    pts = []
    for i in range(n + 1):
        t = ang - math.pi / 2 + math.pi * i / n
        pts.append((b[0] + math.cos(t) * rb, b[1] + math.sin(t) * rb))
    for i in range(n + 1):
        t = ang + math.pi / 2 + math.pi * i / n
        pts.append((a[0] + math.cos(t) * ra, a[1] + math.sin(t) * ra))
    return pts


def tube_pts(pts, rr, cap_start=True, cap_end=False, n=6):
    """Outline of fabric wrapped around a limb: round where it joins the body, flat at the hem."""
    m = len(pts)
    norms = []
    for i in range(m):
        a = pts[max(0, i - 1)]
        b = pts[min(m - 1, i + 1)]
        dx, dy = b[0] - a[0], b[1] - a[1]
        d = math.hypot(dx, dy) or 1.0
        norms.append((-dy / d, dx / d))
    left = [(p[0] + nx * r, p[1] + ny * r) for p, (nx, ny), r in zip(pts, norms, rr)]
    right = [(p[0] - nx * r, p[1] - ny * r) for p, (nx, ny), r in zip(pts, norms, rr)]
    out = list(left)
    if cap_end:
        an = math.atan2(norms[-1][1], norms[-1][0])
        p, r = pts[-1], rr[-1]
        out += [(p[0] + math.cos(an - math.pi * k / n) * r, p[1] + math.sin(an - math.pi * k / n) * r)
                for k in range(1, n)]
    out += list(reversed(right))
    if cap_start:
        an = math.atan2(norms[0][1], norms[0][0])
        p, r = pts[0], rr[0]
        out += [(p[0] + math.cos(an + math.pi - math.pi * k / n) * r, p[1] + math.sin(an + math.pi - math.pi * k / n) * r)
                for k in range(1, n)]
    return out


def chain_slice(pts, rr, t0, t1):
    """Part of a limb between fractions t0..t1 of its length (0 = top, 1 = end)."""
    seg = [math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]) for i in range(len(pts) - 1)]
    total = sum(seg) or 1.0

    def at(t):
        d = clamp(t, 0, 1) * total
        for i, ln in enumerate(seg):
            if d <= ln or i == len(seg) - 1:
                f = 0.0 if ln == 0 else clamp(d / ln, 0, 1)
                return ((pts[i][0] + (pts[i + 1][0] - pts[i][0]) * f, pts[i][1] + (pts[i + 1][1] - pts[i][1]) * f),
                        rr[i] + (rr[i + 1] - rr[i]) * f, i)
            d -= ln

    p0, r0, i0 = at(t0)
    p1, r1, i1 = at(t1)
    out, orr = [p0], [r0]
    for k in range(i0 + 1, i1 + 1):
        out.append(pts[k])
        orr.append(rr[k])
    out.append(p1)
    orr.append(r1)
    return out, orr


TOP_R = [(174, 234), (196, 242), (216, 252), (225, 268), (220, 290), (217, 308), (212, 332), (206, 356)]
_HIP = [(356, 46), (384, 52), (404, 57), (428, 56), (446, 46), (700, 64)]


def hip_half(y):
    for (y0, w0), (y1, w1) in zip(_HIP, _HIP[1:]):
        if y <= y1:
            return w0 + (w1 - w0) * clamp((y - y0) / (y1 - y0), 0, 1)
    return _HIP[-1][1]


def top_pts(hem, loose=0.0, flare=0.0):
    """A top that follows her body: shoulders, chest, waist, then down to the hem."""
    k = 1 + loose * .07
    right = [(160 + (x - 160) * k + (loose * 2.5 if y > 280 else 0), y) for x, y in TOP_R if y < hem - 6]
    if hem > 356:
        right.append((160 + hip_half(hem) * k + loose * 4 + flare, hem))
    left = [(320 - x, y) for x, y in reversed(right)]
    return right + [(160, hem + 3)] + left, right


def lum(c):
    try:
        r, g, b = (int(c[i:i + 2], 16) / 255 for i in (1, 3, 5))
        return .3 * r + .59 * g + .11 * b
    except Exception:
        return .5


# =========================================================================== wardrobe ("the vault")
# Every item is an original design. Colours can be changed per category in the vault.
WARDROBE = {
    "hair": {"bob": "Bob", "long": "Long", "twintails": "Twin-tails", "sidetail": "Side tail",
             "ponytail": "High ponytail", "buns": "Space buns", "pixie": "Pixie cut", "braid": "Side braid"},
    "top": {
        "uniform": dict(label="School cardigan", col="#f3e4c6", col2="#d9475d", sleeve="long", loose=.3, hem=392),
        "hoodie": dict(label="Hoodie", col="#b9d4f5", col2=WHITE, sleeve="long", loose=.7, hem=410),
        "sweater": dict(label="Knit sweater", col="#f6b6c6", col2="#de8ea3", sleeve="long", loose=.5, hem=408),
        "bigtee": dict(label="Oversized tee", col="#232026", col2="#e0344c", sleeve="elbow", loose=.9, hem=428),
        "blouse": dict(label="Ribbon blouse", col="#f7d54e", col2="#2b2228", sleeve="short", loose=.2, hem=392),
        "sailor": dict(label="Sailor top", col=WHITE, col2="#2c3e7a", sleeve="long", loose=.25, hem=392),
        "jersey": dict(label="Sports jersey", col="#ff5c6c", col2=WHITE, sleeve="short", loose=.4, hem=400),
        "turtleneck": dict(label="Turtleneck", col="#3b3a4a", col2="#55546a", sleeve="long", loose=.1, hem=394),
        "flannel": dict(label="Flannel shirt", col="#c0392b", col2="#2c2c3a", sleeve="long", loose=.45, hem=404),
        "tshirt": dict(label="Star T-shirt", col=WHITE, col2="#ffc93c", sleeve="short", loose=.3, hem=396),
        "shirt_tie": dict(label="Shirt & tie", col=WHITE, col2="#2c3e7a", sleeve="long", loose=.2, hem=392),
        "pajama": dict(label="Star pajamas", col="#4a5aa8", col2="#ffe27a", sleeve="long", loose=.5, hem=404),
    },
    "outer": {
        "none": dict(label="No jacket"),
        "bomber": dict(label="Bomber jacket", col="#4b5d3a", col2="#e07b39"),
        "denim": dict(label="Denim jacket", col="#5a7fb5", col2="#f2c94c"),
        "leather": dict(label="Leather jacket", col="#2a2428", col2="#c9c3cc"),
        "varsity": dict(label="Varsity jacket", col="#8e2c3e", col2="#f4efe6"),
        "vest": dict(label="Tactical vest", col="#3f4a35", col2="#b59a5a"),
        "puffer": dict(label="Puffer jacket", col="#e0779c", col2="#f7c6d6"),
        "longcoat": dict(label="Long coat", col="#7a5a4a", col2="#c9a87a"),
        "raincoat": dict(label="Raincoat", col="#ffd34d", col2="#8a5a2a"),
    },
    "bottom": {
        "pleated": dict(label="Pleated skirt", col="#3e4a6e", kind="skirt", hem=488),
        "plaid": dict(label="Plaid skirt", col="#7a2e3a", col2="#2c2c3a", kind="skirt", hem=484),
        "longskirt": dict(label="Long skirt", col="#c9b8e8", kind="skirt", hem=640),
        "shorts": dict(label="Denim shorts", col="#3f5f8a", kind="shorts", len=.3, loose=2),
        "jeans": dict(label="Jeans", col="#355a8c", kind="pants", loose=1.5),
        "cargo": dict(label="Cargo pants", col="#5c6b45", col2="#46523a", kind="pants", loose=6),
        "joggers": dict(label="Joggers", col="#3a3a48", col2=WHITE, kind="pants", loose=4),
        "track": dict(label="Track pants", col="#1f4f8a", col2=WHITE, kind="pants", loose=3),
        "pjpants": dict(label="Pajama pants", col="#4a5aa8", col2="#ffe27a", kind="pants", loose=6),
    },
    "legs": {
        "bare": dict(label="Bare legs"),
        "ankle": dict(label="Ankle socks", col=WHITE, t0=.9),
        "knee": dict(label="Knee socks", col="#2c3150", t0=.55),
        "thigh": dict(label="Thigh-highs", col="#2b2228", t0=.2),
        "tights": dict(label="Tights", col="#3a3344", t0=0.0),
        "striped": dict(label="Striped socks", col="#ff8fb1", col2=WHITE, t0=.5),
        "warmers": dict(label="Leg warmers", col="#c9b8e8", t0=.6),
    },
    "shoes": {
        "loafers": dict(label="Loafers", col="#6b3f2a"),
        "sneakers": dict(label="Sneakers", col=WHITE, col2="#ff5c6c"),
        "hightops": dict(label="High-tops", col="#e84a5f", col2=WHITE),
        "boots": dict(label="Combat boots", col="#2b2228", col2="#6b5a4a"),
        "sandals": dict(label="Sandals", col="#d9a066"),
        "rainboots": dict(label="Rain boots", col="#4fb3ff"),
        "flats": dict(label="Ballet flats", col="#ff9ec0"),
        "slippers": dict(label="Fluffy slippers", col="#ffd0de", col2=WHITE),
    },
    "head": {
        "none": dict(label="Nothing"),
        "clips": dict(label="Hair clips", col="#d9475d"),
        "bow": dict(label="Big bow", col="#ff6f9c"),
        "cap": dict(label="Cap", col="#2c3e7a", col2=WHITE),
        "backcap": dict(label="Backwards cap", col="#e84a5f", col2=WHITE),
        "beret": dict(label="Beret", col="#c0392b"),
        "beanie": dict(label="Beanie", col="#d9475d"),
        "straw": dict(label="Sun hat", col="#f2d38b", col2="#ff8fb1"),
        "catears": dict(label="Cat-ear headband", col="#2f2a38", col2="#ffb3c7"),
        "flowers": dict(label="Flower crown", col="#ff9ec0", col2="#7cc9a6"),
        "bandana": dict(label="Bandana", col="#c0392b", col2=WHITE),
        "witch": dict(label="Witch hat", col="#3d2a56", col2="#ffd84d"),
        "tiara": dict(label="Tiara", col="#ffd84d", col2="#5aa9ff"),
        "headband": dict(label="Sports headband", col="#ff5c6c", col2=WHITE),
    },
    "eyes": {k: dict(label=v) for k, v in EYEWEAR.items()},
    "face": {
        "none": dict(label="Nothing"),
        "mask": dict(label="Face mask", col="#f4f0fa"),
        "star": dict(label="Star sticker", col="#ffd84d"),
        "heart": dict(label="Heart sticker", col="#ff5c8a"),
        "bandage": dict(label="Bandage", col="#f3d2b0"),
        "freckles": dict(label="Freckles", col="#c98b6a"),
        "whiskers": dict(label="Cat whiskers", col="#3d2a36"),
        "warpaint": dict(label="War paint", col="#e84a5f"),
    },
    "neck": {
        "none": dict(label="Nothing"),
        "choker": dict(label="Choker", col="#2b2228"),
        "necklace": dict(label="Heart necklace", col="#ffd84d"),
        "scarf": dict(label="Scarf", col="#d9475d"),
        "phones": dict(label="Neck headphones", col="#ff8fb1"),
        "kerchief": dict(label="Neckerchief", col="#e84a5f", col2=WHITE),
    },
    "back": {
        "none": dict(label="Nothing"),
        "backpack": dict(label="Backpack", col="#ff8fb1", col2="#5aa9ff"),
        "wings": dict(label="Angel wings", col=WHITE),
        "batwings": dict(label="Bat wings", col="#4a2f5c"),
        "cape": dict(label="Hero cape", col="#c0392b", col2="#ffd84d"),
        "guitar": dict(label="Guitar case", col="#2b2228", col2="#c9a87a"),
        "jetpack": dict(label="Jetpack", col="#9aa3b5", col2="#ff9a3c"),
        "katana": dict(label="Katana", col="#2b2228", col2="#c0392b"),
    },
}
COVER_HATS = {"cap", "backcap", "beret", "beanie", "straw", "witch", "bandana"}
SLEEVE_LEN = {"none": 0.0, "short": .26, "elbow": .52, "3q": .75, "long": 1.0}
RECOLORABLE = ("top", "outer", "bottom", "legs", "shoes", "head", "neck", "back", "face")
CATEGORIES = [("sets", "Outfit sets"), ("hair", "Hair style"), ("hair_col", "Hair color"), ("eye_col", "Eye color"),
              ("top", "Tops"), ("outer", "Jackets"), ("bottom", "Bottoms"), ("legs", "Legwear"),
              ("shoes", "Shoes"), ("head", "Headwear"), ("eyes", "Glasses"), ("face", "Face"),
              ("neck", "Neck"), ("back", "Back")]
HAIR_COLORS = ["#6b4a3a", "#3a2c24", "#2f2a38", "#1f1b24", "#f2c94c", "#e8e4f0", "#e889a2", "#ff7eb6",
               "#c4a3e6", "#5aa9ff", "#7cc9a6", "#c0392b", "#ff9a3c", "#8a8f99"]
EYE_COLORS = ["#2f8c7c", "#5f8f86", "#3b7dd8", "#6f4fc0", "#a9437a", "#cf3f55", "#c27c22", "#8a5a3c",
              "#2e9e4f", "#d4a017", "#5a5a6e", "#e0344c"]
BASE_OUTFIT = dict(hair="bob", hair_col="#6b4a3a", eye_col="#2f8c7c", top="uniform", outer="none", bottom="pleated",
                   legs="knee", shoes="loafers", head="none", eyes="none", face="none", neck="none", back="none")
SETS = {
    "School Days": dict(head="clips"),
    "Cozy Hoodie": dict(hair="long", hair_col="#e889a2", eye_col="#a9437a", top="hoodie", bottom="shorts",
                        legs="ankle", shoes="sneakers", head="bow"),
    "Twin-tail Sweater": dict(hair="twintails", hair_col="#2f2a38", eye_col="#cf3f55", top="sweater",
                              bottom="pleated", bottom_col="#2f2a38", legs="thigh", shoes="loafers"),
    "Sleepy Pajamas": dict(hair="sidetail", hair_col="#c4a3e6", eye_col="#6f4fc0", top="pajama", bottom="pjpants",
                           legs="bare", shoes="slippers"),
    "Oversized Tee": dict(hair="bob", hair_col="#1f1b24", eye_col="#5f8f86", top="bigtee", bottom="shorts",
                          legs="ankle", shoes="sneakers", neck="choker"),
    "Lemon Ribbon": dict(hair="bob", hair_col="#f2c94c", eye_col="#c27c22", top="blouse", bottom="pleated",
                         bottom_col="#f0c232", legs="thigh", shoes="flats", shoes_col="#2b2228", head="clips",
                         head_col="#2b2228"),
    "Street Style": dict(hair="ponytail", hair_col="#2f2a38", eye_col="#e0344c", top="tshirt", outer="bomber",
                         bottom="cargo", legs="bare", shoes="hightops", head="backcap", neck="phones",
                         back="backpack"),
    "Rocker": dict(hair="pixie", hair_col="#c0392b", eye_col="#5a5a6e", top="tshirt", top_col="#2b2228",
                   top_col2="#e84a5f", outer="leather", bottom="jeans", legs="bare", shoes="boots", neck="choker",
                   face="star", eyes="sun"),
    "Sporty": dict(hair="ponytail", hair_col="#3a2c24", top="jersey", bottom="joggers", legs="ankle",
                   shoes="sneakers", head="headband"),
    "Squad Ready": dict(hair="braid", hair_col="#3a2c24", eye_col="#2e9e4f", top="turtleneck", top_col="#4a5340",
                        outer="vest", bottom="cargo", legs="bare", shoes="boots", head="bandana",
                        head_col="#2b2228", face="warpaint", back="jetpack"),
    "Little Witch": dict(hair="long", hair_col="#c4a3e6", eye_col="#d4a017", top="sailor", top_col="#3d2a56",
                         top_col2="#ffd84d", bottom="longskirt", bottom_col="#3d2a56", legs="striped",
                         legs_col="#6f4fc0", shoes="boots", head="witch", back="cape", back_col="#2b2228"),
    "Sailor Cutie": dict(hair="twintails", hair_col="#5aa9ff", eye_col="#3b7dd8", top="sailor", bottom="pleated",
                         bottom_col="#2c3e7a", legs="knee", legs_col=WHITE, shoes="loafers", head="bow"),
    "Little Angel": dict(hair="long", hair_col="#f2c94c", eye_col="#3b7dd8", top="blouse", top_col=WHITE,
                         top_col2="#ffd84d", bottom="longskirt", bottom_col="#f4f0fa", legs="bare", shoes="flats",
                         shoes_col=WHITE, head="tiara", back="wings"),
    "Cat Cafe": dict(hair="buns", hair_col="#ff9a3c", eye_col="#2e9e4f", top="sweater", top_col="#fff3e0",
                     bottom="plaid", legs="striped", shoes="flats", head="catears", face="whiskers",
                     neck="necklace"),
    "Blade Dancer": dict(hair="ponytail", hair_col="#1f1b24", eye_col="#cf3f55", top="turtleneck",
                         top_col="#2b2228", outer="longcoat", outer_col="#3d2a56", outer_col2="#c9a87a",
                         bottom="jeans", bottom_col="#2c2c3a", legs="bare", shoes="boots", neck="scarf",
                         back="katana"),
    "Winter Walk": dict(hair="long", hair_col="#3a2c24", top="turtleneck", top_col="#f4efe6", outer="longcoat",
                        bottom="pleated", bottom_col="#5a5a6e", legs="tights", shoes="boots", head="beret",
                        neck="scarf"),
}
OUTFIT_COMMENTS = ["Ooh, I like this!", "How do I look?", "Cute, right?", "Hehe, fashion!",
                   "This one's totally my style~", "New look, new me!"]


# =========================================================================== expressions
_D = dict(eyes="normal", eo=1.0, pupil=1.0, gaze=None, brow=(0, 0), mouth=("line", 10, 0, 0.6), blush=0.25,
          puff=0, lean=0, tilt=0, arms=("down", "down"), fx=(), motion=None, droop=0.0, voice=(4, 0))


def _x(**kw):
    d = dict(_D)
    d.update(kw)
    return d


EXPR = {
    "idle": _x(),
    "happy": _x(eyes="happy", mouth=("line", 12, 9, 1), blush=.45, arms=("down", "wave"), fx=("sparkle",),
                motion="hop", tilt=4, voice=(7, 1)),
    "love": _x(eyes="happy", mouth=("cat", 11, 0, 1), blush=.95, arms=("cheek", "cheek"), fx=("hearts",), tilt=-7,
               voice=(6, -1)),
    "adore": _x(eyes="heart", mouth=("line", 12, 8, 1), blush=1, arms=("cheek", "cheek"), fx=("hearts", "sparkle"),
                motion="hop", voice=(8, 0)),
    "shy": _x(eo=.85, gaze=(-4, 3), brow=(3, -7), mouth=("wobbly", 10, 0, 0), blush=1, arms=("hug", "hug"),
              fx=("sweat",), tilt=-6, voice=(5, -1)),
    "surprised": _x(eo=1.25, pupil=.55, brow=(9, -2), mouth=("line", 7, 12, 0), blush=0, arms=("up", "up"),
                    fx=("excl",), motion="hop", droop=-.7, voice=(9, 2)),
    "shock": _x(eo=1.25, pupil=.4, brow=(8, -9), mouth=("line", 11, 9, -.7), blush=0, fx=("gloom", "sweat"),
                motion="tremble", tilt=-4, droop=.8, voice=(2, 1)),
    "pout": _x(eo=.9, brow=(-2, 8), mouth=("pout", 6, 0, 0), puff=1, blush=.6, arms=("hips", "hips"),
               fx=("anger",), tilt=6, voice=(6, 0)),
    "angry": _x(eo=.75, brow=(-4, 13), mouth=("line", 10, 7, -1), blush=.1, arms=("fists", "fists"), fx=("anger",),
                motion="shake", voice=(3, 2)),
    "guard": _x(eo=.7, gaze=(5, -3), brow=(-3, 11), mouth=("smirk", 9, 0, 0), blush=.1, arms=("cross", "cross"),
                fx=("anger",), tilt=-5, voice=(2, -2)),
    "dizzy": _x(eyes="spiral", mouth=("wobbly", 11, 0, 0), blush=.3, fx=("stars",), motion="sway", droop=.5,
                voice=(2, -2)),
    "falling": _x(eo=1.25, pupil=.5, brow=(9, -7), mouth=("line", 10, 13, -.2), blush=0, arms=("flail", "flail"),
                  fx=("sweat",), droop=-.8, voice=(10, 3)),
    "sleepy": _x(eo=.35, brow=(2, -4), mouth=("line", 7, 13, 0), arms=("down", "mouth"), fx=("z",), tilt=5,
                 droop=.4, voice=(0, -3)),
    "sleeping": _x(eyes="closed", eo=0, mouth=("line", 5, 3, 0), blush=.35, tilt=11, lean=2, fx=("zzz",),
                   motion="slow", droop=.9, voice=(0, -4)),
    "excited": _x(eyes="star", mouth=("line", 13, 10, 1), blush=.5, arms=("up", "up"), fx=("sparkle",),
                  motion="hop", droop=-.7, voice=(9, 2)),
    "laugh": _x(eyes="squeeze", mouth=("line", 13, 12, 1), blush=.5, arms=("hug", "hug"), fx=("sweat",),
                motion="bounce", tilt=6, voice=(8, 2)),
    "focused": _x(eo=.85, brow=(-1, 5), mouth=("line", 8, 0, .15), blush=0, voice=(4, 0)),
    "typing": _x(eo=.9, gaze=(0, 5), brow=(-1, 4), mouth=("line", 7, 0, .4), blush=.2, arms=("type", "type"),
                 voice=(5, 1)),
    "sad": _x(eyes="teary", eo=.9, gaze=(0, 3), brow=(3, -11), mouth=("wobbly", 9, 0, 0), arms=("hug", "hug"),
              fx=("gloom",), tilt=-5, droop=.9, voice=(2, -2)),
    "cry": _x(eyes="squeeze", brow=(4, -12), mouth=("line", 12, 10, -1), arms=("cover", "cover"), fx=("tears",),
              motion="tremble", droop=1, voice=(3, -1)),
    "smug": _x(eo=.5, gaze=(4, 0), brow=(-1, -3), mouth=("smirk", 10, 0, 0), blush=.4, arms=("hips", "hips"),
               fx=("sparkle",), tilt=6, lean=-3, voice=(3, -1)),
    "wink": _x(eyes="wink", mouth=("line", 11, 5, 1), blush=.5, arms=("down", "peace"), fx=("sparkle",), tilt=8,
               voice=(7, 1)),
    "cheerful": _x(mouth=("line", 11, 0, 1), blush=.55, arms=("down", "peace"), tilt=9, voice=(6, 0)),
    "curious": _x(eo=1.08, brow=(6, -2), mouth=("line", 5, 5, 0), tilt=13, fx=("question",), voice=(6, 0)),
    "think": _x(gaze=(4, -5), brow=(4, -4), mouth=("line", 6, 0, -.2), arms=("down", "chin"), fx=("dots",), tilt=-5,
                voice=(4, -1)),
    "proud": _x(eyes="happy", mouth=("line", 11, 6, 1), blush=.4, arms=("hips", "hips"), lean=-4, tilt=-7,
                fx=("sparkle",), voice=(6, 0)),
    "highfive": _x(eyes="happy", mouth=("line", 12, 9, 1), blush=.4, arms=("down", "up"), fx=("sparkle",),
                   motion="hop", voice=(8, 1)),
    "throw": _x(eyes="wink", mouth=("line", 11, 7, 1), blush=.4, arms=("down", "throw"), tilt=6, voice=(7, 1)),
    "kiai": _x(eo=.8, brow=(-4, 12), mouth=("line", 11, 10, -.3), blush=.1, voice=(5, 2)),
    "joy": _x(eyes="happy", mouth=("line", 10, 6, 1), blush=.4, voice=(7, 1)),
    "go": _x(brow=(2, 3), mouth=("line", 11, 8, 1), blush=.4, voice=(7, 2)),
    "effort": _x(eyes="squeeze", brow=(-2, 6), mouth=("wobbly", 9, 0, 0), blush=.6, fx=("sweat",), voice=(4, 1)),
    "twirl": _x(gaze=(5, -2), brow=(2, -3), mouth=("cat", 9, 0, 1), blush=.6, arms=("down", "twirl"), tilt=9,
                voice=(6, -1)),
    "dryer": _x(eyes="happy", mouth=("line", 9, 4, 1), blush=.35, arms=("down", "dryer"), tilt=-8, voice=(6, 0)),
    "wet": _x(eyes="teary", eo=.85, brow=(3, -10), mouth=("wobbly", 10, 0, 0), fx=("sweat", "gloom"), droop=.9,
              arms=("hug", "hug"), voice=(3, -1)),
    "blind": _x(eyes="squeeze", brow=(4, -6), mouth=("wobbly", 10, 0, 0), arms=("flail", "down"), fx=("sweat",),
                voice=(5, 0)),
}
FIDGETS = ["wink", "cheerful", "curious", "think", "smug", "proud", "happy"]

POSES = {   # right-arm hand target, elbow preference, hand shape (left arm is mirrored)
    "down": ((238, 456), (1, .3), "mitt"),
    "swing": ((238, 450), (1, .3), "mitt"),
    "wave": ((284, 160), (1, .6), "open"),
    "up": ((258, 138), (1, 1), "open"),
    "flail": ((284, 170), (1, .5), "open"),
    "cheek": ((210, 192), (.5, 1), "mitt"),
    "hug": ((178, 330), (1, 1), "mitt"),
    "hold": ((190, 352), (1, 1), "mitt"),
    "hips": ((236, 392), (1, -.3), "fist"),
    "fists": ((206, 322), (1, 1), "fist"),
    "cross": ((136, 324), (1, 1), "mitt"),
    "cover": ((190, 156), (.4, 1), "mitt"),
    "peace": ((246, 162), (1, 1), "peace"),
    "chin": ((178, 214), (.2, 1), "point"),
    "mouth": ((168, 198), (.3, 1), "mitt"),
    "type": ((190, 440), (1, 1), "mitt"),
    "throw": ((262, 160), (1, 1), "open"),
    "umbrella": ((228, 302), (.35, 1), "fist"),
    "twirl": ((232, 198), (.6, 1), "point"),
    "dryer": ((276, 176), (1, .8), "fist"),
    "crawl": ((0, 0), (1, 0), "mitt"),
    "pushup": ((0, 0), (1, 0), "mitt"),
    "swim": ((0, 0), (1, 0), "mitt"),
    "katana": ((0, 0), (1, .6), "fist"),
    "katana2": ((0, 0), (.3, 1), "fist"),
    "pump": ((200, 318), (.2, 1), "fist"),
    "reach": ((178, 112), (.8, .5), "open"),
    "cart": ((264, 74), (1, .4), "open"),
}
HEAD_POSES = ("cheek", "cover", "peace", "chin", "mouth", "twirl")   # these targets are given in head space
SHOULDER = {"L": (98, 264), "R": (222, 264)}
UPPER, FORE = 102, 94

# expressions of the drawn Kiko -> the standard faces every VRM model has
FACE3D = {"happy": "happy", "love": "happy", "adore": "happy", "excited": "happy", "laugh": "happy",
          "cheerful": "happy", "proud": "happy", "highfive": "happy", "joy": "happy", "go": "happy", "wink": "happy",
          "twirl": "happy", "dryer": "happy", "angry": "angry", "pout": "angry", "guard": "angry", "kiai": "angry",
          "effort": "angry", "sad": "sad", "cry": "sad", "wet": "sad", "blind": "sad", "dizzy": "sad",
          "smug": "relaxed", "shy": "relaxed", "sleepy": "relaxed", "surprised": "surprised", "shock": "surprised",
          "falling": "surprised", "curious": "surprised"}

# detailed faces for VRoid Studio models (they all share these face-shape names): eyes E, brows B, mouth M
def _vf(E=None, B=None, M=None, **extra):
    d = {}
    for pre, part in (("Fcl_EYE_", E), ("Fcl_BRW_", B), ("Fcl_MTH_", M)):
        if part:
            d[pre + part[0]] = part[1]
    d.update(extra)
    return d


FACE_VROID = {
    "happy": _vf(("Joy", 1), ("Joy", 1), ("Joy", .9)), "highfive": _vf(("Joy", 1), ("Joy", 1), ("Joy", 1)),
    "joy": _vf(("Joy", 1), ("Joy", 1), ("Joy", 1)), "love": _vf(("Joy", 1), ("Joy", 1), ("Fun", 1)),
    "adore": _vf(("Joy", 1), ("Joy", 1), ("Joy", .7)), "laugh": _vf(("Joy", 1), ("Joy", 1), ("Joy", 1),
                                                                     Fcl_MTH_A=.45, Fcl_HA_Fung1=1),
    "cheerful": _vf(("Fun", .55), ("Fun", 1), ("Fun", 1)), "go": _vf(("Fun", .4), ("Fun", 1), ("Joy", .8)),
    "excited": _vf(("Spread", .7), ("Surprised", .5), ("Joy", 1), Fcl_HA_Fung1=1),
    "proud": _vf(("Fun", 1), ("Fun", .7), ("Fun", 1)), "smug": _vf(("Fun", 1), ("Angry", .35), ("Fun", 1),
                                                                    Fcl_MTH_SkinFung_R=1),
    "wink": _vf(("Joy_R", 1), ("Fun", 1), ("Fun", 1)), "twirl": _vf(("Fun", .6), ("Fun", .6), ("Fun", .8)),
    "dryer": _vf(("Joy", 1), ("Fun", .8), ("Fun", .8)), "shy": _vf(("Fun", .55), ("Sorrow", .8), ("Small", 1)),
    "angry": _vf(("Angry", 1), ("Angry", 1), ("Angry", 1)), "kiai": _vf(("Angry", 1), ("Angry", 1), ("Angry", .6),
                                                                         Fcl_MTH_A=.5),
    "pout": _vf(("Angry", .55), ("Angry", 1), ("Small", 1)), "guard": _vf(("Angry", .7), ("Angry", 1), ("Angry", .8)),
    "effort": _vf(("Close", 1), ("Angry", .8), ("Angry", .7)), "focused": _vf(None, ("Angry", .4), ("Small", .5)),
    "typing": _vf(None, ("Fun", .4), ("Small", .3)), "think": _vf(None, ("Sorrow", .35), ("Small", .7)),
    "sad": _vf(("Sorrow", 1), ("Sorrow", 1), ("Sorrow", 1)), "cry": _vf(("Close", 1), ("Sorrow", 1), ("Sorrow", 1),
                                                                         Fcl_MTH_A=.3),
    "wet": _vf(("Sorrow", 1), ("Sorrow", 1), ("Sorrow", .8)), "blind": _vf(("Close", 1), ("Sorrow", 1), ("Sorrow", .7)),
    "dizzy": _vf(("Close", .6), ("Sorrow", .8), ("Sorrow", .6)),
    "surprised": _vf(("Surprised", 1), ("Surprised", 1), ("Surprised", .8)),
    "falling": _vf(("Surprised", 1), ("Surprised", 1), ("Surprised", 1), Fcl_MTH_A=.3),
    "curious": _vf(("Spread", .5), ("Surprised", .7), ("Small", .6)),
    "shock": _vf(("Surprised", 1), ("Sorrow", 1), ("Surprised", 1), Fcl_EYE_Highlight_Hide=1),
    "sleepy": _vf(("Close", .62), ("Sorrow", .3), ("Small", .6)), "sleeping": _vf(("Close", 1), None, ("Small", .4)),
    "throw": _vf(("Fun", .4), ("Angry", .4), ("Joy", .7)),
}
EYES_SHUT = ("Fcl_EYE_Joy", "Fcl_EYE_Close", "Fcl_EYE_Joy_R")

# =========================================================================== lines
GREET = {
    "morning": ["Good morning! Did you eat breakfast? {(^o^)/}", "Morning~ Let's have a great day!"],
    "afternoon": ["Good afternoon! I'll keep you company~", "Hi hi! Ready to get stuff done?"],
    "evening": ["Good evening! Long day?", "Evening~ I'm here if you need me!"],
    "night": ["It's so late... are you still up?", "Night owl mode, huh? I'll stay with you."],
}
HEADPAT = ["Ehehe~ more pats please! {(*^^*)}", "Mmm... that feels nice~", "Head pats are my favourite!",
           "W-what are you doing?! ...don't stop."]
PET = ["Purr~ I could get used to this.", "So nice... keep going~", "Hehe, my hair's getting messy!"]
ADORE = ["You're the best, you know that?", "Best. Head pats. Ever!", "Aaah, I'm melting~"]
CHEEK = ["Hey! Don't squish my cheeks! {(>3<)}", "Mmph! My cheeks aren't mochi!", "Hmph! Poke me again, I dare you!"]
FACE = ["Eek! That's my face!", "Hey, I can't see!", "Boop! ...wait, I'm supposed to boop YOU."]
HAIR = ["Hey! You'll mess up my hair!", "Don't tug, I just brushed it!"]
AHOGE = ["Boing! That's my antenna!", "Don't flick that! It picks up signals!"]
HAND = ["High five!", "Yay, teamwork!", "Hehe, your hand is warm~"]
SNATCH = {"hat": ["Hey! My hat!! Give it back!", "Nooo, my hair is a mess without it!", "That's MY hat, meanie!"],
          "umbrella": ["My umbrella! I'm getting soaked!!", "Hey! Give it back, it's raining!"],
          "eyewear": ["Hey! I can't see without those!", "My glasses! Everything's blurry..."]}
GOT_BACK = ["Hmph! Don't take my things!", "Got it back! ...You're such a tease.", "Mine! Hmph."]
GIVEN_BACK = ["Thank you~ ...wait, YOU took it in the first place!", "Yay, it's back! Hehe~"]
RUN_LINES = ["Zoom zoom!", "Catch me if you can~", "Gotta go fast!"]
JUMP_LINES = ["Hup!", "Boing!", "Wheee~"]
FLIP_LINES = ["Watch this... flip!", "Somersault!"]
CART_LINES = ["Cartwheel~!", "Wheee, round I go!"]
SWIM_LINES = ["Splash! Swimming time~", "Just keep swimming~ \u266a", "The air is my pool!"]
KATANA_LINES = ["En garde! ...Hyah!", "Sword practice! Watch closely.", "Hah! Hyah! Yah!"]
KATANA_DONE = ["Too sharp for you~", "Practice complete!", "...and sheathe. Cool, right?"]
PUSHUP_LINES = ["Push-ups! Count with me!", "Time to get strong!"]
STRETCH_LINES = ["Streeetch~ ahh, that feels good.", "Stretch break! You should too~"]
DANCE_LINES = ["Music! Let's dance~ \u266a", "Watch my moves!", "One, two, one, two~ \u266a"]
CRAWL_LINES = ["Crawl crawl~ I'm a little explorer!", "Sneaking around... shhh!"]
NAP_LINES = ["Nap time... wake me up later~", "Just five minutes... zzz"]
TWIRL_LINES = ["Twirl twirl~ I like playing with my hair.", "Hmm hmm~ \u266a"]
DRYER_LINES = ["Fwoooosh! Drying my hair~", "Blow dryer time! Hehe, it tickles!"]
BODY = ["Hm? Need something?", "Hehe, hi there!", "Wanna hang out?", "I'm right here~"]
DIZZY = ["Everything's spinning... {@_@}", "Too... many... pokes..."]
ANGRY = ["Okay, that's it! I'm mad now!", "Hmph! I'm not talking to you for five seconds!"]
PICKUP = ["Waa! Put me down!", "Wheee~!", "Hey! Where are we going?!"]
PICKUP_AGAIN = ["Not again!! You throw me way too much!", "Oh no... I know where this is going...",
                "Please be gentle this time!"]
WEATHER_LINES = {
    "hot": ["Phew, it's {t}{where}! Time for my summer hat~", "So hot{where}... {t}! T-shirt weather!"],
    "cold": ["Brr! Only {t}{where}... let me grab my coat and scarf!", "It's chilly{where}! Beanie time~"],
    "rain": ["It's raining{where}! Good thing I have my umbrella~", "Rain rain{where}... umbrella, go!"],
    "snow": ["Snow{where}!! Look, snowflakes!", "It's snowing{where}! Bundle up!"],
    None: ["Nice weather{where}! Back to my normal clothes~", "The weather's nice{where}~ {t}!"],
}
THROWN = ["Waaaaah!", "Kyaaa~!", "I can fly!!"]
WALL = ["Ow!", "Oof!", "Ouch, my head!"]
LAND_SOFT = ["Ta-da! Perfect landing!", "Hup! Nailed it.", "Ten out of ten!"]
LAND_HARD = ["Ow ow ow... that hurt...", "Ugh... the room is spinning...", "Be gentle with me!"]
CLOSE_GUARD = ["Don't you dare.", "Nope.", "That button is off limits.", "I live here now."]
SEAT_GONE = ["Hey! My seat!", "Eeek! Where'd it go?!", "Rude! I was sitting there!"]
HOP_ON = ["Hop! Ooh, nice view up here.", "Mind if I sit here?", "I'll keep an eye on this window~"]
HOP_DOWN = ["I'm going down~", "Too high! Coming down."]
TYPE_START = ["Ooh, typing! Let me help~", "Tap tap tap! We're working!", "Okay, let's get this done!"]
TYPE_CHEER = ["You type so fast!", "Tap tap tap~", "Don't forget to save~", "Wow, look at you go!",
              "Typing champion!"]
TYPE_END = ["Phew, nice work!", "Done? Good job!", "That was a lot of typing! Rest your hands~"]
PLANE = ["Catch!", "Paper plane, go!", "Whoosh~"]
OUTFIT = ["Costume change! How do I look?", "Ta-da! New look!", "Do you like this one better?"]
HOVER = ["Hm? Whatcha doing?", "I see you there~", "Hi hi!"]
WAKE = ["Huh?! I wasn't sleeping! Totally not!", "Oh, you're back! I missed you!"]
SLEEPY = ["Yawn... it's so quiet...", "Are you still there? I'm getting sleepy..."]
SLEEP = ["Zzz... five more minutes..."]
SLEEP_PET = ["Mmm... head pats... zzz", "Ehehe... zzz"]
RANDOM = ["Remember to drink some water!", "Time for a little stretch?", "I'm bored... pat my head?",
          "Snack break? I want chips.", "You're doing great today!", "Hehe, I like hanging out here.",
          "Blink a few times! Your eyes need rest.", "Sit up straight~ your back will thank you!"]
NIGHT = ["It's really late... sleep soon, okay?", "Yawn... bedtime is a good idea, you know."]
RANDOM_EXPR = {"Remember": "cheerful", "Time for": "think", "I'm bored": "pout", "Snack": "excited",
               "You're doing": "proud", "Hehe": "love", "Blink": "wink", "Sit up": "smug"}

ACT_INFO = {
    "coding": ("glasses", "focused", ["Coding time! Smart glasses: on.", "You can squash that bug! Fighting!",
                                      "Don't forget to save your file~"]),
    "music": ("headphones", "happy", ["Ooh, music! Let me grab my headphones~", "This song is nice! La la la~"]),
    "video": ("popcorn", "excited", ["Movie time? I'll get the popcorn!", "Ooh, what are we watching?"]),
    "chat": ("phone", "cheerful", ["Chatting with friends? Say hi from me!", "Who are you texting? Hehe~"]),
    "reading": ("book", "focused", ["Reading time... I'll be quiet. Mostly.", "Studying? You're so diligent!"]),
    "game": ("controller", "excited", ["Game time! Player two is ready!", "Let's win this one!"]),
    "browse": (None, "curious", ["Surfing the web~", "Don't open too many tabs, okay?"]),
}
ACTIVITIES = [
    ("coding", ["visual studio code", "vscode", "code.exe", "pycharm", "intellij", "sublime", "notepad++", "vim",
                "terminal", "powershell", "cmd.exe", "windowsterminal", "jupyter", "colab", "github",
                "stack overflow", "iterm", "xcode", "android studio", "cursor"]),
    ("music", ["spotify", "music", "soundcloud", "musicbee", "jiosaavn", "gaana", "wynk"]),
    ("video", ["youtube", "netflix", "prime video", "hotstar", "disney+", "crunchyroll", "vlc", "mpv", "twitch",
               "movies & tv", "media player"]),
    ("chat", ["whatsapp", "discord", "telegram", "slack", "teams", "messenger", "signal", "instagram"]),
    ("reading", [".pdf", "acrobat", "winword", "microsoft word", "google docs", "notion", "kindle", "onenote",
                 "obsidian", "sumatra"]),
    ("game", ["steam", "epic games", "minecraft", "valorant", "roblox", "genshin", "league of legends",
              "battle.net", "riot client", "bgmi"]),
]
BROWSERS = ("chrome", "firefox", "edge", "brave", "opera", "safari", "vivaldi")
HAND_PROPS = ("popcorn", "controller", "book", "phone")


def classify(info):
    s = info.lower()
    for cat, keys in ACTIVITIES:
        if any(k in s for k in keys):
            return cat
    if any(b in s for b in BROWSERS):
        return "browse"
    return None


# =========================================================================== OS helpers
if WIN:
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    try:
        dwmapi = ctypes.WinDLL("dwmapi")
    except OSError:
        dwmapi = None
    _H = wintypes.HWND
    user32.GetForegroundWindow.restype = _H
    user32.GetWindowTextLengthW.argtypes = [_H]
    user32.GetWindowTextW.argtypes = [_H, wintypes.LPWSTR, ctypes.c_int]
    user32.GetClassNameW.argtypes = [_H, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowThreadProcessId.argtypes = [_H, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowRect.argtypes = [_H, ctypes.POINTER(wintypes.RECT)]
    for _fn in ("IsWindow", "IsWindowVisible", "IsIconic", "IsZoomed"):
        getattr(user32, _fn).argtypes = [_H]
    WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows.argtypes = [WNDENUMPROC, wintypes.LPARAM]
    user32.GetWindowLongW.argtypes = [_H, ctypes.c_int]
    user32.GetWindowLongW.restype = ctypes.c_long
    user32.GetAncestor.argtypes = [_H, wintypes.UINT]
    user32.GetAncestor.restype = _H
    user32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
    user32.MonitorFromPoint.restype = wintypes.HANDLE
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                    ctypes.POINTER(wintypes.DWORD)]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.GetTickCount.restype = wintypes.DWORD
    if dwmapi:
        dwmapi.DwmGetWindowAttribute.argtypes = [_H, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]

    class LASTINPUTINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]

    class MONITORINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                    ("dwFlags", wintypes.DWORD)]

    user32.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.POINTER(MONITORINFO)]

    BAD_CLASSES = ("Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd", "NotifyIconOverflowWindow",
                   "Windows.UI.Core.CoreWindow", "TopLevelWindowForOverflowXamlIsland",
                   "XamlExplorerHostIslandWindow")


def _class_name(hwnd):
    buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buf, 256)
    return buf.value


def last_input_tick():
    if not WIN:
        return None
    lii = LASTINPUTINFO()
    lii.cbSize = ctypes.sizeof(lii)
    return lii.dwTime if user32.GetLastInputInfo(ctypes.byref(lii)) else None


def window_rect(hwnd):
    r = wintypes.RECT()
    if dwmapi and dwmapi.DwmGetWindowAttribute(hwnd, 9, ctypes.byref(r), ctypes.sizeof(r)) == 0:
        return r.left, r.top, r.right, r.bottom
    if user32.GetWindowRect(hwnd, ctypes.byref(r)):
        return r.left, r.top, r.right, r.bottom
    return None


def work_area_at(x, y, root=None):
    """(left, top, right, bottom) of the usable screen area (above the taskbar) under a point."""
    if WIN:
        try:
            mon = user32.MonitorFromPoint(wintypes.POINT(int(x), int(y)), 2)
            mi = MONITORINFO()
            mi.cbSize = ctypes.sizeof(mi)
            if user32.GetMonitorInfoW(mon, ctypes.byref(mi)):
                w = mi.rcWork
                return w.left, w.top, w.right, w.bottom
        except Exception:
            pass
    sw, sh = (root.winfo_screenwidth(), root.winfo_screenheight()) if root else (1920, 1080)
    return 0, (25 if MAC else 0), sw, sh - (70 if MAC else 48)


def virtual_screen(root=None):
    if WIN:
        g = user32.GetSystemMetrics
        x, y, w, h = g(76), g(77), g(78), g(79)
        if w > 0:
            return x, y, x + w, y + h
    return 0, 0, root.winfo_screenwidth() if root else 1920, root.winfo_screenheight() if root else 1080


def foreground_info():
    if WIN:
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return None
        n = user32.GetWindowTextLengthW(hwnd)
        buf = ctypes.create_unicode_buffer(n + 1)
        user32.GetWindowTextW(hwnd, buf, n + 1)
        exe = ""
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        h = kernel32.OpenProcess(0x1000, False, pid.value)
        if h:
            pbuf = ctypes.create_unicode_buffer(520)
            size = wintypes.DWORD(520)
            if kernel32.QueryFullProcessImageNameW(h, 0, pbuf, ctypes.byref(size)):
                exe = os.path.basename(pbuf.value)
            kernel32.CloseHandle(h)
        return f"{exe} {buf.value}"
    if MAC:
        out = subprocess.run(["osascript", "-e", 'tell application "System Events" to get name of first '
                              'application process whose frontmost is true'],
                             capture_output=True, text=True, timeout=3).stdout.strip()
        return None if out.lower().startswith("python") else out
    if shutil.which("xdotool"):
        return subprocess.run(["xdotool", "getactivewindow", "getwindowname"],
                              capture_output=True, text=True, timeout=3).stdout.strip()
    return None


def idle_seconds():
    if WIN:
        t = last_input_tick()
        return None if t is None else ((kernel32.GetTickCount() - t) & 0xFFFFFFFF) / 1000.0
    if MAC:
        out = subprocess.run(["ioreg", "-c", "IOHIDSystem"], capture_output=True, text=True, timeout=3).stdout
        m = re.search(r'"HIDIdleTime" = (\d+)', out)
        return int(m.group(1)) / 1e9 if m else None
    if shutil.which("xprintidle"):
        return int(subprocess.run(["xprintidle"], capture_output=True, text=True, timeout=3).stdout) / 1000.0
    return None


class Probe(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True)
        self.info = None
        self.idle = None

    def run(self):
        while True:
            try:
                self.info = foreground_info()
            except Exception:
                self.info = None
            try:
                self.idle = idle_seconds()
            except Exception:
                self.idle = None
            time.sleep(2.0)


class Voice:
    def __init__(self):
        self.enabled = True
        self.gender = "female"                     # female | male | deep
        self.proc = None
        self.espeak = shutil.which("espeak-ng") or shutil.which("espeak")
        self.available = WIN or (MAC and bool(shutil.which("say"))) or bool(self.espeak)

    def stop(self):
        if self.proc and self.proc.poll() is None:
            try:
                self.proc.kill()
            except Exception:
                pass
        self.proc = None

    def say(self, text, pitch=4, rate=0):
        if not (self.enabled and self.available):
            return
        text = re.sub(r"[^A-Za-z0-9 ,.!?'\-]", " ", text.replace("~", "!"))
        text = re.sub(r"\s+", " ", text).strip()
        if not text:
            return
        self.stop()
        male = self.gender in ("male", "deep")
        if male:                                   # lower the pitch and slow down a little
            pitch = int(clamp(pitch - (9 if self.gender == "deep" else 6), -10, 10))
            rate = rate - (2 if self.gender == "deep" else 1)
        try:
            if WIN:
                t = text.replace("'", "''")
                want = "Male" if male else "Female"
                ps = ("$v = New-Object -ComObject SAPI.SpVoice;"
                      f"foreach ($x in $v.GetVoices()) {{ if ($x.GetAttribute('Gender') -eq '{want}') "
                      "{ $v.Voice = $x; break } };"
                      f"$v.Rate = {int(rate)};"
                      f"[void]$v.Speak('<pitch absmiddle=\"{int(pitch)}\">{t}</pitch>', 8)")
                enc = base64.b64encode(ps.encode("utf-16-le")).decode()
                self.proc = subprocess.Popen(["powershell", "-NoProfile", "-NonInteractive", "-EncodedCommand", enc],
                                             creationflags=0x08000000,
                                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            elif MAC:
                self.proc = subprocess.Popen(["say"] + (["-v", "Alex"] if male else []) + ["-r", str(int(185 + rate * 12)), text],
                                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            else:
                self.proc = subprocess.Popen([self.espeak, "-v", "en+m3" if male else "en+f3", "-p", str(int(50 + pitch * 4)),
                                              "-s", str(int(165 + rate * 10)), text],
                                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception:
            self.available = False


# =========================================================================== Tk drawing surface
class TkSurface:
    """Classic look: plain Tk canvas shapes (no smoothing, no soft shading)."""

    def __init__(self, canvas):
        self.c = canvas

    def clear(self):
        self.c.delete("all")

    def polygon(self, flat, fill, outline, width, tag):
        self.c.create_polygon(flat, fill=fill or "", outline=outline or "", width=width, tags=(tag,))

    def line(self, flat, fill, width, tag):
        self.c.create_line(flat, fill=fill, width=width, capstyle=tk.ROUND, joinstyle=tk.ROUND, tags=(tag,))

    def text(self, x, y, s, fill, size, tag):
        self.c.create_text(x, y, text=s, fill=fill, font=(FONT, -int(size), "bold"), tags=(tag,))

    def soft(self, flat, fallback, tint, alpha, tag):
        if fallback:
            self.c.create_polygon(flat, fill=fallback, outline="", tags=(tag,))

    def under(self, flat, color, alpha):
        pass

    def over(self, flat, color, alpha, tag):
        try:
            self.c.create_polygon(flat, fill=color, outline="", stipple="gray50", tags=(tag,))
        except tk.TclError:
            self.c.create_polygon(flat, fill=color, outline="", tags=(tag,))


# =========================================================================== smooth drawing surface (Pillow)
def _rgb(c):
    return int(c[1:3], 16), int(c[3:5], 16), int(c[5:7], 16)


class PILSurface:
    """Draws at double size and shrinks it (smooth edges). Three extra layers give the soft look:
    'under' (drop shadow), 'soft' (blurred shading/blush/highlights, kept inside her outline)
    and 'over' (see-through effects such as sword trails)."""
    SS = 2

    def __init__(self):
        self.w = self.h = 0
        self.items = []
        self.fonts = {}
        self.resize(8, 8)

    def resize(self, w, h):
        self.w, self.h = max(8, int(w)), max(8, int(h))
        self.clear()

    def clear(self):
        size = (self.w * self.SS, self.h * self.SS)
        self.img = Image.new("RGBA", size, (0, 0, 0, 0))
        self.d = ImageDraw.Draw(self.img)
        self.softimg = self.sd = self.overimg = self.od = None
        self.items = []

    def _pts(self, flat):
        k = self.SS
        return [(flat[i] * k, flat[i + 1] * k) for i in range(0, len(flat) - 1, 2)]

    def _mark(self, flat, tag):
        if tag in REGIONS:
            xs, ys = flat[0::2], flat[1::2]
            self.items.append((tag, min(xs), min(ys), max(xs), max(ys)))

    def polygon(self, flat, fill, outline, width, tag):
        pts = self._pts(flat)
        if len(pts) < 3:
            return
        if fill:
            self.d.polygon(pts, fill=fill)
            if self.sd is not None:
                self.sd.polygon(pts, fill=(0, 0, 0, 0))       # newer shapes hide older shading
        if outline and width:
            self.d.line(pts + [pts[0], pts[1]], fill=outline, width=max(1, int(round(width * self.SS))),
                        joint="curve")
        self._mark(flat, tag)

    def line(self, flat, fill, width, tag):
        pts = self._pts(flat)
        if len(pts) < 2:
            return
        w = max(1, int(round(width * self.SS)))
        self.d.line(pts, fill=fill, width=w, joint="curve")
        if w > 2:
            r = w / 2
            for x, y in (pts[0], pts[-1]):
                self.d.ellipse((x - r, y - r, x + r, y + r), fill=fill)
        self._mark(flat, tag)

    def text(self, x, y, s, fill, size, tag):
        px = max(6, int(size * self.SS))
        f = self.fonts.get(px)
        if f is None:
            f = None
            for name in ("segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf",
                         "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "Helvetica.ttc"):
                try:
                    f = ImageFont.truetype(name, px)
                    break
                except Exception:
                    continue
            if f is None:
                f = ImageFont.load_default()
            self.fonts[px] = f
        try:
            self.d.text((x * self.SS, y * self.SS), s, fill=fill, font=f, anchor="mm")
        except Exception:
            self.d.text((x * self.SS, y * self.SS), s, fill=fill, font=f)

    def soft(self, flat, fallback, tint, alpha, tag):
        pts = self._pts(flat)
        if len(pts) < 3:
            return
        if self.sd is None:
            self.softimg = Image.new("RGBA", self.img.size, (0, 0, 0, 0))
            self.sd = ImageDraw.Draw(self.softimg)
        self.sd.polygon(pts, fill=_rgb(tint) + (int(clamp(alpha, 0, 255)),))

    def under(self, flat, color, alpha):
        pts = self._pts(flat)
        if len(pts) >= 3:
            self.d.polygon(pts, fill=_rgb(color) + (int(alpha),))

    def over(self, flat, color, alpha, tag):
        pts = self._pts(flat)
        if len(pts) < 3:
            return
        if self.od is None:
            self.overimg = Image.new("RGBA", self.img.size, (0, 0, 0, 0))
            self.od = ImageDraw.Draw(self.overimg)
        self.od.polygon(pts, fill=_rgb(color) + (int(alpha),))

    def finish(self, blur=3.0):
        """-> the finished RGBA picture at window size."""
        k = self.SS
        base = self.img.convert("RGBa").reduce(k)             # premultiplied: clean edges when shrinking
        out = base.convert("RGBA")
        if self.softimg is not None:
            sm = self.softimg.convert("RGBa").reduce(k * 2)     # shading is blurry anyway: work at half size
            sm = sm.filter(ImageFilter.GaussianBlur(max(.4, blur / 2))).resize(base.size, Image.BILINEAR)
            sm = sm.convert("RGBA")
            sm.putalpha(ImageChops.multiply(sm.split()[3], out.split()[3]))    # keep it inside her outline
            out = Image.alpha_composite(out, sm)
        if self.overimg is not None:
            out = Image.alpha_composite(out, self.overimg.convert("RGBa").reduce(k).convert("RGBA"))
        return out

    def hit(self, x, y):
        for tag, x0, y0, x1, y1 in reversed(self.items):
            if x0 - 1 <= x <= x1 + 1 and y0 - 1 <= y <= y1 + 1:
                return tag
        return None


class KeyedPresenter:
    """Shows the smooth picture inside the Tk canvas (hard cut-out edge on Windows)."""

    def __init__(self, canvas):
        self.c = canvas
        self.item = canvas.create_image(0, 0, anchor="nw")
        self.photo = None

    def show(self, img, x, y):
        if WIN:
            mask = img.split()[3].point(lambda v: 255 if v > 96 else 0)
            flat = Image.new("RGB", img.size, _rgb(KEY))
            flat.paste(img.convert("RGB"), mask=mask)
            img = flat
        self.photo = ImageTk.PhotoImage(img)
        self.c.itemconfig(self.item, image=self.photo)
        return True


if WIN:
    class _BMIH(ctypes.Structure):
        _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
                    ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                    ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
                    ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD),
                    ("biClrImportant", wintypes.DWORD)]

    class _BLEND(ctypes.Structure):
        _fields_ = [("BlendOp", ctypes.c_ubyte), ("BlendFlags", ctypes.c_ubyte),
                    ("SourceConstantAlpha", ctypes.c_ubyte), ("AlphaFormat", ctypes.c_ubyte)]

    class LayeredPresenter:
        """Windows per-pixel transparency: soft edges, soft shadow, clicks pass through empty space."""

        def __init__(self, root):
            g = self.gdi = ctypes.WinDLL("gdi32")
            u = ctypes.WinDLL("user32", use_last_error=True)
            self.u = u
            u.GetDC.argtypes, u.GetDC.restype = [wintypes.HWND], wintypes.HDC
            g.CreateCompatibleDC.argtypes, g.CreateCompatibleDC.restype = [wintypes.HDC], wintypes.HDC
            g.CreateDIBSection.argtypes = [wintypes.HDC, ctypes.c_void_p, wintypes.UINT,
                                           ctypes.POINTER(ctypes.c_void_p), wintypes.HANDLE, wintypes.DWORD]
            g.CreateDIBSection.restype = wintypes.HBITMAP
            g.SelectObject.argtypes, g.SelectObject.restype = [wintypes.HDC, wintypes.HGDIOBJ], wintypes.HGDIOBJ
            g.DeleteObject.argtypes = [wintypes.HGDIOBJ]
            u.UpdateLayeredWindow.argtypes = [wintypes.HWND, wintypes.HDC, ctypes.POINTER(wintypes.POINT),
                                              ctypes.POINTER(wintypes.SIZE), wintypes.HDC,
                                              ctypes.POINTER(wintypes.POINT), wintypes.DWORD,
                                              ctypes.POINTER(_BLEND), wintypes.DWORD]
            u.UpdateLayeredWindow.restype = wintypes.BOOL
            u.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
            u.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
            u.GetWindowLongW.restype = ctypes.c_long
            u.GetAncestor.argtypes, u.GetAncestor.restype = [wintypes.HWND, wintypes.UINT], wintypes.HWND
            root.update_idletasks()
            self.hwnd = u.GetAncestor(root.winfo_id(), 2)
            ex = u.GetWindowLongW(self.hwnd, -20)
            u.SetWindowLongW(self.hwnd, -20, ex | 0x00080000)          # WS_EX_LAYERED
            self.screen = u.GetDC(None)
            self.mem = g.CreateCompatibleDC(self.screen)
            self.size, self.bmp, self.bits, self.old = None, None, ctypes.c_void_p(), None

        def _alloc(self, w, h):
            g = self.gdi
            bi = _BMIH()
            bi.biSize, bi.biWidth, bi.biHeight = ctypes.sizeof(_BMIH), w, -h      # top-down
            bi.biPlanes, bi.biBitCount, bi.biCompression = 1, 32, 0
            bits = ctypes.c_void_p()
            bmp = g.CreateDIBSection(self.screen, ctypes.byref(bi), 0, ctypes.byref(bits), None, 0)
            if not bmp:
                raise OSError("CreateDIBSection failed")
            old = g.SelectObject(self.mem, bmp)
            if self.bmp:
                g.DeleteObject(self.bmp)
            elif self.old is None:
                self.old = old
            self.bmp, self.bits, self.size = bmp, bits, (w, h)

        def show(self, img, x, y):
            w, h = img.size
            if (w, h) != self.size:
                self._alloc(w, h)
            r, g_, b, a = img.convert("RGBa").split()                 # Windows wants premultiplied BGRA
            data = Image.merge("RGBA", (b, g_, r, a)).tobytes()
            ctypes.memmove(self.bits, data, len(data))
            blend_fn = _BLEND(0, 0, 255, 1)
            dst, src, size = wintypes.POINT(int(x), int(y)), wintypes.POINT(0, 0), wintypes.SIZE(w, h)
            return bool(self.u.UpdateLayeredWindow(self.hwnd, self.screen, ctypes.byref(dst), ctypes.byref(size),
                                                   self.mem, ctypes.byref(src), 0, ctypes.byref(blend_fn), 2))


# =========================================================================== the character
class Character:
    def __init__(self, surface, voice=None):
        self.surf = surface
        self.voice = voice
        self.S = 0.52
        self.outfit = dict(BASE_OUTFIT, **SETS["School Days"])
        self.dress_weather = True
        now = time.time()
        self.expr, self.expr_until, self.motion_t0 = "idle", 0.0, 0.0
        self.bubble, self.bubble_until, self.talk_until = None, 0.0, 0.0
        self.st = dict(eo=1.0, pupil=1.0, bl=0.0, ba=0.0, mw=10.0, mo=0.0, mc=.6, blush=.25, lean=0.0, tilt=0.0,
                       puff=0.0, droop=0.0, gx=0.0, gy=0.0)
        self.hands = {"L": None, "R": None}
        self.pose_L = self.pose_R = "down"
        self.sway = self.swayv = self.bob = self.bobv = 0.0
        self.ahoge = self.ahogev = 0.0
        self.wvx = self.wvy = 0.0          # how fast the whole window moves (char units / s)
        self.prev_head = None
        self.blink_t0, self.next_blink, self.blink = -9.0, now + 2.0, 0.0
        self.prop = None
        self.asleep = False
        self.mode = "stand"                # stand / walk / sit / fall / held
        self.walk_dir = 1
        self.walk_phase = 0.0
        self.key_pulse = 0.0
        self.typing = False
        self.activity = None
        self.sparkle_until = 0.0
        self.petals_until = 0.0
        self.pet_until = 0.0
        self.idle_tilt, self.next_idle_tilt = 0.0, now + 3
        self.gaze_target = (0.0, 0.0)
        self.last_t = now
        self.xf = []
        self.g = (1.0, 1.0, 0.0, 0.0)
        self.pivot_y = FOOT_Y
        self.breath = 0.0
        self.tag = "body"
        self.e = EXPR["idle"]
        self.cur = "idle"
        self.wk = 1.0                      # line-width factor (the head is drawn smaller)
        self.weather = None                # None / hot / cold / rain / snow
        self.flung = False                 # thrown hard (no umbrella floating)
        self.base_blush = 0.0              # grows as she likes you more
        self.rot, self.rc, self.rs = 0.0, 1.0, 0.0     # whole-body rotation (lying down, crawling)
        self.removed = set()               # things you snatched from her: hat / umbrella / eyewear
        self.dance_t0 = 0.0
        self.beat = 0.0
        self.crawl_phase = 0.0
        self.view_off = None
        self.ox, self.oy = OFFX, TOP_PAD
        self.head_c = (160, 151)
        self.tint_lines = hasattr(surface, "finish")     # smooth renderer: outlines take the fill's colour
        self.dt = 0.016
        self.settled = True                # body rotation has finished turning
        self.air = None                    # "jump" / "flip" while she's in the air on purpose
        self.air_T = 0.8
        self.act_t0 = 0.0                  # when the current action started
        self.squash = 0.0                  # squash & stretch impulse (landings, wind-ups)
        self.leg_s = None                  # eased leg joints
        self.pg = 104.0                    # push-up: hip height above the ground
        self.trail = []                    # sword swoosh
        self.slashing = False
        self.custom, self.fx_cmds = None, []   # free pose (3D) and effect commands for this frame
        self.k_hand, self.k_hand2, self.k_ang, self.k_lean, self.k_two = (236, 300), (230, 320), 150.0, 0.0, False

    # ---------------- mood
    def current_expr(self, now):
        if now < self.expr_until:
            return self.expr
        if self.mode == "held":
            return "surprised"
        if self.mode == "fall":
            return "joy" if self.air else "falling"
        if self.asleep:
            return "sleeping"
        if self.mode == "katana":
            return "kiai" if self.slashing else "focused"
        if self.mode in ("run", "cartwheel"):
            return "go"
        if self.mode in ("swim", "stretch"):
            return "joy"
        if self.mode == "pushup":
            return "effort"
        if self.mode == "dance":
            return DANCE_FACES[int(now * .55) % len(DANCE_FACES)]
        if self.mode == "lie":
            return "love"
        if self.weather == "rain" and "umbrella" in self.removed:
            return "wet"
        if self.typing:
            return "typing"
        if self.activity in ("coding", "reading"):
            return "focused"
        return "idle"

    def set_expr(self, expr, dur):
        now = time.time()
        if expr != self.expr or now >= self.expr_until:
            self.motion_t0 = now
        self.expr, self.expr_until = expr, now + dur

    def say(self, line, expr=None, dur=3.0, speak=True):
        if isinstance(line, (list, tuple)):
            line = random.choice(line)
        shown = re.sub(r"\{(.*?)\}", r"\1", line)
        spoken = re.sub(r"\{.*?\}", "", line)[:280]
        if len(shown) > 220:
            shown = shown[:215].rsplit(" ", 1)[0] + "…"
        now = time.time()
        self.bubble = shown
        self.bubble_until = now + clamp(1.6 + len(shown) * 0.07, dur + 0.8, 15)
        if speak and self.voice and self.voice.enabled and self.voice.available:
            self.talk_until = now + 0.5 + len(spoken) * 0.065
            self.voice.say(spoken, *EXPR[expr or "idle"]["voice"])
        else:
            self.talk_until = now + 0.3 + len(shown) * 0.045

    def react(self, expr, lines=None, dur=2.8, speak=True):
        self.set_expr(expr, dur)
        if lines:
            self.say(lines, expr, dur, speak)

    # ---------------- per-frame update
    def update(self, now):
        dt = clamp(now - self.last_t, 0.001, 0.05)
        self.last_t = now
        self.dt = dt
        mode = self.mode
        d = self.walk_dir
        at = now - self.act_t0
        # whole-body rotation: eased when she changes posture, exact while she spins
        base = self.base_rot()
        spin = None
        if mode == "cartwheel":
            spin = 360.0 * d * ease(at / CART_T)
        elif mode == "fall" and self.air == "flip":
            spin = -360.0 * d * clamp(at / max(.2, self.air_T), 0, 1)
        if spin is not None:
            self.rot, self.settled = spin, False
        else:
            if abs(self.rot) > 300:                      # just finished a full turn
                self.rot = 0.0
            diff = base - self.rot
            self.settled = abs(diff) < 1.0
            self.rot = base if self.settled else self.rot + diff * min(1.0, dt * 9)
        rot = self.rot
        self.rc, self.rs = math.cos(math.radians(rot)), math.sin(math.radians(rot))
        self.squash *= math.exp(-dt * 9)
        if mode == "crawl":
            self.crawl_phase += dt * 5
        elif mode == "katana":
            self.katana_pose(at)
        elif mode == "pushup":
            self.pg = 104 - (1 - math.cos(at * 3.4)) / 2 * 38
        if mode != "katana" and self.trail:
            self.trail = []
        self.beat = beat = (now - self.dance_t0) * 2.2 if mode == "dance" else 0.0
        name = self.cur = self.current_expr(now)
        e = self.e = EXPR[name]
        st = self.st
        petting = now < self.pet_until

        if now > self.next_idle_tilt:
            self.next_idle_tilt = now + random.uniform(2.5, 6)
            self.idle_tilt = random.uniform(-4, 4)
        gx, gy = e["gaze"] if e["gaze"] else self.gaze_target
        if name == "sleeping":
            gx = gy = 0
        mk, mw, mo, mc = e["mouth"]
        lean = e["lean"] + math.sin(now * 0.45) * 1.5
        tilt = e["tilt"] + (self.idle_tilt if name in ("idle", "focused") else 0) + self.gaze_target[0] * .5
        if petting:
            tilt += 8
        if mode == "walk":
            lean += self.walk_dir * 5
            tilt += self.walk_dir * 3
        elif mode == "run":
            lean += d * 10
            tilt += d * 4
        elif mode == "dance":
            lean += math.sin(beat * math.pi) * 9
            tilt += math.sin(beat * math.pi + .6) * 10
        elif mode in ("crawl", "pushup", "swim"):
            tilt -= rot * .8
        elif mode == "katana":
            lean += self.k_lean
        elif mode == "stretch":
            lean += math.sin(at * 1.7) * 13
            tilt += math.sin(at * 1.7) * 6
        tgt = dict(eo=e["eo"], pupil=e["pupil"], bl=e["brow"][0], ba=e["brow"][1], mw=mw, mo=mo, mc=mc,
                   blush=clamp(e["blush"] + self.base_blush, 0, 1), lean=lean, tilt=tilt, puff=e["puff"],
                   droop=e["droop"], gx=gx, gy=gy)
        for k, v in tgt.items():
            rate = (16 if mode == "katana" else 6) if k in ("lean", "tilt", "droop") else 14
            st[k] += (v - st[k]) * min(1.0, dt * rate)

        if now >= self.next_blink:
            self.blink_t0 = now
            self.next_blink = now + random.uniform(2.2, 5.5)
        bt = now - self.blink_t0
        self.blink = math.sin(math.pi * bt / 0.16) if bt < 0.16 else 0.0

        mt = now - self.motion_t0
        gdx, gdy, sx, sy = 0.0, 0.0, 1.0, 1.0
        m = None if mode in ("fall", "held") or mode in SPECIAL_MODES else e["motion"]
        if m == "hop" and mt < 0.9:
            h = abs(math.sin(mt * 10)) * (1 - mt / 0.9)
            gdy = -h * 18
            sy, sx = 1 + h * 0.035, 1 - h * 0.025
        elif m == "shake":
            gdx = math.sin(now * 48) * 3
        elif m == "sway":
            gdx = math.sin(now * 4) * 8
        elif m == "bounce":
            gdy = -abs(math.sin(now * 14)) * 5
        elif m == "tremble":
            gdx = math.sin(now * 60) * 1.4
        if mode == "walk":
            self.walk_phase += dt * 9
            gdy -= abs(math.sin(self.walk_phase)) * 4
            gdx += math.sin(self.walk_phase) * 2
        elif mode == "run":
            self.walk_phase += dt * 17
            gdy -= abs(math.sin(self.walk_phase)) * 11
        elif mode == "dance":
            gdy -= abs(math.sin(beat * math.pi)) * 12
            b = int(beat) % 16
            if b >= 14:                                   # a little spin every 8 beats
                sx *= math.cos(math.pi * (beat - int(beat) + b - 14))
        elif mode == "crawl":
            gdy -= abs(math.sin(self.crawl_phase)) * 3
        sq = self.squash
        sx, sy = sx * (1 + .10 * sq), sy * (1 - .16 * sq)
        self.g = (sx, sy, gdx, gdy)
        self.pivot_y = HIP_Y if mode in ("sit", "lie", "crawl", "pushup", "swim") else FOOT_Y
        slow = name == "sleeping"
        self.breath = math.sin(now * (1.2 if slow else 2.2)) * (3.0 if slow else 1.6)

        held_prop = self.prop in HAND_PROPS and not self.asleep and mode in ("stand", "sit")
        dance_pose = DANCE_MOVES[int(beat) // 2 % len(DANCE_MOVES)] if mode == "dance" else None
        for side in ("L", "R"):
            pose = e["arms"][0 if side == "L" else 1]
            if dance_pose and now >= self.expr_until:
                pose = dance_pose[0 if side == "L" else 1]
            if mode == "held" and pose in ("down", "type", "swing"):
                pose = "flail"
            elif mode == "fall":
                pose = {"jump": "up", "flip": "hug"}.get(self.air, "flail")
            elif mode == "walk" and pose == "down":
                pose = "swing"
            elif mode == "run":
                pose = "pump"
            elif mode in ("crawl", "pushup", "swim"):
                pose = mode
            elif mode == "katana":
                pose = "katana" if side == "R" else ("katana2" if self.k_two else "hips")
            elif mode == "cartwheel":
                pose = "cart"
            elif mode == "stretch":
                pose = "reach"
            elif mode == "lie":
                pose = ("down" if side == "L" else "hug") if (self.asleep or pose in ("down", "swing", "type",
                                                                                      "hold", "cheek")) else pose
            elif self.typing and mode == "sit" and pose == "down":
                pose = "type"
            if held_prop and pose == "down":
                pose = "hold"
            if self.prop == "phone" and side == "L" and pose == "hold":
                pose = "down"
            if (side == "L" and self.weather == "rain" and "umbrella" not in self.removed
                    and mode not in SPECIAL_MODES
                    and (pose in ("down", "swing", "hold", "type") or (mode == "fall" and not self.flung))):
                pose = "umbrella"
            if pose == "crawl":
                tx, ty = self.crawl_hand(side)
            elif pose == "pushup":
                sx_, sy_ = self.to_screen(*SHOULDER[side])
                tx, ty = self.to_body(sx_ + d * 8, HIP_Y + self.pg - 6)
            elif pose == "swim":
                tx, ty = self.swim_hand(side, now)
            elif pose == "katana":
                tx, ty = self.k_hand
            elif pose == "katana2":
                tx, ty = self.k_hand2
            else:
                (tx, ty), _, _ = POSES[pose]
                if pose in HEAD_POSES:
                    tx, ty = 160 + (tx - 160) * HEAD_K, HEAD_PY + (ty - HEAD_PY) * HEAD_K
                if pose == "wave":
                    tx += math.sin(now * 10) * 14
                    ty += math.cos(now * 10) * 4
                elif pose == "flail":
                    tx += math.sin(now * 16 + (side == "L") * 2) * 18
                    ty += math.cos(now * 13 + (side == "L")) * 22
                elif pose == "swing":
                    tx += math.sin(self.walk_phase + (side == "L") * math.pi) * 16
                elif pose == "type":
                    tap = max(0.0, 1 - (now - self.key_pulse) * 8)
                    ty += (math.sin(now * 30 + (side == "L") * 2) * 4 + 6) * tap
                elif pose == "cross" and side == "L":
                    ty += 10
                elif pose == "twirl":
                    tx += math.cos(now * 7) * 5
                    ty += math.sin(now * 7) * 5
                elif pose == "pump":
                    ph = self.walk_phase + (side == "L") * math.pi
                    tx += math.cos(ph) * 4
                    ty += math.sin(ph) * 46
                if side == "L":
                    tx = 320 - tx
            cur = self.hands[side] or (tx, ty)
            k = 1.0 if pose == "katana" else min(1.0, dt * (22 if pose in ("flail", "type", "pump", "katana2")
                                                           or pose in DIRECT_POSES else 10))
            self.hands[side] = (cur[0] + (tx - cur[0]) * k, cur[1] + (ty - cur[1]) * k)
            setattr(self, "pose_" + side, pose)

        # hair / antenna physics: driven by head motion + how fast the window flies
        self.set_body_xf()
        hx, hy = self.T(160, 60)
        self.xf = []
        if self.prev_head is None:
            self.prev_head = (hx, hy)
        vx = (hx - self.prev_head[0]) / dt + self.wvx
        vy = (hy - self.prev_head[1]) / dt + self.wvy
        self.prev_head = (hx, hy)
        self.swayv += (-70 * self.sway - 7 * self.swayv - vx * 1.1) * dt
        self.sway = clamp(self.sway + self.swayv * dt, -30, 30)
        self.bobv += (-90 * self.bob - 8 * self.bobv - vy * 0.9) * dt
        self.bob = clamp(self.bob + self.bobv * dt, -22, 22)
        self.ahogev += (-160 * self.ahoge - 5 * self.ahogev - vx * 0.012 + vy * 0.02) * dt
        self.ahoge = clamp(self.ahoge + self.ahogev * dt, -1.3, 1.3)
        if name == "dryer":                                  # hair blowing in the dryer's wind
            self.sway, self.swayv = -16 + math.sin(now * 27) * 7, 0.0
            self.ahoge = -0.6 + math.sin(now * 31) * .3

    # ---------------- transforms
    def view_key(self):
        m = self.mode
        if (m in ("katana", "cartwheel") or (m == "fall" and self.air == "flip")
                or abs(self.base_rot() - self.rot) >= 1.0):
            return "big"
        if m == "lie":
            return "lie"
        if m in ("crawl", "pushup"):
            return "crawl+" if self.walk_dir > 0 else "crawl-"
        if m == "swim":
            return "swim+" if self.walk_dir > 0 else "swim-"
        return "stand"

    def base_rot(self):
        d = self.walk_dir
        return {"lie": -90.0, "crawl": 78.0 * d, "pushup": 70.0 * d, "swim": 84.0 * d}.get(self.mode, 0.0)

    def ground_off(self):
        """How far her hip is above whatever she's on (character units)."""
        m = self.mode
        if m == "sit":
            return 6
        if m == "lie":
            return 120
        if m == "crawl":
            return CRAWL_G + 10
        if m == "pushup":
            return self.pg + 10
        if m == "swim":
            return 250 + math.sin(self.last_t * 2.2) * 12
        if m == "cartwheel":
            return FOOT + 44 * math.sin(math.radians(self.rot) / 2) ** 2
        return FOOT

    def swim_hand(self, side, now):
        sx, sy = self.to_screen(*SHOULDER[side])
        ph = -now * 4.2 + (0 if side == "L" else math.pi)
        return self.to_body(sx + self.walk_dir * math.cos(ph) * 150, sy - math.sin(ph) * 80 + 20)

    def katana_pose(self, at):
        keys = KATANA_KEYS
        at = clamp(at, 0, KATANA_T)
        i = 0
        while i < len(keys) - 2 and at > keys[i + 1][0]:
            i += 1
        k0, k1 = keys[i], keys[i + 1]
        f = ease((at - k0[0]) / max(1e-6, k1[0] - k0[0]))
        hx, hy = k0[1] + (k1[1] - k0[1]) * f, k0[2] + (k1[2] - k0[2]) * f
        ang = k0[3] + (k1[3] - k0[3]) * f
        self.k_lean = k0[4] + (k1[4] - k0[4]) * f
        self.k_two, self.slashing = bool(k1[5]), bool(k1[6])
        a = math.radians(ang)
        dx, dy = math.sin(a), -math.cos(a)
        self.k_hand, self.k_ang = (hx, hy), ang
        self.k_hand2 = (hx - dx * 20, hy - dy * 20)
        if self.slashing:
            self.trail.append(((hx + dx * 204, hy + dy * 204), (hx + dx * 84, hy + dy * 84)))
            del self.trail[:-6]
        elif self.trail:
            del self.trail[0]

    def eased_legs(self, legs):
        prev = self.leg_s
        if prev and len(prev) == len(legs):
            k = min(1.0, self.dt * 22)
            out = []
            for (h0, k0, a0, _), (h1, k1, a1, kind) in zip(prev, legs):
                out.append(((h0[0] + (h1[0] - h0[0]) * k, h0[1] + (h1[1] - h0[1]) * k),
                            (k0[0] + (k1[0] - k0[0]) * k, k0[1] + (k1[1] - k0[1]) * k),
                            (a0[0] + (a1[0] - a0[0]) * k, a0[1] + (a1[1] - a0[1]) * k), kind))
            legs = out
        self.leg_s = legs
        return legs

    def to_screen(self, x, y):
        dx, dy = x - 160, y - HIP_Y
        return 160 + dx * self.rc - dy * self.rs, HIP_Y + dx * self.rs + dy * self.rc

    def to_body(self, x, y):
        dx, dy = x - 160, y - HIP_Y
        return 160 + dx * self.rc + dy * self.rs, HIP_Y - dx * self.rs + dy * self.rc

    def crawl_hand(self, side):
        sx, sy = self.to_screen(*SHOULDER[side])
        ph = self.crawl_phase + (0 if side == "L" else math.pi)
        return self.to_body(sx + self.walk_dir * (14 + math.sin(ph) * 16),
                            HIP_Y + CRAWL_G - max(0.0, math.cos(ph)) * 10)

    def set_body_xf(self):
        a = math.radians(self.st["lean"])
        self.xf = [(160, HIP_Y, math.cos(a), math.sin(a), 0, self.breath)]

    def push_head(self):
        a = math.radians(self.st["tilt"])
        self.xf.append((160, HEAD_PY, math.cos(a) * HEAD_K, math.sin(a) * HEAD_K, 0, 0))
        self.wk = HEAD_K

    def pop_head(self):
        self.xf.pop()
        self.wk = 1.0

    def T(self, x, y):
        for px, py, c, s, tx, ty in reversed(self.xf):
            x, y = px + (x - px) * c - (y - py) * s + tx, py + (x - px) * s + (y - py) * c + ty
        sx, sy, gdx, gdy = self.g
        x, y = 160 + (x - 160) * sx + gdx, self.pivot_y + (y - self.pivot_y) * sy + gdy
        if self.rot:
            dx, dy = x - 160, y - HIP_Y
            x, y = 160 + dx * self.rc - dy * self.rs, HIP_Y + dx * self.rs + dy * self.rc
        return x, y

    def P(self, x, y):
        x, y = self.T(x, y)
        return (x + self.ox) * self.S, (y + self.oy) * self.S

    def _flat(self, pts):
        """All points -> canvas pixels, using one combined matrix (much faster than T() per point)."""
        a, b, c, d, e, f = 1.0, 0.0, 0.0, 1.0, 0.0, 0.0
        for px, py, co, si, tx, ty in reversed(self.xf):
            ex, fy = px - px * co + py * si + tx, py - px * si - py * co + ty
            a, b, c, d, e, f = (co * a - si * c, co * b - si * d, si * a + co * c, si * b + co * d,
                                co * e - si * f + ex, si * e + co * f + fy)
        sx, sy, gdx, gdy = self.g
        piv = self.pivot_y
        a, b, e = a * sx, b * sx, 160 + (e - 160) * sx + gdx
        c, d, f = c * sy, d * sy, piv + (f - piv) * sy + gdy
        if self.rot:
            co, si = self.rc, self.rs
            ex, fy = 160 - 160 * co + HIP_Y * si, HIP_Y - 160 * si - HIP_Y * co
            a, b, c, d, e, f = (co * a - si * c, co * b - si * d, si * a + co * c, si * b + co * d,
                                co * e - si * f + ex, si * e + co * f + fy)
        S = self.S
        a, b, c, d, e, f = a * S, b * S, c * S, d * S, (e + self.ox) * S, (f + self.oy) * S
        out = []
        ap = out.append
        for x, y in pts:
            ap(a * x + b * y + e)
            ap(c * x + d * y + f)
        return out

    def poly(self, pts, fill, outline=INK, w=2.0, smooth=False, n=6):
        if smooth:
            pts = spline(pts, True, n)
        if outline == INK and self.tint_lines and fill and fill[0] == "#":
            outline = blend(fill, INK, .66)
        self.surf.polygon(self._flat(pts), fill, outline, max(1.0, w * self.S * self.wk) if outline else 0, self.tag)

    def line(self, pts, fill=INK, w=2.0, smooth=False):
        if smooth:
            pts = spline(pts, False)
        self.surf.line(self._flat(pts), fill, max(1.0, w * self.S * self.wk), self.tag)

    def soft(self, pts, flat=None, alpha=58, tint="#3b2340", smooth=False):
        """Soft (blurred) shading in the smooth renderer; a flat colour in the classic one."""
        if smooth:
            pts = spline(pts, True)
        self.surf.soft(self._flat(pts), flat, tint, alpha, self.tag)

    def ell(self, cx, cy, rx, ry, fill, outline=INK, w=2.0, ang=0.0):
        self.poly(ellipse_pts(cx, cy, rx, ry, ang), fill, outline, w)

    def text(self, x, y, s, size, fill):
        px, py = self.P(x, y)
        self.surf.text(px, py, s, fill, max(6, size * self.S * self.wk), self.tag)

    # ---------------- what she's wearing: outfit + weather + your colours
    def make(self, cat, iid):
        d = dict(WARDROBE[cat].get(iid) or {})
        d["id"] = iid
        return d

    def item(self, cat):
        iid = self.outfit.get(cat) or ("bare" if cat == "legs" else "none")
        if iid not in WARDROBE[cat]:
            iid = BASE_OUTFIT.get(cat, "none")
        d = self.make(cat, iid)
        for suffix, key in (("_col", "col"), ("_col2", "col2")):
            c = self.outfit.get(cat + suffix)
            if c:
                d[key] = c
        return d

    def look(self):
        o = self.outfit
        hair = o.get("hair_col") or "#6b4a3a"
        iris = o.get("eye_col") or "#2f8c7c"
        L = dict(style=o.get("hair") or "bob", hair=hair, hair_dark=blend(hair, INK, .35), iris=iris,
                 iris_lt=blend(iris, WHITE, .5), mittens=None, brolly="#ff8fb1", eyes=o.get("eyes") or "none")
        for cat in ("top", "outer", "bottom", "legs", "shoes", "head", "face", "neck", "back"):
            L[cat] = self.item(cat)
        w = self.weather if self.dress_weather else None
        if w == "hot":
            L["outer"] = self.make("outer", "none")
            if L["top"].get("sleeve") == "long":
                t = self.make("top", "tshirt")
                t["col"], t["col2"] = blend(L["top"]["col"], WHITE, .35), L["top"].get("col2", "#ffc93c")
                L["top"] = t
            if L["bottom"].get("kind") == "pants":
                L["bottom"] = self.make("bottom", "shorts")
            if L["legs"]["id"] in ("tights", "warmers", "thigh"):
                L["legs"] = self.make("legs", "ankle")
            if L["head"]["id"] not in COVER_HATS:
                L["head"] = self.make("head", "straw")
            if L["eyes"] == "none":
                L["eyes"] = "sun"
        elif w in ("cold", "snow"):
            if L["outer"]["id"] in ("none", "vest", "raincoat"):
                L["outer"] = self.make("outer", "puffer")
            if L["head"]["id"] not in ("beanie", "beret", "witch", "cap", "backcap"):
                L["head"] = self.make("head", "beanie")
            L["neck"] = self.make("neck", "scarf")
            if L["bottom"].get("kind") != "pants" and L["legs"]["id"] in ("bare", "ankle", "knee"):
                L["legs"] = self.make("legs", "tights")
            L["mittens"] = L["neck"]["col"]
        elif w == "rain":
            L["outer"] = self.make("outer", "raincoat")
            L["shoes"] = self.make("shoes", "rainboots")
            c2 = L["top"].get("col2")
            L["brolly"] = c2 if c2 and c2 not in (WHITE, "#2b2228") else "#ff8fb1"
        if "hat" in self.removed:
            L["head"] = self.make("head", "none")
        return L

    def eyewear(self, L=None):
        if "eyewear" in self.removed:
            return None
        if self.mode == "swim":
            return "goggles"
        L = L or self.look()
        if L["eyes"] != "none":
            return L["eyes"]
        if self.prop == "glasses" and not self.asleep:
            return "round"
        return None

    # ---------------- frame
    def draw(self, now):
        self.surf.clear()
        L = self.look()
        e, st = self.e, self.st
        self.ox, self.oy = self.view_off or VIEWS[self.view_key()][2:]
        self.wk = 1.0
        lying = self.mode == "lie"
        if self.mode in GROUNDED and abs(self.rot) < 2:      # soft shadow on the ground
            g0, self.g, self.xf = self.g, (1.0, 1.0, 0.0, 0.0), []
            k = 1 - clamp(-g0[3] / 70, 0, .6)
            for i in range(4):
                self.surf.under(self._flat(ellipse_pts(160, FOOT_Y + 5, (80 - i * 15) * k, 10 - i * 2.2)),
                                "#1a1020", 14 + i * 10)
            self.g = g0
        if lying:                                            # pillow under her head
            self.xf = []
            self.tag = "body"
            self.ell(150, 132, 118, 78, "#f6f2fb", INK, 2.2)
            self.line([(60, 132), (240, 132)], "#e2d9ee", 2)
        self.set_body_xf()
        self.tag = "body"
        self.draw_back_item(L, now, behind=True)
        self.push_head()
        self.tag = "hair"
        self.back_hair(L, now)
        self.xf = []
        self.wk = 1.0

        self.tag = "body"
        legs = self.eased_legs(self.leg_joints(now))
        self.draw_legs(L, legs)
        self.set_body_xf()
        self.draw_torso_skin(L)
        self.draw_bottom(L, now)
        self.draw_top(L)
        self.draw_outer(L, now)
        self.draw_knees(L)
        if lying and self.asleep:
            self.draw_blanket()
        self.draw_back_item(L, now, behind=False)
        self.draw_neck(L)
        prop = None if self.asleep else self.prop
        arms = {}
        for side in ("L", "R"):
            pose = getattr(self, "pose_" + side)
            _, pref, shape = POSES[pose]
            pref = (pref[0] if side == "R" else -pref[0], pref[1])
            if pose == "umbrella":       # forearm points toward us, so the elbow simply hangs down
                sx, sy = SHOULDER[side]
                arms[side] = ((sx - 18, sy + 80), self.hands[side], shape)
                continue
            if pose in ("crawl", "pushup"):      # elbows point back toward her hips
                pref = self.to_body(160 - self.walk_dir * 100, HIP_Y)
                pref = (pref[0] - 160, pref[1] - HIP_Y)
            elif pose == "swim":                 # elbows bend upward, out of the water
                pref = self.to_body(160, HIP_Y - 100)
                pref = (pref[0] - 160, pref[1] - HIP_Y)
            short = .74 if pose in HEAD_POSES else .8 if pose == "pump" else 1.0       # hands by her face: arms point toward us
            el, ha = ik(SHOULDER[side], self.hands[side], UPPER * short, FORE * short, pref)
            arms[side] = (el, ha, shape)
        order = ("R", "L") if self.pose_L == "cross" else ("L", "R")
        for side in order:
            el, ha, _ = arms[side]
            self.draw_arm(L, SHOULDER[side], el, ha)
        if prop in HAND_PROPS and "hold" in (self.pose_L, self.pose_R):
            self.xf.append((0, 0, 1, 0, 0, 26))
            self.draw_prop(prop)
            self.xf.pop()

        self.push_head()
        self.head_c = self.T(160, 124)
        self.draw_head(L, e, st, now)
        ew = self.eyewear(L)
        if ew:
            self.draw_eyewear(ew)
        covered = L["head"]["id"] in COVER_HATS or L["neck"]["id"] == "phones"
        if prop == "headphones" and not covered:
            self.tag = "headtop"
            self.draw_headphones()
        self.tag = "fx"
        fx = list(e["fx"])
        if (prop == "headphones" and not covered) or self.mode == "dance":
            fx.append("notes")
        if now < self.sparkle_until and "sparkle" not in fx:
            fx.append("sparkle")
        if self.weather == "hot" and now % 7 < 2.2 and "sweat" not in fx and not self.asleep:
            fx.append("sweat")
        self.draw_fx(fx, now)
        if self.weather in ("cold", "snow") and now % 3.4 < 1.4 and now >= self.talk_until:
            ph = (now % 3.4) / 1.4          # little puffs of cold breath
            r = 5 + ph * 12
            self.ell(186 + ph * 34, 196 - ph * 12, r, r * .7, "#f2f6fb", "#c3cfdf", 1.2)
        self.pop_head()

        if self.pose_L == "umbrella":
            self.draw_umbrella(L, arms["L"][1])
        self.tag = "body"
        if self.mode == "katana":
            self.draw_sword(L, arms["R"][1])
        if self.pose_R == "dryer":
            self.draw_dryer(arms["R"][1], now)
        elif self.pose_R == "twirl":
            self.draw_twirl(L, arms["R"][1], now)
        self.tag = "hand"
        for side in order:
            el, ha, shape = arms[side]
            self.draw_hand(ha, el, shape, L)
        self.xf = []
        self.tag = "fx"
        if self.mode == "run":                               # little dust puffs behind her feet
            for i in range(3):
                ph = (now * 2.4 + i / 3) % 1
                r = 7 + ph * 12
                self.surf.over(self._flat(ellipse_pts(160 - self.walk_dir * (46 + ph * 70), FOOT_Y - 4 - ph * 16,
                                                      r, r * .8)), "#e9e4ee", int(160 * (1 - ph)), "fx")
        elif self.mode == "swim" and self.settled:           # bubbles and a rippling water line
            hx, hy = self.head_c
            d = self.walk_dir
            for k, yy in enumerate((HIP_Y - 178, HIP_Y - 166)):
                x0 = -100 if d > 0 else -310
                pts = [self.to_body(x, yy + math.sin(x * .045 + now * 3 + k) * 5) for x in range(x0, x0 + 760, 38)]
                self.line(pts, "#8ccbf2" if k == 0 else "#c4e6fb", 3, True)
            for i in range(4):
                ph = (now * .7 + i * .25) % 1
                bx, by = hx + d * 34 + math.sin(now * 3 + i * 2) * 10, hy - 40 - ph * 100
                r = 3 + ph * 5
                self.poly(ellipse_pts(*self.to_body(bx, by), r, r, 0, 12), "#e6f6ff", "#7fbfe8", 1.4)
        if now < self.petals_until:
            self.draw_petals(now)
        if self.weather in ("rain", "snow"):
            self.draw_precip(now)

    def draw_sword(self, L, hand):
        """Her practice katana, with a fading swoosh behind fast cuts."""
        t = self.trail
        for i in range(len(t) - 1):
            (t0, m0), (t1, m1) = t[i], t[i + 1]
            self.surf.over(self._flat([t0, t1, m1, m0]), "#dff1ff", int(12 + 80 * (i + 1) / len(t)), "fx")
        hx, hy = hand
        a = math.radians(self.k_ang)
        dx, dy = math.sin(a), -math.cos(a)
        px, py = -dy, dx
        b = L["back"]
        grip = b.get("col2", "#c0392b") if b["id"] == "katana" else "#c0392b"
        gx, gy = hx + dx * 18, hy + dy * 18
        tip = (hx + dx * 204, hy + dy * 204)
        mid = (hx + dx * 120 + px * 3, hy + dy * 120 + py * 3)
        self.poly([(gx + px * 4.5, gy + py * 4.5), (mid[0] + px * 4, mid[1] + py * 4), tip,
                   (mid[0] - px * 3, mid[1] - py * 3), (gx - px * 4.5, gy - py * 4.5)], "#e9eef5", INK, 1.8)
        self.line([(gx + px * 2, gy + py * 2), (mid[0] + px * 2, mid[1] + py * 2), tip], WHITE, 1.6)
        he = (hx - dx * 26, hy - dy * 26)
        self.line([he, (gx, gy)], INK, 9.5)
        self.line([he, (gx, gy)], grip, 6.5)
        for k in (-.5, .1, .7):
            c = (hx + dx * 14 * k, hy + dy * 14 * k)
            self.line([(c[0] - px * 3, c[1] - py * 3), (c[0] + px * 3, c[1] + py * 3)], INK, 1.4)
        self.ell(gx, gy, 10, 4.5, "#d9b23c", INK, 1.6, math.atan2(py, px))

    # ---------------- tubes with an outline and a soft shadow (limbs, sleeves, trousers, socks)
    def chain(self, pts, rr, fill, outline=INK, shade=True, lw=2.3):
        n = len(pts)
        if outline:
            if outline == INK and self.tint_lines:
                outline = blend(fill, INK, .66)
            for i in range(n - 1):
                self.poly(capsule_pts(pts[i], pts[i + 1], rr[i] + lw, rr[i + 1] + lw), outline, None)
        for i in range(n - 1):
            self.poly(capsule_pts(pts[i], pts[i + 1], rr[i], rr[i + 1]), fill, None)
        if shade:
            sc = blend(fill, INK, .17)
            for i in range(n - 1):
                a, b = pts[i], pts[i + 1]
                d = math.hypot(b[0] - a[0], b[1] - a[1])
                if d < 1:
                    continue
                px, py = -(b[1] - a[1]) / d, (b[0] - a[0]) / d
                if px + py * .3 < 0:
                    px, py = -px, -py
                ra, rb = rr[i], rr[i + 1]
                self.soft(capsule_pts((a[0] + px * ra * .5, a[1] + py * ra * .5),
                                      (b[0] + px * rb * .5, b[1] + py * rb * .5), ra * .45, rb * .45), sc)

    def tube(self, pts, rr, fill, cap_start=True, cap_end=False, shade=True):
        self.poly(tube_pts(pts, rr, cap_start, cap_end), fill, INK, 2.2)
        if shade and len(pts) >= 2:
            a, b = pts[0], pts[-1]
            d = math.hypot(b[0] - a[0], b[1] - a[1]) or 1
            px, py = -(b[1] - a[1]) / d, (b[0] - a[0]) / d
            if px + py * .3 < 0:
                px, py = -px, -py
            sp = [(p[0] + px * r * .5, p[1] + py * r * .5) for p, r in zip(pts, rr)]
            self.soft(tube_pts(sp, [r * .42 for r in rr], False, False), blend(fill, INK, .16))

    def band(self, pts, rr, t, col, extra=1.6, width=.035):
        """A flat ring around a limb (sock tops, stripes, cuffs)."""
        sp, sr = chain_slice(pts, rr, max(0.0, t - width), min(1.0, t + width * .2))
        self.tube(sp, [r + extra for r in sr], col, cap_start=False, cap_end=False, shade=False)

    # ---------------- legs
    def leg_joints(self, now):
        mode = self.mode
        legs = []
        if mode == "sit":
            amp = 0 if self.asleep else (14 if self.cur in ("happy", "excited", "love", "adore", "cheerful") else 8)
            for side, hx, kx in ((-1, 142, 130), (1, 178, 190)):
                sw = math.sin(now * 2.3 + (side > 0) * 1.7) * amp
                legs.append(((hx, 434), (kx, 462), (kx - side * 2 + sw * .3, 596 + abs(sw) * .1), "front"))
        elif mode == "fall" and self.air:                    # a jump on purpose: knees tucked
            for side, hx in ((-1, 142), (1, 178)):
                legs.append(((hx, 448), (hx + side * 30, 534), (hx + side * 14, 604), "point"))
        elif mode == "fall":
            for side, hx in ((-1, 142), (1, 178)):
                k = math.sin(now * 14 + (side > 0) * 2) * 10
                legs.append(((hx, 448), (hx + side * 24, 566 + k), (hx + side * 40, 690 - k), "side"))
        elif mode == "run":
            for side, hx in ((-1, 142), (1, 178)):
                l = max(0.0, math.sin(self.walk_phase + (side > 0) * math.pi))
                legs.append(((hx, 448), (hx + side * 12 * l, 584 - l * 62), (hx - side * 3, 720 - l * 132),
                             "stand" if l < .2 else "point"))
        elif mode == "katana":
            for side, hx in ((-1, 142), (1, 178)):
                legs.append(((hx, 448), (hx + side * 14, 582), (hx + side * 24, 718), "stand"))
        elif mode == "cartwheel":
            for side, hx in ((-1, 142), (1, 178)):
                legs.append(((hx, 448), (hx + side * 32, 580), (hx + side * 62, 704), "point"))
        elif mode == "swim":
            d = self.walk_dir
            for side, hx in ((-1, 142), (1, 178)):
                hs = self.to_screen(hx, 448)
                k = math.sin(now * 11 + (side > 0) * math.pi) * 15
                kn = (hs[0] - d * 134, hs[1] + k * .4)
                legs.append(((hx, 448), self.to_body(*kn), self.to_body(kn[0] - d * 134, kn[1] + k), "point"))
        elif mode == "pushup":
            d = self.walk_dir
            for side, hx in ((-1, 142), (1, 178)):
                hs = self.to_screen(hx, 448)
                an = (hs[0] - d * 262, HIP_Y + self.pg - 14)
                kn = ((hs[0] + an[0]) / 2, (hs[1] + an[1]) / 2 - 4)
                legs.append(((hx, 448), self.to_body(*kn), self.to_body(*an), "side"))
        elif mode == "held":
            for side, hx in ((-1, 142), (1, 178)):
                sw = self.sway * .9 + math.sin(now * 3 + (side > 0)) * 4
                legs.append(((hx, 448), (hx + sw * .5, 584), (hx + sw, 716), "point"))
        elif mode == "lie":
            kick = 0 if self.asleep else math.sin(now * 2.5) * 10
            legs = [((142, 448), (146, 584), (140, 716), "side"),
                    ((178, 448), (210 + kick, 562), (186 + kick * .5, 694), "side")]
        elif mode == "crawl":
            d = self.walk_dir
            for side, hx in ((-1, 142), (1, 178)):
                hs = self.to_screen(hx, 448)
                ph = self.crawl_phase + (math.pi if side < 0 else 0)
                kn = (hs[0] + d * (6 + math.sin(ph) * 14), HIP_Y + CRAWL_G - max(0.0, math.cos(ph)) * 8)
                an = (kn[0] - d * 118, HIP_Y + CRAWL_G - 16)
                legs.append(((hx, 448), self.to_body(*kn), self.to_body(*an), "side"))
        else:
            for side, hx in ((-1, 142), (1, 178)):
                lift = 0.0
                if mode == "walk":
                    lift = max(0.0, math.sin(self.walk_phase + (side > 0) * math.pi)) * 18
                elif mode == "dance":
                    lift = max(0.0, math.sin(self.beat * math.pi + (side > 0) * math.pi)) * 16
                legs.append(((hx, 448), (hx - side * 2, 584 - lift * .7), (hx - side * 4, 720 - lift), "stand"))
        return legs

    @staticmethod
    def leg_chain(hip, knee, ankle):
        mid = ((hip[0] + knee[0]) / 2, (hip[1] + knee[1]) / 2)
        calf = (knee[0] + (ankle[0] - knee[0]) * .3, knee[1] + (ankle[1] - knee[1]) * .3)
        return [hip, mid, knee, calf, ankle], [16.5, 14.5, 11.3, 12.2, 7.6]

    def draw_legs(self, L, legs):
        lw, b, sh = L["legs"], L["bottom"], L["shoes"]
        tall_shoe = sh["id"] in ("boots", "rainboots", "hightops")
        for hip, knee, ankle, kind in legs:
            pts, rr = self.leg_chain(hip, knee, ankle)
            self.chain(pts, rr, SKIN)
            lid = lw["id"]
            if lid != "bare":
                t0 = lw.get("t0", 0.0)
                sp, sr = chain_slice(pts, rr, t0, 1.0)
                extra = 4.0 if lid == "warmers" else .8
                self.tube(sp, [r + extra for r in sr], lw["col"], cap_start=False, cap_end=True)
                if lid == "striped":
                    for k in range(1, 7):
                        t = t0 + (1 - t0) * k / 7
                        self.band(pts, rr, t, lw.get("col2", WHITE), extra=1.0, width=.02)
                elif lid == "warmers":
                    for k in range(1, 5):
                        self.band(pts, rr, t0 + (.95 - t0) * k / 5, blend(lw["col"], INK, .15), extra=4.4,
                                  width=.008)
                if t0 > .02:
                    self.band(pts, rr, t0 + .03, blend(lw["col"], INK, .2) if lw["col"] != WHITE else "#e6e1ec")
            if not tall_shoe:
                self.draw_shoe(sh, knee, ankle, kind)
            kindb = b.get("kind")
            if kindb in ("pants", "shorts"):
                t1 = 1.0 if kindb == "pants" else b.get("len", .3)
                sp, sr = chain_slice(pts, rr, 0, t1)
                loose = b.get("loose", 2)
                m = max(1, len(sr) - 1)
                sr2 = [r + 2 + loose * (.4 + .6 * i / m) for i, r in enumerate(sr)]
                self.tube(sp, sr2, b["col"])
                if b["id"] in ("track", "joggers"):
                    side = 1 if hip[0] > 160 else -1
                    self.line([(p[0] + side * (r * .75), p[1]) for p, r in zip(sp, sr2)], b.get("col2", WHITE), 3)
                if b["id"] == "cargo" and kindb == "pants":
                    mp, _, _ = chain_slice(pts, rr, .3, .42)[0][0], 0, 0
                    side = 1 if hip[0] > 160 else -1
                    cx = mp[0] + side * 10
                    self.poly([(cx - 9, mp[1]), (cx + 9, mp[1]), (cx + 9, mp[1] + 24), (cx - 9, mp[1] + 24)],
                              b.get("col2", "#46523a"), INK, 1.4)
            if tall_shoe:
                self.draw_shoe(sh, knee, ankle, kind)

    def draw_shoe(self, sh, knee, ankle, kind):
        sid, c, c2 = sh["id"], sh.get("col", "#6b3f2a"), sh.get("col2", WHITE)
        ax, ay = ankle
        if kind == "front":
            fx, fy, rx, ry = ax, ay + 8, 13, 11
        elif kind == "point":
            fx, fy, rx, ry = ax, ay + 10, 10, 14
        else:
            fx, fy, rx, ry = ax - 2, ay + 9, 16, 9

        def up(f):
            return (ax + (knee[0] - ax) * f, ay + (knee[1] - ay) * f)

        if sid in ("boots", "rainboots", "hightops"):
            f = {"boots": .42, "rainboots": .5, "hightops": .16}[sid]
            r = {"boots": 11.5, "rainboots": 12.5, "hightops": 10.5}[sid]
            self.chain([ankle, up(f)], [r, r - .5], c)
            self.ell(fx, fy, rx + 2, ry + 1, c, INK, 2)
            if sid == "boots":
                self.line([(fx - rx - 1, fy + ry * .55), (fx + rx + 1, fy + ry * .55)], c2, 3.5)
                for k in (.12, .22, .32):
                    p = up(k)
                    self.line([(p[0] - 6, p[1]), (p[0] + 6, p[1] + 2)], c2, 1.6)
            elif sid == "rainboots":
                p = up(.42)
                self.line([(p[0] - 5, p[1]), (ax - 5, ay - 2)], blend(c, WHITE, .6), 2.4)
            else:
                self.line([(fx - rx, fy + ry * .5), (fx + rx, fy + ry * .5)], WHITE, 3)
                self.line([(fx - rx * .6, fy - 2), (fx + rx * .5, fy + 1)], c2, 2.6)
                for k in (.05, .11):
                    p = up(k)
                    self.ell(p[0], p[1], 1.6, 1.6, WHITE, None)
        elif sid == "sandals":
            self.ell(fx, fy, rx - 1, ry - 1, SKIN, INK, 1.8)
            self.line([(fx - rx + 3, fy - 2), (fx + rx - 3, fy - 2)], c, 3)
            self.line([(ax - 6, ay + 2), (ax + 6, ay + 2)], c, 3)
            self.line([(fx - rx, fy + ry * .6), (fx + rx, fy + ry * .6)], blend(c, INK, .3), 2.4)
        elif sid == "sneakers":
            self.ell(fx, fy, rx, ry, c, INK, 2)
            self.line([(fx - rx * .6, fy - 1), (fx + rx * .5, fy + 2)], c2, 3)
            self.line([(fx - rx, fy + ry * .5), (fx + rx, fy + ry * .5)], "#c9c3cc", 2)
        elif sid == "flats":
            self.ell(fx, fy + 1, rx - 1, ry - 1, c, INK, 2)
            self.ell(fx, fy - ry * .35, 3.2, 2.6, blend(c, INK, .25), None)
        elif sid == "slippers":
            self.ell(fx, fy, rx + 3, ry + 3, c, INK, 2)
            self.ell(fx, fy - ry * .25, 5.5, 5, c2, INK, 1.2)
        else:
            self.ell(fx, fy, rx, ry, c, INK, 2)
            self.line([(fx - rx * .5, fy - ry * .3), (fx + rx * .5, fy - ry * .3)], blend(c, INK, .4), 2)
            self.line([(fx - rx + 2, fy + ry * .55), (fx + rx - 2, fy + ry * .55)], blend(c, WHITE, .2), 1.5)

    def draw_knees(self, L):
        """Sitting: her thighs point toward us, so we just see her knees."""
        b = L["bottom"]
        if self.mode != "sit" or (b.get("kind") == "skirt" and b.get("hem", 488) > 560):
            return
        lw = L["legs"]
        c = lw["col"] if lw["id"] != "bare" and lw.get("t0", 0) < .45 else SKIN
        if b.get("kind") == "pants":
            c = b["col"]
        for kx in (130, 190):
            self.ell(kx, 458, 17, 12, c, INK, 2.2)
            self.soft(ellipse_pts(kx + 5, 461, 9, 6), blend(c, INK, .14))

    # ---------------- skirts, shorts, trousers
    def draw_bottom(self, L, now):
        b = L["bottom"]
        kind, c, c2 = b.get("kind", "skirt"), b["col"], b.get("col2", WHITE)
        dk = blend(c, INK, .25)
        sit = self.mode == "sit"
        if kind in ("pants", "shorts"):
            self.poly([(104, 378), (216, 378), (221, 418), (212, 452), (160, 460), (108, 452), (99, 418)], c, INK,
                      2.2, True)
            self.soft([(196, 382), (216, 378), (221, 418), (212, 450), (200, 452), (206, 418)],
                      blend(c, INK, .12), smooth=True)
            self.line([(100, 386), (220, 386)], dk, 3)
            if b["id"] in ("jeans", "shorts", "cargo"):
                self.line([(160, 388), (160, 430)], dk, 1.6)
                self.line([(106, 396), (126, 410)], dk, 1.4)
                self.line([(214, 396), (194, 410)], dk, 1.4)
            if b["id"] in ("jeans", "cargo"):
                self.line([(100, 383), (220, 383)], "#4a3a2e", 4)
                self.poly([(152, 378), (168, 378), (168, 390), (152, 390)], "#d9c27a", INK, 1.2)
            if b["id"] == "pjpants":
                for sx, sy in ((120, 420), (196, 430)):
                    self.poly(star_pts(sx, sy, 6), c2, None)
            return
        hem = b.get("hem", 488)
        long_skirt = hem > 560
        sway = self.sway * .5
        if sit:
            if long_skirt:
                pts = [(100, 380), (220, 380), (240, 414), (246, 470), (232, 560), (160, 572), (88, 560), (74, 470),
                       (80, 414)]
            else:
                pts = [(100, 380), (220, 380), (238, 412), (240, 446), (200, 452), (160, 448), (120, 452), (80, 446),
                       (82, 412)]
        else:
            wide = 1.0 + (hem - 488) / 320
            pts = [(102, 380), (218, 380), (230, 420), (160 + 86 * wide + sway, hem), (200 + sway, hem + 5),
                   (160 + sway, hem + 1), (120 + sway, hem + 5), (160 - 86 * wide + sway, hem), (90, 420)]
        self.poly(pts, c, INK, 2.2, True)
        self.soft([(196, 384), (218, 380), (230, 420), pts[3], pts[4], (186 + sway * .5, 424)], blend(c, INK, .13),
                  smooth=True)
        bottom_y = max(p[1] for p in pts)
        if b["id"] in ("pleated", "plaid"):
            for i in (-3, -2, -1, 0, 1, 2, 3):
                x0 = 160 + i * 17
                self.line([(x0, 392), (x0 + i * 7 + sway, bottom_y - 10)], dk, 1.4)
        if b["id"] == "plaid":
            for y in (408, 436, 462):
                if y < bottom_y - 6:
                    self.line([(100 - (y - 400) * .25, y), (220 + (y - 400) * .25, y)], c2, 2.4)
            for i in (-2, 0, 2):
                x0 = 160 + i * 24 + 8
                self.line([(x0, 392), (x0 + i * 7 + sway, bottom_y - 10)], blend(c2, c, .4), 2)
        if long_skirt and not sit:
            self.line([(128, 420), (116 + sway, hem - 20)], dk, 1.4, True)
            self.line([(192, 420), (204 + sway, hem - 20)], dk, 1.4, True)
        self.line([(102, 386), (218, 386)], dk, 4)

    # ---------------- torso
    def draw_torso_skin(self, L):
        sk_sh = blend(SKIN, "#c98b7a", .35)
        self.poly([(150, 196), (170, 196), (172, 250), (148, 250)], SKIN, INK, 2)
        self.soft([(150, 204), (170, 204), (170, 216), (160, 224), (150, 216)], sk_sh, 80, "#8a4a52", True)
        body = [(146, 236), (174, 236), (198, 244), (220, 256), (226, 272), (218, 290), (216, 306), (212, 328),
                (204, 356), (212, 384), (216, 404), (160, 410), (104, 404), (108, 384), (116, 356), (108, 328),
                (104, 306), (102, 290), (94, 272), (100, 256), (122, 244)]
        self.poly(body, SKIN, INK, 2, True)
        self.line([(130, 252), (146, 256)], sk_sh, 1.4)
        self.line([(190, 252), (174, 256)], sk_sh, 1.4)

    def shade_side(self, right, col, inset=15):
        r = [p for p in right if p[1] > 262]
        if len(r) < 2:
            return
        self.soft(r + [(x - inset, y) for x, y in reversed(r)], blend(col, INK, .12), smooth=True)

    def folds(self, col, y0=338):
        fc = blend(col, INK, .28)
        self.line([(118, y0), (127, y0 + 14)], fc, 1.3)
        self.line([(202, y0), (193, y0 + 14)], fc, 1.3)
        self.line([(124, 290), (130, 300)], fc, 1.2)

    def draw_top(self, L):
        t = L["top"]
        tid, c, c2 = t["id"], t["col"], t.get("col2", WHITE)
        hem, loose = t.get("hem", 392), t.get("loose", .3)
        dk = blend(c, INK, .3)
        if tid == "hoodie":
            self.poly([(112, 238), (132, 220), (188, 220), (208, 238), (190, 256), (160, 262), (130, 256)],
                      blend(c, INK, .1), INK, 2, True)
        if tid == "turtleneck":
            self.poly([(144, 206), (176, 206), (180, 244), (140, 244)], c, INK, 2)
            for x in (150, 157, 164, 171):
                self.line([(x, 210), (x, 240)], dk, 1.2)
        if tid == "bigtee":
            pts = [(148, 236), (172, 236), (200, 244), (230, 252), (244, 272), (240, 320), (234, 380), (238, 430),
                   (82, 430), (86, 380), (80, 320), (76, 272), (90, 252), (120, 244)]
            right = [(172, 236), (200, 244), (230, 252), (244, 272), (240, 320), (234, 380), (238, 430)]
        else:
            pts, right = top_pts(hem, loose)
        self.poly(pts, c, INK, 2.4, True)
        self.shade_side(right, c)
        self.folds(c)
        if tid == "uniform":
            self.poly([(144, 234), (176, 234), (170, 298), (160, 324), (150, 298)], WHITE, INK, 1.8)
            self.poly([(146, 232), (130, 254), (158, 248)], WHITE, INK, 1.8)
            self.poly([(174, 232), (190, 254), (162, 248)], WHITE, INK, 1.8)
            self.poly([(160, 254), (142, 244), (144, 266)], c2, INK, 1.6)
            self.poly([(160, 254), (178, 244), (176, 266)], c2, INK, 1.6)
            self.poly([(160, 254), (152, 292), (160, 286)], c2, INK, 1.4)
            self.poly([(160, 254), (168, 292), (160, 286)], c2, INK, 1.4)
            self.ell(160, 254, 5, 5, c2, INK, 1.6)
            self.line([(140, 238), (147, 300), (160, 326), (157, hem - 2)], INK, 1.8)
            self.line([(180, 238), (173, 300), (160, 326)], INK, 1.8)
            for y in (346, 372):
                self.ell(152, y, 3.5, 3.5, dk, INK, 1.2)
        elif tid == "hoodie":
            for x0, x1 in ((150, 146), (170, 174)):
                self.line([(x0, 256), (x1, 306)], INK, 1.8)
                self.ell(x1, 309, 3, 4, c2, INK, 1.2)
            self.poly([(120, 334), (200, 334), (208, 380), (112, 380)], blend(c, INK, .1), INK, 1.8)
            self.line([(100, hem - 6), (220, hem - 6)], blend(c, INK, .18), 7)
        elif tid == "sweater":
            self.line([(140, 238), (160, 250), (180, 238)], dk, 6, True)
            for x in (128, 160, 192):
                self.line([(x + (3 if i % 2 else -3), 260 + i * 16) for i in range(9) if 260 + i * 16 < hem - 10],
                          blend(c, INK, .14), 2)
            self.line([(100, hem - 6), (220, hem - 6)], dk, 7)
        elif tid == "bigtee":
            self.poly([(94, 254), (120, 242), (150, 240), (160, 250), (150, 262), (124, 268), (102, 274)],
                      SKIN, None, 0, True)
            self.line([(118, 247), (112, 271)], "#4a90d9", 4)
            self.line([(160, 252), (150, 263), (124, 269), (100, 277)], INK, 2.2, True)
            self.line([(172, 240), (166, 252), (160, 254)], dk, 3)
            if not self.rot:
                self.text(152, 316, "J'aime", 17, WHITE)
                self.text(145, 340, "la", 17, WHITE)
            self.poly(heart_pts(170, 342, 10), c2, None)
        elif tid == "blouse":
            self.poly([(146, 234), (130, 256), (158, 250)], blend(c, INK, .08), INK, 1.8)
            self.poly([(174, 234), (190, 256), (162, 250)], blend(c, INK, .08), INK, 1.8)
            self.line([(160, 258), (160, hem - 4)], dk, 1.6)
            for y in (292, 330, 366):
                self.ell(160, y, 3, 3, WHITE, INK, 1)
            self.poly([(160, 252), (142, 242), (144, 262)], c2, INK, 1.2)
            self.poly([(160, 252), (178, 242), (176, 262)], c2, INK, 1.2)
            self.line([(158, 254), (148, 300)], c2, 3)
            self.line([(162, 254), (172, 300)], c2, 3)
            self.ell(160, 252, 4, 4, c2, INK, 1.2)
        elif tid == "sailor":
            self.poly([(144, 234), (176, 234), (216, 256), (208, 292), (160, 278), (112, 292), (104, 256)], c2, INK,
                      2, True)
            self.line([(112, 262), (160, 272), (208, 262)], WHITE, 2.4, True)
            self.poly([(146, 268), (174, 268), (160, 300)], "#e84a5f", INK, 1.6)
            self.ell(160, 270, 6, 5, "#e84a5f", INK, 1.4)
            self.line([(100, hem - 5), (220, hem - 5)], c2, 4)
        elif tid == "jersey":
            self.line([(142, 236), (160, 262), (178, 236)], c2, 5)
            if not self.rot:
                self.text(160, 316, "7", 34, c2)
            self.line([(222, 270), (214, hem - 4)], c2, 4)
            self.line([(98, 270), (106, hem - 4)], c2, 4)
        elif tid == "turtleneck":
            for x in (130, 190):
                self.line([(x, 262), (x + (4 if x > 160 else -4), hem - 12)], blend(c, INK, .14), 1.6)
        elif tid == "flannel":
            for x in (118, 138, 182, 202):
                self.line([(x, 250), (x + (x - 160) * .1, hem - 4)], blend(c2, c, .35), 3)
            for y in (280, 312, 344, 376):
                if y < hem - 6:
                    self.line([(104, y), (216, y)], blend(c2, c, .35), 3)
            self.poly([(146, 232), (132, 254), (158, 248)], dk, INK, 1.6)
            self.poly([(174, 232), (188, 254), (162, 248)], dk, INK, 1.6)
            self.line([(160, 250), (160, hem - 2)], INK, 1.6)
        elif tid == "tshirt":
            self.line([(144, 238), (160, 250), (176, 238)], dk, 4, True)
            self.poly(star_pts(170, 310, 18), c2, blend(c2, INK, .3), 1.6)
        elif tid == "shirt_tie":
            self.poly([(146, 232), (132, 254), (158, 250)], WHITE, INK, 1.8)
            self.poly([(174, 232), (188, 254), (162, 250)], WHITE, INK, 1.8)
            self.poly([(154, 248), (166, 248), (163, 256), (157, 256)], c2, INK, 1.4)
            self.poly([(157, 256), (163, 256), (168, 330), (160, 342), (152, 330)], c2, INK, 1.6)
            self.line([(156, 300), (166, 290)], blend(c2, WHITE, .3), 2)
        elif tid == "pajama":
            self.poly([(144, 226), (130, 256), (158, 250)], WHITE, INK, 1.8)
            self.poly([(176, 226), (190, 256), (162, 250)], WHITE, INK, 1.8)
            self.line([(160, 252), (160, hem - 2)], dk, 2.4)
            for y in (284, 320, 356):
                self.ell(166, y, 3.5, 3.5, WHITE, INK, 1.2)
            for sx, sy in ((118, 300), (202, 292), (130, 356), (196, 350), (210, 326), (112, 332)):
                self.poly(star_pts(sx, sy, 6), c2, None)

    # ---------------- jackets
    def draw_outer(self, L, now):
        o = L["outer"]
        oid = o["id"]
        if oid == "none":
            return
        c, c2 = o.get("col", "#555"), o.get("col2", WHITE)
        dk = blend(c, INK, .3)
        hem = {"bomber": 404, "denim": 398, "leather": 402, "varsity": 404, "vest": 410, "puffer": 430,
               "longcoat": 600, "raincoat": 470}[oid]
        if self.mode == "sit":
            hem = min(hem, 446)
        loose = {"puffer": 2.4, "bomber": 1.3, "varsity": 1.3, "denim": 1.0, "leather": .9, "vest": 1.1,
                 "longcoat": 1.2, "raincoat": 1.5}[oid]
        flare = 14 if oid in ("longcoat", "raincoat") and hem > 460 else 0
        pts, right = top_pts(hem, loose, flare)
        if oid == "raincoat":
            self.ell(160, 240, 50, 16, dk, INK, 2)
        if oid in ("puffer", "raincoat"):
            self.poly(pts, c, INK, 2.4, True)
            self.shade_side(right, c, 18)
            if oid == "puffer":
                for y in (276, 306, 336, 366, 396):
                    if y < hem - 8:
                        w = hip_half(y) if y > 356 else 58
                        self.line([(160 - w - 4, y - 4), (160, y + 3), (160 + w + 4, y - 4)], dk, 1.6, True)
                self.poly([(138, 222), (182, 222), (188, 248), (132, 248)], c, INK, 2)
                self.line([(160, 248), (160, hem - 2)], c2, 2.4)
            else:
                self.poly([(146, 236), (130, 260), (160, 252)], dk, INK, 1.8)
                self.poly([(174, 236), (190, 260), (160, 252)], dk, INK, 1.8)
                self.line([(160, 252), (160, hem - 2)], INK, 1.8)
                for y in (290, 326, 362, 398, 434):
                    if y < hem - 12:
                        self.line([(150, y), (170, y)], c2, 4)
                for x in (102, 188):
                    self.poly([(x, 384), (x + 30, 384), (x + 30, 406), (x, 406)], dk, INK, 1.6)
            return
        # open jackets: two front panels so her top shows in the middle
        inner_top, inner_bot = (172, 236), (180 if oid != "vest" else 176, hem)
        rp = right + [inner_bot, (176, 300), inner_top]
        lp = [(320 - x, y) for x, y in rp]
        for panel in (lp, rp):
            self.poly(panel, c, INK, 2.4, True)
        self.shade_side(right, c, 16)
        if oid == "vest":
            for sx in (-1, 1):
                for y in (300, 342):
                    x = 160 + sx * 34
                    self.poly([(x - 14, y), (x + 14, y), (x + 14, y + 28), (x - 14, y + 28)], c2, INK, 1.6)
                    self.line([(x - 14, y + 7), (x + 14, y + 7)], blend(c2, INK, .3), 1.6)
                self.line([(160 + sx * 22, 244), (160 + sx * 30, 296)], dk, 3)
            self.line([(100, 372), (220, 372)], dk, 5)
            return
        if oid in ("bomber", "varsity"):
            band = c2 if oid == "varsity" else blend(c, INK, .2)
            self.line([(102, hem - 6), (156, hem - 6)], band, 8)
            self.line([(184, hem - 6), (218, hem - 6)], band, 8)
            self.line([(144, 232), (160, 240), (176, 232)], band, 7, True)
            if oid == "bomber":
                self.line([(176, 248), (178, hem - 10)], c2, 2)
                self.line([(118, 360), (128, 380)], dk, 2)
                self.line([(202, 360), (192, 380)], dk, 2)
            else:
                if not self.rot:
                    self.text(134, 296, "K", 26, c2)
        elif oid == "denim":
            self.line([(104, 292), (154, 296)], c2, 1.4)
            self.line([(216, 292), (182, 296)], c2, 1.4)
            for x in (118, 196):
                self.poly([(x, 304), (x + 24, 304), (x + 22, 318), (x + 2, 318)], dk, INK, 1.4)
                self.ell(x + 12, 312, 2.4, 2.4, c2, None)
            self.poly([(146, 232), (130, 258), (162, 248)], dk, INK, 1.6)
            self.poly([(174, 232), (190, 258), (166, 248)], dk, INK, 1.6)
        elif oid == "leather":
            self.poly([(172, 236), (200, 256), (186, 300), (178, 276)], dk, INK, 1.8)
            self.poly([(148, 236), (120, 256), (134, 300), (142, 276)], dk, INK, 1.8)
            self.line([(196, 300), (184, 380)], c2, 2)
            self.ell(196, 300, 2.5, 3, c2, None)
            self.line([(100, hem - 8), (156, hem - 8)], c2, 2)
        elif oid == "longcoat":
            self.poly([(172, 236), (204, 258), (184, 306), (178, 276)], dk, INK, 1.8)
            self.poly([(148, 236), (116, 258), (136, 306), (142, 276)], dk, INK, 1.8)
            self.line([(96, 366), (156, 366)], dk, 8)
            self.line([(184, 366), (224, 366)], dk, 8)
            self.poly([(176, 358), (192, 358), (192, 374), (176, 374)], c2, INK, 1.4)
            for y in (320, 404, 440):
                if y < hem - 12:
                    self.ell(188, y, 3.5, 3.5, c2, INK, 1.2)

    # ---------------- arms
    def draw_arm(self, L, sh, el, ha):
        d = (ha[0] - el[0], ha[1] - el[1])
        n = math.hypot(*d) or 1
        wrist = (ha[0] - d[0] / n * 9, ha[1] - d[1] / n * 9)
        pts, rr = [sh, el, wrist], [12.5, 10.0, 7.2]
        self.chain(pts, rr, SKIN)
        o, t = L["outer"], L["top"]
        if o["id"] not in ("none", "vest"):
            col = o.get("col2") if o["id"] == "varsity" else o.get("col")
            loose = {"puffer": 8, "raincoat": 5.5}.get(o["id"], 4.5)
            cuff = o.get("col2") if o["id"] in ("bomber", "varsity") else blend(col, INK, .2)
            if o["id"] == "bomber":
                cuff = blend(col, INK, .2)
            self.sleeve(pts, rr, 1.0, col, loose, cuff)
            if o["id"] == "puffer":
                for f in (.3, .55, .8):
                    self.band(pts, rr, f, blend(col, INK, .2), extra=loose + .4, width=.006)
        else:
            frac = SLEEVE_LEN.get(t.get("sleeve", "long"), 1.0)
            if frac > 0:
                loose = 2.5 + t.get("loose", .3) * 5
                cuff = blend(t["col"], INK, .18) if t["id"] in ("sweater", "hoodie", "turtleneck") else None
                col = t["col"]
                self.sleeve(pts, rr, frac, col, loose, cuff)
                if t["id"] in ("pajama", "jersey"):
                    self.band(pts, rr, frac, WHITE if t["id"] == "pajama" else t.get("col2", WHITE),
                              extra=loose * 1.1 + .4, width=.06)

    def sleeve(self, pts, rr, frac, col, loose, cuff=None):
        sp, sr = chain_slice(pts, rr, 0.0, frac)
        m = max(1, len(sr) - 1)
        sr2 = [r + loose * (.9 + .25 * i / m) for i, r in enumerate(sr)]
        self.tube(sp, sr2, col)
        if cuff:
            cp, cr = chain_slice(pts, rr, max(0.0, frac - .07), frac)
            self.tube(cp, [r + loose * 1.05 for r in cr], cuff, cap_start=False, shade=False)

    # ---------------- things on her back
    def draw_back_item(self, L, now, behind):
        b = L["back"]
        bid = b["id"]
        if bid == "none":
            return
        c, c2 = b.get("col", "#777"), b.get("col2", WHITE)
        dk = blend(c, INK, .3)
        if not behind:
            if bid in ("backpack", "jetpack"):
                sc = c if bid == "backpack" else blend(c, INK, .45)
                for sx in (-1, 1):
                    self.chain([(160 + sx * 40, 250), (160 + sx * 36, 300), (160 + sx * 32, 360)], [6, 6, 6], sc,
                               shade=False, lw=1.8)
                    self.ell(160 + sx * 34, 330, 5, 4, c2 if bid == "backpack" else c, INK, 1.2)
            elif bid == "guitar":
                self.line([(208, 244), (114, 396)], INK, 8)
                self.line([(208, 244), (114, 396)], c2, 5)
            elif bid == "katana":
                self.line([(208, 244), (118, 392)], INK, 5)
                self.line([(208, 244), (118, 392)], c2, 3)
            elif bid == "cape":
                self.ell(160, 246, 10, 8, c2, INK, 1.6)
            return
        if bid == "backpack":
            self.poly([(86, 262), (234, 262), (240, 420), (80, 420)], c, INK, 2.2, True)
            self.poly([(96, 330), (124, 330), (124, 404), (96, 404)], c2, INK, 1.6, True)
            self.poly([(196, 330), (224, 330), (224, 404), (196, 404)], c2, INK, 1.6, True)
        elif bid in ("wings", "batwings"):
            flap = math.sin(now * 3) * .12
            if bid == "wings":
                wing = [(0, 300), (18, 248), (56, 206), (104, 182), (146, 176), (156, 198), (134, 222), (146, 240),
                        (116, 262), (124, 282), (92, 298), (96, 316), (58, 328), (20, 330)]
            else:
                wing = [(0, 294), (36, 222), (100, 182), (160, 190), (140, 238), (160, 250), (128, 288), (138, 310),
                        (100, 326), (84, 316), (56, 334), (20, 320)]
            for sx in (-1, 1):
                pts = [(160 + sx * (34 + dx * .85 * (1 + flap)), y) for dx, y in wing]
                self.poly(pts, c, INK, 2.2, True)
                rib = blend(c, INK, .2) if bid == "wings" else blend(c, WHITE, .2)
                for dx, y in ((60, 240), (96, 262), (70, 300)):
                    self.line([(160 + sx * 40, 300), (160 + sx * (34 + dx * .85 * (1 + flap)), y)], rib, 1.4)
        elif bid == "cape":
            sway = self.sway * 1.2
            pts = [(104, 252), (216, 252), (248 + sway * .5, 520), (262 + sway, 650), (160 + sway, 664),
                   (58 + sway, 650), (72 + sway * .5, 520)]
            self.poly(pts, c, INK, 2.2, True)
            self.line([(216, 256), (258 + sway, 646)], c2, 3)
            self.line([(104, 256), (62 + sway, 646)], c2, 3)
        elif bid == "guitar":
            self.chain([(118, 176), (196, 330), (222, 424)], [16, 34, 46], c, lw=2.2)
            self.ell(214, 404, 10, 10, c2, None)
        elif bid == "katana":
            self.chain([(218, 230), (116, 422)], [7, 6], c, lw=2.0)
            self.line([(204, 256), (194, 276)], c2, 3)
            if self.mode != "katana":                        # the sword is in its sheath
                self.line([(218, 230), (238, 192)], INK, 9.5)
                self.line([(218, 230), (238, 192)], c2, 6.5)
                self.ell(219, 228, 10, 4.5, "#d9b23c", INK, 1.6, .47)
        elif bid == "jetpack":
            for x in (112, 208):
                self.chain([(x, 236), (x, 352)], [21, 21], c)
                self.ell(x, 232, 16, 7, blend(c, WHITE, .3), INK, 1.6)
                self.poly([(x - 14, 352), (x + 14, 352), (x + 9, 368), (x - 9, 368)], dk, INK, 1.6)
                if self.mode in ("fall", "held"):
                    fl = 30 + math.sin(now * 40 + x) * 8
                    self.poly([(x - 8, 368), (x + 8, 368), (x, 368 + fl)], c2, None, 0, True)
                    self.poly([(x - 4, 368), (x + 4, 368), (x, 368 + fl * .6)], "#ffe27a", None, 0, True)

    # ---------------- neck
    def draw_neck(self, L):
        n = L["neck"]
        nid = n["id"]
        if nid == "none":
            return
        c, c2 = n.get("col", "#d9475d"), n.get("col2", WHITE)
        if nid == "choker":
            self.poly([(148, 222), (172, 222), (173, 230), (147, 230)], c, INK, 1.4)
            self.ell(160, 234, 3, 3, "#ffd84d", INK, 1)
        elif nid == "necklace":
            self.line([(149, 238), (160, 270), (171, 238)], c, 1.6, True)
            self.poly(heart_pts(160, 274, 6), "#ff6f9c", INK, 1.2)
        elif nid == "scarf":
            self.draw_scarf(c)
        elif nid == "phones":
            self.line([(124, 250), (160, 268), (196, 250)], INK, 7, True)
            self.line([(124, 250), (160, 268), (196, 250)], c, 4.5, True)
            for x in (122, 198):
                self.ell(x, 246, 13, 16, c, INK, 2)
                self.ell(x, 246, 6, 9, blend(c, WHITE, .5), None)
        elif nid == "kerchief":
            self.poly([(138, 238), (182, 238), (160, 276)], c, INK, 1.8, True)
            for dx, dy in ((-8, 246), (8, 246), (0, 260)):
                self.ell(160 + dx, dy, 2, 2, c2, None)
            self.ell(160, 240, 6, 5, blend(c, INK, .2), INK, 1.4)

    def draw_scarf(self, c):
        dk = blend(c, INK, .3)
        self.ell(160, 242, 38, 14, c, INK, 2.2)
        self.line([(126, 242), (194, 242)], dk, 1.5)
        sw = self.sway * .4
        self.poly([(170, 246), (188, 250), (192 + sw, 300), (196 + sw, 318), (174 + sw, 320), (170, 262)],
                  c, INK, 2, True)
        for i in range(4):
            x = 178 + sw + i * 5
            self.line([(x, 318), (x + 1, 328)], dk, 2)

    # ---------------- hair
    def back_hair(self, L, now):
        h, hd, style = L["hair"], L["hair_dark"], L["style"]
        if style in ("bob", "braid", "buns"):
            bot = 252 if style == "bob" else 228
            pts = [(92, 120), (84, 170), (88, bot - 30), (104, bot), (126, bot - 12), (194, bot - 12), (216, bot),
                   (232, bot - 30), (236, 170), (228, 120), (160, 100)]
            self.poly(self.hair_pts(pts, now, 160, 90), h, hd, 2.2, True)
        elif style == "long":
            pts = [(92, 120), (80, 200), (74, 300), (80, 420), (120, 440), (200, 440), (240, 420), (246, 300),
                   (240, 200), (228, 120), (160, 100)]
            self.poly(self.hair_pts(pts, now, 170, 220), h, hd, 2.2, True)
        elif style == "twintails":
            tail = [(106, 92), (78, 100), (54, 150), (44, 230), (50, 320), (68, 395), (82, 330), (84, 250),
                    (92, 170), (110, 122)]
            self.poly(self.hair_pts(tail, now, 100, 280), h, hd, 2.2, True)
            self.poly(self.hair_pts([(320 - x, y) for x, y in tail], now, 100, 280), h, hd, 2.2, True)
        elif style == "sidetail":
            tail = [(212, 92), (246, 106), (264, 170), (260, 260), (246, 340), (232, 270), (228, 190), (216, 130)]
            self.poly(self.hair_pts(tail, now, 100, 240), h, hd, 2.2, True)
        elif style == "ponytail":
            tail = [(150, 40), (186, 22), (216, 42), (240, 108), (244, 196), (232, 290), (216, 214), (208, 140),
                    (186, 76)]
            self.poly(self.hair_pts(tail, now, 60, 260), h, hd, 2.2, True)
        if style == "buns":
            for x in (100, 220):
                self.ell(x, 56, 30, 28, h, hd, 2.2)
                self.line(ellipse_pts(x, 56, 16, 14, 0, 10)[:8], hd, 1.6, True)
        self.ell(160, 124, 70 if style == "pixie" else 74, 76 if style == "pixie" else 80, h, hd, 2.2)
        if style == "ponytail":
            self.ell(176, 36, 12, 8, "#ff6f9c", INK, 1.6)

    def front_hair(self, L, now):
        h, hd, style = L["hair"], L["hair_dark"], L["style"]
        lock_len = {"bob": 248, "pixie": 188}.get(style, 232)
        lock = [(104, 100), (94, 142), (90, 196), (97, lock_len), (110, 206), (114, 160), (117, 118)]
        self.tag = "hair"
        self.poly(self.hair_pts(lock, now, 170, 80), h, hd, 2, True)
        if style == "braid":
            sw = self.sway
            for i in range(10):
                y = 150 + i * 21
                x = 214 + i * 1.6 + sw * (i / 10)
                r = 13.5 - i * .45
                self.ell(x, y, r, r * 1.05, h, hd, 1.8, .5 if i % 2 else -.5)
            self.ell(230 + sw, 362, 7, 5, "#ff6f9c", INK, 1.4)
            self.poly([(224 + sw, 366), (236 + sw, 366), (240 + sw, 392), (230 + sw, 384), (220 + sw, 392)], h, hd,
                      1.6, True)
        else:
            self.poly(self.hair_pts([(320 - x, y) for x, y in lock], now, 170, 80), h, hd, 2, True)
        top = [(94, 132), (92, 98), (104, 70), (128, 52), (160, 44), (192, 52), (216, 70), (228, 98), (226, 132)]
        if style == "bob":
            bottom = [(218, 114), (210, 130), (200, 104), (190, 124), (180, 100), (172, 118), (167, 102),
                      (164, 160), (152, 100), (140, 122), (130, 98), (120, 124), (110, 104), (100, 120)]
        else:
            bottom = [(218, 114), (210, 130), (200, 104), (190, 124), (180, 100), (170, 124), (160, 102),
                      (150, 126), (140, 100), (130, 122), (120, 102), (110, 126), (102, 108)]
        self.tag = "headtop"
        self.poly(top + bottom, h, hd, 2.2, True, 4)
        shine = blend(h, WHITE, .45)
        self.line([(116, 76), (134, 64), (152, 60)], shine, 4, True)
        self.line([(172, 60), (190, 64), (204, 74)], shine, 4, True)
        for a, b in (((138, 56), (128, 98)), ((182, 56), (192, 98)), ((160, 50), (158, 92))):
            self.line([a, b], hd, 1.3)
        if style == "twintails":
            for x in (104, 216):
                self.ell(x, 94, 8, 8, "#ff6f9c", INK, 1.8)
        elif style == "sidetail":
            self.ell(216, 96, 11, 9, "#ffe27a", INK, 1.8)

    # ---------------- things on her head (you can snatch these!)
    def draw_headwear(self, L):
        hw = L["head"]
        hid = hw["id"]
        if hid == "none":
            return
        self.tag = "hat_item"
        c, c2 = hw.get("col", "#d9475d"), hw.get("col2", WHITE)
        dk = blend(c, INK, .3)
        if hid == "clips":
            for dy in (0, 10):
                self.line([(200, 78 + dy), (218, 70 + dy)], INK, 6)
                self.line([(200, 78 + dy), (218, 70 + dy)], c, 3.6)
        elif hid == "bow":
            self.poly([(214, 66), (184, 44), (188, 90)], c, INK, 2, True)
            self.poly([(214, 66), (244, 44), (240, 90)], c, INK, 2, True)
            self.ell(214, 66, 8, 8, dk, INK, 1.8)
            self.line([(186, 60), (200, 64)], dk, 1.4)
            self.line([(242, 60), (228, 64)], dk, 1.4)
        elif hid in ("cap", "backcap"):
            if hid == "backcap":
                self.poly([(96, 74), (58, 66), (52, 82), (94, 90)], dk, INK, 2, True)
            self.poly([(90, 104), (94, 64), (120, 40), (160, 30), (200, 40), (226, 64), (230, 104)], c, INK, 2.2, True)
            for x in (124, 160, 196):
                self.line([(x, 36 + abs(x - 160) * .1), (x + (x - 160) * .2, 100)], dk, 1.3)
            self.ell(160, 32, 6, 4, c2, INK, 1.2)
            if hid == "cap":
                self.poly([(94, 100), (226, 100), (250, 116), (160, 128), (70, 116)], dk, INK, 2.2, True)
                self.poly(star_pts(160, 74, 12), c2, None)
            else:
                self.line([(140, 98), (180, 98)], c2, 4)
        elif hid == "beret":
            self.ell(148, 56, 86, 30, c, INK, 2.2, -.15)
            self.line([(80, 70), (214, 50)], dk, 1.5)
            self.line([(150, 28), (154, 16)], INK, 3)
        elif hid == "beanie":
            self.poly([(90, 104), (94, 66), (116, 40), (160, 28), (204, 40), (226, 66), (230, 104)], c, INK, 2.2, True)
            for x in (118, 139, 160, 181, 202):
                self.line([(x, 40 + abs(x - 160) * .25), (x + (x - 160) * .12, 92)], dk, 1.5)
            self.poly([(86, 88), (234, 88), (236, 112), (84, 112)], dk, INK, 2.2)
            self.ell(160, 24, 17, 15, WHITE, INK, 2)
        elif hid == "straw":
            self.ell(160, 92, 128, 24, c, INK, 2.2)
            self.line([(64, 96), (256, 96)], blend(c, INK, .2), 1.2)
            self.poly([(106, 92), (110, 52), (132, 32), (188, 32), (210, 52), (214, 92)], c, INK, 2.2, True)
            self.poly([(108, 72), (212, 72), (213, 90), (107, 90)], c2, INK, 1.6)
            self.poly([(198, 76), (222, 66), (220, 92)], c2, INK, 1.4)
        elif hid == "catears":
            self.line([(92, 92), (110, 58), (160, 44), (210, 58), (228, 92)], INK, 7, True)
            self.line([(92, 92), (110, 58), (160, 44), (210, 58), (228, 92)], c, 4.5, True)
            for sx in (-1, 1):
                x = 160 + sx * 50
                self.poly([(x - sx * 22, 56), (x + sx * 8, 8), (x + sx * 26, 64)], c, INK, 2)
                self.poly([(x - sx * 12, 54), (x + sx * 7, 22), (x + sx * 18, 58)], c2, None)
        elif hid == "flowers":
            self.line([(94, 86), (120, 56), (160, 46), (200, 56), (226, 86)], c2, 4, True)
            for i, (x, y) in enumerate(((98, 80), (116, 58), (140, 48), (162, 44), (184, 48), (206, 58), (222, 80))):
                col = c if i % 2 == 0 else "#ffe27a"
                for k in range(5):
                    a = k * 2 * math.pi / 5
                    self.ell(x + math.cos(a) * 6, y + math.sin(a) * 6, 5, 5, col, INK, 1)
                self.ell(x, y, 3.5, 3.5, WHITE, None)
        elif hid == "bandana":
            self.poly([(90, 104), (96, 62), (124, 40), (160, 32), (196, 40), (224, 62), (230, 104)], c, INK, 2.2, True)
            for x, y in ((120, 60), (160, 46), (200, 60), (140, 82), (180, 82), (104, 90), (216, 90)):
                self.ell(x, y, 3, 3, c2, None)
            self.poly([(222, 92), (248, 104), (240, 122), (226, 108)], c, INK, 1.8, True)
            self.poly([(222, 92), (252, 84), (256, 102)], c, INK, 1.8, True)
        elif hid == "witch":
            self.ell(160, 74, 134, 22, c, INK, 2.2)
            self.poly([(108, 72), (128, 10), (164, -48), (204, -64), (186, -30), (196, 10), (212, 72)], c, INK, 2.2,
                      True)
            self.poly([(110, 56), (210, 56), (212, 72), (108, 72)], c2, INK, 1.6)
            self.poly(star_pts(160, 28, 9), c2, None)
        elif hid == "tiara":
            self.poly([(124, 62), (130, 40), (142, 54), (160, 28), (178, 54), (190, 40), (196, 62)], c, INK, 1.8)
            self.ell(160, 46, 5, 6, c2, INK, 1.2)
            self.ell(132, 52, 3, 3, c2, None)
            self.ell(188, 52, 3, 3, c2, None)
        elif hid == "headband":
            self.poly([(94, 86), (226, 86), (228, 104), (92, 104)], c, INK, 2, True)
            self.line([(94, 95), (226, 95)], c2, 3)

    # ---------------- face extras (stickers, mask...)
    def draw_face_item(self, L, now):
        f = L["face"]
        fid = f["id"]
        if fid == "none":
            return
        c = f.get("col", "#ff5c8a")
        self.tag = "face"
        if fid == "mask":
            self.poly([(112, 170), (208, 170), (206, 196), (184, 210), (136, 210), (114, 196)], c, INK, 2, True)
            for y in (182, 194):
                self.line([(122, y), (198, y)], blend(c, INK, .15), 1.3)
            self.line([(112, 174), (100, 156)], INK, 1.4)
            self.line([(208, 174), (220, 156)], INK, 1.4)
        elif fid == "star":
            self.poly(star_pts(200, 178, 9), c, INK, 1.4)
        elif fid == "heart":
            self.poly(heart_pts(200, 180, 9), c, INK, 1.4)
        elif fid == "bandage":
            self.poly([(112, 172), (138, 166), (141, 178), (115, 184)], c, INK, 1.4)
            self.line([(124, 171), (127, 180)], blend(c, INK, .3), 1.2)
        elif fid == "freckles":
            for x, y in ((118, 172), (126, 176), (122, 168), (202, 172), (194, 176), (198, 168)):
                self.ell(x, y, 1.6, 1.6, c, None)
        elif fid == "whiskers":
            for sx in (-1, 1):
                for dy in (-5, 0, 5):
                    self.line([(160 + sx * 34, 178 + dy * .4), (160 + sx * 58, 176 + dy)], c, 1.6)
        elif fid == "warpaint":
            for sx in (-1, 1):
                for dx in (0, 9):
                    x = 160 + sx * (20 + dx)
                    self.line([(x, 166), (x + sx * 8, 186)], c, 3.2)

    # ---------------- head / face
    def hair_pts(self, pts, now, start=150.0, span=200.0, k=1.3):
        out = []
        for x, y in pts:
            w = clamp((y - start) / span, 0, 1)
            out.append((x + (self.sway * k + math.sin(now * 1.3 + y * .02) * 2) * w, y + self.bob * w * .5))
        return out

    def draw_ahoge(self, L):
        self.tag = "ahoge"
        dr = self.st["droop"]
        a = self.ahoge - .25 + (dr * 1.3 if dr > 0 else dr * .3)
        tip = (156 + math.sin(a) * 36, 48 - math.cos(a) * 36)
        mid = (154 + math.sin(a * .5) * 14, 48 - math.cos(a * .5) * 24)
        self.poly([(150, 50), (mid[0] - 3, mid[1]), tip, (mid[0] + 3, mid[1]), (162, 50)],
                  L["hair"], L["hair_dark"], 1.8, True)

    def draw_head(self, L, e, st, now):
        self.tag = "face"
        puff = st["puff"]
        if puff > .05:
            r = 13 * puff
            self.ell(108 - 4 * puff, 178, r, r * 1.15, SKIN, INK, 2)
            self.ell(212 + 4 * puff, 178, r, r * 1.15, SKIN, INK, 2)
        face = [(98, 120), (100, 95), (115, 78), (140, 68), (160, 66), (180, 68), (205, 78), (220, 95), (222, 120),
                (220, 148), (212, 170), (196, 190), (176, 204), (160, 210), (144, 204), (124, 190), (108, 170),
                (100, 148)]
        self.poly(face, SKIN, INK, 2.4, True)
        if puff > .05:
            r = 11 * puff
            self.ell(110, 178, r, r * 1.1, SKIN, None)
            self.ell(210, 178, r, r * 1.1, SKIN, None)
        self.soft([(102, 118), (130, 128), (160, 124), (190, 128), (218, 118), (214, 108), (106, 108)],
                  blend(SKIN, L["hair_dark"], .1), 70, "#8a4a52", True)

        kind = e["eyes"]
        eo = st["eo"] * (1 - self.blink)
        for cx, out in ((133, -1), (187, 1)):
            k = kind
            if kind == "wink":
                k = "happy" if out > 0 else "normal"
            if k in ("normal", "teary") and eo < 0.12:
                k = "closed"
            self.draw_eye(cx, 150, out, k, eo, st["pupil"], st["gx"], st["gy"], L, now)

        self.line([(162, 169), (160, 175)], blend(SKIN, INK, .4), 1.6)
        self.draw_mouth(e["mouth"][0], st["mw"], st["mo"], st["mc"], now)

        self.tag = "cheek"
        b = st["blush"]
        for cx in (126, 194):
            self.soft(ellipse_pts(cx, 178, 18, 9), blend(SKIN, BLUSH, b * .85), 40 + b * 150, "#ff7f9f")
            if b > .55:
                for i in (-6, 0, 6):
                    self.line([(cx + i + 2, 173), (cx + i - 2, 183)], blend(SKIN, "#ff5f86", (b - .5) * 2), 1.5)

        self.draw_face_item(L, now)
        self.front_hair(L, now)
        head = L["head"]["id"]
        if head not in COVER_HATS:
            self.draw_ahoge(L)
        if head != "none":
            self.draw_headwear(L)
        self.tag = "face"
        for cx, out in ((133, -1), (187, 1)):
            y0 = 150 - 34 - st["bl"]
            ang = st["ba"]
            self.line([(cx - out * 15, y0 + ang * .8), (cx + out * 1, y0 - 3 - ang * .1),
                       (cx + out * 17, y0 + 2 - ang * .6)], L["hair_dark"], 3.4, True)

    def draw_eye(self, cx, cy, out, kind, o, pupil, gx, gy, L, now):
        if kind == "closed":
            self.line([(cx - out * 16, cy + 4), (cx, cy + 9), (cx + out * 18, cy + 5)], INK, 3.2, True)
            self.line([(cx + out * 18, cy + 5), (cx + out * 24, cy + 1)], INK, 2.4)
            return
        if kind == "happy":
            self.line([(cx - out * 17, cy + 7), (cx - out * 2, cy - 7), (cx + out * 18, cy + 6)], INK, 3.8, True)
            self.line([(cx + out * 18, cy + 6), (cx + out * 24, cy + 2)], INK, 2.4)
            return
        if kind == "squeeze":
            self.line([(cx + out * 13, cy - 11), (cx - out * 11, cy), (cx + out * 13, cy + 11)], INK, 3.8)
            return
        if kind == "heart":
            self.poly(heart_pts(cx, cy + 2, 16 + math.sin(now * 9) * 1.5), "#ff4d8d", INK, 2)
            self.ell(cx - 6, cy - 4, 3.5, 2.5, WHITE, None)
            return
        if kind == "star":
            self.poly(star_pts(cx, cy + 2, 17 + math.sin(now * 8) * 1.5), "#ffd84d", INK, 2)
            self.ell(cx - 4, cy - 4, 3, 3, WHITE, None)
            return
        if kind == "spiral":
            pts = [(cx + math.cos(k * .55 + now * 7 * out) * (1 + k * .5),
                    cy + 2 + math.sin(k * .55 + now * 7 * out) * (1 + k * .5)) for k in range(30)]
            self.line(pts, INK, 2.4, True)
            return
        top = cy + 8 - 28 * o
        up = spline([(cx - out * 16, cy + 5), (cx - out * 7, top + 1), (cx + out * 7, top),
                     (cx + out * 19, cy + 8 - 17 * o)], n=6)
        lo = spline([(cx + out * 17, cy + 10), (cx, cy + 16), (cx - out * 15, cy + 8)], n=6)
        self.poly(up + lo, WHITE, None)
        ix, iy = cx + gx, cy + 3 + gy
        self.ell(ix, iy, 12.5, 16.5, blend(L["iris"], INK, .5), None)
        self.ell(ix, iy + 1.5, 11, 14.5, L["iris"], None)
        self.ell(ix, iy + 7, 9, 7.5, L["iris_lt"], None)
        pr = 5.5 * pupil
        self.ell(ix, iy - 1, pr, pr * 1.3, "#1c1218", None)
        self.ell(ix - 5, iy - 7, 4.2, 5.2, WHITE, None)
        self.ell(ix + 5, iy + 7, 2.2, 2.2, WHITE, None)
        self.poly(up + [(cx + out * 28, cy - 42), (cx - out * 26, cy - 42)], SKIN, None)
        self.poly(lo + [(cx - out * 24, cy + 30), (cx + out * 26, cy + 30)], SKIN, None)
        self.line(up, INK, 3.4)
        self.line(up[len(up) // 2:], INK, 5.2)
        self.line([up[-1], (cx + out * 26, cy + 3 - 17 * o)], INK, 2.6)
        self.line(lo[:len(lo) // 2], INK, 1.6)
        self.line([(cx - out * 4, top - 5), (cx + out * 12, top - 3)], blend(SKIN, INK, .35), 1.4)
        if kind == "teary":
            self.line(lo, "#9fd6ff", 2.6)
            ty = cy + 18 + (now * 20 % 22)
            tx = cx + out * 12
            self.poly([(tx, ty - 7), (tx + 4, ty + 2), (tx, ty + 6), (tx - 4, ty + 2)], "#a9dcff", INK, 1.2, True)

    def draw_mouth(self, kind, w, op, cv, now):
        mx, my = 160, 188
        if now < self.talk_until and kind == "line":
            op += 1.5 + (0.55 + 0.45 * math.sin(now * 17)) * abs(math.sin(now * 5.3)) * 7
            w = max(w, 7)
        if kind == "cat":
            self.line([(mx - w, my - 2), (mx - w / 2, my + 4), (mx, my - 1), (mx + w / 2, my + 4), (mx + w, my - 2)],
                      INK, 2.4, True)
        elif kind == "wobbly":
            self.line([(mx - w + i * w / 3, my + (2 if i % 2 else -2)) for i in range(7)], INK, 2.2)
        elif kind == "pout":
            self.line([(mx - 5, my + 2), (mx - 1, my - 2), (mx + 1, my + 1), (mx + 5, my - 1)], INK, 2.4, True)
        elif kind == "smirk":
            self.line([(mx - w, my + 1), (mx + 2, my + 2), (mx + w, my - 5)], INK, 2.4, True)
        elif op < 1.5:
            self.line([(mx - w, my - cv * 4), (mx, my + cv * 3), (mx + w, my - cv * 4)], INK, 2.4, True)
        else:
            pts = [(mx - w, my - cv * 3), (mx - w * .5, my - .5 + cv * .6), (mx, my - 1 + cv),
                   (mx + w * .5, my - .5 + cv * .6), (mx + w, my - cv * 3), (mx + w * .6, my + op * .75),
                   (mx, my + op + cv * 2), (mx - w * .6, my + op * .75)]
            self.poly(pts, MOUTH, INK, 2, True)
            if op > 5:
                self.ell(mx, my + op * .72 + cv, w * .5, op * .26, "#ff8ea3", None)
            if op > 6 and cv >= 0:
                self.ell(mx, my + 1.5 + cv * .6, w * .55, 2, WHITE, None)

    def draw_hand(self, ha, el, shape, L=None):
        mitt_col = L.get("mittens") if L else None
        fill = mitt_col or SKIN
        if mitt_col and shape != "fist":
            shape = "mitt"
        d = (ha[0] - el[0], ha[1] - el[1])
        n = math.hypot(*d) or 1
        d = (d[0] / n, d[1] / n)
        ang = math.atan2(d[1], d[0])
        perp = (-d[1], d[0])
        if perp[0] * (160 - ha[0]) < 0:
            perp = (-perp[0], -perp[1])
        cx, cy = ha[0] + d[0] * 3, ha[1] + d[1] * 3
        if shape == "fist":
            self.ell(cx, cy, 12, 11, fill, INK, 2, ang)
            self.line([(cx + d[0] * 6 - perp[0] * 6, cy + d[1] * 6 - perp[1] * 6),
                       (cx + d[0] * 6 + perp[0] * 6, cy + d[1] * 6 + perp[1] * 6)], blend(fill, INK, .4), 1.4)
            return
        fingers = {"open": (-34, -12, 10, 32), "peace": (-11, 11), "point": (0,), "mitt": ()}[shape]
        length = 10 if shape == "open" else 15 if shape == "peace" else 12
        for fa in fingers:
            a = ang + math.radians(fa)
            r = 16 + (length - 12)
            self.ell(ha[0] + math.cos(a) * r, ha[1] + math.sin(a) * r, length, 4.4, fill, INK, 1.8, a)
        self.ell(cx, cy, 14 if shape == "mitt" else 12, 10.5, fill, INK, 2, ang)
        tx, ty = ha[0] + perp[0] * 9 + d[0] * 2, ha[1] + perp[1] * 9 + d[1] * 2
        self.ell(tx, ty, 6.5, 4.2, fill, INK, 1.6, ang + math.copysign(.8, perp[0] * d[1] - perp[1] * d[0]))

    def draw_umbrella(self, L, hand):
        self.tag = "umbrella_item"
        col = L.get("brolly", "#ff8fb1")
        dk = blend(col, INK, .3)
        hx, hy = hand
        top = (hx + 44, hy - 280)
        dx, dy = top[0] - hx, top[1] - hy
        n = math.hypot(dx, dy) or 1
        u = (dx / n, dy / n)                      # along the shaft, pointing up
        p = (-u[1], u[0])
        if p[0] < 0:
            p = (-p[0], -p[1])

        def W(a, b):                              # a = across, b = down from the tip of the canopy
            return (top[0] + p[0] * a - u[0] * b, top[1] + p[1] * a - u[1] * b)

        self.line([W(0, -14), (hx, hy)], INK, 6)
        self.line([W(0, -14), (hx, hy)], "#8a6a58", 3.5)
        dome = [W(a, 52 * (abs(a) / 130) ** 1.7) for a in range(-130, 131, 13)]
        rim = []
        ribs = (130, 78, 26, -26, -78, -130)
        for i in range(len(ribs) - 1):
            a0, a1 = ribs[i], ribs[i + 1]
            for k in range(6):
                t = k / 6
                rim.append(W(a0 + (a1 - a0) * t, 52 - 12 * math.sin(math.pi * t)))
        rim.append(W(-130, 52))
        self.poly(dome + rim, col, INK, 2.2)
        for a in ribs[1:-1]:
            self.line([W(0, 0), W(a, 52)], dk, 1.6)
        self.line([W(0, 0), W(0, -14)], INK, 3)
        hook = [W(0, n - 2), W(0, n + 14), W(-5, n + 22), W(-13, n + 20), W(-15, n + 12)]
        self.line(hook, INK, 6, True)
        self.line(hook, "#8a6a58", 3.5, True)

    def draw_precip(self, now):
        if self.weather == "rain":
            for i in range(16):
                ph = (now * 1.5 + i * .37) % 1
                x = -12 + (i * 37) % 344 - ph * 30
                y = -20 + ph * 780
                if self.pose_L == "umbrella" and -10 < x < 255 and y > 50:
                    continue
                self.line([(x, y), (x - 6, y + 22)], "#7fb6e8", 2)
        else:
            for i in range(18):
                ph = (now * .16 + i * .0557) % 1
                x = (i * 41) % 340 + math.sin(now * 1.3 + i) * 14 - 10
                self.ell(x, -20 + ph * 780, 4.5, 4.5, WHITE, "#b8c4d8", 1)

    def draw_prop(self, p):
        if p == "popcorn":
            for i, x in enumerate((134, 146, 158, 170, 182)):
                self.ell(x, 296 + (i % 2) * 4, 8, 7, "#fff4c2", INK, 1.2)
            bucket = [(124, 300), (196, 300), (186, 390), (134, 390)]
            self.poly(bucket, WHITE, None)
            for x in (136, 160, 184):
                self.poly([(x - 6, 300), (x + 6, 300), (x + 4 - (x - 160) * .1, 390), (x - 4 - (x - 160) * .1, 390)],
                          "#ff5c6c", None)
            self.poly(bucket, "", INK, 2)
        elif p == "controller":
            self.poly([(116, 316), (204, 316), (218, 346), (200, 362), (182, 346), (138, 346), (120, 362), (102, 346)],
                      "#8a8db0", INK, 2, True)
            self.line([(124, 330), (138, 330)], INK, 3.5)
            self.line([(131, 323), (131, 337)], INK, 3.5)
            self.ell(186, 326, 4, 4, "#ff5c6c", None)
            self.ell(196, 334, 4, 4, "#4fb3ff", None)
        elif p == "book":
            self.poly([(112, 312), (160, 326), (208, 312), (212, 372), (160, 386), (108, 372)], "#d97b5a", INK, 2)
            self.poly([(160, 322), (116, 308), (114, 366), (160, 380)], "#fffaf0", INK, 1.6)
            self.poly([(160, 322), (204, 308), (206, 366), (160, 380)], "#fffaf0", INK, 1.6)
            for y in (326, 338, 350):
                self.line([(124, y - 4), (152, y + 4)], "#c9bfb5", 1.5)
                self.line([(168, y + 4), (196, y - 4)], "#c9bfb5", 1.5)
        elif p == "phone":
            self.poly([(180, 298), (208, 298), (208, 350), (180, 350)], "#3a3a50", INK, 2)
            self.poly([(184, 304), (204, 304), (204, 344), (184, 344)], "#9fd8ff", None)
            self.poly(heart_pts(194, 322, 7), "#ff6b9a", None)

    def draw_eyewear(self, kind):
        self.tag = "eyewear_item"
        if kind == "round":
            for cx in (133, 187):
                self.ell(cx, 150, 24, 19, "", INK, 2.4)
        elif kind == "square":
            for cx in (133, 187):
                self.poly([(cx - 24, 134), (cx + 24, 134), (cx + 24, 166), (cx - 24, 166)], "", INK, 2.6)
        elif kind == "sun":
            for cx in (133, 187):
                self.poly([(cx - 25, 134), (cx + 25, 134), (cx + 22, 158), (cx + 9, 168), (cx - 9, 168),
                           (cx - 22, 158)], "#2a2330", INK, 2.4, True)
                self.line([(cx - 14, 142), (cx - 4, 140)], "#8a7f99", 3)
        elif kind == "heart":
            for cx in (133, 187):
                self.poly(heart_pts(cx, 152, 21), "#ff5c8a", INK, 2.2)
                self.ell(cx - 7, 145, 4, 3, "#ffc0d3", None)
        elif kind == "star":
            for cx in (133, 187):
                self.poly(star_pts(cx, 150, 25, .58), "#ffe27a", INK, 2.2)
                self.ell(cx, 151, 8, 8, "#fff3c4", None)
        elif kind == "goggles":
            self.line([(96, 144), (224, 144)], "#3b7dd8", 7)
            for cx in (133, 187):
                self.ell(cx, 150, 23, 18, "#9fd8ff", INK, 2.4)
                self.line([(cx - 12, 142), (cx - 3, 139)], WHITE, 3)
        self.line([(157, 147), (163, 147)], INK, 2.6)
        self.line([(109, 145), (98, 138)], INK, 2.4)
        self.line([(211, 145), (222, 138)], INK, 2.4)

    def draw_dryer(self, hand, now):
        hx, hy = hand
        col, dk = "#ff9ec0", "#e0779c"
        self.poly([(hx - 6, hy - 4), (hx + 8, hy - 4), (hx + 11, hy + 34), (hx - 3, hy + 34)], col, INK, 2)
        self.poly([(hx - 46, hy - 26), (hx + 14, hy - 30), (hx + 20, hy - 14), (hx + 14, hy + 2), (hx - 46, hy - 4)],
                  col, INK, 2.2, True)
        self.poly([(hx - 58, hy - 22), (hx - 46, hy - 26), (hx - 46, hy - 4), (hx - 58, hy - 8)], dk, INK, 2)
        self.ell(hx + 12, hy - 14, 6, 8, WHITE, INK, 1.4)
        for i in range(3):
            ph = (now * 3 + i / 3) % 1
            x0, y0 = hx - 64 - ph * 34, hy - 22 + i * 7 - ph * 6
            self.line([(x0, y0), (x0 - 14, y0 - 2)], "#9fd3ff", 2.4)

    def draw_twirl(self, L, hand, now):
        hx, hy = hand
        pts = [(hx + math.cos(t * .9 + now * 7) * (3 + t * .9), hy - 6 + math.sin(t * .9 + now * 7) * (3 + t * .9))
               for t in range(12)]
        self.line([(hx - 14, hy - 46), pts[-1]], L["hair"], 7)
        self.line(pts, L["hair"], 5, True)

    def draw_blanket(self):
        pts = [(54, 392), (266, 388), (284, 560), (276, 736), (50, 740), (40, 560)]
        self.poly(pts, "#bcd6f2", INK, 2.2, True)
        for y in (460, 530, 600, 670):
            self.line([(46, y), (282, y)], "#9fbfe3", 2)
        for x in (100, 160, 220):
            self.line([(x, 398), (x, 734)], "#9fbfe3", 2)
        self.line([(54, 404), (266, 400)], WHITE, 7)

    def draw_glasses(self):
        for cx in (133, 187):
            self.ell(cx, 150, 24, 19, "", INK, 2.4)
        self.line([(157, 148), (163, 148)], INK, 2.4)
        self.line([(109, 146), (100, 140)], INK, 2.4)
        self.line([(211, 146), (220, 140)], INK, 2.4)

    def draw_headphones(self):
        pts = [(90, 150), (92, 84), (160, 38), (228, 84), (230, 150)]
        self.line(pts, INK, 13, True)
        self.line(pts, "#ff8fb1", 9, True)
        for x in (86, 234):
            self.ell(x, 152, 15, 23, "#ff8fb1", INK, 2.2)
            self.ell(x, 152, 7, 13, "#ffd0de", None)

    def draw_petals(self, now):
        for i in range(7):
            ph = (now * .12 + i * .143) % 1
            x = -10 + ((i * 53) % 340) + math.sin(now * 1.5 + i) * 18 - ph * 40
            y = -20 + ph * 780
            self.ell(x, y, 7, 4, "#ffc3d6", "#e58aa8", 1, now * 2 + i)

    # ---------------- effects
    def draw_fx(self, fx, now):
        for f in fx:
            if f == "hearts":
                for i in range(3):
                    ph = (now * .55 + i / 3) % 1
                    x = 160 + (i - 1) * 70 + math.sin(now * 2 + i * 2) * 8
                    self.poly(heart_pts(x, 70 - ph * 110, 9 + 5 * math.sin(ph * math.pi)), "#ff6b9a", INK, 1.5)
            elif f == "sparkle":
                for i, (x, y) in enumerate(((64, 70), (258, 60), (54, 170), (268, 160))):
                    self.poly(sparkle_pts(x, y, 4 + 9 * abs(math.sin(now * 4 + i * 1.3))), "#ffd84d", None)
            elif f == "anger":
                cx, cy, k = 214, 78, 1 + .15 * math.sin(now * 12)
                for sx, sy in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
                    self.line([(cx + sx * 11 * k, cy + sy * 2 * k), (cx + sx * 3 * k, cy + sy * 3 * k),
                               (cx + sx * 2 * k, cy + sy * 11 * k)], "#ff3b5c", 3.4, True)
            elif f == "sweat":
                yy = 96 + (now * 16 % 12)
                self.poly([(232, yy - 13), (240, yy + 3), (232, yy + 10), (224, yy + 3)], "#a8dcff", INK, 1.5, True)
            elif f == "gloom":
                for i, x in enumerate(range(118, 206, 11)):
                    self.line([(x, 66), (x, 98 + (i % 3) * 6)], "#7d86c9", 2)
            elif f == "excl":
                self.text(254, 60 + math.sin(now * 10) * 2, "!", 38, "#ff4d6d")
            elif f == "question":
                self.text(252, 62 + math.sin(now * 4) * 3, "?", 34, "#4fa8ff")
            elif f == "dots":
                for i in range(3):
                    if (now * 2.5) % 4 > i:
                        self.ell(232 + i * 12, 96, 3.5, 3.5, INK, None)
            elif f in ("z", "zzz"):
                n = 1 if f == "z" else 3
                for i in range(n):
                    ph = (now * .35 + i / n) % 1
                    self.text(224 + ph * 34 + i * 4, 76 - ph * 76, "Z" if i % 2 else "z", 15 + i * 6 + ph * 8,
                              "#7d8fd6")
            elif f == "stars":
                for i in range(3):
                    a = now * 3.2 + i * 2.094
                    self.poly(star_pts(160 + math.cos(a) * 66, 34 + math.sin(a) * 13, 9), "#ffd84d", INK, 1.2)
            elif f == "notes":
                for i in range(2):
                    ph = (now * .4 + i * .5) % 1
                    x = (262 if i == 0 else 56) + math.sin(now * 3 + i) * 6
                    self.text(x, 150 - ph * 90, "♪", 24, "#ff6b9a")
            elif f == "tears":
                for cx, out in ((133, -1), (187, 1)):
                    wob = math.sin(now * 9 + out) * 2
                    pts = [(cx + out * 6, 158), (cx + out * 16 + wob, 182), (cx + out * 20 - wob, 206),
                           (cx + out * 26, 206), (cx + out * 24 + wob, 182), (cx + out * 16, 158)]
                    self.poly(pts, "#a9dcff", INK, 1.2, True)
                    ph = (now * 2 + (out > 0) * .5) % 1
                    self.ell(cx + out * (30 + ph * 30), 160 - math.sin(ph * math.pi) * 22 + ph * 20, 4, 5,
                             "#a9dcff", INK, 1)


# =========================================================================== small windows
def _transparent_toplevel(root):
    w = tk.Toplevel(root)
    w.overrideredirect(True)
    w.attributes("-topmost", True)
    bg = "#fdf3ff"
    if WIN:
        bg = KEY
        w.config(bg=KEY)
        w.attributes("-transparentcolor", KEY)
    elif MAC:
        try:
            w.attributes("-transparent", True)
            w.config(bg="systemTransparent")
            bg = "systemTransparent"
        except tk.TclError:
            pass
    return w, bg


class ItemWindow:
    """Something you snatched from Kiko (hat, umbrella, glasses). You can carry it around, drop it,
    or drop it back on her. If it lands on the floor she walks over and picks it up."""
    SIZES = {"hat": (300, 200, 0, 0), "umbrella": (290, 352, 0, 20), "eyewear": (150, 60, 0, 0)}

    def __init__(self, app, kind, x, y):
        self.app, self.kind = app, kind
        self.w, bg = _transparent_toplevel(app.root)
        S = app.ch.S
        cw, chh, ox, oy = self.SIZES[kind]
        self.Wp, self.Hp = int(cw * HEAD_K * S) if kind != "umbrella" else int(cw * S), \
            int(chh * HEAD_K * S) if kind != "umbrella" else int(chh * S)
        self.c = tk.Canvas(self.w, width=self.Wp, height=self.Hp, bg=bg, highlightthickness=0, bd=0)
        self.c.pack()
        r = self.r = Character(TkSurface(self.c))
        src = app.ch
        r.S, r.weather, r.dress_weather, r.outfit = S, src.weather, src.dress_weather, dict(src.outfit)
        L0 = src.look()
        self.head_item, self.ew = L0["head"], src.eyewear(L0)
        self.x, self.y, self.vx, self.vy = float(x), float(y), 0.0, 0.0
        self.state = "held"
        self.landed_t = 0.0
        self.alive = True
        self.c.bind("<ButtonPress-1>", self.on_press)
        self.c.bind("<B1-Motion>", self.on_drag)
        self.c.bind("<ButtonRelease-1>", self.on_release)
        self.render()
        self.place()

    def render(self):
        r = self.r
        r.surf.clear()
        r.g, r.rot, r.rc, r.rs = (1.0, 1.0, 0.0, 0.0), 0.0, 1.0, 0.0
        L = r.look()
        cw, chh, ox, oy = self.SIZES[self.kind]
        if self.kind == "umbrella":
            r.xf, r.wk = [], 1.0
            r.ox, r.oy = ox, oy
            r.draw_umbrella(L, (100, 300))
            return
        # head-space items are drawn at head scale around a point, then shifted into this little window
        cx, cy = (160, 30) if self.kind == "hat" else (160, 150)
        r.xf = [(cx, cy, HEAD_K, 0.0, 0, 0)]
        r.wk = HEAD_K
        r.ox = -(cx - cw * HEAD_K / 2)
        r.oy = -(cy - chh * HEAD_K / 2)
        if self.kind == "hat":
            L["head"] = self.head_item
            r.draw_headwear(L)
        else:
            r.draw_eyewear(self.ew or "round")

    def place(self):
        try:
            self.w.geometry(f"{self.Wp}x{self.Hp}+{int(self.x - self.Wp / 2)}+{int(self.y - self.Hp / 2)}")
        except tk.TclError:
            self.alive = False

    def destroy(self):
        self.alive = False
        try:
            self.w.destroy()
        except tk.TclError:
            pass

    def on_press(self, e):
        self.state = "held"
        self.grab = (self.x - e.x_root, self.y - e.y_root)
        self.hist = [(time.time(), e.x_root, e.y_root)]

    def on_drag(self, e):
        if self.state != "held":
            return
        self.x, self.y = e.x_root + self.grab[0], e.y_root + self.grab[1]
        now = time.time()
        self.hist = [h for h in self.hist if now - h[0] < .1] + [(now, e.x_root, e.y_root)]
        self.place()

    def on_release(self, e):
        self.release(getattr(self, "hist", []))

    def release(self, hist):
        if self.app.item_over_kiko(self):
            self.app.give_back(self)
            return
        if len(hist) >= 2 and hist[-1][0] - hist[0][0] > .005:
            dt = hist[-1][0] - hist[0][0]
            self.vx = clamp((hist[-1][1] - hist[0][1]) / dt, -2500, 2500)
            self.vy = clamp((hist[-1][2] - hist[0][2]) / dt, -2500, 2500)
        self.state = "fall"

    def step(self, dt):
        if self.state != "fall":
            return
        self.vy += GRAVITY * dt
        self.x += self.vx * dt
        self.y += self.vy * dt
        wl, wt, wr, wb = work_area_at(self.x, self.y, self.app.root)
        self.x = clamp(self.x, wl + self.Wp / 2, wr - self.Wp / 2)
        if self.y + self.Hp / 2 >= wb:
            self.y = wb - self.Hp / 2
            if self.vy > 500:
                self.vy *= -0.35
                self.vx *= 0.6
            else:
                self.state, self.vx, self.vy = "rest", 0.0, 0.0
                self.landed_t = time.time()
        self.place()


class Vault:
    """Kiko's wardrobe: pick clothes by category, recolor them, save outfits to slots."""
    BG, PANEL, HI = "#241d2e", "#3a3046", "#ff8fb1"

    def __init__(self, app):
        self.app = app
        w = self.w = tk.Toplevel(app.root)
        w.title(f"{NAME}'s Vault")
        w.configure(bg=self.BG)
        w.attributes("-topmost", True)
        w.protocol("WM_DELETE_WINDOW", self.hide)
        left = tk.Frame(w, bg=self.BG)
        left.grid(row=0, column=0, sticky="ns", padx=(10, 4), pady=10)
        self.cat_btns = {}
        for cid, lab in CATEGORIES:
            b = tk.Button(left, text=lab, width=13, anchor="w", relief="flat", bg=self.PANEL, fg="white",
                          activebackground=self.HI, font=(FONT, 10, "bold"), command=lambda c=cid: self.show(c))
            b.pack(fill="x", pady=1)
            self.cat_btns[cid] = b
        right = tk.Frame(w, bg=self.BG)
        right.grid(row=0, column=1, sticky="nsew", padx=(4, 10), pady=10)
        self.title = tk.Label(right, text="", bg=self.BG, fg="#ffd84d", font=(FONT, 14, "bold"))
        self.title.pack(anchor="w")
        self.grid = tk.Frame(right, bg=self.BG)
        self.grid.pack(fill="both", expand=True, pady=6)
        bar = tk.Frame(right, bg=self.BG)
        bar.pack(fill="x")

        def btn(parent, text, cmd, bg=None):
            return tk.Button(parent, text=text, command=cmd, relief="flat", bg=bg or self.HI, fg="white",
                             activebackground="#ff6f9c", font=(FONT, 9, "bold"), padx=6)

        self.recolor_btn = btn(bar, "Recolor", self.recolor)
        self.recolor_btn.pack(side="left", padx=2)
        self.reset_btn = btn(bar, "Default color", self.reset_color, self.PANEL)
        self.reset_btn.pack(side="left", padx=2)
        btn(bar, "Random outfit", self.randomize, "#7c5cc4").pack(side="left", padx=2)
        slots = tk.Frame(right, bg=self.BG)
        slots.pack(fill="x", pady=(8, 0))
        tk.Label(slots, text="My outfits:", bg=self.BG, fg="white", font=(FONT, 9, "bold")).pack(side="left")
        for i in range(1, 5):
            btn(slots, f"Save {i}", lambda i=i: self.save_slot(i), self.PANEL).pack(side="left", padx=1)
            btn(slots, f"Wear {i}", lambda i=i: self.load_slot(i), "#4a8f7a").pack(side="left", padx=(0, 5))
        self.weather_var = tk.BooleanVar(value=bool(app.cfg.get("dress_weather", True)))
        tk.Checkbutton(right, text="Change clothes for the weather automatically", variable=self.weather_var,
                       command=self.toggle_weather, bg=self.BG, fg="white", selectcolor=self.PANEL,
                       activebackground=self.BG, activeforeground="white", font=(FONT, 9)).pack(anchor="w",
                                                                                                pady=(8, 0))
        self.cat = "sets"
        self.show("sets")
        w.withdraw()

    def items_for(self, cat):
        if cat == "sets":
            return [(k, k, None) for k in SETS]
        if cat == "hair":
            return [(k, v, None) for k, v in WARDROBE["hair"].items()]
        if cat in ("hair_col", "eye_col"):
            cols = HAIR_COLORS if cat == "hair_col" else EYE_COLORS
            return [(c, "", c) for c in cols] + [("custom", "Custom...", None)]
        return [(k, v["label"], v.get("col")) for k, v in WARDROBE[cat].items()]

    def show(self, cat):
        self.cat = cat
        for c, b in self.cat_btns.items():
            b.configure(bg=self.HI if c == cat else self.PANEL)
        for wdg in self.grid.winfo_children():
            wdg.destroy()
        self.title.configure(text=dict(CATEGORIES)[cat])
        cur = None if cat == "sets" else self.app.ch.outfit.get(cat)
        swatch = cat in ("hair_col", "eye_col")
        for i, (iid, label, col) in enumerate(self.items_for(cat)):
            sel = iid == cur
            if cat in RECOLORABLE and sel and self.app.ch.outfit.get(cat + "_col"):
                col = self.app.ch.outfit[cat + "_col"]
            bg = col or "#4a3f58"
            fg = "#1e1a22" if col and lum(col) > .6 else "white"
            text = ("✓ " if sel else "") + (label or ("✓" if sel else " "))
            b = tk.Button(self.grid, text=text, width=4 if swatch and label == "" else 17, height=2, bg=bg, fg=fg,
                          relief="solid" if sel else "flat", bd=3 if sel else 0, font=(FONT, 9, "bold"),
                          activebackground=blend(bg, WHITE, .3), command=lambda v=iid: self.pick(v))
            cols = 6 if swatch else 3
            b.grid(row=i // cols, column=i % cols, padx=3, pady=3, sticky="ew")
        state = "normal" if cat in RECOLORABLE else "disabled"
        self.recolor_btn.configure(state=state)
        self.reset_btn.configure(state=state)

    def pick(self, iid):
        app = self.app
        if self.cat == "sets":
            app.wear_set(iid)
        elif self.cat in ("hair_col", "eye_col"):
            if iid == "custom":
                from tkinter import colorchooser
                res = colorchooser.askcolor(color=app.ch.outfit.get(self.cat), parent=self.w,
                                            title=f"{NAME}'s {'hair' if self.cat == 'hair_col' else 'eye'} color")
                if not res or not res[1]:
                    return
                iid = res[1]
            app.set_outfit(self.cat, iid)
        else:
            app.set_outfit(self.cat, iid)
        self.show(self.cat)

    def recolor(self):
        if self.cat not in RECOLORABLE:
            return
        from tkinter import colorchooser
        cur = self.app.ch.item(self.cat).get("col", "#ff8fb1")
        res = colorchooser.askcolor(color=cur, parent=self.w, title="Pick a color")
        if res and res[1]:
            self.app.set_outfit(self.cat + "_col", res[1])
            self.show(self.cat)

    def reset_color(self):
        if self.cat in RECOLORABLE:
            self.app.set_outfit(self.cat + "_col", None)
            self.app.set_outfit(self.cat + "_col2", None, comment=False)
            self.show(self.cat)

    def randomize(self):
        self.app.random_outfit()
        self.show(self.cat)

    def save_slot(self, i):
        self.app.cfg.setdefault("slots", {})[str(i)] = dict(self.app.ch.outfit)
        self.app.save()
        self.app.ch.react("proud", [f"Saved to outfit slot {i}!"], 2)

    def load_slot(self, i):
        o = self.app.cfg.get("slots", {}).get(str(i))
        if not o:
            self.app.ch.react("think", [f"Slot {i} is empty! Press Save {i} first~"], 2.5)
            return
        self.app.ch.outfit = dict(o)
        self.app.return_all_items()
        self.app.outfit_changed()
        self.show(self.cat)

    def toggle_weather(self):
        self.app.cfg["dress_weather"] = self.app.ch.dress_weather = self.weather_var.get()
        self.app.save()

    def show_window(self):
        app = self.app
        sw, sh = app.root.winfo_screenwidth(), app.root.winfo_screenheight()
        x = app.x - 640 if app.x > 700 else app.x + 200 * app.ch.S
        self.w.geometry(f"+{int(clamp(x, 0, sw - 640))}+{int(clamp(app.y - 520, 0, sh - 520))}")
        self.w.deiconify()
        self.w.lift()
        self.show(self.cat)

    def hide(self):
        self.w.withdraw()


class BubbleWindow:
    """Speech bubble in its own little window so it never gets clipped."""

    def __init__(self, root):
        self.w, bg = _transparent_toplevel(root)
        self.c = tk.Canvas(self.w, bg=bg, highlightthickness=0, bd=0)
        self.c.pack()
        self.text = None
        self.size = (10, 10)
        self.on_hide = None
        self.w.withdraw()
        self.c.bind("<Button-1>", lambda e: self.hide(True))

    def hide(self, clicked=False):
        if self.text is not None:
            self.text = None
            self.w.withdraw()
            if clicked and self.on_hide:
                self.on_hide()

    def show(self, text, x_center, y_bottom):
        if text != self.text:
            self.text = text
            c = self.c
            c.delete("all")
            tid = c.create_text(0, 0, text=text, width=270, anchor="nw", justify="center", fill=INK,
                                font=(FONT, -15, "bold"))
            x1, y1, x2, y2 = c.bbox(tid)
            tw, th = x2 - x1, y2 - y1
            pad = 12
            W, Hh = tw + pad * 2 + 4, th + pad * 2 + 18
            c.config(width=W, height=Hh)
            c.coords(tid, pad + 2, pad + 2)
            bx1, by1, bx2, by2 = 2, 2, W - 2, th + pad * 2 + 2
            r = 14
            pts = [bx1 + r, by1, bx2 - r, by1, bx2, by1, bx2, by1 + r, bx2, by2 - r, bx2, by2, bx2 - r, by2,
                   bx1 + r, by2, bx1, by2, bx1, by2 - r, bx1, by1 + r, bx1, by1]
            pts = pts[:2] + pts + pts[:2]
            c.create_polygon(pts, smooth=True, fill=WHITE, outline=INK, width=2)
            mx = W / 2
            c.create_polygon(mx - 9, by2 - 1, mx + 9, by2 - 1, mx + 4, Hh - 2, fill=WHITE, outline=INK, width=2)
            c.create_line(mx - 7, by2 - 1, mx + 7, by2 - 1, fill=WHITE, width=3)
            c.tag_raise(tid)
            self.size = (W, Hh)
            self.w.deiconify()
            self.w.attributes("-topmost", True)
        W, Hh = self.size
        self.w.geometry(f"+{int(x_center - W / 2)}+{int(y_bottom - Hh)}")


class PaperPlane:
    def __init__(self, root, x, y, direction):
        self.w, bg = _transparent_toplevel(root)
        self.c = tk.Canvas(self.w, width=70, height=50, bg=bg, highlightthickness=0, bd=0)
        self.c.pack()
        self.x, self.y = x, y
        self.vx, self.vy = 520 * direction, -260
        self.t0 = self.last = time.time()
        self.root = root
        self.step()

    def step(self):
        now = time.time()
        dt = now - self.last
        self.last = now
        t = now - self.t0
        self.vy = min(self.vy + 160 * dt, 120) + math.sin(t * 5) * 300 * dt
        self.x += self.vx * dt
        self.y += self.vy * dt
        ang = math.atan2(self.vy, self.vx)
        ca, sa = math.cos(ang), math.sin(ang)
        flat = []
        for px, py in ((28, 0), (-18, -14), (-8, 0), (-18, 12)):
            flat += [35 + px * ca - py * sa, 25 + px * sa + py * ca]
        c = self.c
        c.delete("all")
        c.create_polygon(flat, fill=WHITE, outline=INK, width=2)
        c.create_line(flat[0], flat[1], flat[4], flat[5], fill="#b8b0c8", width=1.5)
        vl, vt, vr, vb = virtual_screen(self.root)
        try:
            self.w.geometry(f"70x50+{int(self.x - 35)}+{int(self.y - 25)}")
        except tk.TclError:
            return
        if t > 7 or self.x < vl - 100 or self.x > vr + 100 or self.y > vb + 50:
            self.w.destroy()
            return
        self.root.after(30, self.step)


# =========================================================================== memory
def norm(text):
    t = re.sub(r"\s+", " ", text.lower().strip())
    return t.strip(" ?!.~,")


class Memory:
    """Everything Kiko learns about you. Saved in ~/.kiko_memory.json."""
    LEVELS = {-1: "a bit grumpy with each other", 0: "new friends", 1: "friends", 2: "good friends",
              3: "best friends"}
    ACT_LABELS = {"coding": "coding", "music": "listening to music", "video": "watching videos",
                  "chat": "chatting with friends", "reading": "reading and studying", "game": "gaming",
                  "browse": "browsing the web"}

    def __init__(self):
        self.data = self.fresh()
        try:
            with open(MEMORY_PATH, encoding="utf-8") as f:
                loaded = json.load(f)
            if isinstance(loaded, dict):
                self.data.update(loaded)
        except Exception:
            pass
        self.prev_seen = self.data.get("last_seen")
        self.data["last_seen"] = datetime.date.today().isoformat()
        self.dirty = True

    @staticmethod
    def fresh():
        return dict(name=None, facts=[], likes=[], taught={}, qa={}, affection=5.0, counts={}, minutes={},
                    history=[], last_seen=None, first_met=datetime.date.today().isoformat())

    def save(self):
        if not self.dirty:
            return
        try:
            tmp = MEMORY_PATH + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.data, f, indent=1, ensure_ascii=False)
            os.replace(tmp, MEMORY_PATH)
            self.dirty = False
        except Exception:
            pass

    def wipe(self):
        self.data = self.fresh()
        self.data["last_seen"] = datetime.date.today().isoformat()
        self.dirty = True
        self.save()

    def bump(self, counter, delta=0.0):
        c = self.data.setdefault("counts", {})
        c[counter] = c.get(counter, 0) + 1
        self.data["affection"] = clamp(float(self.data.get("affection", 0)) + delta, -50, 100)
        self.dirty = True

    def count(self, k):
        return self.data.get("counts", {}).get(k, 0)

    def level(self):
        a = self.data.get("affection", 0)
        return -1 if a < 0 else 0 if a < 15 else 1 if a < 40 else 2 if a < 75 else 3

    def days_away(self):
        try:
            return (datetime.date.today() - datetime.date.fromisoformat(self.prev_seen)).days
        except Exception:
            return 0

    def add_minutes(self, cat, mins):
        m = self.data.setdefault("minutes", {})
        m[cat] = round(m.get(cat, 0) + mins, 3)
        self.dirty = True

    def add_history(self, role, text):
        h = self.data.setdefault("history", [])
        h.append([role, text[:1500]])
        del h[:-24]
        self.dirty = True

    def add_fact(self, fact):
        fact = fact.strip().rstrip(".")
        facts = self.data.setdefault("facts", [])
        if fact and fact.lower() not in (f.lower() for f in facts):
            facts.append(fact)
            del facts[:-40]
            self.dirty = True

    def forget(self, what):
        w, n = what.lower(), 0
        for key in ("facts", "likes"):
            old = self.data.get(key, [])
            keep = [f for f in old if w not in f.lower()]
            n += len(old) - len(keep)
            self.data[key] = keep
        for key in ("taught", "qa"):
            d = self.data.get(key, {})
            for k in [k for k in d if w in k]:
                del d[k]
                n += 1
        if self.data.get("name") and w in self.data["name"].lower():
            self.data["name"] = None
            n += 1
        self.dirty = True
        return n

    def summary(self):
        d, parts = self.data, []
        if d.get("name"):
            parts.append(f"Your name is {d['name']}.")
        if d.get("likes"):
            parts.append("You like " + ", ".join(d["likes"][-5:]) + ".")
        if d.get("facts"):
            parts.append("You told me: " + "; ".join(d["facts"][-5:]) + ".")
        mins = d.get("minutes", {})
        if mins:
            top = max(mins, key=mins.get)
            if mins[top] > 20:
                parts.append(f"You spend lots of time {self.ACT_LABELS.get(top, top)} "
                             f"({mins[top] / 60:.1f} hours so far).")
        if self.count("pats"):
            parts.append(f"You've given me {self.count('pats')} head pats!")
        if not parts:
            parts.append("Not much yet! Tell me about yourself~ Try \"my name is ...\" or \"I like ...\".")
        parts.append(f"We're {self.LEVELS[self.level()]}.")
        return " ".join(parts)


# =========================================================================== weather
WEATHER_TEXT = {0: "clear skies", 1: "mostly clear skies", 2: "some clouds", 3: "cloudy skies", 45: "fog",
                48: "fog", 51: "light drizzle", 53: "drizzle", 55: "heavy drizzle", 56: "freezing drizzle",
                57: "freezing drizzle", 61: "light rain", 63: "rain", 65: "heavy rain", 66: "freezing rain",
                67: "freezing rain", 71: "light snow", 73: "snow", 75: "heavy snow", 77: "snow grains",
                80: "rain showers", 81: "rain showers", 82: "heavy rain showers", 85: "snow showers",
                86: "heavy snow showers", 95: "a thunderstorm", 96: "a thunderstorm with hail",
                99: "a thunderstorm with hail"}
RAIN_CODES = set(range(51, 68)) | {80, 81, 82, 95, 96, 99}
SNOW_CODES = set(range(71, 78)) | {85, 86}
HOT_AT, COLD_AT = 30, 16          # degrees C


def classify_weather(temp, code):
    if code in SNOW_CODES:
        return "snow"
    if code in RAIN_CODES:
        return "rain"
    if temp is None:
        return None
    if temp >= HOT_AT:
        return "hot"
    if temp <= COLD_AT:
        return "cold"
    return None


class WeatherProbe(threading.Thread):
    """Checks the live weather every 30 minutes (Open-Meteo, free, no key).
    Location: the city you set in the menu, otherwise a rough guess from your internet connection."""

    def __init__(self, cfg):
        super().__init__(daemon=True)
        self.cfg = cfg
        self.temp = self.code = self.city = self.kind = self.error = None
        self.refresh = threading.Event()

    @staticmethod
    def _get(url):
        req = urllib.request.Request(url, headers={"User-Agent": "KikoDesktopMascot/4.0"})
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.load(r)

    def fetch(self):
        city = (self.cfg.get("city") or "").strip()
        if city:
            g = self._get("https://geocoding-api.open-meteo.com/v1/search?count=1&name=" + urllib.parse.quote(city))
            if not g.get("results"):
                raise ValueError(f"couldn't find {city}")
            r = g["results"][0]
            lat, lon, name = r["latitude"], r["longitude"], r["name"]
        else:
            try:
                g = self._get("https://ipapi.co/json/")
                lat, lon, name = g["latitude"], g["longitude"], g.get("city")
            except Exception:
                g = self._get("http://ip-api.com/json/")
                lat, lon, name = g["lat"], g["lon"], g.get("city")
        w = self._get(f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}"
                      f"&current=temperature_2m,weather_code")
        cur = w["current"]
        self.temp, self.code, self.city = float(cur["temperature_2m"]), int(cur["weather_code"]), name
        self.kind = classify_weather(self.temp, self.code)

    def run(self):
        while True:
            try:
                self.fetch()
                self.error = None
            except Exception as ex:
                self.error = str(ex)
            self.refresh.wait(1800)
            self.refresh.clear()


# =========================================================================== brain: little offline skills
def _fact(v):
    if v < 0 or v > 170 or not float(v).is_integer():
        raise ValueError("bad factorial")
    return math.factorial(int(v))


_FUNCS = {"sqrt": math.sqrt, "sin": lambda v: math.sin(math.radians(v)), "cos": lambda v: math.cos(math.radians(v)),
          "tan": lambda v: math.tan(math.radians(v)), "log": math.log10, "ln": math.log, "abs": abs,
          "round": round, "factorial": _fact}
_CONSTS = {"pi": math.pi, "e": math.e}
MATH_WORDS = set(_FUNCS) | set(_CONSTS) | {"x"}


def safe_eval(expr, x=None):
    """Evaluate arithmetic only - no names, no attributes, no tricks."""
    def ev(n):
        if isinstance(n, ast.Expression):
            return ev(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)) and not isinstance(n.value, bool):
            return n.value
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.USub, ast.UAdd)):
            v = ev(n.operand)
            return -v if isinstance(n.op, ast.USub) else v
        if isinstance(n, ast.BinOp):
            a, b, op = ev(n.left), ev(n.right), n.op
            if isinstance(op, ast.Add):
                return a + b
            if isinstance(op, ast.Sub):
                return a - b
            if isinstance(op, ast.Mult):
                return a * b
            if isinstance(op, ast.Div):
                return a / b
            if isinstance(op, ast.FloorDiv):
                return a // b
            if isinstance(op, ast.Mod):
                return a % b
            if isinstance(op, ast.Pow):
                if abs(b) > 200 or abs(a) > 1e8:
                    raise ValueError("too big")
                return a ** b
        if isinstance(n, ast.Name):
            if n.id == "x" and x is not None:
                return x
            if n.id in _CONSTS:
                return _CONSTS[n.id]
        if (isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in _FUNCS
                and len(n.args) == 1 and not n.keywords):
            return _FUNCS[n.func.id](ev(n.args[0]))
        raise ValueError("not math")
    v = ev(ast.parse(expr, mode="eval"))
    if isinstance(v, complex):
        raise ValueError("complex")
    return v


def fmt_num(v):
    if isinstance(v, float):
        if v.is_integer() and abs(v) < 1e15:
            return str(int(v))
        return f"{v:.6g}"
    return str(v)


MATH_PREFIX = r"^(what is|what's|whats|calculate|calc|compute|solve|evaluate|find|how much is|work out)\s+"


def prep_math(text):
    s = norm(text)
    s = re.sub(MATH_PREFIX, "", s)
    s = s.replace("×", "*").replace("÷", "/").replace("^", "**").replace("√", "sqrt ")
    for a, b in ((r"square root of", "sqrt"), (r"multiplied by", "*"), (r"divided by", "/"),
                 (r"to the power of", "**"), (r"\btimes\b", "*"), (r"\bplus\b", "+"), (r"\bminus\b", "-"),
                 (r"\bover\b", "/"), (r"\bmod\b", "%"), (r"\bsquared\b", "**2"), (r"\bcubed\b", "**3"),
                 (r"(\d)\s*%\s*of\s*", r"\1/100*"), (r"(\d)\s*x\s*(\d)", r"\1*\2"), (r"(\d),(\d{3})", r"\1\2")):
        s = re.sub(a, b, s)
    s = re.sub(r"(sqrt|sin|cos|tan|log|ln|abs|factorial)\s*(\d+(?:\.\d+)?)", r"\1(\2)", s)
    s = re.sub(r"(\d)\s*([a-z(])", r"\1*\2", s)
    s = re.sub(r"\)\s*([\d(a-z])", r")*\1", s)
    for f in _FUNCS:                      # undo "sqrt)*(" damage from the rule above
        s = s.replace(f + "*(", f + "(")
    return s.strip()


def try_math(text):
    s = prep_math(text)
    if not re.search(r"\d", s) or not re.fullmatch(r"[0-9a-z+\-*/%().=\s]*", s):
        return None
    if any(w not in MATH_WORDS for w in re.findall(r"[a-z]+", s)):
        return None
    shown = re.sub(MATH_PREFIX, "", norm(text))
    if "=" in s:
        if s.count("=") != 1 or "x" not in re.findall(r"[a-z]+", s):
            return None
        lhs, rhs = s.split("=")

        def f(v):
            return safe_eval(f"({lhs})-({rhs})", v)

        f0, f1, f2, f3 = f(0), f(1), f(2), f(3)
        A = (f2 - 2 * f1 + f0) / 2
        B = f1 - f0 - A
        C = f0
        if abs(9 * A + 3 * B + C - f3) > 1e-6 * max(1, abs(f3)):
            return "That equation is too fancy for me... I can solve linear and quadratic ones!"
        if abs(A) < 1e-12:
            if abs(B) < 1e-12:
                return "Hmm, that one doesn't have a single answer for x!"
            return f"{shown}  →  x = {fmt_num(-C / B)}"
        disc = B * B - 4 * A * C
        if disc < 0:
            return "No real answers - the discriminant is negative!"
        r1, r2 = (-B + math.sqrt(disc)) / (2 * A), (-B - math.sqrt(disc)) / (2 * A)
        if abs(r1 - r2) < 1e-12:
            return f"{shown}  →  x = {fmt_num(r1)}"
        return f"{shown}  →  x = {fmt_num(r1)} or x = {fmt_num(r2)}"
    if not re.search(r"[+\-*/%]|sqrt|sin|cos|tan|log|ln|abs|round|factorial", s):
        return None
    if "x" in re.findall(r"[a-z]+", s):
        return None
    return f"{shown} = {fmt_num(safe_eval(s))}"


UNITS = {"km": ("len", 1000.0), "kilometer": ("len", 1000.0), "kilometre": ("len", 1000.0), "m": ("len", 1.0),
         "meter": ("len", 1.0), "metre": ("len", 1.0), "cm": ("len", .01), "centimeter": ("len", .01),
         "mm": ("len", .001), "mile": ("len", 1609.344), "mi": ("len", 1609.344), "ft": ("len", .3048),
         "foot": ("len", .3048), "feet": ("len", .3048), "inch": ("len", .0254), "in": ("len", .0254),
         "yard": ("len", .9144), "kg": ("mass", 1.0), "kilogram": ("mass", 1.0), "g": ("mass", .001),
         "gram": ("mass", .001), "lb": ("mass", .45359237), "lbs": ("mass", .45359237),
         "pound": ("mass", .45359237), "oz": ("mass", .028349523125), "ounce": ("mass", .028349523125),
         "l": ("vol", 1.0), "liter": ("vol", 1.0), "litre": ("vol", 1.0), "ml": ("vol", .001),
         "gallon": ("vol", 3.785411784), "c": ("temp", "c"), "celsius": ("temp", "c"), "f": ("temp", "f"),
         "fahrenheit": ("temp", "f"), "k": ("temp", "k"), "kelvin": ("temp", "k")}


def unit_key(u):
    u = u.lower().strip("°.")
    if u in UNITS:
        return u
    if u == "inches":
        return "inch"
    if u.endswith("s") and u[:-1] in UNITS:
        return u[:-1]
    return None


def try_units(t):
    m = re.search(r"(-?\d+(?:\.\d+)?)\s*°?\s*([a-z]+)\s+(?:to|in|into)\s+°?([a-z]+)", t)
    if not m:
        return None
    a, b = unit_key(m.group(2)), unit_key(m.group(3))
    if not a or not b or UNITS[a][0] != UNITS[b][0]:
        return None
    v = float(m.group(1))
    if UNITS[a][0] == "temp":
        c = v if UNITS[a][1] == "c" else (v - 32) * 5 / 9 if UNITS[a][1] == "f" else v - 273.15
        out = c if UNITS[b][1] == "c" else c * 9 / 5 + 32 if UNITS[b][1] == "f" else c + 273.15
    else:
        out = v * UNITS[a][1] / UNITS[b][1]
    return f"{fmt_num(v)} {m.group(2)} = {out:.4g} {m.group(3)}"


_TU = r"(seconds?|secs?|s|minutes?|mins?|m|hours?|hrs?|h)\b"


def try_timer(t):
    m = re.search(r"\b(?:remind me|timer|alarm)\b.*?\b(?:in|for|after)\s+(\d+(?:\.\d+)?)\s*" + _TU +
                  r"(?:\s+(?:to|that|about)\s+(.+))?", t)
    if m:
        n, u, task = m.group(1), m.group(2), m.group(3)
    else:
        m = re.search(r"remind me to (.+?) (?:in|after) (\d+(?:\.\d+)?)\s*" + _TU, t)
        if not m:
            return None
        task, n, u = m.group(1), m.group(2), m.group(3)
    return float(n) * {"s": 1, "m": 60, "h": 3600}[u[0]], task


JOKES = ["Why did the computer go to the doctor? It caught a virus!",
         "Why was the math book sad? It had too many problems.",
         "What do you call a sleeping dinosaur? A dino-snore!",
         "Why don't programmers like nature? Too many bugs!",
         "What did the ocean say to the beach? Nothing, it just waved~",
         "Why did the scarecrow win an award? He was outstanding in his field!",
         "Why can't a bicycle stand up by itself? It's two-tired!"]
HELP = ("I can: do math (\"12*7\", \"15% of 360\", \"solve 2x+3=11\"), convert units (\"10 km to miles\"), "
        "set reminders (\"remind me in 10 minutes to stretch\"), tell the time, date, weather and jokes. "
        "Teach me things: \"my name is ...\", \"remember that ...\", \"I like ...\", "
        "\"when I say X, say Y\". Turn on my AI brain in the right-click menu and I can answer almost anything!")
SMALLTALK = [
    (r"^(hi|hello|hey|yo|hii+|helo|namaste|good (morning|afternoon|evening))\b",
     ["Hi hi{name}! {(^o^)/}", "Hello{name}~ What's up?", "Hey{name}! I was waiting for you!"], "happy"),
    (r"\bhow are you\b|\bhow r u\b|how's it going|how are u", None, "cheerful"),
    (r"\b(who are you|what('s| is) your name|your name)\b",
     ["I'm Kiko, your desktop buddy! I live right here on your screen~"], "proud"),
    (r"\b(thank(s| you)|thx|ty)\b", ["You're welcome{name}! Hehe~", "Anytime!"], "love"),
    (r"\b(i love you|love you|i like you|you('re| are) (cute|adorable|the best|amazing|pretty|sweet))\b",
     ["E-eh?! W-well... I like you too!", "Hehe... you're making me blush!"], "shy"),
    (r"\b(bye|good ?night|see you|cya|gn)\b", ["Bye bye{name}! Come back soon~", "Good night! Sweet dreams~"],
     "cheerful"),
    (r"\b(joke|make me laugh|something funny)\b", JOKES, "laugh"),
    (r"^(help|commands)$|what can you do", [HELP], "think"),
    (r"\b(i'?m|i am|im|feeling) (so |really |very )?(sad|tired|stressed|bored|lonely|upset|down)\b",
     ["Aww... come here, I'm with you. Want to take a little break together?",
      "Hey, you're doing your best. Drink some water and stretch a little, okay?"], "sad"),
    (r"\b(i'?m|i am|im|feeling) (so |really |very )?(happy|excited|great|good|fine|awesome)\b",
     ["Yay! That makes me happy too!"], "excited"),
    (r"\bsing\b", ["La la la~ ♪"], "excited"),
]
HOW_ARE_YOU = {3: "I'm super happy whenever you're here{name}!", 2: "I'm great! Hanging out with you is fun~",
               1: "I'm good! Thanks for asking~", 0: "I'm okay! Still getting to know you~",
               -1: "Hmph... I'd be better if you stopped poking and throwing me."}
AI_EXPRS = ["happy", "love", "shy", "surprised", "pout", "think", "proud", "sad", "excited", "wink", "cheerful",
            "curious", "laugh", "smug", "angry", "dizzy"]


class Brain:
    def __init__(self, app):
        self.app = app
        self.mem = app.memory

    # ------------- answers she can give by herself
    def local(self, text):
        t, d, mem = norm(text), self.mem.data, self.mem
        name = d.get("name")
        nm = f", {name}" if name else ""
        taught, qa = d.setdefault("taught", {}), d.setdefault("qa", {})
        if t in taught:
            return taught[t], "happy"
        if t in qa:
            return qa[t], "proud"
        for store, ex in ((taught, "happy"), (qa, "proud")):
            close = difflib.get_close_matches(t, list(store), n=1, cutoff=0.86)
            if close:
                return store[close[0]], ex

        m = re.match(r"^(?:when|if) i say (.+?),? (?:then )?(?:you )?(?:should )?(?:say|reply|answer|respond)"
                     r"(?: with)? (.+)$", text.strip(), re.I)
        if m:
            k, v = norm(m.group(1).strip("\"' ")), m.group(2).strip().strip("\"'")
            taught[k] = v
            mem.dirty = True
            return f"Okay! When you say \"{k}\", I'll say \"{v}\"~ Try it!", "proud"
        m = re.match(r"^(?:my name is|call me|you can call me|i am called|i'm called) (.+)$", t)
        if m:
            new = m.group(1).strip().title()[:30]
            d["name"] = new
            mem.dirty = True
            return f"{new}! What a nice name~ I'll remember it!", "love"
        m = re.match(r"^(?:please )?remember(?: that)? (.+)$", t)
        if m:
            mem.add_fact(m.group(1))
            return "Okay! I'll remember that~", "proud"
        m = re.match(r"^i (?:really )?(?:like|love|enjoy) (.+)$", t)
        if m and len(m.group(1)) < 60 and "you" not in m.group(1).split():
            like = m.group(1)
            likes = d.setdefault("likes", [])
            if like not in likes:
                likes.append(like)
                del likes[:-30]
                mem.dirty = True
            return f"Ooh, you like {like}? Me too! I'll remember that~", "excited"
        m = re.match(r"^forget (?:about )?(.+)$", t)
        if m:
            if m.group(1) in ("everything", "all", "it all", "me"):
                return "If you really want me to forget everything, use \"Forget everything\" in my menu... *sniff*", "sad"
            return ("Okay... it's gone from my memory." if mem.forget(m.group(1))
                    else "Hmm, I don't remember anything about that."), "think"
        if re.search(r"\b(what'?s|what is|do you know|tell me) my name\b|^who am i$", t):
            return ((f"You're {name}, of course!" if name else "You haven't told me yet! Say \"my name is ...\""),
                    "love" if name else "pout")
        if re.search(r"what do you (know|remember) about me|what do you remember|tell me about me", t):
            return mem.summary(), "think"
        if re.search(r"what do i (like|love)", t):
            likes = d.get("likes", [])
            return ("You like " + ", ".join(likes[-6:]) + "!" if likes else "You haven't told me yet!"), "think"

        m = re.search(r"\b(mute|silence|turn off|disable|stop|enable|turn on|unmute)\b.*\b(sound|sounds|sfx|sound effects?)\b", t)
        m2 = re.search(r"\b(?:sound|sounds|sfx|sound effects?)\s+(on|off)\b", t)
        if m or m2:
            on = (m2.group(1) == "on") if m2 else m.group(1) in ("enable", "turn on", "unmute")
            self.app.sfx_var.set(on)
            self.app.save()
            return ("Sound effects on! Get ready for some noise~" if on else "Okay, sound effects off."), "cheerful"
        mv = re.search(r"\b(man|manly|male|boy|deep|guy)\b.*\bvoice\b|\bvoice\b.*\b(man|manly|male|boy|deep|guy)\b", t)
        fv = re.search(r"\b(girl|girly|female|woman|cute)\b.*\bvoice\b|\bvoice\b.*\b(girl|girly|female|woman|cute)\b", t)
        if mv or fv:
            self.app.vg_var.set("female" if fv and not mv else ("deep" if re.search(r"deep|manly", t) else "male"))
            self.app.set_voice_gender()
            return "Done!", "proud"
        if re.search(r"\b(play|start|begin|open)\b.*\b(story|game|adventure)\b|\btell me a story\b|\bstory ?mode\b|"
                     r"\blet'?s play\b|\bplay with me\b", t):
            self.app.root.after(300, self.app.open_story)
            return "Story time! Pick what kind of adventure we'll have~", "excited"
        cmd = self.app.choreo.try_command(t, text)
        if cmd:
            return cmd
        for pat, act in ((r"\b(katana|sword|slash|samurai|ninja)\b", "katana"),
                         (r"\bcart ?wheel", "cartwheel"), (r"flip|somersault", "flip"),
                         (r"^(run|sprint)\b|\brun around\b|\bgo for a run\b", "run"), (r"\bjump\b", "jump"),
                         (r"\bswim", "swim"), (r"\bpush[- ]?ups?\b|\bwork ?out\b|\bexercise\b", "pushup"),
                         (r"\bstretch", "stretch"),
                         (r"\b(dance|dancing|show me your moves)\b", "dance"), (r"\bcrawl\b", "crawl"),
                         (r"\b(lie down|take a nap|nap|go to sleep|sleep now)\b", "nap"),
                         (r"\b(play with your hair|twirl)\b", "twirl"),
                         (r"\b(dry your hair|hair ?dryer|blow ?dry|blower)\b", "dryer"),
                         (r"^(sit|sit down)$", "sit"), (r"^(stand|stand up|get up)$", "stand"),
                         (r"\b(change (your )?clothes|new outfit|random outfit|dress up|change outfit)\b", "outfit"),
                         (r"\b(wardrobe|vault|closet)\b", "vault")):
            if re.search(pat, t):
                line, expr = self.app.do_action(act, talk=False)
                return line or "Okay!", expr
        tm = try_timer(t)
        if tm:
            sec, task = tm
            self.app.schedule_reminder(sec, task)
            human = (f"{fmt_num(sec / 3600)} hour(s)" if sec >= 3600 else f"{fmt_num(sec / 60)} minute(s)"
                     if sec >= 60 else f"{fmt_num(sec)} seconds")
            return f"Okay! I'll remind you in {human}" + (f" to {task}" if task else "") + "~", "proud"
        if re.search(r"\b(what time|time is it|current time|the time)\b", t):
            return datetime.datetime.now().strftime("It's %I:%M %p right now~").replace(" 0", " "), "cheerful"
        if re.search(r"\b(what('?s| is) the date|today'?s date|what day is it|which day|what is today)\b", t):
            return datetime.date.today().strftime("Today is %A, %d %B %Y!"), "cheerful"
        if re.search(r"\b(weather|temperature|how hot|how cold|is it raining|outside)\b", t):
            return self.weather_text(), "curious"
        try:
            u = try_units(t)
            if u:
                return u, "smug"
            r = try_math(text)
            if r:
                return random.choice(["", "Easy! ", "Hmm... got it! "]) + r, "proud"
        except ZeroDivisionError:
            return "Dividing by zero?! Even I can't do that!", "dizzy"
        except Exception:
            pass
        for pat, replies, expr in SMALLTALK:
            if re.search(pat, t):
                if replies is None:
                    return HOW_ARE_YOU[mem.level()].replace("{name}", nm), "cheerful" if mem.level() >= 0 else "pout"
                if expr == "shy":
                    mem.bump("compliments", 2)
                return random.choice(replies).replace("{name}", nm), expr
        return None

    def weather_text(self):
        w = self.app.weatherp
        if w.temp is None:
            return ("I couldn't check the weather yet... is the internet on? "
                    "You can set your city from my right-click menu!")
        where = f" in {w.city}" if w.city else ""
        extra = {"hot": " Stay hydrated!", "cold": " Wear something warm!", "rain": " Take an umbrella!",
                 "snow": " Snowball fight?!"}.get(w.kind, "")
        return f"Right now it's {round(w.temp)}°C with {WEATHER_TEXT.get(w.code, 'some weather')}{where}!{extra}"

    # ------------- optional AI brain
    def ai_ready(self):
        cfg = self.app.cfg
        if cfg.get("brain") == "claude":
            return bool(cfg.get("api_key") or os.environ.get("ANTHROPIC_API_KEY"))
        return cfg.get("brain") == "ollama"

    def system_prompt(self):
        d, mem, app = self.mem.data, self.mem, self.app
        lines = [
            "You are Kiko, a cheerful, kind, slightly playful anime-style girl who lives on the user's computer "
            "desktop as their companion mascot.",
            "Talk casually and warmly, like a good friend. Keep normal chat replies short: 1-3 sentences, "
            "under 60 words.",
            "When the user asks a real question or a problem (math, science, coding, homework, facts, advice), "
            "answer correctly and clearly; you may use up to about 8 short lines of plain text for a solution. "
            "No markdown tables or headings.",
            "If you're not sure about something, say so honestly instead of guessing. Keep everything friendly "
            "and appropriate.",
            "Begin every reply with exactly one emotion tag from: " + ", ".join(f"[{k}]" for k in AI_EXPRS) + ".",
            "If the user tells you a lasting fact about themselves (name, school, hobbies, preferences, goals), "
            "add [remember: <short fact>] at the very end of your reply.",
            f"Current local time: {datetime.datetime.now():%A %d %B %Y, %I:%M %p}.",
        ]
        w = app.weatherp
        if w.temp is not None:
            lines.append(f"Weather where the user is: {round(w.temp)} C, {WEATHER_TEXT.get(w.code, '')}"
                         + (f" in {w.city}" if w.city else "") + ".")
        if app.ch.activity:
            lines.append(f"The user is currently {Memory.ACT_LABELS.get(app.ch.activity, app.ch.activity)}.")
        about = []
        if d.get("name"):
            about.append(f"Their name is {d['name']}.")
        if d.get("likes"):
            about.append("They like " + ", ".join(d["likes"][-8:]) + ".")
        if d.get("facts"):
            about.append("Facts: " + "; ".join(d["facts"][-15:]) + ".")
        if about:
            lines.append("What you remember about the user: " + " ".join(about))
        if isinstance(app.ch, Character3D):
            lines.append(MOVE_PROMPT)
        lines.append(f"Your relationship: you are {Memory.LEVELS[mem.level()]}. They have given you "
                     f"{mem.count('pats')} head pats and thrown you around {mem.count('throws')} times.")
        return "\n".join(lines)

    def ask_ai(self, text):
        cfg = self.app.cfg
        msgs = []
        for role, content in self.mem.data.get("history", [])[-12:] + [["user", text]]:
            if msgs and msgs[-1]["role"] == role:
                msgs[-1]["content"] += "\n" + content
            else:
                msgs.append({"role": role, "content": content})
        while msgs and msgs[0]["role"] != "user":
            msgs.pop(0)
        system = self.system_prompt()
        try:
            if cfg.get("brain") == "claude":
                key = cfg.get("api_key") or os.environ.get("ANTHROPIC_API_KEY", "")
                body = {"model": cfg.get("claude_model") or "claude-haiku-5-5", "max_tokens": 1024,
                        "system": system, "messages": msgs}
                req = urllib.request.Request("https://api.anthropic.com/v1/messages",
                                             data=json.dumps(body).encode(),
                                             headers={"x-api-key": key, "anthropic-version": "2023-06-01",
                                                      "content-type": "application/json"})
                with urllib.request.urlopen(req, timeout=60) as r:
                    data = json.load(r)
                out = "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")
            else:
                body = {"model": cfg.get("ollama_model") or "llama3.2", "stream": False,
                        "messages": [{"role": "system", "content": system}] + msgs}
                req = urllib.request.Request("http://localhost:11434/api/chat", data=json.dumps(body).encode(),
                                             headers={"content-type": "application/json"})
                with urllib.request.urlopen(req, timeout=120) as r:
                    out = json.load(r)["message"]["content"]
        except urllib.error.HTTPError as ex:
            detail = ""
            try:
                detail = json.load(ex).get("error", {}).get("message", "")
            except Exception:
                pass
            if ex.code == 401:
                return "My AI brain says the API key is wrong... can you check it in my menu?", "sad", []
            return f"My AI brain had a problem ({ex.code}{': ' + detail[:80] if detail else ''})...", "sad", []
        except Exception as ex:
            if cfg.get("brain") == "ollama":
                return ("I can't reach Ollama... is it installed and running? (ollama.com, then "
                        f"\"ollama pull {cfg.get('ollama_model') or 'llama3.2'}\")"), "sad", []
            return f"I can't reach my AI brain right now... is the internet on? ({str(ex)[:60]})", "sad", []
        return self.parse_ai(out)

    def raw_llm(self, system, msgs, max_tokens=900, json_mode=False):
        """plain request to the AI brain (used by story mode); raises on any problem"""
        cfg = self.app.cfg
        b = cfg.get("brain")
        if b == "claude":
            key = cfg.get("api_key") or os.environ.get("ANTHROPIC_API_KEY", "")
            body = {"model": cfg.get("claude_model") or "claude-haiku-5-5", "max_tokens": max_tokens,
                    "system": system, "messages": msgs}
            req = urllib.request.Request("https://api.anthropic.com/v1/messages", data=json.dumps(body).encode(),
                                         headers={"x-api-key": key, "anthropic-version": "2023-06-01",
                                                  "content-type": "application/json"})
            with urllib.request.urlopen(req, timeout=60) as r:
                data = json.load(r)
            return "".join(x.get("text", "") for x in data.get("content", []) if x.get("type") == "text")
        if b == "ollama":
            body = {"model": cfg.get("ollama_model") or "llama3.2", "stream": False,
                    "messages": [{"role": "system", "content": system}] + msgs}
            if json_mode:
                body["format"] = "json"
            req = urllib.request.Request("http://localhost:11434/api/chat", data=json.dumps(body).encode(),
                                         headers={"content-type": "application/json"})
            with urllib.request.urlopen(req, timeout=180) as r:
                return json.load(r)["message"]["content"]
        raise RuntimeError("AI brain is off")

    @staticmethod
    def parse_ai(out):
        expr = "cheerful"
        m = re.match(r"\s*\[(\w+)\]\s*", out)
        if m:
            if m.group(1).lower() in EXPR:
                expr = m.group(1).lower()
            out = out[m.end():]
        facts = []
        mv = re.search(r"\[move:\s*(\{.*\})\s*\]", out, re.S | re.I)
        if mv:
            try:
                facts.append(json.loads(mv.group(1)))
            except Exception:
                pass
            out = out[:mv.start()] + out[mv.end():]
        facts += re.findall(r"\[remember:\s*(.+?)\]", out, re.I)
        out = re.sub(r"\s*\[remember:.*?\]", "", out, flags=re.I)
        out = re.sub(r"\s*\[(%s)\]\s*" % "|".join(AI_EXPRS), " ", out).strip()
        out = out.replace("**", "").replace("{", "(").replace("}", ")")
        return out or "...", expr, facts


# =========================================================================== chat window
class ChatWindow:
    def __init__(self, app):
        self.app = app
        w = self.w = tk.Toplevel(app.root)
        w.title(f"Talk to {NAME}")
        w.attributes("-topmost", True)
        w.configure(bg="#fff0f6")
        w.protocol("WM_DELETE_WINDOW", self.hide)
        self.text = tk.Text(w, width=44, height=15, wrap="word", bg="#fffafc", fg=INK, relief="flat",
                            font=(FONT, 10), padx=8, pady=6, state="disabled")
        sb = tk.Scrollbar(w, command=self.text.yview)
        self.text.configure(yscrollcommand=sb.set)
        self.text.tag_config("you", foreground="#4f66b0", font=(FONT, 10, "bold"))
        self.text.tag_config("kiko", foreground="#c2477a", font=(FONT, 10, "bold"))
        self.text.tag_config("sys", foreground="#9a8a96", font=(FONT, 9, "italic"))
        self.entry = tk.Entry(w, font=(FONT, 11), relief="flat", bg="white", fg=INK)
        self.entry.bind("<Return>", self.send)
        self.entry.bind("<Escape>", lambda e: self.hide())
        btn = tk.Button(w, text="Send", command=self.send, bg="#ff8fb1", fg="white", relief="flat",
                        activebackground="#ff6f9c", font=(FONT, 10, "bold"))
        hint = tk.Label(w, text="Try: let's play a story • lightning dash cut • heart punch • big blast • run left, jump twice, then spin • "
                                "do a karate kick • 12*7 • remind me in 5 minutes to stretch", bg="#fff0f6", fg="#9a8a96",
                        font=(FONT, 8), wraplength=360, justify="left")
        self.text.grid(row=0, column=0, sticky="nsew", padx=(8, 0), pady=(8, 4))
        sb.grid(row=0, column=1, sticky="ns", pady=(8, 4), padx=(0, 8))
        self.entry.grid(row=1, column=0, sticky="ew", padx=(8, 4), pady=4, ipady=4)
        btn.grid(row=1, column=1, sticky="ew", padx=(0, 8), pady=4)
        hint.grid(row=2, column=0, columnspan=2, sticky="w", padx=8, pady=(0, 8))
        w.grid_columnconfigure(0, weight=1)
        w.grid_rowconfigure(0, weight=1)
        for role, msg in app.memory.data.get("history", [])[-8:]:
            self.add("You" if role == "user" else NAME, msg)
        if app.memory.data.get("history"):
            self.add(None, "(earlier chats above)")
        self.w.withdraw()

    def show(self):
        app = self.app
        S = app.ch.S
        sw, sh = app.root.winfo_screenwidth(), app.root.winfo_screenheight()
        x = app.x - 470 if app.x > 520 else app.x + 170 * S
        y = app.y - 420
        self.w.geometry(f"+{int(clamp(x, 0, sw - 420))}+{int(clamp(y, 0, sh - 420))}")
        self.w.deiconify()
        self.w.lift()
        self.entry.focus_force()

    def hide(self):
        self.w.withdraw()

    def add(self, who, msg):
        t = self.text
        t.configure(state="normal")
        if who is None:
            t.insert("end", msg + "\n", "sys")
        else:
            t.insert("end", f"{who}: ", "you" if who == "You" else "kiko")
            t.insert("end", msg + "\n")
        t.configure(state="disabled")
        t.see("end")

    def send(self, e=None):
        msg = self.entry.get().strip()
        if not msg:
            return
        self.entry.delete(0, "end")
        self.add("You", msg)
        self.app.on_user_message(msg)


# =========================================================================== the app
DEFAULTS = dict(body="2d", vrm="", gfx="auto", outfit=None, dress_weather=True, slots={}, scale=0.6, voice=True, talkative=True, wander=True, climb=True,
                x=None, city="", weather_mode="auto", brain="offline", api_key="",
                claude_model="claude-haiku-5-5", ollama_model="llama3.2", sfx=True, sfx_vol=0.7)


def set_gpu_preference():
    """Windows: tell it to run this Python on the high-performance GPU (the NVIDIA/AMD card, not the Intel chip)."""
    import winreg
    key = winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\DirectX\UserGpuPreferences")
    done = []
    exes = {sys.executable, sys.executable.replace("python.exe", "pythonw.exe"), getattr(sys, "_base_executable", "")}
    for exe in exes:
        if exe and os.path.isfile(exe):
            winreg.SetValueEx(key, exe, 0, winreg.REG_SZ, "GpuPreference=2;")
            done.append(exe)
    return done


def load_settings():
    d = dict(DEFAULTS)
    try:
        with open(SETTINGS_PATH, encoding="utf-8") as f:
            d.update(json.load(f))
    except Exception:
        pass
    return d


class Surface3D:
    """Stands in for the drawing surface when her body is a 3D model (the picture comes from kiko3d)."""

    def __init__(self):
        self.w = self.h = 8
        self.img = self.body = None

    def resize(self, w, h):
        self.w, self.h = max(8, int(w)), max(8, int(h))

    def clear(self):
        pass

    def polygon(self, *a, **k):
        pass
    line = text = soft = under = over = polygon

    def finish(self, blur=0):
        if self.img is None or self.img.size != (self.w, self.h):
            return Image.new("RGBA", (self.w, self.h), (0, 0, 0, 0))
        return self.img

    def hit(self, x, y):
        return self.body.hit(self.img, x, y) if self.body is not None and self.img is not None else None


class Character3D(Character):
    """Same brain, feelings and timing as the drawn Kiko, but shown as a 3D model."""

    def __init__(self, surface, voice, rend, model=None):
        Character.__init__(self, surface, voice)
        self.rend, self.is_doll, self.cols3 = rend, model is None, None
        self.body = kiko3d.Body(rend, model) if model is not None else None
        self.st3 = kiko3d.State()
        self.ew = {}
        self.vrm_path, self.bodies, self.base_body = None, {}, self.body
        self.fxsurf = PILSurface() if HAVE_PIL else None
        self.fxl = kiko3d.FXLayer()

    def base_rot(self):
        return 0.0

    def ground_off(self):
        return FOOT

    def view_key(self):
        c = self.custom if self.mode == "custom" and self.custom else {}
        if (self.mode in kiko3d.FLAT or (self.mode == "fall" and self.air == "flip") or self.fx_cmds
                or abs(c.get("roll", 0)) > 15 or abs(c.get("pitch", 0)) > 15
                or self.fxl.parts or (self.body is not None and not self.body.anim.settled)):
            return "3dbig"
        return "3d"

    def doll_colors(self):
        L = self.look()
        g = lambda k, d: (L.get(k) or {}).get("col") or d
        return dict(hair=L["hair"], eye=L["iris"], top=g("top", "#f6f1e6"), bottom=g("bottom", "#3f4f7a"),
                    socks=g("legs", "#ffe3d3") if (L.get("legs") or {}).get("id") not in (None, "bare", "none")
                    else "#ffe3d3", shoes=g("shoes", "#7a4a2e"),
                    accent=(L.get("top") or {}).get("col2") or g("head", "#e0475c"))

    def faces(self, now):
        name = self.current_expr(now)
        talking = now < self.talk_until
        if self.body.model.vroid_face:                        # VRoid model: build the face from its parts
            want = dict(FACE_VROID.get(name, {}))
            shut = any(want.get(k, 0) > .8 for k in EYES_SHUT)
            if name == "idle" and self.st["blush"] > .5:
                want["Fcl_MTH_Fun"] = .6
            if talking:                                       # lips move with her voice
                for k in list(want):
                    if k.startswith("Fcl_MTH_") and k not in ("Fcl_MTH_A",):
                        want[k] *= .45
                want["Fcl_MTH_A"] = max(want.get("Fcl_MTH_A", 0), .15 + .55 * abs(math.sin(now * 11)))
        else:
            want = {}
            f = FACE3D.get(name)
            if f:
                want[f] = 1.0
            shut = want.get("happy", 0) > 0.5 and EXPR.get(name, {}).get("eyes") in ("happy", "squeeze", "closed")
            if not shut and "happy" in want:
                want["happy"] = 0.6                           # smiling with her eyes open
            if talking:
                want["aa"] = (.15 + .6 * abs(math.sin(now * 11))) * (0.5 if "happy" in want else 1)
        if not shut:
            blink = clamp(1.0 - self.st["eo"], 0, 1)
            if blink > .5 or self.asleep:
                want["blink"] = 1.0 if self.asleep else blink
        k = min(1.0, self.dt * 16)
        for n in set(want) | set(self.ew):
            self.ew[n] = self.ew.get(n, 0.0) + (want.get(n, 0.0) - self.ew.get(n, 0.0)) * k
        return self.ew

    def weather_body(self):
        """Outfits for the weather: put mymodel_hot.vrm / _cold.vrm / _rain.vrm next to mymodel.vrm."""
        if not self.vrm_path or not self.dress_weather:
            return self.base_body
        key = {"hot": "hot", "cold": "cold", "snow": "cold", "rain": "rain"}.get(self.weather)
        if not key:
            return self.base_body
        if key not in self.bodies:
            self.bodies[key] = None
            stem = os.path.splitext(self.vrm_path)[0]
            for cand in (stem + "_" + key + ".vrm", stem + "-" + key + ".vrm"):
                if os.path.exists(cand):
                    try:
                        self.bodies[key] = kiko3d.Body(self.rend, kiko3d.load(cand))
                    except Exception:
                        pass
                    break
        return self.bodies[key] or self.base_body

    def draw(self, now):
        if not self.is_doll:
            nb = self.weather_body()
            if nb is not self.body:
                self.body = nb
        if self.is_doll:
            cols = self.doll_colors()
            if cols != self.cols3:                            # the built-in doll wears the wardrobe's colours
                self.cols3 = cols
                self.body = kiko3d.Body(self.rend, kiko3d.doll(cols))
        S, surf, body = self.S, self.surf, self.body
        ox, oy = VIEWS[self.view_key()][2:]
        self.ox, self.oy = ox, oy
        st = self.st3
        st.mode, st.now, st.dt = self.mode, now, self.dt
        st.walk_dir, st.walk_phase, st.crawl_phase = self.walk_dir, self.walk_phase, self.crawl_phase
        st.at, st.beat, st.air, st.spin = now - self.act_t0, (now - self.dance_t0) * 2.2, self.air, self.rot
        st.pose_L, st.pose_R = self.pose_R, self.pose_L       # the drawing's "L" is the left of the screen
        st.lean, st.tilt, st.gaze = self.st["lean"] * .5, self.st["tilt"], (self.st["gx"], self.st["gy"])
        st.wvx, st.wvy, st.asleep, st.typing = self.wvx, self.wvy, self.asleep, self.typing
        st.dip, st.slashing = clamp((104 - self.pg) / 38.0, 0, 1), self.slashing
        st.custom = self.custom
        st.expr = self.faces(now)
        if body.umbrella:
            body.umbrella_col[:3] = [int(self.look()["brolly"][i:i + 2], 16) / 255.0 for i in (1, 3, 5)]
        scale = S * 660.0 / body.model.height
        img = body.draw(st, surf.w, surf.h, scale, ((160 + ox) * S, (HIP_Y + oy + FOOT) * S),
                        shadow=self.mode not in ("fall", "held"))
        surf.body = body
        try:
            if self.fx_cmds or self.fxl.parts:
                t_fx = time.perf_counter()
                img = self.fxl.apply(img, self.dt, self.fx_cmds)
                took = time.perf_counter() - t_fx
                self.fx_ms = getattr(self, "fx_ms", 0.0) * .9 + took * 100.0      # smoothed, in ms
                self.fxl.lite = self.fx_ms > 22 or self.fxl.lite
        except Exception:
            self.fx_cmds = []
            self.fxl.parts = []
        hd, top = body.screen.get("head"), body.screen.get("headtop")
        if hd and top:
            self.head_c = ((hd[0] + top[0]) / 2 / S - ox, (hd[1] + top[1]) / 2 / S - oy)
            try:
                img = self.effects(img, now, hd, top)
            except Exception:
                pass
        surf.img = img

    def effects(self, img, now, hd, top):
        """Hearts, sweat drops, zzz, tears, blush, rain, petals... drawn over the 3D picture like in 2D."""
        e = EXPR[self.current_expr(now)]
        fx = list(e["fx"])
        if self.mode == "dance":
            fx.append("notes")
        if now < self.sparkle_until and "sparkle" not in fx:
            fx.append("sparkle")
        if self.weather == "hot" and now % 7 < 2.2 and "sweat" not in fx and not self.asleep:
            fx.append("sweat")
        facing = abs(self.body.anim.yaw) < 32 and self.mode not in kiko3d.FLAT and self.mode != "fall"
        blush = self.st["blush"] if facing else 0.0
        weather = self.weather in ("rain", "snow")
        petals = now < self.petals_until
        o = self.fxsurf
        if o is None or not (fx or weather or petals or blush > .3):
            return img
        if (o.w, o.h) != img.size:
            o.resize(*img.size)
        o.clear()
        keep = (self.surf, self.g, self.rot, self.rc, self.rs, self.xf, self.tag)
        self.surf, self.g, self.rot, self.rc, self.rs, self.xf, self.tag = o, (1.0, 1.0, 0.0, 0.0), 0.0, 1.0, 0.0, [], "fx"
        try:
            S = self.S
            if petals:
                self.draw_petals(now)
            if weather:
                self.draw_precip(now)
            # "head space" of the drawn Kiko (eyes at y = 150, 27 units either side of x = 160) -> her 3D head
            ex, ey = hd[0] + (top[0] - hd[0]) * .26, hd[1] + (top[1] - hd[1]) * .26
            k = math.hypot(top[0] - hd[0], top[1] - hd[1]) / 0.95 / 205.0 / S
            self.xf = [(160, 150, k, 0.0, ex / S - self.ox - 160, ey / S - self.oy - 150)]
            if blush > .3:
                b = clamp((blush - .3) / .7, 0, 1)
                for cx in (122, 198):
                    for rr, a in ((19, 26), (14, 34), (9, 40)):
                        o.over(self._flat(ellipse_pts(cx, 177, rr, rr * .5)), "#ff6f93", int(a * (.4 + b)), "fx")
                    if blush > .6:
                        for i in (-6, 0, 6):
                            self.line([(cx + i + 2, 172), (cx + i - 2, 182)], "#ff7f9f", 1.6)
            self.xf = [(160, 150, k * 1.25, 0.0, ex / S - self.ox - 160, ey / S - self.oy - 150)]
            if not facing:
                fx = [f for f in fx if f != "tears"]
            self.draw_fx(fx, now)
            if self.weather in ("cold", "snow") and now % 3.4 < 1.4 and now >= self.talk_until and facing:
                ph = (now % 3.4) / 1.4
                r = 5 + ph * 12
                self.ell(186 + ph * 34, 196 - ph * 12, r, r * .7, "#f2f6fb", "#c3cfdf", 1.2)
        finally:
            self.surf, self.g, self.rot, self.rc, self.rs, self.xf, self.tag = keep
        return Image.alpha_composite(img, o.finish(1.5))


# =========================================================================== sound effects
# Every special move has a pre-mixed sound that starts with the move, so the timing always lines up.
# Put your own  sounds/<move>.wav  next to this script to replace one (names: lightning_cut, heart_cut,
# heart_punch, blast, blast_big, aura, slam, kick, punch, jump, flip, katana).
try:
    import numpy as _np
except Exception:
    _np = None
SFX_RATE = 22050
SFX_NAMES = ("lightning_cut", "heart_cut", "heart_punch", "blast", "blast_big", "aura", "slam", "kick", "punch",
             "jump", "flip", "katana", "choice", "win", "lose", "hit")


class _Synth:
    def __init__(self):
        self.rng = _np.random.default_rng(7)

    def t(self, d):
        return _np.arange(int(SFX_RATE * d)) / SFX_RATE

    def lp(self, x, k):
        k = max(1, int(k))
        return _np.convolve(x, _np.ones(k) / k, mode="same")

    def noise(self, d):
        return self.rng.standard_normal(int(SFX_RATE * d))

    def sweep(self, d, f0, f1):
        t = self.t(d)
        f = f0 * (f1 / f0) ** (t / max(d, 1e-6))
        return _np.sin(2 * _np.pi * _np.cumsum(f) / SFX_RATE)

    def bell(self, d, p=2):
        t = self.t(d)
        return _np.sin(_np.pi * t / max(d, 1e-6)) ** p

    def whoosh(self, d, f0=500, f1=2500):
        n = self.noise(d)
        band = self.lp(n, 6) - self.lp(n, 70)
        return (band * 2.5 + self.sweep(d, f0, f1) * .15) * self.bell(d, 2)

    def zap(self, d=.3):
        t = self.t(d)
        n = self.noise(d)
        hp = n - self.lp(n, 6)
        clicks = _np.zeros_like(t)
        clicks[self.rng.integers(0, len(t), int(len(t) / 300))] = self.rng.uniform(-3, 3, int(len(t) / 300))
        return (hp * .6 + clicks + self.sweep(d, 2400, 260) * .4) * _np.exp(-t * 11)

    def crackle(self, d, dens=1.0, ramp=False):
        t = self.t(d)
        x = _np.zeros_like(t)
        n = int(len(t) / 450 * dens)
        if n > 0:
            idx = self.rng.integers(0, len(t), n)
            x[idx] = self.rng.uniform(-1, 1, n)
        x = x - self.lp(x, 4)
        return x * 4 * ((t / max(d, 1e-6)) if ramp else 1.0)

    def thump(self, d=.4, f=110):
        t = self.t(d)
        n = self.noise(d)
        return (_np.sin(2 * _np.pi * _np.cumsum(f * _np.exp(-t * 7) + 32) / SFX_RATE) * _np.exp(-t * 8)
                + self.lp(n, 30) * 1.2 * _np.exp(-t * 30))

    def boom(self, d=1.2, f=70):
        t = self.t(d)
        n = self.noise(d)
        return self.thump(d, f) * 1.1 + self.lp(n, 60) * 2.2 * _np.exp(-t * 3.2)

    def charge(self, d, f0, f1, trem=14):
        t = self.t(d)
        ramp = (t / max(d, 1e-6)) ** 1.3
        s = self.sweep(d, f0, f1) + .4 * self.sweep(d, f0 * 2, f1 * 2)
        return s * (.25 + .75 * ramp) * (1 + .45 * _np.sin(2 * _np.pi * trem * t)) * .5

    def hum(self, d, f=95):
        t = self.t(d)
        ph = 2 * _np.pi * f * t
        saw = sum(_np.sin(k * ph) / k for k in range(1, 7)) * .5
        wob = 1 + .25 * _np.sin(2 * _np.pi * 9 * t)
        env = _np.minimum(1, t / .05) * _np.minimum(1, (d - t) / .2)
        return (saw + self.lp(self.noise(d), 12) * 1.5) * wob * env

    def ping(self, f, d=.4):
        t = self.t(d)
        return (_np.sin(2 * _np.pi * f * t) + .3 * _np.sin(4 * _np.pi * f * t)) * _np.exp(-t * 7) * .6

    def ring(self, d=.9):
        t = self.t(d)
        return sum(_np.sin(2 * _np.pi * f * t) * a for f, a in ((2300, 1), (3350, .6), (4700, .4))) * _np.exp(-t * 5) * .5


class SFX:
    def __init__(self, app):
        self.app = app
        self.dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sounds")
        self.cache = os.path.join(os.path.expanduser("~"), ".kiko_sfx")
        self.ok = _np is not None
        self.busy_gen = False
        if self.ok:
            try:
                os.makedirs(self.cache, exist_ok=True)
                threading.Thread(target=self.warm, daemon=True).start()
            except Exception:
                self.ok = False

    def on(self):
        return self.ok and bool(self.app.cfg.get("sfx", True))

    def vol(self):
        return clamp(float(self.app.cfg.get("sfx_vol", .7)), 0.05, 1.0)

    def warm(self):
        for n in SFX_NAMES:
            try:
                self.path(n)
            except Exception:
                pass

    # -- the sounds, mixed against each move's timeline
    def build(self, name):
        S = _Synth()
        notes = [523, 659, 784, 1047, 1319]
        tot = dict(lightning_cut=2.6, heart_cut=2.6, heart_punch=2.4, blast=4.2, blast_big=5.0, aura=3.4, slam=2.6,
                   kick=1.1, punch=1.0, jump=.35, flip=.8, katana=3.8, choice=.3, win=1.6, lose=1.2, hit=.5)[name]
        buf = _np.zeros(int(SFX_RATE * (tot + .3)))

        def add(t0, sig, g=1.0):
            i = int(t0 * SFX_RATE)
            sig = sig[:max(0, len(buf) - i)]
            buf[i:i + len(sig)] += sig * g
        if name in ("lightning_cut", "heart_cut"):
            heart = name == "heart_cut"
            add(0, S.charge(.75, 180, 900), .5)
            if heart:
                for k, f in enumerate(notes):
                    add(.12 * k, S.ping(f), .55)
            else:
                add(0, S.crackle(.75, 1.2, True), .5)
            add(.75, S.whoosh(.2, 700, 3200), .9)
            if not heart:
                add(.75, S.zap(.3), .9)
            add(.93, S.whoosh(.28, 1500, 400), .9)
            add(.93, S.thump(.4, 100), .8 if not heart else .55)
            if heart:
                for k, f in enumerate(notes[::-1] + notes):
                    add(.95 + .05 * k, S.ping(f * 1.5, .5), .45)
                for k in range(7):
                    add(1.45 + .13 * k, S.ping(900 - k * 70, .3), .3)
            else:
                add(.93, S.zap(.55), 1.1)
                add(1.43, S.crackle(.9, .8), .35)
        elif name == "heart_punch":
            add(0, S.charge(.75, 220, 880), .45)
            for k, f in enumerate(notes):
                add(.14 * k, S.ping(f), .5)
            add(.75, S.whoosh(.15, 900, 3500), .9)
            add(.88, S.boom(1.0, 85), .95)
            for k, f in enumerate(notes + notes[::-1]):
                add(.9 + .05 * k, S.ping(f * 1.5, .6), .5)
            for k in range(8):
                add(1.4 + .1 * k, S.ping(1000 - k * 60, .3), .3)
        elif name in ("blast", "blast_big"):
            T1 = 1.2 * (1.45 if name == "blast_big" else 1.0)
            add(0, S.charge(T1, 110, 760, 11), .9)
            add(0, S.crackle(T1, 1.3, True), .5)
            add(T1, S.boom(1.4, 60), 1.0)
            add(T1, S.zap(.5), .8)
            add(T1, S.hum(1.5, 95), .75)
            add(T1 + 1.45, S.whoosh(.6, 900, 200), .5)
        elif name == "aura":
            add(0, S.charge(.7, 50, 140, 7), .9)
            add(.1, S.hum(3.0, 70), .5)
            add(0, S.crackle(3.2, 1.0), .35)
            for k in range(4):
                add(.1 + k * .71, S.thump(.5, 70), .6)
                add(.1 + k * .71, S.ping(440 * (1 + .1 * k), .6), .25)
        elif name == "slam":
            add(0, S.charge(.5, 80, 260, 9), .6)
            add(.5, S.whoosh(.55, 400, 150), .8)
            add(1.05, S.boom(1.5, 55), 1.2)
            add(1.05, S.thump(.5, 80), .9)
            add(1.07, S.crackle(1.0, 2.0), .6)
        elif name == "kick":
            add(.4, S.whoosh(.25, 500, 1800), .9)
            add(.62, S.thump(.3, 140), .6)
        elif name == "punch":
            add(.26, S.whoosh(.16, 700, 2800), .9)
            add(.44, S.thump(.35, 130), 1.0)
            add(.44, S.zap(.12), .3)
        elif name == "jump":
            t = S.t(.2)
            add(0, S.sweep(.2, 260, 700) * _np.exp(-t * 6) * .8)
        elif name == "flip":
            add(0, S.whoosh(.55, 400, 1800), .9)
            t = S.t(.2)
            add(0, S.sweep(.2, 260, 700) * _np.exp(-t * 6) * .6)
        elif name == "choice":
            add(0, S.ping(880, .25), .5)
            add(.08, S.ping(1320, .25), .4)
        elif name == "win":
            for kk, f in enumerate([523, 659, 784, 1047, 1319, 1568]):
                add(.14 * kk, S.ping(f, .7), .55)
            add(.9, S.ping(2093, .7), .4)
        elif name == "lose":
            for kk, f in enumerate([523, 440, 349, 262]):
                add(.2 * kk, S.ping(f, .5), .5)
        elif name == "hit":
            add(0, S.thump(.3, 120), .9)
            add(0, S.zap(.12), .3)
        elif name == "katana":
            add(.05, S.ring(.9), .35)
            for t0 in (.8, 1.65, 2.6):
                add(t0, S.whoosh(.22, 1500, 5000), 1.0)
                add(t0 + .1, S.ring(.5), .25)
        return _np.tanh(buf * .9)

    def write(self, path, data, vol):
        import wave
        pcm = (_np.clip(data * vol, -1, 1) * 32000).astype("<i2")
        with wave.open(path, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(SFX_RATE)
            w.writeframes(pcm.tobytes())

    def path(self, name):
        vol = self.vol()
        mine = os.path.join(self.dir, name + ".wav")
        if os.path.isfile(mine):                                 # your own sound wins
            import wave
            out = os.path.join(self.cache, f"user_{name}_{int(vol * 100)}.wav")
            if os.path.isfile(out) and os.path.getmtime(out) > os.path.getmtime(mine):
                return out
            try:
                with wave.open(mine, "rb") as w:
                    if w.getsampwidth() == 2:
                        p = w.getparams()
                        raw = _np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(_np.float64)
                        with wave.open(out, "wb") as o:
                            o.setparams(p)
                            o.writeframes(_np.clip(raw * vol, -32768, 32767).astype("<i2").tobytes())
                        return out
            except Exception:
                pass
            return mine
        out = os.path.join(self.cache, f"{name}_{int(vol * 100)}.wav")
        if not os.path.isfile(out):
            self.write(out, self.build(name), vol)
        return out

    def play(self, name):
        if not self.on():
            return
        try:
            p = self.path(name)
            if WIN:
                import winsound
                winsound.PlaySound(p, winsound.SND_FILENAME | winsound.SND_ASYNC)
            elif MAC:
                subprocess.Popen(["afplay", p], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            else:
                for cmd in ("paplay", "aplay"):
                    if shutil.which(cmd):
                        subprocess.Popen([cmd, p], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                        break
        except Exception:
            pass

    def stop(self):
        if WIN and self.ok:
            try:
                import winsound
                winsound.PlaySound(None, winsound.SND_PURGE)
            except Exception:
                pass


# =========================================================================== move engine
# Understands "run left, jump twice then spin", plays a library of body clips, performs anime special moves,
# and asks the AI brain to invent a move it has never done (then remembers it).
FXCOLORS = ("yellow", "gold", "pink", "cyan", "white", "red", "blue", "green", "purple", "orange")
FXMOVES = ("lightning_cut", "heart_cut", "heart_punch", "blast", "aura", "slam")
FX_WORDS = [("heart_punch", r"(heart|love|melt\w*).*(punch|hit|smash|fist)|(punch|fist).*(heart|love|melt)"),
            ("heart_cut", r"(heart|love|melt\w*).*(cut|slash|slice|strike|dash)|heart"),
            ("slam", r"ground ?slam|\bslam\b|smash the ground|earthquake"),
            ("blast", r"\bblast|kamehameha|hadouken|\bbeam\b|energy (ball|wave|attack)|\bki\b|fire ?ball|shoot (a )?(ball|energy)"),
            ("aura", r"power ?up|\baura\b|go super|charge up|transform|ultra"),
            ("lightning_cut", r"lightning|thunder|zenitsu|electric|dash cut|dash slash|dash ?(and )?(cut|slash)")]
ACT_WORDS = [("katana", r"\b(katana|sword|slash|samurai|ninja)\b"), ("cartwheel", r"\bcart ?wheel"),
             ("flip", r"flip|somersault"), ("run", r"\b(run|running|sprint|dash)\b|go for a run"),
             ("jump", r"\b(jump|jumps|jumping|hop|leap)\b"), ("swim", r"\bswim"),
             ("pushup", r"\bpush[- ]?ups?\b|\bwork ?out\b|\bexercise\b"), ("stretch", r"\bstretch"),
             ("dance", r"\b(dance|dancing|show me your moves)\b"), ("crawl", r"\bcrawl"),
             ("nap", r"\b(lie down|take a nap|nap|go to sleep|sleep now)\b"),
             ("twirl", r"\b(play with your hair|twirl)\b"), ("dryer", r"\b(dry your hair|hair ?dryer|blow ?dry|blower)\b"),
             ("sit", r"^(?:please )?(sit|sit down|have a seat)$"), ("stand", r"^(?:please )?(stand|stand up|get up)$"),
             ("outfit", r"\b(change (your )?clothes|new outfit|random outfit|dress up|change outfit)\b"),
             ("vault", r"\b(wardrobe|vault|closet)\b")]
CLIP_WORDS = [("jacks", r"jumping jacks?|star jumps?"), ("bow", r"\bbow\b|curtsy"),
              ("wave", r"\bwave\b|say (hi|hello|bye)|\bgreet"), ("clap", r"\bclap|applaud|applause"),
              ("salute", r"\bsalute"), ("kick", r"\bkick"), ("punch", r"\bpunch|\bjab\b|\bbox(ing)?\b"),
              ("squat", r"\bsquats?\b"), ("pirouette", r"pirouette|ballet|twirl around"),
              ("spin", r"\bspin|rotate|turn around|\bturn\b|go round|revolve"), ("robot", r"robot"),
              ("headbang", r"head ?bang|rock out"), ("flex", r"\bflex|muscle|bicep"), ("shrug", r"\bshrug"),
              ("march", r"\bmarch|\bsoldier"), ("jog", r"\bjog|run in place"), ("lunge", r"\blunge"),
              ("faint", r"\bfaint|pass out|collapse|fall over"), ("hula", r"\bhula|wiggle|shake your (hips|body)|\btwist")]
NUMW = dict(once=1, one=1, twice=2, two=2, thrice=3, three=3, four=4, five=5, six=6, seven=7, eight=8, nine=9, ten=10)
FX_LINES = {"lightning_cut": ["Lightning... DASH!", "Faster than a flash~!", "Hold your breath... *zzzap*!"],
            "heart_cut": ["Heart-melting slash!", "My love... CUT!", "Take this, with love~!"],
            "heart_punch": ["Heart Melting Punch!!", "Feel my love! *PUNCH*", "Love... SMASH!"],
            "blast": ["Charging up... HAAAH!", "Big blast incoming!", "Everyone stand back!"],
            "aura": ["Power... UP!", "I can feel it!!", "Kiai!!"],
            "slam": ["GROUND SLAM!", "Shake the earth!", "Hyaaah!"]}
FX_COLOR = dict(lightning_cut="yellow", heart_cut="pink", heart_punch="pink", blast="cyan", aura="gold", slam="orange")
# parameters a pose can set (degrees unless noted); anything not mentioned stays neutral
CP_DEF = dict(yaw=0.0, turn=0.0, lh=0.0, lk=1.5, rh=0.0, rk=1.5, spread=2.5, foot=0.0, bend=0.0, twist=0.0, side=0.0,
              nod=0.0, hturn=0.0, hside=0.0, air=0.0, pitch=0.0, roll=0.0, fist=0.0, hip=0.0, sword_at=0.0)
CP_LIM = dict(yaw=(-90, 90), turn=(-1080, 1080), lh=(-125, 45), rh=(-125, 45), lk=(0, 140), rk=(0, 140),
              spread=(0, 40), foot=(-60, 60), bend=(-40, 70), twist=(-70, 70), side=(-30, 30), nod=(-40, 40),
              hturn=(-70, 70), hside=(-30, 30), air=(0, 0.6), pitch=(-90, 90), roll=(-90, 90), fist=(0, 1),
              hip=(-40, 40), sword_at=(0, 4.1))
ARMV = {"down": (0.16, -1, 0.02, 0.10, -1, 0.14), "side": (1, 0, 0, 1, 0, 0), "up": (0.1, 1, 0, 0.1, 1, 0),
        "fwd": (0, 0, 1, 0, 0, 1), "guard": (0.34, -0.92, 0.04, 0.30, -0.9, 0.30), "cart": (0.62, 0.8, 0, 0.62, 0.8, 0),
        "hips": (0.62, -0.75, -0.2, -0.72, -0.42, 0.34), "bow": (0.16, -0.95, 0.30, 0.0, -0.9, 0.45),
        "wave": (0.95, 0.35, 0.05, 0.35, 1, 0.1), "wave2": (0.95, 0.35, 0.05, 1.0, 0.85, 0.1),
        "overhead": (0.24, 1, 0.02, -0.26, 1, 0.02), "cup": (0.2, -0.9, -0.1, -0.2, -0.2, 0.95),
        "thrust": (-0.05, 0.0, 1, -0.08, 0.02, 1), "back": (0.3, -0.85, -0.45, 0.05, 0.15, -0.95),
        "punch": (0.12, 0.0, 1, 0.1, 0.0, 1), "bicep": (1, 0, 0, 0.2, 1, 0), "shrug": (0.45, -0.75, 0.15, 0.9, 0.1, 0.35),
        "clap0": (0.2, -0.45, 0.85, -0.55, 0.1, 0.8), "clap1": (0.35, -0.45, 0.8, 0.2, 0.1, 0.95),
        "salute": (0.6, -0.2, 0.3, -0.55, 0.8, 0.5), "ground": (0.3, -0.6, 0.8, 0.2, -0.9, 0.5),
        "stiff1": (1, 0, 0, 0, 1, 0), "stiff2": (1, 0, 0, 0, -1, 0), "stiff3": (0.2, 0.0, 1, 0.0, 1, 0.1)}
_A = ARMV


def _clip(name, dur, keys, rep=1, lin=False, near=False, expr=None):
    return dict(name=name, dur=dur, keys=keys, rep=rep, lin=lin, near=near, expr=expr)


CLIPS = {
    "bow": _clip("bow", 2.4, [(0, {}), (0.8, dict(bend=58, nod=18, la=_A["bow"], ra=_A["bow"])),
                              (1.5, dict(bend=58, nod=18, la=_A["bow"], ra=_A["bow"])), (2.4, {})], expr="shy"),
    "wave": _clip("wave", 0.5, [(0, dict(ra=_A["wave"], hside=5)), (0.25, dict(ra=_A["wave2"], hside=5)),
                                (0.5, dict(ra=_A["wave"], hside=5))], rep=5, lin=True, expr="happy"),
    "clap": _clip("clap", 0.5, [(0, dict(la=_A["clap0"], ra=_A["clap0"])), (0.25, dict(la=_A["clap1"], ra=_A["clap1"])),
                                (0.5, dict(la=_A["clap0"], ra=_A["clap0"]))], rep=5, lin=True, expr="excited"),
    "salute": _clip("salute", 1.8, [(0, {}), (0.4, dict(ra=_A["salute"], nod=-4)), (1.3, dict(ra=_A["salute"], nod=-4)),
                                    (1.8, {})], expr="proud"),
    "kick": _clip("kick", 1.6, [(0, dict(yaw=70, la=_A["guard"], ra=_A["guard"], fist=1)),
                                (0.35, dict(yaw=70, lh=-55, lk=115, bend=-4, la=_A["guard"], ra=_A["guard"], fist=1)),
                                (0.6, dict(yaw=70, lh=-100, lk=8, bend=-14, la=_A["guard"], ra=_A["guard"], fist=1)),
                                (0.85, dict(yaw=70, lh=-100, lk=8, bend=-14, la=_A["guard"], ra=_A["guard"], fist=1)),
                                (1.2, dict(yaw=70, lh=-45, lk=95, la=_A["guard"], ra=_A["guard"], fist=1)),
                                (1.6, dict(yaw=0))], near=True, expr="kiai"),
    "punch": _clip("punch", 1.5, [(0, dict(yaw=70, lh=-15, lk=25, rh=12, rk=25, la=_A["guard"], ra=_A["guard"], fist=1)),
                                  (0.3, dict(yaw=70, twist=-18, lh=-15, lk=25, rh=12, rk=25, la=_A["back"], ra=_A["guard"], fist=1)),
                                  (0.42, dict(yaw=70, twist=18, lh=-22, lk=35, rh=14, rk=25, la=_A["punch"], ra=_A["guard"], fist=1, bend=6)),
                                  (0.8, dict(yaw=70, twist=18, lh=-22, lk=35, rh=14, rk=25, la=_A["punch"], ra=_A["guard"], fist=1, bend=6)),
                                  (1.2, dict(yaw=70, lh=-15, lk=25, rh=12, rk=25, la=_A["guard"], ra=_A["guard"], fist=1)),
                                  (1.5, dict(yaw=0))], near=True, expr="kiai"),
    "jacks": _clip("jacks", 0.7, [(0, {}), (0.35, dict(spread=24, air=0.06, la=_A["cart"], ra=_A["cart"])), (0.7, {})],
                   rep=6, expr="cheerful"),
    "squat": _clip("squat", 2.2, [(0, {}), (0.7, dict(lh=-78, lk=100, rh=-78, rk=100, bend=22, la=_A["fwd"], ra=_A["fwd"])),
                                  (1.5, dict(lh=-78, lk=100, rh=-78, rk=100, bend=22, la=_A["fwd"], ra=_A["fwd"])), (2.2, {})], expr="effort"),
    "spin": _clip("spin", 1.0, [(0, dict(turn=0, la=_A["side"], ra=_A["side"])),
                                (1.0, dict(turn=360, la=_A["side"], ra=_A["side"]))], expr="joy"),
    "pirouette": _clip("pirouette", 1.6, [(0, dict(turn=0, la=_A["overhead"], ra=_A["overhead"], foot=40, air=0.02)),
                                          (1.6, dict(turn=720, la=_A["overhead"], ra=_A["overhead"], foot=40, air=0.02))],
                       expr="happy"),
    "robot": _clip("robot", 3.2, [(0, {}), (0.4, dict(la=_A["stiff1"], ra=_A["stiff2"], hturn=35)),
                                  (0.8, dict(la=_A["stiff1"], ra=_A["stiff2"], hturn=35)),
                                  (1.0, dict(la=_A["stiff2"], ra=_A["stiff1"], hturn=-35)),
                                  (1.6, dict(la=_A["stiff2"], ra=_A["stiff1"], hturn=-35)),
                                  (1.8, dict(la=_A["stiff3"], ra=_A["stiff3"], hturn=0, lh=-20, lk=20)),
                                  (2.4, dict(la=_A["stiff3"], ra=_A["stiff3"], hturn=0, rh=-20, rk=20)),
                                  (3.2, {})], lin=True, expr="focused"),
    "headbang": _clip("headbang", 0.4, [(0, dict(nod=-15, bend=4, la=_A["guard"], ra=_A["guard"], fist=1)),
                                        (0.2, dict(nod=36, bend=16, la=_A["guard"], ra=_A["guard"], fist=1)),
                                        (0.4, dict(nod=-12, bend=4, la=_A["guard"], ra=_A["guard"], fist=1))],
                      rep=7, lin=True, expr="excited"),
    "flex": _clip("flex", 2.4, [(0, {}), (0.5, dict(la=_A["bicep"], ra=_A["bicep"], fist=1, spread=7, bend=-3)),
                                (1.8, dict(la=_A["bicep"], ra=_A["bicep"], fist=1, spread=7, bend=-3)), (2.4, {})],
                  expr="proud"),
    "shrug": _clip("shrug", 1.8, [(0, {}), (0.4, dict(la=_A["shrug"], ra=_A["shrug"], hside=7, nod=-4)),
                                  (1.3, dict(la=_A["shrug"], ra=_A["shrug"], hside=7, nod=-4)), (1.8, {})], expr="think"),
    "march": _clip("march", 0.8, [(0, dict(lh=-75, lk=80, rh=8, rk=4, la=_A["guard"], ra=_A["down"])),
                                  (0.4, dict(lh=8, lk=4, rh=-75, rk=80, la=_A["down"], ra=_A["guard"])),
                                  (0.8, dict(lh=-75, lk=80, rh=8, rk=4, la=_A["guard"], ra=_A["down"]))],
                   rep=5, lin=True, expr="proud"),
    "jog": _clip("jog", 0.5, [(0, dict(lh=-45, lk=75, rh=-4, rk=12, bend=8, fist=1, la=_A["guard"], ra=_A["guard"], air=0.02)),
                              (0.25, dict(lh=-4, lk=12, rh=-45, rk=75, bend=8, fist=1, la=_A["guard"], ra=_A["guard"], air=0.02)),
                              (0.5, dict(lh=-45, lk=75, rh=-4, rk=12, bend=8, fist=1, la=_A["guard"], ra=_A["guard"], air=0.02))],
                 rep=8, lin=True, expr="go"),
    "lunge": _clip("lunge", 2.0, [(0, dict(yaw=70)), (0.7, dict(yaw=70, lh=-68, lk=78, rh=30, rk=72, bend=6, la=_A["fwd"], ra=_A["guard"], fist=1)),
                                  (1.4, dict(yaw=70, lh=-68, lk=78, rh=30, rk=72, bend=6, la=_A["fwd"], ra=_A["guard"], fist=1)),
                                  (2.0, dict(yaw=0))], near=True, expr="focused"),
    "faint": _clip("faint", 3.0, [(0, {}), (0.5, dict(nod=25, hside=12, bend=8, side=6)),
                                  (1.4, dict(nod=20, hside=12, bend=-10, roll=84, la=_A["side"], ra=_A["side"])),
                                  (2.2, dict(nod=20, hside=12, bend=-10, roll=84, la=_A["side"], ra=_A["side"])), (3.0, {})],
                   expr="dizzy"),
    "hula": _clip("hula", 0.8, [(0, dict(hip=22, twist=-8, la=_A["overhead"], ra=_A["overhead"], side=6)),
                                (0.4, dict(hip=-22, twist=8, la=_A["overhead"], ra=_A["overhead"], side=-6)),
                                (0.8, dict(hip=22, twist=-8, la=_A["overhead"], ra=_A["overhead"], side=6))],
                  rep=5, lin=True, expr="cheerful"),
}


def clip_mix(a, b, f):
    out = {}
    for k in set(a) | set(b):
        va, vb = a.get(k), b.get(k)
        if k in ("la", "ra"):
            va, vb = va or _A["down"], vb or _A["down"]
            out[k] = [x + (y - x) * f for x, y in zip(va, vb)]
        else:
            va = CP_DEF.get(k, 0.0) if va is None else va
            vb = CP_DEF.get(k, 0.0) if vb is None else vb
            out[k] = va + (vb - va) * f
    return out


def clip_at(clip, u):
    keys = clip["keys"]
    if u <= keys[0][0]:
        return dict(keys[0][1])
    for (t0, a), (t1, b) in zip(keys, keys[1:]):
        if u <= t1:
            f = (u - t0) / max(1e-6, t1 - t0)
            return clip_mix(a, b, f if clip.get("lin") else ease(f))
    return dict(keys[-1][1])


def sanitize_clip(d):
    """AI (or saved) description of a move -> a safe clip, or None"""
    try:
        keys = []
        for k in d["keys"][:14]:
            p = {}
            for name, val in k.items():
                if name == "t":
                    continue
                if name in ("la", "ra"):
                    if isinstance(val, str):
                        val = _A.get(val)
                    if not val or len(val) != 6:
                        continue
                    v = [clamp(float(x), -1.2, 1.2) for x in val]
                    if math.hypot(*v[:3]) < .05 or math.hypot(*v[3:]) < .05:
                        continue
                    n1, n2 = math.hypot(*v[:3]) or 1, math.hypot(*v[3:]) or 1
                    p[name] = [x / n1 for x in v[:3]] + [x / n2 for x in v[3:]]
                elif name in CP_LIM:
                    lo, hi = CP_LIM[name]
                    p[name] = clamp(float(val), lo, hi)
            keys.append((clamp(float(k.get("t", 0)), 0, 12), p))
        keys.sort(key=lambda kv: kv[0])
        if len(keys) < 2 or keys[-1][0] < 0.3:
            return None
        if keys[0][0] > 0:
            keys.insert(0, (0.0, {}))
        name = re.sub(r"[^a-z0-9 ]", "", str(d.get("name", "my move")).lower())[:30].strip() or "my move"
        dur = clamp(float(d.get("dur", keys[-1][0])), 0.4, 12.0)
        if keys[-1][0] > dur:
            dur = keys[-1][0]
        if keys[-1][0] < dur - 0.01:
            keys.append((dur, {}))
        return _clip(name, dur, keys, rep=int(clamp(float(d.get("rep", 1)), 1, 6)), lin=bool(d.get("lin")),
                     near=bool(d.get("near")), expr=d.get("expr") if d.get("expr") in EXPR else None)
    except Exception:
        return None


def clip_to_json(c):
    return dict(name=c["name"], dur=c["dur"], rep=c["rep"], lin=c["lin"], near=c["near"], expr=c["expr"],
                keys=[dict(t=t, **p) for t, p in c["keys"]])


MOVE_PROMPT = (
    "If the user asks you to physically DO or act out a body movement, pose, trick or dance (for example 'do a "
    "karate kick', 'act like a robot', 'do a moonwalk'), answer with one short fun line and add at the very end a "
    "tag [move: JSON] with JSON on ONE line: {\"name\":\"karate kick\",\"dur\":2.0,\"keys\":[{\"t\":0},{\"t\":0.4,"
    "\"yaw\":70,\"lh\":-60,\"lk\":100},...,{\"t\":2.0}]}. keys = body poses at times t (seconds, first t=0, last "
    "t=dur, end back at neutral, 4-9 keys, smooth). Fields, all optional, degrees: lh/rh = left/right hip (negative "
    "lifts the leg forward, -90 = thigh level), lk/rk = knees (0 straight, 90 bent), spread 0-30 legs apart, bend "
    "(-30..60 lean forward), twist (-60..60 torso turn), side (-25..25), nod (-30..30 head down), hturn (-60..60), "
    "hside (-25..25), yaw (0 faces the user, 75 = side-on), turn (0..720 spins all the way round), air (0..0.5 jump "
    "height in metres), fist (0 or 1), la/ra = arm as 6 numbers [ux,uy,uz,fx,fy,fz]: direction of upper arm then of "
    "forearm (x = toward her left, y = up, z = forward; the right arm is mirrored automatically, so give the same "
    "numbers to both for a symmetric pose). Arm examples: down [0.16,-1,0.02,0.1,-1,0.14]; out to the side "
    "[1,0,0,1,0,0]; straight up [0.1,1,0,0.1,1,0]; forward [0,0,1,0,0,1]. Only add the tag for body movements."
)


class Choreo:
    """Queue of things to do: known actions, library clips, special moves, moves invented by the AI."""

    def __init__(self, app):
        self.app = app
        self.q, self.cur, self.fxl_t = [], None, 0.0
        self.last_jit = 0.0
        self.cmds = []
        self.line = None
        self.enemy = None
        self.pending_dmg = 0

    # ---------------- enemy (story mode target)
    def spawn_enemy(self, name, hp, maxhp=None):
        app = self.app
        S = app.ch.S
        p = app.platform or app.floor()
        d = 1 if (p["x1"] - app.x) > (app.x - p["x0"]) else -1
        ex = clamp(app.x + d * 420 * S, p["x0"] + 50 * S, p["x1"] - 50 * S)
        if abs(ex - app.x) < 150 * S:
            d, ex = -d, clamp(app.x - d * 420 * S, p["x0"] + 50 * S, p["x1"] - 50 * S)
        self.enemy = dict(name=name, hp=hp, max=maxhp or hp, x=ex, d=1 if ex >= app.x else -1, hurt=0.0, atk=0.0,
                          dead=False, deadt=0.0, pop=None, t=0.0, plhit=0.0)
        self.pending_dmg = 0

    def clear_enemy(self):
        self.enemy, self.pending_dmg = None, 0
        if not self.busy():
            self.app.ch.fx_cmds = []

    def enemy_dead(self):
        return bool(self.enemy and self.enemy["dead"])

    def hit_event(self):
        e = self.enemy
        if not e or e["dead"] or self.pending_dmg <= 0:
            return
        e["hp"] = max(0, e["hp"] - self.pending_dmg)
        self.pending_dmg = 0
        e["hurt"] = 1.0
        e["pop"] = "die" if e["hp"] <= 0 else "hit"
        if e["hp"] <= 0:
            e["dead"] = True
        self.app.sfx.play("hit")

    def late_hit(self):
        self.hit_event()

    def enemy_attack(self, hit):
        e = self.enemy
        if e and not e["dead"]:
            e["atk"] = 1.0
            e["plhit"] = 1.0 if hit else 0.0
            if hit:
                self.app.sfx.play("hit")

    def enemy_cmds(self, dt):
        e, app = self.enemy, self.app
        if not e or not self.ok3d():
            return []
        ch = app.ch
        S = ch.S
        ax, gy = self.anchor()
        W = ch.surf.w if getattr(ch, "surf", None) is not None and ch.surf.w else 1500 * S
        x = clamp(ax + (e["x"] - app.x), 70, W - 70)
        e["t"] += dt
        e["hurt"] = max(0.0, e["hurt"] - dt * 2.5)
        if e["atk"] > 0:
            e["atk"] = max(0.0, e["atk"] - dt * 1.6)
        if e["dead"]:
            e["deadt"] += dt
        out = []
        sgn = -e["d"]                                           # she is on the other side of the enemy
        lunge = math.sin(clamp(e["atk"], 0, 1) * math.pi) * 70 * S * sgn
        shake = math.sin(e["t"] * 60) * 9 * S * e["hurt"]
        out.append(dict(k="enemy", x=x + lunge + shake, y=gy, S=S, hp=e["hp"], mx=e["max"], hurt=e["hurt"], t=e["t"],
                        dead=clamp(e["deadt"] / 1.0, 0, 1), name=e["name"], face=sgn))
        c = (x, gy - 70 * S)
        if e["pop"] == "hit":
            self.cmds_emit(out, "spark", c, 26, "white", 420 * S, 7, .6)
            self.cmds_emit(out, "heart", c, 8, "pink", 160 * S, 10 * S + 4, 1.0)
            out.append(dict(k="flash", c=c, r=170 * S, a=.6, col="white"))
        elif e["pop"] == "die":
            self.cmds_emit(out, "spark", c, 70, "gold", 560 * S, 8, 1.0)
            self.cmds_emit(out, "heart", c, 22, "pink", 300 * S, 12 * S + 6, 1.6)
            out.append(dict(k="ring", c=(x, gy), r=260 * S, sq=.25, a=.8, w=7, col="gold"))
        e["pop"] = None
        if e["plhit"] and e["atk"] < .5:
            e["plhit"] = 0.0
            pc = self.chest()
            out.append(dict(k="flash", c=pc, r=200 * S, a=.7, col="red"))
            self.cmds_emit(out, "spark", pc, 24, "red", 380 * S, 7, .6)
        return out

    @staticmethod
    def cmds_emit(out, kind, c, n, col, speed, size, life):
        out.append(dict(k="emit", kind=kind, x=c[0], y=c[1], n=n, col=col, speed=speed, size=size, life=life))

    # ---------------- bookkeeping
    def busy(self):
        return self.cur is not None or bool(self.q)

    def ok3d(self):
        return isinstance(self.app.ch, Character3D)

    def saved(self):
        return self.app.memory.data.setdefault("moves", {})

    def cancel(self):
        if self.busy():
            self.app.sfx.stop()
        self.q, self.cur = [], None
        self.finish()

    def finish(self):
        app, ch = self.app, self.app.ch
        if self.last_jit:
            app.x -= self.last_jit
            self.last_jit = 0.0
        if ch.mode == "custom":
            ch.mode = "stand"
        ch.custom, ch.fx_cmds = None, []
        self.cur = None

    def run(self, steps, line=None):
        app, now = self.app, time.time()
        self.cancel()
        app.walk_target = None
        app.ch.asleep = False
        app.hold_until = now + 6
        self.q = list(steps)
        if line and self.app.talk_var.get():
            app.ch.say(line, "excited", 2.5)

    # ---------------- understanding text
    def parse(self, t):
        parts = re.split(r"\s*(?:,|;|\bthen\b|\band then\b|\bafter that\b|\bnext\b|\bfollowed by\b|\bafterwards\b)\s*", t)
        chunks = []
        for p in parts:
            sub = [s.strip() for s in re.split(r"\band\b", p) if s.strip()]
            if len(sub) > 1 and all(self.match(s) for s in sub):
                chunks += sub
            elif p.strip():
                chunks.append(p.strip())
        steps = []
        for c in chunks:
            st = self.match(c)
            if st:
                steps += st
        return steps

    def match(self, c):
        """one phrase -> list of steps (or None)"""
        count = 1
        m = re.search(r"\b(\d+)\s*(?:times|x)\b|\bx\s*(\d+)\b", c)
        if m:
            count = int(m.group(1) or m.group(2))
        else:
            m = re.search(r"\b(twice|thrice|once)\b|\b(one|two|three|four|five|six|seven|eight|nine|ten) times\b", c)
            if m:
                count = NUMW[m.group(1) or m.group(2)]
        count = int(clamp(count, 1, 8))
        speed = 0.6 if re.search(r"\b(slow|slowly)\b", c) else 1.7 if re.search(r"\b(fast|quick|quickly|faster|hurry)\b", c) else 1.0
        amp = 1.45 if re.search(r"\b(high|higher|big|bigger|huge|giant|really)\b", c) else 0.65 if re.search(r"\b(small|little|tiny|low|lower)\b", c) else 1.0
        dr = -1 if re.search(r"\bleft\b", c) else 1 if re.search(r"\bright\b", c) else None
        dur = None
        m = re.search(r"\bfor (\d+) ?(seconds?|secs?|s|minutes?|mins?)\b", c)
        if m:
            dur = int(m.group(1)) * (60 if m.group(2).startswith("m") else 1)
        col = next((w for w in FXCOLORS if re.search(r"\b%s\b" % w, c)), None)
        big = bool(re.search(r"\b(big|huge|giant|massive|mega|super)\b", c))
        for name in self.saved():
            if name and re.search(r"\b%s\b" % re.escape(name), c):
                return [dict(kind="clip", clip=sanitize_clip(self.saved()[name]), speed=speed, amp=amp, dir=dr)]
        for name, pat in FX_WORDS:
            if re.search(pat, c):
                return [dict(kind="fx", name=name, dir=dr, col=col or FX_COLOR[name], scale=1.45 if big else 1.0)]
        for name, pat in CLIP_WORDS:
            if re.search(pat, c):
                return [dict(kind="clip", clip=CLIPS[name], speed=speed, amp=amp, dir=dr,
                             reps=count if count > 1 else None)]
        for name, pat in ACT_WORDS:
            if re.search(pat, c):
                if name in ("sit", "stand") and len(c.split()) > 3:
                    continue
                return [dict(kind="act", name=name, dir=dr, dur=dur, power=amp if name in ("jump", "flip") else 1.0)
                        for _ in range(count if name in ("jump", "flip", "cartwheel", "katana", "twirl") else 1)]
        return None

    def try_command(self, t, raw):
        words = t.split()
        if len(words) > 22:
            return None
        if "?" in raw and not re.match(r"^(can|could|would|will) you\b|^do (a|an|some)\b", t):
            return None
        if re.match(r"^(what|why|how|who|when|where|which|is|are|does|did|tell me|explain)\b", t):
            return None
        steps = self.parse(t)
        if not steps:
            return None
        needs3d = [s for s in steps if s["kind"] in ("clip", "fx")]
        if needs3d and not self.ok3d():
            steps = [s for s in steps if s["kind"] == "act"]
            if not steps:
                return "I need my 3D body for that one! (right-click me → Body → 3D)", "pout"
        fx = next((s for s in steps if s["kind"] == "fx"), None)
        line = random.choice(FX_LINES[fx["name"]]) if fx else \
            (random.choice(["Okay~ watch this!", "Sure thing!", "Here I go!", "Hehe, okay!"]) if len(steps) > 1 else None)
        if line is None and steps[0]["kind"] == "clip":
            line = f"Okay! {steps[0]['clip']['name'].capitalize()}~"
        self.run(steps, line)
        return (line or "Okay!"), "excited"

    def learn(self, text, d):
        c = sanitize_clip(d)
        if not c:
            return False
        self.saved()[c["name"]] = clip_to_json(c)
        self.app.memory.dirty = True
        self.run([dict(kind="clip", clip=c, speed=1.0, amp=1.0, dir=None)] if self.ok3d() else [])
        return True

    # ---------------- per frame
    def step(self, now, dt):
        app, ch = self.app, self.app.ch
        if not self.busy():
            ch.fx_cmds = self.enemy_cmds(dt) if self.enemy else []
            return
        air_wait = self.cur is not None and self.cur["kind"] == "act" and self.cur.get("started")
        if app.press or app.state == "held" or (app.state != "ground" and not air_wait):
            if app.state in ("held", "fall") or app.press:
                self.cancel()
                return
        app.hold_until = max(app.hold_until, now + 1.5)
        ch.typing = False
        self.cmds = []
        if self.cur is None:
            self.cur = self.q.pop(0)
            self.cur["t0"] = now
        st = self.cur
        done = getattr(self, "run_" + st["kind"])(st, now, dt)
        if self.enemy:
            self.cmds += self.enemy_cmds(dt)
        ch.fx_cmds = self.cmds
        if done:
            self.cur = None
            if not self.q:
                self.finish()

    def run_act(self, st, now, dt):
        app, ch = self.app, self.app.ch
        name = st["name"]
        if not st.get("started"):
            if app.state != "ground":
                return False
            st["started"], st["t1"] = True, now
            if name in ("jump", "flip"):
                app.air_power = st.get("power", 1.0)
            app.do_action(name, talk=False)
            if st.get("dir") and name in ("run", "crawl", "swim", "cartwheel", "pushup"):
                ch.walk_dir = st["dir"]
            if st.get("dur") and name in ("run", "crawl", "swim", "dance"):
                app.mode_until = now + st["dur"]
            return False
        if now - st["t1"] < 0.3:
            return False
        if name in ("nap", "sit", "stand", "outfit", "vault", "twirl", "dryer"):
            return now - st["t1"] > {"nap": 3.0, "twirl": 3.0, "dryer": 3.0}.get(name, 0.8)
        return app.state == "ground" and ch.mode in ("stand", "sit") and app.pending_air is None

    def run_clip(self, st, now, dt):
        app, ch = self.app, self.app.ch
        clip = st["clip"]
        if clip is None:
            return True
        if not st.get("started"):
            if app.state != "ground":
                return False
            st["started"], st["t1"] = True, now
            ch.asleep = False
            ch.mode, ch.act_t0 = "custom", now
            if st.get("dir"):
                ch.walk_dir = st["dir"]
            if clip["name"] in ("kick", "punch") and st.get("speed", 1.0) == 1.0:
                app.sfx.play(clip["name"])
            if clip.get("expr"):
                ch.set_expr(clip["expr"], clip["dur"] * (st.get("reps") or clip["rep"]) / st.get("speed", 1.0))
        u = (now - st["t1"]) * st.get("speed", 1.0)
        reps = st.get("reps") or clip["rep"]
        if self.pending_dmg and clip["name"] in ("kick", "punch") and u > clip["dur"] * .5 and not st.get("hitdone"):
            st["hitdone"] = True
            self.hit_event()
        if u >= clip["dur"] * reps:
            return True
        p = clip_at(clip, u % clip["dur"])
        amp = st.get("amp", 1.0)
        if amp != 1.0:
            for k in ("air", "lh", "rh", "bend"):
                if k in p:
                    p[k] = p[k] * amp
        if clip.get("near") and ch.walk_dir < 0:                    # authored for the near side
            for a, b in (("lh", "rh"), ("lk", "rk"), ("la", "ra")):
                va, vb = p.get(a), p.get(b)
                p.pop(a, None)
                p.pop(b, None)
                if vb is not None:
                    p[a] = vb
                if va is not None:
                    p[b] = va
        ch.custom = p
        ch.mode = "custom"
        return False

    # ---------------- special moves
    def anchor(self):
        ch = self.app.ch
        S = ch.S
        ox, oy = VIEWS[ch.view_key()][2:]
        return (160 + ox) * S, (HIP_Y + oy + FOOT) * S

    def pt(self, name):
        ch = self.app.ch
        ax, gy = self.anchor()
        sc = ch.S * 660.0
        s = ch.body.screen.get(name) if getattr(ch, "body", None) is not None else None
        if s:
            return s
        return {"head": (ax, gy - .93 * sc), "hips": (ax, gy - .5 * sc), "leftHand": (ax + .15 * sc, gy - .5 * sc),
                "rightHand": (ax - .15 * sc, gy - .5 * sc)}.get(name, (ax, gy - .5 * sc))

    def chest(self):
        h, p = self.pt("head"), self.pt("hips")
        return (h[0] * .45 + p[0] * .55, h[1] * .45 + p[1] * .55)

    def body_pts(self):
        return [self.pt(n) for n in ("head", "hips", "leftHand", "rightHand")]

    def shake(self, amp):
        app = self.app
        app.x -= self.last_jit
        self.last_jit = random.uniform(-amp, amp)
        app.x += self.last_jit

    def run_fx(self, st, now, dt):
        app, ch = self.app, self.app.ch
        if not st.get("started"):
            if app.state != "ground":
                return False
            p = app.platform or app.floor()
            st["started"] = True
            if st.get("dir") is None:
                st["dir"] = 1 if (p["x1"] - app.x) > (app.x - p["x0"]) else -1
            ch.asleep = False
            ch.mode, ch.act_t0 = "custom", now
            ch.walk_dir = st["dir"]
            app.sfx.play("blast_big" if st["name"] == "blast" and st.get("scale", 1) > 1.2 else st["name"])
            st["x0"] = app.x
            st["fired"] = set()
        r = getattr(self, "fx_" + st["name"])(st, now - st["t0"], now, dt)
        if self.pending_dmg and ({"hit", "go"} & st["fired"]) and not st.get("hitdone"):
            st["hitdone"] = True
            self.hit_event()
        return r

    def move_x(self, st, v, dt):
        app, S = self.app, self.app.ch.S
        p = app.platform or app.floor()
        lo, hi = p["x0"] + 70 * S, p["x1"] - 70 * S
        app.x = clamp(app.x + st["dir"] * v * dt, lo, hi)

    def burst(self, kind, c, n, col, **kw):
        self.cmds.append(dict(k="emit", kind=kind, x=c[0], y=c[1], n=n, col=col, **kw))

    def fx_dash_slash(self, st, t, now, dt, col, hearts):
        app, ch = self.app, self.app.ch
        S, d = ch.S, st["dir"]
        ax, gy = self.anchor()
        sc = st.get("scale", 1.0)
        T1, T2, T3 = 0.75, 0.93, 1.43
        ch_ = self.chest()
        if t < T1:                                               # crouch, hand on the sword
            u = t / T1
            ch.set_expr("focused", .3)
            ch.custom = dict(yaw=75, lh=-18 - 8 * u, lk=40 + 20 * u, rh=14, rk=28, spread=3, bend=10 + 8 * u,
                             twist=-10 * u, la=_A["hips"], sword_at=.35 * u)
            self.cmds.append(dict(k="aura", col=col, a=.3 + .7 * u, r=8 + 10 * u, S=S))
            self.cmds.append(dict(k="crackle", col=col, n=1 + int(3 * u), len=70 * S, pts=self.body_pts()))
            self.burst("in", ch_, 5 * dt * 60 * .15, col, speed=140 * S, life=.4, target=ch_, size=7)
            if hearts:
                self.burst("heart", self.pt("hips"), 22 * dt, col, speed=90 * S, size=9 * S + 4)
        elif t < T2:                                             # the dash
            u = (t - T1) / (T2 - T1)
            if "dash" not in st["fired"]:
                st["fired"].add("dash")
                p = app.platform or app.floor()
                room = (p["x1"] - 70 * S - app.x) if d > 0 else (app.x - p["x0"] - 70 * S)
                st["dist"] = max(60 * S, min(560 * S * sc, room))
                e = self.enemy
                if e and not e["dead"] and (e["x"] - app.x) * d > 0:
                    st["dist"] = max(40 * S, min(room, abs(e["x"] - app.x) - 215 * S))
                st["x1"] = app.x
            self.move_x(st, st["dist"] / (T2 - T1), dt)
            ch.set_expr("kiai", .3)
            ch.custom = dict(yaw=82, lh=-45 + 40 * math.sin(u * 20), lk=50, rh=-45 - 40 * math.sin(u * 20), rk=50,
                             bend=36, twist=-12, air=.03, la=_A["back"], sword_at=.8)
            x0 = ax + (st["x0"] - app.x)
            for off in (-.12, 0, .1):
                y = ch_[1] + off * 660 * S
                self.cmds.append(dict(k="bolt", p0=(x0, y), p1=(ax - d * 20 * S, y + random.uniform(-20, 20) * S),
                                      col=col, w=4 * S + 1, rough=.12, br=2))
            self.cmds.append(dict(k="aura", col=col, a=1.0, r=16, S=S))
            self.cmds.append(dict(k="speed", dir=d, n=12, x=ax, y0=gy - 650 * S, y1=gy, a=1.0))
            if hearts:
                self.burst("heart", ch_, 40 * dt, col, speed=120 * S, size=10 * S + 4)
        elif t < T3:                                             # the cut
            u = (t - T2) / (T3 - T2)
            ch.set_expr("kiai", .3)
            sw = .8 + .18 * clamp(u / .3, 0, 1) + (.37 * clamp((u - .3) / .7, 0, 1) if u > .3 else 0)
            ch.custom = dict(yaw=70, lh=-30, lk=45, rh=22, rk=36, spread=3, bend=14, twist=22, sword_at=sw,
                             la=_A["hips"])
            ic = (ax + d * 120 * S, ch_[1])
            if "hit" not in st["fired"]:
                st["fired"].add("hit")
                self.burst("spark", ic, 36, col, speed=520 * S, size=7, life=.7)
                if hearts:
                    self.burst("heart", ic, 30, col, speed=330 * S, size=12 * S + 6, life=1.4)
            fade = 1 - clamp((u - .15) / .85, 0, 1)
            self.cmds.append(dict(k="flash", c=ic, r=230 * S * sc, a=.85 * (1 - u) ** 2, col="white"))
            p = clamp(u / .28, 0, 1)
            a0, a1 = (-68, 68) if d > 0 else (180 + 68, 180 - 68)
            self.cmds.append(dict(k="slash", c=(ic[0] - d * 80 * S, ic[1], 300 * S * sc), a0=a0, a1=a1, p=p,
                                  a=fade, col=col, T=60 * S * sc, sq=1.0))
            if hearts and u < .6:
                self.cmds.append(dict(k="bigheart", c=ic, r=170 * S * (.5 + u), a=.7 * (1 - u / .6), col=col))
            if u < .35:
                for _ in range(2):
                    ang = random.uniform(0, 6.28)
                    self.cmds.append(dict(k="bolt", p0=ic, p1=(ic[0] + math.cos(ang) * 260 * S,
                                                               ic[1] + math.sin(ang) * 260 * S), col=col, w=3 * S + 1))
            self.cmds.append(dict(k="aura", col=col, a=fade, r=14, S=S))
            self.shake(7 * S * fade)
        else:                                                    # sheathe, catch breath
            u = (t - T3) / 0.9
            ch.set_expr("love" if hearts else "smug", .3)
            sw = 3.3 + .3 * u
            ch.custom = dict(yaw=40 * (1 - u), sword_at=sw, la=_A["hips"], bend=4 * (1 - u))
            self.cmds.append(dict(k="crackle", col=col, n=max(0, int(2 * (1 - u))), len=60 * S, pts=self.body_pts()))
            if hearts:
                self.burst("drip", self.pt("head"), 7 * dt, col, speed=60 * S, size=8 * S + 3, life=1.6)
            if u >= 1:
                self.shake(0)
                return True
        return False

    def fx_lightning_cut(self, st, t, now, dt):
        return self.fx_dash_slash(st, t, now, dt, st.get("col") or "yellow", False)

    def fx_heart_cut(self, st, t, now, dt):
        return self.fx_dash_slash(st, t, now, dt, st.get("col") or "pink", True)

    def fx_heart_punch(self, st, t, now, dt):
        app, ch = self.app, self.app.ch
        S, d = ch.S, st["dir"]
        ax, gy = self.anchor()
        col = st.get("col") or "pink"
        sc = st.get("scale", 1.0)
        near = "la" if d > 0 else "ra"
        far = "ra" if d > 0 else "la"
        hand = self.pt("leftHand" if d > 0 else "rightHand")
        guard = _A["guard"]
        tw = lambda v: v * (1 if d > 0 else -1)
        T1, T2, T3 = 0.75, 0.88, 1.5
        if t < T1:
            u = t / T1
            ch.set_expr("focused", .3)
            c = dict(yaw=78, lh=-28, lk=44, rh=18, rk=38, spread=4, bend=8 + 6 * u, twist=-22 * u, fist=1)
            c[near], c[far] = _A["back"], guard
            ch.custom = c
            self.cmds.append(dict(k="aura", col=col, a=.25 + .75 * u, r=10 + 10 * u, S=S))
            self.burst("in", hand, 60 * dt * u, col, speed=200 * S, life=.45, target=hand, size=8)
            self.burst("heart", hand, 14 * dt * u, col, speed=60 * S, size=8 * S + 4)
            self.cmds.append(dict(k="ball", c=hand, r=(6 + 22 * u) * S, col=col))
        elif t < T2:
            u = (t - T1) / (T2 - T1)
            e = self.enemy
            reach = 280 * S * sc
            if e and not e["dead"] and (e["x"] - app.x) * d > 0:
                reach = max(0, abs(e["x"] - st["x0"]) - 190 * S)
            self.move_x(st, reach / (T2 - T1), dt) if abs(app.x - st["x0"]) < reach else None
            ch.set_expr("kiai", .3)
            c = dict(yaw=82, lh=-52, lk=60, rh=30, rk=38, spread=5, bend=20, twist=22 * u, fist=1)
            c[near], c[far] = _A["punch"], guard
            ch.custom = c
            self.cmds.append(dict(k="aura", col=col, a=1.0, r=16, S=S))
            self.cmds.append(dict(k="speed", dir=d, n=10, x=ax, y0=gy - 650 * S, y1=gy, a=1.0))
        elif t < T3:
            u = (t - T2) / (T3 - T2)
            ch.set_expr("kiai", .3)
            c = dict(yaw=80, lh=-52, lk=60, rh=30, rk=38, spread=5, bend=18, twist=22, fist=1)
            c[near], c[far] = _A["punch"], guard
            ch.custom = c
            ic = (hand[0] + d * 40 * S, hand[1])
            if "hit" not in st["fired"]:
                st["fired"].add("hit")
                self.burst("heart", ic, 38, col, speed=420 * S, size=14 * S + 6, life=1.5)
                self.burst("spark", ic, 24, "white", speed=520 * S, size=7, life=.6)
            self.cmds.append(dict(k="flash", c=ic, r=260 * S * sc, a=.9 * (1 - u) ** 2, col=col))
            self.cmds.append(dict(k="bigheart", c=(ic[0] + d * 60 * S, ic[1]), r=(70 + 190 * u) * S * sc, a=.8 * (1 - u), col=col))
            for k_ in range(2):
                self.cmds.append(dict(k="ring", c=ic, r=(40 + 330 * clamp(u * (1 + k_ * .4) , 0, 1)) * S * sc, sq=1.0,
                                      a=(1 - u) * .9, w=7 - 3 * k_, col=col))
            self.burst("drip", ic, 12 * dt, col, speed=80 * S, size=8 * S + 3, life=1.8)
            self.cmds.append(dict(k="aura", col=col, a=1 - u, r=14, S=S))
            self.shake(8 * S * (1 - u))
        else:
            u = (t - T3) / 0.8
            ch.set_expr("wink", .3)
            ch.custom = dict(yaw=40 * (1 - u), bend=3 * (1 - u))
            self.burst("drip", self.pt("head"), 8 * dt, col, speed=60 * S, size=8 * S + 3, life=1.6)
            if u >= 1:
                self.shake(0)
                return True
        return False

    def fx_blast(self, st, t, now, dt):
        app, ch = self.app, self.app.ch
        S, d = ch.S, st["dir"]
        ax, gy = self.anchor()
        col = st.get("col") or "cyan"
        sc = st.get("scale", 1.0)
        T1 = 1.2 * sc
        T2 = T1 + 1.5
        T3 = T2 + .5
        hl, hr = self.pt("leftHand"), self.pt("rightHand")
        mid = ((hl[0] + hr[0]) / 2, (hl[1] + hr[1]) / 2)
        if t < T1:
            u = t / T1
            ch.set_expr("focused", .3)
            ch.custom = dict(yaw=78, spread=12, lh=-12, lk=26, rh=12, rk=26, bend=8, fist=0, la=_A["cup"], ra=_A["cup"])
            self.cmds.append(dict(k="aura", col=col, a=.2 + .8 * u, r=8 + 14 * u, S=S))
            self.cmds.append(dict(k="ball", c=mid, r=(5 + 52 * u * sc) * S, col=col))
            self.cmds.append(dict(k="crackle", col=col, n=1 + int(3 * u), len=(60 + 60 * u) * S, pts=[mid] + self.body_pts()))
            self.burst("in", mid, 90 * dt * u, col, speed=220 * S * sc, life=.5, target=mid, size=8)
            if random.random() < .25:
                self.cmds.append(dict(k="ring", c=(ax, gy), r=(80 + 220 * u) * S, sq=.22, a=.6, w=5, col=col))
            self.shake(2.5 * S * u)
        elif t < T2:
            u = (t - T1) / (T2 - T1)
            ch.set_expr("kiai", .3)
            ch.custom = dict(yaw=80, spread=14, lh=-14, lk=32, rh=14, rk=30, bend=-4, la=_A["thrust"], ra=_A["thrust"], fist=1)
            self.move_x(st, -26 * S, dt)
            if "go" not in st["fired"]:
                st["fired"].add("go")
                self.burst("spark", mid, 30, "white", speed=500 * S, size=7, life=.6)
            W = ch.surf.w if getattr(ch, "surf", None) is not None and ch.surf.w else 1500 * S
            ln = (W - mid[0]) if d > 0 else mid[0]
            w = (74 + 16 * math.sin(now * 30)) * S * sc * (1 - .25 * u)
            self.cmds.append(dict(k="beam", p0=mid, dir=d, len=ln, w=w, col=col, t=now))
            self.cmds.append(dict(k="ball", c=mid, r=w * .8, col=col))
            self.cmds.append(dict(k="flash", c=mid, r=w * 2.2, a=.35, col=col))
            self.cmds.append(dict(k="aura", col=col, a=.8, r=12, S=S))
            self.burst("spark", (mid[0] + d * ln, mid[1]), 40 * dt, col, speed=380 * S, size=6, life=.5)
            self.burst("dust", (ax, gy), 50 * dt, "white", speed=200 * S, size=10 * S, life=.8)
            self.shake(5 * S)
        elif t < T3:
            u = (t - T2) / (T3 - T2)
            ch.custom = dict(yaw=70 * (1 - u * .5), spread=10, bend=-2, la=_A["thrust"], ra=_A["thrust"], fist=1)
            W = ch.surf.w if getattr(ch, "surf", None) is not None and ch.surf.w else 1500 * S
            ln = (W - mid[0]) if d > 0 else mid[0]
            self.cmds.append(dict(k="beam", p0=mid, dir=d, len=ln, w=70 * S * sc * (1 - u), col=col, t=now))
            self.cmds.append(dict(k="aura", col=col, a=.6 * (1 - u), r=12, S=S))
            self.shake(3 * S * (1 - u))
        else:
            u = (t - T3) / .6
            ch.set_expr("smug", .3)
            ch.custom = dict(yaw=40 * (1 - u))
            if u >= 1:
                self.shake(0)
                return True
        return False

    def fx_aura(self, st, t, now, dt):
        ch = self.app.ch
        S = ch.S
        ax, gy = self.anchor()
        col = st.get("col") or "gold"
        sc = st.get("scale", 1.0)
        T = 3.2 * sc
        u = t / T
        ch.set_expr("kiai", .3)
        env = min(1, t / .6) * (1 - clamp((u - .8) / .2, 0, 1))
        pulse = .75 + .25 * math.sin(now * 16)
        ch.custom = dict(spread=14, lh=-8, lk=22, rh=8, rk=22, bend=-4, nod=-8, fist=1, hside=2 * math.sin(now * 22),
                         la=(0.5, -0.85, 0, 0.3, -0.9, 0.15), ra=(0.5, -0.85, 0, 0.3, -0.9, 0.15))
        self.cmds.append(dict(k="aura", col=col, a=env * pulse, r=22 + 8 * pulse, S=S))
        self.cmds.append(dict(k="crackle", col=col, n=int(3 * env), len=95 * S, pts=self.body_pts()))
        self.burst("dust", (ax + random.uniform(-70, 70) * S, gy - 20 * S), 60 * dt * env, col, speed=90 * S, size=5 * S, life=1.2)
        for k_ in range(3):
            if int(t * 2.5) % 3 == k_ and ("r%d" % int(t * 2.5)) not in st["fired"]:
                st["fired"].add("r%d" % int(t * 2.5))
        ph = (t * 1.4) % 1
        self.cmds.append(dict(k="ring", c=(ax, gy), r=(40 + 330 * ph) * S, sq=.22, a=(1 - ph) * env, w=6, col=col))
        self.shake(2 * S * env)
        if u >= 1:
            self.shake(0)
            return True
        return False

    def fx_slam(self, st, t, now, dt):
        ch = self.app.ch
        S = ch.S
        ax, gy = self.anchor()
        col = st.get("col") or "orange"
        T1, T2, T3 = .5, 1.05, 2.1
        if t < T1:
            u = t / T1
            ch.set_expr("focused", .3)
            ch.custom = dict(lh=-70 * u, lk=100 * u, bend=20 * u, la=_A["overhead"], ra=_A["overhead"], fist=1)
            self.cmds.append(dict(k="aura", col=col, a=u * .6, r=12, S=S))
        elif t < T2:
            u = (t - T1) / (T2 - T1)
            ch.set_expr("kiai", .3)
            ch.custom = dict(lh=-50 + 40 * u, lk=70 - 40 * u, rh=-40 + 30 * u, rk=60 - 30 * u, bend=-4 + 26 * u,
                             air=.6 * math.sin(math.pi * min(1, u)), fist=1, la=_A["overhead"] if u < .75 else _A["ground"],
                             ra=_A["overhead"] if u < .75 else _A["ground"])
            self.cmds.append(dict(k="aura", col=col, a=.8, r=14, S=S))
            self.cmds.append(dict(k="speed", dir=0.0001, n=6, x=ax, y0=gy - 650 * S, y1=gy, a=.7))
        elif t < T3:
            u = (t - T2) / (T3 - T2)
            ch.set_expr("kiai" if u < .4 else "smug", .3)
            ch.custom = dict(lh=-45 * (1 - u), lk=85 * (1 - u), bend=34 * (1 - u), fist=1, la=_A["ground"], ra=_A["ground"])
            if "hit" not in st["fired"]:
                st["fired"].add("hit")
                self.burst("dust", (ax, gy), 44, "white", speed=420 * S, size=14 * S, life=1.0)
                self.burst("spark", (ax, gy), 30, col, speed=480 * S, size=7, life=.7)
            for k_ in range(3):
                r_ = (60 + 520 * clamp(u * (1.3 - k_ * .2), 0, 1)) * S
                self.cmds.append(dict(k="ring", c=(ax, gy), r=r_, sq=.18, a=(1 - u) * .9, w=8 - k_ * 2, col=col))
            for sgn in (-1, 1):
                self.cmds.append(dict(k="bolt", p0=(ax, gy), p1=(ax + sgn * 520 * S * clamp(u * 2, 0, 1), gy + 6 * S),
                                      col="orange", w=3 * S + 1, rough=.25, br=3))
            self.cmds.append(dict(k="flash", c=(ax, gy - 10 * S), r=240 * S, a=.55 * (1 - u) ** 2, col=col))
            self.shake(10 * S * (1 - u) ** 2)
            if u >= 1:
                self.shake(0)
                return True
        return False



# =========================================================================== story mode
# An interactive anime story starring Kiko. Told by your AI brain (or built-in stories when offline);
# you pick what happens, she acts it out with her moves, and battles use her special moves on a fake enemy.
STORY_PATH = os.path.join(os.path.expanduser("~"), ".kiko_story.json")
STORY_ACTS = ["lightning_cut", "heart_cut", "heart_punch", "blast", "aura", "slam", "kick", "punch", "spin", "bow",
              "wave", "clap", "jump", "run", "dance", "flip", "katana", "salute", "flex", "shrug", "faint", "cartwheel",
              "hula", "robot", "squat", "march", "pirouette", "lunge", "stretch"]
ACT_PHRASE = {"lightning_cut": "lightning dash cut", "heart_cut": "heart cut", "heart_punch": "heart punch",
              "blast": "blast", "aura": "power up", "slam": "ground slam"}
STORY_MAX = 12


def _C(t, go="self", act=None, dmg=0, bond=0, courage=0, item=None, defend=False, heal=False):
    return dict(t=t, go=go, act=act, dmg=dmg, bond=bond, courage=courage, item=item, defend=defend, heal=heal)


def _N(n, say, expr="cheerful", act=None, enemy=None, choices=(), end=False, win=None, lose=None):
    return dict(narration=n, say=say, expr=expr, act=act, enemy=enemy, choices=list(choices), end=end, win=win,
                lose=lose, item=None)


_ATTACKS = lambda: [_C("Lightning dash cut!", act="lightning_cut", dmg=1), _C("Heart-melting punch!", act="heart_punch", dmg=1),
                    _C("Big blast!", act="blast", dmg=2), _C("Guard and wait", defend=True)]
STORIES = {
    "star": dict(title="The Lost Star Key", start="a", nodes=dict(
        a=_N("A soft glow leaks out from behind your taskbar. Kiko tugs your sleeve: a tiny star-shaped keyhole is "
             "floating over your desktop, and the folders nearby are whispering.",
             "A keyhole made of starlight?! We HAVE to find its key!", "excited", "jump",
             choices=[_C("Follow the glowing trail", "b", act="run", courage=1), _C("Ask the whispering folders", "c", bond=1)]),
        b=_N("The trail leads into the Forest of Icons. A wide gap splits the path, and on the far side something shiny "
             "sparkles between the branches.", "Too wide to walk... but not too wide for me!", "proud",
             choices=[_C("Jump across together", "d", act="jump", courage=1), _C("Look for another way", "c", bond=1)]),
        c=_N("The folders murmur and point at an old shortcut leaning on a tree. It opens a tunnel under the gap, "
             "guarded by one very fluffy, very angry dust bunny.", "Awww, it's so fluffy! Can we be friends?", "love",
             choices=[_C("Share a snack with the bunny", "e", act="bow", bond=2, item="Dust bunny friend"),
                      _C("Scare it off with a loud kiai", "d", act="aura", courage=1)]),
        d=_N("On the far side, a cliff of tangled cables rises up. A sleepy Glitch Shadow is hugging the Star Key at the "
             "top, and it just woke up grumpy.", "Stay behind me! I'll handle this!", "angry",
             enemy=dict(name="Glitch Shadow", hp=3), choices=_ATTACKS(), win="f", lose="g"),
        e=_N("The bunny hops onto your shoulder and guides you through the tunnel. You pop out at the cliff just as the "
             "Glitch Shadow wakes, but it looks smaller and sleepier than expected.", "Together, we can do this!", "determined",
             enemy=dict(name="Sleepy Shadow", hp=2), choices=_ATTACKS(), win="f", lose="g"),
        f=_N("The shadow dissolves into a shower of sparkles, and the Star Key drops into Kiko's hands. The keyhole in "
             "the sky clicks open, and your desktop fills with tiny floating stars.", "We did it! Best partner ever!",
             "love", "spin", end=True),
        g=_N("The Glitch Shadow knocks Kiko down with a puff of static. She sits up, laughing and a little dizzy.",
             "Okay... round two! I'm not done yet!", "dizzy", choices=[_C("Try again", "d", heal=True)]),
    )),
    "cafe": dict(title="Rainy Day Cafe", start="a", nodes=dict(
        a=_N("Rain taps on your screen. Kiko has turned a corner of your desktop into a tiny cafe and tied an apron over "
             "her uniform. \"Customer number one!\" she grins.", "Welcome in! What would you like?", "cheerful", "wave",
             choices=[_C("Hot chocolate", "b", bond=1), _C("Strawberry cake", "c", bond=1), _C("Surprise me!", "d", courage=1)]),
        b=_N("She stirs with great ceremony, adds far too many marshmallows, and spills half. The mug lands in your hands "
             "anyway, warm and perfect.", "Perfect! ...Mostly perfect!", "shy",
             choices=[_C("Share it with her", "e", bond=2), _C("Tease her about the marshmallows", "d", bond=1)]),
        c=_N("The cake wobbles, tips, and Kiko catches it on a spoon with a ninja-like spin.", "Cake secured!", "proud",
             "spin", choices=[_C("Clap for her", "e", act="clap", bond=1), _C("Take a big bite", "e", bond=1)]),
        d=_N("Kiko vanishes into the kitchen. Crashes. Giggles. She returns with a mysterious plate that glows faintly pink.",
             "It's... a heart-shaped omelette? I think?", "wink",
             choices=[_C("Eat it bravely", "e", courage=1, item="Heart omelette"), _C("Ask what's in it", "e", bond=1)]),
        e=_N("The rain softens. Kiko sits beside you at the tiny counter, legs swinging, and you both watch droplets race "
             "down the screen.", "Days like this are my favourite.", "love",
             choices=[_C("Stay a little longer", "f", bond=1), _C("Dance in the rain", "f", act="dance", bond=1)]),
        f=_N("Kiko hangs a tiny sign on the door: \"Open every rainy day, for you.\" The cafe fades into a soft glow in the "
             "corner of your screen.", "Come back soon, okay?", "love", "bow", end=True),
    )),
}
STORY_GENRES = [("Adventure with battles", "adventure"), ("Cosy slice-of-life", "cosy"), ("Mystery", "mystery"),
                ("Magical girl", "magical girl"), ("Surprise me!", "surprise")]

STORY_SYSTEM = (
    "You are the game master of a cosy interactive anime story. The heroine is Kiko, an energetic, kind, funny girl; the "
    "player is her partner ('you'). Reply with ONLY one JSON object, no markdown, no extra text:\n"
    "{\"narration\":\"2-3 vivid sentences\",\"say\":\"one short line Kiko says out loud\",\"expr\":\"one of "
    + "|".join(AI_EXPRS) + "\",\"act\":\"one move Kiko performs now, one of "
    + "|".join(STORY_ACTS) + "|none\",\"enemy\":null,\"choices\":[{\"t\":\"short action, max 8 words\",\"act\":\"a move "
    "or none\",\"dmg\":0,\"stat\":\"bond|courage|none\"}],\"item\":null,\"end\":false}\n"
    "Rules: 2 to 4 choices, each clearly different. The story lasts about 12 scenes: build an arc and make the last scene "
    "(end true, choices empty) a warm, satisfying epilogue. Faithfully follow what the player chose or typed. Keep it "
    "friendly and kid-safe, funny and heartfelt, with anime flavour. To start a fight set enemy to {\"name\":\"...\","
    "\"hp\":2-4}; while an enemy is alive the choices must be attacks using her moves (lightning_cut, heart_cut, "
    "heart_punch, blast, slam, kick, punch; dmg 1, or 2 for the big ones) plus one defend choice with dmg 0; after the "
    "enemy is defeated or Kiko is beaten, continue the story with that outcome. Never write the player's reaction for "
    "them. Occasionally give a found item in item.")


def norm_scene(d):
    try:
        sc = dict(narration=str(d.get("narration") or d.get("text") or "...").strip()[:700],
                  say=str(d.get("say") or "").strip()[:200],
                  expr=d.get("expr") if d.get("expr") in EXPR else "cheerful", act=None, enemy=None, choices=[],
                  item=None, end=bool(d.get("end")), win=d.get("win"), lose=d.get("lose"))
        a = str(d.get("act") or "").lower().replace(" ", "_")
        sc["act"] = a if a in STORY_ACTS else None
        e = d.get("enemy")
        if isinstance(e, dict) and e.get("name"):
            sc["enemy"] = dict(name=str(e["name"])[:24], hp=int(clamp(float(e.get("hp", 3)), 1, 5)))
        for c in (d.get("choices") or [])[:4]:
            if isinstance(c, str):
                c = dict(t=c)
            t = str(c.get("t") or c.get("text") or "").strip()[:70]
            if not t:
                continue
            ca = str(c.get("act") or "").lower().replace(" ", "_")
            stat = c.get("stat")
            sc["choices"].append(dict(t=t, go=c.get("go", "self"), act=ca if ca in STORY_ACTS else None,
                                      dmg=int(clamp(float(c.get("dmg", 0) or 0), 0, 3)),
                                      bond=int(c.get("bond", 1 if stat == "bond" else 0)),
                                      courage=int(c.get("courage", 1 if stat == "courage" else 0)),
                                      item=c.get("item"), defend=bool(c.get("defend")) or ("guard" in t.lower() or "defend" in t.lower()),
                                      heal=bool(c.get("heal"))))
        if sc["end"]:
            sc["choices"] = []
        elif not sc["choices"]:
            sc["choices"] = [dict(t="Continue", go="self", act=None, dmg=0, bond=0, courage=0, item=None, defend=False, heal=False)]
        it = d.get("item")
        sc["item"] = str(it)[:30] if it else None
        return sc
    except Exception:
        return None


class StoryGame:
    def __init__(self, app, ui):
        self.app, self.ui = app, ui
        self.s = None
        self.busy = False
        self.q = queue.Queue()
        self.gen = 0

    # ---- starting / saving
    @staticmethod
    def saved():
        try:
            with open(STORY_PATH, encoding="utf-8") as f:
                s = json.load(f)
            return s if s and not s.get("ended") else None
        except Exception:
            return None

    def save(self):
        try:
            with open(STORY_PATH, "w", encoding="utf-8") as f:
                json.dump(self.s, f)
        except Exception:
            pass

    def ai_on(self):
        return self.app.cfg.get("brain") in ("claude", "ollama")

    def start(self, genre="adventure", idea=""):
        use_ai = self.ai_on()
        s = dict(genre=genre, idea=idea.strip(), n=0, bond=0, courage=0, hp=3, maxhp=3, items=[], log=[], enemy=None,
                 mode="ai" if use_ai else "offline", story=None, node=None, ended=False, scene=None)
        if not use_ai:
            s["story"] = "cafe" if genre in ("cosy",) else "star"
            s["node"] = STORIES[s["story"]]["start"]
        self.s = s
        self.app.story_active = True
        self.advance("The story begins.")

    def resume(self, s):
        self.s = s
        self.app.story_active = True
        self.busy = False
        self.present(s["scene"], resumed=True)

    # ---- getting the next scene
    def advance(self, event):
        s = self.s
        self.busy = True
        self.ui.busy("...the story continues...")
        if s["mode"] == "offline":
            story = STORIES[s["story"]]
            node = event if event in story["nodes"] else None
            if event == "The story begins.":
                node = story["start"]
            elif event in ("enemy_defeated", "player_defeated"):
                cur = story["nodes"][s["node"]]
                node = cur["win"] if event == "enemy_defeated" else cur["lose"]
            if node is None:
                node = s["node"]
            s["node"] = node
            self.ui.w.after(450, lambda: self.present(norm_scene(story["nodes"][node])))
            return
        self.gen += 1
        gen = self.gen
        summary = " | ".join(s["log"][-6:]) or "(nothing yet)"
        user = (f"Genre: {s['genre']}. Player's idea: {s['idea'] or 'none, be creative'}.\n"
                f"Stats: bond {s['bond']}, courage {s['courage']}, Kiko HP {s['hp']}/{s['maxhp']}. "
                f"Items: {', '.join(s['items']) or 'none'}.\n"
                f"Story so far: {summary}\nEvent: {event}\n"
                f"Write scene {s['n'] + 1} of about {STORY_MAX}."
                + (" This is the FINAL scene: end it with end true." if s["n"] + 1 >= STORY_MAX else ""))

        def work():
            try:
                out = self.app.mind.raw_llm(STORY_SYSTEM, [{"role": "user", "content": user}], 900, json_mode=True)
                m = re.search(r"\{.*\}", out, re.S)
                sc = norm_scene(json.loads(m.group(0))) if m else None
                if sc is None:
                    raise ValueError("no scene")
                self.q.put((gen, "scene", sc))
            except Exception as ex:
                self.q.put((gen, "err", str(ex)[:120]))
        threading.Thread(target=work, daemon=True).start()
        self.ui.w.after(200, self.poll)

    def poll(self):
        try:
            while True:
                gen, kind, val = self.q.get_nowait()
                if gen != self.gen:
                    continue
                if kind == "scene":
                    self.present(val)
                else:                                       # AI hiccup: carry on with a built-in story
                    s = self.s
                    self.ui.note("(My storytelling brain hiccuped: %s. I'll use a built-in story!)" % val)
                    s["mode"], s["story"] = "offline", "cafe" if s["genre"] == "cosy" else "star"
                    s["node"] = STORIES[s["story"]]["start"]
                    s["n"], s["enemy"] = 0, None
                    self.app.choreo.clear_enemy()
                    self.present(norm_scene(STORIES[s["story"]]["nodes"][s["node"]]))
                return
        except queue.Empty:
            pass
        if self.s and self.busy:
            self.ui.w.after(200, self.poll)

    # ---- showing a scene (and acting it out)
    def present(self, sc, resumed=False):
        s, app = self.s, self.app
        if sc is None:
            sc = norm_scene(dict(narration="The story pauses for a moment...", choices=["Continue"]))
        if s["mode"] == "ai" and s["n"] + 1 >= STORY_MAX and not sc["end"]:
            sc["end"], sc["choices"] = True, []
        if not resumed:
            s["n"] += 1
        s["scene"] = sc
        if sc.get("item") and sc["item"] not in s["items"] and not resumed:
            s["items"].append(sc["item"])
        ch = app.ch
        if sc["enemy"] and not s["enemy"]:
            s["enemy"] = dict(sc["enemy"], max=sc["enemy"]["hp"])
            app.choreo.spawn_enemy(sc["enemy"]["name"], sc["enemy"]["hp"])
        elif s["enemy"] and resumed:
            app.choreo.spawn_enemy(s["enemy"]["name"], s["enemy"]["hp"], maxhp=s["enemy"].get("max"))
        elif not sc["enemy"] and s["enemy"]:
            app.choreo.clear_enemy()
            s["enemy"] = None
        if not resumed:
            ch.asleep = False
            ch.set_expr(sc["expr"], 6.0)
            if sc["say"]:
                ch.say(sc["say"], sc["expr"], clamp(len(sc["say"]) / 14, 3, 8))
            if sc["act"]:
                self.perform(sc["act"])
        self.busy = False
        self.save()
        if sc["end"]:
            s["ended"] = True
            app.sfx.play("win")
            app.memory.data["stories_done"] = app.memory.data.get("stories_done", 0) + 1
            app.memory.dirty = True
            self.ui.show_end(sc, self.stats_text(), self.summary())
            try:
                os.remove(STORY_PATH)
            except OSError:
                pass
        else:
            self.ui.show_scene(sc, self.stats_text(), self.enemy_text())

    def perform(self, act):
        app = self.app
        phrase = ACT_PHRASE.get(act, act.replace("_", " "))
        steps = app.choreo.parse(phrase)
        if not steps:
            return
        if not app.choreo.ok3d():
            steps = [x for x in steps if x["kind"] == "act"]
        e = app.choreo.enemy
        for x in steps:
            if e and x["kind"] in ("fx", "clip", "act"):
                x["dir"] = e["d"]
        app.choreo.run(steps)

    # ---- player input
    def choose(self, i=None, free=None):
        if self.busy or not self.s or not self.s.get("scene"):
            return
        s, app = self.s, self.app
        sc = s["scene"]
        if free:
            ch = self.match_free(free, sc)
        else:
            if i is None or i >= len(sc["choices"]):
                return
            ch = sc["choices"][i]
        self.busy = True
        self.ui.busy("")
        self.ui.echo(ch["t"])
        app.sfx.play("choice")
        s["bond"] += ch.get("bond", 0)
        s["courage"] += ch.get("courage", 0)
        if ch.get("heal"):
            s["hp"] = s["maxhp"]
        if ch.get("item") and ch["item"] not in s["items"]:
            s["items"].append(ch["item"])
            self.ui.note("Got: %s" % ch["item"])
        s["log"].append("player: " + ch["t"])
        if s["enemy"] and not app.choreo.enemy_dead():
            app.choreo.pending_dmg = ch.get("dmg", 0)
        if ch.get("act"):
            self.perform(ch["act"])
        self.wait_act(ch)

    def match_free(self, text, sc):
        t = text.lower()
        if self.s["mode"] == "offline" and sc["choices"]:
            best, score = sc["choices"][0], 0.0
            for c in sc["choices"]:
                sim = difflib.SequenceMatcher(None, t, c["t"].lower()).ratio()
                words = set(re.findall(r"\w{4,}", t)) & set(re.findall(r"\w{4,}", c["t"].lower()))
                sim += .3 * len(words)
                if sim > score:
                    best, score = c, sim
            return dict(best, t=text[:70])
        steps = self.app.choreo.parse(t)
        dmg, act = 0, None
        if self.s["enemy"]:
            for x in steps:
                if x["kind"] == "fx":
                    dmg, act = 2 if x["name"] in ("blast", "slam") else 1, x["name"]
                elif x["kind"] == "clip" and x["clip"]["name"] in ("kick", "punch"):
                    dmg, act = 1, x["clip"]["name"]
        else:
            for x in steps:
                if x["kind"] == "fx":
                    act = x["name"]
                elif x["kind"] == "clip":
                    act = x["clip"]["name"]
                elif x["kind"] == "act" and x["name"] in STORY_ACTS:
                    act = x["name"]
        return dict(t=text[:70], go="self", act=act, dmg=dmg, bond=0, courage=0, item=None,
                    defend=bool(re.search(r"\b(guard|defend|block|dodge|wait)\b", t)), heal=False)

    # ---- after she has acted
    def wait_act(self, ch):
        ch_ = self.app.choreo
        if ch_.busy():
            self.ui.w.after(120, lambda: self.wait_act(ch))
            return
        if ch_.enemy and ch_.pending_dmg > 0 and not ch_.enemy["dead"]:
            ch_.late_hit()
        self.ui.w.after(450, lambda: self.after_act(ch))

    def after_act(self, ch):
        s, app = self.s, self.app
        e = app.choreo.enemy
        if e and e["dead"]:
            s["enemy"] = None
            s["log"].append("event: enemy defeated")
            app.ch.set_expr("excited", 3)
            app.ch.say(random.choice(["Got it!", "Victory!", "That's how it's done!"]), "excited", 2.5)
            self.ui.w.after(1500, self.after_win)
            return
        if e:
            s["enemy"]["hp"] = e["hp"]
            hit = random.random() < (0.12 if ch.get("defend") else 0.4)
            app.choreo.enemy_attack(hit)
            msg = "%s lunges..." % e["name"]
            if hit:
                s["hp"] -= 1
                msg += " and Kiko takes a hit!"
                app.ch.set_expr("dizzy", 2.5)
                app.ch.say(random.choice(["Ouch!", "Oof!", "That stings!"]), "dizzy", 2)
            else:
                msg += " but Kiko dodges!"
                app.ch.set_expr("smug", 2)
            self.ui.note(msg)
            if s["hp"] <= 0:
                s["log"].append("event: Kiko was beaten")
                self.ui.w.after(1300, lambda: (app.choreo.clear_enemy(), self.finish_defeat()))
                return
            self.busy = False
            self.save()
            self.ui.w.after(900, lambda: self.ui.show_scene(s["scene"], self.stats_text(), self.enemy_text(), again=True))
            return
        self.go_next(ch)

    def finish_defeat(self):
        self.s["enemy"] = None
        self.go_next(None, "player_defeated")

    def after_win(self):
        self.app.choreo.clear_enemy()
        self.go_next(None, "enemy_defeated")

    def go_next(self, ch, event=None):
        s = self.s
        if s["mode"] == "offline":
            if event:
                self.advance(event)
            else:
                go = ch.get("go", "self")
                self.advance(go if go in STORIES[s["story"]]["nodes"] else s["node"])
            return
        if event == "enemy_defeated":
            ev = "The enemy was defeated! Continue the story."
        elif event == "player_defeated":
            ev = "Kiko was beaten and fell. Continue the story (she recovers, no game over)."
        else:
            ev = "Player chose: " + (ch["t"] if ch else "continue")
        self.advance(ev)

    # ---- text helpers
    def stats_text(self):
        s = self.s
        hp = "♥" * max(0, s["hp"]) + "♡" * max(0, s["maxhp"] - s["hp"])
        return f"Bond {s['bond']}    Courage {s['courage']}    HP {hp}    Items: {', '.join(s['items']) or '-'}"

    def enemy_text(self):
        e = self.s.get("enemy")
        return "" if not e else f"{e['name']}   " + "◆" * max(0, e["hp"]) + "◇" * max(0, e.get("max", e["hp"]) - e["hp"])

    def summary(self):
        s = self.s
        b, c = s["bond"], s["courage"]
        tag = "a bond that nothing could break" if b >= c and b >= 3 else "courage that lit the whole sky" if c >= 3 else "a gentle, cosy friendship"
        return f"You and Kiko finished this story with {tag}.  Scenes: {s['n']}   Bond {b}   Courage {c}"

    def quit(self):
        self.gen += 1
        self.busy = False
        self.app.story_active = False
        self.app.choreo.clear_enemy()


class StoryWindow:
    BG, PANEL, PINK, TXT, DIM = "#1d1a2f", "#2a2646", "#ff8fb1", "#f3eefc", "#a79fc4"

    def __init__(self, app):
        self.app = app
        w = self.w = tk.Toplevel(app.root)
        w.title("Story time with Kiko")
        w.attributes("-topmost", True)
        w.configure(bg=self.BG)
        w.protocol("WM_DELETE_WINDOW", self.close)
        self.game = StoryGame(app, self)
        self.title = tk.Label(w, text="Story time", bg=self.BG, fg=self.PINK, font=(FONT, 14, "bold"), anchor="w")
        self.stats = tk.Label(w, text="", bg=self.BG, fg=self.DIM, font=(FONT, 9), anchor="w")
        self.enemy = tk.Label(w, text="", bg=self.BG, fg="#ff7a90", font=(FONT, 10, "bold"), anchor="w")
        self.text = tk.Text(w, width=62, height=10, wrap="word", bg=self.PANEL, fg=self.TXT, relief="flat",
                            font=(FONT, 11), padx=14, pady=10, state="disabled", cursor="arrow")
        self.text.tag_config("say", foreground=self.PINK, font=(FONT, 11, "italic"))
        self.text.tag_config("you", foreground="#8fd3ff", font=(FONT, 10, "bold"))
        self.text.tag_config("dim", foreground=self.DIM, font=(FONT, 9, "italic"))
        self.text.tag_config("big", foreground=self.PINK, font=(FONT, 13, "bold"))
        self.text.bind("<Button-1>", lambda e: self.skip())
        self.cf = tk.Frame(w, bg=self.BG)
        self.entry = tk.Entry(w, font=(FONT, 11), relief="flat", bg=self.PANEL, fg=self.TXT, insertbackground=self.TXT)
        self.entry.bind("<Return>", lambda e: self.free())
        self.do = tk.Button(w, text="Do it", command=self.free, bg=self.PINK, fg="white", relief="flat",
                            font=(FONT, 10, "bold"), activebackground="#ff6f9c")
        self.foot = tk.Label(w, text="Click the story text to skip the typing  •  keys 1-4 pick a choice",
                             bg=self.BG, fg=self.DIM, font=(FONT, 8), anchor="w")
        self.title.grid(row=0, column=0, columnspan=2, sticky="ew", padx=14, pady=(10, 0))
        self.stats.grid(row=1, column=0, columnspan=2, sticky="ew", padx=14)
        self.enemy.grid(row=2, column=0, columnspan=2, sticky="ew", padx=14)
        self.text.grid(row=3, column=0, columnspan=2, sticky="nsew", padx=12, pady=6)
        self.cf.grid(row=4, column=0, columnspan=2, sticky="ew", padx=12)
        self.entry.grid(row=5, column=0, sticky="ew", padx=(12, 4), pady=6, ipady=4)
        self.do.grid(row=5, column=1, sticky="ew", padx=(0, 12), pady=6)
        self.foot.grid(row=6, column=0, columnspan=2, sticky="ew", padx=12, pady=(0, 8))
        w.grid_columnconfigure(0, weight=1)
        w.grid_rowconfigure(3, weight=1)
        for k in "1234":
            w.bind(k, lambda e, n=int(k) - 1: self.hotkey(n))
        self.job, self.full, self.pending, self.ending, self.idx = None, "", None, False, 0
        self.place()
        self.menu_screen()

    def place(self):
        sw, sh = self.app.root.winfo_screenwidth(), self.app.root.winfo_screenheight()
        self.w.update_idletasks()
        self.w.geometry("+%d+%d" % (max(0, (sw - 640) // 2), max(0, sh - 640)))

    def show(self):
        self.w.deiconify()
        self.w.lift()

    def close(self):
        self.game.quit()
        self.w.withdraw()
        self.app.ch.set_expr("happy", 3)
        self.app.ch.say("That was fun! Let's play again soon~", "happy", 3)

    # ---- generic bits
    def clear_choices(self):
        for c in self.cf.winfo_children():
            c.destroy()

    def put(self, text, tag=None, clear=False):
        t = self.text
        t.configure(state="normal")
        if clear:
            t.delete("1.0", "end")
        t.insert("end", text, tag)
        t.configure(state="disabled")
        t.see("end")

    def btn(self, label, cmd, accent=False):
        b = tk.Button(self.cf, text=label, command=cmd, anchor="w", justify="left", wraplength=560, relief="flat",
                      bg=self.PINK if accent else "#3b3562", fg="white", activebackground="#5a4f96",
                      font=(FONT, 10, "bold" if accent else "normal"), padx=10, pady=5)
        b.pack(fill="x", pady=2)
        return b

    # ---- screens
    def menu_screen(self):
        self.game.gen += 1
        self.app.story_active = False
        self.app.choreo.clear_enemy()
        self.title.configure(text="Story time with Kiko")
        self.stats.configure(text="")
        self.enemy.configure(text="")
        self.clear_choices()
        ai = self.game.ai_on()
        self.put("Pick a kind of story. Kiko stars in it, you decide what happens, and she acts it out right on your "
                 "desktop - with her special moves in the fights!\n\n", "", clear=True)
        self.put(("Your AI brain will write the story live, so every game is different. Type your own idea below if you like."
                  if ai else "Your AI brain is off, so I'll use my built-in stories. (Turn on Ollama or Claude in the menu "
                             "and I'll invent a brand-new story every time!)"), "dim")
        self.pending = None
        sv = StoryGame.saved()
        if sv:
            self.btn("Continue my last story (scene %d)" % sv.get("n", 1), lambda: self.resume(sv), True)
        for label, genre in STORY_GENRES:
            self.btn(label, lambda g=genre: self.begin(g))
        self.foot.configure(text="Optional: type your own story idea first (e.g. 'Kiko and I escape a haunted school'), then pick a kind.")

    def begin(self, genre):
        idea = self.entry.get().strip()
        self.entry.delete(0, "end")
        self.title.configure(text="Story time with Kiko")
        self.clear_choices()
        self.put("", clear=True)
        self.game.start(genre, idea)

    def resume(self, sv):
        self.clear_choices()
        self.put("", clear=True)
        self.game.resume(sv)

    def busy(self, msg):
        self.clear_choices()
        if msg:
            self.put("\n" + msg + "\n", "dim")

    def echo(self, t):
        self.clear_choices()
        self.put("\n> " + t + "\n", "you")

    def note(self, t):
        self.put("\n" + t + "\n", "dim")

    def show_scene(self, sc, stats, enemy, again=False):
        self.stats.configure(text=stats)
        self.enemy.configure(text=enemy)
        self.title.configure(text=(STORIES.get(self.game.s.get("story"), {}).get("title") if self.game.s.get("story") else
                                   "Story: " + (self.game.s["idea"][:40] or self.game.s["genre"].capitalize())))
        self.clear_choices()
        if again:
            self.show_choices(sc)
            return
        self.put("\n" + "-" * 40 + "\n\n" if self.text.get("1.0", "end").strip() else "", "dim")
        self.full = sc["narration"]
        self.say_line = sc["say"]
        self.pending = sc
        self.type_out(0)

    def type_out(self, i):
        self.idx = i
        if i < len(self.full):
            self.put(self.full[i:i + 2])
            self.job = self.w.after(16, lambda: self.type_out(i + 2))
        else:
            self.job = None
            self.finish_text()

    def skip(self):
        if self.job:
            self.w.after_cancel(self.job)
            self.job = None
            self.put(self.full[self.idx:])
            if self.ending:
                self.end_tail()
            else:
                self.finish_text()

    def finish_text(self):
        sc = self.pending
        if not sc:
            return
        if self.say_line:
            self.put("\n\n%s: “%s”" % (NAME, self.say_line), "say")
        if sc.get("item"):
            self.put("\n★ Found: %s" % sc["item"], "dim")
        self.put("\n")
        self.pending = None
        if sc["enemy"]:
            self.put("\nA wild %s appears!\n" % sc["enemy"]["name"], "big")
        self.show_choices(sc)

    def show_choices(self, sc):
        self.clear_choices()
        self.choice_list = sc["choices"]
        for i, c in enumerate(sc["choices"]):
            tag = ""
            if c.get("dmg"):
                tag = "   [attack %s]" % ("◆" * c["dmg"])
            self.btn("%d.  %s%s" % (i + 1, c["t"], tag), lambda n=i: self.game.choose(n))
        self.entry.focus_set()

    def hotkey(self, n):
        if self.w.focus_get() is self.entry:
            return
        if getattr(self, "choice_list", None) and n < len(self.choice_list) and not self.game.busy:
            self.game.choose(n)

    def free(self):
        t = self.entry.get().strip()
        if not t or self.game.busy:
            return
        self.entry.delete(0, "end")
        if self.game.s and self.game.s.get("scene") and not self.pending and not self.game.s["ended"]:
            self.game.choose(free=t)

    def show_end(self, sc, stats, summary):
        self.stats.configure(text=stats)
        self.enemy.configure(text="")
        self.full, self.say_line, self.summary = sc["narration"], sc["say"], summary
        self.pending, self.ending = None, True
        self.clear_choices()
        self.put("\n" + "-" * 40 + "\n\n", "dim")
        self.type_out_end(0)

    def type_out_end(self, i):
        self.idx = i
        if i < len(self.full):
            self.put(self.full[i:i + 2])
            self.job = self.w.after(16, lambda: self.type_out_end(i + 2))
            return
        self.job = None
        self.end_tail()

    def end_tail(self):
        self.ending = False
        if self.say_line:
            self.put("\n\n%s: \u201c%s\u201d" % (NAME, self.say_line), "say")
        self.put("\n\n\u2605  THE END  \u2605\n", "big")
        self.put(self.summary + "\n", "dim")
        self.clear_choices()
        self.btn("Play another story", self.menu_screen, True)
        self.btn("Close", self.close)


class App:
    def __init__(self):
        self.cfg = load_settings()
        self.root = tk.Tk()
        self.root.title(f"{NAME} Desktop Mascot")
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        bg = "#fdf3ff"
        gfx = "classic" if "--classic" in sys.argv else "auto" if "--3d" in sys.argv else self.cfg.get("gfx", "auto")
        self.smooth = HAVE_PIL and gfx != "classic"          # anti-aliased, soft-shaded drawing (needs Pillow)
        self.layered = self.smooth and WIN and "--keyed" not in sys.argv
        self.presenter = None
        self.gfx_fail = 0
        if WIN:
            bg = KEY
            self.root.config(bg=KEY)
            if not self.layered:
                self.root.attributes("-transparentcolor", KEY)
        elif MAC:
            try:
                self.root.attributes("-transparent", True)
                self.root.config(bg="systemTransparent")
                bg = "systemTransparent"
            except tk.TclError:
                pass
        self.c = tk.Canvas(self.root, bg=bg, highlightthickness=0, bd=0)
        self.c.pack(fill="both", expand=True)
        self.root.update_idletasks()
        self.own_hwnd = None
        if WIN:
            try:
                self.own_hwnd = user32.GetAncestor(int(self.root.wm_frame(), 16), 2)
            except Exception:
                pass

        self.voice = Voice()
        self.voice.enabled = bool(self.cfg["voice"])
        self.voice.gender = self.cfg.get("voice_gender", "female")
        if self.layered:
            try:
                self.presenter = LayeredPresenter(self.root)
            except Exception:
                self.layered = False
                self.root.attributes("-transparentcolor", KEY)
        if self.smooth and not self.presenter:
            try:
                self.presenter = KeyedPresenter(self.c)
            except Exception:
                self.smooth = False
        self.is3d, self.err3d = False, None
        want3d = ("--3d" in sys.argv or self.cfg.get("body") == "3d") and "--2d" not in sys.argv \
            and "--classic" not in sys.argv
        if want3d:
            try:
                if kiko3d is None:
                    raise RuntimeError("kiko3d.py isn't next to kiko_mascot.py, or numpy is missing "
                                       "(pip install numpy pillow). " + (KIKO3D_ERR or ""))
                if not (self.smooth and self.presenter):
                    raise RuntimeError("The 3D body needs Pillow (pip install pillow) and Smooth graphics.")
                rend = kiko3d.Renderer()
                print("3D graphics:", rend.info)
                if WIN and re.search(r"intel", rend.info, re.I):
                    print("Tip: if your PC also has an NVIDIA/AMD card, run  python kiko_mascot.py --use-gpu  "
                          "once, then start me again.")
                if re.search(r"llvmpipe|software|microsoft|gdi generic|swrast", rend.info, re.I):
                    self.err3d = ("My 3D is running on software (CPU) rendering, not your GPU, so I'll be slow. "
                                  "Windows Settings > System > Display > Graphics: add python.exe and set "
                                  "High performance, and update your graphics driver.")
                model, path = None, self.cfg.get("vrm") or ""
                if path:
                    try:
                        model = kiko3d.load(path)
                    except Exception as e:
                        self.err3d = "I couldn't open that VRM model, so I'm using my built-in doll. (%s)" % e
                self.ch = Character3D(Surface3D(), self.voice, rend, model)
                self.ch.vrm_path = path if model is not None else None
                self.is3d = True
            except Exception as e:
                self.err3d = "My 3D body didn't start, so I'm in 2D. (%s)" % str(e)[:260]
                print("3D did not start:", e)
        if not self.is3d:
            self.ch = Character(PILSurface() if self.smooth else TkSurface(self.c), self.voice)
        if isinstance(self.cfg.get("outfit"), dict):
            self.ch.outfit = dict(BASE_OUTFIT, **self.cfg["outfit"])
        self.ch.dress_weather = bool(self.cfg.get("dress_weather", True))
        self.vault = None
        self.next_outfit_comment = 0.0
        self.plats, self.blockers, self.perch = [], [], False
        try:
            self.ch.S = clamp(float(self.cfg.get("scale", 0.6)), 0.3, 1.6)
        except (TypeError, ValueError):
            self.ch.S = 0.6
        self.bubble = BubbleWindow(self.root)
        self.bubble.on_hide = self.bubble_clicked
        self.items = []
        self.held_item = None
        self.mode_until = 0.0
        self.hold_until = 0.0              # while she's doing what you asked, don't sit down because you're typing
        self.air_power = 1.0
        self.story_active = False
        self.story = None
        self.sfx = SFX(self)
        self.choreo = Choreo(self)
        self.nap_until = 0.0
        self.walk_target = None
        self.view = None
        self.memory = Memory()
        self.mind = Brain(self)
        self.weatherp = WeatherProbe(self.cfg)
        self.chat = None
        self.pending_learn = None
        self.ai_q = queue.Queue()
        self.next_mem_save = time.time() + 60

        now = time.time()
        # physics state in screen pixels: (x, y) is her hip
        wl, wt, wr, wb = work_area_at(self.root.winfo_screenwidth() // 2, self.root.winfo_screenheight() // 2,
                                      self.root)
        S = self.ch.S
        sx = self.cfg.get("x")
        if not isinstance(sx, (int, float)) or not (wl < sx < wr):
            sx = wr - 180 * S
        self.x, self.y = float(sx), float(wt + 60)
        self.vx = self.vy = 0.0
        self.state = "fall"            # ground / fall / held
        self.ch.mode = "fall"
        self.platform = None
        self.fg_plat = None
        self.next_action = now + 6
        self.walk_until = 0.0
        self.jump_target = None
        self.pending_air = None
        self.last_win_poll = 0.0
        self.guard_cool = 0.0
        self.drag_hist = []
        self.wall_cool = 0.0
        self.last_geom = None

        self.press = None
        self.last_double = 0.0
        self.pokes = []
        self.pets = 0
        self.pet_cooldown = 0.0
        self.hover_pet = 0.0
        self.last_move = None
        self.last_hover_react = 0.0
        self.sleepy_said = False
        self.last_comment = {}
        self.next_fidget = now + 15
        self.next_chatter = now + random.uniform(240, 420)
        self.next_petals = now + random.uniform(60, 200)
        self.last_pointer, self.last_pointer_t = None, now
        self.last_tick_input = last_input_tick()
        self.keys = []
        self.type_start = 0.0
        self.type_cool = 0.0
        self.next_type_cheer = 0.0
        self.last_t = now

        self.apply_size()
        self.build_menu()
        c = self.c
        c.bind("<ButtonPress-1>", self.on_press)
        c.bind("<B1-Motion>", self.on_drag)
        c.bind("<ButtonRelease-1>", self.on_release)
        c.bind("<Double-Button-1>", self.on_double)
        c.bind("<Motion>", self.on_move)
        c.bind("<Enter>", self.on_enter)
        c.bind("<Button-3>", self.show_menu)
        c.bind("<Control-MouseWheel>", self.on_wheel)
        c.bind("<Control-Button-4>", self.on_wheel)
        c.bind("<Control-Button-5>", self.on_wheel)
        if MAC:
            c.bind("<Button-2>", self.show_menu)
            c.bind("<Control-Button-1>", self.show_menu)

        self.probe = Probe()
        self.probe.start()
        self.weatherp.start()
        self.root.after(1200, self.greet)
        if self.err3d:
            self.root.after(6000, lambda: self.ch.say(self.err3d, "sad", 9, speak=False))
        self.root.after(6000, self.weather_loop)
        self.root.after(3000, self.activity_loop)
        self.tick()

    # ---------------- window placement
    def apply_size(self):
        self.view = None
        self.last_geom = None
        self.place()

    def place(self):
        S = self.ch.S
        key = self.ch.view_key()
        vw, vh, ox, oy = VIEWS[key]
        if key != self.view:
            self.view = key
            self.W, self.H = int(vw * S), int(vh * S)
            self.c.config(width=self.W, height=self.H)
            if self.smooth:
                self.ch.surf.resize(self.W, self.H)
            self.last_geom = None
        g = (int(self.x - (160 + ox) * S), int(self.y - (HIP_Y + oy) * S))
        if g != self.last_geom:
            self.last_geom = g
            self.root.geometry(f"{self.W}x{self.H}+{g[0]}+{g[1]}")

    def gfx_fallback(self):
        """The smooth picture couldn't be shown: step down to a simpler way of drawing."""
        if self.layered:
            self.layered = False
            try:
                pr = self.presenter
                pr.u.SetWindowLongW(pr.hwnd, -20, pr.u.GetWindowLongW(pr.hwnd, -20) & ~0x00080000)
                self.root.attributes("-transparentcolor", KEY)
                self.presenter = KeyedPresenter(self.c)
                self.gfx_fail = 0
                return
            except Exception:
                pass
        if self.is3d:                                         # no way to show a 3D picture: restart as 2D
            self.cfg["body"] = "2d"
            self.presenter = None
            self.restart(("--2d",))
            return
        self.smooth, self.presenter = False, None
        try:
            if WIN:
                self.root.attributes("-transparentcolor", KEY)
            self.c.delete("all")
        except Exception:
            pass
        self.ch.surf = TkSurface(self.c)
        self.ch.tint_lines = False

    def restart(self, extra=()):
        """Start a fresh copy of the app with the new settings and close this one."""
        self.save()
        try:
            args = [a for a in sys.argv if a not in ("--3d", "--2d")]
            subprocess.Popen([sys.executable] + args + list(extra))
            self.root.after(400, self.quit)
        except Exception:
            self.ch.say("Okay! Close me and start me again to see the change~", "wink", 5)

    def set_body(self, kind, vrm=None):
        self.cfg["body"] = kind
        if vrm is not None:
            self.cfg["vrm"] = vrm
        if kind == "3d" and kiko3d is None:
            self.body_var.set("2d")
            self.cfg["body"] = "2d"
            self.ch.say("I need the file kiko3d.py next to kiko_mascot.py, and 'pip install numpy pillow', "
                        "for my 3D body!", "sad", 8, speak=False)
            return
        self.ch.say("One moment, changing bodies...", "excited", 2)
        self.root.after(900, self.restart)

    def choose_vrm(self):
        from tkinter import filedialog
        path = filedialog.askopenfilename(title="Choose a VRM character", filetypes=[("VRM model", "*.vrm"),
                                                                                    ("GLB model", "*.glb")])
        if not path:
            return
        if kiko3d is not None:
            try:
                kiko3d.load(path)
            except Exception as e:
                self.ch.say("I can't use that file: %s" % e, "sad", 8, speak=False)
                return
        self.set_body("3d", vrm=path)

    def set_voice_gender(self):
        self.voice.gender = self.vg_var.get()
        self.save()
        self.voice.enabled = True
        self.voice_var.set(True)
        self.ch.say({"female": "Back to my girly voice~", "male": "Okay, I'll talk like a guy.",
                     "deep": "Now I sound like a hero. Hmph."}[self.voice.gender], "proud", 3)

    def set_gfx(self):
        self.cfg["gfx"] = self.gfx_var.get()
        self.save()
        self.ch.say("Okay! Close me and start me again to see the change~", "wink", 4)

    def screen_of(self, cx, cy):
        """character-space point (after pose transforms) -> screen pixels"""
        S = self.ch.S
        return self.x + (cx - 160) * S, self.y + (cy - HIP_Y) * S

    def save(self):
        try:
            self.cfg.update(voice=self.voice.enabled, voice_gender=self.voice.gender, talkative=self.talk_var.get(),
                            wander=self.wander_var.get(), climb=self.climb_var.get(), x=int(self.x),
                            sfx=self.sfx_var.get(), sfx_vol=self.sfxvol_var.get(),
                            scale=round(self.ch.S, 3), outfit=self.ch.outfit, dress_weather=self.ch.dress_weather)
            with open(SETTINGS_PATH, "w", encoding="utf-8") as f:
                json.dump(self.cfg, f)
        except Exception:
            pass

    def build_menu(self):
        m = tk.Menu(self.root, tearoff=0)
        m.add_command(label="💬 Talk to Kiko  (double-click her)", command=self.open_chat)
        m.add_separator()
        m.add_command(label="\U0001f457 Wardrobe vault...", command=self.open_vault)
        om = tk.Menu(m, tearoff=0)
        for n in SETS:
            om.add_command(label=n, command=lambda n=n: self.wear_set(n))
        om.add_separator()
        om.add_command(label="Random outfit", command=self.random_outfit)
        m.add_cascade(label="Outfit sets", menu=om)
        self.wmode_var = tk.StringVar(value=self.cfg.get("weather_mode", "auto"))
        wm = tk.Menu(m, tearoff=0)
        for val, lab in (("auto", "Auto (live weather)"), ("normal", "Normal clothes"), ("hot", "Hot - summer"),
                         ("cold", "Cold - winter"), ("rain", "Rainy - umbrella"), ("snow", "Snowy")):
            wm.add_radiobutton(label=lab, variable=self.wmode_var, value=val, command=self.set_weather_mode)
        wm.add_separator()
        wm.add_command(label="Set my city...", command=self.ask_city)
        wm.add_command(label="Check the weather now", command=self.check_weather_now)
        m.add_cascade(label="Weather clothes", menu=wm)
        self.size_var = tk.StringVar(value=next((n for n, v in SIZES.items() if abs(v - self.ch.S) < .01), ""))
        sm = tk.Menu(m, tearoff=0)
        for n in SIZES:
            sm.add_radiobutton(label=n, variable=self.size_var, value=n, command=lambda n=n: self.set_size(n))
        sm.add_separator()
        sm.add_command(label="Bigger  (Ctrl + scroll up)", command=lambda: self.set_scale(self.ch.S * 1.12))
        sm.add_command(label="Smaller (Ctrl + scroll down)", command=lambda: self.set_scale(self.ch.S / 1.12))
        m.add_cascade(label="Size", menu=sm)
        em = tk.Menu(m, tearoff=0)
        for n in EXPR:
            if n not in ("idle", "sleeping", "falling", "typing"):
                em.add_command(label=n.capitalize(), command=lambda n=n: self.ch.set_expr(n, 4))
        m.add_cascade(label="Make a face", menu=em)
        self.body_var = tk.StringVar(value="3d" if self.is3d else "2d")
        b3 = tk.Menu(m, tearoff=0)
        b3.add_radiobutton(label="2D drawn Kiko (wardrobe, weather clothes)", variable=self.body_var, value="2d",
                           command=lambda: self.set_body("2d"))
        b3.add_radiobutton(label="3D body", variable=self.body_var, value="3d", command=lambda: self.set_body("3d"))
        b3.add_separator()
        b3.add_command(label="Choose my 3D model (.vrm file)...", command=self.choose_vrm)
        b3.add_command(label="Use the built-in 3D doll", command=lambda: self.set_body("3d", vrm=""))
        m.add_cascade(label="Body: 2D / 3D", menu=b3)
        self.gfx_var = tk.StringVar(value="classic" if self.cfg.get("gfx") == "classic" else "auto")
        gm = tk.Menu(m, tearoff=0)
        gm.add_radiobutton(label="Smooth (needs Pillow)" + ("" if HAVE_PIL else " - not installed"),
                           variable=self.gfx_var, value="auto", command=self.set_gfx)
        gm.add_radiobutton(label="Classic (simple, lightest)", variable=self.gfx_var, value="classic",
                           command=self.set_gfx)
        m.add_cascade(label="Graphics", menu=gm)
        am = tk.Menu(m, tearoff=0)
        for lab, act in (("Katana practice", "katana"), ("Run!", "run"), ("Jump", "jump"), ("Backflip", "flip"),
                         ("Cartwheel", "cartwheel"), ("Swim", "swim"), ("Push-ups", "pushup"),
                         ("Stretch", "stretch")):
            am.add_command(label=lab, command=lambda a=act: self.trick(a))
        m.add_cascade(label="Action moves", menu=am)
        spm = tk.Menu(m, tearoff=0)
        for lab, act in (("Lightning dash cut", "lightning_cut"), ("Heart-melting cut", "heart_cut"),
                         ("Heart-melting punch", "heart_punch"), ("Big blast", "blast"), ("Power-up aura", "aura"),
                         ("Ground slam", "slam")):
            spm.add_command(label=lab, command=lambda a=act: self.trick(a))
        m.add_cascade(label="Special moves (3D)", menu=spm)
        m.add_command(label="Story mode (play a story with me)...", command=self.open_story)
        tm = tk.Menu(m, tearoff=0)
        tm.add_command(label="Dance!", command=lambda: self.trick("dance"))
        tm.add_command(label="Crawl around", command=lambda: self.trick("crawl"))
        tm.add_command(label="Lie down / nap", command=lambda: self.trick("nap"))
        tm.add_command(label="Play with her hair", command=lambda: self.trick("twirl"))
        tm.add_command(label="Blow-dry her hair", command=lambda: self.trick("dryer"))
        tm.add_separator()
        tm.add_command(label="Sit down / Stand up", command=self.toggle_sit)
        tm.add_command(label="Throw a paper plane", command=self.throw_plane)
        if WIN:
            tm.add_command(label="Hop onto my window", command=lambda: self.try_hop_on(force=True))
            tm.add_command(label="Come down to the taskbar", command=self.hop_down)
        tm.add_command(label="Cherry petals", command=lambda: setattr(self.ch, "petals_until", time.time() + 15))
        m.add_cascade(label="Tricks", menu=tm)
        self.brain_var = tk.StringVar(value=self.cfg.get("brain", "offline"))
        bm = tk.Menu(m, tearoff=0)
        bm.add_radiobutton(label="Offline (math, memory, teach me)", variable=self.brain_var, value="offline",
                           command=self.set_brain)
        bm.add_radiobutton(label="Claude AI (needs API key)", variable=self.brain_var, value="claude",
                           command=self.set_brain)
        bm.add_radiobutton(label="Ollama (free, runs on this PC)", variable=self.brain_var, value="ollama",
                           command=self.set_brain)
        bm.add_separator()
        bm.add_command(label="Set Claude API key...", command=self.ask_api_key)
        bm.add_command(label="Set Ollama model...", command=self.ask_ollama_model)
        bm.add_separator()
        bm.add_command(label="What do you know about me?", command=self.tell_memory)
        bm.add_command(label="Forget everything...", command=self.forget_all)
        m.add_cascade(label="Brain & memory", menu=bm)
        m.add_separator()
        self.voice_var = tk.BooleanVar(value=self.voice.enabled)
        m.add_checkbutton(label="Voice" if self.voice.available else "Voice (no speech engine found)",
                          variable=self.voice_var, command=self.toggle_voice)
        self.vg_var = tk.StringVar(value=self.voice.gender)
        vgm = tk.Menu(m, tearoff=0)
        for lab, val in (("Girl voice", "female"), ("Boy voice", "male"), ("Deep manly voice", "deep")):
            vgm.add_radiobutton(label=lab, variable=self.vg_var, value=val, command=self.set_voice_gender)
        m.add_cascade(label="Voice style", menu=vgm)
        self.talk_var = tk.BooleanVar(value=bool(self.cfg["talkative"]))
        m.add_checkbutton(label="Talk on her own", variable=self.talk_var, command=self.save)
        self.sfx_var = tk.BooleanVar(value=bool(self.cfg.get("sfx", True)))
        m.add_checkbutton(label="Sound effects" if _np is not None else "Sound effects (needs numpy)",
                          variable=self.sfx_var, command=self.save)
        self.sfxvol_var = tk.DoubleVar(value=float(self.cfg.get("sfx_vol", .7)))
        vm = tk.Menu(m, tearoff=0)
        for lab, v in (("Quiet", .35), ("Normal", .7), ("Loud", 1.0)):
            vm.add_radiobutton(label=lab, variable=self.sfxvol_var, value=v, command=self.set_sfx_vol)
        m.add_cascade(label="Effect volume", menu=vm)
        self.wander_var = tk.BooleanVar(value=bool(self.cfg["wander"]))
        m.add_checkbutton(label="Walk around on her own", variable=self.wander_var, command=self.save)
        self.climb_var = tk.BooleanVar(value=bool(self.cfg["climb"]) and WIN)
        if WIN:
            m.add_checkbutton(label="Sit on my windows", variable=self.climb_var, command=self.save)
        m.add_separator()
        m.add_command(label="Say something", command=self.chatter)
        m.add_command(label="Random outfit", command=self.random_outfit)
        m.add_separator()
        m.add_command(label="Quit", command=self.quit)
        self.menu = m

    def show_menu(self, e):
        try:
            self.menu.tk_popup(e.x_root, e.y_root)
        finally:
            self.menu.grab_release()

    def set_size(self, n):
        self.set_scale(SIZES[n])
        self.size_var.set(n)

    def set_scale(self, v):
        v = clamp(v, 0.3, 1.6)
        self.ch.S = v
        self.size_var.set(next((n for n, s in SIZES.items() if abs(s - v) < .01), ""))
        self.apply_size()
        if self.state == "ground" and self.platform:
            self.y = self.target_y()
        self.save()

    def on_wheel(self, e):
        up = (getattr(e, "delta", 0) or 0) > 0 or getattr(e, "num", 0) == 4
        self.set_scale(self.ch.S * (1.06 if up else 1 / 1.06))

    def set_sfx_vol(self):
        self.save()
        self.sfx.play("punch")

    def toggle_voice(self):
        self.voice.enabled = self.voice_var.get()
        if not self.voice.enabled:
            self.voice.stop()
        self.save()

    def quit(self):
        self.return_all_items()
        self.save()
        self.memory.save()
        self.voice.stop()
        self.root.destroy()

    # ---------------- talking
    def greet(self):
        h = time.localtime().tm_hour
        key = "morning" if 5 <= h < 12 else "afternoon" if h < 17 else "evening" if h < 22 else "night"
        mem = self.memory
        name = mem.data.get("name")
        lvl = mem.level()
        away = mem.days_away()
        if lvl < 0:
            self.ch.react("pout", ["Oh... it's you. Hmph. Be nicer to me today, okay?"], 3)
        elif away >= 2:
            self.ch.react("adore" if lvl >= 2 else "happy",
                          [f"Welcome back{', ' + name if name else ''}! It's been {away} days... I missed you!"], 3.5)
        else:
            line = random.choice(GREET[key])
            if name:
                line = line.replace("!", f", {name}!", 1) if "!" in line else line
            self.ch.react("love" if lvl >= 3 else "happy", [line], 3)

    def chatter(self):
        h = time.localtime().tm_hour
        if h >= 23 or h < 4:
            self.ch.react("sleepy", NIGHT, 3)
            return
        line = random.choice(RANDOM)
        expr = next((v for k, v in RANDOM_EXPR.items() if line.startswith(k)), "cheerful")
        self.ch.react(expr, [line], 3)

    def wake(self):
        self.ch.asleep = False
        self.sleepy_said = False
        self.nap_until = 0.0
        if self.ch.mode in ("lie", "sit") and self.state == "ground":
            self.ch.mode = "stand"
        self.ch.react("surprised", WAKE, 2.5)

    # ---------------- platforms: the taskbar ("floor") and the top edge of your active window
    def floor(self):
        wl, wt, wr, wb = work_area_at(self.x, self.y, self.root)
        return dict(kind="floor", y=wb, x0=wl, x1=wr, hwnd=None)

    def scan_windows(self):
        """Every normal window on screen, top-most first. Returns platforms (window top edges)."""
        if not WIN:
            return []
        hs = []
        cb = WNDENUMPROC(lambda h, l: hs.append(h) or True)
        user32.EnumWindows(cb, 0)
        mypid = os.getpid()
        blockers, plats = [], []
        S = self.ch.S
        for h in hs:
            try:
                if not user32.IsWindowVisible(h) or user32.IsIconic(h):
                    continue
                pid = wintypes.DWORD()
                user32.GetWindowThreadProcessId(h, ctypes.byref(pid))
                if pid.value == mypid:
                    continue
                ex = user32.GetWindowLongW(h, -20)
                if ex & 0x80 or ex & 0x08000000:          # tool windows / never-active overlays
                    continue
                if dwmapi:
                    cloaked = wintypes.DWORD()
                    if dwmapi.DwmGetWindowAttribute(h, 14, ctypes.byref(cloaked), 4) == 0 and cloaked.value:
                        continue
                if _class_name(h) in BAD_CLASSES or user32.GetWindowTextLengthW(h) == 0:
                    continue
                r = window_rect(h)
                if not r or r[2] - r[0] < 120 or r[3] - r[1] < 80:
                    continue
                z = len(blockers)
                blockers.append(r)
                if user32.IsZoomed(h):
                    continue
                l, t, rr, b = r
                wl, wt, wr, wb = work_area_at((l + rr) / 2, t + 5, self.root)
                if rr - l < 200 * S or t < wt + 30 or t > wb - 60:
                    continue
                plats.append(dict(kind="window", y=t, x0=l + 30 * S, x1=rr - 30 * S, hwnd=h, rect=r, z=z))
            except Exception:
                continue
        self.blockers = blockers
        return plats

    def occluded(self, p, x):
        """Is this spot on the window's top edge hidden under another window?"""
        for (l, t, r, b) in self.blockers[:p.get("z", 0)]:
            if l <= x <= r and t <= p["y"] - 3 <= b:
                return True
        return False

    def poll_windows(self, now):
        self.last_win_poll = now
        if not WIN:
            return
        try:
            self.plats = self.scan_windows() if self.climb_var.get() else []
            fg = user32.GetAncestor(user32.GetForegroundWindow(), 2)
        except Exception:
            self.plats, fg = [], None
        self.fg_plat = next((p for p in self.plats if p["hwnd"] == fg), None)
        p = self.platform
        if self.state == "ground" and p and p["kind"] == "window":
            np_ = next((q for q in self.plats if q["hwnd"] == p["hwnd"]), None)
            if not np_:
                self.fall_off(SEAT_GONE)
                return
            dx, dy = np_["rect"][0] - p["rect"][0], np_["rect"][1] - p["rect"][1]
            if dx or dy:
                self.x += dx
                self.y += dy
                S = self.ch.S
                self.ch.wvx, self.ch.wvy = clamp(dx * 8 / S, -900, 900), clamp(dy * 8 / S, -900, 900)
            self.platform = np_

    def target_y(self):
        return self.platform["y"] - self.ch.ground_off() * self.ch.S

    def land(self, plat, speed):
        now = time.time()
        self.state = "ground"
        self.platform = plat
        self.ch.mode = "stand"
        self.ch.flung = False
        self.y = plat["y"] - FOOT * self.ch.S
        self.vx = self.vy = 0
        self.next_action = now + random.uniform(4, 9)
        self.ch.squash = clamp(speed / 1400, .35, 1.0)        # squash on touchdown
        if self.ch.air:                                       # a jump / flip she did on purpose
            self.ch.air = None
            self.jump_target = None
            self.next_action = now + random.uniform(2, 5)
            return
        if self.jump_target:
            self.jump_target = None
            if plat["kind"] == "window":
                if self.perch:
                    self.ch.mode = "sit"
                    self.y = self.target_y()
                    self.ch.react("smug", ["I'm sitting on your close button~ Try closing it now!",
                                           "This X is mine now. Hehe~"], 3)
                    self.next_action = now + random.uniform(15, 25)
                else:
                    self.ch.react("cheerful", HOP_ON, 2.5)
                    self.next_action = now + random.uniform(1.5, 3)
                self.perch = False
            return
        if speed > 1700:
            self.ch.react("dizzy", LAND_HARD, 3)
        elif speed > 600:
            self.ch.react("proud", LAND_SOFT, 2.2)

    def fall_off(self, lines=None):
        self.state = "fall"
        self.ch.mode = "fall"
        self.platform = None
        self.vx, self.vy = random.uniform(-80, 80), -150
        if lines:
            self.ch.react("shock", lines, 1.5)

    def jump_to(self, tx, floor_y, plat_hint=None):
        S = self.ch.S
        T = 0.75
        feet = self.y + FOOT * S
        self.vx = (tx - self.x) / T
        self.vy = min((floor_y - 30 * S - feet - 0.5 * GRAVITY * T * T) / T, -500)
        self.state = "fall"
        self.ch.mode = "fall"
        self.platform = None
        self.jump_target = plat_hint
        self.ch.flung = True
        self.ch.set_expr("excited", 0.8)

    def try_hop_on(self, force=False):
        if not WIN or self.state != "ground":
            return False
        S = self.ch.S
        cands = [p for p in ([self.fg_plat] if self.fg_plat else []) + self.plats
                 if not (self.platform and self.platform.get("hwnd") == p["hwnd"])]
        for p in cands:
            perch = random.random() < .4
            xs = [p["x1"] - 40 * S] if perch else [clamp(self.x, p["x0"], p["x1"])] if force else \
                [random.uniform(p["x0"], p["x1"]) for _ in range(4)]
            for x in xs:
                if not self.occluded(p, x):
                    self.perch = perch
                    self.jump_to(x, p["y"], p)
                    return True
        if force:
            self.ch.react("think", ["I can't find a window to climb on... un-maximize one (Win + Down arrow) "
                                    "so its top edge is lower on the screen!"], 5)
        return False

    def hop_down(self):
        if self.state != "ground" or not self.platform or self.platform["kind"] != "window":
            return
        f = self.floor()
        self.ch.say(HOP_DOWN, "happy", 2)
        self.jump_to(clamp(self.x + random.uniform(-150, 150), f["x0"] + 80, f["x1"] - 80), f["y"])

    def toggle_sit(self):
        if self.state != "ground":
            return
        self.ch.mode = "stand" if self.ch.mode == "sit" else "sit"
        self.next_action = time.time() + random.uniform(8, 15)

    def throw_plane(self):
        if self.state != "ground":
            return
        d = random.choice((-1, 1))
        self.ch.react("throw", PLANE, 1.2)
        S = self.ch.S

        def launch():
            PaperPlane(self.root, self.x + (110 if d > 0 else -110) * S, self.y - 270 * S, d)
        self.root.after(350, launch)

    # ---------------- physics + brain (every frame)
    def physics(self, now, dt):
        S = self.ch.S
        ch = self.ch
        if self.state != "fall" and ch.air:
            ch.air = None
        if self.state == "held":
            return
        if self.state == "fall":
            vl, vt, vr, vb = virtual_screen(self.root)
            self.vy += GRAVITY * dt
            if ch.weather == "rain" and not ch.flung:
                self.vy = min(self.vy, 360)          # umbrella: float down gently
            nx, ny = self.x + self.vx * dt, self.y + self.vy * dt
            margin = 70 * S
            if nx < vl + margin or nx > vr - margin:
                nx = clamp(nx, vl + margin, vr - margin)
                if abs(self.vx) > 600 and now > self.wall_cool:
                    self.wall_cool = now + 0.6
                    ch.react("dizzy", WALL, 1.2)
                self.vx = -self.vx * 0.55
            top_lim = vt + (HIP_Y - 30) * S
            if ny < top_lim:
                ny = top_lim
                self.vy = abs(self.vy) * 0.4
            old_feet, new_feet = self.y + FOOT * S, ny + FOOT * S
            landed = None
            if self.vy > 0:
                for p in ([self.jump_target] if self.jump_target else []) + self.plats:
                    if not (p["x0"] <= nx <= p["x1"]) or self.occluded(p, nx):
                        continue
                    crossed = old_feet <= p["y"] + 2 and new_feet >= p["y"]
                    ledge = p is self.jump_target and p["y"] <= new_feet <= p["y"] + 70 * S   # grab the edge
                    if crossed or ledge:
                        landed = p
                        break
                if not landed:
                    f = self.floor()
                    if new_feet >= f["y"]:
                        landed = f
            speed = math.hypot(self.vx, self.vy)
            self.x, self.y = nx, ny
            ch.wvx, ch.wvy = self.vx / S, self.vy / S
            if landed:
                self.land(landed, speed)
            return

        ch.wvx *= 0.85
        ch.wvy *= 0.85
        if not self.platform or self.platform["kind"] == "floor":
            self.platform = self.floor()
        p = self.platform
        if ch.mode in MOVE_SPEED:
            if self.walk_target is not None and ch.mode == "walk":
                ch.walk_dir = 1 if self.walk_target > self.x else -1
            self.x += ch.walk_dir * MOVE_SPEED[ch.mode] * S * dt
            lo, hi = p["x0"] + 70 * S, p["x1"] - 70 * S
            if self.x < lo or self.x > hi:
                self.x = clamp(self.x, lo, hi)
                if ch.mode == "cartwheel":
                    pass
                elif self.walk_target is None:
                    ch.walk_dir *= -1
                else:
                    self.walk_target = self.x
            if self.walk_target is not None and abs(self.walk_target - self.x) < 20 * S:
                self.walk_target = None
                ch.mode = "stand"
                self.pick_up_items()
            elif self.walk_target is None and now > (self.walk_until if ch.mode == "walk" else self.mode_until):
                ch.mode = "stand"
        elif ch.mode in ("dance", "lie", "katana", "pushup", "stretch") and not ch.asleep \
                and now > self.mode_until:
            if ch.mode == "katana" and self.talk_var.get():
                ch.say(KATANA_DONE, "smug", 2.5)
            elif ch.mode == "pushup":
                ch.say(["Phew... %d! I'm so strong now." % max(1, round((now - ch.act_t0) * 3.4 / 6.283))],
                       "proud", 2.5)
            ch.mode = "stand"
        self.y += (self.target_y() - self.y) * min(1.0, dt * 12)

    def brain(self, now):
        ch = self.ch
        if self.state != "ground" or self.press or self.choreo.busy() or self.story_active:
            return
        p = self.platform
        if ch.asleep:
            want = "lie" if self.can_lie() else "sit"
            if ch.mode != want:
                ch.mode = want
            return
        if ch.typing:
            if ch.mode != "sit":
                ch.mode = "sit"
            return
        for it in self.items:                       # go get the things you threw away
            if (it.state == "rest" and now - it.landed_t > 3 and self.walk_target is None and p
                    and p["kind"] == "floor" and now > ch.expr_until):
                self.walk_target = it.x
                ch.mode = "walk"
                ch.say(["I'm getting it back!", "Hmph, I'll go get it myself."], "pout", 2)
                return
            if it.state == "rest" and now - it.landed_t > 20:
                self.pick_up_items(magic=True)
                return
        if p and p["kind"] == "window" and now > self.guard_cool and self.last_pointer:
            px, py = self.last_pointer
            l, t, r, b = p["rect"]
            if r - 60 <= px <= r + 10 and t - 10 <= py <= t + 45:
                self.guard_cool = now + 8
                ch.react("guard", CLOSE_GUARD, 3)
                return
        if now < ch.expr_until or now < self.next_action or not self.wander_var.get():
            return
        self.next_action = now + random.uniform(5, 12)
        roll = random.random()
        on_window = p and p["kind"] == "window"
        if self.climb_var.get() and not on_window and roll < 0.35 and self.try_hop_on():
            return
        if ch.activity == "music" and roll < 0.45:
            self.do_action("dance", talk=random.random() < .3)
            return
        if on_window and roll < 0.1:
            self.hop_down()
        elif roll < 0.18:
            self.do_action(random.choice(["dance", "twirl", "dryer", "crawl", "nap", "run", "run", "jump",
                                          "stretch", "katana", "cartwheel", "swim", "pushup", "flip"]),
                           talk=random.random() < .5)
        elif roll < 0.55 and ch.mode != "sit":
            ch.mode = "walk"
            ch.walk_dir = random.choice((-1, 1))
            self.walk_until = now + random.uniform(1.5, 4)
        elif roll < 0.82:
            ch.mode = "sit" if ch.mode != "sit" else "stand"
        elif roll < 0.9:
            self.throw_plane()

    # ---------------- typing detection (Windows): some input happened but the mouse didn't move.
    # Only the timing is used - no keys are ever read.
    def check_typing(self, now, pointer_moved):
        t = last_input_tick()
        if t is None:
            return
        ch = self.ch
        if t != self.last_tick_input:
            self.last_tick_input = t
            if not pointer_moved and not self.press:
                self.keys.append(now)
                ch.key_pulse = now
                ch.ahogev += 0.6
        self.keys = [k for k in self.keys if now - k < 3]
        rate = len(self.keys) / 3.0
        if not ch.typing and rate > 1.6 and self.state == "ground" and now > self.hold_until and not self.story_active:
            ch.typing = True
            ch.asleep = False
            self.type_start = now
            self.next_type_cheer = now + random.uniform(25, 45)
            if self.talk_var.get() and now > self.type_cool:
                ch.react("cheerful", TYPE_START, 2)
        elif ch.typing:
            if rate < 0.3 or self.state != "ground":
                ch.typing = False
                if now - self.type_start > 15 and self.talk_var.get() and self.state == "ground":
                    ch.react("proud", TYPE_END, 2.5)
                self.type_cool = now + 60
            elif now > self.next_type_cheer and self.talk_var.get():
                self.next_type_cheer = now + random.uniform(40, 80)
                ch.react(random.choice(["excited", "wink", "happy"]), TYPE_CHEER, 2)

    # ---------------- mouse
    def region(self, x, y):
        if self.smooth:
            return self.ch.surf.hit(x, y)
        for item in reversed(self.c.find_overlapping(x - 1, y - 1, x + 1, y + 1)):
            for t in self.c.gettags(item):
                if t in REGIONS:
                    return t
        return None

    def on_press(self, e):
        region = self.region(e.x, e.y)
        self.press = dict(region=region, x=e.x_root, y=e.y_root, ox=self.x - e.x_root,
                          oy=self.y - e.y_root, lx=e.x_root, ly=e.y_root, pet=0.0)
        self.drag_hist = [(time.time(), e.x_root, e.y_root)]
        if region and region.endswith("_item") and self.state == "ground":
            self.snatch(region[:-5], e.x_root, e.y_root)

    def on_drag(self, e):
        p = self.press
        if not p:
            return
        now = time.time()
        if self.held_item:
            it = self.held_item
            it.x, it.y = e.x_root, e.y_root
            it.hist = [h for h in getattr(it, "hist", []) if now - h[0] < .1] + [(now, e.x_root, e.y_root)]
            it.place()
            return
        if p["region"] in ("headtop", "ahoge") and self.state != "held":
            p["pet"] += abs(e.x_root - p["lx"]) + abs(e.y_root - p["ly"])
            p["lx"], p["ly"] = e.x_root, e.y_root
            self.ch.pet_until = now + 0.6
            if p["pet"] > 260 * self.ch.S:
                p["pet"] = 40
                self.pet_reaction()
            return
        if self.state != "held" and math.hypot(e.x_root - p["x"], e.y_root - p["y"]) > 6:
            self.state = "held"
            ch = self.ch
            ch.mode = "held"
            ch.asleep = ch.typing = False
            self.platform = None
            again = self.memory.count("throws") >= 5 and random.random() < .5
            ch.react("surprised", PICKUP_AGAIN if again else PICKUP, 1.2)
        if self.state == "held":
            nx, ny = e.x_root + p["ox"], e.y_root + p["oy"]
            dt = max(1e-3, now - self.drag_hist[-1][0])
            S = self.ch.S
            self.ch.wvx = clamp((nx - self.x) / dt / S, -3000, 3000)
            self.ch.wvy = clamp((ny - self.y) / dt / S, -3000, 3000)
            self.x, self.y = nx, ny
            self.drag_hist = [h for h in self.drag_hist if now - h[0] < 0.1] + [(now, e.x_root, e.y_root)]

    def on_release(self, e):
        p, self.press = self.press, None
        now = time.time()
        if self.held_item:
            it, self.held_item = self.held_item, None
            it.release(getattr(it, "hist", []))
            return
        if self.state == "held":
            h = self.drag_hist
            if len(h) >= 2 and h[-1][0] - h[0][0] > 0.005 and now - h[-1][0] < 0.08:
                dt = h[-1][0] - h[0][0]
                self.vx = clamp((h[-1][1] - h[0][1]) / dt, -3500, 3500)
                self.vy = clamp((h[-1][2] - h[0][2]) / dt, -3500, 3500)
            else:
                self.vx = self.vy = 0
            self.state = "fall"
            self.ch.mode = "fall"
            self.ch.flung = math.hypot(self.vx, self.vy) > 900
            if self.ch.flung:
                self.memory.bump("throws", -0.5)
                self.ch.react("falling", THROWN, 1.2)
            return
        if not p or now - self.last_double < 0.35:
            return
        if p["pet"] < 40 and math.hypot(e.x_root - p["x"], e.y_root - p["y"]) < 8:
            self.click(p["region"])

    def on_double(self, e):
        self.last_double = time.time()
        if self.region(e.x, e.y) is not None:
            self.open_chat()

    def on_move(self, e):
        if self.press:
            return
        now = time.time()
        if self.region(e.x, e.y) in ("headtop", "ahoge") and self.last_move:
            self.hover_pet += abs(e.x - self.last_move[0]) + abs(e.y - self.last_move[1])
            if self.hover_pet > 120 * self.ch.S:
                self.ch.pet_until = now + 0.5
            if self.hover_pet > 450 * self.ch.S and now > self.pet_cooldown:
                self.hover_pet = 0
                self.pet_reaction()
        else:
            self.hover_pet = max(0.0, self.hover_pet - 8)
        self.last_move = (e.x, e.y)

    def on_enter(self, e):
        now = time.time()
        ch = self.ch
        if (not ch.asleep and now - self.last_hover_react > 30 and now > ch.bubble_until
                and now > ch.expr_until and random.random() < 0.4):
            self.last_hover_react = now
            ch.react("curious", HOVER, 2)

    def pet_reaction(self):
        now = time.time()
        if now < self.pet_cooldown:
            return
        self.pet_cooldown = now + 2.5
        if self.ch.asleep:
            self.ch.say(SLEEP_PET, "sleeping", 2)
            return
        self.pets += 1
        self.memory.bump("pats", 1.5)
        if self.pets % 4 == 0:
            self.ch.react("adore", ADORE, 3)
        else:
            self.ch.react("love", PET if self.pets % 2 else HEADPAT, 2.8)

    def click(self, region):
        ch = self.ch
        if region is None:
            return
        if ch.asleep:
            self.wake()
            return
        now = time.time()
        self.pokes = [t for t in self.pokes if now - t < 3.0] + [now]
        if len(self.pokes) >= 7:
            self.pokes.clear()
            self.memory.bump("pokes", -3)
            ch.react("angry", ANGRY, 3.5)
        elif len(self.pokes) >= 5:
            ch.react("dizzy", DIZZY, 2.5)
        elif region == "headtop":
            ch.react(random.choice(["love", "happy"]), HEADPAT)
        elif region == "ahoge":
            ch.ahogev += 14
            ch.react("surprised", AHOGE, 2)
        elif region == "hair":
            ch.react("pout", HAIR)
        elif region == "cheek":
            ch.react("pout", CHEEK)
        elif region == "face":
            ch.react(random.choice(["surprised", "shy", "shock"]), FACE)
        elif region == "hand":
            self.memory.bump("highfives", 1)
            ch.react("highfive", HAND, 2)
        else:
            ch.react(random.choice(["shy", "curious", "wink", "cheerful"]), BODY)

    # ---------------- what you're doing (every 1.5 s)
    def activity_loop(self):
        try:
            self._activity_step()
        except Exception:
            pass
        self.root.after(1500, self.activity_loop)

    def _activity_step(self):
        ch = self.ch
        now = time.time()
        idle = self.probe.idle
        if idle is None:
            idle = now - self.last_pointer_t
        if self.state == "ground":
            if not ch.asleep and idle > SLEEP_AFTER:
                ch.asleep = True
                ch.typing = False
                ch.mode = "lie" if self.can_lie() else "sit"
                ch.react("sleepy", SLEEP, 3)
            elif not ch.asleep and idle > SLEEPY_AFTER and not self.sleepy_said:
                self.sleepy_said = True
                ch.react("sleepy", SLEEPY, 4)
            elif ch.asleep and idle < 2 and now > self.nap_until:
                self.wake()
                ch.activity = None
            if idle < 2:
                self.sleepy_said = False

        lvl = self.memory.level()
        ch.base_blush = {-1: -0.1, 0: 0.0, 1: 0.05, 2: 0.12, 3: 0.22}[lvl]
        if ch.activity and not ch.asleep:
            self.memory.add_minutes(ch.activity, 1.5 / 60)
        if now > self.next_mem_save:
            self.next_mem_save = now + 60
            self.memory.save()

        info = self.probe.info
        if not ch.asleep and info and f"{NAME} desktop mascot".lower() not in info.lower():
            cat = classify(info)
            if cat != ch.activity:
                ch.activity = cat
                new_prop = ACT_INFO[cat][0] if cat else None
                if new_prop != ch.prop:
                    ch.sparkle_until = now + 1.0
                ch.prop = new_prop
                cooldown = 600 if cat == "browse" else 240
                if cat and self.talk_var.get() and now - self.last_comment.get(cat, 0) > cooldown \
                        and now > ch.expr_until and not ch.typing:
                    self.last_comment[cat] = now
                    ch.react(ACT_INFO[cat][1], ACT_INFO[cat][2], 3)

        if now > self.next_petals and not ch.asleep:
            self.next_petals = now + random.uniform(150, 400)
            ch.petals_until = now + random.uniform(10, 18)

        if not ch.asleep and self.state == "ground" and now > ch.expr_until and now > ch.bubble_until \
                and not ch.typing:
            if now > self.next_fidget:
                self.next_fidget = now + random.uniform(12, 28)
                ch.set_expr(random.choice(self.fidgets()), random.uniform(1.6, 2.6))
            elif self.talk_var.get() and now > self.next_chatter:
                self.next_chatter = now + random.uniform(240, 480)
                self.chatter()

    # ---------------- actions (menu, chat and on her own)
    def can_lie(self):
        p = self.platform
        return bool(p) and (p["kind"] == "floor" or p["x1"] - p["x0"] > 760 * self.ch.S)

    def do_action(self, name, talk=True):
        ch, now = self.ch, time.time()
        if self.state != "ground":
            return "Wait, let me land first!", "dizzy"
        ch.asleep = False
        ch.expr_until = 0
        self.walk_target = None
        ch.typing, self.keys = False, []                    # typing the command must not put her back in her chair
        self.hold_until = now + 12
        line, expr = None, "cheerful"
        if name == "dance":
            ch.mode, ch.dance_t0 = "dance", now
            self.mode_until = now + random.uniform(8, 14)
            line, expr = random.choice(DANCE_LINES), "excited"
        elif name == "crawl":
            ch.mode = "crawl"
            p = self.platform or self.floor()
            ch.walk_dir = 1 if self.x < (p["x0"] + p["x1"]) / 2 else -1
            self.mode_until = now + random.uniform(5, 9)
            line, expr = random.choice(CRAWL_LINES), "cheerful"
        elif name == "nap":
            ch.mode = "lie" if self.can_lie() else "sit"
            ch.asleep = True
            self.nap_until = now + 25
            line, expr = random.choice(NAP_LINES), "sleepy"
        elif name in ("twirl", "dryer"):
            if ch.mode in SPECIAL_MODES or ch.mode == "dance":
                ch.mode = "stand"
            line, expr = random.choice(TWIRL_LINES if name == "twirl" else DRYER_LINES), name
        elif name in ("run", "swim", "cartwheel"):
            p = self.platform or self.floor()
            ch.mode, ch.act_t0 = name, now
            ch.walk_dir = 1 if self.x < (p["x0"] + p["x1"]) / 2 else -1
            self.mode_until = now + (CART_T if name == "cartwheel" else random.uniform(2.5, 4.5) if name == "run"
                                     else random.uniform(7, 11))
            line = random.choice({"run": RUN_LINES, "swim": SWIM_LINES, "cartwheel": CART_LINES}[name])
        elif name in ("katana", "pushup", "stretch"):
            ch.mode, ch.act_t0, ch.trail = name, now, []
            if name == "katana":
                self.sfx.play("katana")
            if name == "pushup":
                p = self.platform or self.floor()
                ch.walk_dir = 1 if self.x < (p["x0"] + p["x1"]) / 2 else -1
            self.mode_until = now + {"katana": KATANA_T, "pushup": 6 * 6.283 / 3.4, "stretch": 5.5}[name]
            line = random.choice({"katana": KATANA_LINES, "pushup": PUSHUP_LINES, "stretch": STRETCH_LINES}[name])
        elif name in ("jump", "flip"):
            ch.mode = "stand"
            ch.squash = 1.0                                   # crouch first...
            self.pending_air = name
            self.root.after(170, self.launch_air)             # ...then spring up
            line = random.choice(JUMP_LINES if name == "jump" else FLIP_LINES)
        elif name == "sit":
            ch.mode, line = "sit", "Okay~ *sits down*"
        elif name == "stand":
            ch.mode, line = "stand", "Up I go!"
        elif name == "outfit":
            self.random_outfit()
            line, expr = "Ta-da! A brand new look!", "proud"
        elif name == "vault":
            self.open_vault()
            line, expr = "Here's my wardrobe! Pick something cute~", "excited"
        self.next_action = now + random.uniform(10, 16)
        if name in ("twirl", "dryer"):
            ch.set_expr(name, 6)
        elif name not in ("nap", "run", "swim", "cartwheel", "katana", "pushup", "stretch", "jump", "flip"):
            ch.set_expr(expr, 1.5)
        if talk and line:
            ch.say(line, expr, 2.5)
        return line, expr

    def launch_air(self):
        kind, self.pending_air = self.pending_air, None
        if not kind or self.state != "ground" or self.press:
            return
        ch, S = self.ch, self.ch.S
        pw, self.air_power = self.air_power, 1.0
        self.vy = -math.sqrt(2 * GRAVITY * (170 if kind == "jump" else 270) * S * clamp(pw, .5, 1.6))
        self.vx = 0.0
        self.sfx.play(kind)
        ch.air, ch.air_T, ch.act_t0 = kind, 2 * -self.vy / GRAVITY, time.time()
        ch.flung = True
        ch.mode = "fall"
        self.state = "fall"
        self.jump_target = None

    def trick(self, name):
        if name in FXMOVES:
            r = self.choreo.try_command(name.replace("_", " "), name)
            if r is None:
                self.choreo.run([dict(kind="fx", name=name, dir=None, col=FX_COLOR[name], scale=1.0)],
                                random.choice(FX_LINES[name]))
            return
        self.choreo.cancel()
        self.do_action(name, talk=self.talk_var.get())

    # ---------------- snatching her things
    def snatch(self, kind, x, y):
        ch = self.ch
        if kind in ch.removed:
            return
        it = ItemWindow(self, kind, x, y)          # build it while she's still wearing it
        ch.removed.add(kind)
        it.hist = [(time.time(), x, y)]
        self.items.append(it)
        self.held_item = it
        self.memory.bump("teases", -0.5)
        expr = {"umbrella": "wet", "eyewear": "blind"}.get(kind, "pout")
        ch.expr_until = 0
        ch.react(expr, SNATCH[kind], 3)
        if ch.mode in SPECIAL_MODES or ch.mode == "dance":
            ch.mode = "stand"

    def item_over_kiko(self, it):
        S = self.ch.S
        hx, hy = self.screen_of(*self.ch.head_c)
        return abs(it.x - hx) < 120 * S and hy - 140 * S < it.y < self.y + 120 * S

    def give_back(self, it):
        self.ch.removed.discard(it.kind)
        it.destroy()
        if it in self.items:
            self.items.remove(it)
        self.memory.bump("given_back", 1)
        self.ch.expr_until = 0
        self.ch.react("happy", GIVEN_BACK, 2.5)

    def pick_up_items(self, magic=False):
        S = self.ch.S
        got = False
        for it in list(self.items):
            if it.state == "rest" and (magic or abs(it.x - self.x) < 140 * S):
                self.ch.removed.discard(it.kind)
                it.destroy()
                self.items.remove(it)
                got = True
        if got:
            self.ch.expr_until = 0
            self.ch.react("smug" if not magic else "proud",
                          GOT_BACK if not magic else ["*sigh* Good thing I had a spare~"], 2.5)

    def return_all_items(self):
        for it in self.items:
            it.destroy()
        self.items.clear()
        self.held_item = None
        self.ch.removed.clear()

    # ---------------- looks
    def open_vault(self):
        if self.vault is None:
            self.vault = Vault(self)
        self.vault.show_window()

    def set_outfit(self, key, value, comment=True):
        if value is None:
            self.ch.outfit.pop(key, None)
        else:
            self.ch.outfit[key] = value
        if key == "head":
            self.ch.removed.discard("hat")
        elif key == "eyes":
            self.ch.removed.discard("eyewear")
        self.outfit_changed(comment)

    def outfit_changed(self, comment=True):
        now = time.time()
        self.ch.sparkle_until = now + 1.2
        if comment and now > self.next_outfit_comment and self.state == "ground":
            self.next_outfit_comment = now + 8
            self.ch.expr_until = 0
            self.ch.react(random.choice(["wink", "excited", "proud", "cheerful", "love"]), OUTFIT_COMMENTS, 2)
        self.save()

    def wear_set(self, name):
        self.ch.outfit = dict(BASE_OUTFIT, **SETS[name])
        self.return_all_items()
        self.outfit_changed()

    def random_outfit(self):
        o = dict(hair=random.choice(list(WARDROBE["hair"])), hair_col=random.choice(HAIR_COLORS),
                 eye_col=random.choice(EYE_COLORS))
        for cat, none_p in (("top", 0), ("outer", .55), ("bottom", 0), ("legs", .3), ("shoes", 0), ("head", .4),
                            ("eyes", .65), ("face", .6), ("neck", .5), ("back", .6)):
            keys = [k for k in WARDROBE[cat] if k not in ("none", "bare", "raincoat", "puffer")]
            blank = "bare" if cat == "legs" else "none"
            o[cat] = blank if (blank in WARDROBE[cat] and random.random() < none_p) else random.choice(keys)
        self.ch.outfit = o
        self.return_all_items()
        self.outfit_changed()

    # ---------------- personality
    def fidgets(self):
        lvl = self.memory.level()
        if lvl < 0:
            return ["pout", "smug", "think", "curious"]
        f = list(FIDGETS)
        if lvl >= 2:
            f += ["love", "wink"]
        if lvl >= 3:
            f += ["adore"]
        return f

    # ---------------- weather clothes
    def current_weather_kind(self):
        mode = self.cfg.get("weather_mode", "auto")
        if mode == "auto":
            return self.weatherp.kind
        return None if mode == "normal" else mode

    def weather_loop(self):
        try:
            kind = self.current_weather_kind()
            if kind != self.ch.weather and self.state == "ground" and not self.ch.asleep:
                self.return_all_items()
                self.ch.weather = kind
                self.ch.sparkle_until = time.time() + 1.5
                w = self.weatherp
                auto = self.cfg.get("weather_mode", "auto") == "auto"
                t = f"{round(w.temp)}°C" if (auto and w.temp is not None) else ""
                where = f" in {w.city}" if (auto and w.city) else ""
                line = random.choice(WEATHER_LINES[kind]).format(t=t or "warm", where=where)
                if not t:
                    line = line.replace("it's warm", "it's hot").replace("Only warm", "So cold").replace("~ warm!", "~")
                expr = {"hot": "happy", "cold": "shock", "rain": "cheerful", "snow": "excited"}.get(kind, "proud")
                if self.talk_var.get():
                    self.ch.react(expr, [line], 3)
                else:
                    self.ch.set_expr(expr, 2)
        except Exception:
            pass
        self.root.after(5000, self.weather_loop)

    def set_weather_mode(self):
        self.cfg["weather_mode"] = self.wmode_var.get()
        self.save()
        if self.cfg["weather_mode"] == "auto" and self.weatherp.temp is None:
            self.check_weather_now()

    def check_weather_now(self):
        self.weatherp.refresh.set()
        self.ch.react("think", ["Let me peek outside..."], 2)
        self.root.after(5000, lambda: self.ch.react("curious", [self.mind.weather_text()], 4))

    def ask_city(self):
        from tkinter import simpledialog
        v = simpledialog.askstring(f"{NAME}'s weather", "Which city do you live in?\n(Leave it empty to guess "
                                   "from your internet connection.)", initialvalue=self.cfg.get("city", ""),
                                   parent=self.root)
        if v is None:
            return
        self.cfg["city"] = v.strip()
        self.cfg["weather_mode"] = "auto"
        self.wmode_var.set("auto")
        self.save()
        self.check_weather_now()

    # ---------------- chatting
    def open_story(self):
        try:
            if self.story is not None and self.story.w.winfo_exists():
                self.story.show()
                if not self.story.game.s or not self.story_active:
                    self.story.menu_screen()
                return
        except Exception:
            pass
        self.story = StoryWindow(self)
        self.story.show()

    def open_chat(self):
        if self.chat is None:
            self.chat = ChatWindow(self)
        self.chat.show()
        if self.ch.asleep:
            self.wake()
        elif time.time() > self.ch.expr_until:
            self.ch.set_expr("curious", 1.5)

    def bubble_clicked(self):
        self.ch.bubble = None
        self.open_chat()

    def kiko_reply(self, reply, expr, user=None):
        mem = self.memory
        if user is not None:
            mem.add_history("user", user)
        mem.add_history("assistant", reply)
        if self.chat:
            self.chat.add(NAME, reply)
        ch = self.ch
        ch.expr_until = 0
        dur = 6 if expr in ("twirl", "dryer") else clamp(len(reply) / 18, 2.5, 9)
        if expr == "sleepy" and ch.asleep:
            ch.say(reply, "sleepy", dur)
            return
        ch.react(expr if expr in EXPR else "cheerful", [reply], dur)

    def on_user_message(self, text):
        ch, mem = self.ch, self.memory
        mem.bump("chats", 0.5)
        if ch.asleep:
            ch.asleep = False
            self.sleepy_said = False
        if self.pending_learn:
            q, self.pending_learn = self.pending_learn, None
            if not re.match(r"^(no|nope|nevermind|never mind|skip|idk|i don'?t know|cancel)$", norm(text)):
                mem.data.setdefault("qa", {})[norm(q)] = text
                mem.dirty = True
                return self.kiko_reply(f"Got it! Next time you ask \"{q}\", I'll know! Hehe, I'm learning~",
                                       "proud", user=text)
            return self.kiko_reply("Okay, nevermind~", "cheerful", user=text)
        res = self.mind.local(text)
        if res:
            return self.kiko_reply(res[0], res[1], user=text)
        if self.mind.ai_ready():
            ch.set_expr("think", 90)
            ch.say("Hmm, let me think...", "think", 2, speak=False)
            threading.Thread(target=lambda: self.ai_q.put((text,) + self.mind.ask_ai(text)), daemon=True).start()
            return
        self.pending_learn = text
        self.kiko_reply("Hmm... I don't know that one yet. Can you teach me? What's the answer? "
                        "(Or switch on my AI brain in the right-click menu!)", "curious", user=text)

    def ai_done(self, text, reply, expr, facts):
        learned = None
        for f in facts:
            if isinstance(f, dict):
                learned = f
            else:
                self.memory.add_fact(f)
        self.kiko_reply(reply, expr, user=text)
        if learned and self.choreo.learn(text, learned):
            if self.chat:
                self.chat.add(NAME, "(I'll remember that move - ask me again any time!)")

    def schedule_reminder(self, sec, task):
        self.root.after(int(sec * 1000), lambda: self.fire_reminder(task))

    def fire_reminder(self, task):
        ch = self.ch
        ch.asleep = False
        name = self.memory.data.get("name")
        msg = f"Hey{', ' + name if name else ''}! Time's up!" + (f" Don't forget to {task}!" if task else "")
        ch.expr_until = 0
        ch.react("excited", [msg], 5)
        if self.chat:
            self.chat.add(NAME, msg)

    def set_brain(self):
        self.cfg["brain"] = self.brain_var.get()
        self.save()
        b = self.cfg["brain"]
        if b == "claude" and not self.mind.ai_ready():
            self.ask_api_key()
        elif b == "claude":
            self.ch.react("excited", ["AI brain on! Ask me anything~"], 2.5)
        elif b == "ollama":
            self.ch.react("think", [f"Okay! I'll use Ollama ({self.cfg.get('ollama_model')}) on this PC. "
                                    "Make sure it's running!"], 3.5)
        else:
            self.ch.react("cheerful", ["Offline mode! I'll answer what I can and learn the rest from you~"], 3)

    def ask_api_key(self):
        from tkinter import simpledialog
        v = simpledialog.askstring(f"{NAME}'s AI brain", "Paste your Claude API key (from console.anthropic.com).\n"
                                   "It's saved only in a settings file on this computer.", show="*",
                                   parent=self.root)
        if v and v.strip():
            self.cfg["api_key"] = v.strip()
            self.cfg["brain"] = "claude"
            self.brain_var.set("claude")
            self.save()
            self.ch.react("excited", ["Ooh, my brain feels bigger already! Ask me anything~"], 3)
        elif not self.mind.ai_ready():
            self.cfg["brain"] = "offline"
            self.brain_var.set("offline")
            self.save()

    def ask_ollama_model(self):
        from tkinter import simpledialog
        v = simpledialog.askstring(f"{NAME}'s AI brain", "Which Ollama model should I use?\n"
                                   "(e.g. llama3.2, qwen2.5, gemma3 - run \"ollama pull <name>\" first)",
                                   initialvalue=self.cfg.get("ollama_model", "llama3.2"), parent=self.root)
        if v and v.strip():
            self.cfg["ollama_model"] = v.strip()
            self.cfg["brain"] = "ollama"
            self.brain_var.set("ollama")
            self.save()
            self.set_brain()

    def tell_memory(self):
        s = self.memory.summary()
        self.ch.react("think", [s], 6)
        if self.chat:
            self.chat.add(NAME, s)

    def forget_all(self):
        from tkinter import messagebox
        if messagebox.askyesno(f"Forget everything?", f"{NAME} will forget your name, everything you taught "
                               "her and how close you are. Are you sure?", parent=self.root):
            self.memory.wipe()
            self.ch.react("sad", ["Huh...? Who are you? ...Nice to meet you! I'm Kiko~"], 3.5)

    # ---------------- frame loop
    def tick(self):
        now = time.time()
        dt = clamp(now - self.last_t, 0.001, 0.05)
        self.last_t = now
        try:
            px, py = self.root.winfo_pointerxy()
            moved = (px, py) != self.last_pointer
            if moved:
                self.last_pointer, self.last_pointer_t = (px, py), now
            self.check_typing(now, moved)
            if now - self.last_win_poll > 0.12:
                self.poll_windows(now)
            self.choreo.step(now, dt)
            self.physics(now, dt)
            self.brain(now)
            self.place()

            S = self.ch.S
            while not self.ai_q.empty():
                self.ai_done(*self.ai_q.get_nowait())
            for it in list(self.items):
                it.step(dt)
            hx, hy = self.screen_of(*self.ch.head_c)
            dx, dy = px - hx, py - (hy + 20 * S)
            d = math.hypot(dx, dy) or 1.0
            k = min(1.0, d / (160 * S))
            self.ch.gaze_target = (dx / d * 4.5 * k, dy / d * 4.0 * k)
            self.ch.update(now)
            self.ch.draw(now)
            if self.presenter:
                ok = False
                try:
                    g = self.last_geom or (0, 0)
                    ok = self.presenter.show(self.ch.surf.finish(3.2 * S), g[0], g[1])
                except tk.TclError:
                    raise
                except Exception:
                    ok = False
                self.gfx_fail = 0 if ok else self.gfx_fail + 1
                if self.gfx_fail >= 3:
                    self.gfx_fallback()

            if self.ch.bubble and now < self.ch.bubble_until:
                lift = 150 if self.ch.pose_L == "umbrella" else 95
                self.bubble.show(self.ch.bubble, hx + 20 * S, hy - lift * S)
            else:
                self.bubble.hide()
        except tk.TclError:
            return
        busy = self.state != "ground" or self.ch.mode not in ("stand", "sit", "lie") or now < self.ch.expr_until
        want = 16 if (self.smooth and busy) else 30           # ~60 fps while she's moving
        self.root.after(max(4, int(want - (time.time() - now) * 1000)), self.tick)


def main():
    if "--use-gpu" in sys.argv:
        try:
            done = set_gpu_preference()
            print("Done! Windows will now run Python on your high-performance graphics card:")
            for d in done:
                print("   ", d)
            print("Close this window and start me again with:  python kiko_mascot.py")
        except Exception as e:
            print("I couldn't set that automatically (%s). Do it by hand: Windows Settings > System > Display > "
                  "Graphics > Add desktop app > pick python.exe > Options > High performance." % e)
        return
    if tk is None:
        sys.exit("Tkinter is missing. Install Python from python.org (it includes Tkinter).")
    app = App()
    app.root.mainloop()


if __name__ == "__main__":
    main()
