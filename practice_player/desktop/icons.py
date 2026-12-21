# SPDX-License-Identifier: GPL-3.0-only
"""Local stroke icons for the workspace, dialogs and floating controls."""

from PySide6.QtCore import QByteArray, QEvent, QObject, QRectF, QSize, Qt
from PySide6.QtGui import QIcon, QPainter, QPalette, QPixmap
from PySide6.QtSvg import QSvgRenderer

PATHS = {
    "brand": '<rect width="24" height="24" rx="6" fill="#0969da" stroke="none"/>'
             '<path d="M8 16V8l5 4 5-6v9" stroke="white" stroke-width="2.1"/>'
             '<path d="M6 16h.2M16 15h.2" stroke="white" stroke-width="4"/>'
             '<path d="m12 3 .6 2L15 6l-2.4.8L12 9l-.8-2.2L9 6l2.2-1z" fill="#ffd381"'
             ' stroke="none"/>',
    "vocals": '<rect x="8" y="2" width="8" height="13" rx="4"/>'
              '<path d="M5 10v1a7 7 0 0 0 14 0v-1M12 18v4M9 22h6"/>',
    "guitar": '<path d="m14 8 6-6 2 2-6 6c1 4-1 5-3 6-1 6-6 8-10 4s-1-9 5-10q1-4 6-2z"/>'
              '<circle cx="10" cy="14" r="1.6"/>',
    "drums": '<ellipse cx="12" cy="10" rx="9" ry="3"/><path d="M3 10v8c0 4 18 4 18 0v-8'
             'M5 2l6 7M19 2l-5 7M7 13v6M17 13v6"/>',
    "bass": '<path d="M16 2h5l-1 4-3 1-6 8M7 10q2 3 5 0l3 3q-3 2-2 5c-3 8-16-1-9-6z"/>',
    "keys": '<rect x="2" y="5" width="20" height="14" rx="2"/>'
            '<path d="M7 5v14M12 5v14M17 5v14M6 6v6h2V6M16 6v6h2V6"/>',
    "piano": '<path d="M3 18V9q0-5 5-5h2c5 0 3 5 8 5h3v9zM3 14h18M5 18v3M19 18v3"/>',
    "synth": '<path d="M2 12c6-25 14 25 20 0M3 19h6M15 5h6"/>',
    "gear": '<path d="M10 1h4l.5 2.3 2.1.9 2-1.2 2.8 2.8-1.2 2 .8 2.1 2 .4v3.5'
            'l-2 .4-.8 2.1 1.2 2-2.8 2.8-2-1.2-2.1.8L14 23h-4l-.5-2.3-2.1-.8-2 1.2'
            '-2.8-2.8 1.2-2L3 14.2l-2-.4v-3.5l2-.4.8-2.1-1.2-2L5.4 3l2 1.2 2.1-.9z"/>'
            '<circle cx="12" cy="12" r="3.7"/>',
    "play": '<path d="M7 4l13 8-13 8z" fill="currentColor"/>',
    "pause": '<path d="M6 5h4v14H6zM14 5h4v14h-4z" fill="currentColor"/>',
    "cancel": '<path d="M5 5h14v14H5z" fill="currentColor"/>',
    "previous": '<path d="M5 5v14M19 5v14L9 12z" fill="currentColor"/>',
    "next": '<path d="M19 5v14M5 5v14l10-7z" fill="currentColor"/>',
    "metronome": '<path d="M8 3h8l4 18H4zM12 16l5-10M8 17h8"/>',
    "options": '<path d="M4 6h16M4 12h16M4 18h16"/>'
               '<circle cx="9" cy="6" r="2"/><circle cx="15" cy="12" r="2"/>'
               '<circle cx="9" cy="18" r="2"/>',
    "palette": '<path d="M12 3a9 9 0 1 0 0 18h1a2 2 0 0 0 1-3.7 1.7 1.7 0 0 1 1-3.1h2'
               'a4 4 0 0 0 4-4C21 6.4 17 3 12 3z"/>'
               '<path d="M7 10h.01M10 6.5h.01M15 7h.01M17.5 10.5h.01"/>',
    "folder": '<path d="M2 7V5a1 1 0 0 1 1-1h6l2 3h10a1 1 0 0 1 1 1v10a2 2 0 0 1-2 2H4'
              'a2 2 0 0 1-2-2zM2 10h20"/>',
    "file": '<path d="M6 2h8l5 5v15H5V2zM14 2v6h5M9 12h6M9 16h4"/>',
    "import": '<path d="M12 3v12m-5-5 5 5 5-5M4 14v6h16v-6"/>',
    "export": '<path d="M12 15V3m-5 5 5-5 5 5M4 12v8h16v-8"/>',
    "edit": '<path d="M4 16 16 4q2-2 4 0t0 4L8 20l-5 1zM14 6l4 4M13 20h8"/>',
    "check": '<path d="M4 12l5 5L20 6"/>',
    "save": '<path d="M4 3h13l4 4v14H3V3zM8 3v6h8V3M7 21v-8h10v8"/>',
    "refresh": '<path d="M20 9a8.5 8.5 0 1 0 0 6M20 4v5h-5"/>',
    "more": '<path d="M5 12h.1M12 12h.1M19 12h.1" stroke-width="3.4"/>',
    "score": '<path d="M3 5h13M3 10h10M3 15h6M3 20h4M18 17V7l3 2"/>'
             '<ellipse cx="15" cy="18" rx="3" ry="2.5"/>',
    "timing": '<path d="M4 4v16M20 4v16M2 12h20M9 9v6M15 7v10"/>',
    "pen": '<path d="m3 21 3-11 9-5 4 4-5 9zM3 21l6-6M16 4l1-1q1-1 2 0l2 2q1 1 0 2l-1 1"/>'
           '<circle cx="10" cy="14" r="1"/>',
    "erase": '<path d="m3 14 11-11 8 8-10 10H9zM8 9l8 8M11 21h10"/>',
    "undo": '<path d="M9 4 3 10l6 6M3 10h12a6 6 0 0 1 6 6v3"/>',
    "redo": '<path d="m15 4 6 6-6 6m6-6H9a6 6 0 0 0-6 6v3"/>',
    "trash": '<path d="M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7M14 10v7"/>',
    "fit": '<path d="M3 4v16M21 4v16M6 12h12M9 9l-3 3 3 3m6-6 3 3-3 3"/>',
    "zoom": '<circle cx="10" cy="10" r="7"/><path d="m15 15 6 6M7 10h6M10 7v6"/>',
    "expand": '<path d="M3 9V3h6m6 0h6v6m0 6v6h-6m-6 0H3v-6"/>',
    "collapse": '<path d="M9 3v6H3m18 0h-6V3m0 18v-6h6M3 15h6v6"/>',
    "home": '<path d="M5 5v14M19 5 8 12l11 7z"/>',
    "eye": '<path d="M2 12Q12-3 22 12 12 27 2 12Z"/><circle cx="12" cy="12" r="3"/>',
    "link": '<path d="m10 6 2-2a5.6 5.6 0 0 1 8 8l-2 2M6 10l-2 2a5.6 5.6 0 0 0 8 8l2-2'
            'M8 16l8-8"/>',
    "plus": '<path d="M4 12h16M12 4v16"/>',
    "minus": '<path d="M4 12h16"/>',
    "layers": '<path d="m2 7 10-5 10 5-10 5zM2 12l10 5 10-5M2 17l10 5 10-5"/>',
    "grid": '<path d="M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z"/>',
    "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 6v6l4 2"/>',
    "music": '<path d="M9 17V6l11-3v12M9 10l11-3"/><ellipse cx="6" cy="18" rx="3" ry="2.5"/>'
             '<ellipse cx="17" cy="16" rx="3" ry="2.5"/>',
    "close": '<path d="M6 6l12 12M6 18 18 6"/>',
    "search": '<circle cx="10" cy="10" r="7"/><path d="m15 15 6 6"/>',
    "chevronLeft": '<path d="m15 5-7 7 7 7"/>',
    "chevronRight": '<path d="m9 5 7 7-7 7"/>',
    "chevronUp": '<path d="m5 15 7-7 7 7"/>',
    "chevronDown": '<path d="m5 9 7 7 7-7"/>',
    "repeat": '<path d="M4 11V9q0-3 3-3h13m-4-4 4 4-4 4M20 13v2q0 3-3 3H4m4 4-4-4 4-4"/>',
    "wave": '<path d="M2 10v4M6 6v12M10 3v18M14 8v8M18 5v14M22 10v4"/>',
    "speed": '<path d="M4 18a10 10 0 1 1 16 0H4zM12 14l5-6"/><circle cx="12" cy="14" r="1"/>',
    "group": '<circle cx="9" cy="8" r="4"/><path d="M2 20q0-6 7-6t7 6M16 4a4 4 0 0 1 0 8'
             'M18 14q4 1 4 6"/>',
    "copy": '<rect x="8" y="8" width="13" height="13" rx="3"/><path d="M5 16H3V3h13v2"/>',
    "library": '<path d="M3 4v16M8 4v16M12 4v16M16 5l5 14"/>',
}
PATHS["settings"] = PATHS["gear"]


