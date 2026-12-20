# SPDX-License-Identifier: GPL-3.0-only
"""Exercise text placement with original GP files, including real binary round trips."""

from copy import deepcopy

import pytest
from defusedxml import ElementTree as XML
from guitarpro import models as gp

from practice_player.guitar.guitar_pro import list_tracks, read_gp
from practice_player.scores.score_analysis import parse_notation
from tests.test_guitar_pro import converted, gp_song


@pytest.mark.parametrize("version", [(3, 0, 0), (4, 0, 6), (5, 1, 0)])
def test_chord_names_survive_without_changing_played_notes(tmp_path, version):
    names = ["F#m7/C#", "B♭maj7", "Cadd9(♯11)", "N.C."]

    def configure(song):
        for bar, name in zip(song.tracks[0].measures, names):
            bar.voices[0].beats[0].effect.chord = gp.Chord(6, name=name, firstFret=1)

    path = tmp_path / f"symbols.gp{version[0]}"
    plain, _ = converted(gp_song(path, version=version))
    baseline = parse_notation(plain, 1)
    gp_song(path, version=version, configure=configure, encoding="utf-8")
    original = path.read_bytes()
    xml, _ = converted(path)
    assert path.read_bytes() == original
    bars = XML.parse(xml).findall("part/measure")
    assert [bar.find("harmony/kind").get("text") for bar in bars] == names
    assert [bar.findtext("harmony/kind") for bar in bars] == [
        "minor-seventh", "major-seventh", "other", "none",
    ]
    assert bars[0].findtext("harmony/root/root-step") == "F"
    assert bars[0].findtext("harmony/root/root-alter") == "1"
    assert bars[0].findtext("harmony/bass/bass-step") == "C"
    assert bars[0].findtext("harmony/bass/bass-alter") == "1"
    assert bars[1].findtext("harmony/root/root-alter") == "-1"
    assert parse_notation(xml, 1) == baseline


def test_japanese_verses_follow_track_bar_and_new_attacks(tmp_path):
    def configure(song):
        track = deepcopy(song.tracks[0])
        track.song, track.number, track.name = song, 2, "歌"
        song.tracks.append(track)
        song.lyrics.trackChoice = 2
        song.lyrics.lines[0] = gp.LyricLine(2, "[A] きょ う は")
        song.lyrics.lines[1] = gp.LyricLine(3, "い-ろ")
        bar = track.measures[1]
        voice = bar.voices[0]
        voice.beats = []
        for i in range(4):
            beat = gp.Beat(voice, start=bar.header.start + i * 960, duration=gp.Duration(4),
                           status=gp.BeatStatus.rest if i == 0 else gp.BeatStatus.normal)
            if i == 1:
                beat.notes = [gp.Note(beat, string=s, value=2, type=gp.NoteType.normal)
                              for s in (1, 2)]
                beat.text = "重複"
            if i == 2:
                beat.notes = [gp.Note(beat, string=1, value=2, type=gp.NoteType.tie)]
                beat.effect.chord = gp.Chord(6, name="G7", firstFret=1)
            if i == 3:
                beat.notes = [gp.Note(beat, string=1, value=3, type=gp.NoteType.normal)]
            voice.beats.append(beat)
        second = bar.voices[1]
        beat = gp.Beat(second, start=bar.header.start, duration=gp.Duration(1),
                       status=gp.BeatStatus.normal)
        beat.notes = [gp.Note(beat, string=3, value=1, type=gp.NoteType.normal)]
        second.beats = [beat]

    path = gp_song(tmp_path / "verses.gp5", configure=configure, encoding="cp932")
    assert XML.fromstring(read_gp(path, 1)[0]).find(".//lyric") is None
    data, meta = read_gp(path, 2)
    assert meta["encoding"] == "cp932"
    bars = XML.fromstring(data).findall("part/measure")
    assert bars[0].find(".//lyric") is None
    notes = bars[1].findall("note")
    assert [n.findtext("lyric/text") for n in notes] == [None, "きょ", None, None, "う", None]
    assert notes[0].find("rest") is not None
    assert notes[2].find("chord") is not None
    assert notes[3].find("tie").get("type") == "stop"
    assert [n.tag for n in bars[1] if n.tag in {"note", "harmony"}] == [
        "note", "note", "note", "harmony", "note", "note", "note",
    ]
    assert bars[2].findtext("note/lyric[@number='1']/text") == "は"
    assert bars[2].findtext("note/lyric[@number='2']/text") == "い"
    assert bars[2].findtext("note/lyric[@number='2']/syllabic") == "begin"
    assert bars[3].findtext("note/lyric[@number='2']/text") == "ろ"
    assert bars[3].findtext("note/lyric[@number='2']/syllabic") == "end"


