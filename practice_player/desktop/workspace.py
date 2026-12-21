# SPDX-License-Identifier: GPL-3.0-only
"""Section cards and persistent shortcuts in the scrollable practice sidebar."""

from PySide6.QtCore import QPoint, QRect, QSize, Qt
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
)

from .icons import label_icon, set_icon


class WrappedLabel(QLabel):
    """Let a long file name or diagnostic path wrap inside a narrow pane."""

    def __init__(self, text=""):
        super().__init__(text)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setWordWrap(True)

    def minimumSizeHint(self):
        return QSize(0, super().minimumSizeHint().height())

    def heightForWidth(self, width):
        if width <= 0 or width >= super().minimumSizeHint().width():
            return super().heightForWidth(width)
        return self.fontMetrics().boundingRect(
            QRect(0, 0, width, 0), Qt.TextFlag.TextWrapAnywhere, self.text()
        ).height()

    def paintEvent(self, event):
        if self.width() >= super().minimumSizeHint().width():
            return super().paintEvent(event)
        # 공백 없는 파일명만 글자 단위로 줄을 바꾼다. 원문과 툴팁은 그대로 둔다.
        painter = QPainter(self)
        painter.setPen(self.palette().color(self.foregroundRole()))
        painter.drawText(self.rect(), self.alignment() | Qt.TextFlag.TextWrapAnywhere, self.text())
        painter.end()


def card(title, glyph):
    frame = QFrame()
    frame.setObjectName("card")
    frame.setAccessibleName(title)
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(13, 14, 13, 14)
    layout.setSpacing(10)
    heading = QHBoxLayout()
    heading.setSpacing(8)
    icon = QLabel()
    icon.setObjectName("glyph")
    label_icon(icon, glyph, 20)
    heading.addWidget(icon)
    label = QLabel(title)
    label.setObjectName("section")
    heading.addWidget(label)
    heading.addStretch()
    layout.addLayout(heading)
    return frame, layout, heading


class OptionsPanel(QScrollArea):
    def __init__(self, content, sections):
        super().__init__()
        self.setObjectName("optionsPanel")
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setWidget(content)
        self.sections = []
        self.shortcuts = QButtonGroup(self)
        self.navigator = QFrame(self)
        self.navigator.setObjectName("navigator")
        self.navigator.setAccessibleName("옵션 바로가기")
        row = QHBoxLayout(self.navigator)
        row.setContentsMargins(4, 4, 4, 4)
        row.setSpacing(3)
        for index, (title, glyph, section) in enumerate(sections):
            button = QPushButton(title)
            button.setObjectName("jump")
            button.setCheckable(True)
            button.setToolTip(section.accessibleName() + " 바로가기")
            set_icon(button, glyph, 16)
            self.shortcuts.addButton(button, index)
            row.addWidget(button, 1)
            self.sections.append(section)
        self.shortcuts.idClicked.connect(self.jump_to)
        self.shortcuts.button(0).setChecked(True)
        self.verticalScrollBar().valueChanged.connect(self.sync_section)
        self.verticalScrollBar().rangeChanged.connect(self.sync_section)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        height = self.navigator.sizeHint().height()
        if self.viewportMargins().top() != height + 10:
            self.setViewportMargins(0, height + 10, 0, 0)
        self.navigator.setGeometry(0, 0, self.viewport().width(), height)
        self.sync_section()

    def jump_to(self, index):
        top = self.sections[index].mapTo(self.widget(), QPoint()).y()
        self.verticalScrollBar().setValue(top)
        self.sync_section()

    def sync_section(self, *_):
        scroll = self.verticalScrollBar()
        # 마지막 카드는 화면 위까지 올라오지 않아도 끝에 닿으면 선택한다.
        if scroll.value() and scroll.value() == scroll.maximum():
            active = len(self.sections) - 1
        else:
            active = 0
            for index, section in enumerate(self.sections):
                if section.mapTo(self.viewport(), QPoint()).y() <= 10:
                    active = index
        self.shortcuts.button(active).setChecked(True)
