# Publication and routing

| Target | Published content | Source |
|---|---|---|
| [Introduction and downloads](https://jeongwoo-gobroad.github.io/Magic-Instrumental-Web/) | Static guide and screenshot | [Magic-Instrumental-Web](https://github.com/jeongwoo-gobroad/Magic-Instrumental-Web), `main`, Pages from `/docs` |
| [Magic Player](https://jeongwoo-gobroad.github.io/Magic-Instrumental/) | Installable player, manifest, icons and offline service worker | `Magic-Instrumental`, Pages from `mobile-player` root |
| [Desktop releases](https://github.com/jeongwoo-gobroad/Magic-Instrumental/releases) | Versioned source and updater ZIPs | `Magic-Instrumental/main` and reviewed release workflow |
| Session | Rooms, synchronized controls and temporary transfers | `Magic-Instrumental/serverside`, deployed separately on Linux |

The integrated sources and regression tests live on `Magic-Instrumental/main`. Publish only reviewed subsets. Keep credentials, personal paths, media, models, caches and logs private. The old `landing-page` branch is historical. Future releases need no SSH upload or home-server page replacement.

## Publish a guide update

1. Update `landing/index.html` in the integrated source. Keep the author/CV, support contact, third-party notices, internal anchors and direct Session link. Check the versioned ZIP links and release screenshot. Run the landing layout checks in `tests/test_web_update.py` with `RUN_WEB_TESTS=1`.
2. Once both desktop assets and checksums are public, follow the [Pages publisher instructions](https://github.com/jeongwoo-gobroad/Magic-Instrumental-Web#readme). From that checkout, run `python sync.py ../Magic-Instrumental`. Review the two generated files and push to its `main` branch. Keep HTTPS enforced, `docs/.nojekyll` present and the custom domain empty.
3. After the Pages deployment succeeds, run `python sync.py ../Magic-Instrumental --live`. This compares the public root, explicit HTML and both desktop screenshots with the reviewed files. Test both ZIPs, player launch, Session and small-screen layout. Check the hero in light and dark modes. Revert the publisher commit to restore an earlier guide if needed.

## Player and Session

Install the player from `/Magic-Instrumental/`. Keep its relative manifest start URL, service worker scope and icons. Session links open `/Magic-Instrumental/#ensemble` and invitations use the same player with a room fragment. The landing page has no worker. The two Pages projects share the origin `https://jeongwoo-gobroad.github.io`, so never clear origin-wide storage or caches from the guide. The existing relay origin allowlist already covers the player.

A home-server outage affects Session and old bookmarks. Direct Pages links and GitHub release downloads remain independent of that server. After online preparation, solo playback uses the cached player and a local `.magic`. Session requires a live process to handle room state, HTTPS requests and WebSocket messages. GitHub Pages serves static files and cannot run the relay.

## Old links and certificate renewal

Keep the [DuckDNS updater](DUCKDNS.md) and the hostname pointing to the relay host. DNS applies to all ports on that name. Redirect only `/` and `/index.html` on HTTP and HTTPS to the canonical Pages URL. A fixed 302 target avoids forwarding arbitrary query strings and permits rollback. Keep ACME HTTP-01 available on TCP 80, HTTPS on 443 and Session HTTPS/WSS on 13579. The earlier HTTP alias can continue to redirect through the DuckDNS host.

Example routes for a hostname controlled by the operator. Preserve existing TLS, certificate, header and fallback rules when integrating them.

```caddyfile
http://practice.example.org, https://practice.example.org {
    @landing path / /index.html
    redir @landing https://jeongwoo-gobroad.github.io/Magic-Instrumental-Web/ 302
}
https://practice.example.org:13579 {
    @api path /api/*
    handle @api {
        reverse_proxy 127.0.0.1:13580
    }
    handle {
        respond "Not found" 404
    }
}
```

Back up and validate the Caddy configuration before reloading. Check both paths on both schemes, including a bookmark with a section fragment. Verify TLS, the final Pages content, [Session health](https://music-helper.duckdns.org:13579/api/health) and a two-client WebSocket session. Restore the previous configuration and reload if cutover checks fail. The previous static HTML can remain available for rollback. There is no reason to restart the relay during a guide update.

See the [relay operations guide](SESSION_SERVER.md), [GitHub Pages overview](https://docs.github.com/en/pages/getting-started-with-github-pages/what-is-github-pages) and [Caddy redirect syntax](https://caddyserver.com/docs/caddyfile/directives/redir).
