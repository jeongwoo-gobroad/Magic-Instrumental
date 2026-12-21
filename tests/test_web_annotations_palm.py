# SPDX-License-Identifier: GPL-3.0-only
"""Mixed pointers in the browser score editor, independent of audio hardware."""

import base64
import os

import pytest

from tests import test_web_player as player_tests
from tests.test_magic_import import make_package

page = player_tests.page
web_url = player_tests.web_url
pytestmark = pytest.mark.skipif(os.environ.get("RUN_WEB_TESTS") != "1", reason="Browser opt-in")


@pytest.fixture(scope="module")
def score_data(tmp_path_factory):
    source = make_package(tmp_path_factory.mktemp("ink"))
    return base64.b64encode(source.read_bytes()).decode("ascii")


@pytest.fixture
def editor(page, score_data):
    player_tests.wait_for_player_install(page)
    # Windows WebKit에는 Web Audio가 없어 실제 묶음의 악보만 연다.
    page.evaluate("""async data => {
      const bytes = Uint8Array.from(atob(data), c => c.charCodeAt(0));
      archive = await new MagicArchive(new File([bytes], 'study.magic')).open();
      Ink.reset();
      await showPage(0);
      ready = true;
    }""", score_data)
    page.locator('#markupEdit').click()
    page.locator('#viewport').scroll_into_view_if_needed()
    return page


@pytest.fixture
def pointers(editor):
    editor.evaluate("""() => {
      const canvas = document.querySelector('.ink-canvas');
      // dispatchEvent로 만든 포인터는 브라우저의 실제 캡처 목록에 없다.
      canvas.setPointerCapture = () => {};
      window.point = (type, kind, id, x, extra={}) => {
        const r = canvas.getBoundingClientRect();
        const event = new PointerEvent(type, {
          bubbles: true, cancelable: true, pointerType: kind, pointerId: id,
          button: 0, buttons: type === 'pointerup' ? 0 : 1, isPrimary: true,
          clientX: r.left + r.width*x, clientY: r.top + r.height*.3, ...extra
        });
        canvas.dispatchEvent(event);
      };
    }""")
    return editor


def test_pen_takes_over_touch_and_ignores_late_cancel_and_moves(pointers):
    page = pointers
    assert page.evaluate("""() => {
      point('pointerdown', 'touch', 20, .1);
      point('pointermove', 'touch', 20, .2);
      return Ink.drawing?.strokes.length === 1 && Ink.strokes(0).length === 0;
    }""")
    page.evaluate("""() => {
      point('pointerdown', 'pen', 30, .5, {isPrimary:false});
      point('lostpointercapture', 'touch', 20, .2);
      point('pointercancel', 'touch', 20, .2);
      point('pointerdown', 'touch', 21, .2);
      point('pointermove', 'pen', 30, .6);
      point('pointerup', 'pen', 30, .7);
      point('pointerdown', 'touch', 22, .8);
      point('pointerup', 'touch', 22, .8);
    }""")
    page.wait_for_timeout(450)
    page.evaluate("""() => {
      point('pointermove', 'touch', 21, .9);
      point('pointerup', 'touch', 21, .9);
    }""")
    assert page.evaluate("Ink.drawing === null && Ink.history.length === 1")
    assert page.evaluate("Ink.strokes(0).length") == 1
    xs = page.evaluate("Ink.strokes(0)[0].points.map(p => p[0])")
    assert xs == pytest.approx([.5, .6, .7], abs=.003)
    page.locator('#inkUndo').click()
    assert page.evaluate("Ink.strokes(0).length === 0 && Ink.redo.length === 1")
    page.evaluate("""() => {
      point('pointerdown', 'touch', 23, .1);
      point('pointerup', 'touch', 23, .1);
      point('pointerover', 'pen', 30, .4, {buttons:0});
      point('pointerdown', 'touch', 24, .2);
      point('pointerup', 'touch', 24, .2);
    }""")
    page.wait_for_timeout(150)
    assert page.evaluate("Ink.strokes(0).length === 0 && Ink.redo.length === 1")
    page.locator('#inkRedo').click()
    assert page.evaluate("Ink.strokes(0).length") == 1


