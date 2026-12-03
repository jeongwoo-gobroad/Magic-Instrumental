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

from practice_player.cache import hash_file
from practice_player.magic_bundle import export_magic
from practice_player.magic_import import import_magic, load_imported
from practice_player.score import ScoreTimeline
from practice_player.score_gui import ScorePanel
from tests.test_magic_bundle import portable_study
from tests.test_region_loop import loop_window, wait_until  # noqa: F401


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
