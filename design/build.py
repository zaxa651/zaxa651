"""Builds the profile's SVG images in ../assets.

The profile is laid out like a small exhibition: Arnold Böcklin's
"Isle of the Dead" (1880, public domain) opens it, the author gets a wall
label, and each project gets a museum label with a detail of the painting.

Fonts and images are embedded in each SVG, because GitHub does not let
README images load anything external.

    pip install pillow fonttools
    python build.py
"""
import base64
import datetime
import io
import json
import os
import sys
import urllib.request
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont
from PIL import Image, ImageEnhance

ROOT = Path(__file__).parent
OUT = ROOT.parent / "assets"
PAINTING = ROOT / "art" / "isle-of-the-dead.jpg"
FONTS = {
    "corm": ROOT / "fonts" / "CormorantGaramond.ttf",
    "cormI": ROOT / "fonts" / "CormorantGaramond-Italic.ttf",
}

NIGHT = "#07090D"   # page
SLATE = "#0C0F14"   # label background
TIDE = "#232A35"    # rules and plate borders
STONE = "#8F8B88"   # secondary text
MIST = "#C9C4C4"    # body text
BONE = "#ECE7E2"    # titles
LAMP = "#FF6AA6"    # the one light in the boat; used nowhere else

PAINTING_CREDIT = "Arnold Böcklin, Isle of the Dead, 1880"


# ---------------------------------------------------------------- text

_ttf = {k: TTFont(v) for k, v in FONTS.items()}
_used = {}


def measure(s, font, size):
    f = _ttf[font]
    cmap, hmtx, upm = f.getBestCmap(), f["hmtx"], f["head"].unitsPerEm
    return sum(hmtx[cmap.get(ord(c), cmap[32])][0] for c in s) * size / upm


def wrap(s, font, size, width):
    lines, cur = [], ""
    for word in s.split():
        t = f"{cur} {word}".strip()
        if cur and measure(t, font, size) > width:
            lines.append(cur)
            cur = word
        else:
            cur = t
    return lines + [cur] if cur else lines


def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def text(s, x, y, size, fill, font="corm", anchor="start", weight=None, opacity=None, cls=None):
    _used.setdefault(font, set()).update(s)
    attrs = f'x="{x}" y="{y}" font-family="{font}" font-size="{size}" fill="{fill}"'
    if anchor != "start":
        attrs += f' text-anchor="{anchor}"'
    if weight:
        attrs += f' font-weight="{weight}"'
    if opacity is not None:
        attrs += f' opacity="{opacity}"'
    if cls:
        attrs += f' class="{cls}"'
    return f"<text {attrs}>{esc(s)}</text>"


def font_faces():
    css = ""
    for font, chars in _used.items():
        opts = subset.Options()
        opts.flavor = "woff"
        opts.layout_features = ["kern", "liga", "onum"]
        opts.hinting = False
        f = subset.load_font(str(FONTS[font]), opts)
        sub = subset.Subsetter(opts)
        sub.populate(text="".join(chars))
        sub.subset(f)
        buf = io.BytesIO()
        subset.save_font(f, buf, opts)
        data = base64.b64encode(buf.getvalue()).decode()
        css += f"@font-face{{font-family:{font};font-weight:300 700;src:url(data:font/woff;base64,{data})}}"
    _used.clear()
    return css


# ---------------------------------------------------------------- images

_src = Image.open(PAINTING).convert("RGB")


def grade(im):
    """Cold, dark grade taken from the header: little colour, a blue cast."""
    im = ImageEnhance.Color(im).enhance(0.35)
    im = ImageEnhance.Brightness(im).enhance(0.72)
    im = ImageEnhance.Contrast(im).enhance(1.15)
    r, g, b = im.split()
    return Image.merge("RGB", (r.point(lambda v: v * 0.92), g.point(lambda v: v * 0.95),
                               b.point(lambda v: min(255, v * 1.08))))


def crop(box, size, scale=2, quality=78):
    """box in the 1920×1369 source; size is the output size in px, rendered at `scale`."""
    w, h = size
    im = _src.crop(box).resize((round(w * scale), round(h * scale)), Image.LANCZOS)
    buf = io.BytesIO()
    grade(im).save(buf, "JPEG", quality=quality, optimize=True, progressive=True)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


