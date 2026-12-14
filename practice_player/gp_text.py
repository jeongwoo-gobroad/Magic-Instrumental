# SPDX-License-Identifier: GPL-3.0-only
"""Keep authored GP labels and attach lyrics to attacks in the printed score."""

import re
from xml.etree.ElementTree import SubElement

_INVALID_XML = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")
_JAPANESE = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uff66-\uff9f]")
_PITCH = r"[A-Ga-g][#b♯♭]?"
_CHORD = re.compile(rf"({_PITCH})(.*?)(?:/({_PITCH}))?$")
_KINDS = {
    "": "major", "M": "major", "maj": "major", "m": "minor", "min": "minor",
    "5": "power", "6": "major-sixth", "m6": "minor-sixth", "7": "dominant",
    "M7": "major-seventh", "maj7": "major-seventh", "m7": "minor-seventh",
    "dim": "diminished", "dim7": "diminished-seventh", "aug": "augmented",
    "m7b5": "half-diminished", "sus2": "suspended-second", "sus4": "suspended-fourth",
    "9": "dominant-ninth", "maj9": "major-ninth", "m9": "minor-ninth",
}


def xml_text(value):
    return _INVALID_XML.sub("", value or "").strip()


def _pitch(harmony, role, name):
    # The complete GP spelling is already printed by kind, including slash bass.
    pitch = SubElement(harmony, role)
    if role == "bass":
        SubElement(pitch, "bass-separator")
    SubElement(pitch, f"{role}-step", text="").text = name[0].upper()
    if len(name) > 1:
        alter = SubElement(pitch, f"{role}-alter", {"print-object": "no"})
        alter.text = "1" if name[1] in "#♯" else "-1"


def write_harmony(measure, chord, onset, seen):
    name = xml_text(chord.name)
    if not name or (onset, name) in seen:
        return
    seen.add((onset, name))
    match = _CHORD.fullmatch(name)
    if match:
        root, suffix, bass = match.groups()
        kind = _KINDS.get(suffix, "other")
    elif name.upper().replace(".", "") == "NC":
        root, kind, bass = "C", "none", None
    elif re.fullmatch(_PITCH, str(chord.root)):
        root, kind, bass = str(chord.root), "other", None
    else:
        # An old GP3 diagram may have a free label and no pitch information.
        direction = SubElement(measure, "direction", placement="above")
        SubElement(SubElement(direction, "direction-type"), "words").text = name
        return
    harmony = SubElement(measure, "harmony", placement="above")
    _pitch(harmony, "root", root)
    SubElement(harmony, "kind", text=name).text = kind
    if bass:
        _pitch(harmony, "bass", bass)


def _syllables(value, warnings):
    text = _INVALID_XML.sub("", value)
    text = re.sub(r"[\r\n]+", " ", text)
    text = re.sub(r"\[[^\[\]]*\]\s?", "", text).rstrip()
    if len(text) > 1 and _JAPANESE.search(text) and not re.search(r"[\s+-]", text):
        # Without authored boundaries, keep small kana and accents on the same note.
        warnings.add("띄어쓰기 없는 일본어 가사는 글자 단위로 나눴습니다. 음표 위치를 확인하세요.")
        units = (
            r"[「『（]*(?:[a-zA-Z0-9]+|.)"
            r"[ぁぃぅぇぉゃゅょゎァィゥェォャュョヮｧ-ｮ\u3099\u309aﾞﾟ。、！？）」』]*"
        )
        for unit in re.finditer(units, text):
            yield unit.group(), "single"
        return
    start = 0
    for separator in re.finditer(r"[\s-]|$", text):
        if start == len(text):
            break
        before = start > 0 and text[start - 1] == "-"
        after = separator.group() == "-"
        if before:
            syllabic = "middle" if after else "end"
        else:
            syllabic = "begin" if after else "single"
        yield text[start:separator.start()].replace("+", " "), syllabic
        start = separator.end()


def _lyric(note, number, text, syllabic="single"):
    lyric = SubElement(note, "lyric", number=str(number))
    SubElement(lyric, "syllabic").text = syllabic
    SubElement(lyric, "text").text = text


def write_lyrics(lyrics, track_number, attacks, warnings):
    lines = lyrics.lines if lyrics.trackChoice == track_number else []
    if not any(line.lyrics.strip() for line in lines):
        # GP3 has only per-beat text. Keep Japanese fragments at their own beat.
        for _, target, label in attacks:
            if label and _JAPANESE.search(label):
                _lyric(target, 1, xml_text(label))
                warnings.add("음표에 적힌 일본어 문구를 가사로 표시했습니다.")
        return
    for number, line in enumerate(lines, 1):
        if not line.lyrics.strip():
            continue
        notes = (target for bar, target, _ in attacks if bar >= line.startingMeasure)
        for text, syllabic in _syllables(line.lyrics, warnings):
            target = next(notes, None)
            if target is None:
                warnings.add(f"GP 가사 {number}행을 모두 표시할 음표가 부족합니다.")
                break
            # A whole pasted paragraph on one beat can exhaust the glyph outliner.
            if len(text) > 255:
                warnings.add(f"GP 가사 {number}행에서 한 음표에 255자를 넘긴 문구를 생략했습니다.")
            elif text.strip():
                _lyric(target, number, text, syllabic)
