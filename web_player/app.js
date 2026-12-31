/* SPDX-License-Identifier: GPL-3.0-only */
'use strict';

// Compare the outgoing mix and microphone in the same 12 kHz time base.
function speakerFrame(pcm, rate, limit) {
  const n = Math.min(limit, Math.floor(pcm.length * 12000 / rate));
  const x = new Float64Array(n), width = Math.max(1, Math.floor(rate / 12000));
  let mean = 0;
  for (let i = 0; i < n; i++) {
    const k = Math.max(0, Math.floor(pcm.length - (n - i) * (rate / 12000)));
    for (let j = 0; j < width; j++) x[i] += pcm[k + j];
    x[i] /= width;
    mean += x[i];
  }
  mean /= n;
  for (let i = 0; i < n; i++) x[i] -= mean;
  return x;
}

function speakerPower(x) {
  let sum = 0;
  for (let i = 0; i < x.length; i++) sum += x[i] * x[i];
  return sum;
}

function removeSpeaker(mic, ref, lag) {
  const n = mic.length - mic.length % 4;
  if (n < 540 || ref.length < n) return [mic, null];
  const y = mic.subarray(mic.length - n), energy = speakerPower(y);
  if (energy < n * 1e-6) return [y, null];
  // 저음의 주기보다 타격 위치가 두드러지도록 차분한 뒤 지연을 찾는다.
  const a = new Float64Array(ref.length - 1), b = new Float64Array(n - 1);
  for (let j = 0; j < a.length; j++) a[j] = ref[j + 1] - ref[j];
  for (let j = 0; j < b.length; j++) b[j] = y[j + 1] - y[j];
  let best = 0, top = 0, norm = speakerPower(a.subarray(0, b.length));
  const previous = lag == null ? -1 : ref.length - n - lag;
  let previousScore = 0;
  for (let i = 0; i + b.length <= a.length; i++) {
    if (i) norm += a[i + b.length - 1] ** 2 - a[i - 1] ** 2;
    let dot = 0;
    for (let j = 0; j < b.length; j++) dot += a[i + j] * b[j];
    const score = dot * dot / Math.max(1e-9, norm);
    if (i === previous) previousScore = score;
    if (score > top) { top = score; best = i; }
  }
  if (top < .028 * speakerPower(b)) return [y, null];
  // 반복음에 지연 추정이 흔들리면 반주만 들렸던 직전 프레임의 지연을 우선한다.
  if (previousScore > .75 * top) best = previous;
  const start = Math.max(0, best - 43), count = Math.min(52, ref.length - n - start + 1);
  const x = ref.subarray(start), gram = new Float64Array(count * count);
  const weights = new Float64Array(count);

  // 인접한 필터 탭은 한 샘플씩 겹치므로 내적에서 양쪽 끝만 갱신한다.
  for (let i = 0; i < count; i++) {
    let dot = 0, rhs = 0;
    for (let k = 0; k < n; k++) {
      dot += x[k] * x[k + i];
      rhs += y[k] * x[k + i];
    }
    weights[i] = rhs;
    for (let j = 0; j + i < count; j++) {
      if (j) dot += x[j + n - 1] * x[j + n - 1 + i] - x[j - 1] * x[j - 1 + i];
      gram[(i + j) * count + j] = dot;
    }
  }
  // Regularized least squares for the short speaker response, via Cholesky.
  const ridge = Math.max(1e-10, gram[0] * .006);
  for (let i = 0; i < count; i++) {
    const row = i * count;
    for (let j = 0; j <= i; j++) {
      let d = gram[row + j];
      for (let k = 0; k < j; k++) d -= gram[row + k] * gram[j * count + k];
      gram[row + j] = i === j ? Math.sqrt(Math.max(1e-12, d + ridge)) : d / gram[j * count + j];
    }
    for (let j = 0; j < i; j++) weights[i] -= weights[j] * gram[row + j];
    weights[i] /= gram[row + i];
  }
  for (let i = count - 1; i >= 0; i--) {
    for (let j = i + 1; j < count; j++) weights[i] -= weights[j] * gram[j * count + i];
    weights[i] /= gram[i * count + i];
    for (let k = 0; k < n; k++) y[k] -= weights[i] * x[k + i];
  }
  if (speakerPower(y) < (energy < n * .0004 ? .25 : .15) * energy)
    return [y.fill(0), ref.length - n - best];
  return [y, null];
}

// Keep the spectral tests and the transport decisions in sync with playback/follow_up.py.
class GuitarSpectrum {
  constructor() {
    this.re = new Float64Array(4096);
    this.im = new Float64Array(4096);
    this.reverse = new Uint16Array(4096);
    this.cos = new Float64Array(2048);
    this.sin = new Float64Array(2048);
    for (let i = 0; i < 4096; i++) {
      this.reverse[i] = (this.reverse[i >> 1] >> 1) | ((i & 1) << 11);
      if (i < 2048) {
        this.cos[i] = Math.cos(-2 * Math.PI * i / 4096);
        this.sin[i] = Math.sin(-2 * Math.PI * i / 4096);
      }
    }
  }

  analyse(samples, sampleRate, exact) {
    if (sampleRate < 8000 || samples.length < sampleRate * .045) return [0, []];
    const stride = Math.max(1, Math.round(sampleRate / 12000));
    const n = Math.min(2048, Math.floor(Math.min(samples.length, sampleRate * .1) / stride));
    const {re, im, sin, cos, reverse} = this;
    re.fill(0); im.fill(0);
    let mean = 0, sum = 0, p = samples.length - n * stride;
    for (let i = 0; i < n; i++) {
      let v = 0;
      for (let j = 0; j < stride; j++) v += samples[p++];
      re[reverse[i]] = v / stride;
      mean += v / stride;
    }
    mean /= n;
    for (let i = 0; i < n; i++) {
      const v = re[reverse[i]] - mean;
      sum += v * v;
      re[reverse[i]] = v * (.5 - .5 * Math.cos(2 * Math.PI * i / (n - 1)));
    }
    const level = Math.sqrt(sum / n);
    if (!(level >= .001)) return [0, []];

    // Radix-2 FFT. Input is already in bit-reversed order.
    for (let half = 1; half < 4096; half *= 2) {
      const jump = 2048 / half;
      for (let block = 0; block < 4096; block += 2 * half) {
        for (let j = 0, k = 0; j < half; j++, k += jump) {
          const a = block + j, b = a + half;
          const x = re[b] * cos[k] - im[b] * sin[k], y = re[b] * sin[k] + im[b] * cos[k];
          re[b] = re[a] - x; im[b] = im[a] - y;
          re[a] += x; im[a] += y;
        }
      }
    }
    let total = 0;
    for (let i = 0; i <= 2048; i++) {
      re[i] = re[i] ** 2 + im[i] ** 2;
      total += re[i];
    }
    const step = sampleRate / (stride * 4096), bins = [];
    const lo = exact ? 38 : 65, hi = exact ? 2450 : 1400;
    for (let i = Math.floor(lo / step); i <= hi / step; i++) {
      if (re[i] > re[i - 1] && re[i] >= re[i + 1]) bins.push(i);
    }
    bins.sort((a, b) => re[b] - re[a]);
    const top = re[bins[0]];
    if (!bins.length || top * (4096 / n) < total * .04) return [level, []];
    const log = i => Math.log(Math.max(1e-24, re[i]));
    const peaks = [], stronger = [];
    for (const i of bins.slice(0, 12)) {
      if (re[i] < top * .04) break;
      const a = log(i - 1), b = log(i), c = log(i + 1);
      const hz = (i + .5 * (a - c) / (a - 2 * b + c)) * step;
      const harmonic = stronger.some(([low, power]) => low < hz * .55 &&
        Math.abs(hz / low - Math.round(hz / low)) < .035 && re[i] < .26 * power);
      if (hz >= lo && hz <= hi && !harmonic) peaks.push(hz);
      stronger.push([hz, re[i]]);
    }
    return [level, peaks];
  }
}

class FollowUp {
  constructor(timing, measures = null) {
    this.spectrum = new GuitarSpectrum();
    const {cues, offset = 0, end} = timing;
    this.start = cues[0].start + offset;
    this.end = end + offset;
    this.times = []; this.notes = [];
    if (measures) {
      for (const [i, cue] of cues.entries()) {
        const bar = measures[cue.source_index];
        if (!bar || this.times.length + bar.length > 100000) {
          this.times = []; this.notes = []; break;
        }
        const span = (cues[i + 1]?.start ?? end) - cue.start;
        for (const event of bar) {
          this.times.push(cue.start + offset + event.at * span);
          this.notes.push(event.notes);
        }
      }
    }
    this.exact = Boolean(this.times.length);
    this.reset();
  }

  reset() {
    this.held = false; this.expected = [];
    this.hz = this.target = this.level = 0;
    this.next = this.missed = this.heard = this.candidate = this.lastPosition = this.attack = null;
    this.tailUntil = this.speakerAt = -Infinity;
    this.speakerLag = null;
  }

  bound(position, inclusive) {
    let lo = 0, hi = this.times.length;
    while (lo < hi) {
      const mid = (lo + hi) >> 1, t = this.times[mid];
      if (t < position || (inclusive && t === position)) lo = mid + 1;
      else hi = mid;
    }
    return lo;
  }

  restruck(samples, sampleRate) {
    const n = Math.floor(sampleRate * .02);
    if (samples.length < n * 3) return false;
    let previous = Infinity, pos = samples.length - n * 3;
    for (let part = 0; part < 3; part++) {
      let power = 0;
      for (let i = 0; i < n; i++) power += samples[pos++] ** 2;
      if (power > previous * 2.56) return true;
      previous = power;
    }
    return false;
  }

  matches(notes, peaks) {
    const hits = new Set();
    for (const note of notes) {
      const hz = 440 * 2 ** ((note - 69) / 12);
      if (peaks.some(f => Math.abs(f / hz - 1) <= .026)) hits.add(note % 12);
    }
    return hits.size >= Math.min(2, new Set(notes.map(n => n % 12)).size);
  }

  confirmed(now, ok, minimum = .028) {
    if (!ok) this.candidate = null;
    else if (this.candidate === null || now - this.candidate > .20) this.candidate = now;
    else if (now - this.candidate >= minimum) { this.candidate = null; return true; }
    return false;
  }

