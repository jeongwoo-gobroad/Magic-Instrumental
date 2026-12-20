# SPDX-License-Identifier: GPL-3.0-only
"""PDF timing with printed measures or a performed MusicXML route."""

import numpy as np
import pytest
import soundfile as sf

from practice_player.config import Paths
from practice_player.scores.score import ScoreTimeline, load_last_timeline
from practice_player.scores.score_analysis import analyze_score
from practice_player.scores.score_layout import analyze_scroll
from practice_player.scores.score_view import view_profile
from practice_player.separation.cache import hash_file
from tests.test_score import xml_file
from tests.test_score_geometry import vector_pdf


@pytest.fixture
def study(tmp_path, monkeypatch):
    paths = Paths(tmp_path)
    paths.create()
    pdf = vector_pdf(
        paths.score_targets / "study.pdf",
        [((900, 600), [(350, [50, 280, 530, 850], [])], [5])] * 2,
    )
    audio = paths.targets / "study.wav"
    sf.write(audio, np.zeros((100_000, 2), dtype=np.int16), 8000)

    def unexpected(*_args, **_kwargs):
        pytest.fail("Duration and printed-bar timing must not run OMR or DTW")

    for name in ("run_omr", "align_audio"):
        monkeypatch.setattr(f"practice_player.scores.score_analysis.{name}", unexpected)
    return audio, pdf, paths


def repeated_score(pdf):
    xml = xml_file(pdf.parent, [
        "", '<barline location="left"><repeat direction="forward"/></barline>', "",
        '<print new-page="yes"/><barline location="right"><repeat direction="backward"/></barline>',
        "", "",
    ])
    # 첫 마디는 한 박짜리 못갖춘마디다. 반복을 펼치면 총 33박이다.
    data = xml.read_text(encoding="utf-8").replace(
        '<measure number="1">', '<measure number="1" implicit="yes">', 1,
    ).replace("<duration>4</duration><type>whole", "<duration>1</duration><type>quarter", 1)
    xml.write_text(data, encoding="utf-8")
    return xml.rename(pdf.with_suffix(".musicxml"))


@pytest.mark.parametrize("with_xml", [False, True])
def test_pdf_mode_switch_carries_sync_to_worker_and_keeps_review(study, monkeypatch, with_xml):
    from PySide6.QtCore import QCoreApplication, QEvent
    from PySide6.QtWidgets import (
        QApplication,
        QCheckBox,
        QComboBox,
        QDialog,
        QDoubleSpinBox,
        QLineEdit,
    )

    from practice_player.cli import main
    from practice_player.desktop.score_gui import ScorePanel

    audio, pdf, paths = study
    if with_xml:
        repeated_score(pdf)
    path = analyze_score(*study, mode="tempo" if with_xml else "pdf", lead_in=0.5)
    plan = ScoreTimeline.load(path)
    plan.data.update(offset=0.15, reviewed=True)
    plan.save(path)
    before = path.read_bytes()
    app = QApplication.instance() or QApplication([])
    panel = ScorePanel(paths)
    panel.audio, panel.source_hash = audio, hash_file(audio)
    requests = []
    panel.analysis_requested.connect(requests.append)

    def accept(dialog):
        reuse = dialog.findChild(QCheckBox, "scoreReuseTiming")
        mode = dialog.findChild(QComboBox, "scoreAlignmentMode")
        bars = dialog.findChild(QCheckBox, "scorePdfBarsOnly")
        bpm = dialog.findChild(QDoubleSpinBox, "scoreBpm")
        lead = dialog.findChild(QDoubleSpinBox, "scoreLeadIn")
        xml = dialog.findChild(QLineEdit, "scoreMusicXML")
        assert dialog.layout().labelForField(mode).text() == "마디 진행"
        assert mode.isEnabled() and mode.currentData() == "tempo" and reuse.isChecked()
        mode.setCurrentIndex(mode.findData("duration"))
        assert not reuse.isChecked() and bars.isEnabled() and bars.isChecked() != with_xml
        assert bpm.isHidden() and lead.isEnabled() and lead.value() == 0.5
        assert xml.isEnabled() == with_xml
        bars.toggle()
        assert xml.isEnabled() != with_xml
        reuse.setChecked(True)
        assert mode.currentData() == "tempo" and bars.isChecked() != with_xml
        reuse.setChecked(False)
        assert bpm.isEnabled() and not bpm.isHidden()
        mode.setCurrentIndex(mode.findData("duration"))
        lead.setValue(1)
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(QDialog, "exec", accept)
    try:
        panel.open_pdf(pdf)
        panel.analysis_options()
        options, = requests
        assert options["mode"] == ("duration" if with_xml else "pdf-duration")
        assert options["start-offset"] == 0.15 and "base-timeline" not in options
        args = ["score-analyze", "--root", str(paths.root)]
        for key, value in options.items():
            if value != "" and value is not False:
                args.extend([f"--{key}", str(value)])
        assert main(args) == 0
        fresh, result = load_last_timeline(pdf, paths, panel.source_hash)
        panel.load_timeline(fresh)
        assert "전체 길이" in panel.status.text()
        assert result.data["offset"] == 0.15 and result.starts[0] == 1
        assert result.end == 12.5 and len(result.cues) == (9 if with_xml else 6)
        assert fresh != path and path.read_bytes() == before
    finally:
        panel.view.clear()
        panel.close()
        panel.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        app.processEvents()