def test_wide_contact_multitouch_and_cancellation_never_change_history(pointers):
    page = pointers
    page.evaluate("""() => {
      point('pointerdown', 'touch', 10, .1, {width:100, height:75});
      point('pointerup', 'touch', 10, .2);
      point('pointerdown', 'touch', 11, .3);
      point('pointermove', 'touch', 11, .35, {width:80, height:70});
      point('pointerup', 'touch', 11, .4);
      point('pointerdown', 'touch', 12, .3);
      point('pointerdown', 'touch', 13, .5, {isPrimary:false});
      point('pointerup', 'touch', 13, .6, {isPrimary:false});
      point('pointerup', 'touch', 12, .4);
      point('pointerdown', 'touch', 14, .3);
      point('pointercancel', 'touch', 14, .3);
      point('pointerdown', 'touch', 15, .3);
      document.getElementById('viewport').dispatchEvent(new PointerEvent('pointerdown', {
        pointerType:'touch', pointerId:16, cancelable:true
      }));
      point('pointerup', 'touch', 15, .4);
      point('pointerdown', 'pen', 20, .3);
      point('lostpointercapture', 'pen', 20, .3);
      point('pointerup', 'pen', 20, .3);
      point('pointerdown', 'pen', 21, .3);
      point('pointermove', 'pen', 21, .4, {buttons:0});
      point('pointerup', 'pen', 21, .4);
      point('pointerdown', 'pen', 22, .3);
      window.dispatchEvent(new Event('blur'));
      point('pointerup', 'pen', 22, .3);
    }""")
    assert page.evaluate("Ink.drawing === null && !Ink.dirty && !Ink.history.length")
    assert page.evaluate("archive.ink.pages") == []


def test_touch_preview_undo_redo_and_eraser_preemption(pointers):
    page = pointers
    page.evaluate("""() => {
      point('pointerdown', 'touch', 1, .2);
      point('pointerup', 'touch', 1, .3);
      point('lostpointercapture', 'touch', 1, .3);
      point('pointerdown', 'mouse', 2, .3);
      point('pointerup', 'mouse', 2, .3);
    }""")
    page.wait_for_function("Ink.drawing === null && Ink.history.length === 1")
    page.locator('#inkTool').select_option('object')
    assert page.evaluate("""() => {
      point('pointerdown', 'touch', 4, .25);
      return Ink.drawing.strokes.length === 0 && Ink.strokes(0).length === 1;
    }""")
    page.evaluate("""() => {
      point('pointermove', 'pen', 5, .3, {buttons:0});
      point('pointerup', 'touch', 4, .25);
    }""")
    assert page.evaluate("Ink.strokes(0).length === 1 && Ink.history.length === 1")
    page.locator('#inkTool').select_option('pen')
    page.evaluate("""() => {
      point('pointerdown', 'pen', 5, .25, {button:5, buttons:32});
      point('pointerup', 'pen', 5, .25, {button:5});
    }""")
    assert page.evaluate("Ink.strokes(0).map(stroke => stroke.tool)") == ["pen", "erase"]
    page.locator('#inkUndo').click()
    assert page.evaluate("Ink.strokes(0).length") == 1


def test_native_touch_mouse_move_tool_and_saved_pen_preference(editor):
    page = editor
    page.wait_for_function("document.querySelector('.ink-canvas').clientHeight > 100")
    canvas = page.locator('.ink-canvas').first
    canvas.tap()
    page.wait_for_function("Ink.drawing === null && Ink.strokes(0).length === 1")
    assert page.evaluate("Ink.strokes(0)[0].points.length") == 1
    page.locator('#inkPenOnly').check()
    canvas.tap()
    assert page.evaluate("Ink.drawing === null && Ink.strokes(0).length === 1")
    box = canvas.bounding_box()
    view = page.locator('#viewport').bounding_box()
    page.mouse.click(box["x"] + 100, view["y"] + view["height"] / 2)
    assert page.evaluate("Ink.strokes(0).length") == 2
    page.locator('#inkTool').select_option('move')
    assert canvas.evaluate("c => getComputedStyle(c).pointerEvents") == "none"
    assert page.locator('#viewport').evaluate("v => getComputedStyle(v).touchAction") != "none"
    page.reload()
    player_tests.wait_for_player_install(page)
    page.locator('#markupEdit').click()
    assert page.locator('#inkPenOnly').is_checked()
    page.evaluate("() => { Storage.prototype.setItem = () => { throw Error('blocked'); }; }")
    page.locator('#inkPenOnly').uncheck()
    assert "현재 화면에만" in page.locator('#inkStatus').inner_text()


