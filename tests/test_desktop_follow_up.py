# SPDX-License-Identifier: GPL-3.0-only
"""Real Qt transport and pitch detector. Substitute only the capture device and permission."""

from types import SimpleNamespace

import numpy as np
import pytest
from PySide6.QtCore import QProcess, Qt
from PySide6.QtMultimedia import QAudioFormat, QtAudio
from PySide6.QtTest import QTest

from practice_player.desktop import follow_up
from practice_player.separation.cache import hash_file
from tests.test_guitar_pro import gp_song
from tests.test_region_loop import loop_window as loop_window
from tests.test_region_loop import wait_until


class Input:
    permission = Qt.PermissionStatus.Granted
    opened = closed = 0
    failed = False
    notes = ()
    frame = 0

    def checkPermission(self, _):
        return self.permission

    def requestPermission(self, _, context, callback):
        self.permit = callback

    def isNull(self):
        return False

    def preferredFormat(self):
        fmt = QAudioFormat()
        fmt.setChannelCount(2)
        fmt.setSampleRate(48000)
        fmt.setSampleFormat(QAudioFormat.SampleFormat.Int16)
        return fmt

    def start(self):
        self.opened += 1
        return self

    def error(self):
        return QtAudio.Error.NoError

    def state(self):
        return QtAudio.State.StoppedState if self.failed else QtAudio.State.ActiveState

    def readAll(self):
        t = (self.frame + np.arange(1920)) / 48000
        self.frame += len(t)
        signal = np.zeros_like(t)
        for note in self.notes:
            hz = 440 * 2 ** ((note - 69) / 12)
            phase = 2 * np.pi * t * hz
            signal += 2400 * np.sin(phase) + 600 * np.sin(2 * phase)
        return np.repeat(signal.astype(np.int16), 2).tobytes()

    def stop(self):
        self.closed += 1

    def deleteLater(self):
        pass

    def install(self, monkeypatch):
        monkeypatch.setattr(follow_up, "_TERMINAL", False)
        monkeypatch.setattr(follow_up, "QApplication", SimpleNamespace(instance=lambda: self))
        monkeypatch.setattr(
            follow_up, "QMediaDevices", SimpleNamespace(defaultAudioInput=lambda: self)
        )
        monkeypatch.setattr(follow_up, "QAudioSource", lambda *_: self)


@pytest.fixture
def practice(loop_window, monkeypatch):
    app, window, _ = loop_window
    mic = Input()
    mic.install(monkeypatch)
    window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    window.resize(800, 560)
    window.show()
    window.controller.jump_to(2)
    controls = window.follow_up
    assert controls.toggle.isEnabled() and not controls.toggle.isChecked()
    assert not controls.banner.isVisible() and mic.opened == 0
    return app, window, controls, mic


def test_gp_hold_rewinds_and_only_the_transposed_note_resumes(practice, tmp_path):
    app, window, controls, mic = practice
    path = gp_song(tmp_path / "part.gp5")
    panel = window.score_panel
    panel.gp_source = path
    panel.gp_info = {"signature": {"track": 1, "encoding": "cp1252", "source": hash_file(path)}}
    window.pitch_semitones = 1
    window.base_pitch_semitones = 3
    window.speed.setValue(75)
    controls.toggle.click()
    wait_until(app, lambda: mic.opened)
    assert controls.engine.exact
    panel.expand.setChecked(True)
    QTest.qWait(50)
    assert controls.banner.isVisible() and controls.off.isVisible()
    assert window.controller.isHidden()
    window.floating.play.click()
    wait_until(app, lambda: controls.held, timeout=3)
    assert window.player.position() == 100 and not window.player.isPlaying()
    assert "A4" in controls.status.text() and "대기 취소" == window.floating.play.accessibleName()
    assert window.floating.play.height() >= 44
    mic.notes = (65,)
    QTest.qWait(240)
    assert controls.held and window.player.position() == 100
    window.count_in.enabled.setChecked(True)
    mic.notes = (69,)
    wait_until(app, window.player.isPlaying, timeout=1)
    assert not window.count_in.active and not controls.held
    assert window.player.playbackRate() == 0.75
    window.floating.play.click()
    QTest.qWait(200)
    assert not controls.held and not window.player.isPlaying()
    controls.off.click()
    assert mic.closed == 1 and not controls.banner.isVisible()