def test_explicit_slots_and_unsegmented_japanese(tmp_path):
    def configure(song):
        song.lyrics.trackChoice = 1
        song.lyrics.lines[0].lyrics = "今日+も  晴れ\r\n\r\nだ"
        song.lyrics.lines[1].lyrics = "きゃくせき。"
        song.lyrics.lines[2].lyrics = "あ--い う え"
        song.lyrics.lines[3].lyrics = "x" * 256 + " か"

    path = gp_song(tmp_path / "slots.gp4", version=(4, 0, 6), configure=configure, encoding="utf-8")
    data, meta = read_gp(path)
    notes = XML.fromstring(data).findall("part/measure/note")

    def verse(number):
        return [n.findtext(f"lyric[@number='{number}']/text") for n in notes]

    assert verse(1) == ["今日 も", None, "晴れ", "だ"]
    assert verse(2) == ["きゃ", "く", "せ", "き。"]
    assert verse(3) == ["あ", None, "い", "う"]
    assert verse(4) == [None, "か", None, None]
    assert any("일본어" in warning for warning in meta["warnings"])
    assert any("3행" in warning for warning in meta["warnings"])
    assert any("255자" in warning for warning in meta["warnings"])


def test_silent_voice_harmonies_and_partially_tied_chords(tmp_path):
    def configure(song):
        song.lyrics.trackChoice = 1
        song.lyrics.lines[0].lyrics = "つ き"
        for i, bar in enumerate(song.tracks[0].measures):
            main, silent = bar.voices
            beat = main.beats[0]
            diagram = gp.Beat(silent, start=bar.header.start, status=gp.BeatStatus.empty)
            diagram.effect.chord = gp.Chord(6, name="Em", firstFret=1)
            silent.beats = [diagram]
            if i:
                beat.effect.chord = gp.Chord(6, name="Em", firstFret=1)
                beat.notes[0].type = gp.NoteType.tie
                beat.notes.append(gp.Note(beat, string=2, value=2, type=gp.NoteType.normal))

    path = gp_song(tmp_path / "ties.gp5", count=2, configure=configure, encoding="utf-8")
    bars = XML.fromstring(read_gp(path)[0]).findall("part/measure")
    assert [len(bar.findall("harmony")) for bar in bars] == [1, 1]
    assert bars[0].findtext("note/lyric/text") == "つ"
    tied, fresh = bars[1].findall("note")
    assert tied.find("lyric") is None
    assert fresh.findtext("lyric/text") == "き"


def test_legacy_per_beat_text_and_invalid_xml_characters(tmp_path):
    def configure(song):
        song.title = "日\x00本"
        song.tracks[0].name = "歌\x0b声"
        for bar, text in zip(song.tracks[0].measures, ("こ", "P.M.", "こ\x00", "ろ")):
            bar.voices[0].beats[0].text = text

    path = gp_song(tmp_path / "beats.gp3", version=(3, 0, 0), configure=configure, encoding="utf-8")
    data, meta = read_gp(path)
    root = XML.fromstring(data)
    assert root.findtext("work/work-title") == "日本"
    assert root.findtext("part-list/score-part/part-name") == "歌声"
    assert meta["track_name"] == list_tracks(path)[0]["name"] == "歌声"
    assert [n.findtext("lyric/text") for n in root.findall(".//note")] == ["こ", None, "こ", "ろ"]
