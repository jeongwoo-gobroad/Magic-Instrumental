# SPDX-License-Identifier: GPL-3.0-only
"""Local pitch evidence and transport decisions. All score times are media seconds."""

from bisect import bisect_left, bisect_right
from functools import lru_cache

import numpy as np

from practice_player.guitar.gp_encoding import read_source
from practice_player.playback import speaker


def measures_from_song(song, track):
    if not track or not 1 <= track <= len(song.tracks):
        return None
    part = song.tracks[track - 1]
    if part.isPercussionTrack:
        return None
    measures = []
    for bar in part.measures:
        attacks = {}
        for voice in bar.voices:
            for beat in voice.beats:
                if beat.status.name != "normal":
                    continue
                at = float((beat.start - bar.header.start) / bar.header.length)
                if 0 <= at < 1:
                    for note in beat.notes:
                        if note.type.name == "normal":
                            midi = note.realValue + part.offset
                            if 0 <= midi <= 127:
                                attacks.setdefault(at, set()).add(midi)
        measures.append([{"at": at, "notes": sorted(attacks[at])} for at in sorted(attacks)])
    return measures if any(measures) else None


def read_measures(path, track, encoding="auto"):
    """Called from the score worker only, never the audio capture or output callback."""
    try:
        return measures_from_song(read_source(path, encoding or "auto").song, track)
    except (OSError, ValueError, IndexError, TypeError, ArithmeticError):
        return None


@lru_cache(maxsize=8)
def _window(size):
    return np.hanning(size)


