"""Design tokens: type ramp, spacing, corner radii and semantic colours (Fluent 2 based, Windows 11 look).

main.py owns the user's theme settings; it registers them here with `connect()` at startup, so this module never
imports main.py. Widgets styled through `style()` skip main.py's old regex recolouring and are re-styled from the
tokens whenever the theme or font size changes (see `restyle_all`).
"""
import math
from PyQt6.QtGui import QFont, QFontDatabase

# ---- type: the chosen UI font (Inter by default); Segoe UI Variable gets its optical sizes ----
TYPE = {"caption": 12, "body": 14, "emphasis": 15, "subtitle": 18, "title": 26}  # px
WEIGHT_REGULAR, WEIGHT_MEDIUM, WEIGHT_STRONG, WEIGHT_BOLD = 400, 500, 600, 700
SPACE = {"xs": 4, "s": 8, "m": 12, "l": 16, "xl": 24, "xxl": 32}  # 4 px grid
RADIUS_CONTROL, RADIUS_PANEL = 4, 8
ROW_HEIGHT, CONTROL_HEIGHT = 40, 32
PAGE_MARGIN, SECTION_GAP = 24, 32
FONT_FAMILY = "Inter"
FALLBACK_FAMILY = "Segoe UI"


def font_family(px=14):
    """The chosen UI font; for Segoe UI Variable, its optical size for a text size: Small (<=12), Text, Display (>=20)."""
    families = set(QFontDatabase.families())
    chosen = _provider["family"]()
    if chosen != "Segoe UI Variable":
        return chosen if chosen in families else FALLBACK_FAMILY
    if "Segoe UI Variable Text" not in families:
        return FALLBACK_FAMILY
    if px <= 12:
        return "Segoe UI Variable Small"
    return "Segoe UI Variable Display" if px >= 20 else "Segoe UI Variable Text"


# ---- colours ----
SURFACES = {  # appearance: (base, layer, layer_alt, text, text_secondary) — neutral, no purple tint
    "Dark": ((20, 20, 24), (28, 28, 33), (36, 36, 42), (236, 236, 240), (162, 162, 172)),
    "Ash": ((43, 45, 49), (50, 52, 57), (58, 60, 66), (236, 237, 241), (170, 172, 180)),
    "Onyx": ((4, 4, 6), (14, 14, 17), (22, 22, 26), (232, 232, 236), (156, 156, 166)),
    "Cozy": ((30, 33, 40), (40, 39, 56), (53, 52, 70), (210, 214, 224), (160, 166, 180)),
    "Light": ((243, 243, 246), (255, 255, 255), (236, 236, 241), (26, 26, 30), (92, 92, 104)),
}
SEMANTIC = {  # name: (dark-theme colour, light-theme colour) — readable as text and as dots/bars
    "success": ((63, 185, 80), (26, 127, 55)),
    "warning": ((210, 153, 34), (154, 103, 0)),
    "error": ((248, 81, 73), (207, 34, 46)),
    "info": ((88, 166, 255), (9, 105, 218)),
}

_provider = {"theme": None, "font_scale": lambda: 1.0, "raw_set_style_sheet": None, "appearance": lambda: "Dark",
             "family": lambda: FONT_FAMILY, "surface_alpha": lambda: 1.0, "biome_colors": lambda: {}}


def connect(theme, font_scale, raw_set_style_sheet, appearance, family=None, surface_alpha=None, biome_colors=None):
    """main.py hands over: theme() -> its token dict, the font scale, Qt's original setStyleSheet, the appearance,
    and the chosen font family."""
    _provider.update(theme=theme, font_scale=font_scale, raw_set_style_sheet=raw_set_style_sheet, appearance=appearance)
    if family is not None:
        _provider["family"] = family
    if surface_alpha is not None:
        _provider["surface_alpha"] = surface_alpha
    if biome_colors is not None:
        _provider["biome_colors"] = biome_colors


def surface_alpha():
    """How solid cards are: 1 on the flat background; over a picture, the main panel transparency setting."""
    return _provider["surface_alpha"]()


def _mix(a, b, t):
    return tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))