def test_duration_without_notation_fits_printed_bars_and_manual_visits(study):
    settings = dict(mode="duration", lead_in=0.5, start_offset=-0.125,
                    route_override="1-3,1-2,4-6", meter_beats=6, meter_unit=8)
    base = analyze_score(*study, bpm=90, **settings)
    assert base == analyze_score(*study, bpm=148.9, **settings)
    plan = ScoreTimeline.load(base)
    assert plan.data["notation_source"]["method"] == "pdf-geometry"
    assert "xml_sha256" not in plan.data and "analysis_fallback" not in plan.data
    assert plan.data["alignment"]["method"] == "pdf-duration-tempo"
    assert plan.data["alignment"]["bpm"] == pytest.approx(120)
    assert [cue["source_index"] for cue in plan.cues] == [0, 1, 2, 0, 1, 3, 4, 5]
    assert [cue["visit"] for cue in plan.cues] == [1, 1, 1, 2, 2, 1, 1, 1]
    assert all(cue["beats"] == 3 for cue in plan.cues)
    assert plan.starts == [0.5 + 1.5 * i for i in range(8)]
    assert plan.end == 12.5 and plan.data["offset"] == -0.125
    assert plan.measure_range(3, 4, 12.5) == (4875, 7875)
    view = ScoreTimeline.load(analyze_scroll(*study, base, view_profile("page", 640, 420)))
    assert view.cues == plan.cues and view.data["offset"] == -0.125
    assert [f["page"] for f in view.data["scroll"]["frames"]] == [0] * 5 + [1] * 3


@pytest.mark.parametrize("explicit", [True, False])
def test_duration_with_musicxml_weights_pickup_and_repeat_visits(study, explicit):
    audio, pdf, paths = study
    xml = repeated_score(pdf)
    before = hash_file(xml)
    options = dict(mode="duration", lead_in=0.5, start_offset=0.25,
                   musicxml=xml if explicit else None)
    base = analyze_score(*study, bpm=96, **options)
    assert base == analyze_score(*study, bpm=140, **options)
    plan = ScoreTimeline.load(base)
    assert plan.data["xml_sha256"] == before == hash_file(xml)
    assert plan.data["notation_selection"] == ("explicit" if explicit else "matching")
    assert plan.data["alignment"]["method"] == "duration-tempo"
    assert plan.data["alignment"]["bpm"] == pytest.approx(165)
    assert [cue["source_index"] for cue in plan.cues] == [0, 1, 2, 3, 1, 2, 3, 4, 5]
    assert [cue["visit"] for cue in plan.cues] == [1, 1, 1, 1, 2, 2, 2, 1, 1]
    beats = [0, 1, 5, 9, 13, 17, 21, 25, 29]
    assert plan.starts == [round(0.5 + beat * 12 / 33, 4) for beat in beats]
    assert plan.end == 12.5 and plan.data["offset"] == 0.25
    assert plan.index_at(0.749, plan.data["offset"]) is None
    assert plan.index_at(0.750, plan.data["offset"]) == 0
    profile = view_profile("width", 640, 420)
    view = ScoreTimeline.load(analyze_scroll(audio, pdf, paths, base, profile))
    assert view.starts == plan.starts and view.data["offset"] == 0.25
    assert [f["page"] for f in view.data["scroll"]["frames"]] == [0, 0, 0, 1, 0, 0, 1, 1, 1]


