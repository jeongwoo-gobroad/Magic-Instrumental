# Session relay — developer deployment branch

This branch contains only the independent Session backend and its developer documentation. It does not perform vocal separation, score recognition or playback. General users join Session through the existing web player without installing this backend.

Read [operation and protocol limits](docs/SESSION_SERVER.md) and [branch/routing layout](docs/DEPLOYMENT_BRANCHES.md).

For a changing public IPv4, see [DuckDNS automatic updates](docs/DUCKDNS.md). The separate updater and systemd units live under `relay/`; account credentials never belong in this branch.

Install the pinned `relay/requirements.txt` into an external venv and run `python -m relay.server` from this checkout. Set `MAGIC_RELAY_URL` to the HTTPS relay origin and `MAGIC_PLAYER_URL` to the existing GitHub Pages player. Use a supervised unprivileged service. The public reverse proxy exposes `/api/*` on port 13579 only; the Python backend listens on loopback.

The [landing page](https://jeongwoo-gobroad.github.io/Magic-Instrumental-Web/) is served by the separate Magic-Instrumental-Web Pages project. Caddy redirects the old HTTP and HTTPS landing links. Keep DuckDNS and the Session port on the relay host. The backend does not need its files or the web player's assets in production. Keep temporary transfers, DNS tokens, operator settings and logs outside this checkout.

`tests/test_relay.py` covers role authorization, clocks, acknowledgement cancellation, authenticated sharing and cleanup. Install pytest into the same external development venv to run it. Integrated desktop/browser tests live on `main`; synchronize reviewed `relay/` source changes with that branch and rerun the multi-client browser tests there before deployment.

Original backend code: GPL-3.0-only. aiohttp and Segno retain upstream licenses; see `THIRD_PARTY_NOTICES.md`.