# ---------------------------------------------------------------- svg

# One load sequence (the picture comes up out of the dark, then the words),
# then slow ambient motion: camera drift, mist, rippling water, dust.
MOTION_CSS = """
.in{animation:in 1.8s cubic-bezier(.2,.6,.2,1) both}
@keyframes in{from{opacity:0;transform:translateY(12px);filter:blur(6px)}to{opacity:1;transform:none;filter:none}}
.d1{animation-delay:.6s}.d2{animation-delay:.9s}.d3{animation-delay:1.1s}.d4{animation-delay:1.3s}.d5{animation-delay:1.5s}.d6{animation-delay:2.2s}
.dark{animation:dark 2.4s ease-out both}
@keyframes dark{from{opacity:1}to{opacity:0}}
.kb{transform-box:fill-box;transform-origin:50% 50%;animation:kb 34s ease-in-out infinite alternate}
@keyframes kb{from{transform:scale(1)}to{transform:scale(1.07)}}
.grow{transform-box:fill-box;transform-origin:0 50%;animation:grow 1.6s cubic-bezier(.2,.6,.2,1) both}
@keyframes grow{from{transform:scaleX(0)}to{transform:scaleX(1)}}
@media (prefers-reduced-motion:reduce){*{animation:none!important}}
"""

FILTERS = """
<filter id="soft" x="-100%" y="-100%" width="300%" height="300%"><feGaussianBlur stdDeviation="10"/></filter>
<filter id="ripple" x="0" y="0" width="100%" height="100%">
  <feTurbulence type="turbulence" baseFrequency="0.004 0.09" numOctaves="2" seed="3" result="n">
    <animate attributeName="baseFrequency" values="0.004 0.09;0.0055 0.115;0.004 0.09" dur="11s" repeatCount="indefinite"/>
  </feTurbulence>
  <feDisplacementMap in="SourceGraphic" in2="n" scale="8" xChannelSelector="R" yChannelSelector="G"/>
</filter>
"""


