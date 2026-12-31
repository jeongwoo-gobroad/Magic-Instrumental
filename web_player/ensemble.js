/* SPDX-License-Identifier: GPL-3.0-only */
'use strict';
const sitesOrigin = 'https://magic-instrumental-session.xoild.chatgpt.site';
const retiredHost = 'music-helper.duckdns.org';
function retiredRelay(value) {
  try { return new URL(value).hostname.toLowerCase().replace(/\.+$/, '') === retiredHost; }
  catch (_) { return false; }
}

async function sessionRequest(message, part, keepalive = false) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), part || message.type === 'read' ? 90000 : 12000);
  const data = JSON.stringify(message);
  try {
    const response = await fetch(sitesOrigin + '/api/session', {
      method: 'POST', cache: 'no-store', credentials: 'omit', redirect: 'error',
      referrerPolicy: 'no-referrer', signal: controller.signal, keepalive,
      headers: part ? {'Content-Type':'application/octet-stream', 'X-Magic-Session':data}
        : {'Content-Type':'text/plain;charset=UTF-8'},
      body: part || data
    });
    if (!response.ok) {
      const problem = await response.json().catch(() => ({}));
      throw new Error(problem.error || '합주 서버에 연결하지 못했습니다. 다시 시도하세요.');
    }
    return message.type === 'read' ? await response.blob() : await response.json();
  } finally { clearTimeout(timer); }
}

// 방을 여는 첫 요청은 측정에서 뺀다. 서버의 저장소 대기 시간은 시계 오차가 아니다.
function linkQuality(samples) {
  const rtts = samples.map(s => s.rtt).sort((a,b) => a-b);
  const rtt = rtts[Math.ceil(rtts.length * .90) - 1];
  return {rtt, jitter: rtt - rtts[Math.floor((rtts.length-1)/2)]};
}

