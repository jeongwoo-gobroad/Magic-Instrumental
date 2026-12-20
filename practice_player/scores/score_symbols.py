# SPDX-License-Identifier: GPL-3.0-only
"""Read PDF navigation signs for printed-bar timing and notation supplements."""

import ctypes
import re
from xml.etree.ElementTree import SubElement

from defusedxml import ElementTree as ET

PDF_SYMBOL_VERSION = 3
# D와 C가 나란히 적힌 기타 코드까지 D.C.로 읽지 않도록 구분한다.
COMMAND = re.compile(
    r"\b(?:(?P<capo>Da\s*Capo|D(?:\s*\.\s*)?C)|Dal?\s*Segno|D(?:\s*\.\s*)?S)\b"
    r"(?:\s*\.)?(?:\s*al\s*(?P<ending>Coda\b|Fine\b|\U0001d10c))?",
    re.I,
)
MARKS = re.compile(
    r"\bTo\s*(?:Coda\b|\U0001d10c)|\bSegno\b|\bCoda\b|\bFine\b|[\U0001d10b\U0001d10c]",
    re.I,
)


def command_name(text):
    """Return the corresponding music21 command name for a complete label."""
    match = COMMAND.fullmatch(text.strip())
    if not match:
        return None
    stem = "DaCapo" if match["capo"] else "DalSegno"
    if not match["ending"]:
        return stem
    return stem + ("AlFine" if match["ending"].lower() == "fine" else "AlCoda")


def _navigation_character(text, index, code):
    import pypdfium2.raw as raw

    character = chr(code)
    if code not in {0x25, 0xF025, 0xDE, 0xF0DE}:
        return character
    flags = ctypes.c_int()
    size = raw.FPDFText_GetFontInfo(text, index, None, 0, ctypes.byref(flags))
    if not 1 < size <= 256:
        return character
    name = ctypes.create_string_buffer(size)
    if raw.FPDFText_GetFontInfo(text, index, name, size, ctypes.byref(flags)) != size:
        return character
    family = re.sub(r"^[A-Z]{6}\+", "", name.value.decode("utf-8", errors="replace"))
    if family != "Maestro":
        return character
    # Maestro's published legacy map uses % for Segno and 0xDE for Coda.
    # Ordinary text fonts and other music-font encodings must stay unchanged.
    return "\U0001d10b" if code & 0xFF == 0x25 else "\U0001d10c"


def word_marks(text):
    covered = []
    found = []
    for match in COMMAND.finditer(text):
        kind = "dacapo" if match["capo"] else "dalsegno"
        found.append((kind, match.start(), match.end()))
        covered.append((match.start(), match.end()))
    for match in MARKS.finditer(text):
        if any(a <= match.start() < b for a, b in covered):
            continue
        label = match[0].lower()
        kind = (
            "tocoda"
            if label.startswith("to")
            else "segno"
            if label in ("segno", "\U0001d10b")
            else "coda"
            if label in ("coda", "\U0001d10c")
            else "fine"
        )
        found.append((kind, match.start(), match.end()))
    return sorted(found, key=lambda x: x[1])


def text_marks(pdf, *, include_numbers=False):
    import pypdfium2
    import pypdfium2.raw as raw

    found = []
    with pypdfium2.PdfDocument(str(pdf)) as document:
        for page_number in range(len(document)):
            page = document[page_number]
            bitmap = page.render(scale=min(1, 2000 / max(page.get_size())))
            text = page.get_textpage()
            try:
                count = text.count_chars()
                if count > 100000:
                    raise ValueError("PDF 텍스트가 너무 많습니다.")
                converter = bitmap.get_posconv(page)
                chars = []
                for i in range(count):
                    code = raw.FPDFText_GetUnicode(text, i)
                    if not code or code > 0x10FFFF or chr(code).isspace():
                        continue
                    left, bottom, right, top = text.get_charbox(i)
                    a, b = converter.to_bitmap(left, top), converter.to_bitmap(right, bottom)
                    x0, x1 = sorted((a[0], b[0]))
                    y0, y1 = sorted((a[1], b[1]))
                    if x1 > x0 and y1 > y0:
                        origin_x, origin_y = ctypes.c_double(), ctypes.c_double()
                        baseline = (y0 + y1) / 2
                        if raw.FPDFText_GetCharOrigin(
                            text, i, ctypes.byref(origin_x), ctypes.byref(origin_y)
                        ):
                            baseline = converter.to_bitmap(origin_x.value, origin_y.value)[1]
                        chars.append((_navigation_character(text, i, code), x0, x1,
                                      (y0 + y1) / 2, y1 - y0, baseline))
                lines = []
                for char in sorted(chars, key=lambda c: (c[5], c[1])):
                    # D.S. punctuation shares a text origin, not the letters' ink centers.
                    if not lines or abs(char[5] - lines[-1][0][5]) > max(2, char[4] * 0.2):
                        lines.append([])
                    lines[-1].append(char)
                for line in lines:
                    runs = [[]]
                    for char in sorted(line, key=lambda c: c[1]):
                        if runs[-1] and char[1] - runs[-1][-1][2] > max(8, char[4] * 2):
                            runs.append([])
                        runs[-1].append(char)
                    for run in runs:
                        value, coordinates = "", []
                        for char in run:
                            if coordinates and char[1] - coordinates[-1][2] > char[4] * 0.3:
                                value += " "
                                coordinates.append(coordinates[-1])
                            value += char[0]
                            coordinates.append(char)
                        marks = word_marks(value)
                        if include_numbers:
                            marks.extend(("measure-number", m.start(), m.end())
                                         for m in re.finditer(r"\b\d(?:\s*\d){0,3}\b", value))
                        for kind, start, end in marks:
                            selected = coordinates[start:end]
                            found.append(
                                {
                                    "page": page_number,
                                    "kind": kind,
                                    "text": value[start:end],
                                    "x": selected[0][1] / bitmap.width,
                                    "y": sum(c[3] for c in selected)
                                    / len(selected)
                                    / bitmap.height,
                                }
                            )
            finally:
                text.close()
                bitmap.close()
                page.close()
    return found


