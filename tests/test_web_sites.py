# SPDX-License-Identifier: GPL-3.0-only
"""Local player with a simulated Session server and a controllable audio clock."""

import base64
import os
from urllib.parse import quote

import pytest

from tests import test_web_player as player_tests
from tests.test_magic_import import make_package

page = player_tests.page
web_url = player_tests.web_url
pytestmark = pytest.mark.skipif(os.environ.get("RUN_WEB_TESTS") != "1", reason="Browser opt-in")

SITES = "https://magic-instrumental-session.xoild.chatgpt.site"
RETIRED = "https://music-helper.duckdns.org:13579"
CODE = "ABCD2345"


@pytest.fixture
def mock_sites(page):
    player_tests.wait_for_player_install(page)
    blocked = []

    def block(route):
        blocked.append(route.request.url)
        route.abort()

    page.route("https://**/*", block)
    page.route_web_socket("**/*", lambda socket: blocked.append(socket.url))

    # 워커가 가로챈 요청은 엔진에 따라 Playwright 라우트를 건너뛸 수 있다.
    # 브라우저를 오프라인으로 두고 fetch 단계에서 응답한다.
    def simulate():
        page.context.set_offline(True)
        page.evaluate("""({endpoint, code}) => {
          window.messages = [];
          window.blocked = [];
          window.fetch = async (url, options) => {
            if (url !== endpoint || options.method !== 'POST') {
              blocked.push(url);
              throw Error('Unexpected request');
            }
            const message = JSON.parse(options.body);
            messages.push(message);
            const time = performance.now() + 60000;
            const data = window.roomState ? {received:time, time, state:window.roomState} :
              message.type === 'join' ?
              {code, token:'test-member', media:{}, time:500} :
              {received:1000, time:1005, state:{seq:0,ready:false,peers:[],command:null}};
            const headers = {'Content-Type':'application/json'};
            return new Response(JSON.stringify(data), {headers});
          };
        }""", {"endpoint": SITES + "/api/session", "code": CODE})

    yield simulate
    assert blocked == []
    assert page.evaluate("window.blocked || []") == []


@pytest.mark.parametrize("origin", ["default", "stored", "link"])
def test_join_ignores_retired_relay_and_probes_only_sites(page, web_url, mock_sites, origin):
    if origin == "stored":
        page.evaluate("value => localStorage.setItem('magic-relay', value)", RETIRED)
    fragment = "#ensemble"
    if origin == "link":
        fragment = "#relay=" + quote(RETIRED, safe="") + f"&join={CODE}"
    page.goto(web_url + fragment)
    page.reload()
    player_tests.wait_for_player_install(page)
    assert page.locator("#ensemblePanel").is_visible()
    assert page.locator("#relayURL").input_value() == SITES
    assert page.evaluate("localStorage.getItem('magic-relay')") != RETIRED
    if origin == "link":
        assert page.locator("#inviteCode").input_value() == CODE
    else:
        page.locator("#inviteCode").fill(CODE)
    mock_sites()
    page.locator("#memberMode").click()
    page.wait_for_function("ensemble.samples.length >= 1", timeout=4000)
    sent = page.evaluate("messages")
    assert sent[0] == {"type": "join", "name": "멤버", "code": CODE}
    assert sent[1] == {"type": "sync", "code": CODE, "token": "test-member"}
    sample = page.evaluate("ensemble.samples[0]")
    # 서버에서 머문 5 ms를 왕복 지연에서 빼고 요청과 응답의 중점으로 보정한다.
    assert sample["net"] == pytest.approx(max(0, sample["rtt"] - 5))
    assert sample["offset"] == pytest.approx(1002.5 - sample["sent"] - sample["rtt"] / 2)
    page.locator("#exitSession").click()
    assert page.evaluate("messages.at(-1)")["type"] == "leave"
    assert page.evaluate("!ensemble.site && !MagicEnsemble.state().role")


