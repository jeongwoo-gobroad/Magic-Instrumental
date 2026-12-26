# SPDX-License-Identifier: GPL-3.0-only
"""Capture the blue/white web player and landing page with an original study."""

import sys
import tempfile
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from playwright.sync_api import sync_playwright  # noqa: E402

from practice_player import __version__  # noqa: E402
from practice_player.portable.magic_bundle import export_magic  # noqa: E402
from tests.test_magic_bundle import portable_study  # noqa: E402


def capture():
    proof = ROOT / "output/playwright"
    proof.mkdir(parents=True, exist_ok=True)
    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(
        SimpleHTTPRequestHandler, directory=str(ROOT)))
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with tempfile.TemporaryDirectory(prefix="magic-header-demo-") as temporary:
            request, _, _ = portable_study(Path(temporary), count=32)
            bundle = export_magic(request)
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch()
                try:
                    page = browser.new_page(viewport={"width": 1360, "height": 1048})
                    errors = []
                    page.on("pageerror", lambda error: errors.append(str(error)))
                    page.add_init_script("""
                      localStorage.setItem('magic-theme','light');
                    """)
                    base = f"http://127.0.0.1:{server.server_port}"
                    page.goto(base + "/web_player/")
                    page.locator("#guideDone").wait_for(state="visible")
                    page.screenshot(path=proof / "web-first-visit.png")
                    page.locator("#guideDone").click()
                    page.locator("#file").set_input_files(bundle)
                    page.wait_for_function("MagicPlayer.state().ready")
                    page.evaluate("MagicPlayer.seek(14,false)")
                    page.locator("#tabPractice").click()
                    page.locator("#speed").fill("75")
                    page.locator("#speed").dispatch_event("change")
                    page.evaluate("document.activeElement.blur(); window.scrollTo(0,0)")
                    page.wait_for_timeout(600)
                    hero = ROOT / "docs/images/web-hero.png"
                    page.screenshot(path=hero)
                    page.locator("#optionsToggle").click()
                    page.screenshot(path=proof / "web-collapsed.png")
                    page.locator("#scoreExpand").click()
                    page.screenshot(path=proof / "web-expanded.png")
                    page.locator("#metroSettings summary").click()
                    page.screenshot(path=proof / "web-expanded-metronome.png")
                    page.keyboard.press("Escape")
                    page.keyboard.press("Escape")
                    page.locator("#optionsToggle").click()
                    page.locator("#metroSettings summary").click()
                    page.screenshot(path=proof / "web-metronome.png")
                    page.keyboard.press("Escape")
                    page.locator("#themeSettings summary").click()
                    page.screenshot(path=proof / "web-theme.png")
                    page.keyboard.press("Escape")
                    page.set_viewport_size({"width": 390, "height": 844})
                    page.locator("#optionsToggle").click()
                    page.screenshot(path=proof / "web-phone.png")
                    page.locator("#theme").click()
                    page.screenshot(path=proof / "web-phone-dark.png")
                    assert not errors, errors
                    page.route(
                        "https://raw.githubusercontent.com/jeongwoo-gobroad/"
                        f"Magic-Instrumental/v{__version__}/docs/images/desktop-*.png",
                        lambda route: route.fulfill(
                            path=ROOT / "docs/images" / route.request.url.split("/")[-1],
                            content_type="image/png",
                        ),
                    )
                    page.goto(base + "/landing/")
                    page.set_viewport_size({"width": 1360, "height": 1048})
                    page.locator(".hero-visual img").evaluate("img => img.decode()")
                    page.screenshot(path=proof / "landing.png", full_page=True)
                    page.set_viewport_size({"width": 390, "height": 844})
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                    page.screenshot(path=proof / "landing-phone.png", full_page=True)
                finally:
                    browser.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


if __name__ == "__main__":
    capture()
