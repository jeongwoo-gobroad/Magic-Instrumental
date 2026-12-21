# SPDX-License-Identifier: GPL-3.0-only
"""Route native tablet, touch and mouse input to one score drawing at a time."""

from time import monotonic

from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtGui import QEventPoint, QInputDevice, QPointingDevice
from PySide6.QtWidgets import QApplication

# Recent-pen timing adapted for Qt from Chromium HeuristicStylusPalmDetectionFilter
# (Copyright 2019 The Chromium Authors, BSD-3-Clause). See THIRD_PARTY_NOTICES.md.
PEN_GUARD_SECONDS = 0.4
TOUCH_COMMIT_MS = 100
Pointer = QPointingDevice.PointerType
LEFT = Qt.MouseButton.LeftButton
TABLET = (QEvent.Type.TabletPress, QEvent.Type.TabletMove, QEvent.Type.TabletRelease)
TOUCH = (QEvent.Type.TouchBegin, QEvent.Type.TouchUpdate, QEvent.Type.TouchEnd,
         QEvent.Type.TouchCancel)
MOUSE = (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonDblClick,
         QEvent.Type.MouseMove, QEvent.Type.MouseButtonRelease)


def broad_contact(diameters):
    # 접촉 크기가 없는 장치에서는 보통 손가락 입력을 그대로 받는다.
    return min(diameters.width(), diameters.height()) >= 64


