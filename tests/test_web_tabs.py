# SPDX-License-Identifier: GPL-3.0-only
"""Only the active group is operable, including after layout changes."""

import os

import pytest

from tests import test_web_player as player_tests

page = player_tests.page
web_url = player_tests.web_url
pytestmark = pytest.mark.skipif(os.environ.get("RUN_WEB_TESTS") != "1", reason="Browser opt-in")


def assert_group(page, tab, panel):
    assert page.locator('[role=tab][aria-selected=true]').evaluate("el => el.id") == tab
    assert page.locator('[role=tab][tabindex="0"], [role=tab]:not([tabindex])').count() == 1
    assert page.locator("#" + tab).evaluate("el => el.tabIndex === 0")
    assert page.locator('[role=tabpanel]:visible').evaluate("el => el.id") == panel
    assert page.locator("#" + panel).get_attribute("aria-labelledby") == tab
    assert page.locator("#" + tab).get_attribute("aria-controls") == panel
    assert page.locator("#commonPlayer #play").is_visible()


def test_option_groups_keyboard_and_restoration(page):
    player_tests.wait_for_player_install(page)
    assert_group(page, "tabFile", "filePanel")
    page.locator("#tabFile").press("ArrowRight")
    assert_group(page, "tabAudio", "audioPanel")
    assert page.locator("#audioEmpty").is_visible()
    page.locator("#chooseFile").click()
    page.keyboard.press("ArrowLeft")
    assert_group(page, "tabSession", "ensemblePanel")
    page.locator("#memberName").fill("Practice")
    page.locator("#tabSession").press("Home")
    assert_group(page, "tabFile", "filePanel")
    page.keyboard.press("End")
    assert_group(page, "tabSession", "ensemblePanel")
    page.keyboard.press("ArrowLeft")
    assert_group(page, "tabPractice", "practicePanel")
    page.locator("#count").check()
    page.locator("#optionsToggle").click()
    assert page.locator('[role=tabpanel]:visible').count() == 0
    page.locator("#optionsToggle").click()
    page.locator("#scoreExpand").click()
    page.keyboard.press("Escape")
    assert_group(page, "tabPractice", "practicePanel")
    assert page.locator("#count").is_checked()
    page.locator("#tabSession").click()
    assert page.locator("#memberName").input_value() == "Practice"


@pytest.mark.parametrize("width,height", [(320, 568), (844, 390), (1180, 600)])
def test_switch_from_bottom_of_long_menu_shows_new_controls(page, width, height):
    player_tests.wait_for_player_install(page)
    page.set_viewport_size({"width": width, "height": height})
    page.locator("#tabPractice").click()
    page.locator("#loopControls").evaluate("el => el.scrollIntoView({block:'end'})")
    for tab, panel in (("tabSession", "ensemblePanel"), ("tabFile", "filePanel"),
                       ("tabAudio", "audioPanel")):
        page.locator("#" + tab).click()
        assert_group(page, tab, panel)
        bar = page.locator(".option-tabs").bounding_box()
        top = page.locator("#" + panel).bounding_box()["y"]
        assert bar["y"] >= -1
        assert bar["y"] + bar["height"] <= top <= height - 100
