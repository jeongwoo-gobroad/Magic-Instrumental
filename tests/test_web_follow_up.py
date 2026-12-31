# SPDX-License-Identifier: GPL-3.0-only
"""Run a generated audio track through the browser's real MediaStream and analyser."""

import os

import pytest

from tests import test_web_player as player

page = player.page
web_url = player.web_url
study_files = player.study_files
pytestmark = pytest.mark.skipif(os.environ.get("RUN_WEB_TESTS") != "1", reason="Browser opt-in")


def prepare(page, path):
    if (
        os.name == "nt" and page.context.browser.browser_type.name == "webkit"
        and not page.evaluate("Boolean(window.AudioContext)")
    ):
        pytest.skip("The Windows Playwright WebKit build has no Web Audio context.")
    player.open_study(page, path)
    page.locator("#tabPractice").click()
    assert not page.locator("#followUp").is_checked()
    # 마이크 권한만 모의 처리하고 주파수 분석과 재생 예약은 실제 경로를 거친다.
    page.evaluate("""() => {
      const context = MagicPlayer.context();
      const out = window.virtualInput = context.createMediaStreamDestination();
      const oscillator = context.createOscillator();
      const gain = context.createGain();
      gain.gain.value = 0;
      oscillator.connect(gain); gain.connect(out);
      oscillator.start();
      window.tone = note => {
        oscillator.frequency.value = 440 * 2 ** ((note - 69) / 12);
        gain.gain.value = note ? .15 : 0;
      };
      window.micTrack = out.stream.getAudioTracks()[0];
      window.requests = 0;
      Object.defineProperty(navigator, 'mediaDevices', {configurable: true, value: {}});
      Object.defineProperty(navigator.mediaDevices, 'getUserMedia', {
        configurable: true, value: async options => {
          window.requests++;
          window.micConstraints = options.audio;
          if (!options.audio || options.video) throw new Error('Expected audio only');
          return out.stream;
        }
      });
    }""")


def test_speaker_reference_uses_both_post_volume_outputs_and_disconnects(page, study_files):
    prepare(page, study_files["wav_pdf"])
    page.evaluate("""() => {
      window.speakerEdges = 0;
      window.released = [];
      const connect = AudioNode.prototype.connect;
      AudioNode.prototype.connect = function(target, ...args) {
        if (target === ctx.destination) speakerEdges++;
        return connect.call(this, target, ...args);
      };
      for (const gain of [musicGain, clickGain]) {
        const disconnect = gain.disconnect.bind(gain);
        gain.disconnect = (...args) => {
          if (args[0] === window.tap?.output) released.push(gain);
          return disconnect(...args);
        };
      }
    }""")
    page.locator("#followUp").check()
    page.wait_for_selector("#followUpLive", timeout=6000)
    assert page.evaluate("""() => {
      window.tap = microphone;
      window.power = () => {
        const tail = tap.reference.subarray(-2048);
        return Math.sqrt(tail.reduce((s, v) => s + v * v, 0) / tail.length);
      };
      return micConstraints.echoCancellation.ideal && !micConstraints.noiseSuppression &&
        !micConstraints.autoGainControl && tap.reference.length > ctx.sampleRate * .5;
    }""")
    page.locator("#play").click()
    page.wait_for_function("MagicPlayer.state().position > .9 && power() > .03")
    page.evaluate("musicGain.gain.value = 0")
    page.wait_for_function("tap.reference.every(v => Math.abs(v) < 1e-5)", timeout=3000)
    page.evaluate("""() => {
      const tick = ctx.createOscillator();
      tick.frequency.value = 900;
      clickGain.gain.value = .1;
      tick.connect(clickGain); tick.start();
    }""")
    page.wait_for_function("power() > .06 && power() < .08")
    page.evaluate("clickGain.gain.value = 0")
    page.wait_for_function("power() < .0001")
    page.evaluate("MagicPlayer.seek(5, false)")
    assert page.evaluate("tap.reference.every(sample => sample === 0)")
    page.locator("#followUpStop").click()
    assert page.evaluate("""!microphone && !speakerEdges &&
      released.length === 2 && released.includes(musicGain) && released.includes(clickGain) &&
      tap.samples.every(sample => sample === 0) && tap.reference.every(sample => sample === 0)
    """)


