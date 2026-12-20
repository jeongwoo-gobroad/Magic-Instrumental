# SPDX-License-Identifier: GPL-3.0-only
"""Transactional timing edits shared by source scores and imported archives."""

import json
import math
from copy import deepcopy

from .score import ScoreTimeline, atomic_json


def identity(cue):
    return tuple(cue[key] for key in ("source_index", "measure", "visit"))


def quarter_beats(cues):
    """Return performed quarter-note counts, or None for older uniform-meter files."""
    if all("beats" not in cue for cue in cues):
        return None
    beats = [cue.get("beats") for cue in cues]
    if not all(type(value) in (int, float) and 0 < value <= 128 for value in beats):
        raise ValueError("마디별 박 수가 올바르지 않습니다. .magic 파일을 확인하세요.")
    return beats


def fixed_tempo(data, *, bpm, lead_in, beats, unit):
    """Retime the current performed sequence without changing page or visit identities."""
    from ..portable.magic_import import _practice

    if type(lead_in) not in (int, float) or not 0 <= lead_in < 86400:
        raise ValueError("악보 첫 박은 0초 이상, 24시간 미만으로 입력하세요.")
    settings = _practice({"bpm": bpm, "beats": beats, "unit": unit})
    result = deepcopy(data)
    cues = result["cues"]
    counts = quarter_beats(cues)
    if counts is None:
        # 예전 파일의 마디 간격에는 템포와 수동 보정이 섞여 있어 박자 추정에 쓰지 않는다.
        counts = [beats * 4 / unit] * len(cues)
    elapsed = 0.0
    for cue, count in zip(cues, counts):
        cue["start"] = round(lead_in + elapsed * 60 / bpm, 6)
        elapsed += count
    end = round(lead_in + elapsed * 60 / bpm, 6)
    if end > 86400:
        raise ValueError("악보 종료 시각이 24시간을 넘습니다. BPM과 박자를 확인하세요.")
    origin = cues[0]["start"] + data.get("offset", 0)
    if -30 <= origin <= 1800:
        settings["origin"] = round(origin, 3)
    else:
        # 메트로놈의 허용 범위를 벗어나면 기존 기준점을 유지한다.
        settings.pop("origin")
    result.update(end=end, reviewed=True, fixed_practice=settings)
    ScoreTimeline(result)
    return result


def fixed_practice(timing):
    from ..portable.magic_import import _practice

    if "fixed_practice" not in timing:
        return {}
    value = timing["fixed_practice"]
    if not isinstance(value, dict) or not {"bpm", "beats", "unit"} <= value.keys():
        raise ValueError("고정 BPM 설정을 확인하세요.")
    settings = _practice(value)
    if "origin" not in value:
        settings.pop("origin")
    return settings


def common_timing(data):
    timing = {
        "cues": [{key: cue[key] for key in ("start", "source_index", "measure", "visit")}
                 for cue in data["cues"]],
        "end": data["end"], "offset": data.get("offset", 0), "reviewed": True,
    }
    if settings := fixed_practice(data):
        timing["fixed_practice"] = settings
    return timing


def apply_common(data, timing):
    """Use a retained subsequence; each part keeps its own page geometry."""
    result = deepcopy(data)
    cues, frames = [], []
    previous = -1
    for changed in timing["cues"]:
        index = next((i for i in range(previous + 1, len(data["cues"]))
                      if identity(data["cues"][i]) == identity(changed)), None)
        if index is None:
            raise ValueError("보정 시간표의 마디 순서가 원본과 다릅니다. 파일을 다시 여세요.")
        cue = deepcopy(data["cues"][index])
        cue["start"] = changed["start"]
        cues.append(cue)
        if data.get("scroll"):
            frames.append(deepcopy(data["scroll"]["frames"][index]))
        previous = index
    result.update(cues=cues, end=timing["end"], offset=timing["offset"], reviewed=True)
    if result.get("scroll"):
        result["scroll"]["frames"] = frames
    return result


def corrected(data, first, last, *, shift=0, skip=False, close_gap=True):
    plan = ScoreTimeline(data)
    if not 0 <= first <= last < len(plan.cues):
        raise ValueError("시작·끝 마디를 연주 순서대로 선택하세요.")
    if not math.isfinite(shift):
        raise ValueError("이동량을 확인하세요.")
    result = deepcopy(data)
    if skip:
        if first == 0 and last == len(plan.cues) - 1:
            raise ValueError("최소 한 마디는 남겨 두어야 합니다.")
        if data.get("gp_display") and "reviewed_source_route" not in result:
            result["reviewed_source_route"] = [
                [cue[key] for key in ("source_index", "visit", "beat", "beats")]
                for cue in plan.cues
            ]
        after = plan.starts[last + 1] if last + 1 < len(plan.cues) else plan.end
        gap = after - plan.starts[first]
        kept = [i for i in range(len(plan.cues)) if not first <= i <= last]
        result["cues"] = [result["cues"][i] for i in kept]
        if result.get("scroll"):
            result["scroll"]["frames"] = [result["scroll"]["frames"][i] for i in kept]
        if close_gap:
            for cue, index in zip(result["cues"], kept):
                if index > last:
                    cue["start"] -= gap
            result["end"] -= gap
    else:
        for cue in result["cues"][first:last + 1]:
            cue["start"] += shift
        if last == len(plan.cues) - 1:
            result["end"] += shift
        # Negative effective time is represented by the existing global offset.
        minimum = min(cue["start"] for cue in result["cues"])
        if minimum < 0:
            for cue in result["cues"]:
                cue["start"] -= minimum
            result["end"] -= minimum
            result["offset"] = result.get("offset", 0) + minimum
    result["reviewed"] = True
    try:
        ScoreTimeline(result)
    except ValueError as error:
        raise ValueError("앞뒤 마디와 시간이 겹칩니다. 이동량을 줄이거나 ‘이 마디부터 끝까지’를 "
                         "선택하세요. 오인식한 마디는 ‘건너뛰기’를 사용하세요.") from error
    if (abs(result.get("offset", 0)) > 3600 or result["end"] > 86400
            or any(cue["start"] >= 86400 for cue in result["cues"])):
        raise ValueError("보정 시간이 .magic에서 지원하는 범위를 벗어납니다.")
    return result


def draft_path(paths, bundle):
    return paths.processed / "score-timing" / (bundle["archive_hash"] + ".json")


def read_draft(paths, bundle):
    path = draft_path(paths, bundle)
    if not path.exists():
        return None
    if path.stat().st_size > 8_000_000:
        raise ValueError("보정 시간표가 너무 큽니다.")
    data = json.loads(path.read_text(encoding="utf-8"))
    if (data.get("version") != 1 or data.get("archive") != bundle["archive_hash"]
            or data.get("basis") != bundle["portable_timing_sha256"]):
        raise ValueError("보정 시간표가 현재 .magic 파일과 다릅니다.")
    return data["timing"]


def save_draft(paths, bundle, data):
    from pathlib import Path

    timing = common_timing(data)
    # Validate all parts before publishing one shared change atomically.
    counts = quarter_beats(data["cues"]) if "fixed_practice" in timing else None
    for part in bundle["parts"]:
        plan = ScoreTimeline(apply_common(ScoreTimeline.load(Path(part["timeline"])).data, timing))
        if "fixed_practice" in timing and quarter_beats(plan.cues) != counts:
            raise ValueError("파트별 마디 박 수가 다릅니다. .magic 파일을 확인하세요.")
    atomic_json(draft_path(paths, bundle), {
        "version": 1, "archive": bundle["archive_hash"],
        "basis": bundle["portable_timing_sha256"], "timing": timing,
    })
