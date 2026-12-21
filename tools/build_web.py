# SPDX-License-Identifier: GPL-3.0-only
"""Build the offline single HTML player from reviewed local sources; no npm/CDN."""

import argparse
import base64
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web_player"
CHROMIUM_LICENSE_SHA256 = "368cca1106be99d39ecd32a38d8305585d802a475effb66380b91ffc9bcf709b"


def chromium_notice() -> str:
    # HTML만 저장해도 펜 입력 규칙의 원저작권과 라이선스 전문이 남아야 한다.
    notices = (ROOT / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
    credit = "Copyright 2019 The Chromium Authors"
    licenses = re.findall(
        r"^```text\n(// Copyright 2015 The Chromium Authors\n.*?)^```$",
        notices, re.MULTILINE | re.DOTALL,
    )
    if credit not in notices.splitlines() or len(licenses) != 1:
        raise ValueError("Expected Chromium attribution and one license in THIRD_PARTY_NOTICES.md")
    license_text = licenses[0]
    if hashlib.sha256(license_text.encode()).hexdigest() != CHROMIUM_LICENSE_SHA256:
        raise ValueError("Chromium license checksum mismatch in THIRD_PARTY_NOTICES.md")
    return (
        "// Chromium 130.0.6723.58 HeuristicStylusPalmDetectionFilter (BSD-3-Clause)\n"
        f"// {credit}\n{license_text}"
    )


def player_icon(*, tab: bool) -> bytes:
    # The tiny tab gets a larger mark. Installers mask the opaque tile themselves.
    scale, radius = (1.18, 23) if tab else (0.94, 0)
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">
  <defs>
    <linearGradient id="bg" x2=".75" y2="1">
      <stop stop-color="#158b78"/><stop offset=".58" stop-color="#07574e"/>
      <stop offset="1" stop-color="#022b32"/>
    </linearGradient>
    <linearGradient id="pearl" x2=".15" y2="1">
      <stop stop-color="#fffdf2"/><stop offset=".48" stop-color="#d4ffeb"/>
      <stop offset="1" stop-color="#85facc"/>
    </linearGradient>
    <linearGradient id="gold" x2="0" y2="1">
      <stop stop-color="#ffe69b"/><stop offset="1" stop-color="#ffb552"/>
    </linearGradient>
  </defs>
  <rect width="100" height="100" rx="{radius}" fill="url(#bg)"/>
  <g transform="translate(50 50) scale({scale}) translate(-50 -50)">
    <path d="M34 68V33L53 51L74 28V63" fill="none" stroke="url(#pearl)"
          stroke-width="10.5" stroke-linecap="round" stroke-linejoin="round"/>
    <path fill="url(#pearl)" d="M39.25 68C39.25 74 32 80 25 80C19 80 16 76 16 72
          C16 63 28 57 39.25 60Z M79.25 63C79.25 69 72 75 65 75C59 75 56 71 56 67
          C56 58 68 52 79.25 55Z"/>
    <path fill="url(#gold)" d="M52 14Q53.5 24 63 25Q53.5 26 52 36Q50.5 26 41 25Q50.5 24 52 14Z"/>
  </g>
</svg>""".encode()


def render_icons():
    """Run explicitly when the artwork changes. Routine builds stay Qt-free."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage, QPainter
    from PySide6.QtSvg import QSvgRenderer

    renderer = QSvgRenderer(player_icon(tab=False))
    if not renderer.isValid():
        raise ValueError("Invalid player icon SVG.")
    for size in (192, 512):
        canvas = QImage(size * 4, size * 4, QImage.Format.Format_RGB32)
        canvas.fill(Qt.GlobalColor.black)
        with QPainter(canvas) as painter:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            renderer.render(painter)
        icon = canvas.scaled(size, size, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
        path = WEB / f"icon-{size}.png"
        if not icon.save(str(path)):
            raise OSError(f"Could not save {path}")


def build():
    pins = json.loads((WEB / "vendor/provenance.json").read_text(encoding='utf-8'))
    for name, digest in pins["files"].items():
        if hashlib.sha256((WEB / "vendor" / name).read_bytes()).hexdigest() != digest:
            raise ValueError(f"Vendor checksum mismatch: {name}")
    vendor = (WEB / "vendor/SignalsmithStretch.js").read_text(encoding='utf-8')
    # 1.3.2 uses currentTime to discard scheduled future segments even when an
    # explicit output is supplied. Retain previous segments and only advance
    # the current segment at actual currentTime. See THIRD_PARTY_NOTICES.md.
    before = "let outputTime = ('outputTime' in objIn) ? objIn.outputTime : currentTime;"
    after = (
        "let outputTime = ('outputTime' in objIn) ? objIn.outputTime : "
        "('output' in objIn ? objIn.output : currentTime);"
    )
    assert vendor.count(before) == 1
    vendor = vendor.replace(before, after)
    before = "while (this.timeMap.length > 1 && this.timeMap[1].output <= outputTime) {"
    assert vendor.count(before) == 2
    vendor = vendor.replace(
        before, "while (this.timeMap.length > 1 && this.timeMap[1].output <= currentTime) {", 1
    )
    template = (WEB / "template.html").read_text(encoding='utf-8')
    versions = re.findall(r'<meta name="magic-version" content="(\d+\.\d+\.\d+)">', template)
    if len(versions) != 1 or template.count('/*BUILD*/') != 1:
        raise ValueError("The player template must declare one version and build identity.")
    version = versions[0]
    for key, content in {
        "FAVICON": base64.b64encode(player_icon(tab=True)).decode("ascii"),
        "STYLE": (WEB / "style.css").read_text(encoding='utf-8'),
        "VENDOR": vendor,
        "ARCHIVE": chromium_notice() + (WEB / "archive.js").read_text(encoding='utf-8'),
        "APP": (WEB / "app.js").read_text(encoding='utf-8'),
        "ENSEMBLE": (WEB / "ensemble.js").read_text(encoding='utf-8'),
    }.items():
        template = template.replace(f"/*{key}*/", content)
    template = template.replace('/*VERSION*/', version)
    # Hash before inserting the identity so HTML and worker can compare one build.
    build_id = hashlib.sha256(template.encode()).hexdigest()
    template = template.replace('/*BUILD*/', build_id)
    (WEB / "index.html").write_text(template, encoding='utf-8', newline='\n')
    digest = hashlib.sha256(template.encode()).digest()
    revision = digest.hex()[:16]
    integrity = base64.b64encode(digest).decode("ascii")
    worker = f"""/* SPDX-License-Identifier: GPL-3.0-only */
const VERSION = '{version}';
const BUILD = '{build_id}';
const CACHE_PREFIX = 'magic-player:' + encodeURIComponent(self.registration.scope) + ':';
const CACHE = CACHE_PREFIX + '{revision}-verified';
async function installPlayer() {{
  const page = await fetch('./index.html?rev={revision}', {{
    cache: 'reload', integrity: 'sha256-{integrity}'
  }});
  if (!page.ok) throw new Error('The new player is unavailable.');
  const cache = await caches.open(CACHE);
  await cache.addAll(['./manifest.webmanifest', './icon-192.png', './icon-512.png']
    .map(path => new Request(path, {{cache: 'reload'}})));
  await Promise.all([cache.put('./', page.clone()), cache.put('./index.html', page)]);
  await self.skipWaiting();
}}
self.addEventListener('install', event => event.waitUntil(installPlayer()));
self.addEventListener('activate', event => event.waitUntil(caches.keys().then(keys =>
  Promise.all(keys.filter(k => k.startsWith(CACHE_PREFIX) && k !== CACHE)
    .map(k => caches.delete(k)))).then(() => self.clients.claim())));
self.addEventListener('message', event => {{
  if (event.data?.type === 'MAGIC_PLAYER_VERSION' && event.ports?.[0])
    event.ports[0].postMessage({{version: VERSION, build: BUILD}});
}});
self.addEventListener('fetch', event => {{
  const url = new URL(event.request.url);
  if (event.request.method !== 'GET' || url.origin !== self.location.origin) return;
  event.respondWith(caches.open(CACHE).then(cache => cache.match(event.request))
    .then(saved => saved || fetch(event.request)));
}});
"""
    (WEB / "sw.js").write_text(worker, encoding='utf-8', newline='\n')
    return WEB / "index.html"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--icons", action="store_true", help="Regenerate the PNGs with PySide6.")
    if parser.parse_args().icons:
        render_icons()
    print(build())
