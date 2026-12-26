# SPDX-License-Identifier: GPL-3.0-only
"""PDF display and review UI; playback only reads an already computed schedule."""

import time
from collections import OrderedDict
from copy import deepcopy
from pathlib import Path

from PySide6.QtCore import (
    QEasingCurve,
    QEvent,
    QPropertyAnimation,
    QRectF,
    QSignalBlocker,
    QSize,
    Qt,
    QTimer,
    QUrl,
    Signal,
)
from PySide6.QtGui import QColor, QDesktopServices, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QBoxLayout,
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLayout,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..guitar.gp_encoding import GP_ENCODINGS, GP_EXTENSIONS
from ..scores.score import (
    ScoreTimeline,
    associate_score,
    load_last_timeline,
    matching_score,
    recover_notation_source,
    reset_score,
    score_link,
    stale_fixed_route,
    stale_pdf_fallback,
)
from ..scores.score_view import rendered_size, view_profile
from ..separation.cache import hash_file
from .annotation_gui import InkEditor, InkPage
from .icons import label_icon, set_icon
from .timeline_gui import score_buttons, score_heading, score_table
from .workspace import WrappedLabel


def status_area(label, name):
    """Keep message wrapping from changing the pre-analyzed PDF viewport."""
    label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    area = QScrollArea()
    area.setFrameShape(QFrame.Shape.NoFrame)
    area.setWidgetResizable(True)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    area.setWidget(label)
    label.ensurePolished()
    # Korean fallback glyphs can be taller than the base font's line spacing.
    metrics = label.fontMetrics()
    line_height = max(metrics.lineSpacing(), metrics.boundingRect("악보 마디").height())
    area.setFixedHeight(2 * line_height + 4)
    area.setAccessibleName(name)
    area.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    return area


class ScoreToolsArea(QScrollArea):
    def __init__(self, content, title):
        super().__init__()
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setMinimumHeight(42)
        self.setAccessibleName(title)
        self.setWidget(content)

    def eventFilter(self, watched, event):
        handled = super().eventFilter(watched, event)
        if watched is self.widget() and event.type() == QEvent.Type.LayoutRequest:
            self.updateGeometry()
        return handled

    def sizeHint(self):
        content = self.widget()
        if content is None:
            return super().sizeHint()
        # 큰 창에서는 모든 도구를, 작은 창에서는 스크롤 가능한 행을 보여 준다.
        size = content.sizeHint()
        height = content.layout().heightForWidth(self.viewport().width())
        if height > 0:
            size.setHeight(height)
        return size + QSize(2 * self.frameWidth(), 2 * self.frameWidth())


class ScorePageLabel(InkPage):
    """Paint the current measure over the page without changing the cached image."""

    def __init__(self, text):
        super().__init__(text)
        self.highlight_box = None

    def set_highlight(self, box):
        if self.highlight_box != box:
            self.highlight_box = box
            self.update()

    def highlight_rect(self):
        pixmap = self.pixmap()
        if self.highlight_box is None or pixmap is None or pixmap.isNull():
            return QRectF()
        box, page = self.highlight_box, self.contentsRect()
        return QRectF(
            page.left() + box["left"] * page.width(),
            page.top() + box["top"] * page.height(),
            (box["right"] - box["left"]) * page.width(),
            (box["bottom"] - box["top"]) * page.height(),
        )

    def paintEvent(self, event):
        super().paintEvent(event)
        rect = self.highlight_rect()
        if rect.isEmpty():
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor("#169873"), 2))
        painter.setBrush(QColor(80, 218, 169, 28))
        painter.drawRoundedRect(rect.adjusted(1, 1, -1, -1), 4, 4)
        painter.end()


