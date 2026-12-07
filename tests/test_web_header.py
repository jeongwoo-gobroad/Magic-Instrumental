# SPDX-License-Identifier: GPL-3.0-only
import os

import pytest

from tests import test_web_player as player_tests

page = player_tests.page
web_url = player_tests.web_url
pytestmark = pytest.mark.skipif(os.environ.get("RUN_WEB_TESTS") != "1", reason="Browser opt-in")


@pytest.mark.first_visit
@pytest.mark.parametrize("width,mode", [(320, "light"), (390, "dark"), (1440, "light")])
def test_first_visit_guide_acknowledgement_and_replay(page, width, mode):
    player_tests.wait_for_player_install(page)
    page.set_viewport_size({"width": width, "height": 844})
    page.evaluate("mode => document.documentElement.dataset.theme = mode", mode)
    guide = page.locator("#headerGuide")
    page.locator("#guideDone").wait_for(state="visible")
    page.wait_for_function("""() => {
      const card=document.querySelector('.guide-card').getBoundingClientRect();
      const spot=document.querySelector('#guideSpotlight').getBoundingClientRect();
      const target=document.querySelector('#optionsToggle').getBoundingClientRect();
      return card.left>=0 && card.right<=innerWidth && card.top>=0 && card.bottom<=innerHeight &&
        Math.abs(spot.left-target.left+5)<1 && Math.abs(spot.top-target.top+5)<1;
    }""")
    assert guide.evaluate("el => el.contains(document.activeElement)")
    assert not page.evaluate("MagicPlayer.state().playing || MagicPlayer.state().metro")
    page.keyboard.press("Tab")
    assert guide.evaluate("""el => document.activeElement === document.body ||
      el.contains(document.activeElement)""")
    page.locator("#guideDone").click()
    assert not guide.evaluate("el => el.open")
    assert page.evaluate("localStorage.getItem('magic-header-guide-v1')") == "seen"
    page.locator("#optionsToggle").click()
    assert page.locator("#optionsToggle").get_attribute("aria-expanded") == "false"
    page.reload()
    player_tests.wait_for_player_install(page)
    assert not guide.evaluate("el => el.open")
    page.locator("#guideReplay").scroll_into_view_if_needed()
    original_y = page.evaluate("scrollY")
    page.locator("#guideReplay").click()
    assert guide.evaluate("el => el.open")
    assert page.evaluate("scrollY") == 0
    page.keyboard.press("Escape")
    assert not guide.evaluate("el => el.open")
    assert abs(page.evaluate("scrollY") - original_y) <= 1
    assert page.locator("#guideReplay").evaluate("el => el === document.activeElement")


def test_first_visit_guide_remains_dismissible_without_storage(page):
    player_tests.wait_for_player_install(page)
    page.add_init_script("""
      Storage.prototype.getItem = Storage.prototype.setItem = () => {
        throw new DOMException('Storage is blocked', 'SecurityError');
      };
    """)
    page.reload()
    page.locator("#guideDone").click()
    assert not page.locator("#headerGuide").evaluate("el => el.open")
    page.locator("#optionsToggle").click()
    assert page.locator("#optionsToggle").get_attribute("aria-expanded") == "false"


@pytest.mark.parametrize("width", [320, 390, 820, 1440])
def test_header_popovers_do_not_shift_score_or_overflow(page, width):
    player_tests.wait_for_player_install(page)
    page.set_viewport_size({"width": width, "height": 900})
    for mode in ("light", "dark"):
        page.locator("#themeSettings summary").click()
        page.locator("#themeMode").select_option(mode)
        page.locator("#themeSettings .panel-close").click()
        for visible in (False, True):
            page.locator("#optionsToggle").click()
            expanded = page.locator("#optionsToggle").get_attribute("aria-expanded")
            assert expanded == str(visible).lower()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            assert page.locator("header").bounding_box()["height"] <= (120 if width <= 700 else 90)
            for control in ("#metro", "#metroSettings summary", "#optionsToggle", "#theme",
                            "#themeSettings summary"):
                assert page.locator(control).evaluate("""el => {
                  const r=el.getBoundingClientRect();
                  return r.left>=0 && r.right<=innerWidth && r.top>=0 &&
                    el.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2));
                }""")
            top = page.locator("main").bounding_box()["y"]
            page.locator("#metroSettings summary").click()
            assert page.locator("#linked").is_visible()
            page.locator("#bpm").fill("103.7")
            page.locator("#bpm").press("Tab")
            page.locator("#beats").fill("16")
            page.locator("#beats").press("Tab")
            assert "103.7" in page.locator("#effective").inner_text()
            assert abs(page.locator("main").bounding_box()["y"] - top) < 1
            page.locator("#themeSettings summary").click()
            assert not page.locator("#metroSettings").evaluate("el => el.open")
            panel = page.locator(".theme-controls").bounding_box()
            assert panel["x"] >= 0 and panel["x"] + panel["width"] <= width
            page.keyboard.press("Escape")
            assert not page.locator("#themeSettings").evaluate("el => el.open")
            summary = page.locator("#themeSettings summary")
            assert summary.evaluate("el => el === document.activeElement")
    assert not page.evaluate("MagicPlayer.state().playing || MagicPlayer.state().metro")


@pytest.mark.parametrize("width", [390, 820, 1440])
def test_metronome_stays_right_of_logo_when_collapsed_and_expanded(page, width):
    player_tests.wait_for_player_install(page)
    page.set_viewport_size({"width": width, "height": 1000})
    page.evaluate("window.savedMetro = document.querySelector('#metro')")
    original_x = page.locator(".metronome").bounding_box()["x"]
    if width > 700:
        assert abs(original_x - page.locator("#scoreArea").bounding_box()["x"]) <= 1
    for collapsed in (False, True):
        if collapsed:
            page.locator("#optionsToggle").click()
        if width > 700:
            assert abs(page.locator(".metronome").bounding_box()["x"] - original_x) <= 1
        page.locator("#scoreExpand").click()
        assert page.locator("#scoreArea .app-header #metro").is_visible()
        assert page.evaluate("savedMetro === document.querySelector('#metro')")
        brand = page.locator(".app-brand").bounding_box()
        metro = page.locator(".metronome").bounding_box()
        assert metro["x"] >= brand["x"] + brand["width"]
        if width > 700:
            assert abs(metro["x"] - original_x) <= 1
        assert metro["y"] + metro["height"] <= page.locator(".score-toolbar").bounding_box()["y"]
        page.locator("#metroSettings summary").click()
        page.locator("#bpm").fill("108.5")
        page.locator("#bpm").press("Tab")
        page.keyboard.press("Escape")
        assert page.locator("#scoreExpand").get_attribute("aria-pressed") == "true"
        page.keyboard.press("Escape")
        assert page.locator("body > .app-header #metro").is_visible()
        assert page.locator("#bpm").input_value() == "108.5"
    assert not page.evaluate("MagicPlayer.state().playing || MagicPlayer.state().metro")
