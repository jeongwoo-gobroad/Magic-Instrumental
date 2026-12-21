# SPDX-License-Identifier: GPL-3.0-only
"""Exercise Qt input delivery and the local annotation store with synthetic devices."""

from copy import deepcopy
from pathlib import Path

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, QPoint, QPointF, QSettings, QSizeF, Qt
from PySide6.QtGui import (
    QEventPoint,
    QInputDevice,
    QMouseEvent,
    QPointingDevice,
    QTabletEvent,
    QTouchEvent,
)
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from practice_player.desktop import ink_input
from practice_player.desktop.score_gui import ScorePanel
from practice_player.portable.annotation_archive import read_ink
from practice_player.portable.magic_import import import_magic, load_imported
from tests.test_magic_import import make_package, workspace

LEFT = Qt.MouseButton.LeftButton
NONE = Qt.MouseButton.NoButton
NO_KEYS = Qt.KeyboardModifier.NoModifier
Pointer = QPointingDevice.PointerType


@pytest.fixture
def score(tmp_path):
    app = QApplication.instance() or QApplication([])
    paths = workspace(tmp_path)
    source = make_package(tmp_path / "input", gp=True)
    bundle = load_imported(Path(import_magic(source, paths)["bundle_path"]))
    preferences = QSettings(str(paths.processed / "ui.ini"), QSettings.Format.IniFormat)
    panel = ScorePanel(paths, preferences)
    panel.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    panel.resize(900, 900)
    panel.bind_portable(bundle)
    panel.show()
    panel.ink_edit.click()
    QTest.qWait(120)
    label = panel.view.labels[0]
    device = QTest.createTouchDevice(
        QInputDevice.DeviceType.TouchScreen, QInputDevice.Capability.Position,
    )
    touch = QTest.touchEvent(panel, device, autoCommit=False)
    try:
        yield panel, label, touch
    finally:
        panel.close()
        panel.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        app.processEvents()


def tablet(label, kind, x=120, *, hover=False, eraser=False, device_id=271):
    device = QPointingDevice(
        "Test tip", device_id, QInputDevice.DeviceType.Stylus,
        Pointer.Eraser if eraser else Pointer.Pen,
        QInputDevice.Capability.Position | QInputDevice.Capability.Pressure, 1, 3, parent=label,
    )
    position = QPointF(x, 90)
    down = kind in (QEvent.Type.TabletPress, QEvent.Type.TabletMove) and not hover
    button = LEFT if kind in (QEvent.Type.TabletPress, QEvent.Type.TabletRelease) else NONE
    event = QTabletEvent(kind, device, position, label.mapToGlobal(position),
                         .5 if down else 0, 0, 0, 0, 0, 0, NO_KEYS, button, LEFT if down else NONE)
    if kind in (QEvent.Type.TabletEnterProximity, QEvent.Type.TabletLeaveProximity):
        QApplication.sendEvent(QApplication.instance(), event)
    else:
        QApplication.sendEvent(label, event)
        if hasattr(label, "ink_editor"):
            assert event.isAccepted()


def tap(touch, label, x=80):
    touch.press(0, QPoint(x, 90), label).commit()
    touch.release(0, QPoint(x, 90), label).commit()