@pytest.mark.parametrize("mode,method,interval", [
    ("pdf", "pdf-fixed-tempo", 1.5),
    ("pdf-duration", "pdf-duration-tempo", 2.0),
])
def test_explicit_bar_modes_bypass_matching_xml(study, monkeypatch, mode, method, interval):
    xml = repeated_score(study[1])
    before = hash_file(xml)

    def unexpected(*_args, **_kwargs):
        pytest.fail("Explicit printed-bar modes must bypass matching notation")

    for name in ("matching_musicxml", "parse_notation"):
        monkeypatch.setattr(f"practice_player.scores.score_analysis.{name}", unexpected)
    base = analyze_score(*study, mode=mode, bpm=120, lead_in=0.5, meter_beats=3, start_offset=-0.25)
    plan = ScoreTimeline.load(base)
    assert plan.data["notation_source"]["method"] == "pdf-geometry"
    assert plan.data["alignment"]["method"] == method
    assert plan.starts == [0.5 + interval * i for i in range(6)]
    assert plan.end == 0.5 + 6 * interval and plan.data["offset"] == -0.25
    with pytest.raises(ValueError, match="PDF"):
        analyze_score(*study, mode=mode, musicxml=xml)
    assert hash_file(xml) == before


@pytest.mark.parametrize("mode", ["pdf", "pdf-duration", "duration"])
def test_pdf_new_sync_preserves_previous_review_and_rejects_stale_offset(study, mode):
    if mode == "duration":
        repeated_score(study[1])
    original = analyze_score(*study, mode=mode, start_offset=-0.25)
    plan = ScoreTimeline.load(original)
    plan.data.update(reviewed=True, offset=0.75)
    plan.cues[1]["start"] += 0.1
    plan.save(original)
    before = original.read_bytes()
    fresh = analyze_score(*study, mode=mode, start_offset=-0.25)
    assert fresh != original and ScoreTimeline.load(fresh).data["offset"] == -0.25
    reset = analyze_score(*study, mode=mode, start_offset=0.0)
    assert ScoreTimeline.load(reset).data["offset"] == 0
    assert original.read_bytes() == before


@pytest.mark.parametrize("settings", [
    {"lead_in": 12.5}, {"lead_in": 13}, {"meter_unit": 3}, {"meter_beats": 0},
    {"start_offset": float("nan")}, {"start_offset": -3601}, {"route_override": "1-7"},
])
def test_invalid_duration_keeps_last_timeline(study, settings):
    audio, pdf, paths = study
    previous = analyze_score(*study, mode="pdf")
    before = previous.read_bytes()
    with pytest.raises(ValueError):
        analyze_score(*study, mode="duration", **settings)
    assert load_last_timeline(pdf, paths, hash_file(audio))[0] == previous
    assert previous.read_bytes() == before


@pytest.mark.parametrize("mode", ["tempo", "pdf", "duration", "pdf-duration"])
def test_pdf_coda_precedes_fixed_or_duration_timing(study, mode, monkeypatch):
    audio, pdf, paths = study
    vector_pdf(pdf, [
        ((700, 500), [(250, [40, 240, 440, 640], [(245, "Segno"), (560, "To Coda")])], [5]),
        ((700, 500), [(250, [40, 240, 440, 640], [(125, "D.S. al Coda"), (245, "Coda")])], [5]),
    ])
    original = pdf.read_bytes()
    if mode == "tempo":
        def no_notes(*args):
            raise RuntimeError("No reliable notes in this fixture")
        monkeypatch.setattr("practice_player.scores.score_analysis.run_omr", no_notes)
    options = dict(mode=mode, bpm=90, meter_beats=6, meter_unit=8, lead_in=0.5, start_offset=-0.15)
    base = analyze_score(*study, **options)
    assert analyze_score(*study, **options) == base
    view = analyze_scroll(audio, pdf, paths, base, view_profile("page", 640, 420))
    plan = ScoreTimeline.load(view)
    step = 1.5 if "duration" in mode else 2
    assert plan.data["signature"]["mode"] == mode
    assert plan.data["alignment"]["route_source"] == "pdf-symbols"
    assert [c["source_index"] for c in plan.cues] == [0, 1, 2, 3, 1, 2, 4, 5]
    assert [c["visit"] for c in plan.cues] == [1, 1, 1, 1, 2, 2, 1, 1]
    assert plan.starts == [0.5 + step * i for i in range(8)]
    assert plan.end == 0.5 + 8 * step
    assert plan.index_at(0.35 + 6 * step, plan.data["offset"]) == 6
    assert [f["page"] for f in plan.data["scroll"]["frames"]] == [0, 0, 0, 1, 0, 0, 1, 1]
    assert pdf.read_bytes() == original


