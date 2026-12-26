# SPDX-License-Identifier: GPL-3.0-only
"""Check authored GP effects in both the engraving and the exported pixels."""

import io
import json
import zipfile
from pathlib import Path

from defusedxml import ElementTree as XML
from guitarpro import models as gp
from PIL import Image

from practice_player.config import Paths
from practice_player.guitar.gp_render import SVG, prepare_gp
from practice_player.guitar.guitar_pro import read_gp
from practice_player.portable.magic_bundle import export_magic
from tests.test_guitar_pro import gp_song
from tests.test_magic_bundle import portable_study


def decorate(song):
    song.measureHeaders[0].marker = gp.Marker("Study A")
    track = song.tracks[1]
    for i, measure in enumerate(track.measures):
        notes = [beat.notes[0] for beat in measure.voices[0].beats]
        for note, fret in zip(notes, [8, 12, 9, 7], strict=True):
            note.value, note.string = fret, 3
        if i == 0:
            notes[0].effect.slides = [gp.SlideType.legatoSlideTo]
            notes[1].effect.slides = [gp.SlideType.shiftSlideTo]
            notes[2].effect.hammer = True
        elif i == 1:
            notes[0].effect.slides = [gp.SlideType.intoFromBelow]
            notes[1].effect.slides = [gp.SlideType.intoFromAbove]
            notes[2].effect.slides = [gp.SlideType.outDownwards]
            notes[3].effect.slides = [gp.SlideType.outUpwards]
        elif i == 2:
            notes[0].type = gp.NoteType.dead
            notes[1].effect.ghostNote = True
            notes[2].effect.palmMute = True
            notes[2].effect.letRing = True
            notes[2].effect.vibrato = True
            notes[3].effect.bend = gp.BendEffect(
                type=gp.BendType.bendRelease,
                points=[gp.BendPoint(0, 0), gp.BendPoint(6, 2), gp.BendPoint(12, 0)],
            )
        elif i == 3:
            notes[0].effect.grace = gp.GraceEffect(
                fret=5, transition=gp.GraceEffectTransition.slide,
            )
            notes[1].effect.hammer = True
            notes[2].value = 13
            notes[3].type = gp.NoteType.tie
            notes[3].value = 13


def slide_study(folder, audio_format="mp3"):
    request, prepared, _ = portable_study(folder, count=4, decorate=decorate)
    source = Path(prepared["source"])
    raw = source.read_bytes()
    output = export_magic({**request, "audio_format": audio_format})
    pdf = Path(prepared["pdf"])
    assert prepared["signature"]["render"] == 7
    assert pdf.with_name("score.musicxml").read_bytes() == read_gp(source, 2)[0]
    assert source.read_bytes() == raw
    tree = XML.fromstring(pdf.with_name("page-1.svg").read_bytes())
    slides = tree.findall(f".//{SVG}path[@class='gp-slide']")
    assert len(slides) == 6
    with zipfile.ZipFile(output) as archive:
        png = archive.read("pages/0001.png")
    image = Image.open(io.BytesIO(png)).convert("L")
    width, height = map(float, tree.get("viewBox").split()[2:])
    points = []
    # 현의 가로선에서 떨어진 대각선 양끝을 실제 내보낸 페이지에서 검사한다.
    for path, up in zip(slides[:2], [True, False], strict=True):
        x, y, x2, y2 = map(float, path.get("d").replace("M", "").replace("L", "").split())
        assert x < x2 and (y2 < y) == up
        for t in (0.18, 0.82):
            px = round((500 + x + (x2 - x) * t) * image.width / width)
            py = round((500 + y + (y2 - y) * t) * image.height / height)
            assert image.crop((px - 2, py - 2, px + 3, py + 3)).getextrema()[0] < 160
            points.append([px, py])
    return output, tree, points


def test_gp_techniques_on_tab_and_standard_staff(tmp_path):
    _, tree, _ = slide_study(tmp_path)
    labels = [e.get("aria-label") for e in tree.iter() if e.get("aria-label")]
    assert {"Study A", "120 BPM", "H", "P", "×", "(12)"} <= set(labels)
    assert any("P.M." in s and "let ring" in s and "Vib." in s for s in labels)
    for tag in ("gp-bend", "gp-grace-slide", "gp-slur", "tie", "accid"):
        assert tree.find(f".//*[@class='{tag}']") is not None


def test_links_respect_voice_string_chords_and_system_breaks(tmp_path):
    def configure(song):
        for i, measure in enumerate(song.tracks[0].measures):
            beat = measure.voices[0].beats[0]
            for string in (1, 2):
                if string == 1:
                    note = beat.notes[0]
                else:
                    note = gp.Note(beat, string=2, type=gp.NoteType.normal)
                    beat.notes.append(note)
                note.value = 8 + (i % 3) * string
                if i < 39:
                    note.effect.slides = [gp.SlideType.shiftSlideTo]
            if i == 10:
                beat.notes[1].string = 4
            other = measure.voices[1]
            other.beats = [gp.Beat(
                other, start=measure.header.start, duration=gp.Duration(value=1),
                status=gp.BeatStatus.normal,
            )]
            second = other.beats[0]
            second.notes = [gp.Note(second, string=5, value=3, type=gp.NoteType.normal)]

    source = gp_song(tmp_path / "chords.gp5", count=40, configure=configure)
    info = prepare_gp(source, Paths(tmp_path))
    systems = 0
    strokes = 0
    unresolved = 0
    for path in Path(info["pdf"]).parent.glob("page-*.svg"):
        tree = XML.fromstring(path.read_bytes())
        systems += len(tree.findall(f".//{SVG}g[@class='system']"))
        strokes += len(tree.findall(f".//{SVG}path[@class='gp-slide']"))
        unresolved += len(tree.findall(f".//{SVG}g[@aria-label='sl.']"))
    bars = info["bars"]
    breaks = sum(
        1 if i in {9, 10} else 2 for i in range(39)
        if (bars[i]["page"], bars[i]["system"]) != (bars[i + 1]["page"], bars[i + 1]["system"])
    )
    assert systems > 1 and unresolved == 2
    assert strokes == 76 + breaks


def test_damaged_gp_preview_rebuilds_without_touching_source(tmp_path):
    source = gp_song(tmp_path / "repair.gp5")
    original = source.read_bytes()
    paths = Paths(tmp_path)
    display = prepare_gp(source, paths)
    manifest = Path(display["layout"])
    manifest.write_bytes(b"{")
    assert not prepare_gp(source, paths)["cached"]
    info = json.loads(manifest.read_bytes())
    info["files"] = {}
    manifest.write_text(json.dumps(info), encoding="utf-8")
    assert not prepare_gp(source, paths)["cached"]
    assert prepare_gp(source, paths)["cached"] and source.read_bytes() == original
