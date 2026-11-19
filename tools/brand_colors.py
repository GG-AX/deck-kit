"""Brand colours for one deck: pick the buyer's main colours from a logo, image or PPT and write the deck's colour theme.

usage:
  python brand_colors.py <logo.png|.jpg|.webp|.svg|.pptx …> [--out DECK]   pick candidates (most used first) → theme
  python brand_colors.py --colors "#C8102E,#1F2A44" [--out DECK]           colours already decided (user or 1st review)
  python brand_colors.py --test                                            self-check
The main colour becomes --brand-1 (darkened until text in it on white, or white text on it, reaches contrast 4.5),
the next colours of another hue --brand-2/--brand-3 (darkened to 3.0 so chart parts show on the white panel);
missing ones are made from the main colour. Chart steps (--tone-1…9), --wash and the moving background
(--bg-*) take the main colour's hue at the lightness of the engine's grey steps.
With --out: writes DECK/presentation/assets/themes/brand.css, switches deck.html to it,
and saves a colour sample picture to DECK/work/brand_colors.png (without --out: ./work/brand_colors.png).
Black, white or grey logos give no candidate → the deck keeps the default theme.
"""
import argparse
import colorsys
import re
import sys
import zipfile
from pathlib import Path

# the engine's grey steps (monotone look): the brand theme keeps their lightness and takes the brand hue
GREY_TONES = ["#1C1C1E", "#3A3A3C", "#5A5A5E", "#6E6E73", "#8E8E93", "#B8B8BC", "#CFCFD3", "#DCDCE0", "#E6E6EA"]
GREY_BG = {"bg-deep": "#0B0B0C", "bg-mid": "#2C2C2E", "bg-ribbon": "#8E8E93", "bg-glow": "#C7C7CC", "night": "#0B0B0C"}
GREY_WASH = "#F2F2F4"
OFFICE_ACCENTS = {"4472C4", "ED7D31", "A5A5A5", "FFC000", "5B9BD5", "70AD47", "4F81BD", "C0504D", "9BBB59", "8064A2", "4BACC6", "F79646",
                  "156082", "E97132", "196B24", "0F9ED5", "A02B93", "4EA72E"}   # PowerPoint's own default themes: not the buyer's


def rgb(hexv):
    return tuple(int(hexv[i:i + 2], 16) / 255 for i in (1, 3, 5))


def hexc(r, g, b):
    return "#%02X%02X%02X" % tuple(round(min(1, max(0, c)) * 255) for c in (r, g, b))


def luminance(hexv):
    return sum(w * (c / 12.92 if c <= .03928 else ((c + .055) / 1.055) ** 2.4) for w, c in zip((.2126, .7152, .0722), rgb(hexv)))


def contrast(a, b="#FFFFFF"):
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + .05) / (lb + .05)


def hls(hexv):
    return colorsys.rgb_to_hls(*rgb(hexv))


def at_luminance(h, s, target):
    """The colour of hue h / saturation s whose luminance is target (lightness found by halving)."""
    lo, hi = 0.0, 1.0
    for _ in range(40):
        mid = (lo + hi) / 2
        if luminance(hexc(*colorsys.hls_to_rgb(h, mid, s))) < target:
            lo = mid
        else:
            hi = mid
    return hexc(*colorsys.hls_to_rgb(h, (lo + hi) / 2, s))


def darken_to(hexv, need):
    """Same hue and saturation, darker until contrast with white >= need."""
    h, l, s = hls(hexv)
    while contrast(hexv) < need and l > 0:
        l = max(0, l - .005)
        hexv = hexc(*colorsys.hls_to_rgb(h, l, s))
    return hexv


def is_neutral(hexv):
    h, l, s = hls(hexv)
    r, g, b = rgb(hexv)
    return max(r, g, b) - min(r, g, b) < .12 or l > .94 or l < .06   # grey, near white, near black


def hue_gap(a, b):
    d = abs(hls(a)[0] - hls(b)[0])
    return min(d, 1 - d) * 360


