# SPDX-License-Identifier: GPL-3.0-only
"""Measure-first review with a cancellable draft and an explicit seconds submenu."""

import math
from copy import deepcopy

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from ..scores.timeline_edit import corrected, fixed_tempo, identity, quarter_beats
from .icons import label_icon, set_icon


def score_heading(symbol, text):
    row = QHBoxLayout()
    row.setSpacing(9)
    icon, title = QLabel(), QLabel(text)
    icon.setObjectName("glyph")
    label_icon(icon, symbol, 21)
    title.setObjectName("section")
    row.addWidget(icon)
    row.addWidget(title, 1)
    return row


def score_buttons(*, analyze=False):
    action = (QDialogButtonBox.StandardButton.Ok if analyze
              else QDialogButtonBox.StandardButton.Save)
    buttons = QDialogButtonBox(action | QDialogButtonBox.StandardButton.Cancel)
    buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("취소")
    confirm = buttons.button(action)
    confirm.setText("분석 시작" if analyze else "저장")
    confirm.setObjectName("primary")
    confirm.setDefault(True)
    set_icon(confirm, "grid" if analyze else "check")
    return buttons


def score_table(table):
    table.setAlternatingRowColors(True)
    table.setShowGrid(False)
    table.verticalHeader().setDefaultSectionSize(max(32, table.fontMetrics().height() + 12))
    table.verticalHeader().setDefaultAlignment(Qt.AlignmentFlag.AlignCenter)
    table.horizontalHeader().setMinimumSectionSize(72)
    table.setMinimumHeight(110)


class FixedTempoDialog(QDialog):
    """Review a fixed tempo for the performed measures already in a .magic file."""

    def __init__(self, panel):
        super().__init__(panel)
        self.setWindowTitle("마디 진행 · 고정 BPM")
        self.setMinimumWidth(456)
        self.data = panel.timeline.data
        bundle = panel.portable_bundle
        practice = self.data.get("fixed_practice", bundle["practice"])
        self.duration = bundle["audio_variants"][0]["duration"]
        counts = quarter_beats(self.data["cues"])
        self.total_beats = math.fsum(counts) if counts else None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 16)
        layout.setSpacing(12)
        layout.addLayout(score_heading("metronome", "고정 BPM으로 마디 맞추기"))
        settings = QFrame()
        settings.setObjectName("card")
        form = QFormLayout(settings)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        form.setContentsMargins(14, 14, 14, 14)
        form.setHorizontalSpacing(18)
        form.setVerticalSpacing(8)
        layout.addWidget(settings)
        form.addRow(QLabel(f"연주 순서대로 {len(panel.timeline.cues)}마디 · 모든 파트에 적용"))
        self.bpm = QDoubleSpinBox()
        self.bpm.setObjectName("scoreBpm")
        self.bpm.setRange(20, 400)
        self.bpm.setDecimals(1)
        self.bpm.setSingleStep(0.1)
        self.bpm.setValue(practice["bpm"])
        form.addRow("원곡 BPM (4분음표)", self.bpm)
        self.lead = QDoubleSpinBox()
        self.lead.setObjectName("scoreLeadIn")
        self.lead.setDecimals(6)
        self.lead.setRange(0, 86399.999999)
        self.lead.setSingleStep(0.01)
        self.lead.setValue(panel.timeline.starts[0])
        form.addRow("악보 첫 박 (초)", self.lead)
        self.beats = QSpinBox()
        self.beats.setObjectName("scoreMeterBeats")
        self.beats.setRange(1, 16)
        self.beats.setValue(practice["beats"])
        self.unit = QComboBox()
        self.unit.setObjectName("scoreMeterUnit")
        for unit in (2, 4, 8, 16):
            self.unit.addItem(str(unit), unit)
        self.unit.setCurrentIndex(self.unit.findData(practice["unit"]))
        meter = QHBoxLayout()
        meter.addWidget(self.beats)
        meter.addWidget(QLabel("/"))
        meter.addWidget(self.unit)
        form.addRow("공통 박자", meter)
        form.setRowVisible(meter, counts is None)
        meter_note = QLabel(
            "파일에 저장된 마디별 박 수를 사용합니다." if counts else
            "마디별 박 수가 없는 파일입니다. 모든 마디에 적용할 박자를 확인하세요."
        )
        meter_note.setWordWrap(True)
        meter_note.setObjectName("muted")
        form.addRow(meter_note)
        self.preview = QLabel()
        self.preview.setObjectName("fixedTempoPreview")
        self.preview.setWordWrap(True)
        layout.addWidget(self.preview)
        note = QLabel(
            "저장하면 기존 마디별 시각을 다시 계산하고 메트로놈을 맞춥니다. "
            "저장된 연주 순서와 시작 싱크를 유지합니다. "
            "빠진 반복·코다는 원본 악보에서 다시 분석하세요.\n"
            "원본은 바뀌지 않습니다. 옮기려면 .magic 복사본을 저장하세요."
        )
        note.setWordWrap(True)
        note.setObjectName("muted")
        layout.addWidget(note)
        self.buttons = score_buttons()
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)
        for spin in (self.bpm, self.lead, self.beats):
            spin.valueChanged.connect(self.update_preview)
        self.unit.currentIndexChanged.connect(self.update_preview)
        self.update_preview()

    def update_preview(self):
        total = self.total_beats or (
            len(self.data["cues"]) * self.beats.value() * 4 / self.unit.currentData()
        )
        offset = self.data["offset"]
        start = self.lead.value() + offset
        end = self.lead.value() + total * 60 / self.bpm.value()
        message = (f"시작 싱크 {offset:+.3f}초 반영 후\n"
                   f"첫 마디 {start:.3f}초  →  종료 {end + offset:.3f}초 "
                   f"(음원 {self.duration:.3f}초)")
        if end > 86400:
            message += "\n악보 종료 시각이 24시간을 넘습니다."
        elif end + offset > self.duration + 0.001:
            message += "\n음원이 악보보다 먼저 끝납니다."
        if not -30 <= start <= 1800:
            message += "\n메트로놈 첫 박은 범위를 벗어나 기존 값을 유지합니다."
        self.preview.setText(message)
        self.buttons.button(QDialogButtonBox.StandardButton.Save).setEnabled(end <= 86400)

    def retimed(self):
        return fixed_tempo(self.data, bpm=self.bpm.value(), lead_in=self.lead.value(),
                           beats=self.beats.value(), unit=self.unit.currentData())