@pytest.mark.parametrize("page", ["chromium"], indirect=True)
def test_browser_capture_hands_stroke_from_touch_to_pen(editor):
    """Use Chromium's input pipeline, including pointer capture and release."""
    page = editor
    canvas = page.locator('.ink-canvas').first
    box = canvas.bounding_box()
    view = page.locator('#viewport').bounding_box()
    x = box['x'] + box['width'] * .2
    y = view['y'] + view['height'] / 2
    client = page.context.new_cdp_session(page)
    client.send('Input.dispatchTouchEvent', {
        'type': 'touchStart', 'touchPoints': [{'x': x, 'y': y, 'id': 1}],
    })
    assert page.evaluate("Ink.drawing?.kind") == "touch"
    pen = {'pointerType': 'pen', 'button': 'left', 'clickCount': 1, 'x': x + 120, 'y': y}
    client.send('Input.dispatchMouseEvent', {**pen, 'type': 'mousePressed', 'buttons': 1})
    assert page.evaluate("Ink.drawing?.kind") == "pen"
    client.send('Input.dispatchMouseEvent', {**pen, 'type': 'mouseReleased', 'x': x + 180})
    client.send('Input.dispatchTouchEvent', {'type': 'touchEnd', 'touchPoints': []})
    assert page.evaluate("Ink.drawing === null && Ink.history.length === 1")
    stroke = page.evaluate("Ink.strokes(0)[0]")
    assert stroke['points'][0][0] == pytest.approx(.2 + 120 / box['width'], abs=.003)
    assert stroke['points'][-1][0] == pytest.approx(.2 + 180 / box['width'], abs=.003)


def test_pen_only_uses_tool_type_for_identical_single_contacts(pointers):
    page = pointers
    page.locator('#inkPenOnly').check()
    for kind, expected in [("touch", 0), ("", 0), ("unknown", 0), ("pen", 1)]:
        page.evaluate("""kind => {
          const size = {width:2, height:2, pressure:.5};
          point('pointerdown', kind, 7, .4, size);
          point('pointerup', kind, 7, .4, size);
        }""", kind)
        page.wait_for_timeout(130)
        assert page.evaluate("Ink.strokes(0).length") == expected, kind


def test_stationary_pen_blocks_late_hand_until_a_new_touch(pointers):
    page = pointers
    page.evaluate("point('pointerdown', 'pen', 20, .2)")
    page.wait_for_timeout(450)
    page.evaluate("""() => {
      point('pointerdown', 'touch', 1, .6);
      point('pointermove', 'pen', 20, .3);
      point('pointerup', 'pen', 20, .4);
    }""")
    page.wait_for_timeout(450)
    page.evaluate("""() => {
      point('pointermove', 'touch', 1, .7);
      point('pointerup', 'touch', 1, .8);
      point('pointerdown', 'touch', 2, .9);
      point('pointerup', 'touch', 2, .9);
    }""")
    page.wait_for_function("Ink.drawing === null")
    xs = page.evaluate("Ink.strokes(0).map(s => s.points[0][0])")
    assert xs == pytest.approx([.2, .9], abs=.003)
    assert page.evaluate("Ink.history.length") == 2


def test_pen_preference_and_history_controls_fit_on_small_screens(editor):
    page = editor
    page.locator('#scoreExpand').click()
    for width, height in [(320, 568), (390, 844), (844, 390)]:
        page.set_viewport_size({'width': width, 'height': height})
        assert page.evaluate("""() => {
          const rect = id => document.getElementById(id).getBoundingClientRect();
          const pen = rect('inkPenOnly'), tool = rect('inkTool');
          const custom = document.getElementById('inkCustom');
          const bar = document.getElementById('inkToolbar');
          return pen.left > tool.right && pen.top >= tool.top && pen.bottom <= tool.bottom &&
            rect('inkUndo').top === rect('inkRedo').top && bar.scrollWidth <= bar.clientWidth &&
            (custom.type !== 'text' || custom.scrollWidth <= custom.clientWidth);
        }""")
