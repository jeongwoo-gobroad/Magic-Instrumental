# SPDX-License-Identifier: GPL-3.0-only
"""One bounded performance order shared by MusicXML, Guitar Pro and PDF symbols."""

import re


def merge_part_barlines(measure, raws):
    """Supplement one control bar from the same measure in the other parts."""
    from music21 import bar

    control = raws[0]
    endings = {n.get("type"): n.get("number") for n in control.findall("barline/ending")}
    for raw in raws[1:]:
        for node in raw.findall("barline/repeat"):
            if node.get("direction") == "forward":
                if not isinstance(measure.leftBarline, bar.Repeat):
                    measure.leftBarline = bar.Repeat(direction="start")
            elif node.get("direction") == "backward":
                times = int(node.get("times", "2"))
                if not 2 <= times <= 8:
                    raise ValueError("반복 횟수는 2~8회만 지원합니다.")
                if not isinstance(measure.rightBarline, bar.Repeat):
                    measure.rightBarline = bar.Repeat(direction="end", times=times)
                elif (measure.rightBarline.times or 2) != times:
                    raise ValueError("파트마다 도돌이표 반복 횟수가 다릅니다.")
        for line in raw.findall("barline"):
            for node in line.findall("ending"):
                kind, number = node.get("type"), node.get("number")
                if kind in endings:
                    if endings[kind] != number:
                        raise ValueError("파트마다 반복 엔딩 번호가 다릅니다.")
                    continue
                endings[kind] = number
                # 원본 파일은 건드리지 않고, 순서 계산에 쓰는 엔딩만 합친다.
                target = control.makeelement("barline", line.attrib)
                target.append(node)
                control.append(target)


