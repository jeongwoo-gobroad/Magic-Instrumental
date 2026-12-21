# SPDX-License-Identifier: GPL-3.0-only
"""Keep the published desktop upgrade paths distinct, including on small displays."""

import os

import pytest

import update
from practice_player import __version__
from tests.test_update import old_install, release
from tools.build_release import ROOT


def test_ordinary_upgrade_replaces_nested_code_after_the_362_migration(tmp_path):
    root = tmp_path / "installed"
    before = old_install(root)
    package = root / "practice_player"
    (package / "__init__.py").write_bytes(b'__version__ = "3.6.2"\n')
    (package / "desktop").mkdir()
    (package / "desktop/gui.py").write_bytes(b"# original packaged module\n")
    (package / "gui.py").write_bytes(b"# preserved local edits\n")
    archive, manifest = release(tmp_path, {
        "practice_player/desktop/__init__.py": b"",
        "practice_player/desktop/gui.py": b"# updated module\n",
    }, version=__version__)
    stage = tmp_path / "stage"
    names = update.stage_release(archive, manifest, stage)
    installed = []
    update.apply_release(root, stage, names, installed.append)
    assert installed == [root]
    assert update.installed_version(root) == __version__
    assert (package / "desktop/gui.py").read_bytes() == b"# updated module\n"
    assert (package / "gui.py").read_bytes() == b"# preserved local edits\n"
    for name in before.keys() - set(names):
        assert (root / name).read_bytes() == before[name]


@pytest.mark.skipif(os.getenv("RUN_WEB_TESTS") != "1", reason="Browser opt-in")
@pytest.mark.parametrize("engine", ["chromium", "webkit"])
def test_landing_update_routes_stay_readable_and_reachable(web_browser_pool, engine):
    with web_browser_pool(engine).new_context() as context:
        page = context.new_page()
        page.route("**/*", lambda route: route.abort())
        page.route("**/desktop-*.png", lambda route: route.fulfill(
            path=ROOT / "docs/images" / route.request.url.split("/")[-1]))
        page.route("https://guide.test/", lambda route: route.fulfill(
            path=ROOT / "landing/index.html"))
        page.goto("https://guide.test/")
        notice = page.locator('.hero a[href="#update"]')
        assert "새로워진 PC 앱" in page.locator(".hero-title").inner_text()
        assert "PC 앱" in page.locator(".hero-visual img").get_attribute("alt")
        assert "3.6.1 이하" in notice.inner_text() and "3.6.2 이상" in notice.inner_text()
        legacy = page.locator("#update #legacy-update")
        regular = page.locator("#update #regular-update")
        assert "3.6.1 이하" in legacy.inner_text()
        assert "반드시 새 업데이트 도구" in legacy.inner_text()
        assert "3.6.2 이상" in regular.inner_text()
        assert "종료하고 업데이트" in regular.inner_text()
        assert regular.locator('a[href$=".zip"]').count() == 0
        helper = legacy.locator("#updater-download")
        assert helper.get_attribute("href").endswith(
            f"/v{__version__}/Magic-Instrumental-Updater.zip"
        )
        assert page.locator("#install a[href$='.zip']").get_attribute("href") == (
            page.locator("#download").get_attribute("href")
        )
        assert "시스템 설정" in page.locator("#theme-colors").inner_text()
        colors = []
        for scheme in ("light", "dark", "light"):
            page.emulate_media(color_scheme=scheme)
            page.wait_for_function(
                "mode => getComputedStyle(document.documentElement).colorScheme === mode",
                arg=scheme,
            )
            page.wait_for_function("""mode => {
                const img = document.querySelector('.hero-visual img');
                return img.currentSrc.endsWith('desktop-' + mode + '.png')
                    && img.complete && img.naturalWidth > 0;
            }""", arg=scheme)
            colors.append(legacy.evaluate("el => getComputedStyle(el).backgroundColor"))
        assert colors[0] == colors[2] != colors[1]
        for width, size in [(320, 100), (320, 150), (390, 100), (820, 125), (1280, 100)]:
            page.set_viewport_size({"width": width, "height": 820})
            page.evaluate("size => document.documentElement.style.fontSize = size", f"{size}%")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
            assert page.locator("nav a, .hero a, #update article, #update a").evaluate_all(
                """nodes => nodes.every(el => {
                    const r = el.getBoundingClientRect();
                    return r.width && r.height && r.left >= -1 && r.right <= innerWidth + 1
                        && el.scrollWidth <= el.clientWidth + 1
                        && el.scrollHeight <= el.clientHeight + 1;
                })"""
            )
            notice.click()
            assert page.evaluate("location.hash") == "#update"
            assert 0 <= page.locator("#update h2").bounding_box()["y"] < 100
            helper.click(trial=True)
            old, new = legacy.bounding_box(), regular.bounding_box()
            assert old["y"] + old["height"] <= new["y"] or old["x"] + old["width"] <= new["x"]
