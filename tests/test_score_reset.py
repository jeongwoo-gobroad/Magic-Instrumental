# SPDX-License-Identifier: GPL-3.0-only
"""A score reset keeps the song and original documents, but starts a fresh analysis."""

from pathlib import Path

import pytest
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import QApplication, QMessageBox

from practice_player.config import Paths
from practice_player.desktop.gui import Window
from practice_player.desktop.score_gui import ScorePanel
from practice_player.portable.annotation_archive import project_ink_path, save_ink
from practice_player.portable.magic_import import import_magic, load_imported
from practice_player.runtime.cache_locations import save_cache_locations
from practice_player.scores import score
from practice_player.scores.score_analysis import analyze_score
from practice_player.scores.score_layout import analyze_scroll
from practice_player.scores.score_view import view_profile
from practice_player.separation.cache import hash_file
from tests.test_annotations import ink
from tests.test_gui import wait_until
from tests.test_magic_import import make_package
from tests.test_pdf_only_analysis import estimated_alignment, score_pdf
from tests.test_score import xml_file


@pytest.fixture
def app():
    application = QApplication.instance() or QApplication([])
    yield application
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    application.processEvents()


def click_reset(panel, monkeypatch, *, accept=True):
    prompts = []

    def respond(dialog):
        buttons = {button.text(): button for button in dialog.buttons()}
        prompts.append((
            dialog.text().splitlines()[-1],
            dialog.defaultButton() is buttons["취소"],
            dialog.escapeButton() is buttons["취소"],
            dialog.buttonRole(buttons["악보 초기화"]),
        ))
        buttons["악보 초기화" if accept else "취소"].click()

    with monkeypatch.context() as patch:
        patch.setattr(QMessageBox, "exec", respond)
        panel.reset.click()
    # macOS에서는 창 제목이 비어 있어 본문을 확인한다. 슬롯 밖에서 검사해야 예외도 드러난다.
    assert prompts == [
        ("이 곡의 악보를 초기화할까요?", True, True, QMessageBox.ButtonRole.DestructiveRole),
    ]


def test_reset_clears_preview_controls_and_link_but_keeps_audio(app, tmp_path, tone, monkeypatch):
    paths = Paths(tmp_path / "project")
    paths.create()
    pdf = score_pdf(paths.score_targets / tone.with_suffix(".pdf").name)
    digest = hash_file(tone)
    plan = analyze_score(tone, pdf, paths, mode="pdf")
    ink_path = project_ink_path(paths, pdf)
    save_ink(ink_path, ink())
    saved = {p: p.read_bytes() for p in (tone, pdf, plan, ink_path)}
    window = Window(paths)
    panel = window.score_panel
    try:
        assert not panel.reset.isEnabled()
        window.pending_source = tone
        window.load_result({"instrumental": str(tone), "source_hash": digest, "cached": True})
        wait_until(app, lambda: window.player.isSeekable() and window.region.first.count())
        window.seek_to(625)
        window.region.enabled.setChecked(True)
        assert panel.timeline_path == plan and panel.view.document
        assert window.magic_button.isEnabled() and window.next_measure.isEnabled()
        panel.ink_edit.click()
        assert panel.ink.data == ink()
        window.set_busy(True)
        assert not panel.reset.isEnabled()
        window.set_busy(False)
        assert panel.reset.isEnabled()
        click_reset(panel, monkeypatch, accept=False)
        assert panel.timeline_path == plan and panel.ink_edit.isChecked()
        assert score.matching_score(tone, paths, digest) == pdf
        position = window.player.position()
        click_reset(panel, monkeypatch)
        assert panel.audio == window.output_path == tone and window.player.position() == position
        assert "악보 초기화 완료" in window.status.text()
        assert panel.timeline is panel.timeline_path is panel.pdf is panel.current_index is None
        assert panel.view.document is None and not panel.view.labels and not panel.view.cache
        assert panel.view.highlight_box is None and panel.measure.text() == "—"
        assert not panel.ink_edit.isChecked() and panel.ink.path is None
        assert not panel.ink.data["pages"] and not panel.ink.undo.isEnabled()
        assert not panel.reset.isEnabled() and not panel.analyze.isEnabled()
        assert not window.region.enabled.isChecked() and not window.region.first.count()
        assert not window.next_measure.isEnabled() and not window.magic_button.isEnabled()
        assert window.play_button.isEnabled() and window.export_button.isEnabled()
        assert score.matching_score(tone, paths, digest) is None
        assert score.load_last_timeline(pdf, paths, digest) is None
        panel.bind_track(tone, digest)
        assert panel.pdf is None and not panel.reset.isEnabled()
        panel.refresh.click()
        assert panel.pdf == pdf and panel.timeline is None and panel.ink.data == ink()
        assert all(p.read_bytes() == raw for p, raw in saved.items())
    finally:
        window.close()
        window.deleteLater()


