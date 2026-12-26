# SPDX-License-Identifier: GPL-3.0-only
"""Section cards and independently scrollable menus in the practice sidebar."""

from html import escape

from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QStyle,
    QStyleOptionButton,
    QStylePainter,
    QVBoxLayout,
    QWidget,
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


class StatusLabel(WrappedLabel):
    def setText(self, text):
        # 긴 오류 메시지가 메뉴를 밀어내지 않게 하고 전문은 툴팁으로 남긴다.
        self.setMaximumHeight(self.fontMetrics().height() * 7)
        self.setToolTip("<qt>" + escape(text).replace("\n", "<br>") + "</qt>")
        super().setText(text)


class CompactButton(QPushButton):
    def __init__(self, title, short_title):
        super().__init__(title)
        self.short_title = short_title
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.setToolTip(title)

    def minimumSizeHint(self):
        size = self.sizeHint()
        measure = self.fontMetrics().horizontalAdvance
        size.setWidth(size.width() - measure(self.text()) + measure(self.short_title))
        return size

    def paintEvent(self, event):
        if self.width() >= self.sizeHint().width():
            return super().paintEvent(event)
        # 좁을 때만 표시 문구를 줄인다. 접근성 이름과 실제 버튼 크기 계산은 그대로 둔다.
        option = QStyleOptionButton()
        self.initStyleOption(option)
        option.text = self.short_title
        painter = QStylePainter(self)
        painter.drawControl(QStyle.ControlElement.CE_PushButton, option)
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


class SectionButton(QPushButton):
    def keyPressEvent(self, event):
        if event.key() not in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            return super().keyPressEvent(event)
        group = self.group()
        step = 1 if event.key() == Qt.Key.Key_Right else -1
        target = group.button((group.id(self) + step) % len(group.buttons()))
        target.setFocus(Qt.FocusReason.TabFocusReason)
        target.click()


class OptionsPanel(QWidget):
    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        self.shortcuts = QButtonGroup(self)
        self.navigator = QFrame()
        self.navigator.setObjectName("navigator")
        self.navigator.setAccessibleName("기능 선택")
        row = QHBoxLayout(self.navigator)
        row.setContentsMargins(4, 4, 4, 4)
        row.setSpacing(3)
        layout.addWidget(self.navigator)
        self.pages = QStackedWidget()
        layout.addWidget(self.pages, 1)
        self.shortcuts.idToggled.connect(self.section_toggled)

    def add_section(self, title, glyph, description, *widgets, expand=False):
        # 탭마다 스크롤 영역을 따로 두면 돌아왔을 때 보던 위치와 입력값이 유지된다.
        page = QScrollArea()
        page.setObjectName("optionsPanel")
        page.setAccessibleName(title + " 메뉴")
        page.verticalScrollBar().setAccessibleName(title + " 메뉴 스크롤")
        page.setWidgetResizable(True)
        page.setFrameShape(QFrame.Shape.NoFrame)
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        for widget in widgets:
            layout.addWidget(widget)
        if expand:
            layout.setStretch(0, 1)
        else:
            layout.addStretch()
        page.setWidget(content)
        index = self.pages.addWidget(page)

        button = SectionButton(title)
        button.setObjectName("jump")
        button.setCheckable(True)
        button.setToolTip(description)
        button.setAccessibleName(title)
        button.setAccessibleDescription(description)
        set_icon(button, glyph, 16)
        self.shortcuts.addButton(button, index)
        self.navigator.layout().addWidget(button, 1)
        button.setChecked(index == 0)

    def section_toggled(self, index, checked):
        if checked:
            self.pages.setCurrentIndex(index)

    def jump_to(self, index):
        self.shortcuts.button(index).setChecked(True)
