# SPDX-License-Identifier: GPL-3.0-only
"""Opt-in microphone input and local solo-practice transport."""

import math
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PySide6.QtCore import QMicrophonePermission, QObject, QProcess, Qt, QTimer, Slot
from PySide6.QtMultimedia import (
    QAudioBuffer,
    QAudioBufferOutput,
    QAudioFormat,
    QAudioSource,
    QMediaDevices,
    QMediaPlayer,
    QtAudio,
)
from PySide6.QtWidgets import QApplication, QCheckBox, QFrame, QHBoxLayout, QLabel, QPushButton

from .icons import label_icon
from .workspace import WrappedLabel

_NOTES = "C C♯ D D♯ E F F♯ G G♯ A A♯ B".split()
_FORMATS = {
    QAudioFormat.SampleFormat.UInt8: (np.uint8, 128, 128),
    QAudioFormat.SampleFormat.Int16: (np.int16, 0, 32768),
    QAudioFormat.SampleFormat.Int32: (np.int32, 0, 2147483648),
    QAudioFormat.SampleFormat.Float: (np.float32, 0, 1),
}
_DENIED = "마이크를 열 수 없습니다. 시스템 설정에서 마이크 권한과 입력 장치를 확인하세요."
_HELP = (
    "기타 연주를 멈추면 반주와 악보도 멈추고, 다시 치면 이어집니다. "
    "마이크에 섞인 스피커 반주를 줄여 기타 소리를 감지합니다. "
    "마이크 소리는 이 기기에서만 분석하며 저장하지 않습니다."
)
# Terminal로 실행하면 Qt가 검사하는 Python 번들과 macOS가 권한을 묻는 앱이 다르다.
# 입력 객체만 만들어 시스템 확인창을 띄운다. 캡처 세션을 시작하지 않는다.
_TERMINAL = sys.platform == "darwin" and os.environ.get("TERM_PROGRAM") == "Apple_Terminal"
_REQUEST_INPUT = """
ObjC.import("AVFoundation")
const audio = $.AVMediaTypeAudio
const status = () => $.AVCaptureDevice.authorizationStatusForMediaType(audio)
if (status() === 0) {
    const device = $.AVCaptureDevice.defaultDeviceWithMediaType(audio)
    const input = $.AVCaptureDeviceInput.deviceInputWithDeviceError(device, Ref())
    for (let i = 0; i < 600 && status() === 0; i++)
        $.NSThread.sleepForTimeInterval(0.1)
}
"""


def mono(data, fmt):
    dtype, bias, scale = _FORMATS[fmt.sampleFormat()]
    values = np.frombuffer(data, dtype=dtype).reshape(-1, fmt.channelCount())
    return (values.mean(axis=1, dtype=np.float32) - bias) / scale


class PlaybackReference(QAudioBufferOutput):
    """Listen to this player's decoded audio without creating another playback device."""

    rate = 12000
    size = 7200

    def __init__(self, player, parent):
        fmt = QAudioFormat()
        fmt.setChannelCount(1)
        fmt.setSampleRate(self.rate)
        fmt.setSampleFormat(QAudioFormat.SampleFormat.Float)
        super().__init__(fmt, parent)
        self.player = player
        self.reset()
        if player.audioBufferOutput() is None:
            self.audioBufferReceived.connect(self.receive, Qt.ConnectionType.QueuedConnection)
            player.setAudioBufferOutput(self)

    def reset(self):
        self.samples = np.empty(0, dtype=np.float32)
        self.end_us = self.updated = self.mode = None

    def close(self):
        player, self.player = self.player, None
        if player.audioBufferOutput() is self:
            player.setAudioBufferOutput(None)
        self.reset()
        self.deleteLater()

    @Slot(QAudioBuffer)
    def receive(self, buffer):
        if not self.player or not self.player.isPlaying() or not buffer.isValid():
            return
        fmt = buffer.format()
        if fmt.sampleRate() != self.rate or fmt.sampleFormat() not in _FORMATS:
            self.reset()
            return
        speed = self.player.playbackRate()
        mode = speed, self.player.pitchCompensation()
        start = buffer.startTime()
        if self.mode != mode or (self.end_us is not None and abs(start - self.end_us) > 20000):
            self.reset()
        self.mode = mode
        self.end_us = start + buffer.duration() if start >= 0 else None
        self.updated = time.monotonic()
        output = self.player.audioOutput()
        gain = output.volume() if output and not output.isMuted() else 0
        chunk = mono(buffer.constData(), fmt) * gain
        # Qt는 배속을 적용하기 전 음원을 준다. 음정 유지를 끈 경우에만 파형을 재표본화한다.
        limit = self.size if mode[1] else math.ceil(self.size * speed)
        self.samples = np.concatenate((self.samples, chunk))[-limit:]

    def ready(self, now):
        return (
            self.player is not None and self.player.audioBufferOutput() is self
            and self.updated is not None and now - self.updated <= 0.6
            and self.mode == (self.player.playbackRate(), self.player.pitchCompensation())
        )

    def recent(self, now):
        if not self.ready(now):
            return None
        output = self.player.audioOutput()
        if not output or output.isMuted() or not output.volume():
            return np.zeros(self.size, dtype=np.float32)
        speed, compensated = self.mode
        if speed == 1 or compensated:
            return self.samples
        indices = np.arange(0, self.samples.size, speed)
        return np.interp(indices, np.arange(self.samples.size), self.samples).astype(np.float32)