def test_fresh_omr_and_scroll_after_reset_preserve_reviews_and_other_songs(
    tmp_path, tone, monkeypatch,
):
    paths = Paths(tmp_path / "app")
    paths.create()
    paths = save_cache_locations(paths, tmp_path / "audio", tmp_path / "scores")
    pdf = score_pdf(paths.score_targets / "study.pdf")
    digest = hash_file(tone)
    other = paths.targets / "alternate.wav"
    other.write_bytes(tone.read_bytes() + b"\0")
    other_hash = hash_file(other)
    other_plan = analyze_score(other, pdf, paths, mode="pdf")
    score.associate_score(pdf, paths, other_hash)
    calls = []

    def recognized(_pdf, work, _report):
        calls.append(work)
        work.mkdir(parents=True)
        (work / "input.json").write_text('{"method":"pdf-original"}', encoding="utf-8")
        return xml_file(work, [""] * 6)

    monkeypatch.setattr("practice_player.scores.score_analysis.run_omr", recognized)
    monkeypatch.setattr("practice_player.scores.score_analysis.align_audio", estimated_alignment)
    profile = view_profile("width", 760, 540)
    old = analyze_scroll(tone, pdf, paths, analyze_score(tone, pdf, paths), profile)
    before = score.ScoreTimeline.load(old)
    before.data.update(reviewed=True, offset=-0.375)
    before.save(old)
    raw = old.read_bytes()
    assert score.recover_notation_source(pdf, paths, digest) is not None
    score.reset_score(paths, digest)
    score.associate_score(pdf, paths, digest)
    paths = Paths(paths.root)
    assert score.recover_notation_source(pdf, paths, digest) is None
    assert score.matching_score(tone, paths, digest) == pdf
    fresh = analyze_scroll(tone, pdf, paths, analyze_score(tone, pdf, paths), profile)
    assert len(calls) == 2 and fresh != old and fresh.is_relative_to(paths.score_cache)
    selected, plan = score.load_last_timeline(pdf, paths, digest)
    assert selected == fresh and not plan.data["reviewed"] and plan.data["offset"] == 0
    score.reset_score(paths, digest)
    assert score.load_last_timeline(pdf, paths, digest) is None
    assert score.matching_score(other, paths, other_hash) == pdf
    assert score.load_last_timeline(pdf, paths, other_hash)[0] == other_plan
    assert old.read_bytes() == raw


def test_reset_error_cancel_and_broken_link_recovery(app, tmp_path, tone, monkeypatch):
    paths = Paths(tmp_path)
    paths.create()
    pdf = score_pdf(paths.score_targets / "study.pdf")
    digest = hash_file(tone)
    panel = ScorePanel(paths)
    try:
        panel.bind_track(tone, digest)
        panel.open_pdf(pdf)
        link = paths.processed / digest / "score-link.json"
        old = link.read_bytes()
        document = panel.view.document
        with monkeypatch.context() as failure:
            def deny(*_):
                raise PermissionError("read only")

            failure.setattr(score, "atomic_json", deny)
            click_reset(panel, monkeypatch)
            assert "초기화 실패" in panel.status.text()
            assert panel.view.document is document and link.read_bytes() == old
        link.write_text('{"reset_id":"../../other"}', encoding="utf-8")
        panel.bind_track(tone, digest)
        assert panel.reset.isEnabled() and panel.pdf is None
        click_reset(panel, monkeypatch)
        marker = link.read_bytes()
        invalid = paths.score_targets / "invalid.pdf"
        invalid.write_bytes(b"invalid")
        panel.open_pdf(invalid)
        assert panel.pdf is None and link.read_bytes() == marker
        with pytest.raises(ValueError):
            score.reset_score(paths, "../other")
    finally:
        panel.view.clear()
        panel.deleteLater()


def test_portable_score_cannot_be_reset(app, tmp_path):
    paths = Paths(tmp_path / "local")
    paths.create()
    archive = make_package(tmp_path / "package", version=2, gp=True)
    bundle = load_imported(import_magic(archive, paths)["bundle_path"])
    panel = ScorePanel(paths)
    try:
        panel.bind_portable(bundle)
        assert panel.tools.isHidden() and not panel.reset.isEnabled()
        plan = panel.timeline
        panel.reset_score()
        assert panel.timeline is plan
        assert not (paths.processed / bundle["archive_hash"] / "score-link.json").exists()
    finally:
        panel.view.clear()
        panel.deleteLater()


def test_gp_reset_drops_all_part_timing_and_encoding_but_keeps_shared_pdf(
    app, tmp_path, monkeypatch,
):
    from tests.test_magic_bundle import portable_study

    request, prepared, paths = portable_study(tmp_path)
    audio, pdf = Path(request["audio"]), Path(request["pdf"])
    digest, original = hash_file(audio), hash_file(pdf)
    panel = ScorePanel(paths)
    panel.audio, panel.source_hash = audio, digest
    try:
        panel.accept_gp({**prepared, "requested_encoding": "utf-8"})
        assert panel.timeline and panel.parts.currentData() == 2
        click_reset(panel, monkeypatch)
        assert panel.gp_source is panel.gp_info is None and not panel.parts.count()
        assert panel.gp_encoding.currentData() == "auto" and panel.gp_encoding.isHidden()
        requests = []
        panel.gp_prepare_requested.connect(requests.append)
        panel.bind_track(audio, digest)
        assert not requests
        panel.refresh.click()
        assert requests == [{"gp": prepared["source"], "gp-track": 1, "gp-encoding": "auto"}]
        panel.accept_gp(prepared)
        assert panel.pdf == pdf and panel.timeline is None and hash_file(pdf) == original
    finally:
        panel.view.clear()
        panel.deleteLater()
