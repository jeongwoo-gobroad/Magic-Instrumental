# SPDX-License-Identifier: GPL-3.0-only
"""Read GP3/4/5 notation without OMR, for pairing with the same printed score."""

import math
from fractions import Fraction
from xml.etree.ElementTree import Element, SubElement, tostring

from .gp_encoding import GP_EXTENSIONS as GP_EXTENSIONS
from .gp_encoding import read_source
from .gp_text import write_harmony, write_lyrics, xml_text

GP_VERSION = 4


def conversion_version(loaded):
    # 출력이 같은 악보는 기존 화면과 그 화면에 연결된 보정본을 그대로 쓴다.
    return GP_VERSION if loaded.extra_directions else 3


def node(parent, tag, value=None, **attributes):
    result = SubElement(parent, tag, attributes)
    if value is not None:
        result.text = str(value)
    return result


def barline(measure, side):
    existing = measure.find(f"barline[@location='{side}']")
    return existing if existing is not None else node(measure, "barline", location=side)


def navigation(measure, header, extra):
    signs = {
        "Segno": ("segno", "gp-segno", ""),
        "Coda": ("coda", "gp-coda", ""),
        "Fine": ("fine", "yes", "Fine"),
        "Da Coda": ("tocoda", "gp-coda", ""),
        "Da Capo": ("dacapo", "yes", "D.C."),
        "Da Capo al Fine": ("dacapo", "yes", "D.C. al Fine"),
        "Da Capo al Coda": ("dacapo", "yes", "D.C. al Coda"),
        "Da Segno": ("dalsegno", "gp-segno", "D.S."),
        "Da Segno al Fine": ("dalsegno", "gp-segno", "D.S. al Fine"),
        "Da Segno al Coda": ("dalsegno", "gp-segno", "D.S. al Coda"),
    }
    native = [sign.name for sign in (header.direction, header.fromDirection) if sign]
    for name in [*native, *extra]:
        if name not in signs:
            raise ValueError(f"지원하지 않는 Guitar Pro 이동 기호입니다: {name}")
        key, value, words = signs[name]
        if name in extra and not words:
            words = "To Coda" if name == "Da Coda" else name
        direction = node(measure, "direction")
        node(node(direction, "direction-type"), "words", words)
        node(direction, "sound", **{key: value})


def load_song(path, encoding="auto"):
    return read_source(path, encoding).song


def list_tracks(path, encoding="auto", *, loaded=None):
    song = (loaded or read_source(path, encoding)).song
    return [
        {
            "number": i + 1,
            "name": xml_text(t.name) or f"파트 {i + 1}",
            "percussion": t.isPercussionTrack,
            "program": t.channel.instrument,
            "measures": len(t.measures),
            "bpm": song.tempo,
        }
        for i, t in enumerate(song.tracks)
    ]


def note_shape(target, duration):
    names = {
        1: "whole",
        2: "half",
        4: "quarter",
        8: "eighth",
        16: "16th",
        32: "32nd",
        64: "64th",
        128: "128th",
    }
    if duration.value not in names:
        raise ValueError("지원하지 않는 GP 음표 길이입니다.")
    node(target, "type", names[duration.value])
    if duration.isDotted:
        node(target, "dot")
    if duration.tuplet.enters != duration.tuplet.times:
        modification = node(target, "time-modification")
        node(modification, "actual-notes", duration.tuplet.enters)
        node(modification, "normal-notes", duration.tuplet.times)


