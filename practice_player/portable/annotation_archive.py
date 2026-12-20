# SPDX-License-Identifier: GPL-3.0-only
"""Save ink and reviewed timing while preserving original audio and score payloads."""

import hashlib
import json
import os
import tempfile
import uuid
import zipfile
from pathlib import Path

from ..separation.audio import publish_export
from ..separation.cache import hash_file
from .annotations import MAX_INK_BYTES, empty_ink, validate_ink


def project_ink_path(paths, pdf):
    return paths.processed / "score-ink" / (hash_file(Path(pdf)) + ".json")


def read_ink(path):
    if not path.exists():
        return empty_ink()
    if path.stat().st_size > MAX_INK_BYTES:
        raise ValueError("악보 필기 파일이 너무 큽니다.")
    return validate_ink(json.loads(path.read_text(encoding="utf-8")))


def save_ink(path, data):
    data = validate_ink(data)
    raw = json.dumps(data, allow_nan=False, separators=(",", ":")).encode()
    if len(raw) > MAX_INK_BYTES:
        raise ValueError("악보 필기 파일이 너무 큽니다.")
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f".{uuid.uuid4().hex}.json")
    try:
        with temp.open("xb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def attach_ink(manifest, data, put):
    parts = manifest.get("parts") or [{
        "track": manifest["score"].get("track") or 1, "pages": manifest["pages"],
    }]
    data = validate_ink(data, parts)
    raw = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()
    if len(raw) > MAX_INK_BYTES:
        raise ValueError("악보 필기 파일이 너무 큽니다.")
    if data["pages"]:
        put("annotations.json", raw)
        manifest["annotations"] = "annotations.json"
    else:
        manifest.pop("annotations", None)


def rewrite_magic(request, report=lambda *_: None):
    from .magic_import import MAX_ARCHIVE, _copy_entry, _json, _read_zip, _validate_manifest

    source, output = Path(request["archive"]), Path(request["output"])
    # Saving a copy avoids replacing a file still used by a browser or a desktop worker.
    if source.resolve() == output.resolve():
        raise ValueError("열어 둔 원본과 다른 이름으로 저장하세요.")
    before = hash_file(source)
    if before != request["archive_sha256"]:
        raise ValueError("열어 둔 .magic 원본이 변경되었습니다. 다시 여세요.")
    entries = _read_zip(source)
    output.parent.mkdir(parents=True, exist_ok=True)
    with source.open("rb") as stream:
        manifest = _json(_copy_entry(stream, entries["manifest.json"], limit=1_000_000))
        _, _, parts, _ = _validate_manifest(manifest, entries)
        replacements = {}
        if request.get("timing") is not None:
            from ..scores.timeline_edit import apply_common, fixed_practice
            from .magic_import import MAX_TIMING, _validate_timing

            if settings := fixed_practice(request["timing"]):
                manifest["practice"] = {**(manifest.get("practice") or {}), **settings}
            reference = None
            for part in parts:
                name = part["timeline"]
                original = _json(_copy_entry(
                    stream, entries[name], limit=MAX_TIMING,
                    expected=manifest["entries"][name]["sha256"],
                ))
                _validate_timing(original, len(part["pages"]))
                changed = apply_common(original, request["timing"])
                _validate_timing(changed, len(part["pages"]), reference)
                reference = changed
                raw = json.dumps(changed, ensure_ascii=False, allow_nan=False).encode()
                if len(raw) > MAX_TIMING:
                    raise ValueError("보정 시간표가 너무 큽니다.")
                replacements[name] = raw
        with tempfile.TemporaryDirectory(prefix=".magic-ink-", dir=output.parent) as folder:
            target = Path(folder) / "saved.magic"
            records = {}
            with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_STORED) as archive:
                def put(name, raw):
                    archive.writestr(name, raw)
                    records[name] = {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}

                for name, entry in entries.items():
                    if name in ("manifest.json", "annotations.json"):
                        continue
                    if name in replacements:
                        put(name, replacements[name])
                        continue
                    report("음원·악보를 보존하며 보정·필기를 저장합니다…", None)
                    with archive.open(name, "w") as destination:
                        _copy_entry(stream, entry, destination,
                                    expected=manifest["entries"][name]["sha256"])
                    records[name] = manifest["entries"][name]

                manifest["entries"] = records
                attach_ink(manifest, request["annotations"], put)
                archive.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False).encode())
            if target.stat().st_size > MAX_ARCHIVE or hash_file(source) != before:
                raise ValueError("파일 크기가 한도를 넘었거나 저장 중 원본이 변경되었습니다.")
            publish_export(target, output, overwrite=bool(request.get("overwrite")))
    return output