  step(samples, sampleRate, position, now, rate = 1, transpose = 0, reference = null) {
    if (!this.held && this.lastPosition !== null && position < this.lastPosition - .1) this.reset();
    this.lastPosition = position;
    const lag = this.speakerLag;
    this.speakerLag = null;
    if (this.held && now < this.tailUntil) return null;
    let hasOutput = false;
    if (!this.held && reference?.length) {
      const ref = speakerFrame(reference, sampleRate, 7200);
      if (speakerPower(ref) > ref.length * 1e-9) {
        this.speakerAt = now; hasOutput = true;
        [samples, this.speakerLag] = removeSpeaker(speakerFrame(samples, sampleRate, 1024), ref, lag);
        sampleRate = 12000;
      }
    }
    const [level, peaks] = this.spectrum.analyse(samples, sampleRate, this.exact), hz = peaks[0] || 0;
    if (hz && (level > this.level * 1.16 || Math.abs(hz - this.hz) > hz * .04 ||
               this.restruck(samples, sampleRate))) this.attack = now;
    const previous = this.hz;
    this.hz = hz; this.level = level;
    const fresh = this.attack !== null && now - this.attack <= .65;
    if (this.held) {
      const ok = peaks.length && (!this.exact || (fresh && this.matches(this.expected, peaks)));
      if (this.confirmed(now, ok)) {
        this.held = false; this.heard = now; this.missed = null;
        if (this.exact) this.next++;
        this.expected = [];
        return 'resume';
      }
      return null;
    }
    if (!this.exact) {
      if (position < this.start || position >= this.end) {
        this.heard = this.candidate = null; return null;
      }
      const arming = hasOutput && this.heard === null;
      if (arming && previous && !peaks.some(f => Math.abs(f / previous - 1) < .03)) this.candidate = null;
      if (this.confirmed(now, peaks.length, arming ? .075 : .028)) {
        this.heard = now; this.target = position;
      }
      if (this.heard === null || now - this.heard < .55 / Math.max(.6, Math.min(1, rate))) return null;
    } else {
      const stop = this.bound(position, true);
      if (this.next === null) this.next = Math.max(stop - 1, this.bound(position - .12 * rate, false));
      if (this.next >= stop) return null;
      if (this.missed === null) this.missed = now;
      if (peaks.length && fresh) {
        for (let i = stop - 1; i >= Math.max(this.next, stop - 12); i--) {
          if (hasOutput && position - this.times[i] < .055 * rate) continue;
          if (this.matches(this.notes[i].map(n => n + transpose), peaks)) {
            this.next = i + 1; this.missed = null; return null;
          }
        }
      }
      if (now - this.missed < .40) return null;
      this.target = this.times[this.next];
      this.expected = this.notes[this.next].map(n => n + transpose);
    }
    this.candidate = null; this.held = true;
    if (now - this.speakerAt < .2) this.tailUntil = now + .44;
    return 'pause';
  }
}
const $ = id => document.getElementById(id);
function setText(element, text) {
  // Keep the pressed label's text node until WebKit can dispatch its click.
  if (element.textContent !== text) element.textContent = text;
}
const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
const number = (id, lo, hi, fallback) => {
  const v = Number($(id).value); return Number.isFinite(v) ? clamp(v, lo, hi) : fallback;
};
const clockText = t => `${String(Math.floor(Math.max(0, t) / 60)).padStart(2, '0')}:${String(Math.floor(Math.max(0, t)) % 60).padStart(2, '0')}`;
let archive = null, ctx = null, stretch = null, musicGain = null, clickGain = null;
let decodedAudio = null, audioTask = null, audioGeneration = 0, audioPending = 0;
let selectionGeneration = 0;
let ready = false, loading = false, playing = false, metro = false, position = 0, duration = 0;
let segment = null, upcoming = null, latency = .1, independentOrigin = 0, clickUntil = 0;
let shownPage = -1, pendingPage = -1, pageGeneration = 0, currentCue = -1, urls = new Map(), sources = new Set();
let pageSlots = [], wantedPages = new Set(), pageLoads = new Map(), pageErrors = new Map();
let paperViewHeight = 0;
let followCue = -1, followTime = 0, followStamp = 0, followMotion = null;
let token = 0, timer = null, wakeLock = null, seeking = false;
let ensemble = null;
let microphone = null;
function setStatus(text, error = false) {
  for (const id of ['status', 'sessionFileStatus']) {
    $(id).textContent = text;
    $(id).classList.toggle('file-error', error);
  }
}
const fail = error => { pause(); ensemble?.unready(); setStatus(error?.message || '작업을 마치지 못했습니다. 다시 열어 주세요.', true); };
function phaseAt(input) {
  const step = 60 / number('bpm', 20, 400, 120) * 4 / Number($('unit').value);
  const beat = (input - number('origin', -30, 1800, 0)) / step;
  return {step, beat, whole: Math.floor(beat + 1e-7), phase: ((beat % 1) + 1) % 1};
}
function deadline(promise, milliseconds, message) {
  let timeout;
  return Promise.race([promise, new Promise((_, reject) => {
    timeout = setTimeout(() => reject(new Error(message)), milliseconds);
  })]).finally(() => clearTimeout(timeout));
}
function audioSessionMode() {
  // iPad의 무음 스위치와 마이크 권한을 함께 고려한다.
  try { if (navigator.audioSession) navigator.audioSession.type = microphone ? 'play-and-record' : 'playback'; } catch (_) {}
}
function audioContext() {
  if (!ctx) {
    const Audio = window.AudioContext || window.webkitAudioContext;
    requireMagic(Audio && window.isSecureContext, 'Safari·Chrome의 웹주소에서 열어 주세요. 이 브라우저에서는 소리를 준비할 수 없습니다.');
    ctx = new Audio({sampleRate: 44100, latencyHint: 'interactive'});
    musicGain = ctx.createGain(); musicGain.connect(ctx.destination);
    clickGain = ctx.createGain(); clickGain.connect(ctx.destination);
    ctx.onstatechange = () => {
      if (ctx.state !== 'running' && microphone?.detector) stopFollowUp('소리 입력이 중단되었습니다. 마이크를 다시 켜 주세요.');
      if (ctx.state !== 'running' && (playing || metro || ensemble?.prepared)) {
        ensemble?.unready(); pause(); metro = false; updateMetro(); setStatus('소리가 일시정지되었습니다. 재생을 다시 눌러 주세요.');
      }
    };
  }
  musicGain.gain.value = number('volume', 0, 100, 75) / 100;
  clickGain.gain.value = number('metroVolume', 0, 100, 55) / 100;
  return ctx;
}
async function audioReady() {
  if (document.hidden) return false;
  const generation = audioGeneration;
  audioSessionMode();
  const context = audioContext();
  const current = () => generation === audioGeneration && !document.hidden;
  audioPending++;
  try {
    // Even a running context needs the explicit start request after an interruption.
    await deadline(context.resume(), 4000,
      '소리를 시작하지 못했습니다. 화면을 켠 상태에서 재생 또는 합주 준비를 다시 눌러 주세요.');
    if (!current()) return false;
    const start = context.currentTime, until = performance.now() + 1000;
    const advanced = () => Number.isFinite(context.currentTime) && context.currentTime > start;
    while (context.state === 'running' && !advanced() && performance.now() < until) {
      await new Promise(resolve => setTimeout(resolve, 50));
      if (!current()) return false;
    }
    requireMagic(context.state === 'running', '소리가 일시정지되었습니다. 재생 또는 합주 준비를 다시 눌러 주세요.');
    if (!advanced()) {
      const message = '소리 출력이 멈췄습니다. 재생 또는 합주 준비를 다시 눌러 주세요.';
      // Release a stalled output so the next user action can resume it; keep the song.
      await deadline(context.suspend(), 1000, message).catch(() => {});
      if (!current()) return false;
      throw new Error(message);
    }
    return true;
  } catch (error) {
    if (!current()) return false;
    throw error;
  } finally {
    audioPending--;
  }
}
function discardNode(node) {
  if (!node) return;
  node.disconnect();
  // A suspended worklet may not reply. Cleanup must never hold the file picker closed.
  const timeout = setTimeout(() => node.port.close(), 1000);
  try {
    node.dropBuffers().catch(() => {}).finally(() => { clearTimeout(timeout); node.port.close(); });
  } catch (_) { clearTimeout(timeout); node.port.close(); }
}
async function preparePlayback() {
  const selected = archive, generation = audioGeneration;
  if (!await audioReady() || generation !== audioGeneration) return false;
  if (!ready || loading || archive !== selected) return false;
  if (stretch) return true;
  if (!audioTask) {
    const decoded = decodedAudio, task = {cancelled: false, node: null, promise: null, cancel: null};
    requireMagic(decoded, '반주를 다시 열어 주세요.');
    audioTask = task;
    const prepare = async () => {
      const node = await SignalsmithStretch(ctx, {numberOfInputs: 1, numberOfOutputs: 1, outputChannelCount: [2]});
      if (task.cancelled) { discardNode(node); return false; }
      task.node = node; node.connect(musicGain);
      const nextLatency = await node.latency();
      if (task.cancelled) return false;
      const channels = [decoded.getChannelData(0).slice(), decoded.getChannelData(1).slice()];
      await node.addBuffers(channels, channels.map(c => c.buffer));
      if (task.cancelled) return false;
      requireMagic(ctx.state === 'running', '소리가 일시정지되었습니다. 재생 또는 합주 준비를 다시 눌러 주세요.');
      stretch = node; task.node = null; latency = nextLatency; decodedAudio = null;
      return true;
    };
    const cancelled = new Promise(resolve => { task.cancel = () => resolve(false); });
    task.promise = deadline(Promise.race([prepare(), cancelled]), 15000,
      '반주 재생을 준비하지 못했습니다. 재생 또는 합주 준비를 다시 눌러 주세요.').catch(error => {
      task.cancelled = true; discardNode(task.node); task.node = null;
      if (archive === selected) throw error;
      return false;
    }).finally(() => { if (audioTask === task) audioTask = null; });
  }
  try {
    const prepared = await audioTask.promise;
    return prepared && generation === audioGeneration && !document.hidden;
  } catch (error) {
    if (generation !== audioGeneration || document.hidden) return false;
    throw error;
  }
}
function silenceClicks() {
  for (const source of sources) { try { source.stop(); } catch (_) {} }
  sources.clear(); clickUntil = ctx?.currentTime || 0;
}
function drum(when, strong, count = false) {
  if (!ctx || when < ctx.currentTime - .015 || clickGain.gain.value === 0) return;
  const osc = ctx.createOscillator(), gain = ctx.createGain();
  osc.type = count ? 'triangle' : 'sine';
  const frequency = count ? (strong ? 150 : 340) : (strong ? 1300 : 900);
  osc.frequency.setValueAtTime(frequency, when);
  if (count) osc.frequency.exponentialRampToValueAtTime(strong ? 48 : 110, when + .09);
  gain.gain.setValueAtTime(.0001, when);
  gain.gain.exponentialRampToValueAtTime(count ? .8 : .3, when + .003);
  gain.gain.exponentialRampToValueAtTime(.0001, when + (count ? .14 : .045));
  osc.connect(gain); gain.connect(clickGain);
  sources.add(osc); osc.onended = () => { sources.delete(osc); osc.disconnect(); gain.disconnect(); };
  osc.start(when); osc.stop(when + .16);
}
function scheduleNode(active, output, input, rate = number('speed', 25, 200, 100) / 100) {
  // The bundled scheduling adapter retains earlier segments until their actual output time.
  stretch.schedule({active, output, input, rate, semitones: Number($('key').value), loopStart: 0, loopEnd: 0}).catch(fail);
}
function loopBounds() {
  if (ensemble?.role === 'member' && ensemble.remoteState) return ensemble.remoteState.loop || [0, duration];
  if (!archive || !$('loop').checked) return [0, duration];
  const cues = archive.timing.cues, offset = archive.timing.offset;
  const first = Number($('loopStart').value), last = Number($('loopEnd').value);
  requireMagic(Number.isInteger(first) && Number.isInteger(last) && first <= last && cues[first] && cues[last], '끝 마디는 시작 마디보다 뒤에 골라 주세요.');
  const lo = Math.max(0, cues[first].start + offset);
  const hi = Math.min(duration, (cues[last + 1]?.start ?? archive.timing.end) + offset);
  requireMagic(hi > lo, '선택한 마디가 반주 시간 범위 밖입니다.'); return [lo, hi];
}
function createSegment(input, earliest, count) {
  const [, end] = loopBounds(), rate = number('speed', 25, 200, 100) / 100;
  const beat = phaseAt(input), beatSeconds = beat.step / rate;
  const countBeats = count ? Number($('countBars').value) * number('beats', 1, 16, 4) : 0;
  const firstCountBeat = Math.ceil(beat.beat - 1e-7) - countBeats;
  const countDuration = count ? (beat.beat - firstCountBeat) * beatSeconds : 0;
  const out = earliest + countDuration;
  const s = {input, end, rate, out, until: out + (end - input) / rate,
             countStart: earliest, countBeats, beatSeconds, firstCountBeat};
  scheduleNode(true, out, input, rate);
  scheduleNode(false, s.until, end, rate);
  if (ensemble?.pending) ensemble.pending.armed = false;
  return s;
}
function nowPosition(time = ctx?.currentTime) {
  if (!playing || !segment || !ctx) return position;
  if (upcoming && time >= upcoming.countStart) { segment = upcoming; upcoming = null; }
  return clamp(segment.input + Math.max(0, time - segment.out) * segment.rate, 0, segment.end);
}
function setPlayLabel(preparing = false) {
  const held = microphone?.detector?.held;
  const name = preparing ? '소리 준비 중…' : held ? '대기 취소' : playing ? '일시정지' : '재생';
  setText($('playLabel'), name);
  $('play').classList.toggle('playing', playing || !!held);
  $('play').classList.toggle('waiting', !!held);
  $('play').setAttribute('aria-label', name);
  $('play').title = name;
}
function pause(automatic = false) {
  position = nowPosition(); playing = false; segment = upcoming = null; token++;
  if (!automatic && microphone?.detector) {
    resetMicrophone();
    setStatus('일시정지했습니다. 재생을 눌러 이어서 연습하세요.');
  }
  if (stretch && ctx) scheduleNode(false, ctx.currentTime, position);
  silenceClicks(); setPlayLabel();
  if (wakeLock) { wakeLock.release().catch(() => {}); wakeLock = null; }
}
async function play(count = $('count').checked || ($('loop').checked && $('loopCount').checked)) {
  if (!ready || loading) return;
  resetMicrophone();
  const generation = ++token;
  setPlayLabel(true);
  try {
    if (!await preparePlayback()) return;
  } catch (error) {
    if (generation === token) throw error;
    return;
  } finally {
    if (generation === token) setPlayLabel();
  }
  if (generation !== token) return;
  startPlayback(count);
}
function startPlayback(count) {
  requireMagic(ctx.state === 'running', '소리가 일시정지되었습니다. 재생을 다시 눌러 주세요.');
  const [lo, hi] = loopBounds();
  if (position < lo || position >= hi - .001) position = lo;
  silenceClicks();
  segment = createSegment(position, ctx.currentTime + Math.max(.12, latency + .03), count);
  upcoming = null; playing = true; tick(); setPlayLabel();
  if (microphone?.detector) microphone.segment = segment;
  setStatus(archive.timing.reviewed ? '재생 중입니다.' : '재생 중 · 자동 추정한 마디입니다. 반주와 맞는지 확인해 주세요.');
  if (navigator.wakeLock) navigator.wakeLock.request('screen').then(lock => {
    if (playing) wakeLock = lock; else lock.release();
  }).catch(() => {});
}
async function seek(target, resume = playing) {
  pause(); const [lo, hi] = loopBounds(); position = clamp(target, lo, Math.max(lo, hi - .001));
  resetFollow(); showPosition(); if (resume) await play(false);
}
function resetMicrophone() {
  if (!microphone?.detector) return;
  microphone.detector.reset();
  microphone.referenceStart = ctx.currentTime;
  microphone.reference.fill(0);
  setText($('followUpState'), '마이크 켜짐 · 재생 대기');
  setText($('followUpHz'), '');
}
function stopFollowUp(message = '') {
  const mic = microphone;
  microphone = null;
  $('followUp').checked = false;
  const warn = message && (mic?.detector || scoreExpanded || $('practicePanel').hidden || $('optionsSidebar').hidden);
  $('followUpLive').hidden = !warn;
  setText($('followUpStop'), warn ? '닫기' : '마이크 끄기');
  setText($('followUpState'), warn ? message : '');
  setText($('followUpHz'), '');
  setText($('followUpStatus'), message);
  if (!mic) return;
  clearInterval(mic.timer);
  mic.stream?.getTracks().forEach(track => track.stop());
  mic.source?.disconnect();
  for (const gain of mic.taps) gain.disconnect(mic.output);
  mic.samples?.fill(0);
  mic.reference?.fill(0);
  audioSessionMode();
  if (mic.detector?.held) {
    setPlayLabel();
    setStatus('일시정지했습니다. 재생을 눌러 이어서 연습하세요.');
  }
}
function followUpNote(midi) {
  const names = ['C','C♯','D','D♯','E','F','F♯','G','G♯','A','A♯','B'];
  return names[(midi % 12 + 12) % 12] + (Math.floor(midi / 12) - 1);
}
function followUpInput(mic) {
  if (microphone !== mic || seeking || document.hidden) return;
  const detector = mic.detector;
  if (!playing && !detector.held) return;
  const current = nowPosition();
  // 반복 카운트가 끝나기 전에는 드럼 소리를 기타 입력으로 판단하지 않는다.
  if (playing && (ctx.currentTime < segment.out || ctx.currentTime >= segment.until)) {
    setText($('followUpState'), '마이크 켜짐 · 반주 대기');
    setText($('followUpHz'), '');
    return;
  }
  if (playing && mic.segment !== segment) {
    detector.reset();
    mic.segment = segment;
    mic.referenceStart = segment.countStart;
  }
  mic.analyser.getFloatTimeDomainData(mic.samples);
  if (playing) {
    mic.output.getFloatTimeDomainData(mic.reference);
    // 이동·반복 전의 소리는 새 구간의 반주가 아니다.
    const elapsed = Math.round((ctx.currentTime - mic.referenceStart) * ctx.sampleRate);
    mic.reference.fill(0, 0, Math.max(0, mic.reference.length - elapsed));
  }
  const transpose = (archive.activeAudio.pitch_semitones || 0) + Number($('key').value);
  const action = detector.step(mic.samples, ctx.sampleRate, current, performance.now() / 1000,
    segment?.rate ?? mic.segment.rate, transpose, playing ? mic.reference : null);
  if (action === 'pause') {
    const [lo, hi] = loopBounds();
    pause(true);
    position = clamp(detector.target, lo, Math.max(lo, hi - .002));
    resetFollow(); showPosition();
    setStatus('자동 일시정지 · 다시 연주하면 이어집니다. 대기 취소를 누르면 멈춘 채로 유지됩니다.');
  } else if (action === 'resume') {
    // 같은 오디오 그래프에서 이어야 재개할 때 카운트와 준비 지연이 붙지 않는다.
    startPlayback(false);
  }
  const expected = detector.held && detector.expected.length ? detector.expected.map(followUpNote).join(' · ') : '기타 연주';
  setText($('followUpState'), detector.held ? '자동 정지 · ' + expected + ' 대기' :
    detector.exact ? '마이크 켜짐 · 악보 음 대조' : '마이크 켜짐 · 음높이 감지');
  setText($('followUpHz'), detector.hz ? Math.round(detector.hz) + ' Hz' : '');
}
async function startFollowUp() {
  if ($('followUp').disabled || document.hidden) return stopFollowUp();
  if (microphone) return;
  if (!window.isSecureContext || !navigator.mediaDevices?.getUserMedia) {
    stopFollowUp('마이크를 지원하는 브라우저에서 HTTPS 재생기를 열어 주세요.');
    return;
  }
  $('followUpLive').hidden = true;
  setText($('followUpStop'), '마이크 끄기');
  const mic = microphone = {taps: []};
  const interrupted = () => {
    if (mic === microphone) stopFollowUp('마이크 입력이 끊겼습니다. 장치를 확인하고 다시 켜 주세요.');
  };
  setText($('followUpStatus'), '마이크 사용 권한을 기다리고 있습니다.');
  try {
    audioSessionMode();
    const resumed = deadline(ctx.resume(), 4000, '소리를 시작하지 못했습니다.').catch(() => false);
    const stream = await navigator.mediaDevices.getUserMedia({
      audio: {channelCount: 1, echoCancellation: {ideal: true}, noiseSuppression: false, autoGainControl: false}
    });
    // 허용 창이 열린 사이에 사용자가 껐거나 파일을 바꿨을 수 있다.
    if (mic !== microphone) { stream.getTracks().forEach(track => track.stop()); return; }
    mic.stream = stream;
    const track = stream.getAudioTracks()[0];
    if (!track || track.readyState !== 'live') return interrupted();
    track.addEventListener('ended', interrupted);
    track.addEventListener('mute', interrupted);
    const measures = await archive.followNotes();
    await resumed;
    if (mic !== microphone) return;
    if (ctx.state !== 'running' || track.muted || document.hidden) return interrupted();
    mic.detector = new FollowUp(archive.timing, measures);
    mic.segment = segment;
    mic.source = ctx.createMediaStreamSource(stream);
    mic.analyser = ctx.createAnalyser();
    mic.analyser.fftSize = 2 ** Math.ceil(Math.log2(ctx.sampleRate * .085));
    mic.samples = new Float32Array(mic.analyser.fftSize);
    mic.source.connect(mic.analyser);
    // 음량을 거친 두 출력을 한 번만 섞는다. 분석기는 스피커에 연결하지 않는다.
    mic.output = ctx.createAnalyser();
    mic.output.fftSize = 32768;
    mic.reference = new Float32Array(mic.output.fftSize);
    mic.referenceStart = ctx.currentTime;
    for (const gain of [musicGain, clickGain]) {
      gain.connect(mic.output);
      mic.taps.push(gain);
    }
    setText($('followUpStatus'), mic.detector.exact ?
      '선택한 파트의 음·코드와 마이크 주파수를 대조합니다. 악보의 쉼표는 그대로 지나갑니다.' :
      '음표 정보가 없어 기타 음높이와 연주 간격으로 판단합니다. 긴 쉼표에서도 멈출 수 있습니다.');
    setText($('followUpState'), '마이크 켜짐 · 재생 대기');
    setText($('followUpHz'), '');
    $('followUpLive').hidden = false;
    mic.timer = setInterval(() => {
      try { followUpInput(mic); }
      catch (_) { interrupted(); }
    }, 40);
  } catch (error) {
    if (mic !== microphone) return;
    stopFollowUp(error.name === 'NotAllowedError' ? '브라우저와 기기 설정에서 마이크 접근을 허용해 주세요.' :
      '마이크를 시작하지 못했습니다. 입력 장치와 브라우저 권한을 확인해 주세요.');
  }
}
$('followUp').onchange = () => $('followUp').checked ? startFollowUp() : stopFollowUp();
$('followUpStop').onclick = () => stopFollowUp();
function cueAt(time) {
  if (!archive) return -1;
  // 시작 싱크를 뺄 때 생긴 반올림 오차로 직전 마디에 머물지 않게 한다.
  const cues = archive.timing.cues, t = time - archive.timing.offset + 1e-9;
  let low = 0, high = cues.length;
  while (low < high) { const middle = (low + high) >>> 1; if (cues[middle].start <= t) low = middle + 1; else high = middle; }
  return t < archive.timing.end ? low - 1 : cues.length;
}
function beatsBetween(s, from, to) {
  const beats = number('beats', 1, 16, 4);
  if (s.countBeats) for (let i = 0; i < s.countBeats; i++) {
    const when = s.countStart + i * s.beatSeconds;
    if (when >= from && when < to && when < s.out - .001) drum(when, ((s.firstCountBeat + i) % beats + beats) % beats === 0, true);
  }
  if (!metro || !$('linked').checked) return;
  const start = Math.max(from, s.out), finish = Math.min(to, s.until);
  if (finish <= start) return;
  const step = phaseAt(s.input).step, origin = number('origin', -30, 1800, 0);
  let n = Math.max(0, Math.ceil((s.input + (start - s.out) * s.rate - origin) / step - 1e-7));
  for (;; n++) {
    const when = s.out + (origin + n * step - s.input) / s.rate;
    if (when >= finish - 1e-7) break;
    if (when >= start - 1e-7) drum(when, n % beats === 0);
  }
}
function tick() {
  if (!ctx || ctx.state !== 'running') return;
  ensemble?.activate();
  const now = ctx.currentTime;
  if (playing) {
    position = nowPosition();
    if (!upcoming && segment.until - now < .4 && (ensemble?.role === 'member' ? ensemble.remoteState?.loop : $('loop').checked)) {
      const [start] = loopBounds();
      upcoming = createSegment(start, Math.max(segment.until, now + latency + .03), $('loopCount').checked);
    }
    // 끝난 구간은 이미 정지 예약돼 있다. 지금 멈추면 직후 합주 이동의 소리까지 지워진다.
    if (!upcoming && now >= segment.until && !ensemble?.pending?.next) {
      pause();
      if (microphone) stopFollowUp();
    }
  }
  ensemble?.arm();
  const from = Math.max(now, clickUntil), to = now + .18;
  if (playing) {
    const cutoff = ensemble?.pending?.at ?? Infinity;
    beatsBetween(segment, from, Math.min(to, cutoff));
    if (upcoming) beatsBetween(upcoming, from, Math.min(to, cutoff));
  }
  if (ensemble?.pending?.next) beatsBetween(ensemble.pending.next, Math.max(from, ensemble.pending.at), to);
  if (metro && !$('linked').checked) {
    const step = phaseAt(0).step, beats = number('beats', 1, 16, 4);
    let n = Math.max(0, Math.ceil((from - independentOrigin) / step - 1e-7));
    for (; independentOrigin + n * step < to; n++) drum(independentOrigin + n * step, n % beats === 0);
  }
  clickUntil = to;
}
function updateMetro() {
  const action = metro ? '메트로놈 끄기' : '메트로놈 켜기';
  $('metro').setAttribute('aria-label', action);
  $('metro').title = action;
  $('metro').setAttribute('aria-pressed', String(metro));
  const beats = Math.round(number('beats', 1, 16, 4)); $('beats').value = beats;
  if ($('dots').children.length !== beats) $('dots').replaceChildren(...Array.from({length: beats}, () => {
    const dot = document.createElement('span'); dot.className = 'dot'; return dot;
  }));
  const rate = $('linked').checked ? number('speed', 25, 200, 100) / 100 : 1;
  $('effective').textContent = `${(number('bpm', 20, 400, 120) * rate).toFixed(1)} BPM`;
}
function updateMetroState() {
  let text = '꺼짐';
  if (metro) {
    if (number('metroVolume', 0, 100, 55) === 0) text = '음량 0% · 박자 설정에서 올려 주세요';
    else if (!$('linked').checked) text = '메트로놈 단독 재생 중';
    else if (!playing) text = '반주 대기 중';
    else if (segment && ctx.currentTime < segment.out) text = segment.countBeats ? '드럼 카운트 후 반주와 시작' : '반주 시작 준비 중';
    else if (nowPosition() < number('origin', -30, 1800, 0)) text = '설정한 첫 박을 기다리는 중';
    else text = '반주와 함께 재생 중';
  }
  if ($('metroState').textContent !== text) {
    $('metroState').textContent = text;
    $('metro').title = $('metro').getAttribute('aria-label') + ' · ' + text;
    $('metroSettings').querySelector('summary').title = '메트로놈 설정 · ' + text;
  }
}
function updateDots() {
  let beat = null;
  if (ctx && playing && segment && ctx.currentTime < segment.out && ctx.currentTime >= segment.countStart) {
    beat = segment.firstCountBeat + Math.floor((ctx.currentTime - segment.countStart) / segment.beatSeconds);
  } else if (ctx && metro) {
    if ($('linked').checked && playing && position >= number('origin', -30, 1800, 0)) beat = phaseAt(position).whole;
    if (!$('linked').checked && ctx.currentTime >= independentOrigin) beat = Math.floor((ctx.currentTime - independentOrigin) / phaseAt(0).step);
  }
  const dots = [...$('dots').children];
  dots.forEach((dot, i) => dot.classList.toggle('on', beat !== null && ((beat % dots.length) + dots.length) % dots.length === i));
}
function resetFollow() {
  followCue = -1; followMotion = null; followStamp = 0;
}
function makeScorePages() {
  if (!archive || pageSlots.length) return;
  const firstImage = $('scoreImage'), paper = $('paper'), fragment = document.createDocumentFragment();
  pageSlots = archive.pages.map((page, index) => {
    const element = document.createElement('div'), image = index ? document.createElement('img') : firstImage;
    element.className = 'score-page'; element.dataset.page = index;
    image.className = 'score-image'; image.alt = `악보 ${index + 1}페이지`; image.hidden = true;
    element.append(image); fragment.append(element);
    return {element, image, top: 0, height: 0};
  });
  paper.append(fragment); paper.classList.add('continuous'); $('empty').hidden = true;
  pageSlots.forEach((slot, index) => Ink.attach(slot, index));
  resizePaper();
}
function pageAtHeight(height) {
  let low = 0, high = pageSlots.length;
  while (low < high) {
    const middle = (low + high) >>> 1;
    if (pageSlots[middle].top <= height) low = middle + 1; else high = middle;
  }
  return clamp(low - 1, 0, pageSlots.length - 1);
}
function selectScorePage(index) {
  if (shownPage === index) return;
  $('scoreImage')?.removeAttribute('id');
  pageSlots[index].image.id = 'scoreImage'; shownPage = index;
  $('pageText').textContent = `${index + 1} / ${pageSlots.length}`;
}
function loadScorePage(index) {
  if (pageLoads.has(index)) return pageLoads.get(index);
  if (pageErrors.has(index)) return Promise.reject(pageErrors.get(index));
  if (urls.has(index)) return Promise.resolve(true);
  const selected = archive, pages = selected.pages, generation = pageGeneration;
  const slot = pageSlots[index];
  let cancelled = false;
  const sameScore = () => archive === selected && pages === selected.pages && generation === pageGeneration;
  const current = () => !cancelled && sameScore();
  const prepare = (async () => {
    const bytes = await selected.blob(pages[index].path, 20000000);
    const head = new Uint8Array(await bytes.slice(0, 24).arrayBuffer());
    const view = new DataView(head.buffer), page = pages[index];
    requireMagic(head.length === 24 && head[0] === 137 && decoder.decode(head.slice(1, 4)) === 'PNG' && view.getUint32(16) === page.width && view.getUint32(20) === page.height, '악보 이미지가 손상되었습니다.');
    if (!current() || !wantedPages.has(index)) return false;
    const url = URL.createObjectURL(new Blob([bytes], {type: 'image/png'}));
    urls.set(index, url); slot.image.src = url;
    try { await slot.image.decode(); }
    catch (_) {
      if (!current() || !wantedPages.has(index) || urls.get(index) !== url) return false;
      URL.revokeObjectURL(url); urls.delete(index); slot.image.removeAttribute('src');
      throw new Error('악보 이미지가 손상되었습니다. 파일을 다시 가져와 주세요.');
    }
    if (!current() || !wantedPages.has(index) || urls.get(index) !== url) return false;
    slot.image.hidden = false;
    showHighlight(archive.timing.cues[cueAt(nowPosition())]);
    return true;
  })();
  const task = deadline(prepare, 60000, '악보 페이지를 읽지 못했습니다. 파일을 다시 선택해 주세요.').catch(error => {
    if (!current()) return false;
    cancelled = true;
    const url = urls.get(index);
    if (url) { URL.revokeObjectURL(url); urls.delete(index); }
    slot.image.hidden = true; slot.image.removeAttribute('src');
    pageErrors.set(index, error); throw error;
  }).finally(() => {
    if (pageLoads.get(index) === task) pageLoads.delete(index);
    if (sameScore()) prepareVisiblePages();
  });
  pageLoads.set(index, task);
  return task;
}
function prepareVisiblePages() {
  if (!archive || !pageSlots.length) return;
  const center = Math.max(0, shownPage);
  const queue = [...wantedPages].filter(index => !urls.has(index) && !pageLoads.has(index) && !pageErrors.has(index))
    .sort((a, b) => Math.abs(a - center) - Math.abs(b - center));
  while (queue.length && pageLoads.size < 3) {
    const index = queue.shift();
    loadScorePage(index).catch(error => { if (index === shownPage && ready) fail(error); });
  }
}
function refreshVisiblePages() {
  if (!archive || !pageSlots.length) return;
  const view = $('viewport'), top = view.scrollTop - $('paper').offsetTop;
  const bottom = top + view.clientHeight;
  let first = pageAtHeight(top), last = pageAtHeight(bottom);
  if (first < last && pageSlots[first].top + pageSlots[first].height <= top) first++;
  if (last > first && pageSlots[last].top >= bottom) last--;
  // Keep all visible pages and one neighbor on either side, not the whole score.
  wantedPages = new Set();
  for (let index = Math.max(0, first - 1); index <= Math.min(pageSlots.length - 1, last + 1); index++) wantedPages.add(index);
  for (const [index, url] of urls) if (!wantedPages.has(index)) {
    pageSlots[index].image.hidden = true; pageSlots[index].image.removeAttribute('src');
    URL.revokeObjectURL(url); urls.delete(index);
  }
  if (!$('follow').checked) selectScorePage(pageAtHeight(top + view.clientHeight / 2));
  prepareVisiblePages(); showHighlight(archive.timing.cues[cueAt(nowPosition())]);
  Ink.refresh();
}
async function ensureScorePage(index) {
  const generation = pageGeneration;
  while (generation === pageGeneration && !pageLoads.has(index) && !urls.has(index) && pageLoads.size >= 3) {
    await Promise.race([...pageLoads.values()].map(task => task.catch(() => false)));
  }
  if (generation !== pageGeneration) return false;
  return loadScorePage(index);
}
async function showPage(index) {
  if (!archive || index < 0 || index >= archive.pages.length) return;
  makeScorePages();
  const generation = pageGeneration;
  pendingPage = index; selectScorePage(index); resetFollow();
  const view = $('viewport');
  view.scrollTo(0, Math.max(0, pageSlots[index].top + $('paper').offsetTop - 16));
  if ($('follow').checked) showPosition();
  refreshVisiblePages(); wantedPages.add(index);
  await ensureScorePage(index);
  if (generation !== pageGeneration || pendingPage !== index) return;
  pendingPage = -1;
  showHighlight(archive.timing.cues[cueAt(nowPosition())]);
}
function resizePaper() {
  if (!archive || !pageSlots.length) return;
  const paper = $('paper'), view = $('viewport');
  const previousHeight = paperViewHeight || view.clientHeight;
  const previous = pageSlots[pageAtHeight(view.scrollTop + previousHeight / 2 - paper.offsetTop)];
  const fraction = previous.height ? (view.scrollTop + previousHeight / 2 - paper.offsetTop - previous.top) / previous.height : 0;
  paperViewHeight = view.clientHeight;
  const width = Math.max(1, view.clientWidth) * Number($('zoom').value);
  const oldWidth = paper.clientWidth, oldHeight = previous.height;
  paper.style.width = width + 'px'; paper.style.minHeight = '0';
  paper.style.paddingBlock = view.clientHeight / 2 + 'px';
  let top = view.clientHeight / 2;
  pageSlots.forEach((slot, index) => {
    const page = archive.pages[index]; slot.top = top; slot.height = width * page.height / page.width;
    slot.element.style.height = slot.height + 'px'; top += slot.height + 16;
  });
  const paperTop = paper.getBoundingClientRect().top;
  pageSlots.forEach(slot => {
    const rect = slot.element.getBoundingClientRect(); slot.top = rect.top - paperTop; slot.height = rect.height;
  });
  resetFollow();
  if (!$('follow').checked && oldHeight) {
    view.scrollTop = paper.offsetTop + previous.top + previous.height * fraction - view.clientHeight / 2;
    if (oldWidth) view.scrollLeft *= width / oldWidth;
  }
  if ($('follow').checked) showPosition();
  refreshVisiblePages();
}
function showHighlight(cue) {
  const highlight = $('highlight'), box = cue?.box, slot = pageSlots[cue?.page];
  highlight.hidden = !$('highlightEnabled').checked || !box || !slot || !urls.has(cue.page);
  if (highlight.hidden) return;
  if (highlight.parentElement !== slot.element) slot.element.append(highlight);
  Object.assign(highlight.style, {left: box.left * 100 + '%', top: box.top * 100 + '%', width: (box.right - box.left) * 100 + '%', height: (box.bottom - box.top) * 100 + '%'});
}
function showPosition() {
  const time = nowPosition(); position = time;
  $('clock').textContent = `${clockText(time)} / ${clockText(duration)}`;
  if (!seeking) $('seek').value = time;
  const index = cueAt(time); currentCue = index;
  const cue = archive?.timing.cues[index];
  $('measure').textContent = cue ? `${cue.measure}마디 · ${cue.visit}회차` : '—';
  showHighlight(cue);
  if (!cue || !$('follow').checked || !pageSlots.length) return;
  const previous = archive.timing.cues[followCue], slot = pageSlots[cue.page];
  const paper = $('paper'), view = $('viewport'), width = slot.element.clientWidth, box = cue.box;
  const end = archive.timing.cues[index + 1]?.start ?? archive.timing.end;
  const fraction = clamp((time - archive.timing.offset - cue.start) / (end - cue.start), 0, 1);
  const measureWidth = (box.right - box.left) * width;
  const focusX = box.left * width + measureWidth * (measureWidth > view.clientWidth ? fraction : .5);
  const x = paper.offsetLeft + focusX - view.clientWidth / 2;
  // A measure's simultaneous staves share one vertical center, including notation and TAB.
  const y = paper.offsetTop + slot.top + (box.top + box.bottom) * slot.height / 2 - view.clientHeight / 2;
  const desiredX = clamp(x, 0, Math.max(0, view.scrollWidth - view.clientWidth));
  const desiredY = clamp(y, 0, Math.max(0, view.scrollHeight - view.clientHeight));
  const now = performance.now(), elapsed = followStamp ? Math.min(50, now - followStamp) : 16;
  if (followCue !== index) {
    const adjacent = playing && index === followCue + 1 && previous && cue.source_index === previous.source_index + 1 &&
      cue.page >= previous.page && cue.page <= previous.page + 1 && time >= followTime && time - followTime < 1 &&
      Math.abs(desiredY - view.scrollTop) <= view.clientHeight;
    followMotion = adjacent && !window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches ?
      {fromX: view.scrollLeft, fromY: view.scrollTop, start: now} : null;
    if (!followMotion) { view.scrollLeft = desiredX; view.scrollTop = desiredY; }
    followCue = index; selectScorePage(cue.page);
    refreshVisiblePages();
    if (pageErrors.has(cue.page)) fail(pageErrors.get(cue.page));
  }
  if (followMotion) {
    const progress = clamp((now - followMotion.start) / 200, 0, 1), smooth = progress * progress * (3 - 2 * progress);
    view.scrollLeft = followMotion.fromX + (desiredX - followMotion.fromX) * smooth;
    view.scrollTop = followMotion.fromY + (desiredY - followMotion.fromY) * smooth;
    if (progress === 1) followMotion = null;
  } else {
    view.scrollLeft += (desiredX - view.scrollLeft) * (1 - Math.exp(-elapsed / 65));
    view.scrollTop = desiredY;
  }
  followTime = time; followStamp = now;
}
function frame() { if (ready) showPosition(); updateDots(); updateMetroState(); requestAnimationFrame(frame); }
function setAvailable(value) {
  for (const id of ['play', 'home', 'seek', 'back', 'forward', 'loop', 'loopStart', 'loopEnd']) $(id).disabled = !value;
  for (const id of ['file', 'sessionFile']) $(id).disabled = loading;
  updateAudioChoiceState(value);
  $('partSelect').disabled = !value || loading;
  ensemble?.update();
}
function clearScorePage() {
  Ink.finish();
  pageGeneration++; shownPage = pendingPage = -1; resetFollow();
  const image = $('scoreImage'), highlight = $('highlight'), paper = $('paper');
  image.hidden = highlight.hidden = true; image.removeAttribute('src');
  paper.append(image, highlight);
  for (const slot of pageSlots) slot.element.remove();
  for (const url of urls.values()) URL.revokeObjectURL(url);
  urls.clear(); pageSlots = []; paperViewHeight = 0; wantedPages.clear(); pageLoads.clear(); pageErrors.clear();
  paper.classList.remove('continuous'); paper.removeAttribute('style');
}
function cancelAudioTask() {
  if (audioTask) {
    audioTask.cancelled = true; audioTask.cancel?.(); discardNode(audioTask.node); audioTask.node = null; audioTask = null;
  }
}
function releaseAudio() {
  cancelAudioTask();
  const node = stretch; stretch = null; decodedAudio = null;
  discardNode(node);
}
async function decodeVariant(selected, variant) {
  const audio = variant.audio, fileError = '파일을 읽지 못했습니다. 파일 앱에서 기기에 다운로드한 뒤 다시 선택해 주세요.';
  const blob = await deadline(selected.blob(audio.path), 60000, fileError);
  const data = await deadline(blob.arrayBuffer(), 60000, fileError);
  if (crypto.subtle) {
    const digest = [...new Uint8Array(await crypto.subtle.digest('SHA-256', data))].map(n => n.toString(16).padStart(2, '0')).join('');
    requireMagic(digest === selected.manifest.entries[audio.path].sha256, '음원 검증에 실패했습니다. 파일을 다시 가져와 주세요.');
  }
  const mp3 = audio.codec === 'mp3';
  const mp3Error = 'MP3 반주를 원본 길이로 재생할 수 없습니다. WAV로 저장한 파일을 사용하거나 브라우저를 업데이트해 주세요.';
  if (mp3) validateMp3(data, audio);
  else if ([4, 5].includes(selected.manifest.version)) validateWav(data, audio);
  let decoded;
  try { decoded = await deadline(audioContext().decodeAudioData(data), 60000, '음원을 읽지 못했습니다. 다시 선택해 주세요.'); }
  catch (error) { if (mp3) throw new Error(mp3Error); throw error; }
  if (mp3 || [4, 5].includes(selected.manifest.version)) requireMagic(decoded.sampleRate === audio.sample_rate && decoded.length === audio.frames && decoded.numberOfChannels === 2, mp3 ? mp3Error : '음원의 원본 샘플 수·채널 정보가 일치하지 않습니다.');
  else requireMagic(Math.abs(decoded.duration - audio.duration) < .05 && decoded.numberOfChannels === 2, '반주 길이·채널 정보가 일치하지 않습니다.');
  return decoded;
}
const AUDIO_TARGET_LABELS = {vocals: '보컬', guitar: '기타', drums: '드럼', bass: '베이스', keys: '키보드', piano: '피아노', synth: '신시사이저'};
function audioChoiceLabel(variant) {
  return variant.targets ? `(${variant.targets.map(target => AUDIO_TARGET_LABELS[target]).join(' + ')}) 없는 반주` : variant.label;
}
function updateAudioChoiceState(available = ready) {
  const count = archive?.audioVariants.length || 0;
  const busy = loading || !!ensemble?.busy || !!ensemble?.downloadTask;
  $('audioVariant').disabled = !available || busy || count < 2;
  const hasOriginal = archive?.audioVariants.some(variant => variant.id === 'original');
  const isOriginal = archive?.activeAudioVariant.id === 'original';
  $('audioOriginal').hidden = !hasOriginal;
  $('audioOriginal').disabled = !available || busy || isOriginal;
  setText($('audioOriginal'), isOriginal ? '원곡 선택됨' : '원곡 선택');
  $('audioChoice').setAttribute('aria-busy', String(busy));
  const single = ensemble?.role ? '저장된 음원이 1개입니다. 이 음원으로 합주합니다.' :
    '저장된 음원이 1개입니다. 바로 재생할 수 있습니다.';
  const progress = loading ? '음원 준비 중… 잠시 기다려 주세요.' : ensemble?.downloadTask ?
    '공유 음원을 받고 있습니다…' : '합주에 연결하고 있습니다…';
  const message = !count ? '' : busy ? progress : count === 1 ?
    single : '이 파일에 저장된 음원만 선택할 수 있습니다.';
  if ($('audioVariantScope').textContent !== message) $('audioVariantScope').textContent = message;
}
function showAudioChoices() {
  const choices = archive?.audioVariants || [];
  const groups = [];
  for (const [mode, label] of [['original', '원곡'], ['without', '악기 없는 반주'], ['stem', '악기만 듣기']]) {
    const variants = choices.filter(variant => variant.mode === mode);
    if (!variants.length) continue;
    const group = document.createElement('optgroup'); group.label = label;
    for (const variant of variants) {
      const option = document.createElement('option'); option.value = variant.id;
      option.textContent = audioChoiceLabel(variant); group.append(option);
    }
    groups.push(group);
  }
  $('audioVariant').replaceChildren(...groups);
  if (archive) $('audioVariant').value = archive.activeAudioVariant.id;
  $('audioChoice').hidden = choices.length === 0;
  $('audioVariantCount').textContent = choices.length ? `파일에 저장된 음원 ${choices.length}개` : '';
  const hasOriginal = choices.some(variant => variant.id === 'original');
  $('audioBundleSummary').textContent = !choices.length ? '' : hasOriginal ? choices.length > 1 ?
    `원곡 + 분리 음원 ${choices.length - 1}개 · 한 파일에 함께 담겨 있습니다.` :
    '원곡이 담긴 연습 파일입니다.' : '분리 음원이 담긴 연습 파일입니다.';
  $('audioOriginalNotice').hidden = !choices.length || hasOriginal;
  $('audioChoiceHelp').open = false;
  $('audioCombinationNotice').hidden = choices.some(variant => variant.targets) || choices.filter(variant => variant.mode === 'without').length < 2;
  showAudioVariantHint(); updateAudioChoiceState();
}
function showAudioVariantHint() {
  const selected = archive?.activeAudioVariant, targets = selected?.targets || [selected?.target];
  if (!selected) { $('audioVariantHint').textContent = ''; return; }
  let detail = selected?.targets ? `함께 제거한 파트: ${selected.targets.map(target => AUDIO_TARGET_LABELS[target]).join(' · ')}. ` : '';
  if (targets.includes('keys')) detail += '키보드는 피아노·오르간 등 건반 계열입니다. ';
  if (targets.includes('synth')) detail += '실험적 분리: 신스 베이스·패드·전자 타악기 등이 함께 포함될 수 있습니다. ';
  $('audioVariantHint').textContent = detail.trim();
}
async function selectAudioVariant(identifier) {
  if (!archive || !ready || loading || archive.activeAudioVariant.id === identifier) return;
  const selected = archive, variant = selected.audioVariant(identifier), generation = ++selectionGeneration;
  const previous = selected.activeAudioVariant;
  stopFollowUp();
  audioGeneration++; ensemble?.unready(); pause(); cancelAudioTask();
  const saved = position;
  loading = true; setAvailable(false); setStatus(`${audioChoiceLabel(variant)} 음원을 준비하고 있습니다…`);
  try {
    const decoded = await decodeVariant(selected, variant);
    if (archive !== selected || generation !== selectionGeneration) return;
    // Keep the old working audio until the selected replacement fully validates.
    releaseAudio(); selected.activeAudioVariant = variant; decodedAudio = decoded;
    $('audioVariant').value = variant.id;
    duration = decoded.duration; position = clamp(saved, 0, duration); segment = upcoming = null;
    updateKey(); showPosition(); showAudioVariantHint();
    setStatus(`${audioChoiceLabel(variant)} · 현재 위치를 유지했습니다. ${ensemble?.role ? '합주 준비를 다시 눌러 주세요.' : '재생을 눌러 이어서 연습하세요.'}`);
  } catch (error) {
    if (archive !== selected || generation !== selectionGeneration) return;
    selected.activeAudioVariant = previous; $('audioVariant').value = previous.id;
    fail(error);
  } finally {
    if (archive === selected && generation === selectionGeneration) {
      loading = false; setAvailable(ready);
    }
  }
}
async function openFile(file) {
  if (!file || loading || Ink.saving) return;
  Ink.finish();
  if (Ink.dirty && !confirm('저장하지 않은 필기가 있습니다. 저장하지 않고 다른 파일을 열까요?')) return;
  stopFollowUp();
  ensemble?.unready();
  selectionGeneration++; loading = true; pause(); ready = false; setAvailable(false);
  setStatus('연습 파일을 확인하고 있습니다…');
  clearScorePage();
  archive = null; Ink.reset();
  showAudioChoices();
  try {
    releaseAudio();
    const fileError = '파일을 읽지 못했습니다. 파일 앱에서 기기에 다운로드한 뒤 다시 선택해 주세요.';
    const next = await deadline(new MagicArchive(file).open(), 60000, fileError);
    setStatus('반주를 준비하고 있습니다…');
    const decoded = await decodeVariant(next, next.activeAudioVariant);
    decodedAudio = decoded;
    archive = next; Ink.reset(); duration = decoded.duration; position = 0; segment = upcoming = null;
    showAudioChoices();
    $('title').textContent = next.manifest.title;
    $('part').textContent = next.manifest.score.kind === 'gp' ? `GP 파트 · ${next.manifest.score.part}` : 'PDF 악보';
    const {kind, encoding} = next.manifest.score;
    $('part').title = kind === 'gp' && encoding ? 'GP 문자 인코딩 · ' + encoding.toUpperCase() : '';
    $('partSelect').replaceChildren(...next.parts.map(part => {
      const option = document.createElement('option'); option.value = part.track;
      option.textContent = part.name + (part.percussion ? ' · 드럼' : ''); return option;
    }));
    $('partSelect').value = next.activePart.track; $('partChoice').hidden = next.parts.length < 2;
    $('seek').max = duration; $('seek').value = 0; $('loop').checked = false; $('key').value = '0';
    const p = next.manifest.practice || {};
    for (const [id, lo, hi, fallback] of [['bpm',20,400,120],['beats',1,16,4],['origin',-30,1800,0]]) $(id).value = Number.isFinite(p[id]) ? clamp(p[id],lo,hi) : fallback;
    $('unit').value = [2,4,8,16].includes(p.unit) ? p.unit : 4;
    for (const id of ['loopStart', 'loopEnd']) $(id).replaceChildren();
    const offset = next.timing.offset;
    next.timing.cues.forEach((cue, index) => {
      const end = next.timing.cues[index + 1]?.start ?? next.timing.end;
      if (cue.start + offset >= duration || end + offset <= 0) return;
      for (const id of ['loopStart', 'loopEnd']) {
        const option = document.createElement('option'); option.value = index;
        option.textContent = `${cue.measure}마디 · ${cue.visit}회차`; $(id).append(option);
      }
    });
    requireMagic($('loopStart').options.length > 0, '악보의 마디 시간이 반주 범위 밖입니다. 컴퓨터에서 시간표를 보정해 주세요.');
    $('loopEnd').selectedIndex = $('loopEnd').options.length - 1;
    const initialCue = next.timing.cues[clamp(cueAt(0), 0, next.timing.cues.length - 1)];
    await deadline(showPage(initialCue.page), 60000, '악보를 읽지 못했습니다. 파일을 다시 선택해 주세요.');
    ready = true; setAvailable(true); updateMetro(); updateKey();
    setStatus(next.timing.reviewed ? '준비 완료 · 재생을 눌러 주세요.' : '준비 완료 · 자동 추정한 마디입니다. 반주와 맞는지 확인해 주세요.');
  } catch (error) {
    archive = null; Ink.reset(); ready = false; seeking = false; position = duration = 0;
    showAudioChoices();
    clearScorePage();
    $('empty').hidden = false;
    $('paper').removeAttribute('style');
    $('pageText').textContent = '0 / 0';
    $('title').textContent = '준비한 곡을 열어 주세요';
    $('part').textContent = '컴퓨터에서 만든 .magic 파일을 선택하세요.';
    $('part').title = '';
    $('partChoice').hidden = true;
    for (const id of ['partSelect', 'loopStart', 'loopEnd']) $(id).replaceChildren();
    $('loop').checked = false;
    $('key').value = '0'; $('seek').max = 1;
    showPosition(); updateKey();
    fail(error);
    releaseAudio();
  } finally {
    loading = false;
    for (const id of ['file', 'sessionFile']) $(id).value = '';
    setAvailable(ready);
  }
}
function updateKey() {
  const base = archive?.activeAudio.pitch_semitones || 0, extra = Number($('key').value), total = base + extra;
  $('keyText').textContent = total ? `원곡 대비 ${total > 0 ? '+' : ''}${total}반음` : '원곡 키';
  $('key').title = `.magic 반주에 적용된 키 ${base >= 0 ? '+' : ''}${base}반음에서 추가 조절`;
}
async function retime() {
  const resume = playing, saved = nowPosition(); pause(); position = saved;
  updateMetro(); updateKey(); $('speedText').textContent = (Number($('speed').value) / 100).toFixed(2) + '×';
  if (resume) await play(false);
}
for (let n = -12; n <= 12; n++) { const option = document.createElement('option'); option.value = n; option.textContent = n ? `${n > 0 ? '+' : ''}${n}반음` : '추가 0'; $('key').append(option); }
$('key').value = 0;
for (const id of ['file', 'sessionFile']) $(id).onchange = event => openFile(event.target.files[0]);
$('audioVariant').onchange = () => selectAudioVariant($('audioVariant').value).catch(fail);
$('audioOriginal').onclick = () => selectAudioVariant('original').catch(fail);
$('play').onclick = () => playing || microphone?.detector?.held ? pause() : play().catch(fail);
$('home').onclick = () => seek(0).catch(fail);
$('seek').oninput = () => { seeking = true; };
$('seek').onchange = () => { const target = Number($('seek').value); seeking = false; seek(target).catch(fail); };
$('seek').addEventListener('pointercancel', () => { seeking = false; });
for (const [id, direction] of [['back',-1],['forward',1]]) $(id).onclick = () => {
  if (!archive) return;
  const index = clamp(cueAt(nowPosition()) + direction * Math.round(number('step',1,10000,1)), 0, archive.timing.cues.length - 1);
  seek(archive.timing.cues[index].start + archive.timing.offset).catch(fail);
};
for (const id of ['speed','key']) $(id).onchange = () => retime().catch(fail);
$('speed').oninput = () => { $('speedText').textContent = (Number($('speed').value) / 100).toFixed(2) + '×'; };
$('speedReset').onclick = () => { $('speed').value = 100; retime().catch(fail); };
$('volume').oninput = () => { if (musicGain) musicGain.gain.value = number('volume',0,100,75) / 100; };
$('metroVolume').oninput = () => { if (clickGain) clickGain.gain.value = number('metroVolume',0,100,55) / 100; };
$('metro').onclick = async () => {
  try {
    if (!metro && !await audioReady()) return;
    metro = !metro; independentOrigin = ctx.currentTime + .1; silenceClicks(); updateMetro();
  } catch (e) { fail(e); }
};
for (const id of ['bpm','beats','unit','origin','linked','countBars','loopCount']) $(id).onchange = () => {
  if (id === 'bpm') $('bpm').value = number('bpm', 20, 400, 120).toFixed(1);
  silenceClicks(); if (ctx) independentOrigin = ctx.currentTime + .1; retime().catch(fail);
};
$('firstBeat').onclick = () => { $('origin').value = clamp(nowPosition(),0,1800).toFixed(3); retime().catch(fail); };
for (const id of ['loop','loopStart','loopEnd']) $(id).onchange = () => {
  const resume = playing; pause();
  try { const [lo,hi] = loopBounds(); position = clamp(position,lo,Math.max(lo,hi-.001)); if (resume) play($('loopCount').checked).catch(fail); }
  catch (e) { $('loop').checked = false; fail(e); }
};
$('partSelect').onchange = async () => {
  const selected = archive, track = Number($('partSelect').value);
  stopFollowUp();
  $('followUp').disabled = $('partSelect').disabled = true;
  try {
    Ink.finish();
    await selected.selectPart(track);
    if (archive !== selected) return;
    clearScorePage();
    $('part').textContent = `GP 파트 · ${selected.activePart.name}`;
    await showPage(selected.timing.cues[clamp(cueAt(nowPosition()), 0, selected.timing.cues.length - 1)].page);
    setStatus('파트를 바꿨습니다. 반주 재생 위치는 그대로 유지됩니다.');
  } catch (error) { $('partSelect').value = selected.activePart.track; fail(error); }
  finally { $('partSelect').disabled = loading || !ready; ensemble?.update(); }
};
$('zoom').onchange = resizePaper;
// Use the document's layout origin: scrolling must not resize its own scroll range.
function fitScoreViewport() {
  const view = $('viewport'), expanded = document.body.classList.contains('score-expanded');
  // 접힌 화면은 악보 한 화면 높이를 확보해야 위쪽 옵션을 끝까지 밀어 올릴 수 있다.
  const sidebarOpen = !document.body.classList.contains('options-hidden');
  if (expanded || (sidebarOpen && window.innerWidth >= 701)) {
    const height = window.visualViewport?.height || window.innerHeight;
    const top = expanded ? view.getBoundingClientRect().top :
      document.querySelector('main').getBoundingClientRect().top + window.scrollY +
      view.getBoundingClientRect().top - $('scoreArea').getBoundingClientRect().top;
    const available = Math.max(expanded ? 1 : 160, Math.floor(height - top - (expanded ? 0 : 12)));
    if (view.style.height !== available + 'px') view.style.height = available + 'px';
  } else view.style.removeProperty('height');
  const controls = $('focusControls');
  // 버튼 자리를 제외한 원래 높이로 판단해 스크롤할 때 문서 길이가 바뀌지 않게 한다.
  const reserved = controls.classList.contains('float-space') ? 80 : 0;
  const sheetTop = view.getBoundingClientRect().top + scrollY - reserved;
  controls.classList.toggle('float-space', !expanded && !sidebarOpen &&
    !document.body.matches('[data-session=member]') && sheetTop > innerHeight - 68);
  placeTransport();
}
let layoutFrame = 0;
function scheduleScoreFit() {
  if (!layoutFrame) layoutFrame = requestAnimationFrame(() => { layoutFrame = 0; fitScoreViewport(); });
}
const layoutObserver = new ResizeObserver(scheduleScoreFit);
for (const element of document.querySelectorAll('body > :not(script), #scoreArea > :not(#viewport)')) {
  if (element.tagName !== 'MAIN' && element.id !== 'scrollControls') layoutObserver.observe(element);
}
new MutationObserver(scheduleScoreFit).observe(document.body, {attributes: true, attributeFilter: ['class', 'data-session']});
window.addEventListener('resize', scheduleScoreFit);
window.visualViewport?.addEventListener('resize', scheduleScoreFit);
// Keep two touch-friendly sliders independent of native overlay scrollbars.
function syncScrollControls() {
  const view = $('viewport'), page = document.scrollingElement;
  for (const [id, position, maximum] of [
    ['pageScroll', window.scrollY, page.scrollHeight - page.clientHeight],
    ['scoreScroll', view.scrollTop, view.scrollHeight - view.clientHeight]
  ]) {
    const slider = $(id), limit = id === 'scoreScroll' && !archive ? 0 : Math.max(0, maximum);
    slider.max = String(limit); slider.value = String(clamp(position, 0, limit));
    slider.disabled = limit <= 0;
    slider.setAttribute('aria-valuetext', Math.round(limit ? position / limit * 100 : 0) + '%');
  }
}
let scrollControlsFrame = 0;
function scheduleScrollControls() {
  if (!scrollControlsFrame) scrollControlsFrame = requestAnimationFrame(() => {
    scrollControlsFrame = 0; syncScrollControls();
  });
}
$('pageScroll').oninput = event => {
  window.scrollTo({top: Number(event.target.value), behavior: 'instant'});
};
$('scoreScroll').oninput = event => {
  $('follow').checked = false; resetFollow();
  $('viewport').scrollTop = Number(event.target.value);
};
for (const id of ['pageScroll', 'scoreScroll']) $(id).onkeydown = event => {
  const slider = event.currentTarget, value = Number(slider.value), maximum = Number(slider.max);
  const step = Number(slider.step) || 1, pageStep = Math.max(step, Math.round(maximum / 10));
  const target = {Home: 0, End: maximum, ArrowUp: value - step, ArrowLeft: value - step,
    ArrowDown: value + step, ArrowRight: value + step, PageUp: value - pageStep,
    PageDown: value + pageStep}[event.key];
  if (target === undefined) return;
  // WebKit reverses native keyboard directions on a vertical range. Keep down = down.
  event.preventDefault();
  slider.value = String(clamp(target, 0, maximum));
  slider.dispatchEvent(new Event('input', {bubbles: true}));
  slider.dispatchEvent(new Event('change', {bubbles: true}));
};
window.addEventListener('scroll', scheduleScrollControls, {passive: true});
$('viewport').addEventListener('scroll', scheduleScrollControls, {passive: true});
const scrollControlsObserver = new ResizeObserver(scheduleScrollControls);
for (const element of [document.documentElement, document.body, $('viewport'), $('paper')])
  scrollControlsObserver.observe(element);