def header_icon(name, color, size=24, gap=0):
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" '
        f'fill="none" stroke="{color}" stroke-width="1.8" '
        f'stroke-linecap="round" stroke-linejoin="round">{PATHS[name]}</svg>'
    ).replace("currentColor", color)
    pixmap = QPixmap(2 * (size + gap), 2 * size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    QSvgRenderer(QByteArray(svg.encode())).render(painter, QRectF(0, 0, 2 * size, 2 * size))
    painter.end()
    pixmap.setDevicePixelRatio(2)
    return QIcon(pixmap)


class _Glyph(QObject):
    def __init__(self, widget):
        super().__init__(widget)
        widget.installEventFilter(self)

    def eventFilter(self, widget, event):
        if event.type() in (QEvent.Type.Show, QEvent.Type.PaletteChange):
            self.render(widget)
        return False

    def render(self, widget):
        color = widget.palette().color(QPalette.ColorGroup.Active, self.role).name()
        label = self.role == QPalette.ColorRole.WindowText
        gap = 4 if not label and widget.text() else 0
        key = self.name, self.size, color, gap
        if getattr(self, "key", None) == key:
            return
        self.key = key
        icon = header_icon(self.name, color, self.size, gap)
        if label:
            widget.setPixmap(icon.pixmap(QSize(self.size, self.size), 2.0))
        else:
            widget.setIconSize(QSize(self.size + gap, self.size))
            widget.setIcon(icon)


def _bind(widget, name, size, role):
    if not hasattr(widget, "_glyph"):
        widget._glyph = _Glyph(widget)
    glyph = widget._glyph
    glyph.name, glyph.size, glyph.role = name, size, role
    glyph.render(widget)


def set_icon(button, name, size=17):
    _bind(button, name, size, QPalette.ColorRole.ButtonText)


def label_icon(label, name, size=19):
    if label.objectName() == "glyph":
        label.setProperty("symbol", name)
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        label.setFixedSize(30, 30)
    else:
        label.setFixedSize(size, size)
    _bind(label, name, size, QPalette.ColorRole.WindowText)
