# SPDX-License-Identifier: GPL-3.0-only
import re
from functools import cache
from pathlib import Path

from PySide6.QtCore import QTemporaryDir

from .icons import PATHS

DEFAULT_COLORS = {
    "light": {"foreground": "#192438", "background": "#f3f5f9"},
    "dark": {"foreground": "#eff4fa", "background": "#12161e"},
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


STYLE = """
QWidget { background: transparent; color: #eff4fa; font-size: 14px;
    font-family: "Segoe UI", "Apple SD Gothic Neo", "Malgun Gothic", sans-serif; }
QMainWindow, QDialog, QMenu, QScrollArea#optionsPanel, QWidget#workspace {
    background: #12161e; color: #eff4fa; }
QDialog#metronomeSettings, QDialog#floatingSettings { background: #1c222d;
    border: 1px solid #353f50; }
QFrame#card, QFrame#playbackTransport, QFrame#guide { background: #1c222d;
    border: 1px solid #2c3544; border-radius: 16px; }
QWidget#scoreSurface { background: #0d1118; }
QLabel#title { font-size: 20px; font-weight: 700; }
QLabel#track { font-size: 17px; font-weight: 600; }
QLabel#section { font-size: 16px; font-weight: 600; }
QLabel#glyph { color: white; background: #1068d6; border-radius: 9px; }
QLabel#glyph[symbol="wave"] { background: #087e76; }
QLabel#glyph[symbol="repeat"] { background: #7554bc; }
QLabel#glyph[symbol="speed"] { background: #ab5318; }
QLabel#glyph[symbol="export"] { background: #087668; }
QLabel#metronomeState, QLabel#speed, QLabel#currentVersion,
QLabel#playbackCacheCount { color: #72b4ff; font-weight: 600; }
QLabel#speed { font-size: 20px; }
QLabel#subtitle, QLabel#muted, QLabel#caption, QLabel#updateStatus {
    color: #afbdcf; font-size: 13px; }
QLabel#caption, QLabel#playbackCacheCount, QLabel#currentVersion { font-size: 12px; }
QLabel#currentVersion { background: #203957; padding: 4px 8px; border-radius: 7px; }
QLabel#clock { font-size: 13px; font-weight: 600; }
QPushButton, QComboBox, QLineEdit, QAbstractSpinBox {
    background: #272f3d; border: 1px solid #353f50; border-radius: 9px;
    padding: 6px 10px; min-height: 20px; selection-background-color: #1068d6;
    selection-color: white; }
QAbstractSpinBox { padding: 6px 5px 6px 10px; }
QAbstractSpinBox QLineEdit { border: 0; padding: 0; min-height: 0;
    background: transparent; }
QComboBox { padding: 6px 8px; }
QPushButton { font-weight: 500; }
QPushButton#iconButton, QPushButton#headerIcon { padding: 5px; }
QWidget#appHeader QPushButton#headerIcon { min-height: 28px; }
QFrame#playbackTransport QPushButton#primary { min-height: 28px; border-radius: 12px; }
QPushButton#openMagicFile, QPushButton#loadCachedAudio { padding: 6px; }
QPushButton#metroSummary { font-size: 13px; padding: 6px 8px; font-weight: 600; }
QPushButton#updateCheck, QPushButton#small { font-size: 13px; padding: 3px 8px; }
QPushButton:enabled:hover, QComboBox:enabled:hover { background: #303c50; }
QPushButton:enabled:pressed { background: #244a77; }
QPushButton:checked, QPushButton#headerIcon:checked, QPushButton#openMagicFile {
    background: #203957; color: #72b4ff; border-color: #31537d; }
QPushButton#openMagicFile:enabled:hover, QPushButton:checked:hover { background: #244a77; }
QPushButton:disabled, QComboBox:disabled, QAbstractSpinBox:disabled, QLineEdit:disabled {
    color: #8896aa; background: #202733; border-color: #2c3544; }
QPushButton#primary, QDialogButtonBox QPushButton:default {
    background: #1068d6; color: white; border-color: #1068d6; font-weight: 600; }
QPushButton#primary:enabled:hover, QDialogButtonBox QPushButton:default:hover {
    background: #075abc; border-color: #075abc; }
QPushButton#primary:enabled:pressed { background: #074b9a; }
QPushButton#primary:disabled, QDialogButtonBox QPushButton:default:disabled {
    background: #294264; color: #a9c6e9; border-color: #294264; }
QPushButton:focus, QComboBox:focus, QAbstractSpinBox:focus, QLineEdit:focus,
QPushButton#headerIcon:focus, QPushButton#openMagicFile:focus, QPushButton#primary:focus,
QListWidget:focus, QPlainTextEdit:focus { border-color: #72b4ff; }
QCheckBox { spacing: 8px; padding: 3px 0; }
QCheckBox:disabled { color: #8896aa; }
QCheckBox::indicator, QListWidget::indicator { width: 17px; height: 17px;
    border: 1px solid #8292aa; border-radius: 6px; background: #272f3d; }
QCheckBox::indicator:checked, QListWidget::indicator:checked {
    background: #1068d6; border-color: #1068d6; image: url("@check"); }
QCheckBox::indicator:disabled { border-color: #465367; background: #303c50; }
QCheckBox::indicator:checked:disabled { background: #536786; }
QCheckBox::indicator:focus, QCheckBox::indicator:hover:enabled { border-color: #72b4ff; }
QFrame#separator { background: #353f50; max-height: 1px; border: none; }
QListWidget, QPlainTextEdit, QTableWidget, QComboBox QAbstractItemView {
    background: #171d27; border: 1px solid #353f50; border-radius: 9px; padding: 4px;
    selection-background-color: #203957; selection-color: #72b4ff; outline: none;
    gridline-color: #353f50; alternate-background-color: #202733; }
QComboBox QAbstractItemView { border-radius: 3px; background: #1c222d; }
QListWidget::item, QComboBox QAbstractItemView::item { padding: 7px; border-radius: 6px; }
QListWidget::item:selected { background: #203957; color: #72b4ff; }
QHeaderView::section, QTableCornerButton::section { background: #272f3d; color: #afbdcf;
    border: 0; padding: 5px; }
QSlider:horizontal { min-height: 24px; }
QSlider::groove:horizontal { background: #38465c; height: 5px; border-radius: 2px; }
QSlider::sub-page:horizontal { background: #388fff; border-radius: 2px; }
QSlider::handle:horizontal { background: white; border: 1px solid #95adcc;
    width: 17px; height: 17px; margin: -7px 0; border-radius: 9px; }
QSlider::handle:horizontal:focus, QSlider::handle:horizontal:hover { border-color: #1068d6; }
QProgressBar { border: 1px solid #353f50; border-radius: 6px; text-align: center; }
QProgressBar::chunk { background: #1068d6; }
QSplitter::handle { background: transparent; }
QSplitter::handle:hover { background: #31537d; border-radius: 4px; }
QScrollArea { border: 0; }
QAbstractScrollArea::corner { background: transparent; border: 0; }
QScrollBar:vertical { width: 10px; background: transparent; }
QScrollBar:horizontal { height: 10px; background: transparent; }
QScrollBar::handle:vertical { margin: 1px 2px; min-height: 32px;
    border-radius: 3px; background: #53647d; }
QScrollBar::handle:horizontal { margin: 2px 1px; min-width: 32px;
    border-radius: 3px; background: #53647d; }
QScrollBar::handle:hover { background: #72b4ff; }
QScrollBar::handle:disabled { background: transparent; }
QScrollBar::sub-line, QScrollBar::add-line { height: 0; width: 0; }
QScrollBar::sub-page, QScrollBar::add-page { background: transparent; }
QToolTip { color: #eff4fa; background: #272f3d; border: 1px solid #353f50; padding: 6px; }
QFrame#navigator { background: #222b39; border-radius: 12px; }
QPushButton#jump { background: transparent; border: 1px solid transparent;
    color: #afbdcf; padding: 4px 5px; }
QPushButton#jump:hover { color: #eff4fa; }
QPushButton#jump:checked { color: #72b4ff; background: #1c222d;
    border-color: #353f50; font-weight: 600; }
QPushButton#jump:focus { border-color: #72b4ff; }
""".replace("@check", (Path(__file__).resolve().parents[1] / "assets/check.svg").as_posix())


LIGHT = {
    "#12161e": "#f3f5f9", "#eff4fa": "#192438", "#afbdcf": "#53627a",
    "#1c222d": "#ffffff", "#2c3544": "#dee4ec", "#353f50": "#d6dfeb",
    "#272f3d": "#f6f8fb", "#303c50": "#e9eff7", "#171d27": "#f8f9fc",
    "#0d1118": "#e8ecf2", "#72b4ff": "#095fbe", "#388fff": "#0969da",
    "#1068d6": "#0969da", "#203957": "#e8f2ff", "#244a77": "#d6e9ff",
    "#31537d": "#bed7f7", "#294264": "#d9e9fc", "#a9c6e9": "#466998",
    "#202733": "#f1f4f8", "#8896aa": "#6b7890", "#8292aa": "#8999b0",
    "#465367": "#c7d0de", "#536786": "#819cbe", "#38465c": "#d7deea",
    "#53647d": "#b7c1d2", "#222b39": "#e5eaf2",
}


@cache
def _control_arrows():
    # QSS는 SVG 바이트를 직접 읽지 못한다. 앱을 닫으면 임시 아이콘도 함께 지운다.
    directory = QTemporaryDir()
    if directory.isValid():
        for theme, color in (("light", "#465979"), ("dark", "#bbcce1")):
            for name in ("Up", "Down"):
                svg = (
                    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" '
                    f'fill="none" stroke="{color}" stroke-width="2.5" '
                    'stroke-linecap="round" stroke-linejoin="round">'
                    f'{PATHS["chevron" + name]}</svg>'
                )
                Path(directory.filePath(theme + name + ".svg")).write_text(svg, encoding="utf8")
    return directory


def control_style(mode):
    try:
        arrows = _control_arrows()
    except OSError:
        return ""
    if not arrows.isValid():
        return ""
    prefix = arrows.filePath(mode)
    return f"""
QComboBox::drop-down {{ subcontrol-origin: padding; subcontrol-position: top right;
    width: 26px; border: 0; background: transparent; }}
QComboBox::down-arrow {{ image: url("{prefix}Down.svg"); width: 15px; height: 15px; }}
QAbstractSpinBox::up-button, QAbstractSpinBox::down-button {{
    subcontrol-origin: padding; width: 22px; border: none; background: transparent; }}
QAbstractSpinBox::up-button {{ subcontrol-position: top right; }}
QAbstractSpinBox::down-button {{ subcontrol-position: bottom right; }}
QAbstractSpinBox::up-arrow {{ image: url("{prefix}Up.svg"); width: 13px; height: 13px; }}
QAbstractSpinBox::down-arrow {{ image: url("{prefix}Down.svg"); width: 13px; height: 13px; }}
"""


def stylesheet(base, mode, colors=None):
    mode = mode if mode in DEFAULT_COLORS else "dark"
    colors = {key: value for key, value in (colors or {}).items()
              if key in DEFAULT_COLORS[mode] and valid_color(value)}
    replacements = LIGHT.copy() if mode == "light" else {}
    if colors:
        palette = DEFAULT_COLORS[mode] | colors
        bg, fg = palette["background"], palette["foreground"]
        replacements.update({"#12161e": bg, "#eff4fa": fg, "#72b4ff": fg})
        for amount, tokens in (
            (.04, ("#1c222d", "#171d27", "#0d1118")),
            (.08, ("#272f3d", "#202733", "#222b39")),
            (.13, ("#203957", "#303c50", "#244a77")),
            (.22, ("#2c3544", "#353f50", "#31537d", "#38465c")),
            (.42, ("#53647d", "#8292aa", "#465367")),
            (.62, ("#8896aa",)),
            (.78, ("#afbdcf",)),
        ):
            replacements.update(dict.fromkeys(tokens, blend(bg, fg, amount)))
    # 사용자 색상이 다른 토큰과 같아도 한 번만 바꾼다.
    result = re.sub(r"#[0-9a-fA-F]{6}", lambda m: replacements.get(m[0], m[0]), base)
    return result + control_style(mode)
