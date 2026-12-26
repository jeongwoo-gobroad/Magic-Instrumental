# SPDX-License-Identifier: GPL-3.0-only
"""Control geometry with actual browser fonts and the scroll rails present."""

import os

import pytest

from tests import test_web_player as player_tests

page = player_tests.page
web_url = player_tests.web_url
pytestmark = pytest.mark.skipif(os.environ.get("RUN_WEB_TESTS") != "1", reason="Browser opt-in")


@pytest.mark.parametrize("width,font", [(320, 16), (320, 24), (390, 20), (701, 24), (1440, 16)])
def test_controls_fit_their_columns_and_count_label_stays_separate(page, width, font):
    player_tests.wait_for_player_install(page)
    page.set_viewport_size({"width": width, "height": 844})
    page.evaluate("px => document.documentElement.style.fontSize = px + 'px'", font)
    page.locator("#tabPractice").click()
    page.locator("#count").check()
    bars = page.get_by_role("combobox", name="시작 전 드럼 카운트 마디 수")
    bars.select_option("4")
    assert bars.evaluate("""el => {
      const label = el.parentElement.querySelector('label');
      const range = document.createRange();
      range.selectNodeContents(label.lastChild);
      const text = range.getBoundingClientRect(), select = el.getBoundingClientRect();
      const aligned = Math.abs(text.top + text.height / 2 - select.top - select.height / 2) < 2;
      return select.height >= 44 && (aligned && select.left - text.right >= 10 ||
        select.top - text.bottom >= 6);
    }""")
    for tab in ("#tabFile", "#tabAudio", "#tabSession", "#tabPractice"):
        page.locator(tab).click()
        assert page.evaluate("""() => [...document.querySelectorAll(
          'aside, .card, .count-in, .jump, .range-pair, .score-toolbar, .app-header, button, label'
        )].filter(el => el.clientWidth && !el.closest('details:not([open]) .header-popover'))
          .every(el => el.scrollWidth <= el.clientWidth + 1)"""), tab
    page.locator("#optionsToggle").click()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert page.locator("#floatSettings summary").evaluate("""el => {
      const r = el.getBoundingClientRect();
      return r.right < document.getElementById('scrollControls').getBoundingClientRect().left &&
        el.contains(document.elementFromPoint(r.x + r.width/2, r.y + r.height/2));
    }""")
    page.locator("#optionsToggle").click()
    assert bars.is_visible()
    assert bars.input_value() == "4"
    assert page.locator("#count").is_checked()


@pytest.mark.parametrize("width,height", [(320, 568), (844, 390)])
def test_expanded_ink_controls_leave_room_for_the_transport(page, width, height):
    player_tests.wait_for_player_install(page)
    page.set_viewport_size({"width": width, "height": height})
    page.locator("#scoreExpand").click()
    page.locator("#markupEdit").click()
    assert page.locator("#inkToolbar").is_visible()
    page.wait_for_function("""() => {
      const view = document.getElementById('viewport').getBoundingClientRect();
      const buttons = document.getElementById('floatingTransport').getBoundingClientRect();
      const tools = document.querySelector('.score-toolbar').getBoundingClientRect();
      const pen = document.getElementById('inkTool').getBoundingClientRect();
      return buttons.top >= view.top && buttons.bottom <= view.bottom &&
        pen.top >= tools.top && pen.bottom <= tools.bottom &&
        document.documentElement.scrollWidth <= innerWidth;
    }""")
    page.locator("#inkTool").select_option("erase")
    page.locator("#markupEdit").click()
    assert page.locator("#inkToolbar").is_hidden()
    assert page.locator("#markupEdit svg").count() == 1
    page.keyboard.press("Escape")
    assert page.locator("#optionsSidebar").is_visible()
