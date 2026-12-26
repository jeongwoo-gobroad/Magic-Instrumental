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


def test_section_tabs_and_count_controls_at_minimum_size(workspace):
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
    controls = (
        (window.tracks, window.open_magic_button, window.logs_toggle, window.details_button),
        (window.variant_checks["guitar"], window.prepare_button, window.models),
        (window.count_in, window.region, window.speed, window.key_apply),
        (window.export_button, window.magic_button, window.ensemble_button),
    )
    assert options.shortcuts.checkedId() == options.pages.currentIndex() == 0
    for width, height in ((800, 560), (1366, 768), (800, 600)):
        window.resize(width, height)
        QTest.qWait(80)
        assert window.tracks.geometry().bottom() < window.refresh_button.y()
        for index in (1, 2, 3, 0):
            button = options.shortcuts.button(index)
            assert button.width() >= button.sizeHint().width()
            assert button.accessibleName() == button.text() and button.accessibleDescription()
            assert window.childAt(button.mapTo(window, button.rect().center())) is button
            QTest.mouseClick(button, Qt.MouseButton.LeftButton)
            QTest.qWait(25)
            assert options.shortcuts.checkedId() == options.pages.currentIndex() == index
            page = options.pages.currentWidget()
            assert page.horizontalScrollBar().maximum() == 0
            assert window.status.isVisible() and window.play_button.isVisible()
            for other, group in enumerate(controls):
                for widget in group:
                    assert widget.isVisible() == (index == other)
            for field in (window.count_in.enabled, window.count_in.bars, window.details_button):
                if field.isVisible():
                    page.ensureWidgetVisible(field)
                    target = QRect(field.mapTo(page.viewport(), QPoint()), field.size())
                    assert page.viewport().rect().contains(target)
            for label in (window.current_track, window.status, window.selection_summary):
                if label.isVisible():
                    assert label.height() >= label.heightForWidth(label.width())
        count = window.count_in
        for group in ((count.enabled, count.bars, count.label),
                      (window.previous_measure, window.measure_step, window.next_measure)):
            for left, right in pairwise(group):
                assert right.x() - left.geometry().right() >= 8
        for field in (count.bars, window.measure_step, window.key):
            assert field.lineEdit().width() >= field.fontMetrics().horizontalAdvance(field.text())
    assert window.count_in.bars.value() == 4
    assert window.measure_step.value() == 10000


def test_tabs_keep_scroll_selection_and_keyboard_focus_across_score_modes(workspace):
    window = workspace
    options = window.controller
    for filename in ("a.wav", "b.mp3"):
        (window.paths.targets / filename).touch()
    window.refresh_tracks()
    window.tracks.setCurrentRow(1)
    window.logs_toggle.setChecked(True)
    options.shortcuts.button(0).setFocus()
    QTest.keyClick(options.shortcuts.button(0), Qt.Key.Key_Right)
    assert options.pages.currentIndex() == 1
    assert window.focusWidget() is options.shortcuts.button(1)
    assert "b.mp3" in window.preparation_source.text()
    window.advanced_button.setChecked(True)
    window.variant_checks["guitar"].setChecked(True)
    QTest.qWait(40)
    separation = options.pages.currentWidget().verticalScrollBar()
    assert separation.maximum() > 0
    separation.setValue(separation.maximum())
    previous = separation.value()
    assert options.shortcuts.checkedId() == 1
    QTest.keyClick(options.shortcuts.button(1), Qt.Key.Key_Right)
    QTest.qWait(40)
    practice = options.pages.currentWidget().verticalScrollBar()
    assert practice.value() == 0 and practice.maximum() > 0
    practice.setValue(90)
    assert options.shortcuts.checkedId() == 2
    window.score_panel.expand.setChecked(True)
    assert not options.isVisible()
    QTest.keyClick(window, Qt.Key.Key_Escape)
    window.options_toggle.setChecked(False)
    window.options_toggle.setChecked(True)
    QTest.qWait(40)
    assert options.isVisible() and options.pages.currentIndex() == 2
    assert practice.value() == 90
    QTest.keyClick(options.shortcuts.button(2), Qt.Key.Key_Left)
    QTest.qWait(40)
    assert options.pages.currentIndex() == 1 and separation.value() == previous
    assert window.models.isVisible() and window.variant_checks["guitar"].isChecked()
    QTest.mouseClick(options.shortcuts.button(0), Qt.MouseButton.LeftButton)
    assert window.tracks.currentItem().text() == "b.mp3" and window.logs.isVisible()