class PdfView(QScrollArea):
    geometry_changed = Signal()
    manual_navigation = Signal()
    page_changed = Signal(int)
    render_failed = Signal(str)

    def __init__(self):
        super().__init__()
        self.document = None
        self.page = 0
        self.zoom = "page"
        self.cache = OrderedDict()
        self.page_sizes = []
        self.labels = []
        self._rendered = {}
        self._center_y = None
        self._laying_out = False
        self._browsing = False
        self.highlight_enabled = True
        self.highlight_page = None
        self.highlight_box = None
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        for bar in (self.horizontalScrollBar(), self.verticalScrollBar()):
            bar.sliderPressed.connect(self.manual_move)
            bar.actionTriggered.connect(lambda _: self.manual_move())
        self.surface = QWidget()
        self.surface.setObjectName("scoreSurface")
        self.empty_symbol = QLabel(self.surface)
        self.empty_symbol.setObjectName("muted")
        label_icon(self.empty_symbol, "score", 46)
        self.empty_label = ScorePageLabel("")
        self.empty_label.setObjectName("muted")
        self.empty_label.setParent(self.surface)
        self.empty_label.setWordWrap(True)
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setText("연습할 음원을 먼저 준비하세요.")
        self.label = self.empty_label
        self.setWidget(self.surface)
        self.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.resized)
        self.render_timer = QTimer(self)
        self.render_timer.setSingleShot(True)
        self.render_timer.timeout.connect(self.render_visible)
        self.slide = QPropertyAnimation(self.verticalScrollBar(), b"value", self)
        self.slide.setDuration(200)
        self.slide.setEasingCurve(QEasingCurve.Type.InOutCubic)
        self.verticalScrollBar().valueChanged.connect(self.scrolled)

    def stop_motion(self):
        self.slide.stop()
        self._center_y = None

    def manual_move(self):
        self.stop_motion()
        self._browsing = True
        self.manual_navigation.emit()

    def profile(self):
        return view_profile(
            self.zoom, max(100, self.viewport().width()), max(100, self.viewport().height())
        )

    def resized(self):
        self.render()
        self.geometry_changed.emit()

    def wheelEvent(self, event):
        self.manual_move()
        super().wheelEvent(event)

    def show_placeholder(self):
        size = self.viewport().size()
        self.surface.resize(size)
        space = size.height() >= 150 and size.width() >= 225
        self.empty_symbol.setVisible(space)
        self.empty_symbol.move((size.width() - self.empty_symbol.width()) // 2,
                               (size.height() - self.empty_symbol.height()) // 2 - 16)
        gap = self.empty_symbol.height() + 12 if space else 0
        self.empty_label.setGeometry(0, gap, size.width(), size.height() - gap)
        self.empty_label.show()

    def clear(self):
        self.timer.stop()
        self.render_timer.stop()
        self.stop_motion()
        self._browsing = self._laying_out = False
        self.cache.clear()
        self.set_highlight(None, None)
        for label in self.labels:
            label.clear()
            label.hide()
            label.deleteLater()
        self.labels.clear()
        self.page_sizes.clear()
        self._rendered.clear()
        self.page = 0
        self.label = self.empty_label
        self.empty_label.clear()
        self.empty_label.setText("PDF 또는 Guitar Pro 악보를 열어 보세요.")
        self.show_placeholder()
        if self.document:
            self.document.close()
        self.document = None

    def load(self, path):
        import pypdfium2

        self.load_document(pypdfium2.PdfDocument(str(path)))

    def load_pages(self, pages):
        from ..portable.page_images import PageImages

        self.load_document(PageImages(pages))

    def load_document(self, document):
        self.clear()
        self.document = document
        if not 1 <= len(self.document) <= 200:
            self.clear()
            raise ValueError("1~200페이지의 PDF가 필요합니다.")
        self.empty_label.hide()
        self.empty_symbol.hide()
        for number in range(len(self.document)):
            page = self.document[number]
            try:
                self.page_sizes.append(page.get_size())
            finally:
                page.close()
            label = ScorePageLabel("")
            label.setParent(self.surface)
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            label.setStyleSheet("background: white;")
            label.show()
            self.labels.append(label)
        self.page = 0
        self.label = self.labels[0]
        self.render()
        self.show_page(0)

    def set_page(self, page):
        if self.document and 0 <= page < len(self.labels):
            self._browsing = False
            self.page = page
            self.label = self.labels[page]
            self.update_highlight()
            self.render_timer.start(0)

    def show_page(self, page):
        if self.document and 0 <= page < len(self.document):
            self.stop_motion()
            self.set_page(page)
            self.verticalScrollBar().setValue(self.label.y())
            self.render_visible()

    def render(self):
        if not self.document:
            self.show_placeholder()
            return
        self.stop_motion()
        self._laying_out = True
        profile = self.profile()
        sizes = [rendered_size(size, profile) for size in self.page_sizes]
        width = max(self.viewport().width(), *(size[0] for size in sizes))
        # End padding lets even the first and last staff reach the viewport centre.
        y = self.viewport().height() // 2
        for label, (page_width, page_height) in zip(self.labels, sizes):
            label.setGeometry((width - page_width) // 2, y, page_width, page_height)
            y += page_height + 16
        self.surface.resize(width, y - 16 + self.viewport().height() // 2)
        self._laying_out = False
        self.render_visible()
        self.update_highlight()

    def scrolled(self):
        if not self.document or self._laying_out:
            return
        if self._browsing:
            middle = self.verticalScrollBar().value() + self.viewport().height() / 2
            page = min(
                range(len(self.labels)),
                key=lambda index: max(
                    self.labels[index].y() - middle,
                    middle - self.labels[index].y() - self.labels[index].height(), 0,
                ),
            )
            if page != self.page:
                self.page = page
                self.label = self.labels[page]
                self.update_highlight()
                self.page_changed.emit(page)
        self.render_timer.start(0)

    def render_visible(self):
        if not self.document or self._laying_out:
            return
        top = self.verticalScrollBar().value()
        bottom = top + self.viewport().height()
        visible = [
            index for index, label in enumerate(self.labels)
            if label.y() <= bottom and label.y() + label.height() >= top
        ]
        wanted = set(visible)
        if visible:
            wanted.add(max(0, visible[0] - 1))
            wanted.add(min(len(self.labels) - 1, visible[-1] + 1))
        wanted.add(self.page)
        for index in tuple(self._rendered):
            if index not in wanted:
                self.labels[index].clear()
                del self._rendered[index]
        for index in sorted(wanted):
            try:
                self.render_page(index)
            except Exception as error:
                label = self.labels[index]
                label.clear()
                label.setText(f"{index + 1}쪽을 표시할 수 없습니다. 악보를 다시 여세요.")
                self._rendered[index] = (label.width(), label.height(), self.devicePixelRatioF())
                self.render_failed.emit(f"{index + 1}쪽 표시 실패: {error}")
        self.update_highlight()

    def render_page(self, number):
        label, size = self.labels[number], self.page_sizes[number]
        width, height = label.width(), label.height()
        rendered = (width, height, self.devicePixelRatioF())
        if self._rendered.get(number) == rendered:
            return
        # Re-render vectors for enlargement; bounded resolution/cache controls memory.
        scale = min(width / size[0] * self.devicePixelRatioF(), 4096 / max(size))
        key = (number, round(scale, 2))
        if key not in self.cache:
            page = self.document[number]
            try:
                bitmap = page.render(scale=scale)
                try:
                    pil = bitmap.to_pil().convert("RGB")
                    image = QImage(
                        pil.tobytes(), pil.width, pil.height, pil.width * 3,
                        QImage.Format.Format_RGB888,
                    ).copy()
                finally:
                    bitmap.close()
            finally:
                page.close()
            self.cache[key] = QPixmap.fromImage(image)
            if len(self.cache) > 3:
                self.cache.popitem(last=False)
        self.cache.move_to_end(key)
        pixmap = self.cache[key]
        scaled = pixmap.scaled(
            QSize(width, height),
            Qt.AspectRatioMode.IgnoreAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        label.setPixmap(scaled)
        self._rendered[number] = rendered

    def set_highlight(self, page, box):
        self.highlight_page, self.highlight_box = page, box
        self.update_highlight()

    def set_highlight_enabled(self, enabled):
        self.highlight_enabled = enabled
        self.update_highlight()

    def update_highlight(self):
        for index, label in enumerate(self.labels):
            box = self.highlight_box if (
                self.highlight_enabled and index == self.highlight_page
            ) else None
            label.set_highlight(box)

    def move_camera(self, x, y):
        self.stop_motion()
        self._browsing = False
        self.horizontalScrollBar().setValue(self.label.x() + x)
        self.verticalScrollBar().setValue(self.label.y() + y)

    def center_box(self, box, fraction=0, *, animate=False, snap=False):
        """Map saved measure geometry into the continuous, current-size score surface."""
        self._browsing = False
        page, viewport = self.label.geometry(), self.viewport()
        left = page.x() + box["left"] * page.width()
        right = page.x() + box["right"] * page.width()
        horizontal = (left + right) / 2
        if right - left > viewport.width():
            horizontal = left + (right - left) * min(1, max(0, fraction))
        self.horizontalScrollBar().setValue(round(horizontal - viewport.width() / 2))
        y = round(
            page.y() + (box["top"] + box["bottom"]) * page.height() / 2
            - viewport.height() / 2
        )
        if snap or self._center_y != y:
            bar = self.verticalScrollBar()
            self.slide.stop()
            self._center_y = y
            if animate and not snap and abs(y - bar.value()) <= viewport.height():
                self.slide.setStartValue(bar.value())
                self.slide.setEndValue(y)
                self.slide.start()
            else:
                bar.setValue(y)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.timer.start(80)


class ScorePanel(QFrame):
    gp_prepare_requested = Signal(dict)
    analysis_requested = Signal(dict)
    seek_requested = Signal(int)
    timeline_changed = Signal()
    score_reset = Signal(str)
    fixed_tempo_saved = Signal(dict)

    def __init__(self, paths, preferences=None):
        super().__init__()
        self.paths = paths
        self.preferences = preferences
        self.audio = None
        self.source_hash = ""
        self.pdf = None
        self.gp_source = None
        self.gp_info = None
        self._pending_link = False
        self.timeline = None
        self.timeline_path = None
        self.portable_bundle = None
        self.busy = False
        self.current_index = None
        self._follow_index = None
        self.last_position = 0
        self.anchor_time = time.monotonic()
        self.player = None
        self.camera_timer = QTimer(self)
        self.camera_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.camera_timer.setInterval(16)
        self.camera_timer.timeout.connect(self.follow_clock)
        self.bpm_provider = lambda: 120
        self.setObjectName("card")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(7)
        tools_content = QWidget()
        setup = QVBoxLayout(tools_content)
        setup.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        tools = ScoreToolsArea(tools_content, "악보 준비 도구 · 작은 창에서는 스크롤하세요")
        self.tools, self.setup = tools, setup
        setup.setContentsMargins(0, 0, 0, 0)
        setup.setSpacing(7)
        self.source_row = QHBoxLayout()
        self.name = WrappedLabel("음원과 이름이 같은 악보를 자동으로 찾습니다.")
        self.source_row.addWidget(self.name, 1)
        row = QHBoxLayout()
        row.setSpacing(5)
        self.choose = QPushButton("PDF / GP 열기")
        set_icon(self.choose, "file")
        self.choose.clicked.connect(self.choose_pdf)
        row.addWidget(self.choose)
        self.refresh = QPushButton("다시 찾기")
        set_icon(self.refresh, "refresh")
        self.refresh.clicked.connect(lambda: self.find_pdf(rediscover=True))
        row.addWidget(self.refresh)
        self.folder = QPushButton("폴더")
        set_icon(self.folder, "folder")
        self.folder.setToolTip("악보 폴더 열기")
        self.folder.clicked.connect(
            lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(paths.score_targets)))
        )
        row.addWidget(self.folder)
        self.reset = QPushButton("악보 초기화")
        set_icon(self.reset, "trash")
        self.reset.setToolTip("이 곡의 악보 연결·분석·미리보기를 초기화합니다.")
        self.reset.clicked.connect(self.reset_score)
        row.addWidget(self.reset)
        for button in (self.refresh, self.folder, self.reset):
            button.setObjectName("iconButton")
        self.analyze = QPushButton("악보 사전 분석")
        set_icon(self.analyze, "grid")
        self.analyze.setObjectName("primary")
        self.analyze.clicked.connect(self.analysis_options)
        row.addWidget(self.analyze)
        self.source_row.addLayout(row)
        setup.addLayout(self.source_row)
        self.parts = QComboBox()
        self.parts.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.parts.setMinimumContentsLength(7)
        self.parts.setAccessibleName("GP 악기 파트 선택")
        self.parts.setToolTip("연습할 파트를 이름으로 선택하세요. 변경 후 사전 분석이 필요합니다.")
        self.parts.setVisible(False)
        self.parts.activated.connect(self.change_part)
        self.gp_encoding = QComboBox()
        self.gp_encoding.setAccessibleName("GP 문자 인코딩")
        self.gp_encoding.setToolTip("파트명이나 가사가 깨지면 문자 인코딩을 바꿔 보세요.")
        self.gp_encoding.addItem("문자 자동", "auto")
        for codec, label in zip(GP_ENCODINGS, ("UTF-8", "일본어 CP932", "한국어 CP949", "CP1252")):
            self.gp_encoding.addItem(label, codec)
        self.gp_encoding.hide()
        self.gp_encoding.activated.connect(self.change_part)
        self.part_row = QHBoxLayout()
        self.part_row.addWidget(self.parts, 1)
        self.part_row.addWidget(self.gp_encoding)
        setup.addLayout(self.part_row)
        self.review = QPushButton("시간표 · 보정")
        set_icon(self.review, "timing")
        self.review.clicked.connect(self.edit_timeline)
        self.status = WrappedLabel("PDF · Guitar Pro 3, 4, 5")
        self.status.setObjectName("muted")
        self.status_area = status_area(self.status, "악보 분석 상태")
        row = QHBoxLayout()
        icon = QLabel()
        icon.setObjectName("glyph")
        label_icon(icon, "score", 21)
        row.addWidget(icon)
        self.heading = QLabel("악보")
        self.heading.setObjectName("section")
        row.addWidget(self.heading)
        row.addWidget(self.status_area, 1)
        self.tools_toggle = QPushButton("준비 도구 접기")
        self.tools_toggle.setCheckable(True)
        self.tools_toggle.toggled.connect(tools.setHidden)
        self.tools_toggle.toggled.connect(self.update_toolbar)
        row.addWidget(self.tools_toggle)
        self.expand = QPushButton("악보 화면 채우기")
        self.expand.setCheckable(True)
        self.expand.toggled.connect(self.update_toolbar)
        row.addWidget(self.expand)
        layout.addLayout(row)
        layout.addWidget(tools)
        self.actions = QHBoxLayout()
        row = QHBoxLayout()
        row.setSpacing(6)
        row.addWidget(self.review)
        self.fixed_bpm = QPushButton("고정 BPM")
        set_icon(self.fixed_bpm, "metronome")
        self.fixed_bpm.setObjectName("magicFixedBpm")
        self.fixed_bpm.setToolTip("저장된 연주 순서로 모든 파트의 마디 진행을 다시 계산합니다.")
        self.fixed_bpm.clicked.connect(self.edit_fixed_bpm)
        self.fixed_bpm.hide()
        row.addWidget(self.fixed_bpm)
        row.addStretch()
        self.ink_toggle = QCheckBox("필기 보기")
        self.ink_toggle.setChecked(True)
        self.ink_toggle.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Preferred)
        self.ink_toggle.setObjectName("markupEnabled")
        self.ink_toggle.setToolTip("필기 표시를 켜거나 숨깁니다. 수정 도구는 필기 수정에서 엽니다.")
        row.addWidget(self.ink_toggle)
        self.ink_edit = QPushButton("필기 수정")
        self.ink_edit.setObjectName("markupEdit")
        self.ink_edit.setCheckable(True)
        row.addWidget(self.ink_edit)
        self.actions.addLayout(row)
        row = QHBoxLayout()
        row.setSpacing(10)
        self.follow = QCheckBox("자동 넘김 · 스크롤")
        self.follow.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Preferred)
        self.follow.setChecked(True)
        self.follow.setToolTip(
            "현재 마디를 악보 영역 중앙에 두고 페이지를 이어서 스크롤합니다. "
            "끄면 직접 이동하며, 다시 켜면 현재 재생 위치로 돌아갑니다."
        )
        self.follow.toggled.connect(self.change_follow)
        row.addWidget(self.follow)
        self.highlight = QCheckBox("마디 강조")
        self.highlight.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Preferred)
        self.highlight.setObjectName("scoreHighlight")
        self.highlight.setChecked(
            preferences.value("score_highlight", True, type=bool)
            if preferences is not None else True
        )
        self.highlight.setToolTip(
            "현재 마디의 초록색 표시를 켜거나 끕니다. 자동 넘김과 스크롤은 그대로 유지합니다."
        )
        row.addWidget(self.highlight)
        self.measure = WrappedLabel("현재 마디 · 회차")
        self.measure.setObjectName("clock")
        self.measure_area = status_area(self.measure, "현재 마디와 반복 회차")
        self.measure.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight)
        self.measure.setText("—")
        row.addWidget(self.measure_area, 1)
        self.actions.addLayout(row, 1)
        layout.addLayout(self.actions)
        self.view = PdfView()
        self.view.set_highlight_enabled(self.highlight.isChecked())
        self.highlight.toggled.connect(self.change_highlight)
        self.view.geometry_changed.connect(self.view_changed)
        self.view.manual_navigation.connect(lambda: self.follow.setChecked(False))
        self.view.page_changed.connect(self.page_scrolled)
        self.view.render_failed.connect(self.status.setText)
        self.ink = InkEditor(self, WrappedLabel("필기 중 자동 넘김 해제"))
        self.ink_area = ScoreToolsArea(self.ink, "필기 도구")
        layout.addWidget(self.ink_area)
        layout.addWidget(self.view, 1)
        self.ink_area.hide()
        self.ink_edit.toggled.connect(self.ink_area.setVisible)
        self.ink_toggle.toggled.connect(self.ink.set_enabled)
        self.ink_edit.toggled.connect(self.ink.set_editing)
        self.ink_edit.toggled.connect(self.update_toolbar)
        self.view_status = WrappedLabel("배율과 악보 영역을 정한 뒤 사전 분석하세요.")
        self.view_status.setObjectName("muted")
        self.view_status_area = status_area(self.view_status, "자동 스크롤 상태")
        self.navigation = QHBoxLayout()
        self.navigation.addWidget(self.view_status_area, 1)
        row = QHBoxLayout()
        row.setSpacing(5)
        previous = QPushButton()
        previous.setObjectName("iconButton")
        previous.setToolTip("이전 악보 페이지")
        set_icon(previous, "chevronLeft")
        previous.setAccessibleName("이전 악보 페이지")
        previous.clicked.connect(lambda: self.manual_page(self.page.value() - 1))
        row.addWidget(previous)
        self.page = QSpinBox()
        self.page.setAccessibleName("현재 악보 페이지")
        # 양옆의 페이지 버튼을 사용한다. Windows에서 NoButtons는 입력칸까지 없앤다.
        self.page.setStyleSheet(
            "QSpinBox::up-button, QSpinBox::down-button { width:0; height:0; border:none; }"
            "QSpinBox::up-arrow, QSpinBox::down-arrow { image:none; width:0; height:0; }"
        )
        self.page.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.page.setRange(1, 1)
        self.page.valueChanged.connect(self.manual_page)
        row.addWidget(self.page)
        following = QPushButton()
        following.setObjectName("iconButton")
        following.setToolTip("다음 악보 페이지")
        set_icon(following, "chevronRight")
        following.setAccessibleName("다음 악보 페이지")
        following.clicked.connect(lambda: self.manual_page(self.page.value() + 1))
        row.addWidget(following)
        self.zoom = QComboBox()
        self.zoom.setAccessibleName("악보 배율")
        for label, value in [
            ("한 페이지", "page"),
            ("너비 맞춤", "width"),
            ("50%", 0.5),
            ("60%", 0.6),
            ("70%", 0.7),
            ("75%", 0.75),
            ("80%", 0.8),
            ("90%", 0.9),
            ("100%", 1.0),
            ("150%", 1.5),
            ("200%", 2.0),
            ("250%", 2.5),
            ("300%", 3.0),
            ("400%", 4.0),
            ("500%", 5.0),
            ("600%", 6.0),
        ]:
            self.zoom.addItem(label, value)
        self.zoom.currentIndexChanged.connect(self.change_zoom)
        row.addWidget(self.zoom)
        self.zoom.setToolTip(
            "저장된 마디 위치가 있으면 배율·악보 영역을 바꿔도 중앙 따라가기가 유지됩니다."
        )
        self.navigation.addLayout(row)
        layout.addLayout(self.navigation)
        self.update_toolbar()
        self.set_busy(False)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.update_toolbar()

    def update_toolbar(self):
        # 분할선을 옮길 때 버튼은 그대로 두고, 좁아진 줄의 이름만 줄인다.
        width = self.contentsRect().width() - 24
        em = max(13, self.fontMetrics().horizontalAdvance("악"))
        self.page.setFixedWidth(self.page.fontMetrics().horizontalAdvance("200 / 200") + 12)
        compact, narrow = width < 42 * em, width < 32 * em
        horizontal, vertical = QBoxLayout.Direction.LeftToRight, QBoxLayout.Direction.TopToBottom
        self.source_row.setDirection(
            QBoxLayout.Direction.BottomToTop if width < 57 * em else horizontal
        )
        self.part_row.setDirection(vertical if narrow else horizontal)
        self.actions.setDirection(vertical if width < 54 * em else horizontal)
        self.actions.setSpacing(4 if compact else 12)
        self.navigation.setDirection(vertical if compact else horizontal)
        self.navigation.setSpacing(3 if compact else 10)
        self.heading.setVisible(not narrow)
        folded, filled = self.tools_toggle.isChecked(), self.expand.isChecked()
        editing = self.ink_edit.isChecked()
        self.layout().setSpacing(3 if compact else 8)
        gap = 6 if compact else 10
        self.layout().setContentsMargins(12, gap, 12, gap)
        available = self.height() - (350 if compact else 286)
        self.tools.setMaximumHeight(42 if available < 65 else available)
        self.ink.fit_tools(width - self.ink_area.verticalScrollBar().sizeHint().width())
        self.view_status_area.setVisible(not filled and not (compact and editing))
        source_compact, icons_only = width < 51 * em, width < 25 * em
        open_label = "열기" if width < 39 * em else "PDF / GP 열기"
        analyze_label = "분석" if narrow else "사전 분석"
        for button, full, short in (
            (self.choose, "PDF / GP 열기", "" if icons_only else open_label),
            (self.refresh, "다시 찾기", ""),
            (self.folder, "폴더", ""),
            (self.reset, "악보 초기화", "" if narrow else "초기화"),
            (self.analyze, "악보 사전 분석", "" if icons_only else analyze_label),
            (self.tools_toggle, "준비 도구 펼치기" if folded else "준비 도구 접기", ""),
            (self.expand, "악보 화면 복원" if filled else "악보 화면 채우기", ""),
            (self.review, "시간표 · 보정", "보정" if narrow else "시간표 · 보정"),
            (self.fixed_bpm, "고정 BPM", "BPM"),
            (self.ink_edit, "수정 완료" if editing else "필기 수정", ""),
            (self.ink_toggle, "필기 보기", "필기" if narrow else "필기 보기"),
            (self.follow, "자동 넘김 · 스크롤", "자동 넘김" if narrow else "자동 넘김 · 스크롤"),
            (self.highlight, "마디 강조", "강조" if narrow else "마디 강조"),
        ):
            source = button in (self.choose, self.refresh, self.folder, self.reset, self.analyze)
            shortened = source_compact if source else compact
            button.setText(short if shortened else full)
            button.setAccessibleName(full)
            if button in (self.tools_toggle, self.ink_edit, self.refresh,
                          self.choose, self.analyze):
                button.setToolTip(full)
        self.expand.setToolTip("악보 화면 복원 (Esc)" if filled else "악보 화면 채우기")
        set_icon(self.tools_toggle, "chevronDown" if folded else "chevronUp")
        set_icon(self.expand, "collapse" if filled else "expand")
        set_icon(self.ink_edit, "check" if editing else "pen")

    def change_highlight(self, enabled):
        self.view.set_highlight_enabled(enabled)
        if self.preferences is not None:
            self.preferences.setValue("score_highlight", enabled)

    def reset_follow(self):
        self._follow_index = None
        self.view.stop_motion()

    def change_follow(self, _enabled):
        self.reset_follow()
        self.on_position(self.player.position() if self.player else self.last_position)

    def bind_track(self, audio, source_hash):
        if self.source_hash != source_hash or self.portable_bundle is not None:
            self.clear_score()
        self.audio, self.source_hash = Path(audio), source_hash
        self.find_pdf()

    def clear_score(self):
        self.ink.clear()
        if self.portable_bundle is not None:
            self.layout().removeWidget(self.parts)
            self.part_row.insertWidget(0, self.parts, 1)
            self.tools.setVisible(not self.tools_toggle.isChecked())
            self.tools_toggle.show()
        self.portable_bundle = None
        self.pdf = self.timeline = self.timeline_path = self.current_index = None
        self._follow_index = None
        self.gp_source = self.gp_info = None
        self._pending_link = False
        self.parts.clear()
        self.parts.setVisible(False)
        self.gp_encoding.setCurrentIndex(0)
        self.gp_encoding.setItemText(0, "문자 자동")
        self.gp_encoding.hide()
        self.parts.setToolTip("")
        self.view.clear()
        self.page.setRange(1, 1)
        self.page.setSuffix("")
        self.name.setToolTip("")
        self.name.setText("PDF / GP 열기로 이 곡에 사용할 악보를 선택하세요.")
        self.status.setText("같은 이름의 PDF·GP3/4/5를 score_targets에 넣어도 됩니다.")
        self.status.setToolTip("")
        self.measure.setText("—")
        self.update_view_status()
        self.set_busy(self.busy)
        self.timeline_changed.emit()

    def reset_score(self):
        if not self.reset.isEnabled() or self.busy or not self.audio or self.portable_bundle:
            return
        current = self.source_hash, self.pdf
        dialog = QMessageBox(self)
        dialog.setWindowTitle("악보 초기화")
        dialog.setTextFormat(Qt.TextFormat.PlainText)
        name = dialog.fontMetrics().elidedText(self.audio.name, Qt.TextElideMode.ElideMiddle, 400)
        dialog.setText(f"{name}\n이 곡의 악보를 초기화할까요?")
        dialog.setInformativeText(
            "악보 연결과 미리보기를 닫고 모든 파트의 기존 분석을 사용하지 않습니다. "
            "다시 열면 새로 분석해야 합니다.\n\n"
            "원본 음원·악보, 반주, 필기와 보정한 시간표 파일은 보존합니다."
        )
        confirm = dialog.addButton("악보 초기화", QMessageBox.ButtonRole.DestructiveRole)
        cancel = dialog.addButton("취소", QMessageBox.ButtonRole.RejectRole)
        dialog.setDefaultButton(cancel)
        dialog.setEscapeButton(cancel)
        dialog.exec()
        accepted = dialog.clickedButton() is confirm
        dialog.deleteLater()
        if not accepted or self.busy or current != (self.source_hash, self.pdf):
            return
        try:
            reset_score(self.paths, self.source_hash)
        except (OSError, ValueError) as error:
            self.status.setText(f"악보 초기화 실패 · 기존 연결을 유지합니다. {error}")
            return
        self.ink_edit.setChecked(False)
        self.clear_score()
        self.status.setText("악보 초기화 완료 · PDF / GP 열기 또는 다시 찾기로 연결하세요.")
        self.score_reset.emit(self.status.text())

    def find_pdf(self, *, rediscover=False):
        if not self.audio:
            return
        try:
            pdf = matching_score(
                self.audio, self.paths, self.source_hash, rediscover=rediscover,
            )
            info = score_link(self.paths, self.source_hash) if not pdf else {}
        except (OSError, ValueError) as error:
            self.clear_score()
            self._pending_link = True
            self.set_busy(self.busy)
            self.status.setText(f"{error} 악보 초기화 후 다시 열어 보세요.")
            return
        if pdf:
            # GP 준비가 실패한 경우에도 잘못 연결된 악보를 해제할 수 있다.
            self._pending_link = True
            self.open_pdf(pdf)
        else:
            self.clear_score()
            if "pdf" in info:
                self._pending_link = True
                self.set_busy(self.busy)
                self.status.setText("연결한 악보를 찾지 못했습니다. 다시 열거나 초기화하세요.")
            elif "reset_id" in info:
                self.status.setText("자동 연결 해제됨 · PDF / GP 열기 또는 다시 찾기를 누르세요.")

    def choose_pdf(self):
        filename, _ = QFileDialog.getOpenFileName(
            self,
            "곡에 연결할 악보",
            str(self.paths.score_targets),
            "악보 (*.pdf *.gp3 *.gp4 *.gp5);;PDF (*.pdf);;Guitar Pro (*.gp3 *.gp4 *.gp5)",
        )
        if filename:
            self.open_pdf(Path(filename), reset_encoding=True)

    def open_pdf(self, pdf, prepared=None, *, reset_encoding=False):
        if pdf.suffix.lower() in GP_EXTENSIONS:
            track, encoding = 1, "auto"
            try:
                link = score_link(self.paths, self.source_hash)
                if (self.paths.root / link["pdf"]).resolve() == pdf.resolve():
                    track = int(link.get("track", 1))
                    if not reset_encoding and link.get("gp_encoding") in GP_ENCODINGS:
                        encoding = link["gp_encoding"]
            except (OSError, ValueError, KeyError, TypeError):
                pass
            self.gp_prepare_requested.emit({
                "gp": str(pdf), "gp-track": track, "gp-encoding": encoding,
            })
            return
        previous_pdf, previous_timeline = self.pdf, self.timeline_path
        try:
            self.view.load(pdf)
            self.pdf = pdf
            self.timeline = self.timeline_path = self.current_index = None
            self._follow_index = None
            self.gp_source = Path(prepared["source"]) if prepared else None
            self.gp_info = prepared
            self.ink.bind(pdf=pdf, track=prepared["metadata"]["track"] if prepared else 1)
            self.parts.blockSignals(True)
            self.parts.clear()
            if prepared:
                for part in prepared["tracks"]:
                    self.parts.addItem(
                        f"{part['name']}" + (" · 타악기" if part["percussion"] else ""),
                        part["number"],
                    )
                self.parts.setCurrentIndex(self.parts.findData(prepared["metadata"]["track"]))
            self.parts.blockSignals(False)
            self.parts.setVisible(bool(prepared))
            self.gp_encoding.setVisible(bool(prepared))
            encoding = prepared.get("requested_encoding", "auto") if prepared else "auto"
            if prepared:
                actual = prepared["metadata"]["encoding"].upper()
                label = f"문자 자동 · {actual}" if encoding == "auto" else "문자 자동"
                self.gp_encoding.setItemText(0, label)
                self.gp_encoding.setCurrentIndex(self.gp_encoding.findData(encoding))
            source = self.gp_source or pdf
            associate_score(
                source,
                self.paths,
                self.source_hash,
                prepared["metadata"]["track"] if prepared else 1, encoding,
            )
            self.name.setText(source.name)
            self.name.setToolTip(str(source))
            self.page.blockSignals(True)
            self.page.setRange(1, len(self.view.document))
            self.page.setSuffix(f" / {len(self.view.document)}")
            self.page.setValue(1)
            self.page.blockSignals(False)
            self.status.setText("PDF 준비 완료 · 사전 분석으로 반복 순서와 마디 시간을 계산하세요.")
            self.measure.setText("—")
            try:
                cached = load_last_timeline(pdf, self.paths, self.source_hash)
            except ValueError as error:
                # 캐시 설정에 문제가 있어도 읽을 수 있는 악보는 그대로 보여 준다.
                if previous_pdf == pdf and previous_timeline is not None:
                    try:
                        self.load_timeline(previous_timeline)
                    except (OSError, ValueError, TypeError, KeyError):
                        pass
                kept = ("악보와 기존 마디 시간표를 유지합니다." if self.timeline is not None
                        else "악보 화면을 유지합니다.")
                self.status.setText(
                    f"{kept} 캐시 저장 위치를 확인해 주세요.\n"
                    f"{error} 음원 → 상세 옵션에서 저장 위치를 확인한 뒤 다시 찾기를 누르세요."
                )
            else:
                if cached:
                    self.load_timeline(cached[0])
        except Exception as error:
            self.clear_score()
            self._pending_link = True
            self.status.setText(f"악보 읽기 실패: {error}")
        self.set_busy(self.busy)
        self.timeline_changed.emit()

    def change_part(self, _index):
        if self.portable_bundle is not None and not self.busy:
            try:
                self.open_portable_part(self.parts.currentData())
            except (OSError, ValueError, KeyError, TypeError, StopIteration) as error:
                self.status.setText(f"저장된 악보를 열지 못했습니다. .magic을 다시 여세요: {error}")
            return
        if self.gp_source and not self.busy:
            self.gp_prepare_requested.emit(
                {"gp": str(self.gp_source), "gp-track": self.parts.currentData(),
                 "gp-encoding": self.gp_encoding.currentData()}
            )

    def bind_portable(self, bundle):
        self.clear_score()
        self.portable_bundle = bundle
        # Stored scores need only part selection; omit source-analysis controls.
        self.part_row.removeWidget(self.parts)
        self.layout().insertWidget(1, self.parts)
        self.tools.hide()
        self.tools_toggle.hide()
        self.source_hash = bundle["archive_hash"]
        self.audio = None
        self.parts.blockSignals(True)
        self.parts.clear()
        for part in bundle["parts"]:
            self.parts.addItem(
                part["name"] + (" · 타악기" if part["percussion"] else ""), part["track"]
            )
        self.parts.blockSignals(False)
        self.parts.setToolTip("파일에 함께 저장된 악보 파트를 선택합니다. 재분석하지 않습니다.")
        self.parts.setVisible(bundle["score"]["kind"] == "gp")
        self.name.setText(bundle["title"] + " · .magic에 저장된 악보")
        self.name.setToolTip("")
        self.open_portable_part(bundle["default_part"])

    def open_portable_part(self, track):
        bundle = self.portable_bundle
        if bundle is None:
            return
        part = next(item for item in bundle["parts"] if item["track"] == track)
        plan = ScoreTimeline.load(Path(part["timeline"]))
        if (plan.data["audio_sha256"] != bundle["archive_hash"]
                or plan.data["pdf_sha256"] != part["page_inventory_sha256"]):
            raise ValueError("저장된 악보가 변경되었습니다. .magic 파일을 다시 여세요.")
        self.view.load_pages(part["pages"])
        self.ink.bind(bundle=bundle, track=track)
        from ..scores.timeline_edit import apply_common, fixed_practice, read_draft

        draft = read_draft(self.paths, bundle)
        if draft is not None:
            plan = ScoreTimeline(apply_common(plan.data, draft))
            if settings := fixed_practice(draft):
                plan.data["fixed_practice"] = settings
        self.timeline = plan
        self.timeline_path = Path(part["timeline"])
        self.current_index = self._follow_index = None
        self.parts.setCurrentIndex(self.parts.findData(track))
        self.page.blockSignals(True)
        self.page.setRange(1, len(part["pages"]))
        self.page.setSuffix(f" / {len(part['pages'])}")
        self.page.setValue(1)
        self.page.blockSignals(False)
        state = "보정 저장됨" if plan.data.get("reviewed") else "시간표 확인 권장"
        if "fixed_practice" in plan.data:
            state += f" · 고정 {plan.data['fixed_practice']['bpm']:g} BPM"
        self.status.setText(f"저장된 악보 · {len(plan.cues)}개 연주 마디 · {state}")
        self.status.setToolTip("\n".join(plan.data.get("warnings", [])))
        self.set_busy(self.busy)
        self.update_view_status()
        self.on_position(self.player.position() if self.player else self.last_position)
        self.timeline_changed.emit()

    def accept_gp(self, info):
        self.open_pdf(Path(info["pdf"]), prepared=info)
        if self.pdf and not self.timeline:
            self.status.setText("파트 준비 완료 · 악보 사전 분석으로 반주와 연결하세요.")

    def load_timeline(self, path):
        plan = ScoreTimeline.load(Path(path))
        if (
            not self.pdf
            or plan.data["audio_sha256"] != self.source_hash
            or plan.data["pdf_sha256"] != hash_file(self.pdf)
        ):
            raise ValueError("현재 곡·PDF와 분석 결과가 일치하지 않습니다.")
        self.timeline_path, self.timeline = Path(path), plan
        self.current_index = None
        self._follow_index = None
        if plan.data.get("scroll"):
            index = self.zoom.findData(plan.data["scroll"]["profile"]["zoom"])
            if index < 0:
                value = plan.data["scroll"]["profile"]["zoom"]
                self.zoom.addItem(f"{value * 100:g}%", value)
                index = self.zoom.count() - 1
            self.zoom.blockSignals(True)
            self.zoom.setCurrentIndex(index)
            self.zoom.blockSignals(False)
            self.view.zoom = self.zoom.currentData()
            self.view.render()
        state = "보정 저장됨" if plan.data.get("reviewed") else "자동 추정 · 시간표 확인 권장"
        geometry = plan.data.get("pdf_layout", {})
        method = {
            "pdf-staves-barlines": "PDF 마디 위치",
            "pdf-only-staves-barlines": "PDF 마디선 + 입력 박자",
            "musicxml-assisted": "MusicXML 보조 배치",
            "guitar-pro-native": "마디 직접 연결",
        }.get(geometry.get("method"), "")
        source = ""
        if (plan.data.get("gp_display")
                or plan.data.get("notation_source", {}).get("method") == "guitar-pro"):
            source = "GP 원본"
        elif plan.data.get("xml_sha256"):
            source = {
                "explicit": "선택한 MusicXML", "matching": "같은 이름의 MusicXML",
                "recovered": "이전 분석의 MusicXML", "reviewed": "보정한 MusicXML",
                "embedded": "PDF 내장 MusicXML", "omr": "PDF 음표·기호 인식",
            }.get(plan.data.get("notation_selection"), "MusicXML")
        method = " · ".join(part for part in (source, method) if part)
        alignment = plan.data.get("alignment", {})
        timing = alignment.get("method", "").removeprefix("pdf-")
        if timing == "chroma-dtw":
            method += " · 음표·음원 자동 정렬"
        elif timing in {"fixed-tempo", "duration-tempo"} and alignment.get("bpm"):
            label = "고정" if timing == "fixed-tempo" else "전체 길이 · 평균"
            method += f" · {label} {alignment['bpm']:.2f} BPM"
        if alignment.get("route_review"):
            state = "반복·코다 보정 필요 · 임시 인쇄 순서"
        elif alignment.get("route_source") == "pdf-symbols":
            state += " · PDF 반복·이동 기호 적용"
        if geometry.get("measure_count") is not None:
            method = " · ".join(filter(None, (method, f"원본 {geometry['measure_count']}마디")))
        review_lines = len({
            (item["page"], item["system"]) for item in geometry.get("review_required", [])
        })
        self.status.setText(
            f"{len(plan.cues)}개 연주 마디 · {state}"
            + (f"\n{method}" if method else "")
            + ("\nPDF 기준 임시 시간표 · 시간표·보정에서 시간·페이지 확인"
               if plan.data.get("analysis_fallback") else "")
            + (f"\n배치 확인 필요 {review_lines}줄" if review_lines else "")
            + ("\n이전 버전의 반복·코다 누락 가능성 · 악보 사전 분석을 다시 실행하세요."
               if stale_pdf_fallback(plan.data) or stale_fixed_route(plan.data) else "")
        )
        details = []
        for index, page in enumerate(geometry.get("pages", [])):
            width, height = page["size_points"]
            orientation = "가로" if page["orientation"] == "landscape" else "세로"
            paper = page.get("format", "custom").replace("custom", "사용자 규격")
            details.append(
                f"{index + 1}쪽: {paper} {orientation}, {width:g} × {height:g} pt, "
                f"{page['systems']}줄, 기울기 보정 {page['deskew_degrees']:g}°"
            )
        self.status.setToolTip("\n".join([
            self.status.text(), *details, *plan.data.get("warnings", []),
        ]))
        self.set_busy(self.busy)
        self.update_view_status()
        self.on_position(self.player.position() if self.player else self.last_position)
        self.timeline_changed.emit()

    def set_busy(self, busy):
        self.busy = busy
        self.tools.updateGeometry()
        editable = self.portable_bundle is None
        self.choose.setEnabled(not busy and editable and self.audio is not None)
        self.refresh.setEnabled(not busy and editable and self.audio is not None)
        self.reset.setEnabled(
            not busy and editable and self.audio is not None
            and (self.pdf is not None or self._pending_link)
        )
        self.analyze.setEnabled(not busy and editable and self.pdf is not None)
        self.review.setEnabled(not busy and self.timeline is not None)
        self.fixed_bpm.setVisible(not editable and self.timeline is not None)
        self.fixed_bpm.setEnabled(not busy and not editable and self.timeline is not None)
        self.review.setToolTip(
            "마디 건너뛰기·구간 이동·초 단위 세부 설정. 보정 후 .magic을 다시 저장하세요."
        )
        self.parts.setEnabled(not busy)
        self.gp_encoding.setEnabled(not busy)
        if not busy and self.gp_info:
            encoding = self.gp_info.get("requested_encoding", "auto")
            self.gp_encoding.setCurrentIndex(self.gp_encoding.findData(encoding))
            self.parts.setCurrentIndex(self.parts.findData(self.gp_info["metadata"]["track"]))

    def change_zoom(self):
        self.view.zoom = self.zoom.currentData()
        self.view.render()
        self.view_changed()

    def view_changed(self):
        self.reset_follow()
        self.update_view_status()
        self.on_position(self.player.position() if self.player else self.last_position)

    def view_matches(self):
        return bool(
            self.timeline
            and self.timeline.data.get("scroll")
            and self.timeline.data["scroll"]["profile"] == self.view.profile()
        )

    def update_view_status(self):
        frames = (self.timeline.data.get("scroll") or {}).get("frames", []) if self.timeline else []
        if frames and all(frame.get("box") for frame in frames):
            self.view_status.setText(
                "현재 마디를 중앙에 두고 PDF·GP 페이지를 이어서 따라갑니다. "
                "배율·악보 영역을 바꿔도 재분석 없이 적용됩니다."
            )
        elif not self.timeline or not self.timeline.data.get("scroll"):
            self.view_status.setText("현재 마디 중앙 따라가기: 먼저 악보 사전 분석을 실행하세요.")
        elif self.view_matches():
            self.view_status.setText("마디 위치가 없는 구간은 기존 화면 이동 경로로 재생합니다.")
        elif any(frame.get("box") for frame in frames):
            self.view_status.setText(
                "마디 위치가 있는 구간은 중앙을 따라갑니다. 없는 구간은 "
                "기존 시간표를 유지하고 화면 이동 경로를 다시 분석하세요."
            )
        else:
            self.view_status.setText(
                "페이지는 자동으로 넘깁니다. 확대 스크롤은 사전 분석에서 "
                "기존 시간표를 유지하고 재분석하세요."
            )
        if self.timeline and (not frames or not all(frame.get("box") for frame in frames)):
            self.view_status.setText(
                self.view_status.text()
                + "\n중앙 따라가기에 필요한 마디 위치를 추가하려면 "
                "기존 시간표를 유지하고 화면 이동 경로를 다시 분석하세요."
            )
        self.view_status.setToolTip(self.view_status.text())

    def attach_player(self, player):
        self.player = player
        player.playbackStateChanged.connect(self.transport_changed)
        player.playbackRateChanged.connect(lambda _: self.on_position(player.position()))

    def transport_changed(self, state):
        from PySide6.QtMultimedia import QMediaPlayer

        self.reset_follow()
        self.on_position(self.player.position())
        if state == QMediaPlayer.PlaybackState.PlayingState:
            self.camera_timer.start()
        else:
            self.camera_timer.stop()

    def follow_clock(self):
        # Only read saved timing and geometry; page rendering is queued separately.
        if self.player:
            seconds = (
                self.last_position / 1000
                + (time.monotonic() - self.anchor_time) * self.player.playbackRate()
            )
            self.follow_position(seconds)

    def manual_page(self, value):
        if not self.view.document:
            return
        self.follow.setChecked(False)
        self.jump_page(max(0, min(len(self.view.document) - 1, value - 1)))

    def page_scrolled(self, page):
        self.page.blockSignals(True)
        self.page.setValue(page + 1)
        self.page.blockSignals(False)

    def jump_page(self, page, *, navigate=True):
        self.page_scrolled(page)
        if self.view.page != page:
            if navigate:
                self.view.show_page(page)
            else:
                self.view.set_page(page)

    def on_position(self, milliseconds):
        playing = self.player is not None and self.player.isPlaying()
        expected = self.last_position / 1000
        if playing:
            expected += (time.monotonic() - self.anchor_time) * self.player.playbackRate()
        snap = not playing or abs(milliseconds / 1000 - expected) > 0.35
        self.last_position = milliseconds
        self.anchor_time = time.monotonic()
        self.follow_position(milliseconds / 1000, snap=snap)

    def follow_position(self, seconds, *, snap=False):
        if not self.timeline:
            self.view.set_highlight(None, None)
            return
        index = self.timeline.index_at(seconds, self.timeline.data.get("offset", 0))
        if index is None:
            self.measure.setText("악보 시작 전 / 종료")
            self.current_index = None
            self.reset_follow()
            self.view.set_highlight(None, None)
            return
        cue = self.timeline.cues[index]
        self.current_index = index
        self.measure.setText(f"{cue['measure']}마디 · {cue['visit']}회차")
        frames = (self.timeline.data.get("scroll") or {}).get("frames", [])
        box = frames[index].get("box") if frames else None
        if self.follow.isChecked():
            self.jump_page(cue["page"], navigate=not box)
        self.view.set_highlight(cue["page"], box)
        if not self.follow.isChecked():
            return
        if box:
            previous = self._follow_index
            animate = (
                previous is not None and previous + 1 == index
                and self.timeline.cues[previous]["source_index"] + 1 == cue["source_index"]
                and 0 <= cue["page"] - self.timeline.cues[previous]["page"] <= 1
                and self.player is not None and self.player.isPlaying()
            )
            end = self.timeline.starts[index + 1] if index + 1 < len(frames) else self.timeline.end
            fraction = (
                seconds - self.timeline.data.get("offset", 0) - self.timeline.starts[index]
            ) / (end - self.timeline.starts[index])
            self.view.center_box(
                box, fraction, animate=animate, snap=snap or previous is None,
            )
            self._follow_index = index
        elif self.view_matches():
            self._follow_index = None
            camera = self.timeline.scroll_at(seconds)
            if camera:
                self.view.move_camera(camera[1], camera[2])

    def analysis_options(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("악보 사전 분석 설정")
        form = QFormLayout(dialog)
        form.setContentsMargins(16, 16, 16, 14)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        form.setVerticalSpacing(10)
        form.setHorizontalSpacing(16)
        form.addRow(score_heading("score", "악보 사전 분석"))
        profile = self.view.profile()
        form.addRow(
            "분석할 보기",
            QLabel(f"{self.zoom.currentText()} · {profile['width']} × {profile['height']} px"),
        )
        reuse = QCheckBox("기존 마디 시간표 유지 · 화면 이동 경로만 분석")
        reuse.setObjectName("scoreReuseTiming")
        stale_fallback = self.timeline is not None and (
            stale_pdf_fallback(self.timeline.data) or stale_fixed_route(self.timeline.data)
        )
        reuse.setChecked(self.timeline is not None and (
            not stale_fallback or self.timeline.data.get("reviewed")
        ))
        reuse.setEnabled(self.timeline is not None)
        form.addRow(reuse)
        if stale_fallback:
            notice = QLabel(
                "이전 분석에서 반복·코다가 빠졌을 수 있습니다. "
                "직접 보정하지 않은 결과는 전체 분석을 다시 하며, 기존 파일은 보존합니다."
            )
            notice.setWordWrap(True)
            form.addRow(notice)
        saved = self.timeline.data.get("signature", {}) if self.timeline else {}
        try:
            previous_xml = (recover_notation_source(self.pdf, self.paths, self.source_hash)
                            if not self.gp_source else None)
        except ValueError as error:
            self.status.setText(
                f"악보는 그대로 유지합니다. {error}\n"
                "음원 → 상세 옵션에서 저장 위치를 확인한 뒤 악보 사전 분석을 다시 누르세요."
            )
            dialog.deleteLater()
            return
        if previous_xml is not None and self.timeline_path is not None:
            recognition = (self.timeline_path.parent.parent / "recognition").resolve()
            generated = {recognition / "score.mxl"}
            version = saved.get("omr")
            if type(version) is int and 1 <= version <= 100:
                generated.add(recognition / f"v{version}/score.mxl")
            if previous_xml in generated and (recognition / "reviewed.musicxml").is_file():
                # 자동 캐시를 명시적 선택으로 보내면 새 보정본이 가려진다.
                previous_xml = None
        saved_mode = saved.get("mode")
        previous_mode = {"pdf": "tempo", "pdf-duration": "duration"}.get(saved_mode, saved_mode)
        if previous_xml is not None:
            form.addRow("이어 쓸 분석", QLabel("기존 인식 결과의 반복·코다 순서 사용 가능"))
        mode = QComboBox()
        mode.setObjectName("scoreAlignmentMode")
        percussion = self.gp_info and self.gp_info["metadata"]["percussion"]
        if not self.gp_source:
            mode.addItem("자동 · MusicXML 우선, 없으면 PDF 인식", "auto")
        if not percussion:
            mode.addItem("음표와 음원을 자동 정렬 (추정)", "audio")
        mode.addItem("고정 BPM · 입력한 빠르기로 진행", "tempo")
        mode.addItem("전체 길이 맞춤 · 평균 BPM 계산", "duration")
        previous_index = max(0, mode.findData(previous_mode))
        mode.setCurrentIndex(previous_index)
        form.addRow("마디 진행", mode)
        outer = form
        settings = QFrame()
        settings.setObjectName("card")
        form = QFormLayout(settings)
        form.setContentsMargins(14, 14, 14, 14)
        form.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        form.setVerticalSpacing(8)
        form.setHorizontalSpacing(14)
        details = ScoreToolsArea(settings, "마디 진행 세부 설정")
        details.setMinimumHeight(135)
        outer.addRow(details)
        xml = browse = bars_only = None
        if not self.gp_source:
            bars_only = QCheckBox("PDF 마디선·반복 기호와 입력 박자 사용")
            bars_only.setObjectName("scorePdfBarsOnly")
            # 처음에는 악보 원본과 내장 MusicXML까지 확인한다.
            previous_bars = saved_mode in {"pdf", "pdf-duration"} and not (
                self.timeline and stale_fixed_route(self.timeline.data)
                and not self.timeline.data.get("reviewed")
            )
            bars_only.setChecked(previous_bars)
            form.addRow(bars_only)
            xml = QLineEdit(str(previous_xml) if previous_xml is not None else "")
            xml.setObjectName("scoreMusicXML")
            xml.setPlaceholderText("비우면 자동으로 찾습니다.")
            xml.setToolTip("같은 이름의 파일, 이전 인식 결과, PDF 내장 MusicXML을 확인합니다.")
            browse = QPushButton("MusicXML 선택")
            set_icon(browse, "folder")

            def select_xml():
                path, _ = QFileDialog.getOpenFileName(
                    dialog, "MusicXML 선택", str(self.paths.score_targets),
                    "MusicXML (*.mxl *.musicxml *.xml)",
                )
                if path:
                    xml.setText(path)

            browse.clicked.connect(select_xml)
            source_row = QHBoxLayout()
            source_row.addWidget(xml, 1)
            source_row.addWidget(browse)
            form.addRow("MusicXML (선택)", source_row)
        bpm = QDoubleSpinBox()
        bpm.setObjectName("scoreBpm")
        bpm.setRange(20, 400)
        bpm.setDecimals(1)
        bpm.setSingleStep(0.1)
        bpm.setValue(self.bpm_provider() if self.gp_source and previous_mode != "tempo"
                     else saved.get("bpm", self.bpm_provider()))
        form.addRow("원곡 BPM (4분음표)", bpm)
        meter_beats = QSpinBox()
        meter_beats.setObjectName("scoreMeterBeats")
        meter_beats.setRange(1, 32)
        meter_beats.setValue(saved.get("meter_beats", 4))
        meter_unit = QComboBox()
        meter_unit.setObjectName("scoreMeterUnit")
        for unit in (1, 2, 4, 8, 16, 32):
            meter_unit.addItem(str(unit), unit)
        meter_unit.setCurrentIndex(meter_unit.findData(saved.get("meter_unit", 4)))
        meter = QHBoxLayout()
        meter.addWidget(meter_beats)
        meter.addWidget(QLabel("/"))
        meter.addWidget(meter_unit)
        if not self.gp_source:
            form.addRow("마디 박자 (PDF)", meter)
        lead = QDoubleSpinBox()
        lead.setObjectName("scoreLeadIn")
        lead.setRange(0, 1800)
        lead.setDecimals(3)
        lead.setValue(saved.get("lead_in", 0))
        form.addRow("악보 첫 박 (초)", lead)
        route = QLineEdit()
        route.setPlaceholderText("자동 인식 · 보정 예: 1-8,1-6,9-16")
        route.setToolTip("인쇄 번호가 아닌 원본 마디 순번(1부터). 반복을 모두 펼친 순서입니다.")
        route.setText(saved.get("route", ""))
        form.addRow("연주 순서 직접 보정", route)
        force = QCheckBox("시간 정렬 다시 계산 (기존 보정본 보존)")
        form.addRow(force)
        hint = QLabel()
        hint.setObjectName("muted")
        hint.setWordWrap(True)
        form.addRow(hint)
        offset = self.timeline.data.get("offset", 0) if self.timeline else 0
        if offset:
            form.addRow(QLabel(f"기존 시작 싱크 {offset:+.3f}초를 유지합니다."))

        def using_bars():
            return (bars_only is not None and mode.currentData() in {"tempo", "duration"}
                    and bars_only.isChecked())

        def controls_changed(*_):
            checked = reuse.isChecked()
            if checked:
                with QSignalBlocker(mode):
                    mode.setCurrentIndex(previous_index)
                if bars_only is not None:
                    with QSignalBlocker(bars_only):
                        bars_only.setChecked(previous_bars)
            choice = mode.currentData()
            for widget in (route, meter_beats, meter_unit, force):
                widget.setEnabled(not checked)
            show_bpm = choice in {"auto", "tempo"}
            bpm.setEnabled(not checked and show_bpm)
            lead.setEnabled(not checked and choice != "audio")
            form.setRowVisible(bpm, show_bpm)
            form.setRowVisible(lead, choice != "audio")
            if bars_only is not None:
                form.setRowVisible(bars_only, choice in {"tempo", "duration"})
                bars_only.setEnabled(not checked)
                xml.setEnabled(not checked and not using_bars())
                browse.setEnabled(xml.isEnabled())
            if checked:
                hint.setText("마디 진행을 바꾸면 시간표 유지가 해제됩니다. "
                             "BPM이나 첫 박만 고치려면 위 유지 체크를 끄세요. "
                             "기존 보정본은 별도로 남습니다.")
                return
            description = {
                "auto": "MusicXML이나 이전 인식 결과를 우선 사용합니다. "
                        "PDF 음표 인식이 실패하면 마디선과 입력 BPM·박자로 추정합니다.",
                "audio": "음표와 원곡을 미리 비교해 마디별 시각을 추정합니다.",
                "tempo": "첫 박부터 입력한 BPM으로 일정하게 진행합니다.",
                "duration": "첫 박부터 음원 끝까지 박 수에 따라 나눕니다. "
                            "끝에 무음이 길면 고정 BPM을 권장합니다.",
            }[choice]
            if using_bars():
                description += "\n음표 인식 없이 PDF에서 도돌이표와 코다를 읽습니다. "
                description += "스캔·반복 엔딩은 직접 보정하거나 MusicXML을 연결하세요."
            elif bars_only is not None and choice in {"tempo", "duration"}:
                description += "\n연결된 악보의 박자·반복·코다를 따릅니다. "
                description += ("없으면 PDF 기호와 입력 박자를 씁니다."
                                if choice == "duration" else "없으면 PDF 기호를 인식합니다.")
            hint.setText(description)

        def change_mode():
            # 진행 방식을 고르면 저장된 시간표가 새 설정을 가리지 않게 한다.
            reuse.setChecked(False)
            controls_changed()

        metrics = hint.fontMetrics()
        line_height = max(metrics.lineSpacing(), metrics.boundingRect("마디").height())
        hint.setMinimumHeight(line_height * (3 if self.gp_source else 5))
        mode.currentIndexChanged.connect(change_mode)
        if bars_only is not None:
            bars_only.toggled.connect(controls_changed)
            xml.textChanged.connect(lambda value: bars_only.setChecked(False) if value else None)
        reuse.toggled.connect(controls_changed)
        controls_changed()
        buttons = score_buttons(analyze=True)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        outer.addRow(buttons)
        height = (470 if self.gp_source else 680) + (50 if stale_fallback else 0)
        dialog.resize(604, min(height, dialog.screen().availableGeometry().height() - 54))
        if dialog.exec() == QDialog.DialogCode.Accepted:
            options = {
                "audio": str(self.audio),
                "pdf": str(self.pdf),
                "mode": (("pdf-duration" if mode.currentData() == "duration" else "pdf")
                         if using_bars() else mode.currentData()),
                "bpm": bpm.value(),
                "meter-beats": meter_beats.value(),
                "meter-unit": meter_unit.currentData(),
                "lead-in": lead.value(),
                "route": route.text().strip(),
                "musicxml": xml.text().strip() if xml is not None and not using_bars() else "",
                "gp-track": 1,
                "force": force.isChecked(),
                "zoom": profile["zoom"],
                "view-width": profile["width"],
                "view-height": profile["height"],
            }
            if reuse.isChecked():
                options["base-timeline"] = str(self.timeline_path)
            elif self.timeline:
                options["start-offset"] = offset
            if self.gp_source:
                options["gp"] = str(self.gp_source)
                options["gp-track"] = self.parts.currentData()
                options["gp-encoding"] = self.gp_info["metadata"]["encoding"]
                options["musicxml"] = ""
            self.analysis_requested.emit(options)

    def edit_fixed_bpm(self):
        from .timeline_gui import FixedTempoDialog

        if self.busy or self.portable_bundle is None or self.timeline is None:
            return
        try:
            dialog = FixedTempoDialog(self)
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return
            data = dialog.retimed()
            self.save_timeline(data)
            self.fixed_tempo_saved.emit(data["fixed_practice"])
            self.status.setText(
                f"고정 {data['fixed_practice']['bpm']:g} BPM 적용 · "
                "다른 기기에서 쓰려면 .magic 복사본을 저장하세요."
            )
        except (ValueError, OSError) as error:
            QMessageBox.warning(self, "고정 BPM 확인", str(error))

    def edit_timeline(self):
        from .timeline_gui import TimelineEditor

        if self.timeline and not self.busy:
            TimelineEditor(self).exec()

    def save_timeline(self, data):
        from ..scores.timeline_edit import save_draft

        ScoreTimeline(data)
        if self.portable_bundle:
            save_draft(self.paths, self.portable_bundle, data)
            self.open_portable_part(self.parts.currentData())
            self.status.setText("시간표 보정 저장됨 · 옮기려면 .magic 복사본을 저장하세요.")
        else:
            ScoreTimeline(data).save(self.timeline_path)
            self.load_timeline(self.timeline_path)

    def edit_timeline_seconds(self, draft=None):
        if not self.timeline:
            return
        plan = ScoreTimeline(deepcopy(draft if draft is not None else self.timeline.data))
        result = None
        dialog = QDialog(self)
        dialog.setWindowTitle("세부 설정 · 초 단위 보정")
        dialog.resize(760, min(680, dialog.screen().availableGeometry().height() - 54))
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(16, 16, 16, 14)
        layout.setSpacing(10)
        layout.addLayout(score_heading("clock", "초 단위 보정"))
        notice = QLabel(
            "행을 더블클릭해 시작 시간을 확인하세요. 가져온 악보는 시작 시간만 수정할 수 있습니다."
            if self.portable_bundle else
            "행을 더블클릭해 추정 시각을 확인하세요. 시작 시간과 PDF 페이지를 수정할 수 있습니다."
        )
        notice.setWordWrap(True)
        notice.setObjectName("muted")
        layout.addWidget(notice)
        if warnings := plan.data.get("warnings", []):
            messages = WrappedLabel("\n".join(warnings))
            layout.addWidget(status_area(messages, "시간표 경고"))
        settings = QFrame()
        settings.setObjectName("card")
        sync = QVBoxLayout(settings)
        sync.setContentsMargins(14, 12, 14, 12)
        sync.setSpacing(7)
        row = QHBoxLayout()
        offset = QDoubleSpinBox()
        offset.setObjectName("score_start_offset")
        offset.setRange(-1800, 1800)
        offset.setDecimals(3)
        offset.setSingleStep(0.01)
        offset.setSuffix(" 초")
        offset.setValue(plan.data.get("offset", 0))
        offset.setAccessibleName("악보 시작 싱크 · 전체 보정")
        row.addWidget(QLabel("악보 시작 싱크 · 전체 보정"))
        row.addWidget(offset, 1)
        hint = QLabel(
            "+는 악보를 늦게, −는 빠르게 시작합니다. 예: 앞에 드럼이 2초 있으면 +2.000초.\n"
            "모든 마디와 악보 종료에 함께 적용되며, 저장 후 새로 내보낸 .magic에도 반영됩니다."
        )
        hint.setWordWrap(True)
        hint.setObjectName("muted")
        reset = QPushButton("시작 싱크 초기화 (0초)")
        set_icon(reset, "undo")
        reset.setObjectName("reset_score_start_offset")
        reset.clicked.connect(lambda: offset.setValue(0))
        row.addWidget(reset)
        sync.addLayout(row)
        sync.addWidget(hint)
        preview = QLabel()
        preview.setObjectName("score_start_preview")
        preview.setWordWrap(True)
        sync.addWidget(preview)
        layout.addWidget(settings)
        table = QTableWidget(len(plan.cues), 6)
        score_table(table)
        table.setAccessibleName("마디별 페이지와 시작 시각")
        table.setHorizontalHeaderLabels(["원본 순번", "마디", "회차", "페이지", "시작 초", "기호"])
        for row, cue in enumerate(plan.cues):
            for col, value in enumerate(
                [
                    cue["source_index"] + 1,
                    cue["measure"],
                    cue["visit"],
                    cue["page"] + 1,
                    cue["start"],
                    ", ".join(cue.get("marks", [])),
                ]
            ):
                item = QTableWidgetItem(str(value))
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if col not in (3, 4) or (self.portable_bundle and col == 3):
                    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                table.setItem(row, col, item)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(table, 1)
        form = QFormLayout()
        end = QDoubleSpinBox()
        end.setRange(0, 86400)
        end.setDecimals(3)
        end.setValue(plan.end)
        form.addRow("악보 종료 시간 (초)", end)
        layout.addLayout(form)

        def update_preview():
            try:
                first = float(table.item(0, 4).text()) + offset.value()
                preview.setText(f"보정 후 첫 마디: 원곡 {first:.3f}초 · 표의 시간 + 보정값")
            except ValueError:
                preview.setText("첫 마디 시작 시간을 숫자로 입력하세요.")

        offset.valueChanged.connect(update_preview)
        table.itemChanged.connect(update_preview)
        update_preview()

        def seek_row(row, _):
            try:
                self.seek_requested.emit(
                    max(0, round((float(table.item(row, 4).text()) + offset.value()) * 1000))
                )
            except ValueError:
                pass

        table.cellDoubleClicked.connect(seek_row)
        buttons = score_buttons()

        def save():
            nonlocal result
            try:
                data = deepcopy(plan.data)
                for row, cue in enumerate(data["cues"]):
                    cue["start"] = float(table.item(row, 4).text())
                    cue["page"] = int(table.item(row, 3).text()) - 1
                if any(a["page"] != b["page"] for a, b in zip(data["cues"], plan.cues)):
                    data.pop("scroll", None)
                    data.pop("view_signature", None)
                data.update(offset=offset.value(), end=end.value(), reviewed=True)
                ScoreTimeline(data)
                if draft is None:
                    self.save_timeline(data)
                result = data
                dialog.accept()
            except (ValueError, OSError) as error:
                QMessageBox.warning(dialog, "보정 값 확인", str(error))

        buttons.accepted.connect(save)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        dialog.exec()
        return result