def test_partial_pdf_jump_is_visible_and_manual_route_wins(study):
    _, pdf, _ = study
    vector_pdf(pdf, [
        ((700, 500), [(250, [40, 240, 440, 640], [(470, "D.S. al Coda")])], [5]),
    ])
    path = analyze_score(*study, mode="pdf")
    plan = ScoreTimeline.load(path)
    assert plan.data["alignment"]["route_review"]
    assert "보정 필요" in plan.data["warnings"][0]
    assert [c["source_index"] for c in plan.cues] == [0, 1, 2]
    manual = ScoreTimeline.load(analyze_score(*study, mode="pdf", route_override="1-2,1-3"))
    assert manual.data["alignment"]["route_source"] == "manual"
    assert [c["source_index"] for c in manual.cues] == [0, 1, 0, 1, 2]


@pytest.mark.parametrize("old,reviewed,keep", [(False, False, True), (True, False, False),
                                               (True, True, True)])
def test_previous_linear_timing_does_not_hide_navigation(study, monkeypatch, old, reviewed, keep):
    from PySide6.QtWidgets import QApplication, QCheckBox, QComboBox, QDialog

    from practice_player.desktop.score_gui import ScorePanel

    audio, pdf, paths = study
    path = analyze_score(*study, mode="pdf")
    plan = ScoreTimeline.load(path)
    if old:
        plan.data["signature"].pop("pdf_symbols")
    plan.data["reviewed"] = reviewed
    plan.save(path)
    before = path.read_bytes()
    app = QApplication.instance() or QApplication([])
    panel = ScorePanel(paths)
    panel.audio, panel.source_hash = audio, hash_file(audio)

    def inspect(dialog):
        reuse = dialog.findChild(QCheckBox, "scoreReuseTiming")
        assert reuse.isChecked() == keep
        assert dialog.findChild(QComboBox, "scoreAlignmentMode").currentData() == "tempo"
        assert dialog.findChild(QCheckBox, "scorePdfBarsOnly").isChecked() == keep
        return QDialog.DialogCode.Rejected

    monkeypatch.setattr(QDialog, "exec", inspect)
    try:
        panel.open_pdf(pdf)
        panel.analysis_options()
        assert path.read_bytes() == before
    finally:
        panel.view.clear()
        panel.close()
        app.processEvents()


def test_new_pdf_bpm_uses_notation_by_default_and_can_opt_into_pdf_signs(study, monkeypatch):
    from PySide6.QtWidgets import QApplication, QCheckBox, QComboBox, QDialog, QLineEdit

    from practice_player.desktop.score_gui import ScorePanel

    audio, pdf, paths = study
    app = QApplication.instance() or QApplication([])
    panel = ScorePanel(paths)
    panel.audio, panel.source_hash = audio, hash_file(audio)
    requests = []
    panel.analysis_requested.connect(requests.append)

    def inspect(dialog):
        mode = dialog.findChild(QComboBox, "scoreAlignmentMode")
        mode.setCurrentIndex(mode.findData("tempo"))
        direct = dialog.findChild(QCheckBox, "scorePdfBarsOnly")
        assert not direct.isChecked() and direct.isEnabled()
        assert dialog.findChild(QLineEdit, "scoreMusicXML").isEnabled()
        if requests:
            direct.setChecked(True)
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(QDialog, "exec", inspect)
    try:
        panel.open_pdf(pdf)
        panel.analysis_options()
        panel.analysis_options()
        assert [r["mode"] for r in requests] == ["tempo", "pdf"]
    finally:
        panel.view.clear()
        panel.close()
        app.processEvents()
