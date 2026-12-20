# SPDX-License-Identifier: GPL-3.0-only
import re
from pathlib import Path

DEFAULT_COLORS = {
    "light": {"foreground": "#202b3b", "background": "#f3f5f7"},
    "dark": {"foreground": "#e7edf7", "background": "#11151d"},
}


def valid_color(value):
    return isinstance(value, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", value) is not None


def saved_colors(settings, mode):
    return {
        role: value.lower()
        for role in DEFAULT_COLORS[mode]
        if valid_color(value := settings.value(f"theme_colors/{mode}/{role}"))
    }


def blend(background, foreground, amount):
    channels = [
        round(int(background[i:i + 2], 16) * (1 - amount)
              + int(foreground[i:i + 2], 16) * amount)
        for i in (1, 3, 5)
    ]
    return "#" + "".join(f"{channel:02x}" for channel in channels)


def stylesheet(base, mode, colors=None):
    mode = mode if mode in DEFAULT_COLORS else "dark"
    colors = {key: value for key, value in (colors or {}).items()
              if key in DEFAULT_COLORS[mode] and valid_color(value)}
    checked_bg = "#d4eee7" if mode == "light" else "#304b50"
    if colors:
        palette = DEFAULT_COLORS[mode] | colors
        bg, fg = palette["background"], palette["foreground"]
        # 선택한 목록과 달리 아이콘은 켜져 있어도 전경색을 그대로 쓴다.
        checked_bg = blend(bg, fg, .12)
        replacements = {
            "#11151d": bg, "#e7edf7": fg, "#99a9bf": blend(bg, fg, .75),
            "#19212d": blend(bg, fg, .04), "#242e3e": blend(bg, fg, .08),
            "#35425a": blend(bg, fg, .3), "#2c384b": blend(bg, fg, .3),
            "#1b2330": blend(bg, fg, .05), "#304b50": fg, "#a2f5d9": bg,
            "#87ddc4": fg, "#2b384b": blend(bg, fg, .3),
            "#607087": blend(bg, fg, .5), "#8caaa2": blend(bg, fg, .5),
        }
        # Replace once so a chosen color cannot be mistaken for another old token.
        base = re.sub(r"#[0-9a-fA-F]{6}", lambda m: replacements.get(m[0], m[0]), base)
    elif mode == "light":
        for dark, light in {
            "#11151d": "#f3f5f7",
            "#e7edf7": "#202b3b",
            "#99a9bf": "#526078",
            "#19212d": "#ffffff",
            "#242e3e": "#ffffff",
            "#35425a": "#b7c4d3",
            "#2c384b": "#c8d0dc",
            "#1b2330": "#e5e9ef",
            "#304b50": "#d4eee7",
            "#a2f5d9": "#114d3b",
            "#87ddc4": "#12624e",
            "#2b384b": "#ccd5df",
        }.items():
            base = base.replace(dark, light)
    icon = (Path(__file__).resolve().parents[1] / "assets/check.svg").as_posix()
    return (
        base
        + f"""
QPushButton#headerIcon:checked {{ background: {checked_bg}; }}
QCheckBox {{ spacing: 8px; padding: 4px 0; }}
QCheckBox::indicator {{ width: 21px; height: 21px; border: 2px solid #7c8ea8;
    border-radius: 5px; background: transparent; }}
QCheckBox::indicator:checked {{ background: #8cddc5; border-color: #438e78;
    image: url("{icon}"); }}
QCheckBox::indicator:disabled {{ border-color: #697586; }}
QFrame#separator {{ background: #7c8ea8; max-height: 1px; margin: 9px 0; }}
QSpinBox, QDoubleSpinBox, QLineEdit {{ border: 1px solid #7c8ea8; border-radius: 5px;
    padding: 5px; min-height: 20px; }}
"""
    )
