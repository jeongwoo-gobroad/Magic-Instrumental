# SPDX-License-Identifier: GPL-3.0-only
"""Ink overlay and compact controls shared by PDF and portable page images."""

from copy import deepcopy

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPen
from PySide6.QtWidgets import (
    QColorDialog,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..portable.annotation_archive import project_ink_path, read_ink, save_ink
from ..portable.annotations import COLORS, empty_ink, hit_stroke, page_ink, replace_page


def ink_image(strokes, width, height):
    image = QImage(width, height, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    for stroke in strokes:
        painter.setCompositionMode(
            QPainter.CompositionMode.CompositionMode_DestinationOut if stroke["tool"] == "erase"
            else QPainter.CompositionMode.CompositionMode_SourceOver
        )
        pen = QPen(QColor(stroke["color"]), stroke["width"] * width)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        points = [QPointF(p[0] * width, p[1] * height) for p in stroke["points"]]
        if len(points) == 1:
            painter.drawPoint(points[0])
        else:
            painter.drawPolyline(points)
    painter.end()
    return image


class InkPage(QLabel):
    ink_editor = None
    ink_index = 0
    ink_cache = None

    def clear(self):
        self.ink_cache = None
        super().clear()

    def paintEvent(self, event):
        super().paintEvent(event)
        editor = self.ink_editor
        if (editor is None or not editor.panel.ink_toggle.isChecked()
                or not self.pixmap() or self.pixmap().isNull()):
            return
        scale = min(1, 2200 / max(self.width(), self.height()))
        width, height = max(1, round(self.width() * scale)), max(1, round(self.height() * scale))
        key = (editor.revision, width, height)
        if self.ink_cache is None or self.ink_cache[0] != key:
            self.ink_cache = (key, ink_image(editor.strokes(self.ink_index), width, height))
        painter = QPainter(self)
        painter.drawImage(self.rect(), self.ink_cache[1])
        painter.end()

    def mousePressEvent(self, event):
        if (self.ink_editor and self.ink_editor.isVisible()
                and self.ink_editor.tool.currentData() != "move"
                and event.button() == Qt.MouseButton.LeftButton):
            self.ink_editor.begin(self, event.position())
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self.ink_editor and self.ink_editor.drawing is self:
            self.ink_editor.move(event.position())
            event.accept()
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self.ink_editor and self.ink_editor.drawing is self:
            self.ink_editor.move(event.position())
            self.ink_editor.finish()
            event.accept()
        else:
            super().mouseReleaseEvent(event)


class InkEditor(QWidget):
    def __init__(self, panel):
        super().__init__()
        self.panel = panel
        self.data, self.track, self.path = empty_ink(), 1, None
        self.revision, self.drawing, self.history, self.redo_history = 0, None, [], []
        self.color = COLORS[0]
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        self.tool = QComboBox()
        self.tool.setObjectName("inkTool")
        for label, value in (("이동", "move"), ("펜", "pen"),
                             ("픽셀 지우개", "erase"), ("획 단위 지우개", "object")):
            self.tool.addItem(label, value)
        self.tool.currentIndexChanged.connect(self.change_tool)
        row.addWidget(self.tool)
        self.width = QSpinBox()
        self.width.setRange(1, 30)
        self.width.setValue(3)
        self.width.setPrefix("굵기 ")
        self.width.setToolTip("펜 굵기 · 지우개는 선택한 굵기의 4배")
        row.addWidget(self.width)
        self.undo = QPushButton("실행 취소")
        self.redo = QPushButton("다시 실행")
        self.undo.clicked.connect(lambda: self.travel(False))
        self.redo.clicked.connect(lambda: self.travel(True))
        row.addWidget(self.undo)
        row.addWidget(self.redo)
        layout.addLayout(row)
        row = QHBoxLayout()
        self.colors = []
        for index, color in enumerate(COLORS):
            button = QPushButton()
            button.setFixedSize(28, 28)
            button.setCheckable(True)
            button.setAccessibleName(f"펜 색상 {index + 1} {color}")
            button.setStyleSheet(f"background:{color}; border:2px solid #999;"
                                "border-radius:14px;")
            button.clicked.connect(lambda _, c=color: self.set_color(c))
            self.colors.append((button, color))
            row.addWidget(button)
        self.custom = QPushButton("추가 색상…")
        self.custom.clicked.connect(self.choose_color)
        row.addWidget(self.custom)
        row.addStretch()
        layout.addLayout(row)
        self.notice = QLabel("필기 후 .magic 저장 · 필기 도구를 고르면 자동 넘김이 꺼집니다.")
        self.notice.setWordWrap(True)
        layout.addWidget(self.notice)
        self.set_color(self.color)
        self.update_buttons()

    def set_enabled(self, enabled):
        self.finish()
        if not enabled:
            self.tool.setCurrentIndex(0)
        if not enabled:
            self.panel.ink_edit.setChecked(False)
        self.refresh()

    def set_editing(self, editing):
        self.finish()
        if editing:
            self.panel.ink_toggle.setChecked(True)
            if self.tool.currentData() == "move":
                self.tool.setCurrentIndex(self.tool.findData("pen"))
        else:
            self.tool.setCurrentIndex(0)
        self.setVisible(editing)
        self.panel.ink_edit.setText("수정 완료" if editing else "필기 수정")
        self.refresh()

    def set_color(self, color):
        self.color = color
        for button, value in self.colors:
            button.setChecked(value == color)
            button.setText("✓" if value == color else "")
        self.custom.setText("추가 색상…" if color in COLORS else f"추가 {color}")

    def choose_color(self):
        color = QColorDialog.getColor(QColor(self.color), self, "추가 펜 색상")
        if color.isValid():
            self.set_color(color.name())

    def change_tool(self):
        self.finish()
        if self.tool.currentData() != "move":
            self.panel.follow.setChecked(False)
        for label in self.panel.view.labels:
            label.setCursor(Qt.CursorShape.ArrowCursor if self.tool.currentData() == "move"
                            else Qt.CursorShape.CrossCursor)

    def bind(self, pdf=None, bundle=None, track=1):
        self.finish()
        self.track = track
        if bundle is not None:
            path = self.panel.paths.processed / "score-ink" / (bundle["archive_hash"] + ".json")
            initial = bundle.get("annotations", empty_ink())
        else:
            path = project_ink_path(self.panel.paths, pdf)
            initial = empty_ink()
        if self.path != path:
            self.path = path
            self.data = read_ink(path) if path.exists() else deepcopy(initial)
            self.history, self.redo_history = [], []
        for index, label in enumerate(self.panel.view.labels):
            label.ink_editor, label.ink_index = self, index
        self.refresh()

    def strokes(self, page):
        if self.drawing is not None and self.drawing.ink_index == page:
            return self.draft
        return page_ink(self.data, self.track, page)

    def point(self, position):
        return [round(max(0, min(1, position.x() / self.drawing.width())), 6),
                round(max(0, min(1, position.y() / self.drawing.height())), 6)]

    def begin(self, label, position):
        self.finish()
        self.panel.follow.setChecked(False)
        self.drawing = label
        self.draft = deepcopy(page_ink(self.data, self.track, label.ink_index))
        self.active_tool = self.tool.currentData()
        self.previous_point = None
        width = self.width.value() / 1000 * (4 if self.active_tool != "pen" else 1)
        self.radius = min(.1, width) / 2
        if self.active_tool != "object":
            self.draft.append({"tool": self.active_tool, "color": self.color,
                               "width": min(.1, width), "points": []})
        self.move(position)

    def move(self, position):
        if self.drawing is None:
            return
        point = self.point(position)
        if self.active_tool == "object":
            aspect = self.drawing.height() / self.drawing.width()
            self.draft = [s for s in self.draft if s["tool"] != "pen"
                          or not hit_stroke(s, point, aspect, self.radius, self.previous_point)]
        else:
            points = self.draft[-1]["points"]
            if len(points) < 10000 and (not points or points[-1] != point):
                points.append(point)
        self.previous_point = point
        self.refresh()

    def finish(self):
        if self.drawing is None:
            return
        page = self.drawing.ink_index
        self.drawing = None
        try:
            data = replace_page(self.data, self.track, page, self.draft)
            if data != self.data:
                save_ink(self.path, data)
                self.history.append(self.data)
                self.history = self.history[-20:]
                self.redo_history = []
                self.data = data
                self.notice.setText("필기 임시 저장됨 · 옮기려면 .magic으로 저장하세요.")
        except (OSError, ValueError) as error:
            self.notice.setText(f"필기를 저장하지 못했습니다: {error}")
        self.refresh()

    def travel(self, redo):
        self.finish()
        source, target = ((self.redo_history, self.history) if redo
                          else (self.history, self.redo_history))
        if not source:
            return
        try:
            save_ink(self.path, source[-1])
            target.append(self.data)
            self.data = source.pop()
        except OSError as error:
            self.notice.setText(f"필기를 저장하지 못했습니다: {error}")
        self.refresh()

    def update_buttons(self):
        self.undo.setEnabled(bool(self.history))
        self.redo.setEnabled(bool(self.redo_history))

    def refresh(self):
        self.revision += 1
        self.update_buttons()
        for label in self.panel.view.labels:
            label.update()