def read_gp(path, track_number=1, encoding="auto", *, loaded=None, engraving=None):
    loaded = loaded or read_source(path, encoding)
    song = loaded.song
    if not 1 <= track_number <= len(song.tracks):
        raise ValueError(f"GP 트랙 번호를 1~{len(song.tracks)}에서 선택하세요.")
    track = song.tracks[track_number - 1]
    if len(track.measures) != len(song.measureHeaders) or not 1 <= len(track.strings) <= 12:
        raise ValueError("Guitar Pro 마디 또는 현 구성이 올바르지 않습니다.")
    # Retain exact tuplet timing rather than rounding GP ticks to milliseconds.
    scale, count = 1, 0
    for measure in track.measures:
        for voice in measure.voices:
            for beat in voice.beats:
                count += max(1, len(beat.notes))
                scale = math.lcm(scale, Fraction(beat.duration.time).denominator)
    if count > 200000 or scale > 4096:
        raise ValueError("Guitar Pro 음표 수 또는 잇단음표가 너무 복잡합니다.")
    root = Element("score-partwise", version="4.0")
    node(node(root, "work"), "work-title", xml_text(song.title) or xml_text(path.stem))
    listed = node(node(root, "part-list"), "score-part", id="P1")
    node(listed, "part-name", xml_text(track.name) or "Guitar")
    part = node(root, "part", id="P1")
    previous_notes = {}
    attacks = []
    active_ending = None
    warnings = set()
    for index, source in enumerate(track.measures):
        header = source.header
        length = int(header.length * scale)
        if length <= 0 or length > 960 * scale * 64:
            raise ValueError("Guitar Pro 마디 길이가 범위를 벗어났습니다.")
        measure = node(part, "measure", number=str(index + 1), id=f"gp-bar-{index + 1}")
        attrs = node(measure, "attributes")
        node(attrs, "divisions", 960 * scale)
        meter = node(attrs, "time")
        node(meter, "beats", header.timeSignature.numerator)
        node(meter, "beat-type", header.timeSignature.denominator.value)
        if index == 0:
            clef = node(attrs, "clef")
            node(clef, "sign", "percussion" if track.isPercussionTrack else "G")
            node(clef, "line", 2)
            node(node(measure, "direction"), "sound", tempo=str(song.tempo))
        if engraving:
            engraving.measure(measure, source, index)
        if header.tripletFeel.name != "none":
            warnings.add("GP 셔플/스윙 미세 타이밍은 음원 정렬과 시간표에서 확인하세요.")
        navigation(measure, header, loaded.extra_directions.get(index, ()))
        if header.isRepeatOpen:
            node(barline(measure, "left"), "repeat", direction="forward")
        mask = header.repeatAlternative
        if mask < 0 or mask > 255:
            raise ValueError("Guitar Pro 반복 엔딩 번호를 확인하세요.")
        ending = ",".join(str(n + 1) for n in range(8) if mask & (1 << n))
        if ending and ending != active_ending:
            node(barline(measure, "left"), "ending", number=ending, type="start")
        active_ending = ending or None
        harmonies = set()
        voices = []
        for i, voice in enumerate(source.voices):
            if any(b.status.name != "empty" for b in voice.beats):
                voices.append((i, voice))
            else:
                # A diagram can be the only thing written on a silent voice.
                for beat in voice.beats:
                    if beat.effect.chord:
                        write_harmony(measure, beat.effect.chord, 0, harmonies)
        if not voices:
            rest = node(measure, "note")
            node(rest, "rest", measure="yes")
            node(rest, "duration", length)
        for sequence_index, (voice_index, voice) in enumerate(voices):
            if sequence_index:
                node(node(measure, "backup"), "duration", length)
            cursor = 0
            for beat in voice.beats:
                if beat.status.name == "empty":
                    if beat.effect.chord:
                        write_harmony(measure, beat.effect.chord, cursor, harmonies)
                    continue
                onset = int(Fraction(beat.start - header.start) * scale)
                duration = int(Fraction(beat.duration.time) * scale)
                if onset < cursor or duration <= 0 or onset + duration > length:
                    raise ValueError(f"GP {index + 1}마디의 음표 길이가 박자와 맞지 않습니다.")
                if onset > cursor:
                    node(node(measure, "forward"), "duration", onset - cursor)
                if beat.effect.chord:
                    write_harmony(measure, beat.effect.chord, onset, harmonies)
                pitched = [n for n in beat.notes if n.type.name in {"normal", "tie"}]
                if engraving:
                    engraving.beat(measure, beat, voice_index)
                    pitched = [n for n in beat.notes if n.type.name in {"normal", "tie", "dead"}]
                attack = next((n for n in pitched if n.type.name == "normal"), None)
                for chord_index, note in enumerate(pitched or [None]):
                    target = node(measure, "note")
                    # Even a chord with a tied top note advances the lyric just once.
                    if sequence_index == 0 and attack is not None and note is attack:
                        attacks.append((index + 1, target, beat.text))
                    if chord_index:
                        node(target, "chord")
                    if note is None:
                        node(target, "rest")
                    elif track.isPercussionTrack:
                        pitch = node(target, "unpitched")
                        step, octave = {
                            35: ("F", 4),
                            36: ("F", 4),
                            38: ("C", 5),
                            40: ("C", 5),
                            42: ("G", 5),
                            44: ("G", 5),
                            46: ("G", 5),
                            49: ("A", 5),
                            51: ("F", 5),
                        }.get(note.value, ("D", 5))
                        node(pitch, "display-step", step)
                        node(pitch, "display-octave", octave)
                    else:
                        midi = note.realValue + track.offset
                        if engraving:
                            midi = engraving.written_pitch(midi)
                        if not 0 <= midi <= 127:
                            raise ValueError("Guitar Pro 음높이가 MIDI 범위를 벗어났습니다.")
                        names = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
                        name = names[midi % 12]
                        pitch = node(target, "pitch")
                        node(pitch, "step", name[0])
                        if len(name) == 2:
                            node(pitch, "alter", 1)
                        node(pitch, "octave", midi // 12 - 1)
                        key = (voice_index, note.string)
                        if note.type.name == "tie":
                            if key not in previous_notes:
                                raise ValueError("Guitar Pro 붙임줄 앞 음표가 없습니다.")
                            node(previous_notes[key], "tie", type="start")
                            node(target, "tie", type="stop")
                        previous_notes[key] = target
                    node(target, "duration", duration)
                    node(target, "voice", voice_index + 1)
                    note_shape(target, beat.duration)
                    if note is not None and not track.isPercussionTrack:
                        technical = node(node(target, "notations"), "technical")
                        node(technical, "string", note.string)
                        node(technical, "fret", note.value)
                    if engraving and note is not None:
                        engraving.note(target, note, chord_index)
                cursor = onset + duration
            if cursor < length:
                rest = node(measure, "note")
                node(rest, "rest")
                node(rest, "duration", length - cursor)
                node(rest, "voice", voice_index + 1)
        next_mask = (
            song.measureHeaders[index + 1].repeatAlternative
            if index + 1 < len(track.measures)
            else 0
        )
        if ending and (next_mask != mask or header.repeatClose >= 0):
            node(barline(measure, "right"), "ending", number=ending, type="stop")
            active_ending = None
        if header.repeatClose >= 0:
            if not 1 <= header.repeatClose <= 7:
                raise ValueError("GP 반복 횟수는 총 2~8회까지 지원합니다.")
            node(
                barline(measure, "right"),
                "repeat",
                direction="backward",
                times=str(header.repeatClose + 1),
            )
    write_lyrics(song.lyrics, track_number, attacks, warnings)
    if loaded.extra_directions:
        warnings.add("GP 마커·음표 위 글자에서 이동 지시를 읽었습니다. 연주 순서를 확인하세요.")
    warnings.add("GP 음표·박자·반복을 직접 읽었습니다. 벤딩 등 연주 효과와 음원 일치를 확인하세요.")
    return tostring(root, encoding="utf-8", xml_declaration=True), {
        "method": "guitar-pro",
        "version": conversion_version(loaded),
        "encoding": loaded.encoding,
        "track": track_number,
        "track_name": xml_text(track.name),
        "measures": len(track.measures),
        "warnings": sorted(warnings),
        "percussion": track.isPercussionTrack,
        "bpm": song.tempo,
        "strings": [{"number": s.number, "midi": s.value} for s in track.strings],
    }