let scoreExpanded = false, inertBefore = [];
const appHeader = document.querySelector('.app-header'), headerHome = document.createComment('app-header');
appHeader.before(headerHome);
function expandScore(expanded) {
  if (expanded === scoreExpanded) return;
  scoreExpanded = expanded;
  document.body.classList.toggle('score-expanded', expanded);
  $('scoreExpand').querySelector('span').textContent = $('scoreExpand').title = expanded ? '악보 화면 복원' : '악보 화면 채우기';
  $('scoreExpand').setAttribute('aria-pressed', String(expanded));
  if (expanded) {
    // Move the same header, so its metronome keeps its position, state and clock.
    $('scoreArea').prepend(appHeader);
    const outside = [...document.body.children].filter(element => !['MAIN', 'SCRIPT'].includes(element.tagName));
    outside.push($('optionsSidebar'));
    inertBefore = outside.map(element => [element, element.inert]);
    outside.forEach(element => { element.inert = true; });
  } else {
    headerHome.after(appHeader);
    inertBefore.forEach(([element, inert]) => { element.inert = inert; });
    inertBefore = [];
  }
  updateOptionsToggle(!expanded && !$('optionsSidebar').hidden);
  moveTransport();
  fitScoreViewport();
  $('scoreExpand').focus({preventScroll: true});
}
$('scoreExpand').onclick = () => expandScore(!scoreExpanded);
document.addEventListener('keydown', event => {
  if (event.key === 'Escape' && scoreExpanded && !$('headerGuide').open &&
      !appHeader.querySelector('details[open]')) {
    event.preventDefault(); expandScore(false);
  }
});
scheduleScoreFit();
let resizeFrame = 0;
new ResizeObserver(() => {
  if (!resizeFrame) resizeFrame = requestAnimationFrame(() => { resizeFrame = 0; resizePaper(); });
}).observe($('viewport'));
$('follow').onchange = () => { resetFollow(); if ($('follow').checked) showPosition(); };
$('viewport').addEventListener('scroll', refreshVisiblePages, {passive: true});
for (const [id, direction] of [['prevPage',-1],['nextPage',1]]) $(id).onclick = () => { $('follow').checked = false; showPage(shownPage + direction).catch(fail); };
for (const type of ['wheel','touchstart','pointerdown']) $('viewport').addEventListener(type, event => {
  if (!event.defaultPrevented) { $('follow').checked = false; resetFollow(); }
}, {passive:true});
$('viewport').addEventListener('keydown', event => {
  if (['ArrowUp','ArrowDown','ArrowLeft','ArrowRight','PageUp','PageDown','Home','End',' '].includes(event.key)) {
    $('follow').checked = false; resetFollow();
  }
});
try { $('highlightEnabled').checked = localStorage.getItem('magic-measure-highlight') !== 'false'; } catch (_) {}
$('highlightEnabled').onchange = () => {
  try { localStorage.setItem('magic-measure-highlight', String($('highlightEnabled').checked)); } catch (_) {}
  showHighlight(archive?.timing.cues[cueAt(nowPosition())]);
};
// 버튼 자체를 옮겨야 합주 리더 권한과 준비 상태가 그대로 이어진다.
const transport = $('floatingTransport');
const transportHomes = ['back', 'play', 'forward'].map(id => {
  const button = $(id), home = document.createComment(id);
  button.before(home);
  return {button, home};
});
function moveTransport() {
  const floating = scoreExpanded || $('optionsSidebar').hidden;
  if (floating === !transport.hidden) return;
  transport.hidden = !floating;
  for (const {button, home} of transportHomes) {
    if (floating) transport.append(button);
    else home.after(button);
  }
}
function nameMeasureButtons() {
  const count = Math.round(number('step', 1, 10000, 1));
  for (const [id, action] of [['back', '되감기'], ['forward', '넘기기']]) {
    const name = count + '마디 ' + action;
    $(id).title = name;
    $(id).setAttribute('aria-label', name);
  }
}
$('step').addEventListener('input', nameMeasureButtons);
nameMeasureButtons();
setPlayLabel();

