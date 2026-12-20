# SPDX-License-Identifier: GPL-3.0-only
"""Small shared header pictograms, drawn with the current text color."""

from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

PATHS = {
    "gear": '<path d="M10 1h4l.5 2.3 2.1.9 2-1.2 2.8 2.8-1.2 2 .8 2.1 2 .4v3.5'
            'l-2 .4-.8 2.1 1.2 2-2.8 2.8-2-1.2-2.1.8L14 23h-4l-.5-2.3-2.1-.8-2 1.2'
            '-2.8-2.8 1.2-2L3 14.2l-2-.4v-3.5l2-.4.8-2.1-1.2-2L5.4 3l2 1.2 2.1-.9z"/>'
            '<circle cx="12" cy="12" r="3.7"/>',
    "play": '<path d="M7 4l13 8-13 8z" fill="#102c2b"/>',
    "pause": '<path d="M6 5h4v14H6zM14 5h4v14h-4z" fill="#102c2b"/>',
    "cancel": '<path d="M5 5h14v14H5z" fill="#102c2b"/>',
    "previous": '<path d="M5 5v14M19 5v14L9 12z" fill="white"/>',
    "next": '<path d="M19 5v14M5 5v14l10-7z" fill="white"/>',
    "metronome": '<path d="M8 3h8l4 18H4zM12 16l5-10M8 17h8"/>',
    "options": '<path d="M4 6h16M4 12h16M4 18h16"/>'
               '<circle cx="9" cy="6" r="2"/><circle cx="15" cy="12" r="2"/>'
               '<circle cx="9" cy="18" r="2"/>',
    "palette": '<path d="M12 3a9 9 0 1 0 0 18h1a2 2 0 0 0 1-3.7 1.7 1.7 0 0 1 1-3.1h2'
               'a4 4 0 0 0 4-4C21 6.4 17 3 12 3z"/>'
               '<path d="M7 10h.01M10 6.5h.01M15 7h.01M17.5 10.5h.01"/>',
}


def header_icon(name, color):
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" '
        f'fill="none" stroke="{color}" stroke-width="1.8" '
        f'stroke-linecap="round" stroke-linejoin="round">{PATHS[name]}</svg>'
    )
    pixmap = QPixmap(48, 48)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    QSvgRenderer(QByteArray(svg.encode())).render(painter)
    painter.end()
    pixmap.setDevicePixelRatio(2)
    return QIcon(pixmap)