class Microphone:
    def __init__(self, parent):
        device = QMediaDevices.defaultAudioInput()
        if device.isNull():
            raise OSError("기본 마이크가 없습니다. 입력 장치를 연결한 뒤 다시 켜세요.")
        self.fmt = device.preferredFormat()
        self.rate = self.fmt.sampleRate()
        if not self.fmt.isValid() or self.rate < 8000 or self.fmt.sampleFormat() not in _FORMATS:
            raise OSError("지원하지 않는 마이크 형식입니다. 기본 입력 장치를 바꿔 보세요.")
        self.source = QAudioSource(device, self.fmt, parent)
        self.stream = self.source.start()
        if self.stream is None or self.source.error() != QtAudio.Error.NoError:
            self.close()
            raise OSError(_DENIED)
        self.last_input = time.monotonic()
        self.buffer = b""
        self.size = self.fmt.bytesForFrames(round(self.rate * 4096 / 48000))

    def read(self, now):
        if self.source.state() == QtAudio.State.StoppedState:
            raise OSError(_DENIED)
        incoming = bytes(self.stream.readAll())
        if not incoming:
            if now - self.last_input > 2:
                raise OSError("마이크 입력이 끊겼습니다. 장치를 확인한 뒤 다시 켜세요.")
            return None
        self.last_input = now
        # 화면이 바쁠 때 밀린 소리를 새 연주로 잘못 해석하지 않게 최신 구간만 남긴다.
        self.buffer = (self.buffer + incoming)[-self.size:]
        return mono(self.buffer, self.fmt)

    def close(self):
        self.source.stop()
        self.source.deleteLater()
        self.buffer = b""


def prepare(timing, gp):
    from ..playback.follow_up import FollowUp, measures_from_song, read_measures

    measures = None
    if gp:
        path, track, encoding, digest = gp
        if digest:
            from ..guitar.gp_encoding import read_source

            source = read_source(path, encoding)
            if source.digest != digest:
                raise OSError("GP 원본이 바뀌었습니다. 악보를 다시 여세요.")
            measures = measures_from_song(source.song, track)
        else:
            measures = read_measures(path, track, encoding)
    return FollowUp(timing, measures)


def guitar_part(panel):
    if panel.portable_bundle:
        score = panel.portable_bundle["score"]
        if score["kind"] == "gp":
            return (
                Path(score["path"]), panel.parts.currentData(), score.get("encoding", "auto"), None
            )
    elif panel.gp_source:
        signature = panel.gp_info["signature"]
        return panel.gp_source, signature["track"], signature["encoding"], signature["source"]
    return None


