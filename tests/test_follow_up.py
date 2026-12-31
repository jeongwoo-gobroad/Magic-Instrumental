# SPDX-License-Identifier: GPL-3.0-only
"""Frequency and score-clock regression vectors independent of the capture device."""

import numpy as np
import pytest

from practice_player.playback.follow_up import FollowUp, matches, read_measures, spectrum
from tests.test_guitar_pro import gp_song

TIMING = {
    "cues": [
        {"source_index": 0, "start": 1.0},
        {"source_index": 2, "start": 3.0},
        {"source_index": 0, "start": 5.0},
    ],
    "offset": -0.25,
    "end": 9.0,
}
BARS = [
    [{"at": 0.25, "notes": [45, 52, 57]}, {"at": 0.5, "notes": [64]}],
    [{"at": 0, "notes": [70]}],
    [],
]


def signal(*notes, rate=48000):
    t = np.arange(round(rate * 4096 / 48000)) / rate
    result = np.zeros(len(t))
    for midi in notes:
        phase = 2 * np.pi * t * 440 * 2 ** ((midi - 69) / 12)
        result += 0.1 * (np.sin(phase) + 0.35 * np.sin(phase * 2))
    return result


@pytest.mark.parametrize("rate", [16000, 24000, 44100, 48000, 96000])
def test_tuning_noise_octaves_and_chords(rate):
    for note in [28, 40, 45, 58, 64, 69, 83, 92]:
        _, peaks = spectrum(signal(note, rate=rate), rate, True)
        assert peaks[0] == pytest.approx(440 * 2 ** ((note - 69) / 12), abs=0.25)
        assert matches([note], peaks)
        assert not matches([note + 1], peaks)
        assert not matches([note + 12], peaks)
    _, peaks = spectrum(signal(45, 52, 57, rate=rate), rate, True)
    assert matches([45, 52, 57], peaks)
    assert matches([45, 57], peaks)
    assert not matches([45, 48, 57], peaks)
    noise = np.random.default_rng(1).normal(0, 0.2, round(rate * 4096 / 48000))
    for buffer in (noise, np.ones_like(noise), signal(69, rate=rate) * 0.001):
        assert spectrum(buffer, rate)[1] == []


def test_gp_worker_uses_track_and_handles_unreadable_input(tmp_path):
    source = gp_song(tmp_path / "part.gp5", count=2)
    measures = read_measures(source, 1)
    assert measures[0][0] == {"at": 0, "notes": [65]}
    assert read_measures(source, 0) is None
    assert read_measures(source, 500) is None
    source.write_bytes(b"short")
    assert read_measures(source, 1) is None
    assert not FollowUp(TIMING, [BARS[0]]).exact


@pytest.mark.parametrize("speed", [0.5, 1.0, 1.5, 2.0])
def test_repeat_skip_offset_transpose_and_rest(speed):
    follow = FollowUp(TIMING, BARS)
    assert follow.times == [1.25, 1.75, 5.75, 6.75]
    assert follow.notes == [[45, 52, 57], [64]] * 2
    silence = signal()
    for t in np.arange(0, 6.28 / speed, 0.04):
        p = t * speed
        notes = (47, 54, 59) if 1.25 <= p < 1.65 else (66,) if 1.75 <= p < 2.1 else ()
        action = follow.step(signal(*notes), 48000, p, t, speed, 2)
        if action:
            break
        assert not follow.held
    if not follow.held:
        assert follow.step(silence, 48000, p + speed * 0.5, t + 0.5, speed, 2) == "pause"
    assert follow.target == 5.75 and follow.expected == [47, 54, 59]
    for i in range(10):
        assert follow.step(signal(47), 48000, 5.75, 15 + i / 20, speed, 2) is None
    assert follow.step(signal(47, 54), 48000, 5.75, 16, speed, 2) is None
    assert follow.step(signal(47, 54), 48000, 5.75, 16.04, speed, 2) == "resume"
    assert follow.step(silence, 48000, 5.9, 17, speed, 2) is None
    assert not follow.held


