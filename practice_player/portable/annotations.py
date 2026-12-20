# SPDX-License-Identifier: GPL-3.0-only
"""Bounded, portable ink commands. Coordinates are fractions of the printed page."""

import math
import re
from copy import deepcopy

MAX_INK_BYTES = 8_000_000
COLORS = ("#202020", "#e53935", "#fb8c00", "#fdd835", "#43a047", "#1e88e5", "#8e24aa")


def empty_ink():
    return {"version": 1, "pages": []}


def validate_ink(value, parts=None):
    def require(condition):
        if not condition:
            raise ValueError("악보 필기 데이터가 잘못되었거나 허용량을 초과했습니다.")

    def number(v, low, high):
        return type(v) in (int, float) and math.isfinite(v) and low <= v <= high

    require(isinstance(value, dict) and set(value) == {"version", "pages"})
    require(type(value["version"]) is int and value["version"] == 1)
    require(isinstance(value["pages"], list) and len(value["pages"]) <= 1000)
    inventory = {p["track"]: len(p["pages"]) for p in parts} if parts is not None else None
    seen, strokes, points = set(), 0, 0
    for page in value["pages"]:
        require(isinstance(page, dict) and set(page) == {"track", "page", "strokes"})
        track, index = page["track"], page["page"]
        require(type(track) is int and 1 <= track <= 64)
        require(type(index) is int and 0 <= index < 200 and (track, index) not in seen)
        require(inventory is None or (track in inventory and index < inventory[track]))
        seen.add((track, index))
        require(isinstance(page["strokes"], list) and len(page["strokes"]) <= 2000)
        for stroke in page["strokes"]:
            require(isinstance(stroke, dict)
                    and set(stroke) == {"tool", "color", "width", "points"})
            require(stroke["tool"] in ("pen", "erase"))
            require(isinstance(stroke["color"], str)
                    and re.fullmatch(r"#[0-9a-fA-F]{6}", stroke["color"]) is not None)
            require(number(stroke["width"], .0001, .1))
            require(isinstance(stroke["points"], list) and 1 <= len(stroke["points"]) <= 10000)
            for point in stroke["points"]:
                require(isinstance(point, list) and len(point) == 2
                        and all(number(v, 0, 1) for v in point))
            strokes += 1
            points += len(stroke["points"])
        require(strokes <= 10000 and points <= 200000)
    return deepcopy(value)


def page_ink(value, track, page):
    return next((p["strokes"] for p in value["pages"]
                 if p["track"] == track and p["page"] == page), [])


def replace_page(value, track, page, strokes):
    result = deepcopy(value)
    result["pages"] = [p for p in result["pages"] if (p["track"], p["page"]) != (track, page)]
    if strokes:
        result["pages"].append({"track": track, "page": page, "strokes": deepcopy(strokes)})
    return validate_ink(result)


def hit_stroke(stroke, point, aspect, radius, previous=None):
    """Distances use page-width units, so erasers remain circular on tall pages."""
    end = (point[0], point[1] * aspect)
    start = (previous[0], previous[1] * aspect) if previous else end
    points = [(p[0], p[1] * aspect) for p in stroke["points"]]

    def distance(p, a, b):
        dx, dy = b[0] - a[0], b[1] - a[1]
        length = dx * dx + dy * dy
        t = max(0, min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / length)) if length else 0
        return math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy)

    for a, b in zip(points, points[1:] or points):
        dx, dy = b[0] - a[0], b[1] - a[1]
        sx, sy = end[0] - start[0], end[1] - start[1]
        cross = dx * sy - dy * sx
        if cross:
            qx, qy = start[0] - a[0], start[1] - a[1]
            if 0 <= (qx * sy - qy * sx) / cross <= 1 and (
                0 <= (qx * dy - qy * dx) / cross <= 1
            ):
                return True
        if min(distance(start, a, b), distance(end, a, b),
               distance(a, start, end), distance(b, start, end)) <= radius + stroke["width"] / 2:
            return True
    return False