@pytest.mark.parametrize("cancel", ["button", "seek", "off", "score"])
def test_pdf_hold_and_manual_control_have_priority(practice, cancel):
    app, window, controls, mic = practice
    controls.toggle.click()
    wait_until(app, lambda: mic.opened)
    assert not controls.engine.exact and "음표 정보 없음" in controls.status.text()
    mic.notes = (45, 52, 57)
    window.toggle_play()
    wait_until(app, lambda: window.player.position() >= 380)
    mic.notes = ()
    wait_until(app, lambda: controls.held, timeout=2)
    assert 100 <= window.player.position() < 850 and not window.player.isPlaying()
    mic.notes = (50, 57)
    wait_until(app, window.player.isPlaying, timeout=1)
    QTest.qWait(160)
    mic.notes = ()
    wait_until(app, lambda: controls.held, timeout=2)
    if cancel == "button":
        window.toggle_play()
    elif cancel == "seek":
        window.seek_to(1400)
    elif cancel == "off":
        controls.off.click()
    else:
        window.score_panel.timeline_changed.emit()
    mic.notes = (55,)
    QTest.qWait(200)
    assert not controls.held and not window.player.isPlaying()
    assert window.play_button.text() == "재생"
    assert mic.closed == int(cancel in {"off", "score"})
    window.close()
    assert mic.closed == 1 and not controls.timer.isActive()


def test_permission_denial_late_callback_and_disconnected_mic(practice):
    app, window, controls, mic = practice
    mic.permission = Qt.PermissionStatus.Denied
    controls.toggle.click()
    assert not controls.toggle.isChecked() and "권한" in controls.hint.text()
    mic.permission = Qt.PermissionStatus.Undetermined
    controls.toggle.click()
    controls.off.click()
    mic.permission = Qt.PermissionStatus.Granted
    mic.permit()
    assert not controls.timer.isActive() and not mic.opened
    controls.toggle.click()
    wait_until(app, lambda: mic.opened)
    assert "권한" not in controls.hint.text()
    window.score_panel.expand.setChecked(True)
    mic.failed = True
    wait_until(app, lambda: mic.closed)
    assert not controls.timer.isActive() and not controls.toggle.isChecked()
    assert "마이크" in controls.status.text() and controls.banner.isVisible()
    controls.off.click()
    assert not controls.banner.isVisible()


def test_terminal_prompt_never_grants_access_on_its_own(practice, monkeypatch):
    app, _, controls, mic = practice

    class Prompt(QProcess):
        killed = False

        def start(self, command, arguments):
            self.command, self.arguments = command, arguments

        def kill(self):
            self.killed = True

    monkeypatch.setattr(follow_up, "_TERMINAL", True)
    monkeypatch.setattr(follow_up, "QProcess", Prompt)
    mic.permission = Qt.PermissionStatus.Denied
    controls.toggle.click()
    assert controls.prompt is None and not controls.toggle.isChecked()
    mic.permission = Qt.PermissionStatus.Undetermined
    controls.toggle.click()
    stale = controls.prompt
    assert stale.command == "/usr/bin/osascript"
    assert stale.arguments[:3] == ["-l", "JavaScript", "-e"]
    assert "AVCaptureDeviceInput" in stale.arguments[-1]
    assert "AVCaptureSession" not in stale.arguments[-1]
    controls.off.click()
    assert stale.killed and controls.prompt is None
    controls.toggle.click()
    stale.finished.emit(0)
    assert controls.prompt is not None
    controls.prompt.finished.emit(0)
    assert not controls.toggle.isChecked() and mic.opened == 0
    controls.toggle.click()
    mic.permission = Qt.PermissionStatus.Granted
    controls.prompt.finished.emit(0)
    wait_until(app, lambda: mic.opened)
    controls.stop()
    assert mic.opened == mic.closed == 1


@pytest.mark.parametrize(
    "name,dtype,bias,scale",
    [("Float", np.float32, 0, 1), ("Int32", np.int32, 0, 2**31),
     ("Int16", np.int16, 0, 32768), ("UInt8", np.uint8, 128, 128)],
)
def test_pcm_format_conversion(name, dtype, bias, scale):
    fmt = Input().preferredFormat()
    fmt.setSampleFormat(getattr(QAudioFormat.SampleFormat, name))
    data = np.array([[0, -0.5], [0.75, -0.25], [0.5, 0.5]])
    pcm = (data * scale + bias).astype(dtype).tobytes()
    np.testing.assert_allclose(follow_up.mono(pcm, fmt), data.mean(axis=1))