class FollowControls(QObject):
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.engine = self.microphone = self.pending = self.prompt = None
        self.reference = None
        self.generation = 0
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.timer.setInterval(40)
        self.timer.timeout.connect(self.tick)
        self.toggle = QCheckBox("맞춤형 악보 Follow-up")
        self.toggle.setObjectName("followUp")
        self.toggle.toggled.connect(self.enable)
        self.hint = WrappedLabel()
        self.hint.setObjectName("muted")
        self.banner = QFrame()
        self.banner.setObjectName("guide")
        row = QHBoxLayout(self.banner)
        row.setContentsMargins(12, 3, 8, 3)
        mic = QLabel()
        label_icon(mic, "vocals", 18)
        row.addWidget(mic)
        self.status = WrappedLabel()
        row.addWidget(self.status, 1)
        self.off = QPushButton("마이크 끄기")
        self.off.setObjectName("small")
        self.off.clicked.connect(self.stop)
        row.addWidget(self.off)
        self.banner.hide()

    @property
    def held(self):
        return self.engine is not None and self.engine.held

    def available(self, ready):
        if self.toggle.isEnabled() == ready and self.hint.text():
            return
        if not ready:
            self.stop()
        self.toggle.setEnabled(ready)
        self.hint.setText(_HELP if ready else "음원과 마디 시간표를 준비한 뒤 켤 수 있습니다.")

    def stop(self):
        self.toggle.setChecked(False)
        self.banner.hide()

    def shutdown(self):
        self.stop()
        self.pool.shutdown(wait=False, cancel_futures=True)

    def enable(self, checked):
        self.generation += 1
        self.banner.setVisible(checked)
        if not checked:
            self.timer.stop()
            if self.prompt is not None:
                prompt, self.prompt = self.prompt, None
                prompt.kill()
                prompt.deleteLater()
            if self.pending is not None:
                self.pending.cancel()
                self.pending = None
            if self.microphone is not None:
                self.microphone.close()
                self.microphone = None
            if self.reference is not None:
                self.reference.close()
                self.reference = None
            self.engine = None
            self.window.update_play_button()
            return
        self.hint.setText(_HELP)
        self.off.setText("취소")
        self.status.setText("Follow-up · 마이크 권한 확인 중")
        app = QApplication.instance()
        permission = QMicrophonePermission()
        token = self.generation
        status = app.checkPermission(permission)
        if status == Qt.PermissionStatus.Undetermined and _TERMINAL:
            self.request_terminal(token)
        elif status == Qt.PermissionStatus.Undetermined:
            app.requestPermission(permission, self, lambda *_: self.start(token))
        else:
            self.start(token)

    def request_terminal(self, token):
        self.status.setText("시스템에서 터미널의 마이크 접근을 허용해 주세요.")
        self.prompt = prompt = QProcess(self)

        def finished(*_):
            if self.prompt is prompt:
                self.prompt = None
                prompt.deleteLater()
                # 자식의 종료 코드와 무관하게 이 프로세스의 실제 권한을 다시 확인한다.
                self.start(token)

        prompt.errorOccurred.connect(finished)
        prompt.finished.connect(finished)
        prompt.start("/usr/bin/osascript", ["-l", "JavaScript", "-e", _REQUEST_INPUT])
        QTimer.singleShot(65000, prompt, prompt.kill)

    def start(self, token):
        if token != self.generation:
            return
        if QApplication.instance().checkPermission(
            QMicrophonePermission()
        ) != Qt.PermissionStatus.Granted:
            self.fail(_DENIED)
            return
        panel = self.window.score_panel
        self.status.setText("Follow-up · 악보 준비 중")
        self.pending = self.pool.submit(prepare, panel.timeline.data, guitar_part(panel))
        self.timer.start()

    def fail(self, message):
        self.stop()
        self.hint.setText(message)
        self.status.setText(message)
        self.off.setText("닫기")
        self.banner.show()

    def reset(self):
        if self.engine is not None:
            if self.window.player.isPlaying() or self.held:
                self.reference.reset()
            self.engine.reset()
            self.microphone.buffer = b""
            self.window.update_play_button()

    def tick(self):
        try:
            if self.pending is not None:
                if not self.pending.done():
                    return
                self.engine = self.pending.result()
                self.pending = None
                self.microphone = Microphone(self)
                self.reference = PlaybackReference(self.window.player, self)
                self.off.setText("마이크 끄기")
            if self.microphone is None:
                return
            now = time.monotonic()
            samples = self.microphone.read(now)
            if samples is not None:
                self.follow(samples, now)
            self.update_label()
        except OSError as exc:
            self.fail(str(exc))
        except Exception:
            self.fail("Follow-up을 중단했습니다. 악보 파트와 마이크 입력을 확인하세요.")

    def follow(self, samples, now):
        window = self.window
        player = window.player
        if (
            window.count_in.active or window.seek.isSliderDown() or window.metronome.suspended
            or window.worker or window.close_pending or not (player.isPlaying() or self.held)
        ):
            return
        reference = self.reference.recent(now) if player.isPlaying() and not self.held else None
        action = self.engine.step(
            samples, self.microphone.rate, window.metronome.media_seconds(now), now,
            rate=player.playbackRate(),
            transpose=window.base_pitch_semitones + window.pitch_semitones,
            reference=reference, reference_rate=self.reference.rate,
            spectral_only=player.playbackRate() != 1 and player.pitchCompensation(),
        )
        if action == "pause":
            self.reference.reset()
            player.pause()
            window.seek_to(math.ceil(self.engine.target * 1000), automatic=True)
        elif (action == "resume"
              and player.playbackState() == QMediaPlayer.PlaybackState.PausedState):
            # 방금 친 음에서 바로 잇는다. 수동 재생에만 카운트를 붙인다.
            player.play()

    def update_label(self):
        mode = "GP 음표 대조" if self.engine.exact else "기타 음높이 감지 · 악보 음표 정보 없음"
        if self.held:
            notes = " ".join(f"{_NOTES[n % 12]}{n // 12 - 1}" for n in self.engine.expected)
            state = f"자동 정지 · {notes or '기타'} 연주 대기 중"
        elif self.window.count_in.active:
            state = "카운트 중"
        elif self.window.player.isPlaying():
            state = f"입력 {self.engine.hz:.0f} Hz" if self.engine.hz else "연주 감지 중"
            if not self.reference.ready(time.monotonic()):
                state += " · 반주 보정 불가"
        else:
            state = "재생을 눌러 시작하세요"
        message = f"마이크 켜짐 · {mode} · {state}"
        if self.status.text() != message:
            self.status.setText(message)
