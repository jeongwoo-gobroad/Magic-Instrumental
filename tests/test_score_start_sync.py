# SPDX-License-Identifier: GPL-3.0-only
import json
import zipfile
from pathlib import Path

import pytest
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QLabel,
    QPushButton,
    QTableWidget,
)

from practice_player.desktop.score_gui import ScorePanel
from practice_player.guitar import gp_render
from practice_player.guitar.gp_collection import recover_gp_timeline
from practice_player.portable.magic_bundle import export_magic
from practice_player.portable.magic_import import import_magic, load_imported
from practice_player.scores.score import ScoreTimeline, load_last_timeline
from practice_player.scores.score_layout import analyze_scroll
from practice_player.scores.score_view import view_profile
from practice_player.scores.timeline_edit import corrected
from practice_player.separation.cache import hash_file
from tests.test_magic_bundle import portable_study
from tests.test_region_loop import loop_window, wait_until  # noqa: F401


def test_reviewed_gp_display_upgrade_keeps_timing_and_all_part_export(tmp_path, monkeypatch):
    with monkeypatch.context() as old:
        old.setattr(gp_render, "RENDER_VERSION", 5)
        request, previous, paths = portable_study(tmp_path)
    original = Path(request["timeline"])
    plan = ScoreTimeline.load(original)
    audio = Path(request["audio"])
    digest = hash_file(audio)
    monkeypatch.setattr(gp_render, "RENDER_VERSION", 6)
    current = gp_render.prepare_gp(previous["source"], paths, 2)
    pdf = Path(current["pdf"])
    assert hash_file(pdf) != plan.data["pdf_sha256"]
    assert recover_gp_timeline(current, paths, digest) is None  # No review yet.
    edited = corrected(plan.data, 2, 2, skip=True)
    edited = corrected(edited, 3, 6, shift=0.35)
    edited["offset"] = -0.275
    ScoreTimeline(edited).save(original)
    before = original.read_bytes()
    assert recover_gp_timeline(current, paths, "0" * 64) is None
    other = gp_render.prepare_gp(previous["source"], paths, 1)
    assert recover_gp_timeline(other, paths, digest) is None
    alternate = gp_render.prepare_gp(previous["source"], paths, 2, encoding="cp932")
    assert recover_gp_timeline(alternate, paths, digest) is None
    display = Path(previous["layout"])
    saved = display.read_bytes()
    changed = json.loads(saved)
    changed["bars"]["0"]["left"] += 0.001
    display.write_text(json.dumps(changed), encoding="utf-8")
    assert recover_gp_timeline(current, paths, digest) is None
    display.write_bytes(saved)
    xml = Path(previous["pdf"]).with_name("score.musicxml")
    notation = xml.read_bytes()
    xml.write_bytes(notation + b" ")
    assert recover_gp_timeline(current, paths, digest) is None
    xml.write_bytes(notation)
    assert load_last_timeline(pdf, paths, digest) is None
    restored = recover_gp_timeline(current, paths, digest)
    path, copy = load_last_timeline(pdf, paths, digest)
    assert path.resolve() == restored.resolve() != original.resolve()
    for key in ("offset", "cues", "end", "reviewed", "reviewed_source_route", "scroll"):
        assert copy.data[key] == edited[key]
    new_view = analyze_scroll(audio, pdf, paths, path, view_profile("page", 820, 600))
    assert recover_gp_timeline(current, paths, digest) is None
    assert load_last_timeline(pdf, paths, digest)[0] == new_view
    output = export_magic({**request, "pdf": str(pdf), "timeline": str(new_view)})
    with zipfile.ZipFile(output) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        assert len(manifest["parts"]) == 2
        for part in manifest["parts"]:
            timing = json.loads(archive.read(part["timeline"]))
            assert [cue["start"] for cue in timing["cues"]] == copy.starts
            assert timing["end"] == copy.end and timing["offset"] == -0.275
    assert original.read_bytes() == before


