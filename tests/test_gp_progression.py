# SPDX-License-Identifier: GPL-3.0-only
import json
import zipfile
from pathlib import Path

import pytest
from guitarpro import models as gp
from PySide6.QtWidgets import QApplication, QCheckBox, QComboBox, QDialog, QDoubleSpinBox

from practice_player.cli import main
from practice_player.config import Paths
from practice_player.desktop.score_gui import ScorePanel
from practice_player.guitar.gp_render import prepare_gp
from practice_player.portable.magic_bundle import export_magic
from practice_player.scores.score import ScoreTimeline, load_last_timeline
from practice_player.scores.score_analysis import analyze_score
from practice_player.scores.score_layout import analyze_scroll
from practice_player.scores.score_view import view_profile
from practice_player.separation.cache import hash_file
from tests.test_guitar_pro import gp_song
from tests.test_magic_bundle import portable_study


@pytest.mark.parametrize("drums,default", [(False, "audio"), (True, "tempo")])
def test_first_gp_analysis_offers_both_bpm_choices(tmp_path, tone, monkeypatch, drums, default):
    def configure(song):
        if drums:
            song.tracks[0].isPercussionTrack = True
            song.tracks[0].channel.channel = 9
            for measure in song.tracks[0].measures:
                measure.voices[0].beats[0].notes[0].value = 36

    source = gp_song(tmp_path / "part.gp5", configure=configure)
    paths = Paths(tmp_path)
    app = QApplication.instance() or QApplication([])
    panel = ScorePanel(paths)
    panel.audio, panel.source_hash = tone, hash_file(tone)
    panel.accept_gp(prepare_gp(source, paths))

    def inspect(dialog):
        mode = dialog.findChild(QComboBox, "scoreAlignmentMode")
        assert mode.currentData() == default
        assert (mode.findData("audio") < 0) == drums
        assert mode.isEnabled() and mode.findData("tempo") >= 0 and mode.findData("duration") >= 0
        return QDialog.DialogCode.Rejected

    monkeypatch.setattr(QDialog, "exec", inspect)
    try:
        panel.analysis_options()
        if drums:
            assert main(["score-analyze", "--root", str(tmp_path), "--audio", str(tone),
                         "--gp", str(source)]) == 0
            _, plan = load_last_timeline(panel.pdf, paths, panel.source_hash)
            assert plan.data["alignment"]["method"] == "fixed-tempo"
    finally:
        panel.view.clear()
        panel.close()
        app.processEvents()


def test_gp_fixed_and_duration_use_performed_beats_without_matching(tmp_path, tone, monkeypatch):
    def mixed_meter(song):
        song.measureHeaders[0].isRepeatOpen = True
        song.measureHeaders[1].repeatClose = 1
        song.measureHeaders[1].timeSignature.numerator = 3
        song.tracks[0].measures[1].voices[0].beats[0].duration = gp.Duration(value=2, isDotted=True)

    source = gp_song(tmp_path / "mixed.gp5", count=2, configure=mixed_meter)
    paths = Paths(tmp_path)
    prepared = prepare_gp(source, paths)
    display = {k: prepared[k] for k in ("source", "signature", "pdf", "layout")}
    pdf = Path(prepared["pdf"])
    monkeypatch.setattr("practice_player.scores.score_analysis.align_audio",
                        lambda *_: pytest.fail("BPM analysis must bypass DTW"))

    def analyze(mode, bpm=120, lead=0.2, **kwargs):
        return analyze_score(tone, pdf, paths, musicxml=source, gp_display=display,
                             mode=mode, bpm=bpm, lead_in=lead, **kwargs)

    fixed = analyze("tempo")
    plan = ScoreTimeline.load(fixed)
    assert plan.starts == [0.2, 2.2, 3.7, 5.7] and plan.end == pytest.approx(7.2)
    fitted = analyze("duration")
    plan = ScoreTimeline.load(fitted)
    assert [(c["source_index"], c["visit"]) for c in plan.cues] == [(0, 1), (1, 1), (0, 2), (1, 2)]
    assert plan.starts == [0.2, 1, 1.6, 2.4] and plan.end == 3
    assert plan.data["alignment"]["bpm"] == pytest.approx(300)
    assert fitted != fixed and fitted == analyze("duration", bpm=148.9)
    assert fitted != analyze("duration", lead=0.25)
    custom = ScoreTimeline.load(analyze("duration", route_override="2,1"))
    assert custom.starts == [0.2, 1.4] and custom.end == 3
    with pytest.raises(ValueError, match="첫 박"):
        analyze("duration", lead=3)
    assert load_last_timeline(pdf, paths, hash_file(tone))[1].starts == custom.starts


