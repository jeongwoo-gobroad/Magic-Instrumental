# SPDX-License-Identifier: GPL-3.0-only
import os
import zipfile
from pathlib import Path

import pytest

from practice_player.magic_import import import_magic, load_imported
from tests import test_web_player as player_tests
from tests.test_annotations import ink
from tests.test_magic_import import make_package, workspace

page = player_tests.page
web_url = player_tests.web_url
pytestmark = pytest.mark.skipif(os.environ.get("RUN_WEB_TESTS") != "1", reason="Browser opt-in")


def draw(page, x1, y1, x2, y2):
    canvas = page.locator('.ink-canvas').first
    page.locator('#viewport').scroll_into_view_if_needed()
    canvas.evaluate('''(c,p) => {
      const v = document.getElementById('viewport'), r = c.getBoundingClientRect();
      const view = v.getBoundingClientRect();
      v.scrollTop += r.top + r.height*p.y - view.top - v.clientHeight/2;
      v.scrollLeft += r.left + r.width*p.x - view.left - v.clientWidth/2;
    }''', {'x': (x1 + x2) / 2, 'y': (y1 + y2) / 2})
    page.evaluate('() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))')
    box = canvas.bounding_box()
    assert canvas.evaluate('''(c,p) => {
      const r = c.getBoundingClientRect();
      return document.elementFromPoint(r.x+r.width*p.x, r.y+r.height*p.y) === c;
    }''', {'x': x1, 'y': y1}), page.evaluate('''() => ({
      viewport: document.getElementById('viewport').getBoundingClientRect().toJSON(),
      canvas: document.querySelector('.ink-canvas').getBoundingClientRect().toJSON(),
      enabled: Ink.enabled, tool: document.getElementById('inkTool').value
    })''')
    page.mouse.move(box['x'] + box['width'] * x1, box['y'] + box['height'] * y1)
    page.mouse.down()
    assert page.evaluate('Ink.drawing !== null')
    page.mouse.move(box['x'] + box['width'] * x2, box['y'] + box['height'] * y2, steps=10)
    page.mouse.up()


def test_pen_erasers_save_desktop_roundtrip_and_parts(page, tmp_path):
    source = make_package(tmp_path / 'input', gp=True)
    player_tests.open_study(page, source)
    page.locator('#markupToggle').click()
    page.locator('#inkTool').select_option('pen')
    draw(page, .1, .2, .7, .2)
    assert page.evaluate('archive.ink.pages[0].strokes.length') == 1
    assert not page.locator('#follow').is_checked()
    page.locator('#inkTool').select_option('erase')
    draw(page, .4, .15, .4, .25)
    assert page.evaluate('archive.ink.pages[0].strokes[1].tool') == 'erase'
    alpha = page.evaluate('''() => {
      const c = document.querySelector('.ink-canvas');
      const x = Math.floor(c.width*.4), y = Math.floor(c.height*.2);
      return c.getContext('2d').getImageData(x,y,1,1).data[3];
    }''')
    assert alpha == 0
    page.locator('#inkUndo').click()
    assert page.evaluate('archive.ink.pages[0].strokes.length') == 1
    page.locator('#inkRedo').click()
    page.locator('#partSelect').select_option('1')
    page.wait_for_function('archive.activePart.track === 1')
    assert page.evaluate('Ink.strokes(0).length') == 0
    page.locator('#partSelect').select_option('2')
    page.wait_for_function('archive.activePart.track === 2')
    assert page.evaluate('Ink.strokes(0).length') == 2
    before = page.evaluate('archive.ink')
    page.locator('#markupToggle').click()
    assert page.locator('#inkToolbar').is_hidden()
    assert page.evaluate('archive.ink') == before
    page.locator('#markupToggle').click()
    page.locator('#zoom').select_option('1.5')
    assert page.evaluate('archive.ink') == before
    with page.expect_download() as received:
        page.locator('#inkSave').click()
    saved = tmp_path / 'saved.magic'
    received.value.save_as(saved)
    bundle = load_imported(Path(import_magic(saved, workspace(tmp_path))['bundle_path']))
    assert bundle['annotations'] == before
    with zipfile.ZipFile(source) as a, zipfile.ZipFile(saved) as b:
        assert all(a.read(n) == b.read(n) for n in a.namelist() if n != 'manifest.json')
    player_tests.open_study(page, saved)
    assert page.evaluate('archive.ink') == before
    page.locator('#inkTool').select_option('object')
    draw(page, .2, .2, .3, .2)
    assert page.evaluate('Ink.strokes(0).every(s => s.tool !== "pen")')
    page.locator('#inkUndo').click()
    assert page.evaluate('archive.ink') == before


def test_palette_pointer_cancel_and_phone_layout(page, tmp_path):
    player_tests.open_study(page, make_package(tmp_path / 'input'))
    page.locator('#markupToggle').click()
    assert page.locator('#inkColors button').count() == 7
    page.locator('#inkCustom').fill('#123456')
    assert page.evaluate('Ink.color') == '#123456'
    page.locator('#inkTool').select_option('pen')
    canvas = page.locator('.ink-canvas').first
    canvas.scroll_into_view_if_needed()
    box = canvas.bounding_box()
    page.mouse.move(box['x'] + 30, box['y'] + box['height'] * .2)
    page.mouse.down()
    page.evaluate('''() => {
      const c = document.querySelector('.ink-canvas');
      c.dispatchEvent(new PointerEvent('pointercancel', {pointerId:1}));
    }''')
    page.mouse.up()
    assert page.evaluate('Ink.drawing === null && archive.ink.pages.length === 0')
    page.set_viewport_size({'width': 390, 'height': 844})
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    assert page.evaluate('(d) => !!validateInk(d, archive.parts)', ink())
    malformed = ink()
    malformed['pages'][0]['strokes'][0]['color'] = 'url(x)'
    assert page.evaluate('''d => {
      try {validateInk(d, archive.parts);return false;}catch{return true;}
    }''', malformed)