def spectrum(samples, sample_rate, exact=False):
    """Return RMS and salient peaks (Hz), strongest first, from a short mono buffer."""
    if sample_rate < 8000 or len(samples) < sample_rate * 0.045:
        return 0.0, []
    stride = max(1, round(sample_rate / 12000))
    size = min(2048, len(samples) // stride, int(sample_rate * 0.10 / stride))
    x = np.asarray(samples[-size * stride :], dtype=float).reshape(size, stride).mean(axis=1)
    x -= x.mean()
    level = float(np.sqrt(x @ x / size))
    if not level >= 0.001:
        return 0.0, []
    power = abs(np.fft.rfft(x * _window(size), n=4096)) ** 2
    step = sample_rate / (stride * 4096)
    lo, hi = (38, 2450) if exact else (65, 1400)
    bins = np.arange(int(lo / step), int(hi / step) + 1)
    peaks = bins[(power[bins] > power[bins - 1]) & (power[bins] >= power[bins + 1])]
    if not len(peaks):
        return level, []
    peaks = peaks[np.argsort(-power[peaks])[:12]]
    top = power[peaks[0]]
    # 넓게 퍼진 잡음은 크더라도 고른 음으로 받아들이지 않는다.
    if top * (4096 / size) < power.sum() * 0.04:
        return level, []
    peaks = peaks[power[peaks] >= top * 0.04]
    a, b, c = np.log(np.maximum(power[[peaks - 1, peaks, peaks + 1]], 1e-24))
    hz = (peaks + 0.5 * (a - c) / (a - 2 * b + c)) * step
    # 약한 정수배 피크는 배음일 수 있다. 겹친 코드에서 강한 상성부는 남긴다.
    return level, [
        float(f)
        for i, f in enumerate(hz)
        if lo <= f <= hi
        and not any(
            low < 0.55 * f
            and abs(f / low - round(f / low)) < 0.035
            and power[peaks[i]] < 0.26 * power[peaks[j]]
            for j, low in enumerate(hz[:i])
        )
    ]


def restruck(samples, sample_rate):
    # 빠른 연타는 FFT 한 프레임 안에서 감쇠와 다음 타격이 함께 일어난다.
    size = int(sample_rate * 0.02)
    if len(samples) < size * 3:
        return False
    parts = np.asarray(samples[-size * 3 :], dtype=float).reshape(3, size)
    energy = np.sum(parts**2, axis=1)
    return energy[1] > energy[0] * 2.56 or energy[2] > energy[1] * 2.56


def matches(notes, peaks):
    """Require two chord tones, counting octave doublings as one pitch class."""
    hits = set()
    for midi in notes:
        hz = 440 * 2 ** ((midi - 69) / 12)
        if any(abs(f / hz - 1) <= 0.026 for f in peaks):
            hits.add(midi % 12)
    return len(hits) >= min(2, len({n % 12 for n in notes}))


class FollowUp:
    """Only feed during solo playback or our own hold. Manual actions call reset()."""

    def __init__(self, timing, measures=None):
        cues = timing["cues"]
        offset = timing.get("offset", 0)
        self.start = cues[0]["start"] + offset
        self.end = timing["end"] + offset
        self.times, self.notes = [], []
        if measures:
            for i, cue in enumerate(cues):
                index = cue.get("source_index", -1)
                if (
                    not 0 <= index < len(measures)
                    or len(self.times) + len(measures[index]) > 100000
                ):
                    self.times.clear()
                    self.notes.clear()
                    break
                start = cue["start"]
                stop = cues[i + 1]["start"] if i + 1 < len(cues) else timing["end"]
                # 보정한 마디 안에서만 음표를 배치해야 반복과 건너뛰기가 그대로 남는다.
                for event in measures[index]:
                    self.times.append(start + offset + event["at"] * (stop - start))
                    self.notes.append(event["notes"])
        self.exact = bool(self.times)
        self.reset()

    def reset(self):
        self.held = False
        self.expected = []
        self.hz = self.target = self._level = 0.0
        self._next = self._missed = self._heard = self._candidate = None
        self._last_position = self._attack = None
        self._tail_until = self._speaker_at = -float("inf")
        self._speaker_lag = None

    def _confirmed(self, now, ok, minimum=0.028):
        if not ok:
            self._candidate = None
        elif self._candidate is None or now - self._candidate > 0.20:
            self._candidate = now
        elif now - self._candidate >= minimum:
            self._candidate = None
            return True
        return False

    def step(
        self,
        samples,
        sample_rate,
        position,
        now,
        rate=1.0,
        transpose=0,
        reference=None,
        reference_rate=None,
        spectral_only=False,
    ):
        if (
            not self.held
            and self._last_position is not None
            and position < self._last_position - 0.1
        ):
            self.reset()
        self._last_position = position
        lag, self._speaker_lag = self._speaker_lag, None
        if self.held and now < self._tail_until:
            return None
        ref = None
        if not self.held and reference is not None and len(reference):
            out = speaker.convert(reference, reference_rate or sample_rate, 7200)
            if len(out) and out @ out > len(out) * 1e-9:
                self._speaker_at = now
                ref = out
                if not spectral_only:
                    samples, self._speaker_lag = speaker.subtract(
                        speaker.convert(samples, sample_rate, 1024), ref, lag
                    )
                    sample_rate = speaker.RATE
        level, peaks = spectrum(samples, sample_rate, self.exact)
        if ref is not None and spectral_only:
            peaks = speaker.filter_stretched(
                peaks, speaker.convert(samples, sample_rate, 1024), ref
            )
        hz = peaks[0] if peaks else 0.0
        if hz and (
            level > self._level * 1.16
            or abs(hz - self.hz) > hz * 0.04
            or restruck(samples, sample_rate)
        ):
            self._attack = now
        previous = self.hz
        self.hz, self._level = hz, level
        fresh = self._attack is not None and now - self._attack <= 0.65
        if self.held:
            ok = bool(peaks) and (not self.exact or (fresh and matches(self.expected, peaks)))
            if self._confirmed(now, ok):
                self.held = False
                self._heard, self._missed = now, None
                if self.exact:
                    self._next += 1
                self.expected = []
                return "resume"
            return None
        if not self.exact:
            if not self.start <= position < self.end:
                self._heard = self._candidate = None
                return None
            # 반주만 남은 순간의 짧고 불규칙한 피크로 PDF 대기를 시작하지 않는다.
            arming = ref is not None and self._heard is None
            if arming and previous and not any(abs(f / previous - 1) < 0.03 for f in peaks):
                self._candidate = None
            if self._confirmed(now, bool(peaks), 0.075 if arming else 0.028):
                self._heard = now
                self.target = position
            if self._heard is None or now - self._heard < 0.55 / max(0.6, min(1, rate)):
                return None
        else:
            stop = bisect_right(self.times, position)
            if self._next is None:
                self._next = max(stop - 1, bisect_left(self.times, position - 0.12 * rate))
            if self._next >= stop:
                return None
            if self._missed is None:
                self._missed = now
            if peaks and fresh:
                for i in range(stop - 1, max(self._next, stop - 12) - 1, -1):
                    if ref is not None and position - self.times[i] < 0.055 * rate:
                        continue
                    if matches([n + transpose for n in self.notes[i]], peaks):
                        self._next = i + 1
                        self._missed = None
                        return None
            if now - self._missed < 0.40:
                return None
            self.target = self.times[self._next]
            self.expected = [n + transpose for n in self.notes[self._next]]
        self._candidate = None
        self.held = True
        if now - self._speaker_at < 0.2:
            self._tail_until = now + 0.44
        return "pause"
