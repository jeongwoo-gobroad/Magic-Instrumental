# SPDX-License-Identifier: GPL-3.0-only
"""Display-only Guitar Pro marks for the standard staff and its paired TAB."""

from dataclasses import dataclass
from fractions import Fraction
from xml.etree.ElementTree import SubElement

from .gp_text import _JAPANESE, xml_text
from .guitar_pro import node, note_shape

SVG = "{http://www.w3.org/2000/svg}"
_SLIDES = {"shiftSlideTo", "legatoSlideTo"}
_HARMONIC = {1: "N.H.", 2: "A.H.", 3: "T.H.", 4: "P.H.", 5: "S.H."}


def _label(measure, text, kind="words"):
    direction = node(measure, "direction", placement="above")
    node(node(direction, "direction-type"), kind, text)


def _before_notations(target, tag, text, **attributes):
    element = node(target, tag, text, **attributes)
    marks = target.find("notations")
    if marks is not None:
        target.remove(element)
        target.insert(list(target).index(marks), element)
    return element


def _techniques(beat):
    fx = beat.effect
    if fx.pickStroke.name != "none":
        yield "↑" if fx.pickStroke.name == "up" else "↓"
    if fx.stroke.direction.name != "none":
        yield "Strum ↑" if fx.stroke.direction.name == "up" else "Strum ↓"
    if fx.isSlapEffect:
        yield {"tapping": "T", "slapping": "S", "popping": "P"}[fx.slapEffect.name]
    if fx.fadeIn:
        yield "Fade in"
    if fx.hasRasgueado:
        yield "Rasgueado"
    if fx.tremoloBar:
        yield "Trem. bar"
    if fx.vibrato or beat.hasVibrato:
        yield "Vib."
    if beat.octave.value:
        yield ("", "8va", "15ma", "8vb", "15mb")[beat.octave.value]
    for note in beat.notes:
        effect = note.effect
        if effect.palmMute:
            yield "P.M."
        if effect.letRing:
            yield "let ring"
        if effect.harmonic:
            yield _HARMONIC.get(effect.harmonic.type, "Harm.")
        if effect.trill:
            yield f"tr ({effect.trill.fret})"
        if effect.tremoloPicking:
            yield f"Trem. 1/{effect.tremoloPicking.duration.value}"
        if effect.isFingering:
            left, right = effect.leftHandFinger.value, effect.rightHandFinger.value
            if 0 <= left <= 4:
                yield "T1234"[left]
            if 0 <= right <= 4:
                yield "pimac"[right]


@dataclass
class _Fret:
    note: object
    previous: str = ""
    following: str = ""


