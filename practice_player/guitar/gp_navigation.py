# SPDX-License-Identifier: GPL-3.0-only
"""Read explicit directions written as GP section markers or beat text."""

import re
from collections import defaultdict

_LABELS = {
    "segno": "Segno", "𝄋": "Segno",
    "coda": "Coda", "𝄌": "Coda",
    "to coda": "Da Coda", "tocoda": "Da Coda", "to 𝄌": "Da Coda", "da coda": "Da Coda",
    "fine": "Fine",
}
_JUMP = re.compile(
    r"(?:(?P<capo>da capo|d(?:\. ?)?c\.?)|dal? segno|d(?:\. ?)?s\.?)"
    r"(?: ?al ?(?P<ending>fine|coda|𝄌))?"
)


def _direction(text):
    if not text or len(text) > 64:
        return None
    label = " ".join(text.lower().split())
    if label in _LABELS:
        return _LABELS[label]
    match = _JUMP.fullmatch(label)
    if not match or label in {"dc", "ds"}:
        return None
    stem = "Da Capo" if match["capo"] else "Da Segno"
    if not match["ending"]:
        return stem
    return stem + (" al Fine" if match["ending"] == "fine" else " al Coda")


def _labels(song):
    for index, header in enumerate(song.measureHeaders):
        if header.marker:
            yield index, header.marker.title
    # 한 파트에만 적힌 지시도 합주 전체에 같은 순서로 적용한다.
    for track in song.tracks:
        for index, measure in enumerate(track.measures):
            for voice in measure.voices:
                for beat in voice.beats:
                    if beat.text:
                        yield index, beat.text


def text_navigation(song):
    """Supplement missing GP direction slots, without treating section names as jumps."""
    native = {
        sign.name
        for header in song.measureHeaders
        for sign in (header.direction, header.fromDirection)
        if sign
    }
    labels = defaultdict(set)
    for index, text in _labels(song):
        if name := _direction(text):
            labels[name].add(index)
    anchors = set(_LABELS.values())
    commands = native - anchors or labels.keys() - anchors
    required = set(commands)
    for command in commands:
        if command.startswith("Da Segno"):
            required.add("Segno")
        if command.endswith(" al Coda") or (
            command in {"Da Capo", "Da Segno"} and ("Da Coda" in native or "Da Coda" in labels)
        ):
            required.update({"Da Coda", "Coda"})
        elif command.endswith(" al Fine") or command in {"Da Capo", "Da Segno"}:
            required.add("Fine")
    additions = defaultdict(list)
    for name in sorted(required - native):
        for index in labels[name]:
            additions[index].append(name)
    return dict(additions)