class SitesSession {
  constructor(owner) {
    this.owner = owner;
    this.identity = {code:owner.code, token:owner.auth};
    this.queue = [];
    this.closed = this.running = false;
    this.reported = 0;
    this.last = performance.now();
    this.sending = false;
    this.proposal = null;
    this.file = null;
  }
  close() {
    this.closed = true;
    clearTimeout(this.timer);
    clearInterval(this.watch);
    sessionRequest({...this.identity, type:'leave'}, null, true).catch(() => {});
  }
  start() {
    this.watch = setInterval(() => {
      if (performance.now() - this.last > 7000) this.fail('중계 응답이 늦어 합주를 중단했습니다. 다시 참가하세요.');
    }, 500);
    this.poll();
  }
  fail(reason) {
    if (this.closed) return;
    this.owner.leave(); this.owner.status(reason);
  }
  send(data) {
    if (this.closed) return;
    if (data.type === 'command') {
      if (this.sending || this.proposal) return;
      this.sending = true;
      this.owner.status('전원에게 재생 예약을 요청하고 있습니다.');
    }
    if (data.type === 'ready' && !data.ready) {
      this.queue = this.queue.filter(m => !['ready','ack','command'].includes(m.type));
      this.proposal = null; this.sending = false; this.reported = 0;
    }
    this.queue.push(data);
    this.poll();
  }
  confirmReadiness() {
    const e = this.owner;
    if (!e.wantsReady || loading || !ready) return;
    const recent = e.recentSamples();
    if (recent.length < 4) return;
    const quality = linkQuality(recent);
    if (quality.rtt > 1300 || quality.rtt + 2*quality.jitter > 2000) {
      e.clearReady();
      e.status('연결 지연이 커서 시간을 다시 맞추고 있습니다.');
      return;
    }
    if (performance.now()-this.reported < 4000 && (e.prepared || this.queue.some(m => m.type === 'ready'))) return;
    this.reported = performance.now();
    this.send({type:'ready', ready:true, media:e.media(), ...quality});
  }
  handle(data) {
    const e = this.owner, state = data.state;
    e.prepared = state.ready && e.wantsReady;
    this.file = state.shared || null;
    e.receive({type:'presence', peers:state.peers, shared:!!this.file});
    const event = state.command;
    if (!event && state.seq > e.seq) {
      this.proposal = null;
      e.receive({type:'halt', seq:state.seq, reason:state.reason});
    }
    if (event && event.seq > e.seq) {
      if (!e.prepared || !ready || ctx?.state !== 'running' || document.hidden) {
        e.unready(); return;
      }
      if (event.committed) {
        this.proposal = null;
        e.accept(event);
      } else if (this.proposal !== event.seq) {
        // 승인하기 전에 음정과 예약 여유까지 검사한다. 확정 전에는 소리를 예약하지 않는다.
        e.validateCommand(event);
        this.proposal = event.seq;
        e.status('참가자 전원의 예약 확인을 기다리고 있습니다.');
        this.send({type:'ack', seq:event.seq});
      }
    }
    e.update();
  }
  async poll() {
    if (this.closed || this.running) return;
    this.running = true;
    clearTimeout(this.timer);
    const e = this.owner, msg = this.queue.shift() || {type:'sync'};
    const samples = e.samples;
    const start = performance.now();
    try {
      const result = await sessionRequest({...this.identity, ...msg});
      if (this.closed) return;
      const end = performance.now(), rtt = end - start;
      this.last = end;
      const net = Math.max(0, rtt - (result.time-result.received));
      const sample = {sent:start, rtt, net, offset:((result.received-start)+(result.time-end))/2};
      // 화면 복귀 전에 보낸 요청은 새 시계에 섞지 않는다.
      if (samples === e.samples) {
        samples.push(sample);
        if (!this.anchor || start - this.anchor.sent > 60000 || net < this.anchor.net) this.anchor = sample;
        if (samples.length > 12) samples.shift();
      }
      this.handle(result);
      this.confirmReadiness();
    } catch (err) {
      if (this.closed) return;
      if (msg.type === 'command') { e.status(err.message); }
      else { this.fail('합주 연결을 종료했습니다. ' + err.message); return; }
    } finally {
      if (msg.type === 'command') this.sending = false;
      this.running = false;
      if (!this.closed) {
        const wait = this.queue.length ? 0 : e.recentSamples().length < 4 ? 90 :
          this.proposal ? 110 : e.allReady() ? 320 : 850;
        this.timer = setTimeout(() => this.poll(), wait);
        e.update();
      }
    }
  }
  async upload(file) {
    const {transfer, chunk} = await sessionRequest({...this.identity,type:'begin',bytes:file.size});
    try {
      for (let offset=0; offset<file.size; offset+=chunk) {
        if (this.closed) throw new Error('공유를 중단했습니다.');
        await sessionRequest({...this.identity,type:'part',transfer,index:offset/chunk},file.slice(offset,offset+chunk));
      }
    } catch (err) {
      await sessionRequest({...this.identity,type:'abort',transfer}).catch(()=>{});
      throw err;
    }
  }
  async download() {
    const file = this.file;
    requireMagic(file && file.bytes>=22 && file.bytes<=MAGIC_LIMIT, '공유 파일 크기를 확인하세요.');
    const parts = [];
    for (let n=0; n<file.bytes; n+=4194304) {
      requireMagic(!this.closed && file.id===this.file?.id,'공유 파일이 변경되었거나 방이 닫혔습니다.');
      const part = await sessionRequest({...this.identity,type:'read',transfer:file.id,index:parts.length});
      requireMagic(part.size===Math.min(4194304,file.bytes-n), '파일 전송이 끝나지 않았습니다.');
      parts.push(part);
    }
    return new Blob(parts);
  }
}
const ensembleTransport = ['play', 'home', 'seek', 'back', 'forward'];
const ensembleSettings = ['speed', 'speedReset', 'key', 'bpm', 'beats', 'unit', 'origin', 'firstBeat', 'count', 'countBars', 'loop', 'loopStart', 'loopEnd', 'loopCount'];
class Ensemble {
  constructor() {
    this.role = ''; this.ws = null; this.code = ''; this.auth = ''; this.samples = [];
    this.pending = null; this.prepared = false; this.remoteState = null; this.seq = 0;
    this.peers = []; this.busy = false; this.probes = new Map(); this.generation = 0;
    this.shared = false; this.qrURL = null;
    this.uploading = false; this.downloadTask = null; this.preparing = false; this.wantsReady = false;
    this.base = sitesOrigin; this.site = null;
    try {
      const saved = localStorage.getItem('magic-relay');
      if (retiredRelay(saved)) localStorage.removeItem('magic-relay');
      else if (saved) this.base = saved;
    } catch (_) {}
    const query = new URLSearchParams(location.hash.slice(1));
    if (query.has('join')) this.base = sitesOrigin;
    if (query.has('relay') && !retiredRelay(query.get('relay'))) this.base = query.get('relay');
    $('relayURL').value = this.base;
    $('resetRelay').onclick = () => {
      $('relayURL').value = sitesOrigin;
      try { localStorage.removeItem('magic-relay'); } catch (_) {}
    };
    if (query.has('join')) $('inviteCode').value = query.get('join');
    $('leaderMode').onclick = () => this.role === 'leader' ? this.leave() : this.connect('leader').catch(e => this.error(e));
    $('memberMode').onclick = () => this.role === 'member' ? this.leave() : this.connect('member').catch(e => this.error(e));
    $('ensembleReady').onclick = () => this.prepare().catch(e => this.error(e));
    $('shareFile').onclick = () => this.share().catch(e => this.error(e));
    $('getShared').onclick = () => this.download().catch(e => this.error(e));
    this.clockTimer = setInterval(() => {
      if (this.ws?.readyState === WebSocket.OPEN) {
        this.probe();
        if (this.prepared && this.recentSamples().length < 3) this.clearReady();
      }
      this.update();
    }, 2000);
    $('exitSession').onclick = () => this.leave();
    document.addEventListener('visibilitychange', () => {
      if (this.site && !document.hidden) {
        this.samples = [];
        this.site.anchor = null;
      }
    });
    $('sessionPrepare').onclick = () => this.prepare().catch(e => this.error(e));
    $('sessionRoom').onclick = () => {
      const open = $('optionsSidebar').hidden || $('ensemblePanel').hidden;
      if ($('optionsSidebar').hidden) setOptionsVisible(true);
      selectOption(open ? $('tabSession') : $('tabFile'), true);
    };
    $('sessionVolume').oninput = () => { $('volume').value = $('sessionVolume').value; $('volume').oninput(); };
    this.bindTransport(); this.update();
  }
  status(text) { $('ensembleStatus').textContent = text; $('sessionLive').textContent = text; }
  error(error) { this.status(error?.message || '합주 연결을 확인해 주세요.'); }
  media() {
    requireMagic(archive, '먼저 연습할 .magic 파일을 열어 주세요.');
    return {source: archive.activeAudio.source_sha256 || archive.manifest.entries[archive.activeAudio.path].sha256, duration};
  }
  async api(path, options = {}) {
    const response = await fetch(this.base + path, {...options, cache: 'no-store', redirect:'error',
      headers: {...(this.auth ? {Authorization: `Bearer ${this.auth}`} : {}), ...options.headers}});
    if (!response.ok) {
      const data = await response.json().catch(() => ({}));
      throw new Error(data.error || '중계 서버와 연결하지 못했습니다. 주소·인터넷을 확인해 주세요.');
    }
    return response;
  }
  send(data) {
    if (this.site) { this.site.send(data); return; }
    if (this.ws?.readyState === WebSocket.OPEN) this.ws.send(JSON.stringify(data));
  }
  async connect(role) {
    if (this.busy) return;
    if (this.role) this.leave();
    stopFollowUp();
    this.busy = true; this.update();
    const generation = ++this.generation;
    try {
      const url = new URL($('relayURL').value.trim());
      requireMagic(!retiredRelay(url), '이전 중계 주소는 지원하지 않습니다. 기본 주소로 다시 시도하세요.');
      requireMagic(url.protocol === 'https:' || (['localhost', '127.0.0.1'].includes(url.hostname) && url.protocol === 'http:'), '중계 주소는 https://로 시작해야 합니다.');
      requireMagic(!url.username && !url.password && url.pathname === '/' && !url.search && !url.hash, '중계 서버의 기본 주소만 입력하세요.');
      this.base = url.origin;
      try { localStorage.setItem('magic-relay', this.base); } catch (_) {}
      pause();
      const body = {name: $('memberName').value.trim() || (role === 'leader' ? '리더' : '멤버')};
      if (role === 'leader') body.media = this.media();
      else body.code = $('inviteCode').value.trim().toUpperCase();
      const sites = this.base === sitesOrigin;
      this.status(sites ? '합주 서버에 연결하고 있습니다…' : '연결 중입니다…');
      const data = sites ? await sessionRequest({...body, type:role === 'leader' ? 'create' : 'join'}) :
        await this.api(role === 'leader' ? '/api/rooms' : '/api/join', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)}).then(r=>r.json());
      if (generation !== this.generation) return;
      selectOption($('tabFile'), !$('optionsSidebar').hidden && !scoreExpanded);
      this.role = role; this.code = data.code; this.auth = data.token; this.expectedMedia = data.media;
      this.status('');
      this.samples = []; this.probes.clear(); this.seq = 0; this.remoteState = null;
      if (sites) {
        if (role === 'leader') {
          $('inviteLink').href = data.invite; $('inviteLink').textContent = '초대 링크 열기';
          $('inviteQR').src = data.qr;
        }
        this.site = new SitesSession(this);
        this.site.start();
        return;
      }
      const ws = this.ws = new WebSocket(this.base.replace(/^http/, 'ws') + '/api/ws');
      ws.onopen = () => { if (this.ws === ws) this.send({code: this.code, token: this.auth}); };
      ws.onmessage = event => { if (this.ws === ws) { try { this.receive(JSON.parse(event.data)); } catch (e) { this.unready(); this.error(e); } } };
      ws.onerror = () => { if (this.ws === ws) this.status('중계 연결 오류 · 주소와 인터넷을 확인하세요.'); };
      ws.onclose = () => { if (this.ws === ws) { this.leave(); this.status('연결이 종료되어 합주를 멈췄습니다. 다시 참가해 주세요.'); } };
      if (role === 'leader') {
        $('inviteLink').href = data.invite; $('inviteLink').textContent = '초대 링크 열기';
        const qr = await this.api(`/api/rooms/${this.code}/qr`);
        const blob = await qr.blob();
        if (generation === this.generation) { this.qrURL = URL.createObjectURL(blob); $('inviteQR').src = this.qrURL; }
      }
    } finally { if (generation === this.generation) { this.busy = false; this.update(); } }
  }
  leave() {
    ++this.generation;
    this.site?.close(); this.site = null;
    const ws = this.ws; this.ws = null; if (ws) ws.close();
    this.role = ''; this.auth = ''; this.code = ''; this.prepared = false;
    this.pending = null; this.remoteState = null; this.peers = []; this.shared = false;
    this.busy = this.uploading = this.preparing = this.wantsReady = false; this.downloadTask = null;
    selectOption($('tabFile'));
    $('members').replaceChildren();
    $('inviteQR').removeAttribute('src'); $('inviteLink').removeAttribute('href');
    $('inviteCode').value = '';
    pause(); this.probes.clear();
    if (this.qrURL) URL.revokeObjectURL(this.qrURL); this.qrURL = null;
    this.status('합주 모드 꺼짐 · 혼자 연습할 수 있습니다.');
    setAvailable(ready); this.update();
  }
  unready() {
    const wasRequested = this.wantsReady;
    this.wantsReady = false;
    this.clearReady(wasRequested);
    this.update();
  }
  clearReady(wasRequested = false) {
    // 응답을 기다리는 중에도 먼저 보낸 준비 요청을 취소한다.
    if (!this.prepared && !(this.site && (wasRequested || this.site.reported))) return;
    this.prepared = false; this.pending = null;
    this.send({type: 'ready', ready: false});
    pause();
  }
  probe() {
    const id = performance.now(); this.probes.set(id, id);
    for (const [key, value] of this.probes) if (id - value > 10000) this.probes.delete(key);
    this.send({type: 'ping', id});
  }
  serverNow() {
    const recent = this.recentSamples();
    requireMagic(recent.length >= 3, '합주 시간을 다시 맞추고 있습니다.');
    const best = recent.reduce((a, b) => (a.net ?? a.rtt) < (b.net ?? b.rtt) ? a : b);
    const anchor = this.site?.anchor;
    const clock = anchor && performance.now()-anchor.sent <= 60000 && anchor.net <= best.net ? anchor : best;
    return performance.now() + clock.offset;
  }
  recentSamples() {
    const cutoff = performance.now() - 10000;
    return this.samples.filter(sample => sample.sent >= cutoff)
      .sort((a, b) => b.sent - a.sent).slice(0, this.site ? 12 : 3);
  }
  async prepare() {
    if (this.wantsReady) { this.unready(); return; }
    if (!this.role || this.preparing) return;
    const generation = this.generation, outputGeneration = audioGeneration;
    this.preparing = true; this.update();
    try {
      if (!await audioReady() || generation !== this.generation || outputGeneration !== audioGeneration) return;
      if (this.downloadTask || (!ready && this.role === 'member' && this.shared)) await this.download();
      if (generation !== this.generation || outputGeneration !== audioGeneration || document.hidden) return;
      requireMagic(ready && !loading, '연습 파일을 연 뒤 준비를 눌러 주세요.');
      if (!await preparePlayback() || generation !== this.generation || outputGeneration !== audioGeneration || document.hidden) return;
      requireMagic(ctx.state === 'running', '소리가 일시정지되었습니다. 합주 준비를 다시 눌러 주세요.');
      const media = this.media();
      requireMagic(media.source === this.expectedMedia.source && Math.abs(media.duration - this.expectedMedia.duration) < .05, '리더와 같은 원곡 음원으로 만든 .magic 파일을 열어 주세요. 악보·파트는 달라도 됩니다.');
      this.wantsReady = true;
      setStatus(archive.timing.reviewed ? '반주 준비 완료 · 합주를 기다립니다.' : '반주 준비 완료 · 자동 추정한 마디입니다. 반주와 맞는지 확인해 주세요.');
      if (!$('ensemblePanel').hidden) selectOption($('tabFile'));
      window.scrollTo(0,0); $('linked').checked = true;
      this.status(this.site ? '기기 간 시간을 맞추고 있습니다.' : ''); this.syncReady();
    } finally {
      if (generation === this.generation) { this.preparing = false; this.update(); }
    }
  }
  syncReady() {
    if (this.site) { this.site.confirmReadiness(); return; }
    if (!this.wantsReady || !ready || loading || this.ws?.readyState !== WebSocket.OPEN) return;
    // A single slow pong during an upload should not cancel someone's Ready request.
    const recent = this.recentSamples();
    const rtt = recent.map(sample => sample.rtt).sort((a, b) => a - b)[1];
    if (recent.length < 3 || rtt > 1300) {
      this.clearReady();
      return;
    }
    this.prepared = true;
    this.send({type: 'ready', ready: true, media:this.media(), rtt});
  }
  receive(data) {
    if (data.type === 'welcome') {
      for (let i = 0; i < 5; i++) setTimeout(() => this.probe(), i * 100);
    } else if (data.type === 'pong' && this.probes.has(data.id)) {
      const start = this.probes.get(data.id), end = performance.now(); this.probes.delete(data.id);
      const sample = {sent: start, rtt: end - start, offset: data.time - (start + end) / 2};
      this.samples.push(sample); if (this.samples.length > 10) this.samples.shift();
      this.syncReady();
    } else if (data.type === 'presence') {
      const previouslyReady = this.allReady();
      this.peers = data.peers; this.shared = data.shared;
      if (!previouslyReady && this.allReady()) this.status('');
      $('members').replaceChildren(...data.peers.map(p => {
        const line = document.createElement('li');
        line.textContent = `${p.leader ? '리더' : '멤버'} · ${p.name} · ${p.ready ? '준비 완료' : '준비 대기'}`; return line;
      }));
    } else if (data.type === 'halt') {
      if (data.seq <= this.seq) return;
      this.seq = data.seq; this.pending = null; pause(); this.status(data.reason);
    } else if (data.type === 'error') this.status(data.message);
    else if (data.type === 'command') this.accept(data);
    this.update();
  }
  snapshot(target = nowPosition()) {
    return {position: target, rate: number('speed',25,200,100)/100,
      key: Number($('key').value) + archive.activeAudio.pitch_semitones,
      bpm: number('bpm',20,400,120), beats: number('beats',1,16,4), unit: Number($('unit').value),
      origin: number('origin',-30,1800,0), count: $('count').checked,
      countBars: Number($('countBars').value), loop: $('loop').checked ? loopBounds() : null,
      loopCount: $('loopCount').checked};
  }
  command(action, target = nowPosition(), resume = playing) {
    if (this.role !== 'leader' || this.pending || !this.prepared) return;
    const state = this.snapshot(target), bounds = state.loop || [0, duration];
    state.position = clamp(target, bounds[0], Math.max(bounds[0], bounds[1] - .001));
    this.send({type:'command', action, state, resume});
  }
  validateCommand(data) {
    requireMagic(this.prepared && ready && ctx?.state === 'running' && !document.hidden, '합주 준비를 다시 눌러 주세요.');
    const wait = (data.at - this.serverNow()) / 1000;
    requireMagic(wait >= latency + .2 && wait <= (this.site ? 11 : 6), '예약이 늦게 도착했습니다. 네트워크를 확인한 뒤 다시 시작하세요.');
    const extra = data.state.key - archive.activeAudio.pitch_semitones;
    requireMagic(extra >= -12 && extra <= 12, '반주에 저장된 키 차이가 너무 큽니다. 리더가 공유한 파일을 열어 주세요.');
    return wait;
  }
  accept(data) {
    if (data.seq <= this.seq) return;
    const wait = this.validateCommand(data);
    this.seq = data.seq;
    this.pending = {data, at: ctx.currentTime + wait, armed:false, next:null};
    if (!this.site) this.send({type:'ack', seq:data.seq});
    this.showCountdown();
  }
  showCountdown() {
    const p = this.pending;
    if (!p || !ctx) return;
    const seconds = Math.ceil(p.at - ctx.currentTime);
    if (seconds === p.seconds || seconds <= 0) return;
    p.seconds = seconds;
    const label = p.data.action === 'pause' ? '일시정지' : p.data.action === 'seek' ? '위치 이동' : '합주 시작';
    this.status(`${seconds}초 뒤 ${label} · ${this.site ? '전원 확인 완료' : '리더 예약'}`);
  }
  applyState(state) {
    this.remoteState = state;
    for (const id of ['bpm','beats','unit','origin','countBars']) $(id).value = state[id];
    for (const id of ['count','loopCount']) $(id).checked = state[id];
    $('key').value = state.key - archive.activeAudio.pitch_semitones;
    $('speed').value = state.rate * 100;
    $('speedText').textContent = state.rate.toFixed(2) + '×';
    $('linked').checked = true; updateMetro(); updateKey();
  }
  arm() {
    const p = this.pending;
    if (this.site && p) this.showCountdown();
    if (!p || p.armed || p.at - ctx.currentTime > .55) return;
    requireMagic(p.at - ctx.currentTime > latency + .03, '기기 처리가 늦어 예약을 취소했습니다. 다시 준비해 주세요.');
    this.applyState(p.data.state);
    scheduleNode(false, p.at, p.data.state.position);
    if (p.data.action === 'play' || (p.data.action === 'seek' && p.data.resume)) {
      const count = p.data.action === 'play' && (p.data.state.count || (p.data.state.loop && p.data.state.loopCount));
      p.next = createSegment(p.data.state.position, p.at, count);
    }
    p.armed = true;
  }
  activate() {
    const p = this.pending;
    if (!p || ctx.currentTime < p.at) return;
    requireMagic(p.armed && ctx.currentTime - p.at < .2, '기기가 멈춰 합주를 일시정지했습니다. 다시 준비해 주세요.');
    const saved = nowPosition(p.at);
    this.pending = null; upcoming = null; resetFollow();
    if (p.next) { segment = p.next; playing = true; position = p.next.input; }
    else { segment = null; playing = false; position = p.data.action === 'pause' ? saved : p.data.state.position; }
    setPlayLabel();
    this.status(playing ? '합주 재생 중 · 리더가 조작합니다.' : '합주 일시정지 · 리더가 이어서 시작할 수 있습니다.');
    if (playing && navigator.wakeLock) navigator.wakeLock.request('screen').then(lock => {
      if (playing) wakeLock = lock; else lock.release();
    }).catch(() => {});
    this.update();
  }
  async share() {
    requireMagic(this.role === 'leader' && [2, 3, 4, 5].includes(archive?.manifest.version) && archive.manifest.score.kind === 'gp', '전체 GP 파트가 담긴 .magic 파일을 열어 주세요.');
    if (this.uploading) return;
    const generation = this.generation;
    this.uploading = true; this.update(); this.status('멤버에게 공유할 파일을 서버로 보내고 있습니다…');
    try {
      if (this.site) await this.site.upload(archive.file);
      else await this.api(`/api/rooms/${this.code}/file`, {method:'POST', body:archive.file, headers:{'Content-Type':'application/octet-stream'}});
      if (generation === this.generation) this.status('공유 완료 · 멤버가 ‘리더 파일 받기’를 누르면 됩니다. 방이 끝나면 서버 사본은 삭제됩니다.');
    } catch (error) {
      if (generation === this.generation) throw error;
    } finally {
      if (generation === this.generation) { this.uploading = false; this.update(); }
    }
  }
  async download() {
    if (this.downloadTask) return this.downloadTask;
    if (this.role !== 'member' || !this.shared || loading) return;
    const generation = this.generation;
    this.unready();
    this.downloadTask = this.openShared(generation); this.update();
    try {
      await this.downloadTask;
    } finally {
      if (generation === this.generation) { this.downloadTask = null; this.update(); }
    }
  }
  async openShared(generation) {
    this.status('리더의 연습 파일을 받고 있습니다…');
    if (generation !== this.generation) return;
    let blob;
    if (this.site) blob = await this.site.download();
    else {
      const response = await this.api(`/api/rooms/${this.code}/file`);
      const length = Number(response.headers.get('Content-Length'));
      requireMagic(length >= 22 && length <= MAGIC_LIMIT, '공유 파일 크기를 확인할 수 없습니다.');
      blob = await response.blob();
      requireMagic(blob.size === length, '파일 전송이 끝나지 않았습니다.');
    }
    if (generation !== this.generation) return;
    await openFile(new File([blob], 'shared-practice.magic'));
    if (generation !== this.generation) return;
    requireMagic(ready, $('status').textContent);
    this.status('리더 파일을 열었습니다.');
  }
  allReady() {
    return this.peers.length > 0 && this.peers.every(peer => peer.connected && peer.ready);
  }
  readinessText() {
    if (!ready) {
      if (loading || this.downloadTask) return '곡을 준비하고 있습니다.';
      return this.shared ? '리더 파일을 받거나 내 파일을 선택하세요.' : '리더가 파일을 공유하면 받을 수 있습니다. 내 파일을 먼저 선택해도 됩니다.';
    }
    if (this.wantsReady && !this.prepared) return '연결을 확인하고 있습니다. 시간이 맞으면 자동으로 준비가 완료됩니다.';
    if (!this.prepared) return '내 준비 대기 · 파트를 확인하고 ‘합주 준비’를 누르세요.';
    if (this.allReady()) return this.role === 'leader' ? '모두 준비 완료 · 재생할 수 있습니다.' : '모두 준비 완료 · 리더가 재생할 수 있습니다.';
    const waiting = this.peers.filter(peer => !peer.connected || !peer.ready);
    return waiting.length ? '준비 대기 중인 참가자 · ' + waiting.map(peer => peer.leader ? '리더' : peer.name).join(', ') : '준비 상태를 확인하고 있습니다.';
  }
  update() {
    const active = !!this.role, leader = this.role === 'leader', member = this.role === 'member';
    $('followUpControls').hidden = active;
    $('followUp').disabled = active || this.busy || $('partSelect').disabled || loading || !ready;
    if (active) document.body.dataset.session = this.role; else delete document.body.dataset.session;
    setText($('playerControls').querySelector('.step'), leader ? '팀 전체 재생 조작' : '듣고 연습하기');
    setText($('loopControls').querySelector('.step'), leader ? '함께 반복 연습' : '어려운 구간 반복');
    document.querySelector('.metronome summary').setAttribute('aria-label',
      member ? '내 메트로놈 음량' : '메트로놈 설정');
    $('sessionBanner').hidden = !active; $('sessionSong').hidden = !active;
    $('sessionRole').textContent = `Session · ${leader ? '리더' : '멤버'} 활성 · ${this.code}`;
    setText(document.querySelector('.brand-caption'),
      active ? (leader ? '우리의 합주를 이끄는 화면' : '나의 파트에 집중하는 화면') : '나의 속도로, 한 마디씩.');
    if (active) {
      const readiness = this.readinessText();
      if ($('sessionReadiness').textContent !== readiness) $('sessionReadiness').textContent = readiness;
    }
    $('sessionTitle').textContent = archive?.manifest.title || '연습 파일을 선택해 주세요';
    $('sessionClock').textContent = `${clockText(nowPosition())} / ${clockText(duration)}`;
    $('sessionOpenFile').hidden = !member;
    $('sessionFile').disabled = this.busy || !!this.downloadTask || this.preparing || loading;
    $('sessionVolumeLabel').hidden = !member;
    $('tabPractice').hidden = member;
    setText($('leaderMode'), leader ? '리더 켜짐 · 끄기' : '리더 모드 켜기');
    setText($('memberMode'), member ? '멤버 켜짐 · 끄기' : '멤버 모드 켜기');
    $('leaderMode').setAttribute('aria-pressed',String(leader)); $('memberMode').setAttribute('aria-pressed',String(member));
    $('leaderMode').disabled = this.busy || member; $('memberMode').disabled = this.busy || leader;
    $('resetRelay').disabled = $('relayURL').disabled = active || this.busy; $('memberName').disabled = active || this.busy; $('inviteCode').disabled = active || this.busy;
    $('invitation').hidden = !leader; $('roomCode').textContent = this.code;
    const canReceive = member && this.shared;
    $('ensembleReady').hidden = !active;
    $('ensembleReady').disabled = this.preparing || (!this.wantsReady && !this.downloadTask && (loading || (!ready && !canReceive)));
    let label = '합주 준비';
    if (this.prepared) label = '준비 완료 · 해제하기';
    else if (this.wantsReady) label = '연결 확인 중 · 준비 취소';
    else if (this.preparing) label = '준비 처리 중';
    else if (canReceive && (!ready || this.downloadTask)) label = '리더 파일 받고 준비';
    setText($('ensembleReady'), label);
    $('ensembleReady').setAttribute('aria-pressed',String(this.wantsReady));
    setText($('sessionPrepare'), label);
    $('sessionPrepare').disabled = $('ensembleReady').disabled;
    $('sessionPrepare').setAttribute('aria-pressed',String(this.wantsReady));
    $('shareFile').hidden = !leader; $('shareFile').disabled = this.uploading || ![2, 3, 4, 5].includes(archive?.manifest.version) || archive?.manifest.score.kind !== 'gp';
    $('getShared').hidden = !member; $('getShared').disabled = !this.shared || !!this.downloadTask || this.preparing || loading;
    setText($('getShared'), this.shared ? '리더 파일 받기' : '리더 파일 공유 대기 중');
    $('file').disabled = loading || this.busy || !!this.downloadTask || this.preparing || leader;
    updateAudioChoiceState();
    $('linked').disabled = active;
    const reserved = !!this.pending || !!this.site?.sending || !!this.site?.proposal;
    for (const id of ensembleTransport) $(id).disabled = !ready || loading || member || (leader && (!this.prepared || !this.allReady() || reserved));
    for (const id of ensembleSettings) $(id).disabled = loading || member || (leader && (playing || reserved)) || (['loop','loopStart','loopEnd'].includes(id) && !ready);
    $('ensembleRules').hidden = !active;
  }
  bindTransport() {
    const wrap = (id, event, callback) => {
      const old = $(id)[event];
      $(id)[event] = e => { if (!this.role) return old?.(e); if (this.role === 'leader') { try { callback(e); } catch (error) { this.error(error); } } };
    };
    wrap('play','onclick',() => this.command(playing ? 'pause' : 'play'));
    wrap('home','onclick',() => this.command('seek',0));
    wrap('seek','onchange',() => { seeking = false; this.command('seek',Number($('seek').value)); });
    for (const [id, direction] of [['back',-1],['forward',1]]) wrap(id,'onclick',() => {
      const i = clamp(cueAt(nowPosition()) + direction * Math.round(number('step',1,10000,1)),0,archive.timing.cues.length - 1);
      this.command('seek',archive.timing.cues[i].start + archive.timing.offset);
    });
  }
}
ensemble = new Ensemble();
window.MagicEnsemble = {state: () => ({role:ensemble.role, code:ensemble.code, prepared:ensemble.prepared, pending:!!ensemble.pending, peers:ensemble.peers}), leave: () => ensemble.leave()};