def printed_measure_numbers(pdf, bars):
    """Only isolated numbers just above the staff at a verified left barline."""
    candidates = {}
    for mark in text_marks(pdf, include_numbers=True):
        if mark["kind"] != "measure-number":
            continue
        matches = []
        for index, box in bars.items():
            if box["page"] != mark["page"] or "staff_top" not in box:
                continue
            distance = (box["staff_top"] - mark["y"]) / box["staff_spacing"]
            dx = (mark["x"] - box["left"]) / box["staff_spacing_x"]
            if 0.25 <= distance <= 3.5 and -0.7 <= dx <= 1.5:
                matches.append(index)
        if len(matches) == 1:
            candidates.setdefault(matches[0], set()).add("".join(mark["text"].split()))
    return {i: next(iter(values)) for i, values in candidates.items() if len(values) == 1}


def locate_mark(mark, bars):
    systems = {}
    for index, bar in bars.items():
        if bar["page"] == mark["page"]:
            systems.setdefault(bar["system"], []).append((index, bar))
    candidates = []
    for row in systems.values():
        top = min(b["top"] for _, b in row)
        bottom = max(b["bottom"] for _, b in row)
        distance = max(top - mark["y"], mark["y"] - bottom, 0)
        candidates.append((distance, row))
    candidates.sort(key=lambda x: x[0])
    if not candidates or candidates[0][0] > 0.04:
        return None
    if len(candidates) > 1 and abs(candidates[0][0] - candidates[1][0]) < 0.005:
        return None
    row = candidates[0][1]
    x = mark["x"]
    if x < row[0][1]["left"] - 0.04 or x > row[-1][1]["right"] + 0.04:
        return None
    # Commands at a right barline belong to the preceding bar; destination signs
    # at a left barline belong to the following one.
    if mark["kind"] in {"dacapo", "dalsegno", "fine", "tocoda"}:
        return next((i for i, b in row if x <= b["right"] + 0.004), row[-1][0])
    return next((i for i, b in row if x < b["right"] - 0.004), row[-1][0])


def _navigation_labels(pdf, bars):
    labels = text_marks(pdf)
    if not any(mark["text"] == "\U0001d10c" for mark in labels):
        return labels
    jumps = {locate_mark(mark, bars) for mark in labels
             if command_name(mark["text"]) in {"DaCapoAlCoda", "DalSegnoAlCoda"}}
    if len(jumps) != 1 or None in jumps:
        return labels
    jump = jumps.pop()
    # 'To' 없이 같은 코다 그림을 두 번 쓰면 앞쪽은 마디 끝의 이동 지시다.
    destinations = (locate_mark(mark, bars) for mark in labels if mark["kind"] == "coda")
    if any(index is not None and index > jump for index in destinations):
        for mark in labels:
            if mark["text"] == "\U0001d10c":
                source = locate_mark({**mark, "kind": "tocoda"}, bars)
                if source is not None and source < jump:
                    mark["kind"] = "tocoda"
    return labels


def _pdf_directions(labels, bars):
    """Assign a single coherent set of jump instructions across all staves."""
    commands = set()
    signs = []
    for mark in labels:
        index = locate_mark(mark, bars)
        if index is None:
            raise ValueError("기호가 어느 마디에 속하는지 분명하지 않습니다.")
        if mark["kind"] in {"dacapo", "dalsegno"}:
            commands.add((index, command_name(mark["text"])))
        else:
            signs.append((index, mark))
    if len(commands) != 1:
        raise ValueError("D.C./D.S. 지시 하나와 그에 맞는 기호가 필요합니다.")
    (jump, command), = commands
    positions = {}
    names = {"segno": "Segno", "fine": "Fine", "tocoda": "ToCoda", "coda": "Coda"}
    for index, mark in signs:
        name = names[mark["kind"]]
        if name in positions and positions[name] != index:
            raise ValueError(f"{name} 기호가 서로 다른 마디에 있습니다.")
        positions[name] = index
    if command.startswith("DaCapo") and "Segno" in positions:
        raise ValueError("D.C.와 세뇨가 함께 있습니다.")
    if "ToCoda" in positions or "Coda" in positions:
        if ("Coda" not in positions or "ToCoda" not in positions
                or positions["ToCoda"] >= positions["Coda"] or command.endswith("AlFine")):
            raise ValueError("To Coda와 Coda가 한 쌍으로 맞지 않습니다.")
        if "Fine" in positions and positions["Fine"] != len(bars) - 1:
            raise ValueError("코다와 Fine의 종료 위치를 확인하세요.")
        if not command.endswith("AlCoda"):
            command += "AlCoda"
    elif "Fine" in positions and command in {"DaCapo", "DalSegno"}:
        command += "AlFine"
    positions[command] = jump
    return positions