@pytest.mark.parametrize("offset", [-0.375, 0.125])
def test_gp_switch_inherits_signed_sync_and_exports_every_part(tmp_path, monkeypatch, offset):
    app = QApplication.instance() or QApplication([])
    request, prepared, paths = portable_study(tmp_path)
    audio, pdf = Path(request["audio"]), Path(request["pdf"])
    panel = ScorePanel(paths)
    panel.audio, panel.source_hash = audio, hash_file(audio)
    panel.accept_gp(prepared)
    plan = panel.timeline
    plan.data.update(offset=offset, reviewed=True)
    plan.save(panel.timeline_path)
    before = panel.timeline_path.read_bytes()
    captured = []
    panel.analysis_requested.connect(captured.append)

    def select(dialog):
        mode = dialog.findChild(QComboBox, "scoreAlignmentMode")
        reuse = dialog.findChild(QCheckBox, "scoreReuseTiming")
        bpm = dialog.findChild(QDoubleSpinBox, "scoreBpm")
        lead = dialog.findChild(QDoubleSpinBox, "scoreLeadIn")
        assert mode.currentData() == "tempo" and mode.isEnabled() and reuse.isChecked()
        mode.setCurrentIndex(mode.findData("audio"))
        assert not reuse.isChecked() and not lead.isEnabled() and not bpm.isEnabled()
        assert lead.isHidden() and bpm.isHidden()
        reuse.setChecked(True)
        assert reuse.isChecked() and mode.currentData() == "tempo"
        reuse.setChecked(False)
        assert lead.isEnabled() and bpm.isEnabled()
        assert not lead.isHidden() and not bpm.isHidden()
        mode.setCurrentIndex(mode.findData("duration"))
        assert lead.isEnabled() and not bpm.isEnabled()
        assert not lead.isHidden() and bpm.isHidden()
        lead.setValue(2)
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(QDialog, "exec", select)
    try:
        panel.analysis_options()
        options, = captured
        assert options["start-offset"] == offset and "base-timeline" not in options
        args = ["score-analyze", "--root", str(tmp_path)]
        for key, value in options.items():
            if value != "" and value is not False:
                args.extend([f"--{key}", str(value)])
        assert main(args) == 0
        path, fitted = load_last_timeline(pdf, paths, panel.source_hash)
        panel.load_timeline(path)
        assert "전체 길이" in panel.status.text()
        assert fitted.starts == [2 + 1.75 * i for i in range(8)] and fitted.end == 16
        assert fitted.data["offset"] == offset
        assert fitted.index_at(2 + offset - 0.001, offset) is None
        assert fitted.measure_range(1, 2, 16) == (3750 + offset * 1000, 7250 + offset * 1000)
        assert Path(request["timeline"]).read_bytes() == before
        output = export_magic({**request, "timeline": str(path)})
        with zipfile.ZipFile(output) as archive:
            for part in json.loads(archive.read("manifest.json"))["parts"]:
                timing = json.loads(archive.read(part["timeline"]))
                assert [c["start"] for c in timing["cues"]] == fitted.starts
                assert timing["offset"] == offset and timing["end"] == 16
        fitted.data.update(offset=0.7, reviewed=True)
        fitted.save(path)
        assert main(args) == 0
        fresh, updated = load_last_timeline(pdf, paths, panel.source_hash)
        assert fresh != path and updated.data["offset"] == offset
        assert ScoreTimeline.load(path).data["offset"] == 0.7
        view = analyze_scroll(audio, pdf, paths, path, view_profile("page", 600, 800))
        assert ScoreTimeline.load(view).data["offset"] == 0.7
    finally:
        panel.view.clear()
        panel.close()
        app.processEvents()