def test_pdf_only_arms_after_pitch_and_never_resumes_after_reset():
    follow = FollowUp(TIMING)
    for t in np.arange(0, 2, 0.04):
        notes = (45,) if t < 0.7 or t >= 1.8 else ()
        assert follow.step(signal(*notes), 48000, t, t) is None
    assert follow.step(signal(), 48000, 2.6, 2.6) == "pause"
    assert 1.8 <= follow.target < 2
    assert follow.step(signal(59), 48000, follow.target, 3) is None
    follow.reset()
    assert follow.step(signal(59), 48000, 3, 3.04) is None
    assert not follow.held


def test_very_fast_octaves_do_not_rewind_to_the_previous_attack():
    bars = [[{"at": i / 50, "notes": [59, 71]} for i in range(50)]]
    follow = FollowUp({"cues": [{"start": 0, "source_index": 0}], "end": 4.0}, bars)
    for t in np.arange(1.2, 1.8, 0.04):
        if follow.step(signal(), 48000, t, t):
            break
    assert follow.held and follow.target == pytest.approx(1.2)
    for i in range(2):
        action = follow.step(signal(59, 71), 48000, follow.target, 2 + i * 0.04)
    assert action == "resume"
    # A sustained tone alone must not advance a whole page of repeated attacks.
    for i in range(40):
        if follow.step(signal(59), 48000, 1.2 + 0.04 * i, 2.1 + 0.04 * i):
            break
    assert follow.held


@pytest.mark.parametrize("delay_ms", [37, 112, 194])
def test_speaker_tap_removes_colored_delayed_playback_but_keeps_new_guitar(delay_ms):
    from scipy.signal import butter, sosfilt

    from practice_player.playback.speaker import convert, subtract

    sr = 12000
    rng = np.random.default_rng(825)
    t = np.arange(7200) / sr
    backing = 0.13 * np.sin(2 * np.pi * 220 * t) + rng.normal(0, 0.08, t.size)
    # 방에서 돌아오는 소리에 음색 변화와 반사를 더한다.
    path = butter(2, (110, 3900), fs=sr, btype="bandpass", output="sos")
    echo = np.roll(sosfilt(path, backing), delay_ms * 12)
    echo += 0.15 * np.roll(echo, 84) - 0.08 * np.roll(echo, 276)
    room = 0.35 * echo[-1024:] + rng.normal(0, 0.0007, 1024)
    ref = convert(backing, sr, 7200)
    before = backing.copy()
    backing_only, lag = subtract(convert(room, sr, 1024), ref)
    assert abs(lag - delay_ms * 12) <= 4
    assert not spectrum(backing_only, sr)[1]
    live = signal(62, rate=sr)
    residual, next_lag = subtract(convert(room + live, sr, 1024), ref, lag)
    assert next_lag is None
    assert matches([62], spectrum(residual, sr)[1])
    np.testing.assert_array_equal(backing, before)


def test_auto_pause_ignores_the_speaker_tail_then_listens_again():
    follow = FollowUp({"cues": [{"start": 0, "source_index": 0}], "end": 4},
                      [[{"at": 0, "notes": [57]}]])
    t = np.arange(7200) / 12000
    ref = 0.2 * np.sin(2 * np.pi * 220 * t)
    for i in range(16):
        stamp = i * .04
        if follow.step(ref[-1024:] * .4, 12000, stamp, stamp, reference=ref):
            break
    assert follow.held and follow.target == 0
    for i in range(1, 11):
        assert follow.step(ref[-1024:] * .1, 12000, 0, stamp + i * .04) is None
    assert follow.step(signal(57), 48000, 0, stamp + .6) is None
    assert follow.step(signal(57), 48000, 0, stamp + .64) == "resume"
