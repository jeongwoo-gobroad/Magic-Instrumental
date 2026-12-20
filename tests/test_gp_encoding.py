# SPDX-License-Identifier: GPL-3.0-only
"""Encoding, format and cache checks on actual, authored GP binaries."""

import json
from pathlib import Path

import pytest
from defusedxml import ElementTree as XML

from practice_player.cli import parser
from practice_player.config import Paths
from practice_player.guitar.gp_collection import prepare_all_gp, prepare_collection
from practice_player.guitar.gp_encoding import GPEncodingError, GPFormatError, read_source
from practice_player.guitar.gp_render import prepare_gp
from practice_player.guitar.guitar_pro import list_tracks, read_gp
from practice_player.scores.score import ScoreTimeline
from practice_player.scores.score_analysis import analyze_score
from tests.test_guitar_pro import gp_song


@pytest.mark.parametrize("version", [(3, 0, 0), (4, 0, 6), (5, 1, 0)])
@pytest.mark.parametrize("codec,name", [
    ("utf-8", "歌と기타"), ("cp932", "テスト"), ("cp949", "베이스"), ("cp1252", "Guitár"),
])
def test_real_gp_names_and_titles_round_trip(tmp_path, version, codec, name):
    def configure(song):
        song.title = name
        song.tracks[0].name = name

    path = gp_song(tmp_path / f"score.GP{version[0]}", version=version,
                   configure=configure, encoding=codec)
    original = path.read_bytes()
    data, info = read_gp(path)
    assert info["encoding"] == codec
    assert info["track_name"] == list_tracks(path)[0]["name"] == name
    assert XML.fromstring(data).findtext("work/work-title") == name
    assert path.read_bytes() == original


@pytest.mark.parametrize("encoding,name", [
    ("cp932", "猫"), ("cp932", "ｷﾞﾀｰ"), ("cp932", "ﾍﾞｰｽ"), ("cp1252", "Cœur"),
    ("cp949", "보컬"), ("cp949", "반주"), ("cp949", "꿈"), ("cp932", "君"), ("cp932", "山"),
])
def test_short_ambiguous_part_labels(tmp_path, encoding, name):
    source = gp_song(tmp_path / "part.gp5", encoding=encoding,
                     configure=lambda s: setattr(s.tracks[0], "name", name))
    assert list_tracks(source)[0]["name"] == name


def test_invalid_text_wrapped_inside_track_is_not_a_binary_error(tmp_path):
    source = gp_song(tmp_path / "malformed.gp5",
                     configure=lambda s: setattr(s.tracks[0], "name", "BAD"))
    source.write_bytes(source.read_bytes().replace(b"BAD", b"ab\x81"))
    with pytest.raises(GPEncodingError, match="인코딩.*UTF-8.*CP932.*CP949.*CP1252"):
        read_gp(source)
    with pytest.raises(GPEncodingError, match="CP932"):
        list_tracks(source, encoding="cp932")
    with pytest.raises(GPEncodingError, match="인코딩"):
        read_source(source, "unknown")


def test_truncated_multibyte_title_is_a_structural_error(tmp_path):
    title = "テスト・ギター"
    source = gp_song(tmp_path / "short.gp5", encoding="cp932",
                     configure=lambda s: setattr(s, "title", title))
    data = source.read_bytes()
    source.write_bytes(data[:data.index(title.encode("cp932")) + 7])
    with pytest.raises(GPFormatError, match="구조.*손상"):
        read_source(source)


def test_truncation_and_extension_checked_before_cache(tmp_path):
    source = gp_song(tmp_path / "study.gp5")
    assert read_source(source).encoding == "utf-8"
    paths = Paths(tmp_path)
    prepare_gp(source, paths)
    renamed = source.with_suffix(".gp4")
    renamed.write_bytes(source.read_bytes())
    with pytest.raises(GPFormatError, match="확장자.*헤더"):
        prepare_gp(renamed, paths)
    source.write_bytes(source.read_bytes()[:80])
    with pytest.raises(GPFormatError, match="구조.*손상"):
        list_tracks(source)
    for header in (b"", b"not a file", b"\x04test" + bytes(26)):
        source.write_bytes(header)
        with pytest.raises(GPFormatError, match="헤더"):
            read_gp(source)


def test_manual_encoding_separates_display_conversion_and_all_parts(tmp_path, tone):
    paths = Paths(tmp_path)
    paths.create()
    source = gp_song(paths.score_targets / "ambiguous.gp5", encoding="cp949",
                     configure=lambda s: setattr(s.tracks[0], "name", "기타"))
    first, = prepare_all_gp(source, paths)
    assert first["metadata"]["track_name"] == "기타"
    assert first["signature"]["encoding"] == "cp949"
    assert prepare_gp(source, paths, encoding="cp949")["cached"]
    other = prepare_gp(source, paths, encoding="cp932")
    assert other["metadata"]["track_name"] != "기타"
    assert other["pdf"] != first["pdf"] and not other["cached"]
    assert prepare_gp(source, paths, encoding="cp932")["cached"]
    assert prepare_gp(source, paths)["pdf"] == first["pdf"]
    display = {k: other[k] for k in ("pdf", "layout", "source", "signature")}
    pdf = Path(other["pdf"])
    path = analyze_score(tone, pdf, paths, musicxml=source, gp_display=display, mode="tempo")
    plan = ScoreTimeline.load(path)
    assert plan.data["notation_source"]["encoding"] == "cp932"
    assert "cp932" in Path(plan.data["musicxml_path"]).name
    part, = prepare_collection(path, paths)
    assert part["prepared"]["signature"] == display["signature"]
    with pytest.raises(ValueError, match="인코딩"):
        analyze_score(tone, pdf, paths, musicxml=source, gp_display=display, gp_encoding="cp949")
    # A paired PDF can keep the same bytes while changing character sets.
    paired = analyze_score(tone, pdf, paths, musicxml=source, mode="tempo", gp_encoding="cp949")
    original = json.loads(paired.read_text(encoding="utf-8"))
    alternate = analyze_score(tone, pdf, paths, musicxml=source, mode="tempo", gp_encoding="cp932")
    assert paired != alternate
    assert original["musicxml_path"] != ScoreTimeline.load(alternate).data["musicxml_path"]
    assert json.loads(paired.read_text(encoding="utf-8")) == original


def test_cli_gp_encoding_choices():
    for args in (["gp-prepare"], ["score-analyze", "--audio", "demo.wav"]):
        command = [*args, "--gp", "test.gp5"]
        assert parser().parse_args(command).gp_encoding == "auto"
        assert parser().parse_args([*command, "--gp-encoding", "CP932"]).gp_encoding == "cp932"