class InkInput(QObject):
    def __init__(self, editor):
        super().__init__(editor)
        self.editor = editor
        self.enabled = False
        self.owner = None
        self.contacts = set()
        self.nearby = None
        self.guard_until = 0.0
        self.pending = QTimer(self)
        self.pending.setSingleShot(True)
        self.pending.setTimerType(Qt.TimerType.PreciseTimer)
        self.pending.setInterval(TOUCH_COMMIT_MS)
        self.pending.timeout.connect(editor.finish)

    @property
    def touching(self):
        return self.owner is not None and self.owner[0] == "touch"

    def cancel(self):
        self.pending.stop()
        self.owner = None
        if self.editor.drawing is not None:
            self.editor.drawing = None
            self.editor.draft = []
            self.editor.refresh()

    def reset(self):
        if self.pending.isActive():
            self.editor.finish()
        else:
            self.cancel()
        self.contacts.clear()
        self.nearby = None

    def configure(self, enabled):
        self.contacts.clear()
        if self.enabled != enabled:
            self.reset()
            self.enabled = enabled
            app = QApplication.instance()
            if enabled:
                app.installEventFilter(self)
            else:
                app.removeEventFilter(self)
        for label in self.editor.panel.view.labels:
            label.setAttribute(Qt.WidgetAttribute.WA_AcceptTouchEvents, enabled)
            label.setAttribute(Qt.WidgetAttribute.WA_TabletTracking, enabled)
            label.setCursor(Qt.CursorShape.CrossCursor if enabled else Qt.CursorShape.ArrowCursor)

    def pen_near(self):
        # AOSP PreferStylusOverTouchBlocker처럼 먼저 닿은 손의 획도 버린다.
        self.guard_until = monotonic() + PEN_GUARD_SECONDS
        if self.pending.isActive() or self.touching:
            self.cancel()

    def eventFilter(self, watched, event):
        # Qt는 펜 근접과 이탈을 페이지가 아닌 앱에만 전달한다.
        kind = event.type()
        if kind in TABLET and event.pointerType() in (Pointer.Pen, Pointer.Eraser):
            # 악보 여백이나 도구 위에서 먼저 감지한 펜도 손보다 우선한다.
            self.pen_near()
        elif kind in (QEvent.Type.TabletEnterProximity, QEvent.Type.TabletLeaveProximity):
            if event.pointerType() in (Pointer.Pen, Pointer.Eraser):
                device = event.device().systemId()
                self.pen_near()
                if kind == QEvent.Type.TabletEnterProximity:
                    self.nearby = device
                elif self.nearby == device:
                    self.nearby = None
                if kind == QEvent.Type.TabletLeaveProximity and self.owner == ("pen", device):
                    self.cancel()
        elif kind == QEvent.Type.ApplicationDeactivate or (
            kind == QEvent.Type.WindowDeactivate and watched is self.editor.window()
        ):
            self.reset()
        elif kind == QEvent.Type.Hide and watched in (self.editor, self.editor.drawing):
            self.reset()
        elif (kind == QEvent.Type.UngrabMouse and watched is self.editor.drawing
              and self.owner and self.owner[0] == "mouse"):
            self.cancel()
        return False

    def start(self, label, position, owner, *, eraser=False):
        if self.pending.isActive():
            self.editor.finish()
        self.owner = owner
        self.editor.begin(label, position, eraser=eraser)

    def update(self, label, position, owner, *, release=False):
        if self.owner != owner or self.editor.drawing is not label:
            return
        self.editor.move(position)
        if release:
            self.owner = None
            if owner[0] == "touch":
                # 터치를 뗀 직후 펜이 내려오면 화면에 보이던 초안만 지운다.
                self.pending.start()
                self.editor.update_buttons()
            else:
                self.editor.finish()

    def tablet(self, label, event):
        owner = ("pen", event.device().systemId())
        kind = event.type()
        if kind == QEvent.Type.TabletPress and event.button() == LEFT and self.owner is None:
            self.start(label, event.position(), owner, eraser=event.pointerType() == Pointer.Eraser)
        elif kind == QEvent.Type.TabletRelease and event.button() == LEFT:
            self.update(label, event.position(), owner, release=True)
        elif kind == QEvent.Type.TabletMove and self.owner == owner:
            if event.buttons() & LEFT:
                self.update(label, event.position(), owner)
            else:
                self.cancel()

    def touch(self, label, event):
        kind = event.type()
        if kind == QEvent.Type.TouchCancel:
            self.contacts.clear()
            if self.pending.isActive() or self.touching:
                self.cancel()
            return
        points = event.points()
        for point in points:
            key = (event.device().systemId(), point.id())
            if point.state() == QEventPoint.State.Released:
                self.contacts.discard(key)
            else:
                self.contacts.add(key)
        if (len(points) != 1 or len(self.contacts) > 1 or event.pointerType() == Pointer.Palm
                or self.editor.pen_only.isChecked() or self.nearby is not None
                or monotonic() < self.guard_until or broad_contact(points[0].ellipseDiameters())):
            if self.touching:
                self.cancel()
            return
        # 펜에 밀려난 손은 보호 시간이 지나도 손을 뗐다가 다시 눌러야 쓸 수 있다.
        point = points[0]
        owner = ("touch", event.device().systemId(), point.id())
        if kind == QEvent.Type.TouchBegin and self.owner is None:
            self.start(label, point.position(), owner)
        else:
            self.update(label, point.position(), owner, release=kind == QEvent.Type.TouchEnd)

    def mouse(self, label, event):
        if event.source() != Qt.MouseEventSource.MouseEventNotSynthesized:
            return
        if event.pointerType() in (Pointer.Pen, Pointer.Eraser, Pointer.Finger, Pointer.Palm):
            return
        owner = ("mouse", event.device().systemId())
        if event.type() == QEvent.Type.MouseMove:
            self.update(label, event.position(), owner)
        elif event.button() == LEFT:
            if event.type() == QEvent.Type.MouseButtonRelease:
                self.update(label, event.position(), owner, release=True)
            elif self.owner is None:
                self.start(label, event.position(), owner)

    def handle(self, label, event):
        if not self.enabled or not self.editor.isVisible():
            return False
        kind = event.type()
        if kind in TABLET and event.pointerType() in (Pointer.Pen, Pointer.Eraser):
            self.tablet(label, event)
        elif kind == QEvent.Type.TouchCancel or (
            kind in TOUCH and event.device().type() != QInputDevice.DeviceType.TouchPad
        ):
            self.touch(label, event)
        elif kind in MOUSE and (event.button() == LEFT or kind == QEvent.Type.MouseMove):
            self.mouse(label, event)
        else:
            return False
        event.accept()
        return True