def luminance(rgb):
    def channel(c):
        c /= 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (channel(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b):
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def readable(color, background, minimum=4.5):
    """The colour, darkened (light theme) or lightened (dark theme) just enough to read as text on the background."""
    toward = (0, 0, 0) if luminance(background) > 0.5 else (255, 255, 255)
    for step in range(21):
        candidate = _mix(color, toward, step / 20)
        if contrast(candidate, background) >= minimum:
            return candidate
    return toward


def colors():
    """Semantic colour tokens for the current theme (RGB tuples)."""
    t = _provider["theme"]() if _provider["theme"] else {"accent": (181, 140, 240), "light": False}
    mode = _provider["appearance"]()
    light = mode == "Light"
    base, layer, layer_alt, text, text2 = SURFACES.get(mode, SURFACES["Dark"])
    accent = t["accent"]
    on_accent = (255, 255, 255) if contrast((255, 255, 255), accent) >= 3.0 else (20, 20, 24)
    c = {"light": light, "base": base, "layer": layer, "layer_alt": layer_alt, "text": text, "text_secondary": text2,
         "text_disabled": _mix(text2, layer, 0.45), "border": _mix(layer, text, 0.12), "border_strong": _mix(layer, text, 0.22),
         "hover": _mix(layer, text, 0.06), "pressed": _mix(layer, text, 0.10),
         "accent": accent, "accent_hover": _mix(accent, (255, 255, 255), 0.12), "accent_pressed": _mix(accent, (0, 0, 0), 0.12),
         "on_accent": on_accent, "focus": accent, "scrim": base, "accent_text": readable(accent, layer),
         "card": _mix(layer, base, 0.45) if light else _mix(layer, text, 0.035)}  # grouped rows / tiles sit on this
    for name, (dark, bright) in SEMANTIC.items():
        c[name] = bright if light else dark
    return c


def rgb(color, alpha=None):
    return f"rgb({color[0]}, {color[1]}, {color[2]})" if alpha is None else f"rgba({color[0]}, {color[1]}, {color[2]}, {alpha})"


def px(size):
    """A pixel size scaled with the user's font size setting."""
    return max(1, round(size * _provider["font_scale"]()))


def qfont(role="body", weight=WEIGHT_REGULAR):
    size = TYPE[role]
    f = QFont(font_family(size))
    f.setPixelSize(px(size))
    f.setWeight(QFont.Weight(weight))
    return f


def style(widget, css):
    """Apply design-system CSS directly (skipping the old recolouring), and mark the widget for re-styling."""
    widget.setProperty("_ds", True)
    setter = _provider["raw_set_style_sheet"]
    (setter or type(widget).setStyleSheet)(widget, css)


def restyle_all(app):
    """Re-run every design-system widget's `restyle()` (after a theme or font size change)."""
    for widget in app.allWidgets():
        restyle = getattr(widget, "restyle", None)
        if callable(restyle) and widget.property("_ds"):
            restyle()


# ---- biome identity: one colour per biome, shown as a small dot wherever the biome appears ----
# Biome colours from the Sol's RNG Biome Infographic (Sol's RNG Wiki, v2.11): each biome's card colour.
BIOME_COLORS = {"Glitched": (64, 214, 196), "Dreamspace": (246, 96, 214), "Cyberspace": (56, 156, 255),
                "Singularity": (255, 122, 54), "Radiant Forest": (178, 120, 255), "Lost Forest": (58, 206, 92),
                "Star Fall": (92, 116, 255), "Starfall": (92, 116, 255), "Corruption": (150, 84, 255),
                "Null": (170, 170, 178), "Hell": (232, 44, 40), "Heaven": (250, 206, 92), "Sand Storm": (222, 164, 96),
                "Rainy": (66, 120, 230), "Snowy": (170, 210, 245), "Windy": (110, 190, 220),
                "Jester": (255, 160, 64), "Void Coin": (236, 196, 72), "Rin": (196, 128, 214), "Mari": (150, 190, 255)}
_EXTRA_BIOME_COLORS = ((120, 200, 200), (200, 160, 255), (255, 200, 140), (140, 180, 255), (220, 140, 180))


# Row colours taken from a biome's icon where its banner art misses them (darkest first). Radiant Forest: the icon's
# near-black sky, its deep and lighter blues and its pink-magenta glow (measured from biome_icons/radiant_forest.png).
BIOME_PALETTES = {"Radiant Forest": [(4, 4, 24), (45, 53, 181), (70, 80, 220), (215, 95, 215)]}

# Biomes whose rows show their other colours more often (their clouds reach the brighter colours more).
BIOME_MORE_COLOUR = {"Cyberspace", "Star Fall", "Starfall", "Radiant Forest", "Jester", "Void Coin"}


def biome_color(name):
    """The biome's colour: the one you picked, else its own (your categories get a stable one from a small palette),
    made readable on the theme."""
    picked = (_provider["biome_colors"]() or {}).get(name)
    if picked:
        return tuple(picked)[:3]  # exactly what you picked
    return default_biome_color(name)


def default_biome_color(name):
    """A biome's own colour: the infographic's, or the one your category got when you made it."""
    own = (_provider["biome_colors"]() or {}).get(f"default:{name}")
    color = BIOME_COLORS.get(name) or (tuple(own)[:3] if own else None) or \
        _EXTRA_BIOME_COLORS[sum(map(ord, name or "?")) % len(_EXTRA_BIOME_COLORS)]
    return readable(color, colors()["layer"], 2.4)


def biome_glass(color, light=False):
    """A biome card's tint: one flat, see-through layer of a deep shade of its colour (no gradient), and a border
    of the colour itself. (fill, border) as RGBA tuples."""
    if light:
        return (*color, 40), (*color, 120)
    return (*_mix(color, (0, 0, 0), 0.35), 72), (*color, 96)


def fresh_category_color(used):
    """A colour for a new category that stands apart: the hue furthest from every biome colour already in use,
    bright and fairly saturated like the infographic's."""
    def hue(rgb):
        r, g, b = (v / 255 for v in rgb)
        hi, lo = max(r, g, b), min(r, g, b)
        if hi - lo < 0.12:
            return None  # grey: no hue to keep away from
        if hi == r:
            h = ((g - b) / (hi - lo)) % 6
        elif hi == g:
            h = (b - r) / (hi - lo) + 2
        else:
            h = (r - g) / (hi - lo) + 4
        return h / 6
    hues = [h for h in (hue(c) for c in used) if h is not None]
    best = max((i / 36 for i in range(36)),
               key=lambda h: min((min(abs(h - u), 1 - abs(h - u)) for u in hues), default=1))
    import colorsys
    return tuple(round(v * 255) for v in colorsys.hsv_to_rgb(best, 0.62, 0.96))


def biome_dot(name, text=None):
    """Rich text: a coloured dot and the biome name (or the given text)."""
    return f"<span style='color:{rgb(biome_color(name))}'>●</span>&nbsp;&nbsp;{text if text is not None else name}"


def _to_oklab(rgb):
    def lin(c):
        c /= 255
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (lin(c) for c in rgb)
    l = (0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b) ** (1 / 3)
    m = (0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b) ** (1 / 3)
    s = (0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b) ** (1 / 3)
    return (0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s,
            1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s,
            0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s)


def _from_oklab(L, A, B):
    """sRGB 0-255, or None when it falls outside what a screen can show."""
    l = (L + 0.3963377774 * A + 0.2158037573 * B) ** 3
    m = (L - 0.1055613458 * A - 0.0638541728 * B) ** 3
    s = (L - 0.0894841775 * A - 1.2914855480 * B) ** 3
    out = []
    for c in (4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
              -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
              -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s):
        if c < -1e-4 or c > 1 + 1e-4:
            return None
        c = min(1.0, max(0.0, c))
        out.append(round(255 * (c * 12.92 if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055)))
    return tuple(out)


def even_glow(color, lightness):
    """The colour at a fixed perceived brightness (OKLab lightness, which matches how bright colours look to the
    eye: blue and yellow at the same number look equally bright), keeping its hue. Saturation is eased down only
    as far as needed for a screen to show it."""
    L, A, B = _to_oklab(color)
    if math.hypot(A, B) > 0.1 and 5 <= math.degrees(math.atan2(B, A)) <= 38:  # reds (not orange or pink): keep them red, not pink
        lightness = max(lightness, L)  # (and never darker than the red itself on the light theme)
        for boost in (1.25, 1.1, 1.0):  # clearly red, but not a harsh, fully saturated red
            for k in range(16):
                rgb = _from_oklab(lightness - k * 0.01, A * boost, B * boost)
                if rgb:
                    return tuple(round(v * 0.78) for v in rgb)  # softer than the other lights: red catches the eye
        lightness -= 0.15
    for k in range(40):
        rgb = _from_oklab(lightness, A * (1 - k / 40), B * (1 - k / 40))
        if rgb:
            return rgb
    return _from_oklab(lightness, 0.0, 0.0)


GLOW_LIGHTNESS = (0.77, 0.56)  # dark theme, light theme: every glowing light (stars, status and biome dots) is this bright


def glow_color(color):
    """A light's colour at one even brightness, so no colour glows brighter or fainter than the rest (blue and purple
    used to look dim, yellow and cyan glaring). Black, white and greys give a grey light."""
    return even_glow(color, GLOW_LIGHTNESS[0 if luminance(colors()["layer"]) < 0.3 else 1])