def test_custom_relay_can_be_reset_without_connecting(page, web_url, mock_sites):
    custom = web_url.rstrip("/")
    page.evaluate("url => localStorage.setItem('magic-relay', url)", custom)
    page.reload()
    player_tests.wait_for_player_install(page)
    mock_sites()
    page.locator("#tabSession").click()
    page.locator(".session-setup details > summary").click()
    assert page.locator("#relayURL").input_value() == custom
    page.locator("#resetRelay").click()
    assert page.locator("#relayURL").input_value() == SITES
    assert page.evaluate("localStorage.getItem('magic-relay')") is None
    assert not page.evaluate("messages")


def test_rejected_manual_address_never_connects_to_the_retired_host(page, mock_sites):
    mock_sites()
    page.locator("#tabSession").click()
    page.locator(".session-setup details > summary").click()
    page.locator("#relayURL").fill(RETIRED)
    page.locator("#inviteCode").fill(CODE)
    page.locator("#memberMode").click()
    page.wait_for_function("!ensemble.busy")
    assert "이전 중계 주소" in page.locator("#ensembleStatus").text_content()
    assert not page.evaluate("messages")


def test_server_clock_prefers_recent_low_network_delay_over_low_total_rtt(page, mock_sites):
    mock_sites()
    observed = page.evaluate("""() => {
      const now = performance.now();
      ensemble.site = new SitesSession(ensemble);
      ensemble.samples = [
        {sent:now-12000, rtt:1, net:1, offset:9999},
        {sent:now-500, rtt:40, net:35, offset:1010},
        {sent:now-300, rtt:250, net:20, offset:2050},
        {sent:now-200, rtt:60, net:42, offset:3040},
        {sent:now-100, rtt:75, net:46, offset:4010}
      ];
      const recent = ensemble.recentSamples();
      const before = performance.now(), corrected = ensemble.serverNow(), after = performance.now();
      const quality = linkQuality([80, 40, 50, 70, 40, 30, 50, 60, 2000, 35].map(rtt => ({rtt})));
      ensemble.site = null;
      return {count:recent.length, before, corrected, after, quality};
    }""")
    assert observed["count"] == 4
    assert observed["before"] + 2050 <= observed["corrected"] <= observed["after"] + 2050
    assert observed["quality"] == {"rtt": 80, "jitter": 30}
    assert page.evaluate("""() => {
      const now = performance.now();
      ensemble.site = new SitesSession(ensemble);
      ensemble.site.anchor = {sent:now-15000, net:10, offset:1000};
      const stable = ensemble.serverNow()-performance.now();
      ensemble.site.anchor.sent = now-70000;
      const expired = ensemble.serverNow()-performance.now();
      ensemble.site = null;
      return Math.abs(stable-1000)<10 && Math.abs(expired-2050)<10;
    }""")
    assert not page.evaluate("messages")


@pytest.fixture(scope="module")
def study(tmp_path_factory):
    source = make_package(tmp_path_factory.mktemp("sites"))
    return base64.b64encode(source.read_bytes()).decode("ascii")


@pytest.fixture
def session(page, mock_sites, study):
    mock_sites()
    # 실제 연습 묶음을 열고 소리 출력만 기록한다. Windows WebKit에는 Web Audio가 없다.
    page.evaluate("""async data => {
      const bytes = Uint8Array.from(atob(data), c => c.charCodeAt(0));
      archive = await new MagicArchive(new File([bytes], 'study.magic')).open();
      await showPage(0);
      ready = true;
      duration = archive.activeAudio.duration;
      ctx = {state:'running', currentTime:10};
      window.scheduled = [];
      stretch = {schedule: async item => scheduled.push(item)};
      Object.assign(ensemble, {role:'member', code:'ABCD2345', auth:'test-member',
                               wantsReady:true, prepared:true});
      const now = performance.now();
      ensemble.samples = [10, 20, 20, 40].map(rtt => ({
        sent:now-rtt, rtt, net:rtt, offset:60000
      }));
      const site = ensemble.site = new SitesSession(ensemble);
      // 응답을 처리하는 동안 다음 전송 대기열에 담기는 ACK를 관찰한다.
      site.running = true;
      window.peers = ['리더', '멤버'].map((name, i) =>
        ({name, leader:i===0, connected:true, ready:true}));
      window.command = {
        seq:1, action:'play', at:now+62000, delay:2, committed:false,
        state:{...ensemble.snapshot(0), count:false, loop:null}
      };
      const state = (event, extra) => ({
        command:event, seq:event?.seq ?? 2, peers, ready:true, ...extra
      });
      window.receive = (event, extra) => site.handle({state:state(event, extra)});
      window.poll = async (event, extra) => {
        window.roomState = state(event, extra);
        site.running = false;
        site.reported = performance.now();
        await site.poll();
        clearTimeout(site.timer);
      };
    }""", study)
    return page


