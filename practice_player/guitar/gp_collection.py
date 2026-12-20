# SPDX-License-Identifier: GPL-3.0-only
"""Worker-only GP part preparation with one shared, reviewed media timeline."""

import json
import re
from hashlib import sha256
from pathlib import Path

from filelock import FileLock

from ..runtime.cache_locations import ensure_cache_directory
from ..scores.score import ScoreTimeline, atomic_json
from ..separation.cache import hash_file

COLLECTION_VERSION = 3
MAX_COLLECTION_PAGES = 1000


def _cache_file(path):
    if path.resolve() != path:
        raise ValueError("연결된 GP 캐시 경로입니다.")
    return path


def _verified_display(root, signature):
    key = sha256(json.dumps(signature, sort_keys=True).encode()).hexdigest()[:20]
    folder = root / "gp-scores" / signature["source"] / key
    manifest = _cache_file(folder / "display.json")
    info = json.loads(manifest.read_text(encoding="utf-8"))
    if info["signature"] != signature or any(
        hash_file(_cache_file(folder / name)) != info["files"][name]
        for name in ("score.pdf", "score.musicxml")
    ):
        raise ValueError("GP 표시 캐시가 달라졌습니다.")
    return folder, info


def recover_gp_timeline(prepared, paths, audio_hash):
    """Carry a reviewed v5 timeline into the identical v6 layout, once, in gp-prepare."""
    try:
        signature = prepared["signature"]
        hashes = audio_hash, signature["source"], prepared["files"]["score.pdf"]
        if signature["render"] != 6 or not all(re.fullmatch(r"[0-9a-f]{64}", h) for h in hashes):
            return None
        paths.require_cache_locations()
        root = paths.score_cache.resolve()
        scores = root / audio_hash / "scores"
        folder = scores / prepared["files"]["score.pdf"]
        latest = _cache_file(folder / "latest.json")
        if latest.exists():
            return None
        # 예전 시간표 속 파일 경로는 쓰지 않고 같은 파트의 v5 캐시만 찾는다.
        previous = {**signature, "render": 5}
        _, old = _verified_display(root, previous)
        old_folder = scores / old["files"]["score.pdf"]
        pointer = _cache_file(old_folder / "latest.json")
        key = json.loads(pointer.read_bytes())["analysis"]
        if not re.fullmatch(r"(view-)?[0-9a-f]{20}(-[0-9]+)?", key):
            return None
        path = _cache_file(old_folder / key / "timeline.json")
        raw = path.read_bytes()
        plan = ScoreTimeline(json.loads(raw))
        data = plan.data
        if (data.get("reviewed") is not True or data["audio_sha256"] != audio_hash
                or data["pdf_sha256"] != old_folder.name
                or data["gp_display"]["signature"] != previous
                or data["signature"]["gp_display"] != previous
                or data["signature"]["source_sha256"] != signature["source"]
                or data["notation_source"]["sha256"] != signature["source"]
                or data["signature"]["source_import"] != old["metadata"]
                or data["xml_sha256"] != old["files"]["score.musicxml"]
                or data["signature"]["xml"] != data["xml_sha256"]):
            return None
        display, new = _verified_display(root, signature)
        if (new["files"]["score.pdf"] != folder.name
                or new["files"]["score.musicxml"] != data["xml_sha256"]
                or old["metadata"] != new["metadata"]
                or len(data["originals"]) != len(new["bars"])
                or data["page_count"] != len(new["page_sizes"])
                or old["page_sizes"] != new["page_sizes"] or old["bars"] != new["bars"]
                or hash_file(Path(prepared["source"])) != signature["source"]):
            return None
        data["gp_display"] = {
            "source": prepared["source"], "signature": signature,
            "pdf": str(display / "score.pdf"), "layout": str(display / "display.json"),
        }
        data["signature"]["gp_display"] = signature
        data["notation_source"]["path"] = prepared["source"]
        data["pdf_sha256"] = folder.name
        data["musicxml_path"] = str(display / "score.musicxml")
        data.pop("view_signature", None)
        digest = sha256(raw).hexdigest()
        destination = _cache_file(folder / f"review-v5-{digest[:20]}" / "timeline.json")
        ensure_cache_directory(folder)
        with FileLock(str(_cache_file(folder / ".analysis.lock")), timeout=0):
            if (latest.exists() or destination.exists() or hash_file(path) != digest
                    or json.loads(pointer.read_bytes())["analysis"] != key):
                return None
            plan.save(destination)
            atomic_json(latest, {"analysis": destination.parent.name})
            return destination
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RuntimeError, OverflowError):
        return None


def portable_timing(plan, bars, *, preserve_pages=True):
    from ..scores.timeline_edit import quarter_beats

    fields = ("start", "measure", "visit", "source_index")
    if quarter_beats(plan.cues) is not None:
        fields += ("beats",)
    cues = []
    for cue in plan.cues:
        box = bars.get(cue["source_index"])
        if not preserve_pages and not box:
            raise ValueError("파트의 마디 위치가 없습니다. 다시 분석하세요.")
        page = cue["page"] if preserve_pages else box["page"]
        if not box or box["page"] != page:
            box = {"left": 0, "right": 1, "top": 0, "bottom": 1, "next_top": 0}
        cues.append(
            {k: cue[k] for k in fields}
            | {"page": page,
               "box": {k: float(box[k]) for k in ("left", "right", "top", "bottom", "next_top")}}
        )
    return {
        "cues": cues, "end": plan.end, "offset": plan.data.get("offset", 0),
        "reviewed": bool(plan.data.get("reviewed")), "warnings": plan.data.get("warnings", []),
    }


