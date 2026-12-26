# SPDX-License-Identifier: GPL-3.0-only
"""Worker-only GP engraving; PDF is generated from notes, never recognized again."""

import json
import os
import sys
import unicodedata
import uuid
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from xml.etree import ElementTree as XML

from defusedxml import ElementTree as SafeXML
from filelock import FileLock

from ..runtime.cache_locations import ensure_cache_directory
from ..scores.score import atomic_json
from ..separation.cache import hash_file
from .gp_encoding import read_source
from .gp_engraving import Engraving
from .guitar_pro import conversion_version, list_tracks, node, read_gp

RENDER_VERSION = 7
VEROVIO_VERSION = "6.4.1"
SVG = "{http://www.w3.org/2000/svg}"
_ACCIDENTALS = str.maketrans("\uea64\uea65\uea66", "♭♮♯")
_render_app = None


def render_application():
    """Create an invisible worker app with a real platform font database."""
    from PySide6.QtWidgets import QApplication

    global _render_app
    app = QApplication.instance()
    if app is None:
        if sys.platform == "win32":
            # Qt's Windows offscreen plugin can supply only box glyphs. Creating
            # a native QApplication does not show a window; no QWidget is made.
            os.environ["QT_QPA_PLATFORM"] = "windows"
        else:
            os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        _render_app = app = QApplication([])
    if sys.platform == "win32" and app.platformName() != "windows":
        raise ValueError("Windows 악보 글꼴을 사용할 수 없습니다. 앱을 다시 실행해 주세요.")
    return app


def _assign_staff(note, number):
    # MusicXML puts staff before notations and lyrics.
    position = next(
        (j for j, item in enumerate(note) if item.tag in {"notations", "lyric"}), len(note)
    )
    staff = XML.Element("staff")
    staff.text = str(number)
    note.insert(position, staff)


