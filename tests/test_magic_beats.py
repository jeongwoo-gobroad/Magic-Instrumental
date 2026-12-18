# SPDX-License-Identifier: GPL-3.0-only
"""Portable quarter-note counts, legacy timing and all-part consistency."""

import json
import zipfile
from hashlib import sha256
from pathlib import Path

import pytest

from practice_player import gp_collection
from practice_player.magic_bundle import export_magic
from practice_player.magic_import import import_magic, load_imported
from practice_player.score import ScoreTimeline
from practice_player.score_analysis import analyze_score
from practice_player.timeline_edit import fixed_tempo
from tests.test_magic_bundle import portable_study
from tests.test_magic_import import change_package, make_package, workspace
from tests.test_pdf_progression import repeated_score
from tests.test_pdf_progression import study as study


def test_pdf_export_keeps_pickup_and_repeated_beats_for_retiming(study):
    audio, pdf, paths = study
    repeated_score(pdf)
    timeline = analyze_score(*study, mode="duration", lead_in=0.5, start_offset=-0.125)
    output = export_magic({
        "root": str(paths.root), "audio": str(audio), "instrumental": str(audio),
        "pdf": str(pdf), "timeline": str(timeline), "audio_format": "wav",
        "output": str(paths.root / "pickup.magic"),
    })
    bundle = load_imported(import_magic(output, paths)["bundle_path"])
    plan = ScoreTimeline.load(Path(bundle["parts"][0]["timeline"]))
    assert [cue["beats"] for cue in plan.cues] == [1] + [4] * 8
    assert [cue["visit"] for cue in plan.cues] == [1, 1, 1, 1, 2, 2, 2, 1, 1]
    assert not any("beat" in cue for cue in plan.cues)
    changed = fixed_tempo(plan.data, bpm=120, lead_in=0.5, beats=6, unit=8)
    assert ScoreTimeline(changed).starts == [0.5, 1, 3, 5, 7, 9, 11, 13, 15]
    assert changed["end"] == 17 and changed["offset"] == -0.125


def test_gp_export_rebuilds_old_collection_with_beats_for_every_part(tmp_path, monkeypatch):
    request, _, paths = portable_study(tmp_path)
    timing = gp_collection.portable_timing

    def legacy(*args, **kwargs):
        result = timing(*args, **kwargs)
        for cue in result["cues"]:
            cue.pop("beats")
        return result

    with monkeypatch.context() as old:
        old.setattr(gp_collection, "COLLECTION_VERSION", 2)
        old.setattr(gp_collection, "portable_timing", legacy)
        parts = gp_collection.prepare_collection(request["timeline"], paths)
    previous = {part["timing"]: part["timing"].read_bytes() for part in parts}
    output = export_magic(request)
    bundle = load_imported(import_magic(output, paths)["bundle_path"])
    assert len(bundle["parts"]) == 2
    for part in bundle["parts"]:
        plan = ScoreTimeline.load(Path(part["timeline"]))
        assert [cue["beats"] for cue in plan.cues] == [4] * 8
    assert all(path.read_bytes() == data for path, data in previous.items())


def test_legacy_archive_keeps_original_timing_digest_and_meter_fallback(tmp_path):
    archive = make_package(tmp_path / "old", gp=True)
    paths = workspace(tmp_path)
    with zipfile.ZipFile(archive) as source:
        timing = json.loads(source.read("timeline.json"))
    common = {
        "offset": timing["offset"], "end": timing["end"],
        "cues": [{k: cue[k] for k in ("start", "source_index", "measure", "visit")}
                 for cue in timing["cues"]],
    }
    raw = json.dumps(common, sort_keys=True, separators=(",", ":")).encode()
    bundle = load_imported(import_magic(archive, paths)["bundle_path"])
    assert bundle["portable_timing_sha256"] == sha256(raw).hexdigest()
    assert import_magic(archive, paths)["cached"]
    for part in bundle["parts"]:
        plan = ScoreTimeline.load(Path(part["timeline"]))
        assert all("beats" not in cue for cue in plan.cues)
        changed = fixed_tempo(plan.data, bpm=120, lead_in=0, beats=3, unit=8)
        assert ScoreTimeline(changed).starts == [0, 0.75] and changed["end"] == 1.5


def set_beats(files, name, values):
    timing = json.loads(files[name])
    for cue, value in zip(timing["cues"], values):
        cue["beats"] = value
    files[name] = json.dumps(timing).encode()


@pytest.mark.parametrize("counts", [
    [4], [4, None], [True, 4], [4, "3"], [4, 0], [-1, 4], [128.1, 4],
    [4, float("nan")], [4, float("inf")],
])
def test_partial_or_invalid_beats_rejected_before_cache_publication(tmp_path, counts):
    archive = make_package(tmp_path / "invalid")
    change_package(archive, payload_change=lambda files: set_beats(files, "timeline.json", counts))
    paths = workspace(tmp_path)
    with pytest.raises(ValueError):
        import_magic(archive, paths)
    assert not list(paths.audio_cache.rglob("bundle.json"))


@pytest.mark.parametrize("other", [[], [0.125, 4], [0.125, 128]])
def test_every_gp_part_must_share_the_same_optional_counts(tmp_path, other):
    archive = make_package(tmp_path / "gp", gp=True)

    def change(files):
        set_beats(files, "timeline.json", [0.125, 128])
        set_beats(files, "parts/01/timeline.json", other)

    change_package(archive, payload_change=change)
    paths = workspace(tmp_path)
    if other != [0.125, 128]:
        with pytest.raises(ValueError, match="파트"):
            import_magic(archive, paths)
        return
    bundle = load_imported(import_magic(archive, paths)["bundle_path"])
    for part in bundle["parts"]:
        plan = ScoreTimeline.load(Path(part["timeline"]))
        assert [cue["beats"] for cue in plan.cues] == other
