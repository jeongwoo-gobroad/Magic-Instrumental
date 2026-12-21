# SPDX-License-Identifier: GPL-3.0-only
"""Native controls at the narrowest score divider and after expanding it."""

from itertools import combinations

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, QPoint, QRect, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton

from practice_player.config import Paths
from practice_player.desktop.score_gui import ScorePanel
from practice_player.desktop.theme import STYLE, stylesheet


@pytest.mark.parametrize("mode", ["light", "dark"])
def test_narrow_score_toolbar_and_long_names(tmp_path, mode):
    app = QApplication.instance() or QApplication([])
    paths = Paths(tmp_path)
    paths.create()
    panel = ScorePanel(paths)
    panel.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    panel.setMinimumSize(300, 300)
    panel.setStyleSheet(stylesheet(STYLE, mode))
    panel.parts.addItem("Lead guitar")
    panel.parts.show()
    panel.gp_encoding.show()
    panel.page.setRange(1, 200)
    panel.page.setSuffix(" / 200")
    panel.page.setValue(200)
    panel.name.setText("practice_" * 18 + ".gp5")
    panel.show()
    try:
        panel.ink_edit.click()
        panel.ink.tool.setCurrentIndex(panel.ink.tool.findData("object"))
        panel.ink.width.setValue(30)
        links = [button for button in panel.findChildren(QPushButton)
                 if button.accessibleName() in {"이전 악보 페이지", "다음 악보 페이지"}]
        assert len(links) == 2
        for size in ((300, 400), (540, 630), (920, 690), (300, 400)):
            panel.resize(*size)
            QTest.qWait(60)
            assert panel.view.viewport().height() > 0
            assert panel.ink.isVisible() and panel.ink.tool.currentData() == "object"
            for area in (panel.tools, panel.ink_area):
                assert area.horizontalScrollBar().maximum() == 0
            for control in (panel.ink.undo, panel.ink.redo, panel.ink.custom, panel.ink.tool):
                panel.ink_area.ensureWidgetVisible(control, 0, 0)
                viewport = panel.ink_area.viewport()
                rect = QRect(control.mapTo(viewport, QPoint()), control.size())
                assert viewport.rect().contains(rect), (control.accessibleName(), rect)
            for group in (
                (panel.review, panel.ink_toggle, panel.ink_edit, panel.follow, panel.highlight),
                (panel.page, panel.zoom, *links),
            ):
                for left, right in combinations(group, 2):
                    assert not left.geometry().intersects(right.geometry())
            for spin in (panel.page, panel.ink.width):
                assert spin.lineEdit().width() >= spin.fontMetrics().horizontalAdvance(spin.text())
            assert panel.ink_edit.accessibleName() == "수정 완료"
            assert panel.tools_toggle.accessibleName() == "준비 도구 접기"
        before = panel.view.profile()
        panel.status.setText("긴경로_" * 120)
        QTest.qWait(100)
        assert panel.status_area.horizontalScrollBar().maximum() == 0
        assert panel.status_area.verticalScrollBar().maximum() > 0
        assert panel.view.profile() == before
        panel.ink_edit.click()
        assert panel.view_status_area.isVisible()
        assert panel.ink_edit.accessibleName() == "필기 수정"
    finally:
        panel.close()
        panel.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        app.processEvents()
