# SPDX-License-Identifier: GPL-3.0-only
"""Ink overlay and compact controls shared by PDF and portable page images."""

from copy import deepcopy

from PySide6.QtCore import QPointF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPen
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLayout,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..portable.annotation_archive import project_ink_path, read_ink, save_ink
from ..portable.annotations import COLORS, empty_ink, hit_stroke, page_ink, replace_page
from .icons import header_icon, set_icon
from .ink_input import InkInput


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

    def event(self, event):
        if self.ink_editor and self.ink_editor.input.handle(self, event):
            return True
        return super().event(event)


class InkEditor(QWidget):
    def __init__(self, panel, notice):
        super().__init__()
        self.panel = panel
        self.data, self.track, self.path = empty_ink(), 1, None
        self.revision, self.drawing, self.history, self.redo_history = 0, None, [], []
        self.input = InkInput(self)
        self.color = COLORS[0]
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        layout.setSpacing(5)
        row = QHBoxLayout()
        row.setSpacing(5)
        self.command_row = row
        self.tool = QComboBox()
        self.tool.setObjectName("inkTool")
        self.tool.setAccessibleName("필기 도구")
        for label, value in (("이동", "move"), ("펜", "pen"),
                             ("픽셀 지우개", "erase"), ("획 단위 지우개", "object")):
            self.tool.addItem(label, value)
        self.tool.currentIndexChanged.connect(self.change_tool)
        row.addWidget(self.tool)
        self.width = QSpinBox()
        self.width.setRange(1, 30)
        self.width.setValue(3)
        self.width.setPrefix("굵기 ")
        self.width.setAccessibleName("펜 굵기")
        self.width.setToolTip("펜 굵기 · 지우개는 선택한 굵기의 4배")
        row.addWidget(self.width)
        self.undo = QPushButton()
        self.redo = QPushButton()
        for button, icon, title in (
            (self.undo, "undo", "실행 취소"), (self.redo, "redo", "다시 실행")
        ):
            button.setObjectName("iconButton")
            button.setAccessibleName(title)
            button.setToolTip(title)
            set_icon(button, icon)
        self.undo.clicked.connect(lambda: self.travel(False))
        self.redo.clicked.connect(lambda: self.travel(True))
        row.addWidget(self.undo)
        row.addWidget(self.redo)
        self.tool_rows = QHBoxLayout()
        self.tool_rows.setSpacing(8)
        self.tool_rows.addLayout(row)
        row = QHBoxLayout()
        row.setSpacing(5)
        self.colors = []
        for index, color in enumerate(COLORS):
            button = QPushButton()
            button.setFixedSize(28, 28)
            button.setIconSize(QSize(18, 18))
            button.setCheckable(True)
            button.setAccessibleName(f"펜 색상 {index + 1} {color}")
            button.setToolTip(color)
            button.setStyleSheet(
                "QPushButton { padding:0; min-width:0; min-height:0; "
                f"background:{color}; border:1px solid rgba(128,128,128,80); border-radius:14px; }}"
                "QPushButton:focus { border:2px solid palette(text); }"
            )
            button.clicked.connect(lambda _, c=color: self.set_color(c))
            self.colors.append((button, color))
            row.addWidget(button)
        self.custom = QPushButton()
        self.custom.setObjectName("iconButton")
        set_icon(self.custom, "palette")
        self.custom.clicked.connect(self.choose_color)
        row.addWidget(self.custom)
        self.tool_rows.addLayout(row)
        layout.addLayout(self.tool_rows)
        self.notice = notice
        self.notice.setObjectName("muted")
        self.message_row = QHBoxLayout()
        self.pen_only = QCheckBox("펜 전용")
        self.pen_only.setObjectName("inkPenOnly")
        self.pen_only.setToolTip(
            "펜이 감지되면 손 터치를 자동으로 무시합니다.\n"
            "펜 전용을 켜면 손가락 필기를 항상 막고 펜과 마우스만 사용합니다."
        )
        self.pen_only.setAccessibleDescription(self.pen_only.toolTip())
        self.pen_only.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Preferred)
        if panel.preferences is not None:
            self.pen_only.setChecked(panel.preferences.value("ink/pen_only", False, type=bool))
        self.pen_only.toggled.connect(self.change_pen_only)
        self.message_row.addWidget(self.pen_only)
        self.message_row.addSpacing(9)
        self.message_row.addWidget(self.notice, 1)
        layout.addLayout(self.message_row)
        self.set_color(self.color)
        self.update_buttons()

    def fit_tools(self, width):
        em = max(13, self.fontMetrics().horizontalAdvance("악"))
        self.tool_rows.setDirection(
            QHBoxLayout.Direction.TopToBottom if width < 56 * em
            else QHBoxLayout.Direction.LeftToRight
        )
        # 폭이 좁으면 실행 취소 버튼부터 안내문 옆으로 내린다.
        history = self.message_row if width < 27 * em else self.command_row
        self.width.setFixedWidth(self.width.fontMetrics().horizontalAdvance("굵기 30") + 42)
        if history.indexOf(self.undo) < 0:
            history.addWidget(self.undo)
            history.addWidget(self.redo)
        self.undo.setText("" if width < 36 * em else "실행 취소")
        self.redo.setText("" if width < 36 * em else "다시 실행")
        self.custom.setText("" if width < 32 * em else self.custom.accessibleName())

    def set_enabled(self, enabled):
        self.finish()
        if not enabled:
            self.tool.setCurrentIndex(0)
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
        self.refresh()

    def set_color(self, color):
        self.color = color
        for button, value in self.colors:
            button.setChecked(value == color)
            ink = "#121820" if QColor(value).lightnessF() > .55 else "#ffffff"
            button.setIcon(header_icon("check", ink) if value == color else QIcon())
        title = "추가 색상…" if color in COLORS else f"추가 {color}"
        self.custom.setToolTip(title)
        self.custom.setAccessibleName(title)
        if self.custom.text():
            self.custom.setText(title)

    def choose_color(self):
        color = QColorDialog.getColor(QColor(self.color), self, "추가 펜 색상")
        if color.isValid():
            self.set_color(color.name())

    def change_pen_only(self, enabled):
        if enabled and (self.input.touching or self.input.pending.isActive()):
            self.input.cancel()
        if self.panel.preferences is not None:
            self.panel.preferences.setValue("ink/pen_only", enabled)

    def change_tool(self):
        self.finish()
        drawing = self.tool.currentData() != "move"
        self.input.configure(drawing)
        if drawing:
            self.panel.follow.setChecked(False)

    def clear(self):
        self.finish()
        self.path = None
        self.data = empty_ink()
        self.history, self.redo_history = [], []
        self.notice.setText("필기 중 자동 넘김 해제")
        self.update_buttons()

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
        self.input.configure(self.tool.currentData() != "move")
        self.refresh()

    def strokes(self, page):
        if self.drawing is not None and self.drawing.ink_index == page:
            return self.draft
        return page_ink(self.data, self.track, page)

    def point(self, position):
        return [round(max(0, min(1, position.x() / self.drawing.width())), 6),
                round(max(0, min(1, position.y() / self.drawing.height())), 6)]

    def begin(self, label, position, *, eraser=False):
        self.panel.follow.setChecked(False)
        self.drawing = label
        self.draft = deepcopy(page_ink(self.data, self.track, label.ink_index))
        self.active_tool = "erase" if eraser else self.tool.currentData()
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
        if self.input.touching:
            self.input.cancel()
            return
        self.input.pending.stop()
        self.input.owner = None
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
        pending = self.input.pending.isActive()
        self.undo.setEnabled(bool(self.history) or pending)
        self.redo.setEnabled(bool(self.redo_history) and not pending)

    def refresh(self):
        self.revision += 1
        self.update_buttons()
        for label in self.panel.view.labels:
            label.update()
