# SPDX-License-Identifier: GPL-3.0-only
import json
import zipfile
from copy import deepcopy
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
from practice_player.scores.score import ScoreTimeline, load_last_timeline, reset_score
from practice_player.scores.score_analysis import analyze_score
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


@pytest.mark.parametrize("previous_version", [5, 6])
def test_gp_reflow_preserves_reviewed_visits_and_replans_camera(
    tmp_path, monkeypatch, previous_version,
):
    import verovio

    def small_page(renderer, options):
        return set_options(renderer, {**options, "pageWidth": 1300, "pageHeight": 1150})

    # 두 버전의 줄바꿈이 같아도 실제 여러 페이지에서 한 페이지로 옮겨 본다.
    set_options = verovio.toolkit.setOptions
    with monkeypatch.context() as old:
        old.setattr(gp_render, "RENDER_VERSION", previous_version)
        old.setattr(verovio.toolkit, "setOptions", small_page)
        request, previous, paths = portable_study(tmp_path)
    audio, pdf = Path(request["audio"]), Path(request["pdf"])
    digest = hash_file(audio)
    source = Path(previous["source"])
    display = {k: previous[k] for k in ("source", "pdf", "layout", "signature")}
    timing = analyze_score(
        audio, pdf, paths, musicxml=source, gp_track=2, gp_display=display, mode="tempo",
        route_override="1-3,1-8", bpm=160,
    )
    profile = view_profile("width", 860, 650)
    original = analyze_scroll(audio, pdf, paths, timing, profile)
    reviewed = corrected(ScoreTimeline.load(original).data, 1, 1, skip=True)
    reviewed = corrected(reviewed, 3, 5, shift=0.125)
    reviewed["offset"] = -0.2
    monkeypatch.setattr(gp_render, "RENDER_VERSION", 7)
    current = gp_render.prepare_gp(source, paths, 2)
    assert len(previous["page_sizes"]) > len(current["page_sizes"])
    new_pdf = Path(current["pdf"])

    changed_page = deepcopy(reviewed)
    changed_page["cues"][0]["page"] = 1
    changed_page.pop("scroll")
    ScoreTimeline(changed_page).save(original)
    assert recover_gp_timeline(current, paths, digest) is None
    wrong_visit = deepcopy(reviewed)
    wrong_visit["cues"][0]["visit"] = 2
    ScoreTimeline(wrong_visit).save(original)
    assert recover_gp_timeline(current, paths, digest) is None
    assert load_last_timeline(new_pdf, paths, digest) is None

    ScoreTimeline(reviewed).save(original)
    before = original.read_bytes()
    restored = recover_gp_timeline(current, paths, digest)
    path, plan = load_last_timeline(new_pdf, paths, digest)
    assert path.resolve() == restored.resolve()
    assert plan.data["page_count"] == len(current["page_sizes"])
    assert plan.data["scroll"]["page_sizes"] == current["page_sizes"]
    assert plan.data["scroll"]["profile"] == profile
    assert plan.data["signature"]["route"] == "1-3,1-8"
    for key in ("offset", "end", "reviewed", "reviewed_source_route"):
        assert plan.data[key] == reviewed[key]
    for cue, old, frame in zip(
        plan.cues, reviewed["cues"], plan.data["scroll"]["frames"], strict=True,
    ):
        box = current["bars"][cue["source_index"]]
        assert cue == {**old, "page": box["page"]}
        assert plan.data["originals"][cue["source_index"]]["page"] == box["page"]
        assert frame["box"] == {k: box[k] for k in ("left", "top", "right", "bottom")}
    output = export_magic({**request, "pdf": str(new_pdf), "timeline": str(path)})
    with zipfile.ZipFile(output) as archive:
        for part in json.loads(archive.read("manifest.json"))["parts"]:
            timing = json.loads(archive.read(part["timeline"]))
            assert [cue["start"] for cue in timing["cues"]] == plan.starts
            assert timing["offset"] == -0.2
    assert original.read_bytes() == before


def test_gp_upgrade_after_score_reset_never_restores_old_review(tmp_path, monkeypatch):
    with monkeypatch.context() as old:
        old.setattr(gp_render, "RENDER_VERSION", 6)
        request, previous, paths = portable_study(tmp_path)
    timeline = Path(request["timeline"])
    plan = ScoreTimeline.load(timeline)
    plan.data.update(reviewed=True, offset=0.75)
    plan.save(timeline)
    before = timeline.read_bytes()
    digest = hash_file(Path(request["audio"]))
    reset_score(paths, digest)
    monkeypatch.setattr(gp_render, "RENDER_VERSION", 7)
    current = gp_render.prepare_gp(previous["source"], paths, 2)
    assert recover_gp_timeline(current, paths, digest) is None
    assert load_last_timeline(Path(current["pdf"]), paths, digest) is None
    assert timeline.read_bytes() == before


def test_gp_upgrade_respects_latest_review_after_two_upgrades(tmp_path, monkeypatch):
    monkeypatch.setattr(gp_render, "RENDER_VERSION", 5)
    request, first, paths = portable_study(tmp_path)
    digest = hash_file(Path(request["audio"]))
    initial = Path(request["timeline"])
    plan = ScoreTimeline.load(initial)
    plan.data.update(reviewed=True, offset=0.5)
    plan.save(initial)
    monkeypatch.setattr(gp_render, "RENDER_VERSION", 6)
    second = gp_render.prepare_gp(first["source"], paths, 2)
    restored = recover_gp_timeline(second, paths, digest)
    latest = ScoreTimeline.load(restored)
    latest.data.update(reviewed=False, offset=-0.15)
    latest.save(restored)
    monkeypatch.setattr(gp_render, "RENDER_VERSION", 7)
    current = gp_render.prepare_gp(first["source"], paths, 2)
    assert recover_gp_timeline(current, paths, digest) is None
    latest.data["reviewed"] = True
    latest.save(restored)
    migrated = recover_gp_timeline(current, paths, digest)
    assert ScoreTimeline.load(migrated).data["offset"] == -0.15
    assert recover_gp_timeline(current, paths, digest) is None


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
