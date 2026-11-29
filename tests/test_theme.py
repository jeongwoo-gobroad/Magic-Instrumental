# SPDX-License-Identifier: GPL-3.0-only
from PySide6.QtCore import QPoint, QSettings
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication, QColorDialog

from practice_player.config import Paths
from practice_player.gui import STYLE, Window
from practice_player.theme import saved_colors, stylesheet
from practice_player.theme_dialog import ThemeColorsDialog


def test_invalid_colors_and_one_pass_substitution(tmp_path):
    settings = QSettings(str(tmp_path / "ui.ini"), QSettings.Format.IniFormat)
    settings.setValue("theme_colors/light/background", "red; color: transparent")
    settings.setValue("theme_colors/light/foreground", "#ABCDEF")
    assert saved_colors(settings, "light") == {"foreground": "#abcdef"}
    assert stylesheet(STYLE, "light", {"background": "bad"}) == stylesheet(STYLE, "light")
    result = stylesheet(STYLE, "dark", {"background": "#e7edf7", "foreground": "#11151d"})
    assert "background: #e7edf7; color: #11151d" in result


def test_dialog_save_cancel_reset_and_restart(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    paths = Paths(tmp_path / "project")
    paths.create()
    window = Window(paths)
    window.resize(800, 600)
    window.show()
    try:
        app.processEvents()
        button_center = window.theme_colors.mapTo(window, window.theme_colors.rect().center())
        assert window.rect().contains(button_center)
        assert window.childAt(button_center) is window.theme_colors
        assert window.theme_colors.mapTo(window, QPoint(0, 0)).x() >= 0
        dialog = ThemeColorsDialog(window)
        dialog.mode.setCurrentIndex(dialog.mode.findData("light"))
        monkeypatch.setattr(QColorDialog, "getColor", lambda *args: QColor("#fff1dc"))
        dialog.choose("background")
        monkeypatch.setattr(QColorDialog, "getColor", lambda *args: QColor("#312211"))
        dialog.choose("foreground")
        dialog.mode.setCurrentIndex(dialog.mode.findData("dark"))
        monkeypatch.setattr(QColorDialog, "getColor", lambda *args: QColor("#091326"))
        dialog.choose("background")
        dialog.accept()
        window.theme.setCurrentIndex(window.theme.findData("light"))
        window.apply_theme()
        app.processEvents()
        assert window.palette().color(QPalette.ColorRole.Window).name() == "#fff1dc"
        assert window.palette().color(QPalette.ColorRole.WindowText).name() == "#312211"
        cancelled = ThemeColorsDialog(window)
        cancelled.reset_mode()
        cancelled.reject()
        assert saved_colors(window.preferences, "light")["background"] == "#fff1dc"
        reset = ThemeColorsDialog(window)
        reset.reset_mode()
        reset.accept()
        assert saved_colors(window.preferences, "light") == {}
        assert saved_colors(window.preferences, "dark")["background"] == "#091326"
        window.theme.setCurrentIndex(window.theme.findData("dark"))
    finally:
        window.close()
        app.processEvents()
    restored = Window(paths)
    try:
        assert restored.theme.currentData() == "dark"
        assert "background: #091326" in restored.styleSheet()
        assert not restored.metronome.enabled
    finally:
        restored.close()
        app.processEvents()
