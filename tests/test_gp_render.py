# SPDX-License-Identifier: GPL-3.0-only
"""Verify GP glyphs and label positions on both macOS and Windows."""

import io
import os
import sys
import zipfile
from pathlib import Path

import numpy as np
import pypdfium2 as pdfium
from defusedxml import ElementTree as XML
from guitarpro import models as gp
from PIL import Image
from PySide6.QtSvg import QSvgRenderer

from practice_player.config import Paths
from practice_player.gp_render import SVG, display_xml, prepare_gp, render_application
from practice_player.magic_bundle import export_magic
from practice_player.score_analysis import analyze_score
from practice_player.score_layout import analyze_scroll
from practice_player.score_view import view_profile
from tests.test_guitar_pro import gp_song

CHORDS = ["F#m7/C#", "B♭add9", "G", "N.C."]
VERSES = [["きょ", "う", "も", "空"], ["ま", "た", "あ", "す"]]


def labeled_gp_study(tmp_path, tone):
    """One bar with slash bass, flat, custom harmony and two lyric lines."""

    def configure(song):
        song.title = "Practice"
        song.tracks[0].name = "Guitar"
        song.lyrics.trackChoice = 1
        for line, words in zip(song.lyrics.lines, VERSES):
            line.lyrics = " ".join(words)
        measure = song.tracks[0].measures[0]
        voice = measure.voices[0]
        voice.beats.clear()
        for i, name in enumerate(CHORDS):
            beat = gp.Beat(voice, start=measure.header.start + 960 * i,
                           duration=gp.Duration(value=4), status=gp.BeatStatus.normal)
            beat.effect.chord = gp.Chord(6, name=name, firstFret=1)
            beat.notes = [gp.Note(beat, value=2 * i, string=1, type=gp.NoteType.normal)]
            if i == 1:
                beat.notes.append(gp.Note(beat, value=3, string=6, type=gp.NoteType.normal))
            voice.beats.append(beat)

    source = gp_song(tmp_path / "study.gp5", count=1, configure=configure, encoding="utf-8")
    paths = Paths(tmp_path)
    result = prepare_gp(source, paths)
    pdf = Path(result["pdf"])
    info = {k: result[k] for k in ("pdf", "layout", "source", "signature")}
    timing = analyze_score(tone, pdf, paths, musicxml=source, gp_display=info, mode="tempo")
    plan = analyze_scroll(tone, pdf, paths, timing, view_profile("width", 900, 700))
    output = export_magic({
        "root": str(tmp_path), "audio": str(tone), "instrumental": str(tone),
        "pdf": str(pdf), "timeline": str(plan), "output": str(tmp_path / "study.magic"),
        "audio_format": "wav",
    })
    return output, result


def test_chords_and_japanese_verses_share_attacks_in_portable_page(tmp_path, tone):
    output, result = labeled_gp_study(tmp_path, tone)
    pdf = Path(result["pdf"])
    data = pdf.with_name("score.musicxml").read_bytes()
    assert XML.fromstring(data).findtext(".//harmony/bass/bass-step") == "C"
    display = XML.fromstring(display_xml(data, result["metadata"]))
    assert len(display.findall(".//note[staff='1']/lyric")) == 8
    assert not display.findall(".//note[staff='2']/lyric")
    with zipfile.ZipFile(output) as archive:
        image = Image.open(io.BytesIO(archive.read("pages/0001.png"))).convert("L")
    destination = os.environ.get("MAGIC_RENDER_CHECK_DIR")
    if destination:
        folder = Path(destination)
        folder.mkdir(parents=True, exist_ok=True)
        image.save(folder / f"gp-lyrics-{sys.platform}.png")
    svg = pdf.with_name("page-1.svg").read_bytes()
    graphic = QSvgRenderer(svg)
    view = graphic.viewBoxF()
    labels = list(XML.fromstring(svg).iter(SVG + "g"))

    def box(name):
        label, = [item for item in labels if item.get("aria-label") == name]
        identity = label.get("id")
        rect = graphic.transformForElement(identity).mapRect(graphic.boundsOnElement(identity))
        # Check ink in the exported page, not only the label on the SVG group.
        crop = image.crop((
            rect.left() / view.width() * image.width, rect.top() / view.height() * image.height,
            rect.right() / view.width() * image.width, rect.bottom() / view.height() * image.height,
        ))
        assert 0.02 < (np.asarray(crop) < 160).mean() < 0.8, name
        return rect

    for index, (name, first, second) in enumerate(zip(CHORDS, *VERSES)):
        harmony, upper, lower, fret = map(box, (name, first, second, str(index * 2)))
        assert harmony.bottom() < upper.top() < upper.bottom() < lower.top() < fret.top()
        # The fret marks the same attack below the standard staff.
        for x in (harmony.left(), upper.left(), lower.left()):
            assert abs(x - fret.center().x()) < upper.height()