def pdf_navigation(pdf, bars):
    """Return zero-based visits, marks by printed bar and a possible review warning."""
    from .score_navigation import expand_navigation

    printed = list(range(len(bars)))
    marks = {}
    for index, box in bars.items():
        if box.get("repeat_start"):
            marks.setdefault(index, []).append("repeat-start")
        if box.get("repeat_end"):
            marks.setdefault(index, []).append("repeat-end")
    labels = _navigation_labels(pdf, bars)
    if not labels and not marks:
        return printed, {}, None

    from music21 import bar, repeat, stream

    try:
        if labels:
            for name, index in _pdf_directions(labels, bars).items():
                marks.setdefault(index, []).append(name)
        # 음표를 만들지 않고, 악보 원본과 같은 순서 해석기에 기호만 넘긴다.
        measures = [stream.Measure() for _ in printed]
        for index, names in marks.items():
            measure = measures[index]
            for name in names:
                if name == "repeat-start":
                    measure.leftBarline = bar.Repeat(direction="start")
                elif name == "repeat-end":
                    measure.rightBarline = bar.Repeat(direction="end")
                else:
                    expression = repeat.Coda if name == "ToCoda" else getattr(repeat, name)
                    measure.insert(0, expression())
        return expand_navigation(measures), marks, None
    except ValueError as error:
        return printed, {}, (
            f"보정 필요: {error} 일단 인쇄 순서로 진행합니다. "
            "사전 분석의 연주 순서를 직접 입력하세요."
        )


def supplement_xml(pdf, xml, bars):
    from .score_analysis import read_musicxml

    root = ET.fromstring(read_musicxml(xml))
    for node in root.iter():
        node.tag = node.tag.split("}")[-1]
    measures = root.find("part").findall("measure")
    additions, warnings = [], []
    candidates = _navigation_labels(pdf, bars)
    for index, box in bars.items():
        for flag, kind in (("repeat_start", "forward"), ("repeat_end", "backward")):
            if box.get(flag):
                candidates.append({"index": index, "kind": kind})
    for mark in candidates:
        index = mark.get("index") if "index" in mark else locate_mark(mark, bars)
        kind = mark["kind"]
        if index is None:
            warnings.append(f"PDF의 {kind} 기호 위치가 모호해 자동 보충하지 않았습니다.")
            continue
        measure = measures[index]
        if kind in {"forward", "backward"}:
            if any(x.get("direction") == kind for x in measure.findall("barline/repeat")):
                continue
            side = "left" if kind == "forward" else "right"
            line = next((x for x in measure.findall("barline") if x.get("location") == side), None)
            if line is None:
                line = SubElement(measure, "barline", location=side)
            SubElement(line, "repeat", direction=kind)
        else:
            existing = {key for sound in measure.iter("sound") for key in sound.attrib}
            existing.update(node.tag for node in measure.iter() if node.tag in {"segno", "coda"})
            for words in measure.iter("words"):
                existing.update(k for k, _, _ in word_marks(words.text or ""))
            if kind in existing:
                continue
            if kind in {"dacapo", "dalsegno"} and existing & {"dacapo", "dalsegno"}:
                raise ValueError("PDF와 MusicXML의 D.C./D.S.가 충돌합니다. 연주 순서를 확인하세요.")
            direction = SubElement(measure, "direction", placement="above")
            dtype = SubElement(direction, "direction-type")
            words = SubElement(dtype, "words")
            command = command_name(mark.get("text", ""))
            if command and "Al" in command:
                stem = "D.C." if kind == "dacapo" else "D.S."
                words.text = stem + " al " + command.split("Al")[1]
            value = "yes" if kind in {"dacapo", "fine"} else "pdf-navigation"
            SubElement(direction, "sound", {kind: value})
        additions.append(
            {
                "measure": index + 1,
                "kind": kind,
                "source": "pdf-repeat-dots" if "index" in mark else "pdf-text",
            }
        )
    if additions:
        warnings.append(
            f"PDF에서 누락된 이동/반복 기호 {len(additions)}개를 보충했습니다. 확인하세요."
        )
    return ET.tostring(root, encoding="utf-8"), additions, warnings