def expand_navigation(measures, xml_measures=None) -> list[int]:
    """Expand barlines/voltas and one DC/DS jump, including open multi-system endings.

    music21.Expander can ignore volta exclusions when a DS is also present; keep
    the navigation explicit and bounded instead of silently adding an extra verse.
    """
    from music21 import bar, repeat

    pairs, stack, endings, active = {}, [], [], None
    commands, segnos, codas, fines = {}, [], [], set()
    to_codas, destinations = set(), set()
    for index, measure in enumerate(measures):
        if measure.editorial.get("tocoda"):
            to_codas.add(index)
        if measure.editorial.get("coda"):
            destinations.add(index)
        if isinstance(measure.leftBarline, bar.Repeat) and measure.leftBarline.direction == "start":
            stack.append(index)
        raw = xml_measures[index] if xml_measures is not None else None
        for node in raw.findall("barline/ending") if raw is not None else ():
            if node.get("type") == "start":
                if active is not None:
                    raise ValueError("겹치는 반복 엔딩을 확인하세요.")
                numbers = set()
                for token in node.get("number", "").split(","):
                    match = re.fullmatch(r"\s*(\d+)(?:\s*-\s*(\d+))?\s*", token)
                    if not match:
                        raise ValueError("반복 엔딩 번호를 인식하지 못했습니다.")
                    a, b = int(match[1]), int(match[2] or match[1])
                    if not 1 <= a <= b <= 8:
                        raise ValueError("반복 엔딩은 1~8회차만 지원합니다.")
                    numbers.update(range(a, b + 1))
                active = (index, numbers)
            elif active is not None:
                endings.append([active[0], index, active[1], node.get("type")])
                active = None
        right = measure.rightBarline
        if isinstance(right, bar.Repeat) and right.direction == "end":
            times = int(right.times or 2)
            if not 2 <= times <= 8:
                raise ValueError("반복 횟수는 2~8회만 지원합니다.")
            pairs[index] = (stack.pop() if stack else 0, times)
        for mark in measure.recurse().getElementsByClass(repeat.RepeatExpression):
            if isinstance(mark, repeat.Segno):
                segnos.append(index)
            elif isinstance(mark, repeat.Coda):
                codas.append(index)
            elif isinstance(mark, repeat.Fine):
                fines.add(index)
            elif isinstance(mark, repeat.RepeatExpressionCommand):
                name = type(mark).__name__
                if index in commands and commands[index] != name:
                    short, long = sorted((commands[index], name), key=len)
                    if not long.startswith(short + "Al"):
                        raise ValueError("한 마디의 D.C./D.S. 지시가 서로 다릅니다.")
                    name = long
                commands[index] = name
    if stack or active is not None:
        raise ValueError("닫히지 않은 도돌이표 또는 반복 엔딩이 있습니다.")
    if len(commands) > 1:
        raise ValueError("여러 D.C./D.S. 지시는 연주 순서를 직접 지정하세요.")
    if to_codas and not commands:
        raise ValueError("To Coda에 대응하는 D.C./D.S. 지시가 없습니다.")
    brackets = []
    for first, last, numbers, closure in endings:
        enclosing = [end for end, (start, _) in pairs.items() if start <= first <= end]
        owner = min(enclosing) if enclosing else max((x for x in pairs if x < first), default=None)
        if owner is None:
            raise ValueError("반복 엔딩에 대응하는 도돌이표가 없습니다.")
        # An open first ending continues until its repeat barline, even over page breaks.
        if closure == "discontinue" and owner >= last:
            last = owner
        brackets.append((first, last, numbers, owner))
    route, passes = [], {end: 1 for end in pairs}
    jumped, index, command = False, 0, ""
    codas = sorted(set(codas))
    while index < len(measures):
        if len(route) >= 10000:
            raise ValueError("반복 이동이 끝나지 않습니다. 연주 순서를 확인하세요.")
        # D.S./D.C. 뒤에는 반복을 되풀이하지 않고 마지막 회차의 엔딩만 연주한다.
        skipped_to = next((last + 1 for first, last, numbers, owner in brackets
                           if first == index and passes[owner] not in numbers), None)
        if skipped_to is not None:
            index = skipped_to
            continue
        route.append(index)
        if jumped and "AlFine" in command and index in fines:
            return route
        if jumped and "AlCoda" in command and index == codas[0]:
            index = codas[1]
            command = ""
            continue
        if not jumped and index in pairs:
            first, times = pairs[index]
            if passes[index] < times:
                passes[index] += 1
                for inner in pairs:
                    if first <= pairs[inner][0] and inner < index:
                        passes[inner] = 1
                index = first
                continue
        if index in commands and not jumped:
            command = commands[index]
            # 짧게 D.S.만 표기한 악보도 별도로 적힌 To Coda와 Fine을 따른다.
            if command in {"DaCapo", "DalSegno"}:
                if codas:
                    command += "AlCoda"
                elif fines:
                    command += "AlFine"
            if "AlCoda" in command and len(codas) != 2:
                raise ValueError("To Coda와 Coda 기호 한 쌍이 필요합니다.")
            if "AlCoda" in command and (
                (to_codas and to_codas != {codas[0]})
                or (destinations and destinations != {codas[1]})
            ):
                raise ValueError("To Coda와 Coda의 이동 순서를 확인하세요.")
            if "AlFine" in command and not fines:
                raise ValueError("Fine 기호를 찾지 못했습니다.")
            if command.startswith("DalSegno"):
                if len(set(segnos)) != 1:
                    raise ValueError("D.S.에 대응하는 세뇨 기호 하나가 필요합니다.")
                target = segnos[0]
            elif command.startswith("DaCapo"):
                target = 0
            else:
                raise ValueError(f"지원하지 않는 이동 지시입니다: {command}")
            if target >= index:
                raise ValueError("되돌아갈 위치가 D.C./D.S. 앞에 있어야 합니다.")
            if "AlCoda" in command and not target <= codas[0] < index < codas[1]:
                raise ValueError("To Coda와 Coda가 이동 가능한 위치에 있는지 확인하세요.")
            if "AlFine" in command and (len(fines) != 1 or not target <= next(iter(fines)) < index):
                raise ValueError("되돌아가는 구간에 Fine 기호 하나가 필요합니다.")
            passes = {end: times for end, (_, times) in pairs.items()}
            jumped, index = True, target
            continue
        index += 1
    if "AlFine" in command or "AlCoda" in command:
        raise ValueError("되돌아간 뒤 Fine 또는 To Coda에 도달하지 못했습니다.")
    return route
