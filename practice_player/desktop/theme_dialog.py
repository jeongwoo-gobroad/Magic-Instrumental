# SPDX-License-Identifier: GPL-3.0-only
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QColorDialog,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
)

from .theme import DEFAULT_COLORS, saved_colors


class ThemeColorsDialog(QDialog):
    def __init__(self, window):
        super().__init__(window)
        self.setWindowTitle("화면 색상 설정")
        self.setMinimumWidth(360)
        self.preferences = window.preferences
        self.drafts = {mode: saved_colors(self.preferences, mode) for mode in DEFAULT_COLORS}
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(12)
        title = QLabel("화면 색상 설정")
        title.setObjectName("section")
        layout.addWidget(title)
        note = QLabel(
            "라이트·다크 모드의 글자색과 배경색을 각각 저장합니다. "
            "악보 원본 색상은 유지됩니다."
        )
        note.setWordWrap(True)
        layout.addWidget(note)
        self.mode = QComboBox()
        self.mode.addItem("라이트 모드", "light")
        self.mode.addItem("다크 모드", "dark")
        self.mode.setCurrentIndex(self.mode.findData(window.active_theme))
        layout.addWidget(self.mode)
        form = QFormLayout()
        self.colors = {}
        for role, title in (("foreground", "전경색 (글자)"), ("background", "배경색")):
            button = QPushButton()
            button.clicked.connect(lambda _checked=False, role=role: self.choose(role))
            self.colors[role] = button
            form.addRow(title, button)
        layout.addLayout(form)
        self.preview = QLabel("미리 보기 · 나의 속도로, 한 마디씩")
        self.preview.setMinimumHeight(70)
        layout.addWidget(self.preview)
        self.warning = QLabel()
        self.warning.setWordWrap(True)
        layout.addWidget(self.warning)
        reset = QPushButton("이 모드 기본 색상으로")
        reset.clicked.connect(self.reset_mode)
        layout.addWidget(reset)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Save).setText("저장")
        buttons.button(QDialogButtonBox.StandardButton.Save).setDefault(True)
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("취소")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.mode.currentIndexChanged.connect(self.refresh)
        self.refresh()

    def refresh(self):
        mode = self.mode.currentData()
        colors = DEFAULT_COLORS[mode] | self.drafts[mode]
        for role, button in self.colors.items():
            button.setText(colors[role].upper() + " · 색상 선택…")
        self.preview.setStyleSheet(
            f"background: {colors['background']}; color: {colors['foreground']};"
            "padding: 12px; border-radius: 12px; font-weight: 600;"
        )
        self.warning.setText("글자가 잘 보이는 색상 조합인지 미리 보기에서 확인하세요.")

    def choose(self, role):
        mode = self.mode.currentData()
        current = self.drafts[mode].get(role, DEFAULT_COLORS[mode][role])
        color = QColorDialog.getColor(QColor(current), self, "색상 선택")
        if color.isValid():
            self.drafts[mode][role] = color.name()
            self.refresh()

    def reset_mode(self):
        self.drafts[self.mode.currentData()] = {}
        self.refresh()

    def accept(self):
        for mode, colors in self.drafts.items():
            for role in DEFAULT_COLORS[mode]:
                key = f"theme_colors/{mode}/{role}"
                if role in colors:
                    self.preferences.setValue(key, colors[role])
                else:
                    self.preferences.remove(key)
        self.preferences.sync()
        super().accept()