@pytest.mark.parametrize("offset", [2.125, -0.375])
@pytest.mark.parametrize("kind", ["gp", "pdf"])
def test_start_sync_dialog_and_archive_roundtrip(tmp_path, monkeypatch, offset, kind):
    app = QApplication.instance() or QApplication([])
    request, _, paths = portable_study(tmp_path, kind)
    panel = ScorePanel(paths)
    panel.bind_track(Path(request["audio"]), hash_file(Path(request["audio"])))
    panel.open_pdf(Path(request["pdf"]))
    panel.load_timeline(Path(request["timeline"]))
    before = panel.timeline.data.copy()
    seeks = []
    panel.seek_requested.connect(seeks.append)

    def edit(dialog):
        control = dialog.findChild(QDoubleSpinBox, "score_start_offset")
        assert control.singleStep() == 0.01 and control.decimals() == 3
        control.setValue(offset)
        preview = dialog.findChild(QLabel, "score_start_preview")
        assert f"{before['cues'][0]['start'] + offset:.3f}" in preview.text()
        dialog.findChild(QTableWidget).cellDoubleClicked.emit(0, 4)
        buttons = dialog.findChild(QDialogButtonBox)
        buttons.button(QDialogButtonBox.StandardButton.Save).click()

    monkeypatch.setattr(QDialog, "exec", edit)
    try:
        panel.edit_timeline_seconds()
        saved = ScoreTimeline.load(Path(request["timeline"]))
        assert saved.data["offset"] == offset
        assert saved.cues == before["cues"] and saved.end == before["end"]
        assert seeks == [max(0, round((saved.starts[0] + offset) * 1000))]
        assert saved.index_at(saved.starts[1] + offset + 0.001, offset) == 1
        output = export_magic(request)
        with zipfile.ZipFile(output) as archive:
            manifest = json.loads(archive.read("manifest.json"))
            names = {manifest["timeline"]}
            names.update(p["timeline"] for p in manifest.get("parts", []))
            for name in names:
                timing = json.loads(archive.read(name))
                assert timing["offset"] == offset
                assert timing["end"] == saved.end
                assert [c["start"] for c in timing["cues"]] == saved.starts
        imported = import_magic(output, paths)
        bundle = load_imported(Path(imported["bundle_path"]))
        for part in bundle["parts"]:
            restored = ScoreTimeline.load(Path(part["timeline"]))
            assert restored.data["offset"] == offset
            assert restored.starts == saved.starts
            assert restored.index_at(restored.starts[1] + offset + 0.001, offset) == 1

        def cancel(dialog):
            control = dialog.findChild(QDoubleSpinBox, "score_start_offset")
            assert control.value() == offset
            dialog.findChild(QPushButton, "reset_score_start_offset").click()
            assert control.value() == 0
            dialog.reject()

        monkeypatch.setattr(QDialog, "exec", cancel)
        panel.edit_timeline_seconds()
        assert ScoreTimeline.load(Path(request["timeline"])).data["offset"] == offset
    finally:
        panel.close()
        app.processEvents()


@pytest.mark.parametrize("count", [False, True])
@pytest.mark.parametrize("offset", [0.75, 1.333, 2.125, 5.0])
def test_delayed_score_still_starts_audio(loop_window, monkeypatch, count, offset):  # noqa: F811
    app, window, path = loop_window
    window.count_in.enabled.setChecked(count)
    window.count_in.bars.setValue(2)
    window.metronome.bpm.setValue(180)
    window.metronome.origin.setValue(offset)

    def edit(dialog):
        dialog.findChild(QDoubleSpinBox, "score_start_offset").setValue(offset)
        dialog.findChild(QDialogButtonBox).button(QDialogButtonBox.StandardButton.Save).click()

    monkeypatch.setattr(QDialog, "exec", edit)
    window.score_panel.edit_timeline_seconds()
    assert ScoreTimeline.load(path).data["offset"] == offset
    window.seek_to(0)
    window.play_button.click()
    wait_until(app, lambda: window.player.isPlaying() and window.player.position() > 100,
               timeout=8)
    assert window.player.position() < offset * 1000
    assert window.score_panel.current_index is None
    if offset < 3:
        wait_until(app, lambda: window.player.position() > (offset + 0.2) * 1000,
                   timeout=4)
        assert window.score_panel.current_index is not None
    window.play_button.click()
    assert not window.player.isPlaying()
