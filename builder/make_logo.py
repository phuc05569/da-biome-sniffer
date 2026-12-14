"""Draw the flat TERVA logo files (run from builder/: python make_logo.py).

Mark only (no text): app icon, exe icon, tray, title bar, notifications, Discord app icon.
TERVA text alone: the app name in the title bar, loading card and About.
Mark + TERVA text: README header and other big spaces where the name isn't written next to it.
All shapes are flat polygons on a 1536x1024 design grid, drawn 4x larger and scaled down for smooth edges.
"""
from pathlib import Path

from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
WHITE, INK, PURPLE, TILE = (255, 255, 255, 255), (21, 19, 31, 255), (124, 108, 242, 255), (21, 19, 31, 255)
SS = 4  # supersampling

# The T mark: main T (bar + left stem), the thin second stem, and the purple slab. Diagonals are all 45 degrees.
MARK = [
    [(552, 287), (870, 287), (772, 385), (772, 560), (710, 622), (710, 397), (757, 350), (615, 350)],
    [(792, 405), (832, 365), (832, 482), (792, 522)],
]
SLAB = [(900, 287), (1024, 287), (954, 357), (830, 357)]

# TERVA in a wide, flat style (vertical strokes 32, horizontal 17); the A has no crossbar like the original.
TOP, MID1, BOT = 683, 734, 760  # MID1: bottom of the R bowl
TEXT = [
    [(400, TOP), (522, TOP), (522, 700), (477, 700), (477, BOT), (445, BOT), (445, 700), (400, 700)],  # T
    [(563, TOP), (668, TOP), (668, 700), (595, 700), (595, 713), (660, 713), (660, 730), (595, 730),
     (595, 743), (668, 743), (668, BOT), (563, BOT)],  # E
    [(718, TOP), (750, TOP), (750, BOT), (718, BOT)],  # R stem
    [(868, TOP), (905, TOP), (935, 733), (965, TOP), (1003, TOP), (953, BOT), (917, BOT)],  # V
    [(1015, BOT), (1065, TOP), (1103, TOP), (1152, BOT), (1116, BOT), (1084, 710), (1052, BOT)],  # A
    [(772, MID1), (806, MID1), (833, BOT), (799, BOT)],  # R leg
]


def _r_bowl(d, color, s):
    """R's bowl: a rounded box from the stem, with its hole."""
    d.rounded_rectangle([745 * s, TOP * s, 833 * s, MID1 * s], radius=17 * s, fill=color)
    d.rectangle([745 * s, TOP * s, 790 * s, MID1 * s], fill=color)  # square where it meets the stem
    d.rounded_rectangle([750 * s, 700 * s, 801 * s, 717 * s], radius=4 * s, fill=(0, 0, 0, 0))


def draw(box, text, color, bg=None, size=None, pad=0.08, radius=0.22, mark=True):
    """The logo cropped to `box` (design coordinates) with padding; optionally on a rounded tile `bg`."""
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    side = max(w, h) * (1 + 2 * pad) if bg else None
    cw, ch = (side, side) if bg else (w * (1 + 2 * pad), h * (1 + 2 * pad))
    ox, oy = (cw - w) / 2 - x0, (ch - h) / 2 - y0
    big = Image.new("RGBA", (int(cw * SS), int(ch * SS)), (0, 0, 0, 0))
    d = ImageDraw.Draw(big)
    if bg:
        d.rounded_rectangle([0, 0, big.width - 1, big.height - 1], radius=int(min(big.size) * radius), fill=bg)
    layer = Image.new("RGBA", big.size, (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)

    def poly(points, c):
        ld.polygon([((x + ox) * SS, (y + oy) * SS) for x, y in points], fill=c)

    if mark:
        for p in MARK:
            poly(p, color)
        poly(SLAB, PURPLE)
    if text:
        for p in TEXT:
            poly(p, color)
        bowl = Image.new("RGBA", big.size, (0, 0, 0, 0))
        bd = ImageDraw.Draw(bowl)
        bd.rounded_rectangle([(745 + ox) * SS, (TOP + oy) * SS, (833 + ox) * SS, (MID1 + oy) * SS], radius=17 * SS, fill=color)
        bd.rectangle([(745 + ox) * SS, (TOP + oy) * SS, (790 + ox) * SS, (MID1 + oy) * SS], fill=color)
        bd.rounded_rectangle([(750 + ox) * SS, (700 + oy) * SS, (801 + ox) * SS, (717 + oy) * SS], radius=4 * SS,
                             fill=(0, 0, 0, 0))
        layer = Image.alpha_composite(layer, bowl)
    big = Image.alpha_composite(big, layer)
    return big.resize(size or (int(cw), int(ch)), Image.LANCZOS)


MARK_BOX = (552, 287, 1024, 622)
FULL_BOX = (400, 287, 1152, 760)
TEXT_BOX = (400, TOP, 1152, BOT)

if __name__ == "__main__":
    art = HERE.parent / "assets" / "brand"
    art.mkdir(parents=True, exist_ok=True)
    for name, color in (("light", WHITE), ("dark", INK)):  # light = for dark backgrounds
        draw(MARK_BOX, False, color).save(art / f"terva-mark-{name}.png")
        draw(FULL_BOX, True, color).save(art / f"terva-logo-{name}.png")
        draw(TEXT_BOX, True, color, pad=0, mark=False, size=(752 * 2, 77 * 2)).save(art / f"terva-text-{name}.png")
    # Square icons for Discord and other profile pictures (they round the corners themselves): even space all round.
    sq = draw(MARK_BOX, False, WHITE, bg=TILE, pad=0.22, radius=0, size=(1024, 1024))
    sq.save(art / "terva-icon-square.png")
    draw(MARK_BOX, False, WHITE, pad=0.22, bg=(0, 0, 0, 0), radius=0, size=(1024, 1024)).save(art / "terva-icon-square-transparent.png")
    tile = draw(MARK_BOX, False, WHITE, bg=TILE, pad=0.2, size=(512, 512))
    tile.save(HERE / "app_logo.png")
    tile.save(HERE / "app_logo.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print("logo files written")