def test_delayed_backing_alone_does_not_count_as_guitar(page, study_files):
    prepare(page, study_files["wav_pdf"])
    # 스피커의 음색과 두 번의 반사를 모의하고 기타 소리만 따로 켜고 끈다.
    page.evaluate("""() => {
      const speaker = ctx.createBiquadFilter();
      speaker.frequency.value = 2500;
      musicGain.connect(speaker);
      for (const [seconds, gain] of [[.073,.45], [.091,.14], [.127,.08]]) {
        const delay = ctx.createDelay(), room = ctx.createGain();
        delay.delayTime.value = seconds;
        room.gain.value = gain;
        speaker.connect(delay); delay.connect(room); room.connect(virtualInput);
      }
    }""")
    page.locator("#followUp").check()
    page.wait_for_selector("#followUpLive", timeout=6000)
    page.locator("#play").click()
    page.wait_for_function("MagicPlayer.state().position > 1.3", timeout=5000)
    assert page.evaluate("microphone.detector.heard === null && !microphone.detector.held")
    page.evaluate("tone(62)")
    page.wait_for_function("microphone.detector.heard !== null", timeout=3000)
    page.evaluate("tone(0)")
    page.wait_for_function("microphone.detector.held", timeout=3000)
    page.wait_for_timeout(600)
    assert not page.evaluate("MagicPlayer.state().playing")
    page.evaluate("tone(62)")
    page.wait_for_function("MagicPlayer.state().playing", timeout=3000)
    page.locator("#followUpStop").click()
    assert page.evaluate("MagicPlayer.state().playing && micTrack.readyState === 'ended'")


def test_gp_missed_note_holds_and_resumes_without_counting_twice(page, study_files):
    prepare(page, study_files["wav_gp"])
    page.locator("#key").select_option("2")
    page.locator("#count").check()
    page.locator("#followUp").check()
    page.wait_for_selector("#followUpLive", timeout=6000)
    assert "음·코드" in page.locator("#followUpStatus").inner_text()
    page.locator("#optionsToggle").click()
    page.locator("#scoreExpand").click()
    assert page.locator("#followUpLive").is_visible()
    page.locator("#play").click()
    page.wait_for_function("MagicPlayer.state().playing && segment.countBeats === 4")
    page.wait_for_function("ctx.currentTime > segment.countStart + .7")
    assert page.evaluate("MagicPlayer.state().position") == 0
    page.wait_for_function("document.getElementById('playLabel').textContent === '대기 취소'")
    assert not page.evaluate("MagicPlayer.state().playing")
    assert "F♯4" in page.locator("#followUpState").inner_text()
    page.evaluate("tone(64)")
    page.wait_for_function("document.getElementById('followUpHz').textContent.includes('Hz')")
    page.wait_for_timeout(400)
    assert not page.evaluate("MagicPlayer.state().playing")
    assert page.evaluate("MagicPlayer.state().position") == 0
    page.evaluate("tone(66)")
    page.wait_for_function("MagicPlayer.state().position > .08", timeout=3000)
    assert page.evaluate("segment.countBeats") == 0
    page.evaluate("tone(0)")
    page.wait_for_function("!MagicPlayer.state().playing", timeout=3000)
    assert page.evaluate("MagicPlayer.state().position") == pytest.approx(.5)
    page.locator("#play").click()
    page.evaluate("tone(67)")
    page.wait_for_timeout(600)
    assert not page.evaluate("MagicPlayer.state().playing")
    assert page.locator("#play").get_attribute("aria-label") == "재생"
    page.locator("#followUpStop").click()
    assert not page.locator("#followUp").is_checked()
    assert page.evaluate("micTrack.readyState") == "ended"


def test_pdf_waits_for_first_pitch_then_manual_seek_blocks_resume(page, study_files):
    prepare(page, study_files["wav_pdf"])
    page.locator("#followUp").check()
    page.wait_for_selector("#followUpLive", timeout=6000)
    assert "음표 정보" in page.locator("#followUpStatus").inner_text()
    page.locator("#play").click()
    page.wait_for_function("MagicPlayer.state().position > .9")
    page.evaluate("tone(45)")
    page.wait_for_function("document.getElementById('followUpHz').textContent.includes('Hz')")
    page.wait_for_timeout(250)
    page.evaluate("tone(0)")
    page.wait_for_function("!MagicPlayer.state().playing", timeout=3000)
    stopped = page.evaluate("MagicPlayer.state().position")
    assert .9 < stopped < 3
    page.evaluate("tone(52)")
    page.wait_for_function("t=>MagicPlayer.state().position > t+.06", arg=stopped, timeout=3000)
    page.evaluate("tone(0)")
    page.wait_for_function("!MagicPlayer.state().playing", timeout=3000)
    page.evaluate("MagicPlayer.seek(4)")
    page.evaluate("tone(52)")
    page.wait_for_timeout(600)
    assert page.evaluate("MagicPlayer.state().position") == 4
    page.evaluate("window.dispatchEvent(new Event('pagehide'))")
    assert page.evaluate("micTrack.readyState") == "ended"


