# SPDX-License-Identifier: GPL-3.0-only
"""Exercise the actual sidebar, platform color signal and persistent preferences."""

from itertools import pairwise

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, QPoint, QRect, Qt
from PySide6.QtGui import QPalette
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from practice_player.config import Paths
from practice_player.desktop.gui import Window
from practice_player.desktop.theme_dialog import ThemeColorsDialog


@pytest.fixture
def workspace(tmp_path):
    app = QApplication.instance() or QApplication([])
    app.setStyle("Fusion")
    window = Window(Paths(tmp_path))
    window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    window.resize(800, 560)
    window.show()
    QTest.qWait(75)
    yield window
    window.close()
    window.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()


def test_platform_changes_keep_system_choice_and_both_palettes(workspace):
    window = workspace
    hints = QApplication.styleHints()
    initial = "dark" if hints.colorScheme() == Qt.ColorScheme.Dark else "light"
    assert window.theme.currentData() == "system"
    assert window.active_theme == initial
    window.preferences.setValue("theme_colors/light/background", "#f8f0df")
    window.preferences.setValue("theme_colors/dark/background", "#121030")
    window.speed.setValue(75)
    window.count_in.enabled.setChecked(True)
    window.controller.jump_to(2)
    for scheme, mode, bg in (
        (Qt.ColorScheme.Dark, "dark", "#121030"),
        (Qt.ColorScheme.Light, "light", "#f8f0df"),
        (Qt.ColorScheme.Unknown, "light", "#f8f0df"),
    ):
        hints.colorSchemeChanged.emit(scheme)
        QTest.qWait(40)
        assert window.preferences.value("theme") == "system"
        assert window.palette().color(QPalette.ColorRole.Window).name() == bg
        assert window.active_theme == mode
        dialog = ThemeColorsDialog(window)
        assert dialog.mode.currentData() == mode
        dialog.reject()
        dialog.deleteLater()
        assert window.count_in.enabled.isChecked() and window.speed.value() == 75
        assert window.controller.shortcuts.checkedId() == 2
    window.theme.setCurrentIndex(window.theme.findData("dark"))
    hints.colorSchemeChanged.emit(Qt.ColorScheme.Light)
    assert window.active_theme == window.preferences.value("theme") == "dark"
    window.theme.setCurrentIndex(window.theme.findData("system"))
    assert window.active_theme == initial


def test_section_shortcuts_and_count_controls_at_minimum_size(workspace):
    window = workspace
    options = window.controller
    window.select_preparation_variants(True)
    window.advanced_button.setChecked(True)
    window.current_track.setText("unbroken" * 18 + ".magic")
    window.status.setText("unbroken" * 23)
    window.measure_step.setValue(10000)
    window.key.setValue(-12)
    window.count_in.enabled.setChecked(True)
    window.count_in.bars.setValue(4)
    for width, height in ((800, 560), (1366, 768), (800, 600)):
        window.resize(width, height)
        QTest.qWait(80)
        assert options.horizontalScrollBar().maximum() == 0
        assert window.tracks.geometry().bottom() < window.refresh_button.y()
        for index in (1, 2, 3, 0):
            button = options.shortcuts.button(index)
            assert button.width() >= button.sizeHint().width()
            QTest.mouseClick(button, Qt.MouseButton.LeftButton)
            QTest.qWait(25)
            assert options.shortcuts.checkedId() == index
            top = options.sections[index].mapTo(options.viewport(), QPoint()).y()
            assert 0 <= top < options.viewport().height()
        count = window.count_in
        for group in ((count.enabled, count.bars, count.label),
                      (window.previous_measure, window.measure_step, window.next_measure)):
            for left, right in pairwise(group):
                assert right.x() - left.geometry().right() >= 8
        for field in (count.bars, window.measure_step, window.key):
            assert field.lineEdit().width() >= field.fontMetrics().horizontalAdvance(field.text())
        for label in (window.current_track, window.status, window.selection_summary):
            assert label.height() >= label.heightForWidth(label.width())
        for field in (count.enabled, count.bars, window.details_button):
            options.ensureWidgetVisible(field)
            target = QRect(field.mapTo(options.viewport(), QPoint()), field.size())
            assert options.viewport().rect().contains(target)
    assert window.count_in.bars.value() == 4
    assert window.measure_step.value() == 10000
