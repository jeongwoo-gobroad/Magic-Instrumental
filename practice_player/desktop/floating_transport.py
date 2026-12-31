# SPDX-License-Identifier: GPL-3.0-only
"""Score controls use the same actions and enabled states as the ordinary player."""

from PySide6.QtCore import QEvent, QPoint, QRect, QSize, Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QDialog,
    QFrame,
    QGraphicsOpacityEffect,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QVBoxLayout,
)

from .icons import header_icon

CORNERS = {
    "top-left": "왼쪽 위", "top-right": "오른쪽 위",
    "bottom-left": "왼쪽 아래", "bottom-right": "오른쪽 아래",
}
PLAY_ICONS = {
    "재생": "play", "일시정지": "pause", "카운트 취소": "cancel", "대기 취소": "cancel",
}


class FloatingTransport(QFrame):
    def __init__(self, window):
        super().__init__(window.page_scroll.viewport())
        self.preferences = window.preferences
        self.score = window.score_panel.view.viewport()
        self.setObjectName("floatingTransport")
        self.setAccessibleName("악보 재생 조절")
        self.setStyleSheet("""
            QFrame#floatingTransport { background: #15243c;
                border: 1px solid rgba(255, 255, 255, 100);
                border-radius: 27px; }
            QPushButton { background: transparent; padding: 0; border: 2px solid transparent;
                min-height: 40px; max-height: 40px;
                border-radius: 22px; }
            QPushButton#floatPlay { background: #0969da; }
            QPushButton:hover:enabled, QPushButton:focus { border-color: white; }
            QPushButton:pressed { border-color: #8dbfff; }
        """)
        row = QHBoxLayout(self)
        row.setContentsMargins(5, 5, 5, 5)
        row.setSpacing(4)
        self.actions = {}
        for source in (window.previous_measure, window.play_button, window.next_measure):
            button = QPushButton()
            button.setFixedSize(44, 44)
            button.setIconSize(QSize(24, 24))
            button.clicked.connect(source.click)
            button.setEnabled(source.isEnabled())
            self.actions[source] = button
            source.installEventFilter(self)
            row.addWidget(button)
        self.back, self.play, self.forward = self.actions.values()
        self.play.setObjectName("floatPlay")
        self.back.setIcon(header_icon("previous", "white"))
        self.forward.setIcon(header_icon("next", "white"))
        self.set_play_state(window.play_button.text())
        window.measure_step.valueChanged.connect(self.set_step)
        self.set_step(window.measure_step.value())
        self.effect = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(self.effect)
        self.setFixedSize(self.sizeHint())
        self.hide()
        self.create_settings(window)
        for target in (self.score, window.score_panel.view, self.parentWidget()):
            target.installEventFilter(self)
        window.page_scroll.verticalScrollBar().valueChanged.connect(self.reposition)

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.EnabledChange and watched in self.actions:
            self.actions[watched].setEnabled(watched.isEnabled())
        elif event.type() in (QEvent.Type.Resize, QEvent.Type.Move, QEvent.Type.Show):
            self.reposition()
        return False

    def set_play_state(self, name):
        self.play.setIcon(header_icon(PLAY_ICONS[name], "white"))
        self.play.setAccessibleName(name)
        self.play.setToolTip(name)

    def set_step(self, value):
        for button, action in ((self.back, "되감기"), (self.forward, "넘기기")):
            name = f"{value}마디 {action}"
            button.setAccessibleName(name)
            button.setToolTip(name)

    def create_settings(self, window):
        self.panel = QDialog(window, Qt.WindowType.Popup)
        self.panel.setObjectName("floatingSettings")
        self.panel.setWindowTitle("플로팅 버튼 설정")
        layout = QVBoxLayout(self.panel)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)
        title = QLabel("플로팅 버튼 설정")
        title.setObjectName("section")
        layout.addWidget(title)
        layout.addWidget(QLabel("옵션을 숨기거나 악보 화면을 채우면 나타납니다."))
        choices = QGridLayout()
        self.positions = QButtonGroup(self.panel)
        self.corner = self.preferences.value("floating/corner", "bottom-right")
        if self.corner not in CORNERS:
            self.corner = "bottom-right"
        for index, (key, label) in enumerate(CORNERS.items()):
            button = QPushButton(label)
            button.setCheckable(True)
            button.setChecked(key == self.corner)
            button.setObjectName("headerIcon")
            button.setAutoDefault(False)
            button.clicked.connect(lambda _, value=key: self.set_corner(value))
            self.positions.addButton(button)
            choices.addWidget(button, index // 2, index % 2)
        layout.addLayout(choices)
        self.percent = QLabel()
        layout.addWidget(self.percent)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setAccessibleName("플로팅 버튼 투명도")
        self.slider.setRange(0, 80)
        self.slider.setSingleStep(5)
        self.slider.setValue(self.preferences.value("floating/transparency", 25, type=int))
        self.set_transparency(self.slider.value())
        self.slider.valueChanged.connect(self.set_transparency)
        self.slider.valueChanged.connect(
            lambda value: self.preferences.setValue("floating/transparency", value)
        )
        layout.addWidget(self.slider)
        close = QPushButton("닫기")
        close.clicked.connect(self.panel.hide)
        layout.addWidget(close)

    def open_settings(self, gear):
        self.panel.adjustSize()
        anchor = gear.mapToGlobal(QPoint(gear.width() - self.panel.width(), gear.height() + 6))
        screen = gear.screen().availableGeometry()
        anchor.setX(max(screen.left(), min(anchor.x(), screen.right() - self.panel.width())))
        anchor.setY(max(screen.top(), min(anchor.y(), screen.bottom() - self.panel.height())))
        self.panel.move(anchor)
        self.panel.show()
        self.positions.checkedButton().setFocus()

    def set_corner(self, corner):
        self.corner = corner
        self.preferences.setValue("floating/corner", corner)
        self.reposition()

    def set_transparency(self, value):
        self.effect.setOpacity((100 - value) / 100)
        self.percent.setText(f"투명도  {value}%")

    def reposition(self):
        if self.isHidden():
            return
        # 바깥 화면을 내려도 악보가 보이는 영역의 모서리를 따라간다.
        parent = self.parentWidget()
        score = QRect(self.score.mapTo(parent, QPoint()), self.score.size())
        bounds = parent.rect().intersected(score).adjusted(12, 12, -12, -12)
        x = bounds.left() if self.corner.endswith("left") else bounds.right() - self.width() + 1
        y = bounds.top() if self.corner.startswith("top") else bounds.bottom() - self.height() + 1
        self.move(max(0, min(x, parent.width() - self.width() - 12)),
                  max(0, min(y, parent.height() - self.height() - 12)))