def mist_texture(w, h, seed):
    """Soft fog baked into a small PNG (cheap to slide around, unlike a live noise filter)."""
    import random
    from PIL import ImageFilter
    rnd = random.Random(seed)
    sw, sh = max(4, round(w / 140)), 3          # coarse grid, stretched wide: banks of fog, not blots
    small = Image.new("L", (sw, sh))
    small.putdata([int(rnd.uniform(.15, 1) * 255) for _ in range(sw * sh)])
    tw, th = round(w / 4), round(h / 4)
    alpha = small.resize((tw, th), Image.BICUBIC).filter(ImageFilter.GaussianBlur(th / 5))
    fade = Image.linear_gradient("L").resize((tw, th))  # soft top edge
    alpha = Image.composite(alpha, Image.new("L", (tw, th)), fade)
    im = Image.new("RGBA", (tw, th), (200, 209, 228, 0))
    im.putalpha(alpha)
    buf = io.BytesIO()
    im.save(buf, "PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def mist(x, y, w, h, opacity, dur, drift=320, seed=1):
    """A band of fog that slides sideways; drawn wider than its window so the edge never shows."""
    tex = mist_texture(w + 2 * drift, h, seed)
    return (f'<g opacity="{opacity}"><g><animateTransform attributeName="transform" type="translate" '
            f'values="0 0;{-drift} 0;0 0" dur="{dur}s" repeatCount="indefinite"/>'
            f'<image href="{tex}" x="{x - drift}" y="{y}" width="{w + 2 * drift}" height="{h}" preserveAspectRatio="none"/></g></g>')


def dust(n, x0, y0, x1, y1, seed):
    """Slow motes hanging in the air, catching the light now and then."""
    import random
    rnd = random.Random(seed)
    out = ""
    for _ in range(n):
        x, y = rnd.uniform(x0, x1), rnd.uniform(y0, y1)
        dx, dy = rnd.uniform(-40, 40), rnd.uniform(10, 50)
        dur, beg = rnd.uniform(14, 26), rnd.uniform(-26, 0)
        out += (f'<circle cx="{x:.0f}" cy="{y:.0f}" r="{rnd.uniform(.5, 1.3):.1f}" fill="#E6ECF5" opacity="0">'
                f'<animate attributeName="cx" values="{x:.0f};{x + dx:.0f}" dur="{dur:.1f}s" begin="{beg:.1f}s" repeatCount="indefinite"/>'
                f'<animate attributeName="cy" values="{y:.0f};{y + dy:.0f}" dur="{dur:.1f}s" begin="{beg:.1f}s" repeatCount="indefinite"/>'
                f'<animate attributeName="opacity" values="0;.75;.2;.8;0" dur="{dur:.1f}s" begin="{beg:.1f}s" repeatCount="indefinite"/>'
                f'</circle>')
    return out


def gate_texture(w, h, seed, feather, frac):
    """A wall of fog like the ones that seal a boss's door: bright, translucent, full of slow swirls.

    `feather` is the inner edge ("left" or "right"); `frac` is how much of the width fades out there,
    matched on both halves so that where they overlap the density stays even."""
    import random
    from PIL import ImageChops, ImageFilter
    rnd = random.Random(seed)
    tw, th = max(16, round(w / 2)), max(16, round(h / 2))

    def octave(cell):
        cols, rows = max(2, round(tw / cell)) + 1, max(2, round(th / (cell * .6))) + 1
        n = Image.new("L", (cols, rows))
        n.putdata([int(rnd.random() * 255) for _ in range(cols * rows)])
        return n.resize((tw, th), Image.BICUBIC).filter(ImageFilter.GaussianBlur(cell * .45))

    big, mid, fine = octave(90), octave(34), octave(13)
    mix = lambda a, b, c: ImageChops.add(ImageChops.add(a.point(lambda v: v * .5), b.point(lambda v: v * .32)),
                                         c.point(lambda v: v * .18))
    light = mix(big, mid, fine)
    rgb = Image.merge("RGB", [light.point(lambda v, o=o: min(255, 214 + v * .16 + o)) for o in (0, 3, 10)])
    alpha = light.point(lambda v: max(0, min(255, 92 + (v - 60) * 1.35)))
    ramp = Image.linear_gradient("L").rotate(-90 if feather == "right" else 90, expand=True).resize((tw, th))
    ramp = ramp.point(lambda v: 255 if v >= 255 * frac else v / frac)
    im = rgb.convert("RGBA")
    im.putalpha(ImageChops.multiply(alpha, ramp))
    buf = io.BytesIO()
    im.save(buf, "PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def fog_gate(w, h, start, seed, open_for=1.8):
    """Two halves of a fog wall that hold, then part from the centre and fade.

    The wall is invisible unless its animation runs (opacity="0" at rest), so a
    viewer without animation simply sees the content. When it has opened it is
    switched off, so it costs nothing afterwards."""
    total = start + open_for
    k = round(start / total, 3)
    half, overlap = w / 2, min(110, w * .12)
    lw = half + overlap
    frac = 2 * overlap / lw
    left = gate_texture(lw, h + 40, seed, "right", frac)
    right = gate_texture(lw, h + 40, seed + 1, "left", frac)
    swirl = lambda dy, d: (f'<animateTransform attributeName="transform" type="translate" '
                           f'values="0 0;0 {dy};0 0" dur="{d}s" repeatCount="indefinite"/>')
    part = lambda dx: (f'<animateTransform attributeName="transform" type="translate" values="0 0;0 0;{dx} 0" '
                       f'keyTimes="0;{k};1" keySplines="0 0 1 1;.5 0 .2 1" calcMode="spline" dur="{total}s" fill="freeze"/>')
    return f"""
  <g opacity="0">
    <animate attributeName="opacity" values="1;1;.9;0" keyTimes="0;{k};{round(k + (1 - k) * .45, 3)};1" dur="{total}s" fill="freeze"/>
    <set attributeName="display" to="none" begin="{total}s"/>
    <rect width="{w}" height="{h}" fill="#0B0D12" opacity=".7">
      <animate attributeName="opacity" values=".7;.7;0" keyTimes="0;{k};{round(k + (1 - k) * .5, 3)}" dur="{total}s" fill="freeze"/>
    </rect>
    <g>{part(-lw)}<g>{swirl(-18, 5.5)}<image href="{left}" x="0" y="-20" width="{lw}" height="{h + 40}" preserveAspectRatio="none"/></g></g>
    <g>{part(lw)}<g>{swirl(16, 4.6)}<image href="{right}" x="{w - lw}" y="-20" width="{lw}" height="{h + 40}" preserveAspectRatio="none"/></g></g>
    <ellipse cx="{half}" cy="{h / 2}" rx="{max(10, min(w * .045, h * .09))}" ry="{h * .65}" fill="#F4F6FA" opacity=".4" filter="url(#soft)">
      <animate attributeName="opacity" values=".25;.45;0;0" keyTimes="0;{k};{round(k + (1 - k) * .3, 3)};1" dur="{total}s" fill="freeze"/>
    </ellipse>
  </g>"""


def svg(name, w, h, label, body, defs=""):
    out = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" '
           f'role="img" aria-label="{esc(label)}">\n<style>{font_faces()}{MOTION_CSS}</style>\n'
           f'<defs><clipPath id="r"><rect width="{w}" height="{h}" rx="6"/></clipPath>{FILTERS}{defs}</defs>\n'
           f'<g clip-path="url(#r)">{body}</g>\n</svg>\n')
    (OUT / name).write_text(out, encoding="utf-8")
    print(f"{name:<20} {len(out) / 1024:6.1f} KB")


LAMP_FLICKER = '<animate attributeName="opacity" values="1;.6;.9;.55;1" dur="6s" repeatCount="indefinite"/>'


def header():
    w, h = 1200, 560
    img = crop((0, 300, 1920, 1196), (w, h), scale=1.5, quality=72)
    defs = f"""
  <linearGradient id="waterG" x1="0" y1="0" x2="0" y2="560" gradientUnits="userSpaceOnUse">
    <stop offset=".80" stop-color="#fff" stop-opacity="0"/><stop offset=".86" stop-color="#fff"/></linearGradient>
  <mask id="water" maskUnits="userSpaceOnUse" x="0" y="0" width="{w}" height="{h}"><rect width="{w}" height="{h}" fill="url(#waterG)"/></mask>
  <linearGradient id="lowG" x1="0" y1="0" x2="0" y2="560" gradientUnits="userSpaceOnUse">
    <stop offset=".45" stop-color="#fff" stop-opacity="0"/><stop offset=".85" stop-color="#fff"/></linearGradient>
  <filter id="rippleWater" filterUnits="userSpaceOnUse" x="0" y="440" width="{w}" height="{h - 440}">
    <feTurbulence type="turbulence" baseFrequency="0.004 0.09" numOctaves="2" seed="3" result="n">
      <animate attributeName="baseFrequency" values="0.004 0.09;0.0055 0.115;0.004 0.09" dur="11s" repeatCount="indefinite"/>
    </feTurbulence>
    <feDisplacementMap in="SourceGraphic" in2="n" scale="8" xChannelSelector="R" yChannelSelector="G"/>
  </filter>
  <mask id="low" maskUnits="userSpaceOnUse" x="0" y="0" width="{w}" height="{h}"><rect width="{w}" height="{h}" fill="url(#lowG)"/></mask>"""
    body = f"""
  <g class="kb">
  <image id="paint" href="{img}" width="{w}" height="{h}"/>
  <g mask="url(#water)"><g filter="url(#rippleWater)"><use href="#paint"/>
    <ellipse cx="500" cy="540" rx="22" ry="34" fill="{LAMP}" opacity=".45" style="mix-blend-mode:screen" filter="url(#soft)">{LAMP_FLICKER}</ellipse>
  </g></g>
  <radialGradient id="lamp"><stop offset="0" stop-color="{LAMP}" stop-opacity=".95"/><stop offset=".35" stop-color="#FF4F95" stop-opacity=".45"/><stop offset="1" stop-color="#FF4F95" stop-opacity="0"/></radialGradient>
  <g style="mix-blend-mode:screen">
    <ellipse cx="500" cy="486" rx="70" ry="62" fill="url(#lamp)">{LAMP_FLICKER}</ellipse>
    <ellipse cx="500" cy="548" rx="40" ry="10" fill="{LAMP}" opacity=".5" filter="url(#soft)"/>
  </g>
  </g>
  <g mask="url(#low)">{mist(0, 330, w, 230, .32, 70, seed=4)}{mist(0, 410, w, 150, .26, 47, 220, seed=9)}</g>
  {dust(30, 0, 0, w, h, 7)}
  <linearGradient id="shade" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#05070C" stop-opacity=".75"/><stop offset=".45" stop-color="#05070C" stop-opacity="0"/></linearGradient>
  <rect width="{w}" height="{h}" fill="url(#shade)"/>
  <g class="in d2">{text("zaxa651", 54, 150, 124, BONE, weight=300)}</g>
  <g class="in d3">{text("builds backends in Java,", 62, 206, 27, MIST, "cormI")}</g>
  <g class="in d4">{text("Android games in Kotlin", 62, 240, 27, MIST, "cormI")}</g>
  <g class="in d5">{text("and mobile apps in TypeScript.", 62, 274, 27, MIST, "cormI")}</g>
  <g class="in d6">{text(PAINTING_CREDIT, 1146, 538, 15, MIST, "cormI", "end", opacity=.6)}</g>
"""
    svg("header.svg", w, h, "zaxa651 builds backends in Java, Android games in Kotlin and mobile apps in TypeScript.", body, defs)


def about():
    w, h = 1200, 330
    shares = [("Kotlin", 37.8), ("JavaScript", 26.8), ("TypeScript", 21.2), ("Python", 11.4), ("Java", 2.7)]
    tones = [BONE, "#B9B4B0", "#8F8B88", "#5F5D5C", "#3E3E40"]
    bx, bw = 680, 464
    bar, x = "", bx
    for (_, pct), tone in zip(shares, tones):
        seg = bw * pct / 100
        bar += f'<rect class="grow" style="animation-delay:{1.2 + .25 * len(bar.split("<rect")) :.2f}s" x="{x:.1f}" y="226" width="{max(seg - 2, 1):.1f}" height="5" fill="{tone}"/>'
        x += seg
    field = lambda label, y: text(label, 520, y, 19, STONE, "cormI")
    medium = wrap("Kotlin, JavaScript, TypeScript, Python and Java, with Spring Boot, React Native and Expo", "corm", 21, bw)
    shares_line = wrap("Kotlin 38, JavaScript 27, TypeScript 21, Python 11 and Java 3 per cent of the code, by bytes.", "cormI", 18, bw)
    body = f"""
  <rect width="{w}" height="{h}" fill="{SLATE}"/>
  <g class="in">{text("About", 56, 98, 54, BONE, weight=300)}</g>
  <g class="in d1">{text("on GitHub since August 2024", 58, 136, 20, STONE, "cormI")}</g>
  <rect class="grow" style="transform-origin:50% 0;animation-name:growY" x="490" y="56" width="1" height="{h - 112}" fill="{TIDE}"/>
  <style>@keyframes growY{{from{{transform:scaleY(0)}}to{{transform:scaleY(1)}}}}</style>
  <g class="in d2">{field("Medium", 82)}
  {"".join(text(l, bx, 82 + i * 28, 21, BONE) for i, l in enumerate(medium))}</g>
  <g class="in d3">{field("Collection", 170)}
  {text("Eight public repositories. Five are shown below.", bx, 170, 21, BONE)}</g>
  <g class="in d4">{field("Proportions", 234)}</g>
  {bar}
  <g class="in d6">{"".join(text(l, bx, 262 + i * 24, 18, STONE, "cormI") for i, l in enumerate(shares_line))}</g>"""
    svg("about.svg", w, h, "zaxa651, on GitHub since August 2024. Works in Kotlin, JavaScript, TypeScript, Python and Java, with Spring Boot, React Native and Expo. Eight public repositories.", body)


def works_title():
    w, h = 1200, 110
    body = f"""
  <rect width="{w}" height="{h}" fill="{SLATE}"/>
  <g class="in" style="animation-delay:1.3s">{text("Works", 56, 76, 54, BONE, weight=300)}</g>
  <g class="in" style="animation-delay:1.7s">{text("2025 to 2026, newest first", 1144, 74, 20, STONE, "cormI", "end")}</g>
  {fog_gate(w, h, .9, 50)}"""
    svg("works.svg", w, h, "Works, 2025 to 2026, newest first", body)


WORKS = [
    # (file, title, medium, kind, description, detail of the painting)
    ("cracker", "Async Password Cracker", "Java and Spring Boot, 2026", "REST service",
     "Brute-forces passwords one thread at a time or in parallel on two, four or eight, and measures how much faster each run gets.",
     (820, 110, 1080, 476)),
    ("courses", "Course Enrollment", "TypeScript and Expo, 2026", "Mobile app",
     "Students browse courses, enroll in classes and pick lecturers. Administrators manage the whole offer from their own panel.",
     (330, 600, 640, 1036)),
    ("kliker", "Project Kliker", "Kotlin on Android, 2026", "Game",
     "A clicker with automation, upgrades and prestige. It keeps counting while the phone is in your pocket.",
     (1240, 580, 1540, 1002)),
    ("color", "Color Nedo Hunt", "Python, 2025", "Desktop tool",
     "Recolours HEX palettes with a live preview, an intensity slider and three recolouring modes.",
     (960, 800, 1220, 1185)),
    ("casino", "Royal Casino", "JavaScript and React Native, 2025", "Mobile game",
     "Slots, blackjack and races between programming languages, with player profiles, statistics and achievements.",
     (680, 980, 940, 1346)),
    ("storage", "In storage", "2026", "Three more repositories",
     "AnimeHub, Roulette Generator and Foto archiv are not on display. All eight repositories are on the profile.",
     (40, 880, 340, 1302)),
]


def work(item, i=0):
    name, title, medium, kind, desc, box = item
    g = 1.6 + .35 * i            # when this card's fog gate starts to part
    d = lambda extra: f'style="animation-delay:{g + .5 + extra:.2f}s"'
    w, h = 590, 300
    pw, ph = 170, 252
    tx, tw = 222, 590 - 222 - 32
    lines = wrap(desc, "cormI", 19, tw)
    title_lines = wrap(title, "corm", 33, tw)
    y = 64
    t = "".join(text(l, tx, y + i * 36, 33, BONE) for i, l in enumerate(title_lines))
    y += (len(title_lines) - 1) * 36
    body = f"""
  <rect width="{w}" height="{h}" fill="{SLATE}"/>
  <g clip-path="url(#plate)">
    <g class="in"><image class="kb" style="animation-duration:{26 + 5 * i}s;transform-origin:{30 + 15 * (i % 3)}% {35 + 20 * (i % 2)}%" href="{crop(box, (pw, ph))}" x="24" y="24" width="{pw}" height="{ph}"/></g>
    {mist(24, 24 + ph * .45, pw, ph * .6, .6, 30 + 4 * i, 120, seed=20 + i)}
  </g>
  <rect x="24.5" y="24.5" width="{pw - 1}" height="{ph - 1}" fill="none" stroke="{TIDE}"/>
  <g class="in" {d(0)}>{t}</g>
  <g class="in" {d(.2)}>{text(medium, tx, y + 34, 20, MIST, "cormI")}</g>
  <g class="in" {d(.35)}>{text(kind, tx, y + 60, 18, STONE)}</g>
  <rect class="grow" {d(.6)} x="{tx}" y="{y + 80}" width="40" height="1" fill="{TIDE}"/>
  <g class="in" {d(.6)}>{"".join(text(l, tx, y + 112 + j * 26, 19, MIST, "cormI") for j, l in enumerate(lines))}</g>
  {fog_gate(w, h, g, 60 + 7 * i)}"""
    defs = f'<clipPath id="plate"><rect x="24" y="24" width="{pw}" height="{ph}"/></clipPath>'
    svg(f"work-{name}.svg", w, h, f"{title}. {medium}. {kind}. {desc}", body, defs)


def footer():
    w, h = 1200, 150
    img = crop((0, 1129, 1920, 1369), (w, h), scale=1.5, quality=72)
    body = f"""
  <g filter="url(#ripple)">
    <image href="{img}" x="-16" y="-16" width="{w + 32}" height="{h + 32}" preserveAspectRatio="none"/>
    <ellipse cx="500" cy="30" rx="16" ry="44" fill="{LAMP}" opacity=".7" style="mix-blend-mode:screen" filter="url(#soft)">{LAMP_FLICKER}</ellipse>
  </g>
  <rect width="{w}" height="{h}" fill="{NIGHT}" opacity=".35"/>
  {mist(0, 40, w, 110, .45, 60, seed=31)}
  {dust(10, 0, 0, w, h, 3)}
  <g class="in d1">{text("Thank you for visiting.", 1144, 76, 28, BONE, "cormI", "end", weight=400)}</g>
  <g class="in d3">{text(PAINTING_CREDIT + ". Kunstmuseum Basel, public domain.", 1144, 108, 15, MIST, "cormI", "end", opacity=.7)}</g>"""
    svg("footer.svg", w, h, "Thank you for visiting.", body)



# ---------------------------------------------------------------- living parts

USER = "zaxa651"
DATA = ROOT.parent / "data"
MESSAGE_FORM = f"https://github.com/{USER}/{USER}/issues/new?template=message.yml"
TITLES = {  # how repositories are named on the profile
    "Asynchroniczne-amanie-hase-Java-Spring-Boot": "Async Password Cracker",
    "zapisy_na_wyzszych": "Course Enrollment",
    "project_kliker": "Project Kliker",
    "Color_nedo_hunt": "Color Nedo Hunt",
    "ROYAL_CASINO_MOBILE_APPLICATION": "Royal Casino",
}


def nice_date(iso):
    d = datetime.date.fromisoformat(iso[:10])
    return f"{d.day} {d.strftime('%B')} {d.year}"


def fit(s, font, size, width):
    """Shrink `size` until `s` fits in `width`."""
    w = measure(s, font, size)
    return size if w <= width else round(size * width / w, 1)


def messages_panel():
    w = 1200
    msgs = json.loads((DATA / "messages.json").read_text(encoding="utf-8")) if (DATA / "messages.json").exists() else []
    cols, colw, rowh = 3, 340, 88
    rows = max(1, -(-len(msgs) // cols))
    h = 140 + rows * rowh + 30
    bg = crop((0, round(1369 - 1.6 * h), 1920, 1369), (w, h), scale=1.25, quality=70)
    items = ""
    for i, m in enumerate(msgs):
        x, y = 56 + (i % cols) * 380, 160 + (i // cols) * rowh
        size = fit(m["text"], "cormI", 27, colw)
        phase = 3 + (i * 1.7) % 4
        items += f"""
  <g class="in" style="animation-delay:{.4 + .15 * i:.2f}s">
    <g filter="url(#soft)" opacity=".8">
      <animate attributeName="opacity" values=".8;.35;.8" dur="{phase:.1f}s" repeatCount="indefinite"/>
      {text(m["text"], x, y, size, "#FF9CC4", "cormI")}
    </g>
    {text(m["text"], x, y, size, "#FFF4F8", "cormI")}
    {text(f"@{m['author']}, {nice_date(m['date'])}", x + 2, y + 28, 15, STONE, "cormI")}
  </g>"""
    if not msgs:
        items = f'<g class="in d1">{text("No messages yet. Be the first to leave one.", 56, 176, 24, MIST, "cormI")}</g>'
    body = f"""
  <image href="{bg}" width="{w}" height="{h}" preserveAspectRatio="none"/>
  <rect width="{w}" height="{h}" fill="{NIGHT}" opacity=".72"/>
  {mist(0, h * .45, w, h * .55, .35, 64, seed=41)}
  <g class="in">{text("Messages", 56, 86, 54, BONE, weight=300)}</g>
  <g class="in d2">{text("left on the shore by visitors", 1144, 84, 20, STONE, "cormI", "end")}</g>
  {items}"""
    alt = "Messages left by visitors: " + "; ".join(m["text"] for m in msgs) if msgs else "No messages yet."
    svg("messages.svg", w, h, alt, body)


def write_button():
    w, h = 1200, 104
    body = f"""
  <rect width="{w}" height="{h}" fill="{SLATE}"/>
  <g class="in">{text("Write a message", 56, 54, 34, BONE, weight=300)}</g>
  <g class="in d1">{text("Choose a phrase and a word. It appears above in a minute or two. You need a GitHub account.", 58, 82, 18, STONE, "cormI")}</g>
  <rect class="grow" style="animation-delay:.8s" x="56" y="64" width="232" height="1" fill="{TIDE}"/>
  <g filter="url(#soft)"><circle cx="1120" cy="52" r="10" fill="#FF9CC4" opacity=".7">
    <animate attributeName="opacity" values=".7;.25;.7" dur="3.4s" repeatCount="indefinite"/></circle></g>
  <circle cx="1120" cy="52" r="3" fill="#FFF4F8"/>"""
    svg("write.svg", w, h, "Write a message", body)


def github(path):
    req = urllib.request.Request("https://api.github.com" + path, headers={
        "Accept": "application/vnd.github+json", "User-Agent": f"{USER}-profile-build"})
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r)


def recent_work(n=4):
    repos = [r for r in github(f"/users/{USER}/repos?sort=pushed&per_page=30")
             if r["name"].lower() != USER.lower() and not r["fork"]]
    out = []
    for r in repos[:n]:
        try:
            c = github(f"/repos/{USER}/{r['name']}/commits?per_page=1")[0]["commit"]
            msg, date = c["message"].splitlines()[0].strip(), c["committer"]["date"]
        except Exception:  # an empty repository has no commits
            msg, date = "", r["pushed_at"]
        out.append({"title": TITLES.get(r["name"], r["name"].replace("_", " ")),
                    "lang": r["language"] or "", "date": date[:10], "msg": msg})
    return out


def acquisitions():
    w = 1200
    try:
        rows = recent_work()
        (DATA / "recent.json").parent.mkdir(exist_ok=True)
        (DATA / "recent.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except Exception as e:  # offline or rate-limited: keep the last good list
        print("GitHub API unavailable, using the saved list:", e)
        rows = json.loads((DATA / "recent.json").read_text(encoding="utf-8"))
    h = 130 + len(rows) * 78 + 16
    body = f"""
  <rect width="{w}" height="{h}" fill="{SLATE}"/>
  <g class="in">{text("Recent acquisitions", 56, 78, 50, BONE, weight=300)}</g>
  <g class="in d2">{text("updated every morning from GitHub", 1144, 76, 20, STONE, "cormI", "end")}</g>"""
    for i, r in enumerate(rows):
        y = 130 + i * 78
        msg = r["msg"] if len(r["msg"]) <= 80 else r["msg"][:78].rstrip() + "…"
        body += f"""
  <g class="in" style="animation-delay:{.5 + .2 * i:.1f}s">
    <rect x="56" y="{y}" width="1088" height="1" fill="{TIDE}"/>
    {text(nice_date(r["date"]), 56, y + 36, 18, STONE, "cormI")}
    {text(r["title"], 300, y + 36, 26, BONE)}
    {text(r["lang"], 1144, y + 36, 18, STONE, "cormI", "end")}
    {text(msg, 300, y + 62, 19, MIST, "cormI") if msg else ""}
  </g>"""
    svg("acquisitions.svg", w, h, "Recent acquisitions: " + "; ".join(f"{r['title']}, {nice_date(r['date'])}" for r in rows), body)


PARTS = {
    "header": header, "about": about, "works": lambda: (works_title(), [work(it, i) for i, it in enumerate(WORKS)]),
    "acquisitions": acquisitions, "messages": lambda: (messages_panel(), write_button()), "footer": footer,
}


if __name__ == "__main__":
    # python build.py                 -> everything
    # python build.py messages ...    -> only the named parts
    OUT.mkdir(exist_ok=True)
    for name in sys.argv[1:] or PARTS:
        PARTS[name]()