def display_xml(data, metadata):
    """Add duplicate guitar TAB for display without duplicating alignment notes."""
    root = SafeXML.fromstring(data)
    previous_time = None
    for i, measure in enumerate(root.findall("part/measure")):
        attrs = measure.find("attributes")
        # kind@text already has the full GP name. Verovio would add the
        # accidental and slash bass again, even when marked print-object="no".
        for root_note in measure.findall("harmony/root"):
            for alter in root_note.findall("root-alter"):
                root_note.remove(alter)
        for harmony in measure.findall("harmony"):
            for bass in harmony.findall("bass"):
                harmony.remove(bass)
        # Verovio measures unknown CJK glyphs at half width. Leave extra room
        # for long words in this copy only. Outlining strips the trailing spaces.
        for text in measure.findall("note/lyric/text"):
            wide = sum(unicodedata.east_asian_width(c) in {"F", "W"} for c in text.text or "")
            if wide > 2:
                text.text += "\u2003" * wide
        # Verovio needs a visual duration for partial padding rests. The original
        # conversion keeps exact duration ticks for alignment; enrich display only.
        for note in measure.findall("note"):
            if note.find("rest") is not None and note.find("type") is None:
                from fractions import Fraction

                duration = Fraction(
                    int(note.findtext("duration")), int(attrs.findtext("divisions"))
                )
                if note.find("rest").get("measure") == "yes":
                    continue
                names = {
                    4: "whole",
                    2: "half",
                    1: "quarter",
                    Fraction(1, 2): "eighth",
                    Fraction(1, 4): "16th",
                    Fraction(1, 8): "32nd",
                }
                shape = names.get(duration)
                node(note, "type", shape or "quarter")
                if shape is None:
                    modification = node(note, "time-modification")
                    node(modification, "actual-notes", duration.denominator)
                    node(modification, "normal-notes", duration.numerator)
        meter = attrs.find("time")
        signature = (meter.findtext("beats"), meter.findtext("beat-type"))
        length = int(attrs.findtext("divisions")) * int(signature[0]) * 4 // int(signature[1])
        if signature == previous_time:
            attrs.remove(meter)
        previous_time = signature
        if metadata["percussion"]:
            continue
        node(attrs, "staves", 2)
        if i == 0:
            attrs.find("clef").set("number", "1")
            clef = node(attrs, "clef", number="2")
            node(clef, "sign", "TAB")
            node(clef, "line", 5)
            details = node(attrs, "staff-details", number="2")
            node(details, "staff-lines", len(metadata["strings"]))
            names = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
            for string in metadata["strings"]:
                tuning = node(
                    details,
                    "staff-tuning",
                    line=str(len(metadata["strings"]) + 1 - string["number"]),
                )
                name = names[string["midi"] % 12]
                node(tuning, "tuning-step", name[0])
                if len(name) == 2:
                    node(tuning, "tuning-alter", 1)
                node(tuning, "tuning-octave", string["midi"] // 12 - 1)
        copies = [deepcopy(n) for n in measure if n.tag in {"note", "backup", "forward"}]
        for note in measure.findall("note"):
            _assign_staff(note, 1)
            for tie in note.findall("tie"):
                node(note.find("notations"), "tied", type=tie.get("type"))
        node(node(measure, "backup"), "duration", length)
        for child in copies:
            if child.tag == "note":
                if child.get("id"):
                    child.set("id", "tab-" + child.get("id"))
                for lyric in child.findall("lyric"):
                    child.remove(lyric)
                for e in list(child):
                    if e.tag in {"beam", "accidental", "notehead"}:
                        child.remove(e)
                _assign_staff(child, 2)
            measure.append(child)
    return XML.tostring(root, encoding="unicode")


def outline_svg_text(root):
    """Convert labels/digits to vector paths before Qt SVG/PDF font embedding.

    Verovio's musical glyphs already use paths. Windows PDF font substitution
    must not decide how fret numbers or measure labels appear in saved assets.
    """
    from PySide6.QtGui import QFont, QFontMetricsF, QPainterPath

    serial = 0

    def visit(element, inherited):
        nonlocal serial
        styles = dict(inherited)
        classes = set(element.get("class", "").split())
        if classes & {"mNum", "dir", "dynam"}:
            styles["font-style"] = "italic"
        if classes & {"ending", "fing", "reh", "tempo"}:
            styles["font-weight"] = "bold"
        if "harm" in classes:
            styles["harmony"] = True
        if "syl" in classes:
            styles["lyric"] = True
        if {"pgHead", "autogenerated"} <= classes:
            styles["page_header"] = True
        for name in ("font-style", "font-weight", "font-size"):
            if name in element.attrib:
                styles[name] = element.get(name)
        if element.tag != SVG + "text":
            for child in element:
                visit(child, styles)
            return
        spans = [e for e in element.iter() if e.tag in {SVG + "text", SVG + "tspan"}]
        value = "".join(e.text or "" for e in spans).strip()
        if styles.get("page_header"):
            # Verovio can garble its dashes. Use only the page number, never recode titles.
            number = element.find(f".//{SVG}tspan[@class='num']")
            if number is not None and number.findtext(SVG + "title") == "page":
                digits = "".join(e.text or "" for e in number.iter(SVG + "tspan")).strip()
                if digits.isdecimal():
                    value = f"–\u00a0{digits}\u00a0–"
        if styles.get("harmony"):
            # Verovio emits these accidentals as private Leipzig glyphs.
            value = value.translate(_ACCIDENTALS)
        sizes = [e.get("font-size") for e in spans if e.get("font-size") not in (None, "0px")]
        size = float((sizes[0] if sizes else "324px").removesuffix("px"))
        if not 0 < size <= 4096:
            raise ValueError("GP 악보 글자 크기가 표시 범위를 벗어났습니다.")
        font = QFont()
        font.setFamilies([
            "Times New Roman", "Times", "Liberation Serif", "DejaVu Serif",
            "Segoe UI Symbol", "Apple Symbols",
            "Yu Gothic", "Hiragino Sans", "Meiryo", "Noto Sans JP", "Malgun Gothic",
        ])
        font.setStyleHint(QFont.StyleHint.Serif)
        font.setPixelSize(round(size))
        font.setItalic(styles.get("font-style") == "italic")
        font.setBold(styles.get("font-weight") == "bold")

        def attribute(name, default):
            return next((e.get(name) for e in spans if name in e.attrib), default)

        x, y = float(attribute("x", "0")), float(attribute("y", "0"))
        if styles.get("lyric"):
            # Full-height kana need more room below low notes than Latin x-height.
            y += size * 0.25
        anchor = attribute("text-anchor", "start")
        advance = QFontMetricsF(font).horizontalAdvance(value)
        x -= advance * ({"middle": 0.5, "end": 1}.get(anchor, 0))
        outline = QPainterPath()
        outline.addText(x, y, font, value)
        commands, i = [], 0
        while i < outline.elementCount():
            point = outline.elementAt(i)
            if point.isMoveTo():
                commands.append(f"M{point.x:.4f},{point.y:.4f}")
            elif point.isLineTo():
                commands.append(f"L{point.x:.4f},{point.y:.4f}")
            else:
                second, end = outline.elementAt(i + 1), outline.elementAt(i + 2)
                commands.append(
                    f"C{point.x:.4f},{point.y:.4f} {second.x:.4f},{second.y:.4f} "
                    f"{end.x:.4f},{end.y:.4f}"
                )
                i += 2
            i += 1
        transform = element.get("transform")
        serial += 1
        identity = element.get("id", f"gp-text-{serial}")
        element.clear()
        element.tag = SVG + "g"
        element.set("class", "outlined-text")
        element.set("aria-label", value)
        if transform:
            element.set("transform", transform)
        if identity:
            element.set("id", identity)
        if commands:
            XML.SubElement(element, SVG + "path", {
                "d": " ".join(commands),
                # Inline style overrides Verovio's generic path stroke rule.
                "style": "fill:currentColor;stroke:none;stroke-width:0;fill-rule:nonzero",
            })

    visit(root, {})


def flatten_svg(svg, engraving=None):
    """Flatten Verovio's nested viewport and debug boxes for Qt SVG Tiny."""
    root = SafeXML.fromstring(svg)
    inner = root.find(SVG + "svg")
    if inner is None:
        raise ValueError("GP 악보 화면의 좌표를 읽지 못했습니다.")
    width, height = map(float, inner.get("viewBox").split()[2:])
    root.set("viewBox", inner.attrib.pop("viewBox"))
    inner.tag = SVG + "g"
    margin = inner.find(SVG + "g")
    if margin.get("transform") != "translate(500, 500)":
        raise ValueError("GP 렌더러의 페이지 여백이 변경되었습니다.")
    bars = {}
    for system_index, system in enumerate(root.iter(SVG + "g")):
        if system.get("class") != "system":
            continue
        if engraving:
            engraving.draw_tab(system)
        row = []
        for measure in system.iter(SVG + "g"):
            if measure.get("class") != "measure":
                continue
            identity = measure.get("id", "")
            if not identity.startswith("gp-bar-"):
                raise ValueError("GP 마디 식별자가 누락되었습니다.")
            rects = []
            for staff in measure.iter(SVG + "g"):
                if staff.get("class") == "staff bounding-box":
                    rect = staff.find(SVG + "rect")
                    if rect is not None:
                        rects.append({k: float(rect.get(k)) for k in ("x", "y", "width", "height")})
            if not rects:
                raise ValueError("GP 마디의 표시 영역이 비어 있습니다.")
            index = int(identity[7:]) - 1
            box = {
                "left": max(0, min(r["x"] for r in rects) + 500) / width,
                "right": min(width, max(r["x"] + r["width"] for r in rects) + 500) / width,
                "top": max(0, min(r["y"] for r in rects) + 200) / height,
                "bottom": min(height, max(r["y"] + r["height"] for r in rects) + 800) / height,
                "system": system_index,
            }
            bars[index] = box
            row.append(box)
        if row:
            left, right = min(b["left"] for b in row), max(b["right"] for b in row)
            for box in row:
                box.update(
                    fraction0=(box["left"] - left) / (right - left),
                    fraction1=(box["right"] - left) / (right - left),
                )
    for parent in root.iter():
        for child in list(parent):
            classes = child.get("class", "").split()
            if "bounding-box" in classes or "placeholder" in classes:
                parent.remove(child)
    outline_svg_text(root)
    XML.register_namespace("", SVG[1:-1])
    XML.register_namespace("xlink", "http://www.w3.org/1999/xlink")
    return XML.tostring(root), bars


def prepare_gp(source, paths, track=1, report=lambda *_: None, *, encoding="auto", loaded=None):
    """Return verified display assets and track names; no audio alignment yet."""
    paths.require_cache_locations()
    ensure_cache_directory(paths.score_cache)
    source = Path(source).resolve(strict=True)
    loaded = loaded or read_source(source, encoding)
    digest = loaded.digest
    settings = {
        "encoding": loaded.encoding,
        "source": digest,
        "track": track,
        "render": RENDER_VERSION,
        "gp": conversion_version(loaded),
        "verovio": VEROVIO_VERSION,
    }
    key = sha256(json.dumps(settings, sort_keys=True).encode()).hexdigest()[:20]
    folder = paths.score_cache / "gp-scores" / digest / key
    folder.mkdir(parents=True, exist_ok=True)
    with FileLock(str(folder / ".render.lock"), timeout=120):
        manifest = folder / "display.json"
        if manifest.is_file():
            try:
                info = json.loads(manifest.read_text(encoding="utf-8"))
                expected = {"score.pdf", "score.musicxml"} | {
                    f"page-{i + 1}.svg" for i in range(len(info["page_sizes"]))
                }
                valid = (info["signature"] == settings and set(info["files"]) == expected
                         and all((folder / name).is_file()
                                 and hash_file(folder / name) == info["files"][name]
                                 for name in expected))
            except (OSError, ValueError, TypeError, KeyError):
                valid = False
            if valid:
                return {
                    **info,
                    "pdf": str(folder / "score.pdf"),
                    "layout": str(manifest),
                    "source": str(source),
                    "cached": True,
                }
        report("GP 파트를 악보로 준비하고 있습니다…", None)
        data, metadata = read_gp(source, track, loaded=loaded)
        import verovio

        renderer = verovio.toolkit()
        renderer.setOptions(
            {
                "pageWidth": 2100,
                "pageHeight": 2970,
                "scale": 40,
                "svgViewBox": True,
                "svgBoundingBoxes": True,
                "xmlIdSeed": 1,
                "mnumInterval": 1,
                "lyricSize": 4.0,
                "lyricHeightFactor": 1.15,
                "lyricTopMinMargin": 4.5,
                "lyricWordSpace": 5.0,
                "harmDist": 6.0,
                "pageMarginLeft": 50,
                "pageMarginRight": 50,
                "pageMarginTop": 50,
                "pageMarginBottom": 50,
            }
        )
        # 정렬에는 실음과 기존 XML을 쓰고 주법과 기보 음역은 화면에만 반영한다.
        engraving = Engraving(loaded.song, track)
        visible, _ = read_gp(source, track, loaded=loaded, engraving=engraving)
        if not renderer.loadData(display_xml(visible, metadata)):
            raise ValueError("GP 악보를 그리지 못했습니다. 다른 파트를 선택해 보세요.")
        count = renderer.getPageCount()
        if not 1 <= count <= 200:
            raise ValueError("GP 악보는 최대 200페이지까지 표시할 수 있습니다.")
        from PySide6.QtCore import QMarginsF, QRectF
        from PySide6.QtGui import QPageLayout, QPageSize, QPainter, QPdfWriter
        from PySide6.QtSvg import QSvgRenderer

        app = render_application()
        temporary = folder / f".{uuid.uuid4().hex}.pdf"
        writer = QPdfWriter(str(temporary))
        writer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
        writer.setPageMargins(QMarginsF(0, 0, 0, 0), QPageLayout.Unit.Millimeter)
        writer.setResolution(144)
        writer.setCreator("Magic-Instrumental")
        writer.setTitle(metadata["track_name"])
        painter = QPainter(writer)
        bars, sizes = {}, []
        try:
            for number in range(1, count + 1):
                report(f"{metadata['track_name']} · {number}/{count}페이지 준비", number / count)
                svg, page_bars = flatten_svg(renderer.renderToSVG(number), engraving)
                if number > 1:
                    writer.newPage()
                graphic = QSvgRenderer(svg)
                if not graphic.isValid():
                    raise ValueError("GP 악보 화면이 올바르지 않습니다.")
                graphic.render(painter, QRectF(0, 0, writer.width(), writer.height()))
                (folder / f"page-{number}.svg").write_bytes(svg)
                for i, box in page_bars.items():
                    if i in bars:
                        raise ValueError("GP 마디가 중복 배치되었습니다.")
                    bars[i] = {**box, "page": number - 1}
                sizes.append([595.0, 842.0])
            if set(bars) != set(range(metadata["measures"])):
                raise ValueError("GP 원본 마디와 화면의 마디가 일치하지 않습니다.")
        finally:
            painter.end()
            del writer
            app.processEvents()
        temporary.replace(folder / "score.pdf")
        for i, box in bars.items():
            later = next(
                (
                    b
                    for n, b in sorted(bars.items())
                    if n > i and b["page"] == box["page"] and b["system"] != box["system"]
                ),
                box,
            )
            box["next_top"] = later["top"]
        (folder / "score.musicxml").write_bytes(data)
        if hash_file(source) != digest:
            raise ValueError("준비 중 GP 원본이 바뀌었습니다. 다시 열어 주세요.")
        names = ["score.pdf", "score.musicxml", *(f"page-{i + 1}.svg" for i in range(count))]
        files = {name: hash_file(folder / name) for name in names}
        info = {
            "signature": settings,
            "metadata": metadata,
            "tracks": list_tracks(source, loaded=loaded),
            "bars": bars,
            "page_sizes": sizes,
            "files": files,
        }
        atomic_json(manifest, info)
        return {
            **info,
            "pdf": str(folder / "score.pdf"),
            "layout": str(manifest),
            "source": str(source),
            "cached": False,
        }


def native_layout(info):
    """Verify generated geometry before analysis/export; never called during playback."""
    manifest = Path(info["layout"])
    saved = json.loads(manifest.read_text(encoding="utf-8"))
    if (
        saved["signature"] != info["signature"]
        or hash_file(Path(info["pdf"])) != saved["files"]["score.pdf"]
    ):
        raise ValueError("GP 표시 파일이 변경되었습니다. 악보를 다시 열어 주세요.")
    bars = {int(k): v for k, v in saved["bars"].items()}
    return (
        saved["page_sizes"],
        bars,
        {"method": "guitar-pro-native", "measure_count": len(bars), "warnings": []},
    )


def verify_runtime():
    import guitarpro
    import verovio

    assert callable(guitarpro.parse)
    renderer = verovio.toolkit()
    score = (
        '<score-partwise version="4.0"><part-list><score-part id="P1">'
        '<part-name>Guitar</part-name></score-part></part-list><part id="P1">'
        '<measure number="1"><attributes><divisions>1</divisions>'
        "<time><beats>4</beats><beat-type>4</beat-type></time>"
        "<clef><sign>G</sign><line>2</line></clef></attributes>"
        '<note><rest measure="yes"/><duration>4</duration></note>'
        "</measure></part></score-partwise>"
    )
    if not renderer.loadData(score) or renderer.getPageCount() != 1:
        raise RuntimeError("GP 악보 표시 도구 검증에 실패했습니다.")
    if "<svg" not in renderer.renderToSVG(1):
        raise RuntimeError("GP 악보 화면을 만들지 못했습니다.")
    print("GP 악보 도구 준비 완료")