def test_grouped_japanese_words_fit_inside_their_measures(tmp_path):
    words = ["きょう", "ふたり", "おねがい", "きょうも"]

    def configure(song):
        song.lyrics.trackChoice = 1
        song.lyrics.lines[0].lyrics = " ".join(words)

    source = gp_song(tmp_path / "words.gp5", configure=configure, encoding="cp932")
    result = prepare_gp(source, Paths(tmp_path))
    root = Path(result["pdf"]).parent
    xml = XML.fromstring((root / "score.musicxml").read_bytes())
    assert [e.text for e in xml.findall(".//lyric/text")] == words
    svg = (root / "page-1.svg").read_bytes()
    graphic = QSvgRenderer(svg)
    labels = XML.fromstring(svg).findall(f".//{SVG}g[@class='syl']/{SVG}g[@class='outlined-text']")
    assert [item.get("aria-label") for item in labels] == words
    for index, item in enumerate(labels):
        identity = item.get("id")
        rect = graphic.transformForElement(identity).mapRect(graphic.boundsOnElement(identity))
        assert rect.right() / graphic.viewBoxF().width() < result["bars"][index]["right"]


def test_gp_pdf_numbers_have_glyph_shapes_not_solid_boxes(tmp_path):
    app = render_application()
    if sys.platform == "win32":
        assert app.platformName() == "windows"

    def digits(song):
        song.title = "Numeric Glyph Study"
        song.tracks[0].name = "Guitar"
        for i, measure in enumerate(song.tracks[0].measures):
            measure.voices[0].beats[0].notes[0].value = [0, 8, 10, 12][i % 4]

    source = gp_song(tmp_path / "numeric.gp5", count=12, configure=digits)
    result = prepare_gp(source, Paths(tmp_path))
    root = Path(result["pdf"]).parent
    svg = (root / "page-1.svg").read_bytes()
    tree = XML.fromstring(svg)
    assert not list(tree.iter(SVG + "text"))
    assert not list(tree.iter(SVG + "tspan"))
    graphic = QSvgRenderer(svg)
    labels = [e for e in tree.iter(SVG + "g") if e.get("class") == "outlined-text"]
    assert {"0", "8", "10", "12"} <= {e.get("aria-label") for e in labels}
    with pdfium.PdfDocument(result["pdf"]) as document:
        page = document[0]
        bitmap = page.render(scale=4)
        image = bitmap.to_pil().convert("RGB")
        destination = os.environ.get("MAGIC_RENDER_CHECK_DIR")
        if destination:
            folder = Path(destination)
            folder.mkdir(parents=True, exist_ok=True)
            image.save(folder / f"gp-numeric-{sys.platform}.png")
            (folder / f"gp-numeric-{sys.platform}.svg").write_bytes(svg)
            (folder / f"gp-numeric-{sys.platform}.pdf").write_bytes(
                Path(result["pdf"]).read_bytes())
        samples = np.asarray(image)
        view = graphic.viewBoxF()
        for label in [e for e in labels if e.get("aria-label") in {"0", "8"}]:
            name = label.get("id")
            box = graphic.transformForElement(name).mapRect(graphic.boundsOnElement(name))
            left, right = round(box.left() / view.width() * image.width), round(
                box.right() / view.width() * image.width)
            top, bottom = round(box.top() / view.height() * image.height), round(
                box.bottom() / view.height() * image.height)
            crop = samples[top:bottom, left:right]
            assert crop.size > 100
            # A missing-font black block fills the box; 0/8 must retain counters.
            ink = (crop.mean(axis=2) < 128).mean()
            assert 0.12 < ink < 0.75, (label.get("aria-label"), ink)
        bitmap.close()
        page.close()
    assert prepare_gp(source, Paths(tmp_path))["cached"]
    app.processEvents()