class Engraving:
    def __init__(self, song, number):
        self.song = song
        self.track = song.tracks[number - 1]
        self.has_lyrics = song.lyrics.trackChoice == number and any(
            line.lyrics.strip() for line in song.lyrics.lines
        )
        self.frets = {}
        self.last = {}
        self.velocity = {}
        self.key = None
        self.beams = {}
        self.graces = {}

    def measure(self, measure, source, index):
        self.beams.clear()
        self.accidentals = {}
        header = source.header
        if not index:
            if not self.song.hideTempo:
                _label(measure, f"{self.song.tempo} BPM")
            if self.track.offset:
                _label(measure, f"Capo {self.track.offset}")
            if not self.track.isPercussionTrack and 32 <= self.track.channel.instrument <= 39:
                measure.find("attributes/clef/sign").text = "F"
                measure.find("attributes/clef/line").text = "4"
        if header.marker and (title := xml_text(header.marker.title)):
            _label(measure, title[:255], "rehearsal")
        if not self.track.isPercussionTrack and self.key != header.keySignature:
            self.key = header.keySignature
            attrs = measure.find("attributes")
            key = node(attrs, "key")
            node(key, "fifths", self.key.value[0])
            node(key, "mode", "minor" if self.key.value[1] else "major")
            attrs.remove(key)
            attrs.insert(1, key)

    def written_pitch(self, midi):
        if 24 <= self.track.channel.instrument <= 39 and midi <= 115:
            return midi + 12
        return midi

    def _accidental(self, target, note):
        pitch = target.find("pitch")
        if pitch is None or note.type.name == "dead":
            return
        key = self.key.value[0]
        step = pitch.findtext("step")
        alter = int(pitch.findtext("alter", "0"))
        if alter and ((key < 0) != note.swapAccidentals):
            step = "BCDEFGA"["ABCDEFG".index(step)]
            pitch.find("step").text = step
            pitch.find("alter").text = "-1"
            alter = -1
        expected = (int(step in "FCGDAEB"[:key]) if key >= 0
                    else -int(step in "BEADGCF"[:-key]))
        identity = step, pitch.findtext("octave")
        if note.type.name == "tie":
            return
        if self.accidentals.get(identity, expected) != alter:
            mark = node(target, "accidental", {1: "sharp", -1: "flat", 0: "natural"}[alter])
            target.remove(mark)
            position = next((i for i, e in enumerate(target)
                             if e.tag in {"time-modification", "notations"}), len(target))
            target.insert(position, mark)
        self.accidentals[identity] = alter

    def beat(self, measure, beat, voice):
        # 빈 박과 쉼표를 건너뛰어 앞뒤 음을 임의로 잇지 않는다.
        self.voice = voice
        self.before = self.last.get(voice, {})
        self.last[voice] = {}
        label = xml_text(beat.text)
        if label and (self.has_lyrics or not _JAPANESE.search(label) or not beat.notes):
            _label(measure, label[:255])
        change = beat.effect.mixTableChange
        if change and change.tempo and not change.hideTempo:
            _label(measure, f"{change.tempo.value} BPM")
        details = list(dict.fromkeys(_techniques(beat)))
        attack = next((n for n in beat.notes if n.type.name == "normal"), None)
        if attack and self.velocity.get(voice, 95) != attack.velocity:
            level = max(0, min(7, round((attack.velocity - 15) / 16)))
            details.append(("ppp", "pp", "p", "mp", "mf", "f", "ff", "fff")[level])
            self.velocity[voice] = attack.velocity
        if details:
            _label(measure, "  ".join(details))
        if not beat.notes:
            self.beams.pop(voice, None)
        if not self.track.isPercussionTrack:
            for note in beat.notes:
                if note.effect.grace:
                    self._grace(measure, note)

    def _grace(self, measure, note):
        from guitarpro.models import Duration

        grace = note.effect.grace
        if grace.duration not in {4, 8, 16, 32, 64, 128}:
            return
        # 장식음에도 실제 조판 폭을 배정해야 앞 프렛 숫자를 가리지 않는다.
        identity = f"gp-g{len(self.graces)}"
        self.graces["tab-" + identity] = (grace, note)
        target = node(measure, "note", id=identity)
        node(target, "grace", slash="no" if grace.isOnBeat else "yes")
        midi = self.written_pitch(note.realValue - note.value + self.track.offset + grace.fret)
        pitch = node(target, "pitch")
        name = "C C# D D# E F F# G G# A A# B".split()[midi % 12]
        node(pitch, "step", name[0])
        if len(name) > 1:
            node(pitch, "alter", 1)
        node(pitch, "octave", midi // 12 - 1)
        node(target, "voice", self.voice + 1)
        note_shape(target, Duration(value=grace.duration))
        self._accidental(target, note)
        technical = node(node(target, "notations"), "technical")
        node(technical, "string", note.string)
        node(technical, "fret", grace.fret)

    def _beam(self, target, beat):
        # 같은 박의 짧은 음표부터 묶고, 원본의 빔 끊기·잇기 표시를 우선한다.
        meter = beat.voice.measure.header.timeSignature
        pulse = meter.denominator.time
        if meter.numerator > 3 and meter.numerator % 3 == 0 and meter.denominator.value == 8:
            pulse *= 3
        group = beat.startInMeasure // pulse
        previous = self.beams.pop(self.voice, None)
        if beat.duration.value < 8:
            return
        self.beams[self.voice] = (group, target, beat)
        if not previous or beat.display.breakBeam:
            return
        old_group, old, prior = previous
        if old_group != group and not beat.display.forceBeam:
            return
        if prior.start + prior.duration.time != beat.start:
            return
        count = min(prior.duration.value, beat.duration.value).bit_length() - 3
        for i in range(1, count + 1):
            beam = old.find(f"beam[@number='{i}']")
            if beam is None:
                _before_notations(old, "beam", "begin", number=str(i))
            else:
                beam.text = "continue"
            _before_notations(target, "beam", "end", number=str(i))

    def note(self, target, note, chord_index):
        beat = note.beat
        self._accidental(target, note)
        fx = note.effect
        if note.type.name == "dead" or fx.ghostNote or fx.harmonic:
            shape = "x" if note.type.name == "dead" else "diamond" if fx.harmonic else "normal"
            head = _before_notations(target, "notehead", shape)
            if fx.ghostNote:
                head.set("parentheses", "yes")
        if not chord_index:
            self._beam(target, beat)
        if fx.staccato or fx.accentuatedNote or fx.heavyAccentuatedNote:
            marks = target.find("notations")
            if marks is None:
                marks = node(target, "notations")
            articulations = node(marks, "articulations")
            if fx.staccato:
                node(articulations, "staccato")
            if fx.accentuatedNote or fx.heavyAccentuatedNote:
                node(articulations, "strong-accent" if fx.heavyAccentuatedNote else "accent")
        if self.track.isPercussionTrack:
            return
        identity = f"gp-n{len(self.frets)}"
        target.set("id", identity)
        key = "tab-" + identity
        self.frets[key] = fret = _Fret(note)
        previous = self.before.get(note.string)
        if previous:
            old = self.frets[previous]
            end = old.note.beat.start + old.note.beat.duration.time
            if end == beat.start and note.type.name == "normal":
                old.following = key
                fret.previous = previous
        if note.type.name != "dead":
            self.last[self.voice][note.string] = key

    def draw_tab(self, system):
        positions = {}
        for group in system.iter(SVG + "g"):
            if group.get("class") == "tabDurSym":
                # 리듬은 위 오선에서 읽고, 타브 위 공간은 벤딩과 주법에 쓴다.
                group.clear()
            key = group.get("id")
            if key not in self.frets and key not in self.graces:
                continue
            rect = group.find(f"{SVG}g[@class='note bounding-box']/{SVG}rect")
            text = group.find(f"{SVG}text")
            if rect is None or text is None:
                continue
            if key in self.graces:
                grace, note = self.graces[key]
                point = _Position(group, float(text.get("x")), float(text.get("y")) - 110,
                                  float(rect.get("width")) / 2)
                if grace.isDead:
                    text.find(SVG + "tspan").text = "×"
                if grace.transition.name == "slide":
                    point.link(1, grace.fret < note.value, 114, "grace-slide")
                elif grace.transition.name != "none":
                    point.caption("B" if grace.transition.name == "bend" else "H")
                continue
            note = self.frets[key].note
            if note.type.name == "dead" or note.effect.ghostNote:
                span = text.find(SVG + "tspan")
                if span is not None:
                    span.text = "×" if note.type.name == "dead" else f"({note.value})"
                    if note.effect.ghostNote:
                        span.set("font-size", "244px")
            positions[key] = _Position(
                group, float(text.get("x")), float(text.get("y")) - 110,
                float(rect.get("width")) / 2,
            )
        for key, point in positions.items():
            fret = self.frets[key]
            fx = fret.note.effect
            for slide in fx.slides:
                if slide.name in _SLIDES:
                    self._connect(fret, point, positions, slide.name)
                elif slide.name != "none":
                    point.stub(slide.name)
            if fx.hammer:
                self._connect(fret, point, positions, "hammer")
            if fret.previous and fret.previous not in positions:
                prior = self.frets[fret.previous].note
                if any(s.name in _SLIDES for s in prior.effect.slides):
                    point.link(-1, fret.note.value >= prior.value)
            if fx.isBend:
                point.bend(fx.bend, fret.note.string)

    def _connect(self, fret, point, positions, kind):
        other = positions.get(fret.following)
        end = self.frets.get(fret.following)
        if not end:
            point.caption("H/P" if kind == "hammer" else "sl.")
            return
        up = end.note.value >= fret.note.value
        length = other.x - other.half - point.x - point.half - 38 if other else None
        if kind != "hammer":
            point.link(1, up, length)
        if kind in {"hammer", "legatoSlideTo"}:
            right = other.x if other else point.x + point.half + 210
            point.arc(right)
            if kind == "hammer":
                point.caption("H" if up else "P", (point.x + right) / 2,
                              point.y - 245 - (fret.note.string - 1) * 314)


@dataclass
class _Position:
    group: object
    x: float
    y: float
    half: float

    def stroke(self, name, path, width=28):
        SubElement(self.group, SVG + "path", {
            "class": "gp-" + name, "d": path,
            "style": f"fill:none;stroke:currentColor;stroke-linecap:round;stroke-width:{width}",
        })

    def caption(self, text, x=None, y=None, size=192):
        label = SubElement(self.group, SVG + "text", {
            "x": str(x if x is not None else self.x),
            "y": str(y if y is not None else self.y - 184),
            "text-anchor": "middle", "font-size": f"{size}px", "font-weight": "bold",
        })
        label.text = text

    def arc(self, right):
        x, y = self.x, self.y - 128
        self.stroke("slur", f"M{x} {y} Q{(x + right) / 2} {y - 120} {right} {y}", 20)

    def link(self, side, up, length=None, name="slide"):
        slope = 1 if up else -1
        width = max(52, length) if length is not None else 193
        x = self.x + (self.half + 19) * side
        dy = min(94, width * 0.53) * side * slope
        self.stroke(name, f"M{x} {self.y + dy} L{x + side * width} {self.y - dy}")

    def stub(self, kind):
        left = kind in {"intoFromAbove", "intoFromBelow"}
        self.link(-1 if left else 1, kind in {"intoFromBelow", "outUpwards"})

    def bend(self, bend, string):
        top = self.y - (string - 1) * 314 - 184
        points = bend.points
        peak = max(1, max(abs(p.value) for p in points))
        coords = [(self.x + 380 * p.position / 12, top - p.value * 316 / peak) for p in points]
        self.stroke("bend", "M" + " L".join(f"{x} {y}" for x, y in coords), 23)
        self.caption(str(Fraction(peak, 2)), self.x + 190, top - 382, 190)
