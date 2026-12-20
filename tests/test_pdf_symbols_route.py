# SPDX-License-Identifier: GPL-3.0-only
"""Printed-bar navigation from authored PDF text, music glyphs and repeat dots."""

import pytest
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, NameObject

from practice_player.scores.score_analysis import parse_notation
from practice_player.scores.score_geometry import detect_pdf_layout
from practice_player.scores.score_symbols import (
    command_name,
    pdf_navigation,
    supplement_xml,
    word_marks,
)
from tests.test_score import xml_file
from tests.test_score_geometry import vector_pdf
from tests.test_score_symbols import text_pdf


def study(path, labels):
    return vector_pdf(path, [
        ((1300, 500), [(250, [40, 240, 440, 640, 840, 1040, 1240], labels)], [5]),
    ])


def read_route(pdf):
    original = pdf.read_bytes()
    _, bars, _ = detect_pdf_layout(pdf)
    result = pdf_navigation(pdf, bars)
    assert original == pdf.read_bytes()
    return result


@pytest.mark.parametrize("label,command", [
    ("D.S.alCoda", "DalSegnoAlCoda"),
    ("D . C . al Fine", "DaCapoAlFine"),
    ("Dal Segno al Fine", "DalSegnoAlFine"),
    ("Da Capo al \U0001d10c", "DaCapoAlCoda"),
])
def test_command_does_not_count_its_own_destination(label, command):
    assert command_name(label) == command
    assert len(word_marks(label)) == 1
    assert [kind for kind, *_ in word_marks("ToCoda To \U0001d10c")] == ["tocoda", "tocoda"]
    assert word_marks("Am D C G") == []


@pytest.mark.parametrize("label", ["D.S. al Coda", "Dal Segno al Coda", "D.S."])
def test_coda_across_pages_without_notation(tmp_path, label):
    pdf = vector_pdf(tmp_path / "pages.pdf", [
        ((700, 500), [(250, [40, 240, 440, 640], [(245, "Segno"), (560, "To Coda")])], [5]),
        ((700, 500), [(250, [40, 240, 440, 640], [(125, label), (245, "Coda")])], [5]),
    ])
    route, marks, warning = read_route(pdf)
    assert warning is None
    assert route == [0, 1, 2, 3, 1, 2, 4, 5]
    assert marks == {1: ["Segno"], 2: ["ToCoda"], 3: ["DalSegnoAlCoda"], 4: ["Coda"]}


def test_coda_glyph_pair_uses_end_of_bar_then_start_of_destination(tmp_path):
    pdf = study(tmp_path / "score.pdf", [(720, "D.S. al Coda")])
    symbols = text_pdf(
        tmp_path / "glyphs.pdf", [(245, 296, 10, "%"), (639, 296, 10, "@"), (840, 296, 10, "@")],
        family="ABCDEF+Maestro", mappings=[(ord("%"), 0x25), (ord("@"), 0xF0DE)],
    )
    writer = PdfWriter()
    page = writer.add_page(PdfReader(pdf).pages[0])
    page.merge_page(PdfReader(symbols).pages[0])
    writer.write(pdf)
    route, marks, warning = read_route(pdf)
    assert warning is None
    assert route == [0, 1, 2, 3, 1, 2, 4, 5]
    assert marks[2] == ["ToCoda"] and marks[4] == ["Coda"]
    xml = xml_file(tmp_path, [""] * 6)
    _, bars, _ = detect_pdf_layout(pdf, xml)
    data, additions, _ = supplement_xml(pdf, xml, bars)
    assert [(x["measure"], x["kind"]) for x in additions if "coda" in x["kind"]] == [
        (3, "tocoda"), (5, "coda"),
    ]
    notation = parse_notation(xml, 1, document=data)
    assert [cue["source_index"] for cue in notation["cues"]] == route


@pytest.mark.parametrize("labels,expected", [
    ([(560, "To Coda"), (720, "D.C. al Coda"), (845, "Coda")], [0, 1, 2, 3, 0, 1, 2, 4, 5]),
    ([(560, "Fine"), (720, "Da Capo al Fine")], [0, 1, 2, 3, 0, 1, 2]),
    ([(245, "Segno"), (560, "Fine"), (720, "D.S. al Fine")], [0, 1, 2, 3, 1, 2]),
    ([(1120, "D.C.")], list(range(6)) * 2),
    ([], list(range(6))),
])
def test_pdf_da_capo_and_fine_routes(tmp_path, labels, expected):
    route, marks, warning = read_route(study(tmp_path / "study.pdf", labels))
    assert warning is None and route == expected
    assert bool(marks) == bool(labels)


@pytest.mark.parametrize("closed,labels", [
    (True, []), (False, []), (True, [(380, "Fine"), (560, "D.C. al Fine")]),
])
def test_repeat_dots_must_form_a_complete_section(tmp_path, closed, labels):
    pdf = study(tmp_path / "repeat.pdf", labels)
    writer = PdfWriter()
    page = writer.add_page(PdfReader(pdf).pages[0])
    commands = page.get_contents().get_data()
    for x in ([248, 632] if closed else [248]):
        for y in (260.5, 267.5):
            commands += f"\n{x - 1.5} {y - 1.5} 3 3 re f".encode()
    stream = DecodedStreamObject()
    stream.set_data(commands)
    page[NameObject("/Contents")] = writer._add_object(stream)
    writer.write(pdf)
    route, marks, warning = read_route(pdf)
    if labels:
        assert warning is None
        assert route == [0, 1, 2, 1, 2, 0, 1]
    elif closed:
        assert warning is None
        assert route == [0, 1, 2, 1, 2, 3, 4, 5]
        assert marks == {1: ["repeat-start"], 2: ["repeat-end"]}
    else:
        assert "보정 필요" in warning and route == list(range(6)) and not marks


@pytest.mark.parametrize("labels", [
    [(560, "To Coda"), (720, "D.S. al Coda"), (845, "Coda")],
    [(245, "Segno"), (720, "D.S. al Coda")],
    [(560, "To Coda"), (720, "D.C. al Coda")],
    [(245, "Coda"), (560, "To Coda"), (720, "D.C. al Coda")],
    [(245, "To Coda"), (450, "Coda"), (720, "D.C. al Coda")],
    [(245, "Fine"), (450, "Segno"), (720, "D.S. al Fine")],
    [(720, "D.C. al Fine"), (845, "Fine")],
    [(245, "Segno"), (450, "Segno"), (720, "D.S.")],
    [(245, "Segno"), (560, "Fine"), (720, "D.S."), (845, "D.C.")],
    [(245, "Segno"), (560, "Fine"), (720, "D.C.")],
    [(720, "D.C. al Fine")],
    [(245, "Segno")],
])
def test_ambiguous_signs_require_review_instead_of_partial_jumps(tmp_path, labels):
    route, marks, warning = read_route(study(tmp_path / "incomplete.pdf", labels))
    assert route == list(range(6)) and not marks
    assert "보정 필요" in warning and "연주 순서" in warning
