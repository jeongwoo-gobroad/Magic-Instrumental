# SPDX-License-Identifier: GPL-3.0-only
"""Source-measure attack positions in the browser's optional GP reader."""

import io
import os

import pytest
from guitarpro import models as gp

from practice_player.portable.magic_bundle import export_magic
from tests import test_web_player as player
from tests.test_guitar_pro import gp_song
from tests.test_magic_bundle import portable_study

page = player.page
web_url = player.web_url
pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_WEB_TESTS") != "1", reason="RUN_WEB_TESTS=1 and browser runtimes required"
)


def triplets(song):
    track = song.tracks[0]
    track.offset = 2
    track.strings[5].value = 38
    song.measureHeaders[0].marker = gp.Marker("Study A")
    song.measureHeaders[0].isRepeatOpen = True
    song.measureHeaders[1].repeatClose = 1
    for bar, measure in enumerate(track.measures):
        voice = measure.voices[0]
        voice.beats.clear()
        for i, kind in enumerate((gp.NoteType.normal, gp.NoteType.tie, gp.NoteType.dead)):
            beat = gp.Beat(
                voice, start=measure.header.start + 1280 * i, status=gp.BeatStatus.normal,
                duration=gp.Duration(value=2, tuplet=gp.Tuplet(3, 2)),
            )
            beat.notes = [gp.Note(beat, value=3, string=1, type=kind)]
            if i == 0:
                beat.effect.chord = gp.Chord(6, name="Study", firstFret=1)
                beat.notes.append(gp.Note(beat, value=5, string=6, type=gp.NoteType.normal))
            elif i == 1:
                beat.notes.append(gp.Note(beat, value=2, string=2, type=gp.NoteType.normal))
            voice.beats.append(beat)
        if bar == 1:
            other = measure.voices[1]
            beat = gp.Beat(other, start=measure.header.start, duration=gp.Duration(value=1),
                           status=gp.BeatStatus.normal)
            beat.notes = [gp.Note(beat, value=1, string=5, type=gp.NoteType.normal)]
            other.beats = [beat]


def test_capo_tuning_tuplets_voices_and_source_order(page):
    for version in [(3, 0, 0), (4, 0, 6), (5, 0, 0), (5, 1, 0)]:
        data = gp_song(io.BytesIO(), count=2, version=version, configure=triplets).getvalue()
        bars = page.evaluate("bytes => gpFollowNotes(Uint8Array.from(bytes), 1)", list(data))
        second = {"at": pytest.approx(1 / 3), "notes": [63]}
        assert bars == [
            [{"at": 0, "notes": [45, 69]}, second],
            [{"at": 0, "notes": [45, 48, 69] if version[0] == 5 else [45, 69]}, second],
        ]


def test_follow_reads_verified_active_part_and_falls_back_without_changing_archive(page, tmp_path):
    def decorate(song):
        song.tracks[1].offset = 3

    request, _, _ = portable_study(tmp_path, count=4, decorate=decorate)
    page.evaluate("""() => {
      const pick = document.createElement('input');
      pick.type = 'file'; pick.id = 'notationFile'; document.body.append(pick);
    }""")
    picker = page.locator("#notationFile")
    picker.set_input_files(export_magic(request))
    result = picker.evaluate("""async input => {
      const file = await new MagicArchive(input.files[0]).open();
      const lead = await file.followNotes();
      await file.selectPart(1);
      const timing = JSON.stringify(file.timing);
      const rhythm = await file.followNotes();
      const entry = file.manifest.entries[file.manifest.score.path];
      entry.sha256 = '0'.repeat(64);
      return [lead[0], rhythm[0], await file.followNotes(), await file.followNotes(9),
              timing === JSON.stringify(file.timing)];
    }""")
    lead, rhythm, invalid, missing, unchanged = result
    assert lead == [{"at": i / 4, "notes": [67 + i]} for i in range(4)]
    assert rhythm == [{"at": i / 4, "notes": [64 + i]} for i in range(4)]
    assert invalid is None and missing is None
    assert unchanged


def test_optional_final_line_break_and_corrupt_data(page):
    data = gp_song(io.BytesIO(), count=1).getvalue()
    outcomes = page.evaluate("""async bytes => {
      const file = new MagicArchive(null);
      file.activePart = {track: 1};
      file.parts = [file.activePart];
      file.manifest = {score: {kind: 'gp', path: 'score/source.gp5'}};
      const data = Uint8Array.from(bytes);
      const read = raw => {
        file.checkedBytes = async () => raw.buffer;
        return file.followNotes();
      };
      const noBreak = await read(data.slice(0, -1)), truncated = await read(data.slice(0, -6));
      new DataView(data.buffer).setInt32(31, 2147483647, true);
      return [noBreak, truncated, await read(data)];
    }""", list(data))
    assert outcomes == [[[{"at": 0, "notes": [65]}]], None, None]


def test_non_pitched_parts_do_not_create_target_attacks(page):
    def percussion(song):
        song.tracks[0].isPercussionTrack = True

    def silent(song):
        voice = song.tracks[0].measures[0].voices[0]
        voice.beats[0].status = gp.BeatStatus.rest
        voice.beats[0].notes.clear()

    for configure in (percussion, silent):
        data = gp_song(io.BytesIO(), count=1, configure=configure).getvalue()
        assert page.evaluate("b => gpFollowNotes(Uint8Array.from(b), 1)", list(data)) is None
