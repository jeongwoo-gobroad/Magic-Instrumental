# SPDX-License-Identifier: GPL-3.0-only
import os

import pytest

from tests import test_web_player as player_tests

page = player_tests.page
web_url = player_tests.web_url
pytestmark = pytest.mark.skipif(os.environ.get("RUN_WEB_TESTS") != "1", reason="Browser opt-in")


@pytest.fixture(autouse=True)
def installed_player(page):
    player_tests.wait_for_player_install(page)


def test_options_icon_uses_theme_ink_when_open_and_closed(page):
    toggle = page.locator("#optionsToggle")
    for mode, background in (("dark", None), ("dark", "#11002d"), ("light", "#fff1dc")):
        page.locator("#themeSettings summary").click()
        page.locator("#themeMode").select_option(mode)
        if background:
            page.locator("#themeBackground").fill(background)
        page.keyboard.press("Escape")
        for expanded in ("true", "false"):
            assert toggle.get_attribute("aria-expanded") == expanded
            assert toggle.evaluate("""el => {
              const ink = getComputedStyle(el.querySelector('svg')).stroke;
              return ink === getComputedStyle(document.body).color &&
                ink !== getComputedStyle(el).backgroundColor;
            }""")
            toggle.click()


def test_mode_colors_persist_reset_and_mobile_layout(page):
    page.set_viewport_size({"width": 390, "height": 844})
    page.locator("#themeSettings summary").click()
    page.locator("#themeMode").select_option("light")
    page.locator("#themeForeground").fill("#312211")
    page.locator("#themeBackground").fill("#fff1dc")
    assert page.evaluate("getComputedStyle(document.body).backgroundColor") == "rgb(255, 241, 220)"
    assert page.evaluate("getComputedStyle(document.body).color") == "rgb(49, 34, 17)"
    page.locator("#themeMode").select_option("dark")
    page.locator("#themeBackground").fill("#091326")
    page.reload()
    player_tests.wait_for_player_install(page)
    page.locator("#themeSettings summary").click()
    assert page.locator("#themeBackground").input_value() == "#091326"
    page.locator("#themeReset").click()
    page.locator("#themeMode").select_option("light")
    assert page.locator("#themeBackground").input_value() == "#fff1dc"
    assert page.locator("#themeForeground").input_value() == "#312211"
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert not page.evaluate("MagicPlayer.state().playing")


def test_malformed_and_unavailable_storage_preserves_controls(page):
    page.evaluate("localStorage.setItem('magic-theme-colors', '{broken')")
    page.reload()
    player_tests.wait_for_player_install(page)
    page.locator("#themeSettings summary").click()
    page.locator("#themeMode").select_option("light")
    assert page.locator("#themeBackground").input_value() == "#f0f2ef"
    page.evaluate("() => { Storage.prototype.setItem = () => { throw new Error('blocked'); }; }")
    page.locator("#themeBackground").fill("#fff1dc")
    assert page.evaluate("getComputedStyle(document.body).backgroundColor") == "rgb(255, 241, 220)"
    assert "저장할 수 없어" in page.locator("#themeColorStatus").inner_text()
    page.locator("#theme").click()
    page.locator("#theme").click()
    assert page.locator("#themeBackground").input_value() == "#fff1dc"