def test_late_permission_cancellation_denial_and_lost_device(page, study_files):
    prepare(page, study_files["wav_gp"])
    assert page.evaluate("requests") == 0
    page.evaluate("""() => {
      window.provide = navigator.mediaDevices.getUserMedia;
      Object.defineProperty(navigator.mediaDevices, 'getUserMedia', {configurable: true,
        value: () => new Promise(resolve => { window.grant = resolve; })});
    }""")
    page.locator("#followUp").check()
    page.locator("#followUp").uncheck()
    page.evaluate("provide({audio:true}).then(grant)")
    page.wait_for_function("micTrack.readyState === 'ended'")
    assert page.locator("#followUpLive").is_hidden()
    page.evaluate("""() => {
      Object.defineProperty(navigator.mediaDevices, 'getUserMedia', {configurable: true,
        value: async () => { throw new DOMException('denied', 'NotAllowedError'); }});
    }""")
    page.locator("#followUp").click()
    page.wait_for_function("!document.getElementById('followUp').checked")
    assert "허용" in page.locator("#followUpStatus").inner_text()
    assert page.locator("#play").is_enabled()
    prepare(page, study_files["wav_gp"])
    page.locator("#followUp").check()
    page.wait_for_selector("#followUpLive", timeout=6000)
    page.evaluate("micTrack.dispatchEvent(new Event('ended'))")
    assert not page.locator("#followUp").is_checked()
    assert page.evaluate("micTrack.readyState") == "ended"
    assert page.locator("#play").is_enabled()
    assert "끊겼습니다" in page.locator("#followUpState").inner_text()
    page.locator("#followUpStop").click()
    assert page.locator("#followUpLive").is_hidden()


def test_mic_privacy_when_changing_part_and_opening_session(page, study_files):
    page.set_viewport_size({"width": 320, "height": 568})
    prepare(page, study_files["wav_gp"])
    page.locator("#followUp").check()
    page.wait_for_selector("#followUpLive", timeout=6000)
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.locator("#partSelect").select_option("1")
    assert not page.locator("#followUp").is_checked()
    assert page.evaluate("micTrack.readyState") == "ended"
    prepare(page, study_files["wav_gp"])
    page.locator("#followUp").check()
    page.wait_for_selector("#followUpLive", timeout=6000)
    # 실제 서버에 방을 만들지 않고 연결을 시작한 순간의 입력 장치 상태를 확인한다.
    page.evaluate("""() => {
      document.getElementById('relayURL').value = 'http://127.0.0.1:18888';
      ensemble.api = () => new Promise((_,reject) => {window.abortJoin = reject;});
      document.getElementById('leaderMode').click();
    }""")
    page.wait_for_function("typeof abortJoin === 'function'")
    assert page.locator("#followUp").is_disabled()
    assert not page.locator("#followUp").is_checked()
    assert page.evaluate("micTrack.readyState") == "ended"
    page.evaluate("abortJoin(new Error('cancelled'))")
    page.wait_for_function("!document.getElementById('followUp').disabled")
    assert not page.locator("#followUp").is_checked()


def test_detector_on_fast_octaves_rest_and_chord_without_microphone(page):
    result = page.evaluate("""() => {
      const take = new FollowUp({
        offset: -.25, end: 4.25,
        cues: [{start: .25, source_index: 0}, {start: 1.25, source_index: 2},
               {start: 2.25, source_index: 1}]
      }, [[{at: 0, notes: [49,61]}], [{at: .25, notes: [45,52,57]}], []]);
      const frame = (...keys) => Float32Array.from({length:4096}, (_, i) =>
        keys.reduce((v, k) => {
          const p = 2 * Math.PI * i / 48000 * 440 * 2 ** ((k - 69) / 12);
          return v + .1 * (Math.sin(p) + .4 * Math.sin(p * 2));
        }, 0));
      const quiet = frame(), actions = [];
      const play = (signal, t) => {
        const action = take.step(signal, 48000, take.held ? take.target : t, t);
        if (action) actions.push([action, take.target]);
      };
      play(frame(49,61), 0);
      for (let i = 1; i < 80; i++) play(quiet, i * .04);
      play(frame(45,57), 3.25);
      play(frame(45,57), 3.30);
      play(frame(45,52,57), 3.35);
      play(frame(45,52,57), 3.40);
      return [actions, take.times];
    }""")
    assert result == [[["pause", 2.5], ["resume", 2.5]], [0, 2.5]]
