# SPDX-License-Identifier: GPL-3.0-only
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from practice_player.config import Paths
from practice_player.desktop.gui import Window


def test_compact_header_keeps_controls_reachable_and_clock_running(tmp_path):
    app = QApplication.instance() or QApplication([])
    paths = Paths(tmp_path / "project")
    paths.create()
    window = Window(paths)
    window.resize(800, 600)
    window.show()
    app.processEvents()
    metro = window.metronome
    try:
        header_bottom = window.app_header.mapTo(window, QPoint(0, window.app_header.height()))
        assert window.app_header.height() <= 60
        for button in (metro.mini_toggle, metro.settings_button, window.options_toggle,
                       window.theme, window.theme_colors, window.float_settings):
            center = button.mapTo(window, button.rect().center())
            assert window.rect().contains(center)
            assert window.childAt(center) is button
        assert window.transport_bar.mapTo(window, QPoint(0, 0)).y() >= header_bottom.y()
        metro_x = metro.mini_toggle.mapTo(window, QPoint(0, 0)).x()
        divider_x = window.score_panel.mapTo(window, QPoint(0, 0)).x()
        assert abs(metro_x - divider_x) <= 2
        assert window.header_brand.geometry().right() < window.header_controls.x()
        QTest.mouseClick(window.options_toggle, Qt.MouseButton.LeftButton)
        app.processEvents()
        assert not window.controller.isVisible()
        assert window.app_header.isVisible()
        assert window.theme_colors.isVisible()
        assert metro.mini_toggle.mapTo(window, QPoint(0, 0)).x() == metro_x
        QTest.mouseClick(metro.settings_button, Qt.MouseButton.LeftButton)
        app.processEvents()
        assert metro.settings_panel.isVisible()
        metro.mute.setChecked(True)
        metro.linked.setChecked(False)
        metro.bpm.setValue(103.7)
        metro.beats.setValue(16)
        app.processEvents()
        assert "103.7" in metro.settings_button.text()
        assert metro.settings_panel.width() <= 800
        QTest.keyClick(metro.bpm, Qt.Key.Key_Escape)
        app.processEvents()
        assert not metro.settings_panel.isVisible()
        QTest.mouseClick(metro.mini_toggle, Qt.MouseButton.LeftButton)
        assert metro.enabled and metro.timer.isActive()
        epoch = metro.epoch
        QTest.mouseClick(metro.settings_button, Qt.MouseButton.LeftButton)
        QTest.keyClick(metro.bpm, Qt.Key.Key_Escape)
        assert metro.enabled and metro.epoch == epoch
        QTest.mouseClick(metro.mini_toggle, Qt.MouseButton.LeftButton)
        assert not metro.enabled
    finally:
        window.close()
        app.processEvents()
