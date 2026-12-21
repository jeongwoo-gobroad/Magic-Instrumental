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
    assert page.locator("#themeBackground").input_value() == "#f3f5f9"
    page.evaluate("() => { Storage.prototype.setItem = () => { throw new Error('blocked'); }; }")
    page.locator("#themeBackground").fill("#fff1dc")
    assert page.evaluate("getComputedStyle(document.body).backgroundColor") == "rgb(255, 241, 220)"
    assert "저장할 수 없어" in page.locator("#themeColorStatus").inner_text()
    page.locator("#theme").click()
    page.locator("#theme").click()
    assert page.locator("#themeBackground").input_value() == "#fff1dc"


def test_system_theme_tracks_live_changes_and_restores_both_palettes(page):
    page.emulate_media(color_scheme="dark")
    page.reload()
    player_tests.wait_for_player_install(page)
    mode = page.locator("#themeMode")
    background = page.locator("#themeBackground")
    assert mode.input_value() == "system"
    assert page.locator("html").get_attribute("data-theme") == "dark"
    assert page.evaluate("localStorage.getItem('magic-theme')") is None
    page.locator("#themeSettings summary").click()
    background.fill("#112244")
    page.emulate_media(color_scheme="light")
    page.wait_for_function("document.documentElement.dataset.theme === 'light'")
    assert mode.input_value() == "system"
    assert background.input_value() == "#f3f5f9"
    background.fill("#fff1dc")
    page.keyboard.press("Escape")

    page.locator("#theme").click()
    assert mode.input_value() == "dark"
    assert page.evaluate("localStorage.getItem('magic-theme')") == "dark"
    assert background.input_value() == "#112244"
    page.reload()
    player_tests.wait_for_player_install(page)
    assert page.locator("html").get_attribute("data-theme") == "dark"
    page.locator("#themeSettings summary").click()
    mode.select_option("system")
    assert background.input_value() == "#fff1dc"
    assert page.evaluate("localStorage.getItem('magic-theme')") == "system"
    page.emulate_media(color_scheme="dark")
    page.wait_for_function("document.documentElement.dataset.theme === 'dark'")
    assert background.input_value() == "#112244"
    assert page.locator('meta[name="theme-color"]').get_attribute("content") == "#112244"
    page.reload()
    player_tests.wait_for_player_install(page)
    assert mode.input_value() == "system"
    assert background.input_value() == "#112244"


def test_manual_theme_stays_fixed_until_return_to_system(page):
    page.evaluate("localStorage.setItem('magic-theme', 'light')")
    page.emulate_media(color_scheme="light")
    page.reload()
    player_tests.wait_for_player_install(page)
    page.locator("#themeSettings summary").click()
    page.emulate_media(color_scheme="dark")
    page.wait_for_function("document.getElementById('themeMode').options[0].text.includes('다크')")
    assert page.locator("#themeMode").input_value() == "light"
    assert page.locator("html").get_attribute("data-theme") == "light"
    page.locator("#themeMode").select_option("system")
    assert page.locator("html").get_attribute("data-theme") == "dark"


def test_missing_system_preference_and_blocked_storage_keep_manual_theme_working(page):
    page.add_init_script("""
      window.matchMedia = undefined;
      Storage.prototype.getItem = Storage.prototype.setItem = () => {
        throw new DOMException('Storage is blocked', 'SecurityError');
      };
    """)
    page.reload()
    player_tests.wait_for_player_install(page)
    player_tests.dismiss_header_guide(page)
    assert page.locator("#themeMode").input_value() == "system"
    assert page.locator("html").get_attribute("data-theme") == "light"
    page.locator("#theme").click()
    assert page.locator("html").get_attribute("data-theme") == "dark"
    page.locator("#themeSettings summary").click()
    assert "현재 화면에만" in page.locator("#themeColorStatus").inner_text()
    page.locator("#themeMode").select_option("system")
    assert page.locator("html").get_attribute("data-theme") == "light"
