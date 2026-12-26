# SPDX-License-Identifier: GPL-3.0-only
"""The page and score reach their ends without resizing each other's scroll range."""

import os

import pytest

from tests import test_web_follow as follow_tests
from tests import test_web_player as player_tests

page = player_tests.page
web_url = player_tests.web_url
follow_files = follow_tests.follow_files

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_WEB_TESTS") != "1", reason="RUN_WEB_TESTS=1 and browser runtimes required"
)


def scroll_state(page):
    return page.evaluate("""() => {
      const view = document.getElementById('viewport'), root = document.scrollingElement;
      return {page: scrollY, pageMax: root.scrollHeight - root.clientHeight,
        score: view.scrollTop, scoreMax: view.scrollHeight - view.clientHeight,
        height: view.clientHeight,
        footer: document.querySelector('footer').getBoundingClientRect().bottom,
        position: MagicPlayer.state().position, follow: document.getElementById('follow').checked};
    }""")


def wait_at_bottom(page, target):
    page.wait_for_function("""target => {
      const el = target === 'page' ? document.scrollingElement :
        document.getElementById('viewport');
      return Math.abs(el.scrollTop - (el.scrollHeight - el.clientHeight)) <= 1;
    }""", arg=target)


@pytest.mark.parametrize("size", [(1180, 820), (768, 1024), (390, 844)])
@pytest.mark.parametrize("kind", ["pdf", "gp"])
def test_hidden_options_have_independent_sliders_and_stable_bottom(page, follow_files, size, kind):
    page.set_viewport_size(dict(zip(("width", "height"), size)))
    player_tests.open_study(page, follow_files[kind])
    page.locator("#optionsToggle").click()
    follow_tests.wait_centered(page)
    assert page.locator("#scrollControls").is_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    timing = page.evaluate("JSON.stringify(MagicPlayer.archive().timing)")
    # A real range drag must move only the outer document and keep following enabled.
    track = page.locator("#pageScroll").bounding_box()
    initial = scroll_state(page)
    toolbar = page.locator(".score-toolbar")
    toolbar_y = toolbar.bounding_box()["y"]
    page.mouse.move(track["x"] + track["width"] / 2, track["y"] + 8)
    page.mouse.down()
    page.mouse.move(track["x"] + track["width"] / 2,
                    track["y"] + track["height"] - 8, steps=8)
    page.mouse.up()
    wait_at_bottom(page, "page")
    scrolled = scroll_state(page)
    moved = toolbar.bounding_box()
    assert moved["y"] == pytest.approx(toolbar_y - (scrolled["page"] - initial["page"]), abs=1)
    assert moved["y"] + moved["height"] <= 1
    assert scrolled["score"] == pytest.approx(initial["score"], abs=1)
    assert scrolled["follow"] and scrolled["position"] == initial["position"]
    page.locator("#pageScroll").press("Home")
    page.wait_for_function("scrollY === 0")
    page.locator("#pageScroll").press("ArrowDown")
    page.wait_for_function("scrollY > 0")
    page.locator("#pageScroll").press("ArrowUp")
    page.wait_for_function("scrollY === 0")
    page.locator("#pageScroll").press("End")
    wait_at_bottom(page, "page")
    before = scroll_state(page)
    assert before["page"] > 0 and before["follow"]
    assert before["footer"] <= size[1] + 1
    for _ in range(4):
        page.wait_for_timeout(120)
        assert scroll_state(page) == pytest.approx(before, abs=1)

    page.locator("#scoreScroll").press("End")
    wait_at_bottom(page, "score")
    bottom = scroll_state(page)
    assert bottom["score"] > before["score"] + 100
    assert bottom["page"] == before["page"]
    assert not bottom["follow"] and bottom["position"] == before["position"]
    page.wait_for_timeout(300)
    assert scroll_state(page) == pytest.approx(bottom, abs=1)
    page.locator("#pageScroll").press("Home")
    page.wait_for_function("scrollY === 0")
    assert scroll_state(page)["score"] == pytest.approx(bottom["score"], abs=1)
    assert page.evaluate("JSON.stringify(MagicPlayer.archive().timing)") == timing

    page.locator("#scoreExpand").click()
    assert page.locator("#scrollControls").is_hidden()
    page.keyboard.press("Escape")
    assert page.locator("#scrollControls").is_visible()
    page.locator("#optionsToggle").click()
    assert page.locator("#scrollControls").is_hidden()


def test_wheel_and_resize_keep_document_bottom_reachable(page, follow_files):
    player_tests.open_study(page, follow_files["pdf"])
    page.locator("#optionsToggle").click()
    page.locator("#follow").uncheck()
    for width, height in [(1180, 820), (1024, 768), (768, 1024)]:
        page.set_viewport_size({"width": width, "height": height})
        # ResizeObserver가 악보 크기를 맞춘 뒤 휠 동작의 기준값을 읽는다.
        page.wait_for_function("""() => {
          const view = document.getElementById('viewport');
          const paper = document.getElementById('paper');
          return Math.abs(paper.clientWidth - view.clientWidth) <= 1 &&
            Math.abs(parseFloat(getComputedStyle(paper).paddingTop) - view.clientHeight / 2) <= 1;
        }""")
        page.evaluate("scrollTo(0, document.scrollingElement.scrollHeight)")
        wait_at_bottom(page, "page")
        before = scroll_state(page)
        page.mouse.move(4, height - 20)
        page.mouse.wheel(0, 800)
        page.wait_for_timeout(300)
        assert scroll_state(page) == pytest.approx(before, abs=1)
        assert before["footer"] <= height + 1


@pytest.mark.parametrize("tab", ["#tabFile", "#tabPractice"])
def test_empty_score_slider_is_disabled(page, tab):
    page.locator(tab).click()
    # 옵션을 접자마자 End를 눌러도 이전 탭의 스크롤 길이를 쓰면 안 된다.
    page.locator("#optionsToggle").evaluate("""button => {
      button.addEventListener('click', () => {
        const root = document.scrollingElement;
        window.rangeAfterToggle = {
          maximum: Number(document.getElementById('pageScroll').max),
          bottom: root.scrollHeight - root.clientHeight,
        };
      }, {once: true});
    }""")
    page.locator("#optionsToggle").click()
    limits = page.evaluate("window.rangeAfterToggle")
    assert limits["maximum"] == limits["bottom"] > 0
    page.locator("#pageScroll").press("End")
    wait_at_bottom(page, "page")
    page.wait_for_function("document.getElementById('scoreScroll').disabled")
