# SPDX-License-Identifier: GPL-3.0-only
"""Exercise performed order through authored GP binaries and desktop timing."""

import json
from copy import deepcopy
from pathlib import Path

import pytest
from guitarpro import models as gp

from practice_player.config import Paths
from practice_player.guitar.gp_collection import prepare_collection
from practice_player.guitar.gp_render import prepare_gp
from practice_player.scores.score import ScoreTimeline
from practice_player.scores.score_analysis import analyze_score, parse_notation
from tests.test_guitar_pro import converted, gp_song


@pytest.mark.parametrize("version,native", [
    ((3, 0, 0), False), ((4, 0, 6), False), ((5, 1, 0), False), ((5, 1, 0), True),
])
def test_gp_bpm_modes_follow_voltas_then_ds_al_coda(tmp_path, tone, version, native):
    def configure(song):
        h = song.measureHeaders
        h[0].isRepeatOpen = True
        h[3].repeatAlternative, h[3].repeatClose = 1, 1
        h[4].repeatAlternative = 2
        if native:
            h[1].direction = gp.DirectionSign("Segno")
            h[2].fromDirection = gp.DirectionSign("Da Coda")
            h[4].fromDirection = gp.DirectionSign("Da Segno al Coda")
            h[5].direction = gp.DirectionSign("Coda")
            h[3].marker = gp.Marker("D.C. al Fine")
        else:
            h[1].marker = gp.Marker("Segno")
            h[2].marker = gp.Marker("To Coda")
            song.tracks[0].measures[4].voices[0].beats[0].text = "D.S. al Coda"
            h[5].marker = gp.Marker("Coda")

    source = gp_song(tmp_path / f"jump.gp{version[0]}", 6, version, configure)
    original = source.read_bytes()
    paths = Paths(tmp_path)
    prepared = prepare_gp(source, paths)
    display = {k: prepared[k] for k in ("source", "signature", "pdf", "layout")}
    assert prepared["signature"]["gp"] == prepared["metadata"]["version"] == (3 if native else 4)
    assert prepare_gp(source, paths)["cached"]
    route = [1, 2, 3, 4, 1, 2, 3, 5, 2, 3, 6]
    for mode, step in (("tempo", 2), ("duration", 0.25)):
        path = analyze_score(
            tone, Path(prepared["pdf"]), paths, musicxml=source, gp_display=display,
            mode=mode, lead_in=0.25, bpm=120, start_offset=-0.1,
        )
        plan = ScoreTimeline.load(path)
        assert [c["source_index"] + 1 for c in plan.cues] == route
        assert [c["visit"] for c in plan.cues] == [1, 1, 1, 1, 2, 2, 2, 1, 3, 3, 1]
        assert plan.starts == [0.25 + i * step for i in range(len(route))]
        assert plan.end == 0.25 + len(route) * step
        assert plan.data["offset"] == -0.1
        assert plan.data["musicxml_path"].endswith(f"-v{prepared['signature']['gp']}.musicxml")
    assert source.read_bytes() == original


def test_gp_text_directions_shared_across_all_parts(tmp_path, tone):
    def configure(song):
        second = deepcopy(song.tracks[0])
        second.song, second.number, second.name = song, 2, "Lead"
        song.tracks.append(second)
        song.measureHeaders[1].marker = gp.Marker("Fine")
        second.measures[1].voices[0].beats[0].text = "Fine"
        second.measures[2].voices[0].beats[0].text = "D. C. al Fine"

    source = gp_song(tmp_path / "parts.gp5", configure=configure)
    paths = Paths(tmp_path)
    prepared = prepare_gp(source, paths)
    display = {k: prepared[k] for k in ("source", "signature", "pdf", "layout")}
    path = analyze_score(tone, Path(prepared["pdf"]), paths, musicxml=source,
                         gp_display=display, mode="tempo", bpm=120)
    parts = prepare_collection(path, paths)
    assert len(parts) == 2
    for part in parts:
        assert part["prepared"]["signature"]["gp"] == 4
        timing = json.loads(part["timing"].read_text(encoding="utf-8"))
        assert [c["source_index"] + 1 for c in timing["cues"]] == [1, 2, 3, 1, 2]
        assert [c["start"] for c in timing["cues"]] == [0, 2, 4, 6, 8]
        assert any("마커" in warning for warning in timing["warnings"])


def test_gp_section_names_and_lyrics_do_not_trigger_a_jump(tmp_path):
    def configure(song):
        for h, name in zip(song.measureHeaders, ["Coda", "Fine", "Solo D.S.", "DC"]):
            h.marker = gp.Marker(name)
        song.lyrics.trackChoice = 1
        song.lyrics.lines[0].lyrics = "D.C. al Fine"

    xml, metadata = converted(gp_song(tmp_path / "study.gp5", configure=configure))
    assert metadata["version"] == 3
    assert [c["source_index"] for c in parse_notation(xml, 1)["cues"]] == [0, 1, 2, 3]


def test_gp_text_marker_can_complete_a_native_command_and_respect_override(tmp_path):
    def configure(song):
        h = song.measureHeaders
        h[1].marker = gp.Marker("To Coda")
        h[2].fromDirection = gp.DirectionSign("Da Capo al Coda")
        h[3].direction = gp.DirectionSign("Coda")

    xml, metadata = converted(gp_song(tmp_path / "mixed.gp5", configure=configure))
    assert metadata["version"] == 4
    assert [c["source_index"] for c in parse_notation(xml, 1)["cues"]] == [0, 1, 2, 0, 1, 3]
    assert [c["source_index"] for c in parse_notation(xml, 1, "1,4")["cues"]] == [0, 3]


@pytest.mark.parametrize("conflict", [False, True])
def test_invalid_gp_text_jump_requires_correction(tmp_path, conflict):
    def configure(song):
        song.measureHeaders[2].marker = gp.Marker("Dal Segno al Coda")
        if conflict:
            song.measureHeaders[0].marker = gp.Marker("Segno")
            song.measureHeaders[1].marker = gp.Marker("To Coda")
            song.measureHeaders[3].marker = gp.Marker("Coda")
            song.tracks[0].measures[2].voices[0].beats[0].text = "D.C. al Coda"

    xml, _ = converted(gp_song(tmp_path / "broken.gp5", configure=configure))
    with pytest.raises(ValueError, match="서로 다릅니다" if conflict else "연주 순서"):
        parse_notation(xml, 1)
    assert len(parse_notation(xml, 1, "1-4")["cues"]) == 4


def test_short_ds_uses_separate_to_coda_marker(tmp_path):
    def configure(song):
        for header, text in zip(song.measureHeaders, ["Segno", "To Coda", "D.S.", "Coda"]):
            header.marker = gp.Marker(text)

    xml, _ = converted(gp_song(tmp_path / "short.gp4", version=(4, 0, 6), configure=configure))
    assert [c["source_index"] for c in parse_notation(xml, 1)["cues"]] == [0, 1, 2, 0, 1, 3]
