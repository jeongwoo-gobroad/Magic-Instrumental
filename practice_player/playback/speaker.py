# SPDX-License-Identifier: GPL-3.0-only
"""Estimate local speaker leakage from the PCM actually queued for playback."""

import numpy as np

RATE = 12000


def convert(pcm, rate, limit):
    # 두 장치의 마지막 샘플을 기준으로 같은 시간 간격에 맞춘다.
    size = min(limit, int(len(pcm) * RATE / rate))
    if not size:
        return np.empty(0)
    if rate == RATE:
        out = np.asarray(pcm[-size:], dtype=float)
    else:
        pos = len(pcm) - np.arange(size, 0, -1) * (rate / RATE)
        width = max(1, int(rate / RATE))
        idx = np.maximum(0, pos.astype(int))
        out = np.zeros(size)
        for i in range(width):
            out += pcm[idx + i]
        out /= width
    return out - out.mean()


def subtract(mic, ref, lag=None):
    """Return the 12 kHz residual and a delay hint only for backing-only frames."""
    n = len(mic) // 4 * 4
    if n < 540 or len(ref) < n:
        return mic, None
    y = mic[-n:].copy()
    energy = y @ y
    if energy < n * 1e-6:
        return y, None
    # 저역이 강한 반주에서도 지연을 찾기 위해 먼저 중고역을 강조한다.
    a = np.diff(ref)
    b = np.diff(y)
    sums = np.concatenate(([0.0], np.cumsum(a**2)))
    norm = np.maximum(sums[len(b) :] - sums[: -len(b)], 1e-9)
    corr = np.correlate(a, b)
    score = corr**2 / norm
    best = int(score.argmax())
    if score[best] < 0.028 * (b @ b):
        return y, None
    # 반복음이 비슷한 후보를 만들면 직전 프레임에서 반주를 지웠던 지연을 우선한다.
    if lag is not None:
        previous = len(ref) - n - lag
        if 0 <= previous < len(score) and score[previous] > 0.75 * score[best]:
            best = previous
    # 직접음 주위에서 짧은 필터를 맞추면 스피커와 방에 따라 변한 음색도 뺄 수 있다.
    start = max(0, best - 43)
    count = min(52, len(ref) - n - start + 1)
    bank = np.lib.stride_tricks.sliding_window_view(ref[start : start + n + count - 1], n).copy()
    gram = bank @ bank.T
    gram.flat[:: count + 1] += max(1e-10, 0.006 * gram[0, 0])
    weights = np.linalg.solve(gram, bank @ y)
    y -= weights @ bank
    ratio = (y @ y) / energy
    if ratio < (0.25 if energy < n * 0.0004 else 0.15):
        return np.zeros_like(y), len(ref) - n - best
    return y, None


def filter_stretched(peaks, mic, ref):
    # 음정 유지 배속 재생에서는 파형이 달라지므로 가장 가까운 음색을 찾아 비교한다.
    n = len(mic)
    if not peaks or n < 512 or len(ref) < n:
        return peaks
    window = np.hanning(n)
    frames = np.lib.stride_tricks.sliding_window_view(ref, n)[::-168]
    backing = abs(np.fft.rfft(frames * window, axis=1))
    observed = abs(np.fft.rfft(mic * window))
    hz = np.fft.rfftfreq(n, 1 / RATE)
    backing *= np.minimum(1, (hz / 145) ** 1.5) * np.minimum(1, (3600 / np.maximum(1, hz)) ** 2)
    similarity = (np.sqrt(backing) @ np.sqrt(observed)) / np.sqrt(backing.sum(axis=1) + 1e-10)
    best = int(similarity.argmax())
    local = backing[max(0, best - 1) : best + 2].mean(axis=0)
    if not local.max():
        return peaks
    strong = local > 0.075 * local.max()
    gain = np.median(observed[strong] / local[strong])
    bins = np.lib.stride_tricks.sliding_window_view(np.pad(local, 1), 3)
    predicted = bins.max(axis=1) * gain
    residual = np.maximum(0, observed - predicted)
    if residual @ residual < 0.18 * (observed @ observed):
        return []
    return [
        f for f in peaks if observed[round(f * n / RATE)] > 1.25 * predicted[round(f * n / RATE)]
    ]