# ---------- candidates ----------
def from_image(path):
    from PIL import Image   # only images need Pillow
    im = Image.open(path).convert("RGBA")
    im.thumbnail((240, 240))
    bins = {}
    px = im.tobytes()
    for r, g, b, a in zip(px[0::4], px[1::4], px[2::4], px[3::4]):
        if a < 128:
            continue
        c = "#%02X%02X%02X" % (r, g, b)
        if is_neutral(c):
            continue
        h, l, s = hls(c)
        k = (round(h * 24) % 24, round(l * 4))   # hue in 15° steps, 5 lightness bands (dark/light variants of one hue stay apart)
        t = bins.setdefault(k, [0, 0, 0, 0])
        t[0] += 1; t[1] += r; t[2] += g; t[3] += b
    total = sum(t[0] for t in bins.values()) or 1
    return [("#%02X%02X%02X" % (t[1] // t[0], t[2] // t[0], t[3] // t[0]), t[0] / total) for t in bins.values() if t[0] / total >= .03]


def from_svg(path):
    text = Path(path).read_text(encoding="utf-8", errors="ignore")
    found = []
    for m in re.findall(r"#([0-9A-Fa-f]{6}|[0-9A-Fa-f]{3})\b", text):
        found.append("#" + (m if len(m) == 6 else "".join(ch * 2 for ch in m)).upper())
    for m in re.findall(r"rgb\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\)", text):
        found.append("#%02X%02X%02X" % tuple(int(v) for v in m))
    return count(found)


def from_pptx(path):
    found = []
    with zipfile.ZipFile(path) as z:
        for n in z.namelist():
            if re.match(r"ppt/slides/slide\d+\.xml$", n):
                found += ["#" + v.upper() for v in re.findall(r'<a:srgbClr val="([0-9A-Fa-f]{6})"', z.read(n).decode("utf-8", "ignore"))]
            elif re.match(r"ppt/theme/theme\d+\.xml$", n):
                xml = z.read(n).decode("utf-8", "ignore")
                acc = re.findall(r'<a:accent\d><a:srgbClr val="([0-9A-Fa-f]{6})"', xml)
                if not set(v.upper() for v in acc) & OFFICE_ACCENTS:
                    found += ["#" + v.upper() for v in acc[:2]] * 5   # the template's own first accents count like 5 uses
    return count(found)


def count(colors):
    colors = [c for c in colors if not is_neutral(c)]
    return [(c, colors.count(c) / len(colors)) for c in dict.fromkeys(colors)]


def candidates(paths):
    out = {}
    for p in paths:
        ext = Path(p).suffix.lower()
        got = from_pptx(p) if ext in (".pptx", ".potx") else from_svg(p) if ext == ".svg" else from_image(p)
        for c, w in got:
            out[c] = out.get(c, 0) + w / len(paths)
    return sorted(out.items(), key=lambda t: -t[1])


def pick(cands):
    """Main colour = most used; then up to two more of a clearly different hue."""
    chosen = []
    for c, _ in cands:
        if all(hue_gap(c, d) >= 30 for d in chosen):
            chosen.append(c)
        if len(chosen) == 3:
            break
    return chosen


# ---------- theme ----------
def theme(colors):
    """Theme tokens (ordered dict) from 1–3 brand colours."""
    b1 = darken_to(colors[0], 4.5)
    h, _, s = hls(b1)
    s = min(s, .65)   # steps and background calmer than a vivid brand colour itself
    rest = [darken_to(c, 3.0) for c in colors[1:3]]
    made = [at_luminance(h, s, luminance(GREY_TONES[i])) for i in (4, 6)]   # missing secondaries: the main hue, lighter
    b2, b3 = (rest + made[len(rest):])[:2]
    t = {"brand-1": b1, "brand-2": b2, "brand-3": b3, "wash": at_luminance(h, min(s, .5), luminance(GREY_WASH))}
    t.update(("tone-%d" % (i + 1), at_luminance(h, s, luminance(g))) for i, g in enumerate(GREY_TONES))
    t.update((k, at_luminance(h, s * .6, luminance(g))) for k, g in GREY_BG.items())
    return t


def css(t, note):
    keys = list(t)
    rows = ["  " + ";".join("--%s:%s" % (k, t[k]) for k in keys[i:i + 6]) + ";" for i in range(0, len(keys), 6)]
    return "/* deck theme: brand colours — %s\n   made by deck-kit tools/brand_colors.py. Linked after engine.css, before deck.css. */\n:root{\n%s\n}\n" % (note, "\n".join(rows))


def link_theme(html):
    """deck.html: use themes/brand.css (replaces another active theme or the commented example line)."""
    text = html.read_text(encoding="utf-8")
    tag = '<link rel="stylesheet" href="assets/themes/brand.css">'
    new, n = re.subn(r'<link rel="stylesheet" href="assets/themes/[\w-]+\.css">(?!\s*-->)', tag, text, count=1)
    if not n:
        new, n = re.subn(r'<!-- <link rel="stylesheet" href="assets/themes/[\w-]+\.css"> -->', tag, text, count=1)
    if not n:
        new, n = re.subn(r'(<link rel="stylesheet" href="assets/engine\.css">)', r"\1\n" + tag, text, count=1)
    if new != text:
        html.write_bytes(new.encode("utf-8"))
    return n


def swatch(cands, t, path):
    from PIL import Image, ImageDraw
    W, S = 1100, 60
    rows = [("candidates", [c for c, _ in cands[:10]]), ("brand-1..3 · wash", [t["brand-1"], t["brand-2"], t["brand-3"], t["wash"]]),
            ("tone-1..9", [t["tone-%d" % i] for i in range(1, 10)]), ("background", [t[k] for k in GREY_BG])]
    im = Image.new("RGB", (W, 30 + len(rows) * (S + 40)), "white")
    d = ImageDraw.Draw(im)
    for r, (name, cs) in enumerate(rows):
        y = 20 + r * (S + 40)
        d.text((16, y), name, fill="#333333")
        for k, c in enumerate(cs):
            x = 16 + k * 108
            d.rectangle([x, y + 14, x + 100, y + 14 + S], fill=c, outline="#DDDDDD")
            d.text((x + 6, y + 14 + S - 14), c, fill="#FFFFFF" if contrast(c) >= contrast(c, "#000000") else "#000000")
    path.parent.mkdir(parents=True, exist_ok=True)
    im.save(path)


def selftest():
    import tempfile
    from PIL import Image, ImageDraw
    assert round(contrast("#000000"), 1) == 21.0 and abs(contrast("#767676") - 4.54) < .01
    assert contrast(darken_to("#FFD400", 4.5)) >= 4.5 and contrast(darken_to("#3B5B7A", 4.5)) >= 4.5
    assert abs(luminance(at_luminance(0, .8, luminance("#8E8E93"))) - luminance("#8E8E93")) < .002
    assert is_neutral("#8E8E93") and is_neutral("#FFFFFF") and not is_neutral("#C8102E")
    d = Path(tempfile.mkdtemp())
    im = Image.new("RGBA", (200, 100), (255, 255, 255, 0))
    g = ImageDraw.Draw(im)
    g.rectangle([0, 0, 129, 99], fill=(200, 16, 46, 255))      # red: most pixels
    g.rectangle([130, 0, 179, 99], fill=(31, 42, 68, 255))     # navy
    g.rectangle([180, 0, 199, 99], fill=(40, 40, 40, 255))     # near-black text: ignored
    im.save(d / "logo.png")
    p = pick(candidates([d / "logo.png"]))
    assert len(p) == 2 and hue_gap(p[0], "#C8102E") < 10 and hue_gap(p[1], "#1F2A44") < 10, p
    (d / "logo.svg").write_text('<svg><path fill="#00A3E0"/><path fill="#00a3e0"/><path fill="#fff"/><rect style="fill:rgb(255,199,44)"/></svg>')
    assert pick(candidates([d / "logo.svg"])) == ["#00A3E0", "#FFC72C"]
    t = theme(["#FFC72C"])
    assert contrast(t["brand-1"]) >= 4.5 and contrast(t["brand-2"]) >= 3 and len(t) == 18
    assert all(luminance(t["tone-%d" % i]) > luminance(t["tone-%d" % (i - 1)]) for i in range(2, 10))   # darkest first
    deck = d / "deck"
    (deck / "presentation").mkdir(parents=True)
    h = deck / "presentation" / "deck.html"
    h.write_text('<link rel="stylesheet" href="assets/engine.css">\n<!-- theme --><!-- <link rel="stylesheet" href="assets/themes/navy.css"> -->\n')
    assert link_theme(h) and 'href="assets/themes/brand.css">\n' in h.read_text() and "navy" not in h.read_text()
    assert link_theme(h) and h.read_text().count("brand.css") == 1
    print("brand_colors self-test OK")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("files", nargs="*", help="logo / image / .svg / .pptx")
    ap.add_argument("--colors", help='decided colours, main first: "#C8102E,#1F2A44"')
    ap.add_argument("--out", help="deck folder: write the theme there and switch deck.html to it")
    ap.add_argument("--test", action="store_true")
    a = ap.parse_args()
    if a.test:
        return selftest()
    if a.colors:
        cands = [(c.strip().upper(), 0) for c in a.colors.split(",") if c.strip()]
        bad = [c for c, _ in cands if not re.fullmatch(r"#[0-9A-F]{6}", c)]
        if bad or not cands:
            sys.exit("colours must be #RRGGBB, comma-separated: %s" % (bad or a.colors))
        chosen = [c for c, _ in cands][:3]
    elif a.files:
        cands = candidates(a.files)
        for c, w in cands[:10]:
            print("candidate %s  %4.1f%%  contrast on white %.1f" % (c, w * 100, contrast(c)))
        chosen = pick(cands)
        if not chosen:
            sys.exit("No brand colour found (black / white / grey only) → keep the default theme (no brand.css).")
    else:
        ap.error("give logo / image / pptx files, or --colors")
    t = theme(chosen)
    print("picked %s → brand-1 %s  brand-2 %s  brand-3 %s  (brand-1 contrast on white %.1f)"
          % (", ".join(chosen), t["brand-1"], t["brand-2"], t["brand-3"], contrast(t["brand-1"])))
    root = Path(a.out or ".").resolve()
    if a.out:
        sys.path.insert(0, str(Path(__file__).parent))
        from deckutil import deck_root, find_html
        html = find_html(a.out)
        root = deck_root(html)
        f = html.parent / "assets" / "themes" / "brand.css"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(css(t, "from " + ", ".join(chosen)).encode("utf-8"))
        link_theme(html)
        print("wrote %s and linked it in %s" % (f, html.name))
        rv = html.parent / "assets" / "review.js"
        picked = re.search(r'"theme":\s*"([\w-]+)"', rv.read_text(encoding="utf-8")) if rv.exists() else None
        if picked and picked.group(1) != "brand":   # the colour picked in the review bar wins over deck.html
            print("note: the review bar's 색 is set to '%s' (assets/review.js) — pick 브랜드 there to see these colours" % picked.group(1))
    swatch(cands, t, root / "work" / "brand_colors.png")
    print("colour sample: %s" % (root / "work" / "brand_colors.png"))


if __name__ == "__main__":
    main()