class TimelineEditor(QDialog):
    def __init__(self, panel):
        super().__init__(panel)
        self.panel = panel
        self.data = deepcopy(panel.timeline.data)
        self.original = deepcopy(self.data)
        self.history = []
        self.setWindowTitle("시간표 · 보정")
        self.resize(780, min(660, self.screen().availableGeometry().height() - 54))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 14)
        layout.setSpacing(10)
        layout.addLayout(score_heading("timing", "마디별 시작 시간 보정"))
        settings = QFrame()
        settings.setObjectName("card")
        form = QGridLayout(settings)
        form.setContentsMargins(14, 12, 14, 12)
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(7)
        form.setColumnStretch(1, 1)
        form.setColumnStretch(3, 1)
        layout.addWidget(settings)
        self.scope = QComboBox()
        self.scope.setObjectName("timing_scope")
        self.scope.setAccessibleName("보정할 구간")
        for label, value in (("이 마디만", "one"), ("이 마디부터 끝까지", "tail"),
                             ("시작~끝 범위", "range"), ("전체 마디", "all")):
            self.scope.addItem(label, value)
        form.addWidget(QLabel("보정할 구간"), 0, 0)
        form.addWidget(self.scope, 0, 1)
        self.first, self.last = QComboBox(), QComboBox()
        self.first.setObjectName("timing_first")
        self.last.setObjectName("timing_last")
        self.first.setAccessibleName("시작 마디")
        self.last.setAccessibleName("끝 마디 · 포함")
        form.addWidget(QLabel("시작 마디"), 1, 0)
        form.addWidget(self.first, 1, 1)
        form.addWidget(QLabel("끝 마디 · 포함"), 1, 2)
        form.addWidget(self.last, 1, 3)
        self.action = QComboBox()
        self.action.setObjectName("timing_action")
        self.action.setAccessibleName("보정 방법")
        for label, value in (("잘못 인식된 마디 건너뛰기", "skip"),
                             ("앞당기기", "earlier"), ("늦추기", "later")):
            self.action.addItem(label, value)
        form.addWidget(QLabel("보정 방법"), 0, 2)
        form.addWidget(self.action, 0, 3)
        amount = QHBoxLayout()
        self.amount = QDoubleSpinBox()
        self.amount.setObjectName("timing_amount")
        self.amount.setAccessibleName("이동량")
        self.amount.setRange(.25, 1000)
        self.amount.setDecimals(2)
        self.amount.setSingleStep(.25)
        self.amount.setValue(1)
        self.amount.setSuffix(" 칸")
        self.unit = QComboBox()
        self.unit.setObjectName("timing_unit")
        self.unit.setAccessibleName("이동 단위")
        self.unit.addItem("1칸 = 1마디", "measure")
        self.unit.addItem("1칸 = 1박", "beat")
        amount.addWidget(self.amount)
        amount.addWidget(self.unit)
        self.amount_label = QLabel("이동량")
        form.addWidget(self.amount_label, 2, 0)
        form.addLayout(amount, 2, 1, 1, 3)
        self.close_gap = QCheckBox("건너뛴 구간의 길이만큼 뒤 마디도 앞당기기")
        self.close_gap.setObjectName("timing_close_gap")
        self.close_gap.setChecked(True)
        self.setTabOrder(self.scope, self.action)
        self.setTabOrder(self.action, self.first)
        form.addWidget(self.close_gap, 2, 0, 1, 4, Qt.AlignmentFlag.AlignLeft)
        self.hint = QLabel()
        self.hint.setWordWrap(True)
        self.hint.setObjectName("muted")
        form.addWidget(self.hint, 3, 0, 1, 4)
        actions = QHBoxLayout()
        self.apply = QPushButton("선택한 보정 적용")
        set_icon(self.apply, "edit")
        self.apply.setObjectName("timing_apply")
        self.undo = QPushButton("실행 취소")
        set_icon(self.undo, "undo")
        self.undo.setObjectName("timing_undo")
        advanced = QPushButton("세부 설정 · 초 단위…")
        set_icon(advanced, "clock")
        advanced.setObjectName("timing_advanced")
        actions.addWidget(self.apply)
        actions.addWidget(self.undo)
        actions.addStretch()
        actions.addWidget(advanced)
        layout.addLayout(actions)
        self.table = QTableWidget(0, 4)
        score_table(self.table)
        self.table.setAccessibleName("보정 전후 시각 · 두 번 눌러 해당 마디로 이동")
        self.table.setHorizontalHeaderLabels(
            ["악보 마디 · 회차", "원래 시작", "보정 후 시작", "상태"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.cellDoubleClicked.connect(self.seek_row)
        layout.addWidget(self.table, 1)
        note = QLabel("마디를 더블클릭해 보정 시각을 확인하세요. 저장 전에는 취소할 수 있습니다.\n"
                      "원본은 유지됩니다. 다른 기기로 옮기려면 .magic을 다시 저장하세요.")
        note.setObjectName("muted")
        if panel.portable_bundle:
            note.setText(note.text() + " 여러 악기 파트에 같은 시간표를 적용합니다.")
        note.setWordWrap(True)
        layout.addWidget(note)
        buttons = score_buttons()
        buttons.accepted.connect(self.save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.apply.clicked.connect(self.apply_change)
        self.undo.clicked.connect(self.undo_change)
        advanced.clicked.connect(self.advanced)
        for combo in (self.scope, self.first, self.last, self.action, self.unit):
            combo.currentIndexChanged.connect(self.update_hint)
        self.amount.valueChanged.connect(self.update_hint)
        self.close_gap.toggled.connect(self.update_hint)
        self.refresh()

    def bounds(self):
        scope = self.scope.currentData()
        first = 0 if scope == "all" else self.first.currentIndex()
        last = (len(self.data["cues"]) - 1 if scope in ("all", "tail") else
                self.last.currentIndex() if scope == "range" else first)
        return first, last

    def unit_seconds(self, first):
        if self.unit.currentData() == "measure":
            end = (self.data["cues"][first + 1]["start"]
                   if first + 1 < len(self.data["cues"]) else self.data["end"])
            return end - self.data["cues"][first]["start"]
        window = self.panel.window()
        metronome = getattr(window, "metronome", None)
        practice = self.data.get("fixed_practice") or (self.panel.portable_bundle or {}).get(
            "practice", {}
        )
        bpm = metronome.bpm.value() if metronome else practice.get("bpm", 120)
        unit = metronome.unit.currentData() if metronome else practice.get("unit", 4)
        return 240 / (bpm * unit)

    def candidate(self):
        first, last = self.bounds()
        skip = self.action.currentData() == "skip"
        shift = self.amount.value() * self.unit_seconds(first)
        if self.action.currentData() == "earlier":
            shift = -shift
        return corrected(self.data, first, last, shift=shift, skip=skip,
                         close_gap=self.close_gap.isChecked())

    def update_hint(self, *_):
        if self.first.count() == 0:
            return
        skip = self.action.currentData() == "skip"
        self.first.setEnabled(self.scope.currentData() != "all")
        self.last.setEnabled(self.scope.currentData() == "range")
        self.amount.setEnabled(not skip)
        self.unit.setEnabled(not skip)
        for widget in (self.amount_label, self.amount, self.unit):
            widget.setVisible(not skip)
        self.close_gap.setVisible(skip)
        first, last = self.bounds()
        if skip:
            message = (f"선택한 {last - first + 1}개 항목을 연주 순서에서 제외합니다. "
                       + ("뒤 마디의 시간도 함께 당깁니다." if self.close_gap.isChecked()
                          else "나머지 마디의 시작 시간은 유지합니다."))
        else:
            basis = ("선택한 첫 마디 길이" if self.unit.currentData() == "measure"
                     else "현재 메트로놈 BPM·박자")
            message = (f"{basis} 기준 · 1칸 = {self.unit_seconds(first):.3f}초. "
                       "선택한 구간 전체를 같은 시간만큼 옮깁니다.")
        try:
            self.candidate()
            self.apply.setEnabled(True)
        except ValueError as error:
            message = str(error)
            self.apply.setEnabled(False)
        self.hint.setText(message)

    def refresh(self):
        for combo in (self.first, self.last):
            selected = max(0, combo.currentIndex())
            combo.blockSignals(True)
            combo.clear()
            for index, cue in enumerate(self.data["cues"]):
                combo.addItem(f"{cue['measure']}마디 · {cue['visit']}회차 · 연주 {index + 1}번째")
            combo.setCurrentIndex(min(selected, combo.count() - 1))
            combo.blockSignals(False)
        current = {identity(cue): cue for cue in self.data["cues"]}
        self.table.setRowCount(len(self.original["cues"]))
        for row, cue in enumerate(self.original["cues"]):
            after = current.get(identity(cue))
            old = cue["start"] + self.original.get("offset", 0)
            new = after["start"] + self.data.get("offset", 0) if after else None
            values = [f"{cue['measure']}마디 · {cue['visit']}회차", f"{old:.3f}초",
                      f"{new:.3f}초" if after else "—",
                      "건너뜀" if after is None else "보정됨" if abs(new - old) > 1e-8 else "유지"]
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                item.setData(Qt.ItemDataRole.UserRole, new)
                self.table.setItem(row, column, item)
        self.undo.setEnabled(bool(self.history))
        self.update_hint()

    def apply_change(self):
        try:
            changed = self.candidate()
            self.history.append(self.data)
            self.data = changed
            self.refresh()
        except ValueError as error:
            self.hint.setText(str(error))

    def undo_change(self):
        if self.history:
            self.data = self.history.pop()
            self.refresh()

    def advanced(self):
        changed = self.panel.edit_timeline_seconds(self.data)
        if changed is not None and changed != self.data:
            self.history.append(self.data)
            self.data = changed
            self.refresh()

    def seek_row(self, row, _column):
        moment = self.table.item(row, 0).data(Qt.ItemDataRole.UserRole)
        if moment is not None:
            self.panel.seek_requested.emit(max(0, math.ceil(moment * 1000)))

    def save(self):
        try:
            self.panel.save_timeline(self.data)
            self.accept()
        except (ValueError, OSError) as error:
            QMessageBox.warning(self, "보정 값 확인", str(error))
