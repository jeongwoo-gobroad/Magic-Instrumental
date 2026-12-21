# Publication and routing

| Target | Published content | Source |
|---|---|---|
| [Introduction and downloads](https://jeongwoo-gobroad.github.io/Magic-Instrumental-Web/) | Static guide and screenshot | [Magic-Instrumental-Web](https://github.com/jeongwoo-gobroad/Magic-Instrumental-Web), `main`, Pages from `/docs` |
| [Magic Player](https://jeongwoo-gobroad.github.io/Magic-Instrumental/) | Installable player, manifest, icons and offline service worker | `Magic-Instrumental`, Pages from `mobile-player` root |
| [Desktop releases](https://github.com/jeongwoo-gobroad/Magic-Instrumental/releases) | Versioned source and updater ZIPs | `Magic-Instrumental/main` and reviewed release workflow |
| Session | Rooms, synchronized controls and temporary transfers | [ChatGPT Sites](https://magic-instrumental-session.xoild.chatgpt.site), independent protocol 2 deployment |

The integrated sources and regression tests live on `Magic-Instrumental/main`. Publish only reviewed subsets. Keep credentials, personal paths, media, models, caches and logs private. The old `landing-page` branch is historical. Future releases need no SSH upload or home-server page replacement.

## Publish a guide update

1. Update `landing/index.html` in the integrated source. Keep the author/CV, support contact, third-party notices, internal anchors and direct Session link. Check the versioned ZIP links and release screenshot. Run the landing layout checks in `tests/test_web_update.py` with `RUN_WEB_TESTS=1`.
2. Once both desktop assets and checksums are public, follow the [Pages publisher instructions](https://github.com/jeongwoo-gobroad/Magic-Instrumental-Web#readme). From that checkout, run `python sync.py ../Magic-Instrumental`. Review the HTML and both screenshots and push to its `main` branch. Keep HTTPS enforced, `docs/.nojekyll` present and the custom domain empty.
3. After the Pages deployment succeeds, run `python sync.py ../Magic-Instrumental --live`. This compares the public root, explicit HTML and both desktop screenshots with the reviewed files. Test both ZIPs, player launch, Session and small-screen layout. Check the hero in light and dark modes. Revert the publisher commit to restore an earlier guide if needed.

## Player and Session

Install the player from `/Magic-Instrumental/`. Keep its relative manifest start URL, service worker scope and icons. Session links open `/Magic-Instrumental/#ensemble` and invitations use the same player with a room fragment. The landing page has no worker. The two Pages projects share the origin `https://jeongwoo-gobroad.github.io`, so never clear origin-wide storage or caches from the guide. The existing relay origin allowlist already covers the player.

Keep the standalone pen-check.html diagnostic at the mobile-player root. It uses web_player/archive.js from the same release. Test a single pen and a single touch on the pad and verify no contact data leaves the browser. Keep this browser-only tool outside the desktop ZIP for compatibility with installed updater allowlists.

Publish the reviewed player sources, build script, license notices, manifest, icons and generated HTML/worker together. Serve the same generated assets at the root and under web_player/. Verify upgrade from the previous cached build, offline solo playback, both themes and Session in a fresh browser.

## Session deployment

Use the separate Magic-Instrumental Session project on ChatGPT Sites. The Worker uses persistent D1 and R2 bindings. Verify the [protocol](SESSION_SERVER.md), then test the public player origin with two independent contexts before switching versions. A relay outage interrupts Session. Local practice with cached assets remains available. Use the direct Pages URLs and release downloads.

The former Raspberry Pi is retired from all paths, including failover, redirects and monitoring. Do not probe it. The serverside branch and optional DDNS utility are for explicitly configured, independently operated protocol 1 installations. No SSH, DNS, port forwarding or host maintenance is needed for the public distribution.
