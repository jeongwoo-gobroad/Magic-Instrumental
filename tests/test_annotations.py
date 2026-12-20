# SPDX-License-Identifier: GPL-3.0-only
import json
import zipfile
from copy import deepcopy

import pytest

from practice_player.portable.annotation_archive import rewrite_magic
from practice_player.portable.annotations import empty_ink, hit_stroke, validate_ink
from practice_player.portable.magic_import import import_magic, load_imported
from practice_player.separation.cache import hash_file
from tests.test_magic_import import change_package, make_package, workspace


def ink(track=1):
    return {"version": 1, "pages": [{"track": track, "page": 0, "strokes": [
        {"tool": "pen", "color": "#e53935", "width": .02, "points": [[.1, .5], [.9, .5]]},
        {"tool": "erase", "color": "#202020", "width": .08, "points": [[.5, .4], [.5, .6]]},
    ]}]}


@pytest.mark.parametrize("gp,version", [(False, 1), (True, 2), (False, 3), (True, 4)])
def test_ink_copy_preserves_all_payloads_and_imports(tmp_path, gp, version):
    source = make_package(tmp_path / "input", version, gp=gp)
    data = ink(2 if gp else 1)
    target = tmp_path / "marked.magic"
    request = {"archive": str(source), "archive_sha256": hash_file(source),
               "output": str(target), "annotations": data}
    rewrite_magic(request)
    with zipfile.ZipFile(source) as old, zipfile.ZipFile(target) as new:
        for name in old.namelist():
            if name != "manifest.json":
                assert old.read(name) == new.read(name)
        assert json.loads(new.read("annotations.json")) == data
    result = import_magic(target, workspace(tmp_path))
    from pathlib import Path

    assert load_imported(Path(result["bundle_path"]))["annotations"] == data
    cleared = tmp_path / "clear.magic"
    rewrite_magic({"archive": str(target), "archive_sha256": hash_file(target),
                   "output": str(cleared), "annotations": empty_ink()})
    with zipfile.ZipFile(cleared) as archive:
        assert "annotations.json" not in archive.namelist()
        assert "annotations" not in json.loads(archive.read("manifest.json"))


@pytest.mark.parametrize("mutate", [
    lambda d: d.update(version=True),
    lambda d: d["pages"][0].update(track=True),
    lambda d: d["pages"][0].update(page=200),
    lambda d: d["pages"].append(deepcopy(d["pages"][0])),
    lambda d: d["pages"][0]["strokes"][0].update(width=float("nan")),
    lambda d: d["pages"][0]["strokes"][0].update(tool="script"),
    lambda d: d["pages"][0]["strokes"][0].update(color="url(x)"),
    lambda d: d["pages"][0]["strokes"][0].update(points=[[1.1, 0]]),
    lambda d: d["pages"][0]["strokes"][0].update(points=[]),
])
def test_reject_malformed_ink(mutate):
    data = ink()
    mutate(data)
    with pytest.raises(ValueError):
        validate_ink(data)


def test_reject_wrong_part_and_corrupt_payload(tmp_path):
    source = make_package(tmp_path / "input")
    target = tmp_path / "marked.magic"
    request = {"archive": str(source), "archive_sha256": hash_file(source),
               "output": str(target), "annotations": ink(2)}
    with pytest.raises(ValueError):
        rewrite_magic(request)
    assert not target.exists()
    request["annotations"] = ink()
    rewrite_magic(request)
    change_package(target, payload_change=lambda files: files.update(
        {"annotations.json": json.dumps(ink(2)).encode()}))
    with pytest.raises(ValueError):
        import_magic(target, workspace(tmp_path))


def test_pixel_eraser_alpha_and_new_pen_survives():
    from practice_player.desktop.annotation_gui import ink_image

    strokes = ink()["pages"][0]["strokes"]
    image = ink_image(strokes, 1000, 1200)
    assert image.pixelColor(500, 600).alpha() == 0
    assert image.pixelColor(200, 600).red() > 200
    strokes.append({"tool": "pen", "color": "#1e88e5", "width": .01, "points": [[.5, .5]]})
    image = ink_image(strokes, 1000, 1200)
    assert image.pixelColor(500, 600).blue() > 200
    smaller = ink_image(strokes, 500, 600)
    assert smaller.pixelColor(250, 300).blue() > 200
    assert hit_stroke(strokes[0], [.5, .5], 1.2, .01)
    assert not hit_stroke(strokes[0], [.5, .8], 1.2, .01)
    assert hit_stroke(strokes[0], [.5, .8], 1.2, .01, [.5, .2])


def test_source_project_export_includes_matching_draft(tmp_path):
    from pathlib import Path

    from practice_player.portable.annotation_archive import project_ink_path, save_ink
    from practice_player.portable.magic_bundle import export_magic
    from tests.test_magic_bundle import portable_study

    request, _prepared, paths = portable_study(tmp_path / "project", "gp")
    data = ink(2)
    save_ink(project_ink_path(paths, Path(request["pdf"])), data)
    output = export_magic(request)
    with zipfile.ZipFile(output) as archive:
        assert json.loads(archive.read("annotations.json")) == data


def test_native_pointer_edit_undo_part_switch_and_restore(tmp_path):
    from pathlib import Path

    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    from practice_player.desktop.score_gui import ScorePanel

    app = QApplication.instance() or QApplication([])
    paths = workspace(tmp_path)
    source = make_package(tmp_path / "input", gp=True)
    bundle = load_imported(Path(import_magic(source, paths)["bundle_path"]))
    panel = ScorePanel(paths)
    panel.resize(900, 900)
    panel.bind_portable(bundle)
    panel.show()
    app.processEvents()
    try:
        editor = panel.ink
        panel.ink_edit.setChecked(True)
        editor.tool.setCurrentIndex(editor.tool.findData("pen"))
        label = panel.view.labels[0]
        QTest.mousePress(label, Qt.MouseButton.LeftButton, pos=QPoint(60, 80))
        QTest.mouseMove(label, QPoint(160, 80))
        QTest.mouseRelease(label, Qt.MouseButton.LeftButton, pos=QPoint(160, 80))
        assert len(editor.data["pages"]) == 1 and not panel.follow.isChecked()
        original = deepcopy(editor.data)
        editor.tool.setCurrentIndex(editor.tool.findData("erase"))
        QTest.mousePress(label, Qt.MouseButton.LeftButton, pos=QPoint(120, 60))
        QTest.mouseRelease(label, Qt.MouseButton.LeftButton, pos=QPoint(120, 100))
        assert editor.strokes(0)[-1]["tool"] == "erase"
        editor.travel(False)
        assert editor.data == original
        editor.tool.setCurrentIndex(editor.tool.findData("object"))
        QTest.mousePress(label, Qt.MouseButton.LeftButton, pos=QPoint(120, 60))
        QTest.mouseRelease(label, Qt.MouseButton.LeftButton, pos=QPoint(120, 100))
        assert not editor.strokes(0)
        editor.travel(False)
        assert editor.data == original
        panel.ink_toggle.setChecked(False)
        assert not editor.isVisible() and editor.data == original
        panel.ink_toggle.setChecked(True)
        editor.travel(False)
        assert not editor.data["pages"]
        editor.travel(True)
        assert editor.data == original
        panel.open_portable_part(1)
        assert not editor.strokes(0)
        panel.open_portable_part(2)
        assert editor.strokes(0)
        panel.bind_portable(bundle)
        assert editor.data == original
        panel.view.zoom = 2
        panel.view.render()
        assert editor.data == original
    finally:
        panel.close()
        panel.deleteLater()
        app.processEvents()