def prepare_all_gp(source, paths, selected=1, report=lambda *_: None, *, encoding="auto"):
    from .gp_encoding import read_source
    from .gp_render import prepare_gp
    from .guitar_pro import list_tracks

    loaded = read_source(source, encoding)
    tracks = list_tracks(source, loaded=loaded)
    if selected not in {t["number"] for t in tracks}:
        raise ValueError("선택한 GP 파트가 없습니다.")
    prepared = {}
    for track in sorted(tracks, key=lambda t: t["number"] != selected):
        number = track["number"]
        report(f"GP 전체 파트 준비 · {number}/{len(tracks)} · {track['name']}", None)
        try:
            prepared[number] = prepare_gp(source, paths, number, report, loaded=loaded)
        except ValueError as error:
            raise ValueError(f"GP {number}번 파트({track['name']}) 준비 실패: {error}") from error
    if hash_file(Path(source)) != loaded.digest:
        raise ValueError("전체 파트 준비 중 GP 원본이 바뀌었습니다. 다시 열어 주세요.")
    if sum(len(p["page_sizes"]) for p in prepared.values()) > MAX_COLLECTION_PAGES:
        raise ValueError("GP 전체 파트는 합계 1,000페이지까지 지원합니다.")
    return [prepared[t["number"]] for t in tracks]


def _route(cues):
    return [(c["source_index"], c["visit"], c["beat"], c["beats"]) for c in cues]


def prepare_collection(timeline_path, paths, report=lambda *_: None):
    """Analyze every part's notation/route, reusing the selected part's media times.

    Independent DTW on silent/drum parts would produce conflicting clocks. Require
    identical performed musical structure before sharing the reference timings.
    """
    from ..scores.score_analysis import parse_notation
    from .gp_render import RENDER_VERSION, native_layout

    paths.require_cache_locations()
    ensure_cache_directory(paths.score_cache)
    timeline_path = Path(timeline_path)
    reference_hash = hash_file(timeline_path)
    plan = ScoreTimeline.load(timeline_path)
    gp = plan.data.get("gp_display")
    if not gp:
        raise ValueError("GP 원본에서 만든 악보 시간표가 필요합니다.")
    source = Path(gp["source"])
    if hash_file(source) != gp["signature"]["source"]:
        raise ValueError("GP 원본이 분석 이후 변경되었습니다. 다시 분석하세요.")
    selected = gp["signature"]["track"]
    encoding = gp["signature"].get("encoding", "auto")
    prepared = prepare_all_gp(source, paths, selected, report, encoding=encoding)
    signature = {
        "version": COLLECTION_VERSION, "reference": reference_hash, "encoding": encoding,
        "source": gp["signature"]["source"], "gp": prepared[0]["signature"]["gp"],
        "render": RENDER_VERSION,
        "parts": [p["signature"] for p in prepared],
    }
    key = sha256(json.dumps(signature, sort_keys=True).encode()).hexdigest()
    folder = paths.score_cache / "gp-collections" / signature["source"] / key
    folder.mkdir(parents=True, exist_ok=True)
    with FileLock(str(folder / ".collection.lock"), timeout=3600):
        manifest = folder / "collection.json"
        if manifest.is_file():
            try:
                saved = json.loads(manifest.read_text())
                expected = {f"track-{p['signature']['track']}.json" for p in prepared}
                if (saved["signature"] == signature and set(saved["files"]) == expected and all(
                    hash_file(folder / name) == digest for name, digest in saved["files"].items()
                ) and hash_file(timeline_path) == reference_hash
                        and hash_file(source) == signature["source"]):
                    return [
                        {"prepared": p, "timing": folder / f"track-{p['signature']['track']}.json"}
                        for p in prepared
                    ]
            except (OSError, ValueError, KeyError, TypeError):
                pass
        files, result = {}, []
        for part in prepared:
            number = part["signature"]["track"]
            report(f"전체 파트의 마디·반복 대조 · {part['metadata']['track_name']}", None)
            sizes, bars, _ = native_layout(part)
            xml = Path(part["pdf"]).with_name("score.musicxml")
            if hash_file(xml) != part["files"]["score.musicxml"]:
                raise ValueError("GP 분석 파일이 변경되었습니다. 다시 준비하세요.")
            notation = parse_notation(
                xml, len(sizes), plan.data.get("signature", {}).get("route", ""),
                measure_pages={i: b["page"] for i, b in bars.items()},
            )
            route = _route(notation["cues"])
            reviewed_route = plan.data.get("reviewed_source_route")
            if reviewed_route is not None:
                original = [list(cue) for cue in route]
                remaining = iter(route)
                matches = original == reviewed_route and all(
                    any(candidate == wanted for candidate in remaining)
                    for wanted in _route(plan.cues)
                )
            else:
                matches = route == _route(plan.cues)
            if not matches:
                raise ValueError(
                    f"{part['metadata']['track_name']}의 마디·박자·반복 순서가 "
                    "기준 파트와 다릅니다. "
                    "같은 연주 순서로 보정한 뒤 다시 분석하세요."
                )
            if number == selected and part["signature"] != gp["signature"]:
                raise ValueError("GP 분석 버전이 바뀌었습니다. 기준 파트를 다시 분석하세요.")
            timing = portable_timing(plan, bars, preserve_pages=number == selected)
            timing["warnings"] = sorted(set(timing["warnings"] + notation["warnings"]))
            name = f"track-{number}.json"
            atomic_json(folder / name, timing)
            files[name] = hash_file(folder / name)
            result.append({"prepared": part, "timing": folder / name})
        if (hash_file(source) != signature["source"]
                or hash_file(timeline_path) != reference_hash):
            raise ValueError("전체 파트 준비 중 원본 또는 시간표가 변경되었습니다.")
        atomic_json(manifest, {"signature": signature, "files": files})
        return result
