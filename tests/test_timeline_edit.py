# SPDX-License-Identifier: GPL-3.0-only
import json
import zipfile
from copy import deepcopy
from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication, QDialog, QDialogButtonBox, QDoubleSpinBox

from practice_player.annotation_archive import rewrite_magic
from practice_player.cache import hash_file
from practice_player.magic_import import import_magic, load_imported
from practice_player.score import ScoreTimeline
from practice_player.score_gui import ScorePanel
from practice_player.timeline_edit import (
    apply_common,
    common_timing,
    corrected,
    read_draft,
)
from practice_player.timeline_gui import TimelineEditor
from tests.test_annotations import ink
from tests.test_magic_import import make_package, workspace


def timeline():
    return {
        "version": 1, "page_count": 1, "offset": .5, "end": 12,
        "cues": [{"start": i * 2, "page": 0, "measure": str(i % 3 + 1),
                  "source_index": i % 3, "visit": i // 3 + 1} for i in range(6)],
    }


@pytest.mark.parametrize("first,last", [(0, 0), (1, 3), (5, 5)])
@pytest.mark.parametrize("close_gap", [False, True])
def test_skip_preserves_route_and_shifts_only_following_cues(first, last, close_gap):
    original = timeline()
    edited = corrected(original, first, last, skip=True, close_gap=close_gap)
    kept = [i for i in range(6) if not first <= i <= last]
    gap = 2 * (last - first + 1) if close_gap else 0
    assert [c["start"] for c in edited["cues"]] == [
        i * 2 - (gap if i > last else 0) for i in kept]
    assert edited["end"] == 12 - gap
    assert apply_common(original, common_timing(edited)) == edited
    assert original == timeline()


def test_shift_single_range_tail_and_negative_first_start():
    original = timeline()
    for first, last in [(1, 1), (2, 4), (3, 5), (0, 5)]:
        edited = corrected(original, first, last, shift=-.5)
        for i, cue in enumerate(edited["cues"]):
            expected = i * 2 + .5 - (.5 if first <= i <= last else 0)
            assert cue["start"] + edited["offset"] == expected
        assert edited["end"] + edited["offset"] == 12.5 - (.5 if last == 5 else 0)
    with pytest.raises(ValueError, match="겹칩니다"):
        corrected(original, 2, 2, shift=-2)
    with pytest.raises(ValueError):
        corrected(original, 0, 5, skip=True)
    with pytest.raises(ValueError):
        corrected(original, 4, 1, shift=1)
    assert original == timeline()


@pytest.mark.parametrize("gp", [False, True])
@pytest.mark.parametrize("version", [1, 3, 4])
def test_imported_edit_roundtrip_preserves_media_and_inventory(tmp_path, gp, version):
    app = QApplication.instance() or QApplication([])
    source = make_package(tmp_path / "input", gp=gp, version=version)
    paths = workspace(tmp_path / "reader")
    imported = import_magic(source, paths)
    bundle = load_imported(Path(imported["bundle_path"]))
    originals = {p["timeline"]: Path(p["timeline"]).read_bytes() for p in bundle["parts"]}
    source_hash = hash_file(source)
    panel = ScorePanel(paths)
    panel.bind_portable(bundle)
    panel.show()
    app.processEvents()
    try:
        assert panel.review.isEnabled() and panel.review.isVisible()
        before = deepcopy(panel.timeline.data)
        changed = corrected(before, 0, 0, skip=True)
        changed["offset"] = -.02
        panel.save_timeline(changed)
        for part in bundle["parts"]:
            panel.open_portable_part(part["track"])
            assert len(panel.timeline.cues) == 1
            assert panel.timeline.cues[0]["visit"] == 2
            assert panel.timeline.starts == [0]
            assert panel.timeline.data["offset"] == -.02
            assert panel.timeline.scroll_at(.001) is not None
        assert load_imported(Path(imported["bundle_path"])) == bundle
        panel.bind_portable(bundle)
        assert len(panel.timeline.cues) == 1
        target = tmp_path / "edited.magic"
        rewrite_magic({"archive": str(source), "archive_sha256": source_hash,
                       "output": str(target), "annotations": ink(bundle["default_part"]),
                       "timing": read_draft(paths, bundle)})
        restored = load_imported(Path(import_magic(target, paths)["bundle_path"]))
        for part in restored["parts"]:
            plan = ScoreTimeline.load(Path(part["timeline"]))
            assert len(plan.cues) == 1 and plan.cues[0]["visit"] == 2
            assert plan.data["offset"] == -.02 and plan.end == .05
        with zipfile.ZipFile(source) as a, zipfile.ZipFile(target) as b:
            manifest = json.loads(a.read("manifest.json"))
            timings = {manifest["timeline"]} | {p["timeline"] for p in manifest.get("parts", [])}
            assert all(a.read(n) == b.read(n) for n in a.namelist()
                       if n not in timings | {"manifest.json"})
        assert hash_file(source) == source_hash
        assert all(Path(p).read_bytes() == raw for p, raw in originals.items())
    finally:
        panel.close()
        app.processEvents()


def test_dialog_skip_undo_cancel_nested_seconds_and_commit(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    source = make_package(tmp_path / "input", gp=True)
    paths = workspace(tmp_path / "reader")
    bundle = load_imported(Path(import_magic(source, paths)["bundle_path"]))
    panel = ScorePanel(paths)
    panel.bind_portable(bundle)
    try:
        dialog = TimelineEditor(panel)
        assert dialog.unit.currentData() == "measure"
        assert dialog.action.currentData() == "skip"
        dialog.apply.click()
        assert len(dialog.data["cues"]) == 1 and len(panel.timeline.cues) == 2
        dialog.undo.click()
        assert len(dialog.data["cues"]) == 2
        dialog.apply.click()
        dialog.reject()
        assert read_draft(paths, bundle) is None
        dialog = TimelineEditor(panel)

        def seconds(submenu):
            submenu.findChild(QDoubleSpinBox, "score_start_offset").setValue(.25)
            submenu.findChild(QDialogButtonBox).button(QDialogButtonBox.StandardButton.Save).click()

        monkeypatch.setattr(QDialog, "exec", seconds)
        dialog.advanced()
        assert dialog.data["offset"] == .25 and panel.timeline.data["offset"] == .01
        dialog.apply.click()
        dialog.save()
        assert panel.timeline.data["offset"] == .25 and len(panel.timeline.cues) == 1
    finally:
        panel.close()
        app.processEvents()


@pytest.mark.parametrize("kind", ["gp", "pdf"])
def test_source_skip_survives_normal_export(tmp_path, kind):
    from practice_player.magic_bundle import export_magic
    from tests.test_magic_bundle import portable_study

    request, _, paths = portable_study(tmp_path, kind)
    target = Path(request["timeline"])
    plan = ScoreTimeline.load(target)
    ScoreTimeline(corrected(plan.data, 2, 3, skip=True)).save(target)
    bundle = load_imported(Path(import_magic(export_magic(request), paths)["bundle_path"]))
    for part in bundle["parts"]:
        saved = ScoreTimeline.load(Path(part["timeline"]))
        assert saved.starts == [0, 2, 4, 6, 8, 10]
        assert [c["source_index"] for c in saved.cues] == [0, 1, 4, 5, 6, 7]
        assert saved.end == 12
