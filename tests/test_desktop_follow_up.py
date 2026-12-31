# SPDX-License-Identifier: GPL-3.0-only
"""Exercise the actual Qt player and detector without physical microphone or speaker use."""

import time
from types import SimpleNamespace

import numpy as np
import pytest
from PySide6.QtCore import QProcess, Qt
from PySide6.QtMultimedia import QAudioBuffer, QAudioBufferOutput, QAudioFormat, QtAudio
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
    overtone = 0.25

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
            signal += 2400 * (np.sin(phase) + self.overtone * np.sin(2 * phase))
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
    assert window.player.audioBufferOutput() is None
    assert "마이크" in controls.status.text() and controls.banner.isVisible()
    controls.off.click()
    assert not controls.banner.isVisible()


def test_reference_tap_during_play_does_not_replace_or_interrupt_output(practice):
    app, window, controls, mic = practice
    player, output = window.player, window.audio_output
    assert player.audioBufferOutput() is None and output.volume() == 0
    window.toggle_play()
    wait_until(app, lambda: player.position() > 100)
    controls.toggle.click()
    wait_until(app, lambda: mic.opened)
    tap = controls.reference
    assert player.audioBufferOutput() is tap and player.audioOutput() is output
    wait_until(app, lambda: tap.ready(time.monotonic()), timeout=1)
    assert tap.rate == 12000 and not tap.recent(time.monotonic()).any()
    assert tap.recent(time.monotonic() + 1) is None
    assert player.isPlaying() and not controls.held
    window.seek_to(1250)
    assert not tap.ready(time.monotonic())
    wait_until(app, lambda: tap.end_us and tap.end_us > 1250000, timeout=1)
    before = player.position()
    controls.stop()
    wait_until(app, lambda: player.position() > before)
    assert player.isPlaying() and player.audioBufferOutput() is None
    assert output is player.audioOutput() and not tap.samples.size


def test_external_buffer_output_is_never_replaced(practice):
    app, window, controls, mic = practice
    player = window.player
    external = QAudioBufferOutput(player)
    player.setAudioBufferOutput(external)
    controls.toggle.click()
    wait_until(app, lambda: mic.opened)
    window.toggle_play()
    wait_until(app, lambda: "보정 불가" in controls.status.text())
    assert player.audioBufferOutput() is external
    controls.stop()
    assert player.audioBufferOutput() is external
    player.setAudioBufferOutput(None)


def test_reference_forgets_previous_section_and_honors_output_gain(practice, monkeypatch):
    app, window, controls, mic = practice
    output = SimpleNamespace(volume=lambda: 0.5, isMuted=lambda: False)
    monkeypatch.setattr(window.player, "audioOutput", lambda: output)
    controls.toggle.click()
    wait_until(app, lambda: mic.opened)
    window.toggle_play()
    tap = controls.reference
    data = np.full(600, 0.4, dtype=np.float32).tobytes()
    for i in range(16):
        tap.receive(QAudioBuffer(data, tap.format(), i * 50000))
    assert tap.samples.size == 7200
    np.testing.assert_allclose(tap.recent(time.monotonic()), 0.2)
    tap.receive(QAudioBuffer(data, tap.format(), 1500000))
    assert tap.samples.size == 600
    output.isMuted = lambda: True
    assert not tap.recent(time.monotonic()).any()
    window.close()
    assert not tap.samples.size and window.player.audioBufferOutput() is None


@pytest.mark.parametrize(
    "speed,compensate,leak", [(100, True, 69), (75, True, 69), (75, False, 64)],
)
def test_qt_decoded_backing_does_not_keep_the_song_playing(
    practice, monkeypatch, speed, compensate, leak,
):
    app, window, controls, mic = practice
    player = window.player
    # 실제 출력은 계속 무음이다. 검출기에만 스피커 음량과 누설음을 흉내 낸다.
    assert window.audio_output.volume() == 0
    output = SimpleNamespace(volume=lambda: 0.6, isMuted=lambda: False)
    monkeypatch.setattr(player, "audioOutput", lambda: output)
    window.speed.setValue(speed)
    window.pitch.setChecked(compensate)
    assert player.pitchCompensation() == compensate
    controls.toggle.click()
    wait_until(app, lambda: mic.opened)
    mic.overtone = 0
    mic.notes = (leak, 55)
    window.toggle_play()
    tap = controls.reference
    wait_until(app, lambda: player.position() > 440)
    samples = tap.recent(time.monotonic())
    assert 1024 < len(samples) <= tap.size and np.max(abs(samples)) > 0.01
    frequency = np.argmax(abs(np.fft.rfft(samples, n=tap.rate)))
    assert frequency == pytest.approx(440 if compensate else 330, abs=2)
    mic.notes = (leak,)
    wait_until(app, lambda: controls.held, timeout=1.8)
    mic.notes = ()
    QTest.qWait(370)
    assert not player.isPlaying() and controls.held
    assert not tap.ready(time.monotonic())
    mic.notes = (55,)
    wait_until(app, player.isPlaying, timeout=1)
    controls.stop()
    assert not player.audioBufferOutput() and mic.closed == 1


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
