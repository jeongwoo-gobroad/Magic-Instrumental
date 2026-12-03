# SPDX-License-Identifier: GPL-3.0-only
"""Transactional timing edits shared by source scores and imported archives."""

import json
import math
from copy import deepcopy

from .score import ScoreTimeline, atomic_json


def identity(cue):
    return tuple(cue[key] for key in ("source_index", "measure", "visit"))


def common_timing(data):
    return {
        "cues": [{key: cue[key] for key in ("start", "source_index", "measure", "visit")}
                 for cue in data["cues"]],
        "end": data["end"], "offset": data.get("offset", 0), "reviewed": True,
    }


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
    for part in bundle["parts"]:
        ScoreTimeline(apply_common(ScoreTimeline.load(Path(part["timeline"])).data, timing))
    atomic_json(draft_path(paths, bundle), {
        "version": 1, "archive": bundle["archive_hash"],
        "basis": bundle["portable_timing_sha256"], "timing": timing,
    })