def test_pen_replaces_hand_and_suppresses_contact_through_release(score, monkeypatch):
    panel, label, touch = score
    editor = panel.ink
    now = 10.
    monkeypatch.setattr(ink_input, "monotonic", lambda: now)
    touch.press(0, QPoint(50, 70), label).commit()
    touch.move(0, QPoint(80, 80), label).commit()
    assert len(editor.strokes(0)) == 1 and not editor.data["pages"]
    tablet(label, QEvent.Type.TabletPress)
    touch.move(0, QPoint(110, 120), label).commit()
    tablet(label, QEvent.Type.TabletMove, 140)
    touch.release(0, QPoint(120, 140), label).commit()
    assert not editor.path.exists() and not editor.history
    now += 1
    touch.press(1, QPoint(90, 60), label).commit()
    tablet(label, QEvent.Type.TabletRelease, 160)
    now += 1
    touch.move(1, QPoint(105, 55), label).commit()
    touch.release(1, QPoint(110, 60), label).commit()
    assert editor.drawing is None and len(editor.history) == 1
    stroke, = editor.strokes(0)
    assert [x * label.width() for x, _ in stroke["points"]] == pytest.approx(
        [120, 140, 160], abs=.002,
    )
    assert read_ink(editor.path) == editor.data
    editor.undo.click()
    assert not editor.data["pages"]
    tap(touch, label)
    assert editor.input.pending.isActive()
    tablet(label, QEvent.Type.TabletMove, hover=True)
    QTest.qWait(140)
    assert not editor.data["pages"] and not editor.history
    assert editor.redo.isEnabled()
    editor.redo.click()
    assert editor.strokes(0) == [stroke]


def test_tablet_proximity_guard_and_touch_recovery(score, monkeypatch):
    panel, label, touch = score
    editor = panel.ink
    now = 10.
    monkeypatch.setattr(ink_input, "monotonic", lambda: now)
    tablet(label, QEvent.Type.TabletEnterProximity)
    now += 2
    tap(touch, label)
    assert editor.drawing is None
    tablet(label, QEvent.Type.TabletLeaveProximity)
    now += .399
    tap(touch, label)
    assert editor.drawing is None and not editor.path.exists()
    now += .002
    tap(touch, label)
    assert len(editor.strokes(0)) == 1 and not editor.path.exists()
    QTest.qWait(160)
    assert len(editor.history) == 1 and read_ink(editor.path) == editor.data
    assert len(editor.strokes(0)[0]["points"]) == 1


def test_stylus_over_margin_protects_hand_and_first_tip_keeps_its_stroke(score):
    panel, label, touch = score
    editor = panel.ink
    tap(touch, label)
    assert editor.input.pending.isActive()
    tablet(panel.view.viewport(), QEvent.Type.TabletMove, hover=True)
    assert editor.drawing is None
    tablet(label, QEvent.Type.TabletPress)
    tablet(label, QEvent.Type.TabletPress, 210, device_id=272)
    tablet(label, QEvent.Type.TabletRelease, 240, device_id=272)
    tablet(label, QEvent.Type.TabletRelease, 160)
    stroke, = editor.strokes(0)
    assert [x * label.width() for x, _ in stroke["points"]] == pytest.approx([120, 160], abs=.002)


def test_rejected_touch_eraser_preserves_bytes_and_history(score):
    panel, label, touch = score
    editor = panel.ink
    QTest.mouseClick(label, LEFT, pos=QPoint(80, 90))
    before, history = editor.path.read_bytes(), deepcopy(editor.history)
    editor.tool.setCurrentIndex(editor.tool.findData("object"))
    touch.press(0, QPoint(80, 90), label).commit()
    assert not editor.strokes(0) and editor.data["pages"]
    tablet(label, QEvent.Type.TabletMove, hover=True)
    touch.release(0, QPoint(80, 90), label).commit()
    assert editor.path.read_bytes() == before and editor.history == history
    tablet(label, QEvent.Type.TabletPress, 80, eraser=True)
    tablet(label, QEvent.Type.TabletRelease, 80, eraser=True)
    assert [s["tool"] for s in editor.strokes(0)] == ["pen", "erase"]
    assert editor.tool.currentData() == "object"
    editor.undo.click()
    assert editor.path.read_bytes() == before