const floatKey = 'magic-floating-transport-v1';
const corner = $('floatCorner'), transparency = $('floatTransparency');
try {
  const saved = JSON.parse(localStorage.getItem(floatKey));
  if ([...corner.options].some(item => item.value === saved?.corner)) corner.value = saved.corner;
  if (Number.isInteger(saved?.transparency) && saved.transparency >= 0 && saved.transparency <= 80)
    transparency.value = saved.transparency;
} catch (_) {}
function placeTransport() {
  if (transport.hidden) return;
  // 화면과 악보가 겹치는 부분에 두면 위쪽 도구와 오른쪽 스크롤을 가리지 않는다.
  const view = $('viewport'), rect = view.getBoundingClientRect();
  const w = transport.offsetWidth, h = transport.offsetHeight;
  const area = $('scoreArea'), origin = area.getBoundingClientRect();
  const top = Math.max(0, rect.top), bottom = Math.min(innerHeight, rect.top + view.clientHeight);
  const gap = 12;
  const x = corner.value.endsWith('left') ? rect.left + gap : rect.left + view.clientWidth - w - gap;
  // 좁은 화면에서 악보가 아직 아래에 있어도 바로 일시정지할 수 있어야 한다.
  const upper = corner.value.startsWith('top');
  const slot = $('focusControls').getBoundingClientRect();
  const aboveScore = $('focusControls').classList.contains('float-space');
  const y = aboveScore && slot.top >= 0 && slot.top + h + gap <= innerHeight ?
    slot.top + gap : upper ? Math.min(top + gap, innerHeight - h - gap) : bottom - h - gap;
  transport.style.left = x - origin.left - area.clientLeft + 'px';
  transport.style.top = Math.max(gap, y - origin.top - area.clientTop) + 'px';
}
function setFloatingStyle(persist = true) {
  const percent = Number(transparency.value);
  $('floatValue').value = percent + '%';
  transparency.setAttribute('aria-valuetext', percent + '%');
  transport.style.opacity = (100 - percent) / 100;
  placeTransport();
  if (persist) {
    try {
      localStorage.setItem(floatKey, JSON.stringify({corner: corner.value, transparency: percent}));
    } catch (_) {}
  }
}
corner.onchange = transparency.oninput = () => setFloatingStyle();
setFloatingStyle(false);
window.addEventListener('scroll', placeTransport, {passive: true});
new ResizeObserver(placeTransport).observe($('viewport'));