def test_commit_requires_room_confirmation_and_cancelled_sequence_cannot_replay(session):
    page = session
    page.evaluate("poll(command)")
    assert page.evaluate("!ensemble.pending && !playing && !scheduled.length")
    page.evaluate("poll(command)")
    assert page.evaluate("messages.map(m => m.type)") == ["sync", "ack"]
    assert page.evaluate("messages[1].seq") == 1
    assert page.evaluate("!ensemble.pending && !playing && !scheduled.length")
    clock_matches = page.evaluate("""async () => {
      const before = performance.now();
      await poll({...command, committed:true});
      const local = command.at - 60000 - (ensemble.pending.at - ctx.currentTime) * 1000;
      return before - 10 <= local && local <= performance.now() + 10;
    }""")
    assert clock_matches
    assert page.evaluate("messages.map(m => m.type)") == ["sync", "ack", "sync"]
    assert page.evaluate("ensemble.pending && !ensemble.pending.armed && !playing")
    page.evaluate("ctx.currentTime = ensemble.pending.at - .45")
    page.wait_for_function("ensemble.pending?.armed", timeout=3000)
    assert page.evaluate("scheduled.some(item => item.active)")
    page.evaluate("""() => {
      receive(null, {reason:'예약 취소'});
      receive({...command, committed:true});
    }""")
    assert page.evaluate("!playing && !ensemble.pending && ensemble.seq === 2")
    assert page.evaluate("!scheduled.at(-1).active && scheduled.at(-1).output === ctx.currentTime")
    assert "예약 취소" in page.locator("#sessionLive").text_content()


def test_foreground_discards_clock_and_inflight_probe(session):
    assert session.evaluate("""async () => {
      ensemble.site.anchor = ensemble.samples[0];
      const pending = poll(null, {seq:0});
      document.dispatchEvent(new Event('visibilitychange'));
      await pending;
      if (ensemble.site.anchor || ensemble.samples.length) return false;
      await poll(null, {seq:0});
      return ensemble.samples.length === 1 && !!ensemble.site.anchor;
    }""")


def test_song_end_keeps_the_armed_seek_audio(session):
    assert session.evaluate("""() => {
      receive({...command, action:'seek', resume:true, committed:true});
      const at = ensemble.pending.at;
      ctx.currentTime = at - .45;
      segment = createSegment(duration - .2, ctx.currentTime, false);
      playing = true;
      tick();
      if (!ensemble.pending?.armed || !ensemble.pending.next) return false;
      const queued = scheduled.length;
      ctx.currentTime = at - .1;
      tick();
      if (scheduled.length !== queued) return false;
      ctx.currentTime = at;
      tick();
      return playing && !ensemble.pending && segment.input === 0 &&
        scheduled.some(item => item.active && item.output === at);
    }""")


def test_expired_proposal_does_not_ack_or_schedule_audio(session):
    page = session
    page.evaluate("poll({...command, at:performance.now() + 60050})")
    assert page.evaluate("messages.map(m => m.type)") == ["sync", "leave"]
    assert page.evaluate("!ensemble.pending && !ensemble.prepared && !playing")
    assert page.evaluate("!scheduled.some(item => item.active)")