def test_multi_touch_and_cancellation_discard_drafts(score):
    panel, label, touch = score
    editor = panel.ink
    touch.press(0, QPoint(70, 80), label).commit()
    touch.stationary(0).press(1, QPoint(120, 80), label).commit()
    assert editor.drawing is None
    touch.release(1, QPoint(120, 80), label).stationary(0).commit()
    touch.move(0, QPoint(75, 90), label).commit()
    touch.release(0, QPoint(75, 90), label).commit()
    assert editor.drawing is None
    touch.press(2, QPoint(75, 90), label).commit()
    assert editor.drawing is label
    QApplication.sendEvent(label, QTouchEvent(QEvent.Type.TouchCancel))
    touch.release(2, QPoint(75, 90), label).commit()
    assert editor.drawing is None
    QTest.mousePress(label, LEFT, pos=QPoint(95, 100))
    QApplication.sendEvent(label, QEvent(QEvent.Type.UngrabMouse))
    QTest.mouseRelease(label, LEFT, pos=QPoint(95, 100))
    assert editor.drawing is None
    tablet(label, QEvent.Type.TabletPress)
    QApplication.sendEvent(panel, QEvent(QEvent.Type.WindowDeactivate))
    tablet(label, QEvent.Type.TabletRelease)
    assert editor.drawing is None and not editor.path.exists() and not editor.history


def test_broad_or_explicit_palm_contacts(score):
    panel, label, _ = score
    assert not ink_input.broad_contact(QSizeF())
    assert not ink_input.broad_contact(QSizeF(96, 63))
    assert ink_input.broad_contact(QSizeF(64, 90))
    device = QPointingDevice(
        "Palm", 275, QInputDevice.DeviceType.TouchScreen, Pointer.Palm,
        QInputDevice.Capability.Position, 4, 0,
    )
    point = QEventPoint(2, QEventPoint.State.Pressed, QPointF(70, 90), QPointF(70, 90))
    event = QTouchEvent(QEvent.Type.TouchBegin, device, NO_KEYS, [point])
    QApplication.sendEvent(label, event)
    assert event.isAccepted() and panel.ink.drawing is None


def test_pen_only_blocks_touch_but_allows_real_mouse_and_keeps_view_mode(score):
    panel, label, touch = score
    editor = panel.ink
    assert not editor.pen_only.isChecked()
    editor.pen_only.click()
    tap(touch, label)
    assert editor.drawing is None
    tablet(label, QEvent.Type.TabletPress)
    tablet(label, QEvent.Type.TabletRelease)
    position = QPointF(120, 90)
    for source in (Qt.MouseEventSource.MouseEventSynthesizedBySystem,
                   Qt.MouseEventSource.MouseEventSynthesizedByQt):
        for kind in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease):
            mouse = QMouseEvent(kind, position, position, label.mapToGlobal(position), LEFT,
                                LEFT if kind == QEvent.Type.MouseButtonPress else NONE,
                                NO_KEYS, source)
            QApplication.sendEvent(label, mouse)
    assert len(editor.history) == 1
    QTest.mouseClick(label, LEFT, pos=QPoint(80, 90))
    assert len(editor.history) == 2
    editor.tool.setCurrentIndex(editor.tool.findData("move"))
    assert not label.testAttribute(Qt.WidgetAttribute.WA_AcceptTouchEvents)
    QTest.mouseClick(label, LEFT, pos=QPoint(80, 90))
    assert len(editor.history) == 2
    panel.preferences.sync()
    restored = ScorePanel(panel.paths, QSettings(panel.preferences.fileName(),
                                                QSettings.Format.IniFormat))
    assert restored.ink.pen_only.isChecked()
    restored.deleteLater()


def test_touch_settles_before_undo_move_export_and_part_change(score):
    panel, label, touch = score
    editor = panel.ink
    tap(touch, label)
    editor.undo.click()
    assert not editor.strokes(0) and editor.redo.isEnabled()
    editor.redo.click()
    tap(touch, label, 100)
    editor.tool.setCurrentIndex(editor.tool.findData("move"))
    assert len(editor.strokes(0)) == 2
    editor.tool.setCurrentIndex(editor.tool.findData("pen"))
    tap(touch, label, 115)
    editor.finish()
    assert len(editor.strokes(0)) == 3 and editor.data == read_ink(editor.path)
    tap(touch, label, 140)
    panel.open_portable_part(1)
    QTest.qWait(160)
    assert not editor.strokes(0)
    panel.open_portable_part(2)
    assert len(editor.strokes(0)) == 4 and editor.data == read_ink(editor.path)