const optionHomes = ['audioChoice', 'transportControls', 'status'].map(id => {
  const element = $(id), home = document.createComment(id);
  element.before(home); return {element, home};
});
function setOptionsVisible(visible, {persist = true} = {}) {
  const sidebar = $('optionsSidebar'), active = document.activeElement;
  const movedFocus = optionHomes.some(({element}) => element.contains(active));
  const hiddenFocus = !visible && sidebar.contains(active);
  document.body.classList.toggle('options-hidden', !visible);
  sidebar.hidden = !visible; $('focusControls').hidden = visible;
  for (const {element, home} of optionHomes) {
    if (visible) home.after(element); else $('focusControls').append(element);
  }
  moveTransport();
  updateOptionsToggle(visible && !scoreExpanded);
  if (persist) {
    try { localStorage.setItem('magic-options-visible', String(visible)); } catch (_) {}
  }
  if (movedFocus && active.getClientRects().length) active.focus({preventScroll: true});
  else if (movedFocus || hiddenFocus) $('optionsToggle').focus({preventScroll: true});
  // Fit before recentering, so observers cannot introduce a second layout jump.
  fitScoreViewport();
  resizePaper();
  syncScrollControls();
}
function updateOptionsToggle(visible) {
  const action = visible ? '옵션 숨기기' : '옵션 펼치기';
  $('optionsToggle').setAttribute('aria-label', action);
  $('optionsToggle').title = action;
  $('optionsToggle').setAttribute('aria-expanded', String(visible));
  $('sessionRoom').setAttribute('aria-expanded', String(visible && !$('ensemblePanel').hidden));
}
$('optionsToggle').onclick = () => {
  const open = scoreExpanded || $('optionsSidebar').hidden;
  if (scoreExpanded) expandScore(false);
  setOptionsVisible(open);
};
const optionBar = document.querySelector('.option-tabs');
const optionTabs = Array.from(optionBar.querySelectorAll('[role=tab]'));
function selectOption(tab, reveal = false) {
  if (tab.hidden) return;
  for (const button of optionTabs) {
    const selected = button === tab;
    button.setAttribute('aria-selected', String(selected));
    button.tabIndex = selected ? 0 : -1;
    $(button.getAttribute('aria-controls')).hidden = !selected;
  }
  updateOptionsToggle(!scoreExpanded && !$('optionsSidebar').hidden);
  if (reveal) {
    // 긴 메뉴 끝에서도 새 메뉴의 첫 줄이 고정 탭 밑으로 가려지지 않게 한다.
    const panel = $(tab.getAttribute('aria-controls'));
    const top = panel.getBoundingClientRect().top;
    const inset = parseFloat(getComputedStyle(optionBar).top) || 0;
    const gap = parseFloat(getComputedStyle($('optionsSidebar')).rowGap);
    const start = top - optionBar.offsetHeight - gap;
    if (start < inset || top > innerHeight - 160) window.scrollBy(0, start - inset);
  }
}
for (const tab of optionTabs) {
  tab.onclick = () => selectOption(tab, true);
  tab.onkeydown = event => {
    const tabs = optionTabs.filter(button => !button.hidden);
    const index = tabs.indexOf(tab);
    const next = {ArrowLeft: (index + tabs.length - 1) % tabs.length,
      ArrowRight: (index + 1) % tabs.length, Home: 0, End: tabs.length - 1}[event.key];
    if (next === undefined) return;
    event.preventDefault();
    selectOption(tabs[next], true);
    tabs[next].focus({preventScroll: true});
  };
}
$('chooseFile').onclick = () => {
  selectOption($('tabFile'), true);
  $('tabFile').focus();
};
document.querySelector('.practice-links a[href="#playerControls"]').onclick = event => {
  event.preventDefault();
  setOptionsVisible(true);
  selectOption($('tabPractice'));
  $('optionsSidebar').scrollIntoView({block: 'start'});
};
let optionsVisible = true;
try { optionsVisible = localStorage.getItem('magic-options-visible') !== 'false'; } catch (_) {}
if (location.hash === '#ensemble' || new URLSearchParams(location.hash.slice(1)).has('join')) {
  optionsVisible = true;
  selectOption($('tabSession'));
}
setOptionsVisible(optionsVisible, {persist: false});
const themeDefaults = {
  light: {foreground:'#192438',background:'#f3f5f9'},
  dark: {foreground:'#eff4fa',background:'#12161e'}
};
const themeColors = {light:{},dark:{}};
document.documentElement.classList.toggle('text-colors', $('themeForeground').type === 'text');
try {
  const saved = JSON.parse(localStorage.getItem('magic-theme-colors'));
  for (const mode of ['light','dark']) for (const role of ['foreground','background']) {
    const value = saved?.[mode]?.[role];
    if (typeof value === 'string' && /^#[0-9a-f]{6}$/i.test(value)) themeColors[mode][role] = value;
  }
} catch (_) {}
function themeBlend(bg,fg,amount) {
  return '#' + [1,3,5].map(i => Math.round(parseInt(bg.slice(i,i+2),16)*(1-amount)
    + parseInt(fg.slice(i,i+2),16)*amount).toString(16).padStart(2,'0')).join('');
}
function applyThemeColors() {
  const root = document.documentElement, mode = root.dataset.theme;
  const colors = {...themeDefaults[mode],...themeColors[mode]};
  const bg = colors.background, fg = colors.foreground;
  const tokens = {bg,ink:fg,card:themeBlend(bg,fg,.04),muted:themeBlend(bg,fg,.75),
    line:themeBlend(bg,fg,.2),button:themeBlend(bg,fg,.08),soft:themeBlend(bg,fg,.12),accent:fg};
  const custom = Object.keys(themeColors[mode]).length > 0;
  for (const [key,value] of Object.entries(tokens)) {
    if (custom) root.style.setProperty('--'+key,value);
    else root.style.removeProperty('--'+key);
  }
  root.toggleAttribute('data-custom', custom);
  $('themeMode').value = themePreference;
  setText($('themeMode').options[0], systemTheme?.matches ? '시스템 설정 · 다크' : '시스템 설정 · 라이트');
  $('themeForeground').value = fg;
  $('themeBackground').value = bg;
  $('themeForegroundValue').textContent = fg.toUpperCase();
  $('themeBackgroundValue').textContent = bg.toUpperCase();
  $('themePreview').style.cssText = `background:${bg};color:${fg}`;
  document.querySelector('meta[name="theme-color"]').content = bg;
  const next = mode === 'dark' ? '라이트 모드로' : '다크 모드로';
  setText($('theme').querySelector('span'), next);
  $('theme').title = next;
  $('theme').setAttribute('aria-label', next);
}
function refreshTheme() {
  resolveTheme();
  applyThemeColors();
}
function chooseTheme(preference) {
  themePreference = preference;
  refreshTheme();
  $('themeColorStatus').textContent = '';
  try { localStorage.setItem('magic-theme', preference); }
  catch (_) { $('themeColorStatus').textContent = '모드를 저장할 수 없어 현재 화면에만 적용했습니다.'; }
}
refreshTheme();
if (systemTheme?.addEventListener) systemTheme.addEventListener('change', refreshTheme);
else systemTheme?.addListener?.(refreshTheme);
$('theme').onclick = () => chooseTheme(document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark');
$('themeMode').onchange = event => chooseTheme(event.target.value);
function saveThemeColors() {
  applyThemeColors();
  try {
    localStorage.setItem('magic-theme-colors',JSON.stringify(themeColors));
    $('themeColorStatus').textContent = '이 브라우저에 저장했습니다.';
  } catch (_) {
    $('themeColorStatus').textContent = '현재 화면에 적용했습니다. 브라우저 설정으로 저장할 수 없어 다시 열면 초기화됩니다.';
  }
}
for (const [id,role] of [['themeForeground','foreground'],['themeBackground','background']]) {
  $(id).oninput = event => {
    if (!/^#[0-9a-f]{6}$/i.test(event.target.value)) return;
    themeColors[document.documentElement.dataset.theme][role] = event.target.value;
    saveThemeColors();
  };
}
$('themeReset').onclick = () => {
  themeColors[document.documentElement.dataset.theme] = {};
  saveThemeColors();
};
// Keep settings over the workspace; opening a menu must not move the score.
const headerPanels = [...document.querySelectorAll('.app-header details')];
function closeHeaderPanel(panel, restoreFocus = false) {
  panel.open = false;
  if (restoreFocus) panel.querySelector('summary').focus({preventScroll: true});
}
for (const panel of headerPanels) {
  panel.addEventListener('toggle', () => {
    if (panel.open) for (const other of headerPanels) {
      if (other !== panel) closeHeaderPanel(other);
    }
  });
  panel.querySelector('.panel-close').onclick = () => closeHeaderPanel(panel, true);
}
document.addEventListener('pointerdown', event => {
  for (const panel of headerPanels) {
    if (panel.open && !panel.contains(event.target)) closeHeaderPanel(panel);
  }
});
document.addEventListener('keydown', event => {
  if (event.key !== 'Escape') return;
  const panel = headerPanels.find(item => item.open);
  if (panel) { event.preventDefault(); closeHeaderPanel(panel, true); }
});
document.addEventListener('focusin', event => {
  for (const panel of headerPanels) {
    if (panel.open && !panel.contains(event.target)) closeHeaderPanel(panel);
  }
});
const guideKey = 'magic-header-guide-v2';
let guideOrigin = null;
function positionHeaderGuide() {
  if (!$('headerGuide').open) return;
  const target = $('optionsToggle').getBoundingClientRect(), spot = $('guideSpotlight');
  const card = $('headerGuide').querySelector('.guide-card');
  spot.style.cssText = `left:${target.left - 5}px;top:${target.top - 5}px;width:${target.width + 10}px;height:${target.height + 10}px`;
  const left = clamp(target.left, 12, Math.max(12, innerWidth - card.offsetWidth - 12));
  const top = Math.max(12, Math.min(target.bottom + 18, innerHeight - card.offsetHeight - 12));
  card.style.left = left + 'px'; card.style.top = top + 'px';
}
function showHeaderGuide(focus = document.activeElement) {
  if ($('headerGuide').open) return;
  guideOrigin = {focus, x: scrollX, y: scrollY};
  for (const panel of headerPanels) closeHeaderPanel(panel);
  if (!scoreExpanded) window.scrollTo({top: 0, behavior: 'instant'});
  $('guideSpotlight').replaceChildren($('optionsToggle').querySelector('svg').cloneNode(true));
  $('headerGuide').showModal();
  positionHeaderGuide();
}
function dismissHeaderGuide() {
  $('headerGuide').close();
  try { localStorage.setItem(guideKey, 'seen'); } catch (_) {}
  const origin = guideOrigin; guideOrigin = null;
  if (origin) {
    const focus = origin.focus?.tagName === 'BODY' ? $('optionsToggle') : origin.focus;
    focus?.focus({preventScroll: true});
    if (!scoreExpanded) window.scrollTo({left: origin.x, top: origin.y, behavior: 'instant'});
  }
}
$('guideDone').onclick = dismissHeaderGuide;
$('guideReplay').onclick = () => showHeaderGuide($('guideReplay'));
$('headerGuide').addEventListener('cancel', event => {
  event.preventDefault(); dismissHeaderGuide();
});
window.addEventListener('resize', positionHeaderGuide);
window.visualViewport?.addEventListener('resize', positionHeaderGuide);
requestAnimationFrame(() => {
  let seen = false;
  try { seen = localStorage.getItem(guideKey) === 'seen'; } catch (_) {}
  if (!seen) showHeaderGuide();
});
function suspendAudio() {
  stopFollowUp();
  audioGeneration++; ensemble?.unready(); pause(); metro = false; updateMetro();
  if (ctx && ctx.state !== 'closed') ctx.suspend().catch(() => {});
}
document.addEventListener('visibilitychange', () => {
  if (document.hidden) {
    suspendAudio();
    if (ready) setStatus('화면을 벗어나 일시정지했습니다. 재생을 눌러 이어서 연습하세요.');
  }
});
window.addEventListener('pagehide', () => { ensemble?.leave(); suspendAudio(); });
updateMetro(); timer = setInterval(() => { try { tick(); } catch (error) { fail(error); } },25); requestAnimationFrame(frame);
(() => {
  const version = document.querySelector('meta[name="magic-version"]').content;
  const build = document.querySelector('meta[name="magic-build"]').content;
  const status = message => { $('updateStatus').textContent = message; };
  if (!('serviceWorker' in navigator) || !window.isSecureContext || location.protocol === 'file:') {
    $('offline').textContent = '단일 파일 재생기 · iPad·Android에서는 웹주소로 열고 홈 화면에 추가하세요.';
    status('이 환경에서는 자동 업데이트를 확인할 수 없습니다. 웹주소에서 열어 주세요.');
    $('checkUpdate').disabled = true;
    return;
  }
  const service = navigator.serviceWorker, watched = new WeakSet();
  let registration = null, registrationTask = null, checkTask = null, lastCheck = 0;
  let available = null, installFailed = false;
  const prepared = () => { $('offline').textContent = '오프라인 준비 완료 · 홈 화면에 추가해 두세요.'; };
  const availableMessage = () => `v${available.version} 업데이트 준비 완료 · 위 안내에서 적용해 주세요.`;
  const storedStatus = info => available ? availableMessage() : info.build === build ?
    `최신 버전입니다 · v${version}` : '현재 화면보다 이전 버전이 저장되어 있습니다. 온라인에서 다시 확인해 주세요.';
  function olderVersion(other) {
    const stored = other.split('.').map(Number), current = version.split('.').map(Number);
    for (let index = 0; index < 3; index++) {
      if (stored[index] !== current[index]) return stored[index] < current[index];
    }
    return false;
  }

  function workerVersion(worker) {
    return new Promise((resolve, reject) => {
      const channel = new MessageChannel();
      const finish = (error, value) => {
        clearTimeout(timeout); channel.port1.close(); channel.port2.close();
        if (error) reject(error); else resolve(value);
      };
      const timeout = setTimeout(() => finish(new Error('저장된 버전을 확인하지 못했습니다. 다시 확인해 주세요.')), 3000);
      channel.port1.onmessage = event => {
        const info = event.data;
        if (!info || !/^\d+\.\d+\.\d+$/.test(info.version) || !/^[a-f0-9]{64}$/.test(info.build)) {
          finish(new Error('저장된 버전 정보가 올바르지 않습니다. 다시 확인해 주세요.'));
        } else finish(null, info);
      };
      try { worker.postMessage({type: 'MAGIC_PLAYER_VERSION'}, [channel.port2]); }
      catch (error) { finish(error); }
    });
  }

  async function inspectController() {
    for (let attempt = 0; attempt < 3; attempt++) {
      const worker = service.controller;
      if (!worker) return null;
      let info;
      try { info = await workerVersion(worker); }
      catch (error) { if (worker !== service.controller) continue; throw error; }
      // A late reply from a replaced worker must not overwrite the new version.
      if (worker !== service.controller) continue;
      const older = olderVersion(info.version);
      available = older || info.build === build ? null : {...info, worker};
      $('appUpdate').hidden = !available;
      if (available) $('updateTitle').textContent = `v${info.version} 업데이트가 준비되었습니다.`;
      if (older) $('offline').textContent = `오프라인에는 v${info.version}이 저장되어 있습니다. 온라인에서 다시 확인해 주세요.`;
      else prepared();
      return info;
    }
    throw new Error('업데이트가 전환 중입니다. 잠시 뒤 다시 확인해 주세요.');
  }

  function watchInstall(worker) {
    if (!worker || watched.has(worker)) return;
    watched.add(worker); installFailed = false;
    const changed = () => {
      if (worker.state === 'redundant') {
        installFailed = true;
        status('새 버전을 받지 못했습니다. 현재 화면은 계속 쓸 수 있습니다. 인터넷 연결을 확인하고 다시 시도해 주세요.');
      } else if (worker.state === 'activated') {
        inspectController().then(info => {
          if (info) status(storedStatus(info));
        }).catch(error => status(error.message));
      } else {
        status('새 버전을 받아 확인하고 있습니다. 연습은 계속할 수 있습니다.');
      }
      if (['activated', 'redundant'].includes(worker.state)) worker.removeEventListener('statechange', changed);
    };
    worker.addEventListener('statechange', changed); changed();
  }

  function register() {
    if (registration) return Promise.resolve(registration);
    if (!registrationTask) registrationTask = deadline(
      service.register('./sw.js', {updateViaCache: 'none'}), 12000,
      '업데이트 확인이 지연되고 있습니다. 다시 확인해 주세요.'
    ).then(reg => {
      registration = reg;
      reg.addEventListener('updatefound', () => watchInstall(reg.installing));
      watchInstall(reg.installing || reg.waiting);
      return reg;
    }).catch(error => { registrationTask = null; throw error; });
    return registrationTask;
  }

  function installed(worker) {
    return new Promise((resolve, reject) => {
      const finish = error => {
        clearTimeout(timeout); worker.removeEventListener('statechange', changed);
        if (error) reject(error); else resolve();
      };
      const changed = () => {
        if (worker.state === 'activated') finish();
        else if (worker.state === 'redundant') finish(new Error('새 버전을 받지 못했습니다. 다시 확인해 주세요.'));
      };
      const timeout = setTimeout(() => finish(new Error('업데이트 다운로드가 지연되고 있습니다. 잠시 뒤 다시 확인해 주세요.')), 20000);
      worker.addEventListener('statechange', changed); changed();
    });
  }

  function check(force = false) {
    if (checkTask) return checkTask;
    if (!force && (document.hidden || Date.now() - lastCheck < 60000)) return;
    lastCheck = Date.now(); installFailed = false; $('checkUpdate').disabled = true;
    status('새 버전을 확인하고 있습니다…');
    checkTask = (async () => {
      // A previously downloaded update remains available even without a network.
      await inspectController().catch(() => null);
      const reg = await register();
      await deadline(reg.update(), 12000, '업데이트 확인이 지연되고 있습니다. 다시 확인해 주세요.');
      const worker = reg.installing || reg.waiting;
      if (worker) await installed(worker);
      if (installFailed) throw new Error('새 버전을 받지 못했습니다.');
      const info = await inspectController();
      if (!info) throw new Error('오프라인 저장을 아직 준비하지 못했습니다.');
      status(storedStatus(info));
    })().catch(() => {
      status(available ? `${availableMessage()} 최신 공개 버전은 연결 후 다시 확인해 주세요.` :
        '업데이트를 확인하지 못했습니다. 현재 화면은 계속 쓸 수 있습니다. 인터넷 연결을 확인한 뒤 다시 눌러 주세요.');
      if (!service.controller) $('offline').textContent = '오프라인 저장을 준비하지 못했습니다. 인터넷 연결을 확인하고 다시 열어 주세요.';
    }).finally(() => { checkTask = null; $('checkUpdate').disabled = false; });
    return checkTask;
  }

  function applyBlocked() {
    if (Ink.dirty || Ink.drawing || Ink.saving) return '필기를 .magic으로 저장한 뒤 업데이트를 적용해 주세요.';
    if (ensemble?.role || ensemble?.busy) return 'Session을 종료한 뒤 업데이트를 적용해 주세요.';
    if (loading || audioPending || audioTask || ensemble?.preparing || ensemble?.uploading || ensemble?.downloadTask)
      return '파일과 소리 준비가 끝난 뒤 업데이트를 적용해 주세요.';
    if (playing || metro) return '재생을 멈추고 메트로놈을 끈 뒤 업데이트를 적용해 주세요.';
    if (microphone?.detector?.held) return '자동 재개 대기를 취소한 뒤 업데이트를 적용해 주세요.';
    return '';
  }

  $('applyUpdate').onclick = async () => {
    const blocked = applyBlocked();
    if (blocked) { $('updateActionStatus').textContent = blocked; return; }
    $('applyUpdate').disabled = true;
    try {
      await inspectController();
      if (!available || available.worker !== service.controller) throw new Error('적용할 버전을 다시 확인해 주세요.');
      // Playback or Session may have started while the worker replied.
      const blockedNow = applyBlocked();
      if (blockedNow) throw new Error(blockedNow);
      location.reload();
    } catch (error) { $('updateActionStatus').textContent = error.message; }
    finally { $('applyUpdate').disabled = false; }
  };
  $('checkUpdate').onclick = () => check(true);
  service.addEventListener('controllerchange', () => {
    inspectController().then(info => {
      if (info && available) status(availableMessage());
    }).catch(error => status(error.message));
  });
  document.addEventListener('visibilitychange', () => { if (!document.hidden) check(); });
  window.addEventListener('online', () => check(true));
  check(true);
})();
// Stable inspection surface for automated tests; no file contents or uploads.
window.MagicPlayer = {openFile, selectAudioVariant, archive: () => archive, state: () => ({ready,loading,playing,position:nowPosition(),duration,page:shownPage,cue:currentCue,metro,latency,audioVariant:archive?.activeAudioVariant.id}), pause, play, seek, context: () => ctx};

Ink.init();