@pytest.mark.parametrize("stage", ["arm", "activate"])
def test_delayed_audio_clock_cancels_commit_and_revokes_readiness(session, stage):
    page = session
    page.evaluate("""() => {
      receive(command);
      receive({...command, committed:true});
    }""")
    if stage == "arm":
        page.evaluate("ctx.currentTime = ensemble.pending.at - latency / 2")
    else:
        page.evaluate("ctx.currentTime = ensemble.pending.at - .45")
        page.wait_for_function("ensemble.pending?.armed", timeout=3000)
        page.evaluate("ctx.currentTime = ensemble.pending.at + .25")
    page.wait_for_function("!ensemble.pending && !ensemble.prepared", timeout=3000)
    assert page.evaluate("!playing && !scheduled.at(-1).active")
    assert page.evaluate("scheduled.some(item => item.active)") == (stage == "activate")
    assert page.evaluate("ensemble.site.queue") == [{"type": "ready", "ready": False}]
    assert "기기" in page.locator("#status").text_content()


def test_departure_stops_running_segment_and_leave_closes_polling(session):
    page = session
    page.evaluate("""() => {
      receive(command);
      receive({...command, committed:true});
      ctx.currentTime = ensemble.pending.at - .45;
    }""")
    page.wait_for_function("ensemble.pending?.armed", timeout=3000)
    page.evaluate("ctx.currentTime = ensemble.pending.at")
    page.wait_for_function("playing && !ensemble.pending", timeout=3000)
    page.evaluate("receive(null, {reason:'참가자 이탈', peers:[peers[0]], ready:false})")
    assert page.evaluate("!playing && !ensemble.prepared && segment === null")
    assert page.evaluate("!scheduled.at(-1).active && scheduled.at(-1).output === ctx.currentTime")
    page.locator("#exitSession").click()
    assert page.evaluate("!ensemble.role && !ensemble.site && !ensemble.pending")
    assert page.evaluate("messages.map(m => m.type)") == ["leave"]


def test_four_samples_required_and_high_jitter_revokes_readiness(session):
    page = session
    page.evaluate("""() => {
      ensemble.prepared = false;
      ensemble.samples.pop();
      ensemble.syncReady();
    }""")
    assert not page.evaluate("ensemble.site.queue")
    page.evaluate("""() => {
      ensemble.samples.push({sent:performance.now(),rtt:50,net:50,offset:60000});
      ensemble.syncReady();
    }""")
    report, = page.evaluate("ensemble.site.queue")
    assert report["type"] == "ready" and report["ready"]
    assert report["rtt"] == 50 and report["jitter"] == 30
    page.evaluate("""() => {
      ensemble.prepared = true;
      ensemble.samples.push({sent:performance.now(),rtt:1000,net:1000,offset:60000});
      ensemble.syncReady();
    }""")
    assert page.evaluate("!ensemble.prepared && !ensemble.pending")
    assert page.evaluate("ensemble.site.queue") == [{"type": "ready", "ready": False}]


def test_cancel_during_first_ready_request_supersedes_its_late_response(session):
    page = session
    page.evaluate("""() => {
      const send = window.fetch;
      window.roomState = {ready:true, command:null, seq:0, peers};
      window.fetch = async (url, options) => {
        const response = await send(url, options);
        if (JSON.parse(options.body).ready === true) {
          await new Promise(resolve => { window.deliver = resolve; });
        }
        return response;
      };
      ensemble.site.running = false;
      ensemble.prepared = false;
      ensemble.syncReady();
      ensemble.update();
    }""")
    page.wait_for_function("typeof window.deliver === 'function'")
    assert page.evaluate("messages.length === 1 && messages[0].ready === true")
    page.locator("#sessionPrepare").click()
    assert page.evaluate("!ensemble.wantsReady && !ensemble.prepared")
    page.evaluate("""() => {
      window.roomState = {ready:false, command:null, seq:1, peers};
      window.deliver();
    }""")
    page.wait_for_function("messages.some(m => m.ready === false)", timeout=3000)
    assert page.evaluate("messages.filter(m => m.type === 'ready').map(m => m.ready)") == [
        True, False,
    ]
    assert page.evaluate("!ensemble.wantsReady && !ensemble.prepared && !ensemble.pending")
