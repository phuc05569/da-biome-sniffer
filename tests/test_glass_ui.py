"""Offline checks for the glass restyle of old flat-grey stylesheets and the sidebar pill's stretch motion.

Run: python tests/test_glass_ui.py
"""
import ast
import re
from pathlib import Path

SRC = (Path(__file__).resolve().parent.parent / "main.py").read_text(encoding="utf-8")
WANTED = {"_CSS_COLOR", "_neutral_grey", "glass_css", "_smootherstep", "APPEARANCES", "ACCENTS", "_theme_cache",
          "_mix", "_hex_rgb", "_luminance", "resolved_appearance", "theme", "theme_for", "accent_pair", "SAKURA_ROLES", "_THEME_COLOR", "_GRADIENT",
          "_parse_color", "_fmt_color", "_map_color", "_neutral_text", "theme_css"}


def names(node):
    if isinstance(node, ast.FunctionDef):
        return {node.name}
    if isinstance(node, ast.Assign):
        out = set()
        for target in node.targets:
            out |= {e.id for e in target.elts} if isinstance(target, ast.Tuple) else {getattr(target, "id", None)}
        return out
    return set()


tree = ast.parse(SRC)
nodes = [n for n in tree.body if names(n) & (WANTED | {"DEFAULT_APPEARANCE"})]
assert WANTED <= set().union(*(names(n) for n in nodes))
transparency = [0]
CONFIG = {}
ns = {"re": re, "ui_transparency": lambda: transparency[0], "CONFIG_DATA": CONFIG,
      "QApplication": type("NoApp", (), {"instance": staticmethod(lambda: None)}), "Qt": None}
exec(compile(ast.Module(body=nodes, type_ignores=[]), "main.py", "exec"), ns)
grey, glass, ease = ns["_neutral_grey"], ns["glass_css"], ns["_smootherstep"]

# which colours count as the old flat dark greys
assert grey("#2d2d2d") == 45 and grey("#444") == 68 and grey("rgba(30, 30, 30, 180)") == 30
for keep in ("#e8739f", "#ffffff", "#000", "#111111", "rgba(45, 45, 45, 0)", "#4CAF50"):
    assert grey(keep) is None, keep

css = "QLineEdit { background-color: #2d2d2d; border: 1px solid #444; color: #e0e0e0; } QPushButton:hover { background: #e8739f; }"
out = glass(css)
assert "#2d2d2d" not in out and "#444" not in out, out
assert "color: #e0e0e0" in out and "background: #e8739f" in out, "text and pink must stay"
assert "border: 1px solid rgba(" in out
assert "alternate-background-color: rgba(" in glass("alternate-background-color: #2a2a2a;")
assert "border-bottom: 1px solid rgba(" in glass("border-bottom: 1px solid #3a3a3a;")
assert glass("background-color: #2d2d2d;") == glass(glass("background-color: #2d2d2d;")), "re-styling must be stable"

# fill depth follows the menu opacity
solid = glass("background-color: #2d2d2d;")
transparency[0] = 90
assert glass("background-color: #2d2d2d;") != solid
alpha = lambda s: int(re.search(r",\s*(\d+)\)", s).group(1))
assert alpha(glass("background-color: #2d2d2d;")) < alpha(solid)

# themes: Sakura keeps the original pink, other accents recolour it, the gradient switch flattens buttons
theme_css = ns["theme_css"]
btn = "QPushButton { background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #e8739f, stop:1 #b04e86); color: white; }"
assert "#e8739f" in theme_css(btn) and "#b04e86" in theme_css(btn)
CONFIG.update(ui_accent="Ocean")
assert "#4f9cf0" in theme_css(btn) and "#e8739f" not in theme_css(btn)
CONFIG.update(ui_gradient=False)
assert "qlineargradient" not in theme_css(btn) and "background: #4f9cf0" in theme_css(btn)
CONFIG.update(ui_gradient=True, ui_accent="Gold")
assert "color: #18161c" in theme_css(btn), theme_css(btn)  # dark text on gold buttons, white would be unreadable
CONFIG.update(ui_accent="Sakura", ui_appearance="Light")
light_label = theme_css("QLabel { color: #e0e0e0; }")
assert re.search(r"color: #[0-3]", light_label), light_label  # light mode: light-grey text becomes dark
assert "color: #ffffff" in theme_css(btn)  # text on the accent button stays white
assert "rgba(255, 255, 255" in glass("background-color: #2d2d2d;")  # light glass
CONFIG.update(ui_appearance="Dark")
bar = "QScrollBar::handle { background: qlineargradient(stop:0 #e8739f, stop:1 #b04e86); }"
assert "qlineargradient" in theme_css(bar)  # Gradient on: everything keeps its gradient
CONFIG.update(ui_gradient=False)
assert "qlineargradient" not in theme_css(bar)  # Gradient off: everything is flat
CONFIG.update(ui_gradient=True)
assert "#f85149" in theme_css("QLabel { color: #ff5555; }")  # neon status red becomes a calmer red

# smootherstep starts and ends at rest
assert ease(-1) == 0 and ease(0) == 0 and ease(1) == 1 and ease(2) == 1 and abs(ease(0.5) - 0.5) < 1e-9
print("glass UI checks passed")
