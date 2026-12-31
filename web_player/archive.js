/* SPDX-License-Identifier: GPL-3.0-only */
const INK_LIMIT = 8000000;
const INK_COLORS = ['#202020', '#e53935', '#fb8c00', '#fdd835', '#43a047', '#1e88e5', '#8e24aa'];
const EMPTY_INK_STROKES = Object.freeze([]);
const emptyInk = () => ({version: 1, pages: []});
const copyInk = value => JSON.parse(JSON.stringify(value));
function validateInk(value, parts) {
  const check = ok => { if (!ok) throw new Error('악보 필기 데이터가 잘못되었거나 허용량을 초과했습니다.'); };
  const keys = (v, names) => v && typeof v === 'object' && !Array.isArray(v) && Object.keys(v).sort().join() === names.sort().join();
  const number = (v, low, high) => typeof v === 'number' && Number.isFinite(v) && v >= low && v <= high;
  check(keys(value, ['version', 'pages']) && value.version === 1 && Array.isArray(value.pages) && value.pages.length <= 1000);
  let strokes = 0, points = 0; const seen = new Set();
  for (const page of value.pages) {
    check(keys(page, ['track', 'page', 'strokes']) && Number.isInteger(page.track) && page.track >= 1 && page.track <= 64 && Number.isInteger(page.page) && page.page >= 0 && page.page < 200);
    const id = `${page.track}:${page.page}`, part = parts?.find(p => p.track === page.track);
    check(!seen.has(id) && (!parts || (part && page.page < part.pages.length))); seen.add(id);
    check(Array.isArray(page.strokes) && page.strokes.length <= 2000);
    for (const s of page.strokes) {
      check(keys(s, ['tool', 'color', 'width', 'points']) && ['pen', 'erase'].includes(s.tool) && typeof s.color === 'string' && /^#[0-9a-fA-F]{6}$/.test(s.color) && number(s.width, .0001, .1));
      check(Array.isArray(s.points) && s.points.length >= 1 && s.points.length <= 10000);
      for (const p of s.points) check(Array.isArray(p) && p.length === 2 && p.every(v => number(v, 0, 1)));
      strokes++; points += s.points.length;
    }
    check(strokes <= 10000 && points <= 200000);
  }
  return value;
}
function inkHit(stroke, point, aspect, radius, previous) {
  const p = [point[0], point[1] * aspect], points = stroke.points.map(p => [p[0], p[1] * aspect]);
  const start = previous ? [previous[0], previous[1] * aspect] : p;
  const distance = (point, a, b) => {
    const dx = b[0] - a[0], dy = b[1] - a[1], length = dx * dx + dy * dy;
    const t = length ? Math.max(0, Math.min(1, ((point[0] - a[0]) * dx + (point[1] - a[1]) * dy) / length)) : 0;
    return Math.hypot(point[0] - a[0] - t * dx, point[1] - a[1] - t * dy);
  };
  return points.some((a, i) => {
    const b = points[i + 1] || a, dx = b[0] - a[0], dy = b[1] - a[1], length = dx * dx + dy * dy;
    const sx = p[0] - start[0], sy = p[1] - start[1], cross = dx * sy - dy * sx;
    if (cross) {
      const qx = start[0] - a[0], qy = start[1] - a[1], t = (qx * sy - qy * sx) / cross, u = (qx * dy - qy * dx) / cross;
      if (t >= 0 && t <= 1 && u >= 0 && u <= 1) return true;
    }
    return Math.min(distance(start, a, b), distance(p, a, b), distance(a, start, p), distance(b, start, p)) <= radius + stroke.width / 2;
  });
}
function paintInk(canvas, strokes, width, height) {
  canvas.width = Math.max(1, width); canvas.height = Math.max(1, height);
  const c = canvas.getContext('2d');
  c.lineCap = c.lineJoin = 'round';
  for (const s of strokes) {
    c.globalCompositeOperation = s.tool === 'erase' ? 'destination-out' : 'source-over';
    c.strokeStyle = c.fillStyle = s.color; c.lineWidth = s.width * canvas.width;
    const points = s.points.map(p => [p[0] * canvas.width, p[1] * canvas.height]);
    c.beginPath();
    if (points.length === 1) { c.arc(...points[0], c.lineWidth / 2, 0, Math.PI * 2); c.fill(); }
    else { c.moveTo(...points[0]); points.slice(1).forEach(p => c.lineTo(...p)); c.stroke(); }
  }
}
async function markedArchive(selected, ink) {
  validateInk(ink, selected.parts);
  const encoder = new TextEncoder(), manifest = copyInk(selected.manifest);
  const chunks = [], central = []; let offset = 0, count = 0;
  const crc = bytes => { let n = 0xffffffff; for (const b of bytes) n = crcTable[(n ^ b) & 255] ^ (n >>> 8); return (n ^ 0xffffffff) >>> 0; };
  const sha = async blob => [...new Uint8Array(await crypto.subtle.digest('SHA-256', await blob.arrayBuffer()))].map(b => b.toString(16).padStart(2, '0')).join('');
  const put = (name, blob, checksum) => {
    const filename = encoder.encode(name), local = new Uint8Array(30 + filename.length), directory = new Uint8Array(46 + filename.length);
    const l = new DataView(local.buffer), d = new DataView(directory.buffer);
    l.setUint32(0, 0x04034b50, true); l.setUint16(4, 20, true); l.setUint32(14, checksum, true);
    l.setUint32(18, blob.size, true); l.setUint32(22, blob.size, true); l.setUint16(26, filename.length, true); local.set(filename, 30);
    d.setUint32(0, 0x02014b50, true); d.setUint16(4, 20, true); d.setUint16(6, 20, true); d.setUint32(16, checksum, true);
    d.setUint32(20, blob.size, true); d.setUint32(24, blob.size, true); d.setUint16(28, filename.length, true); d.setUint32(42, offset, true); directory.set(filename, 46);
    chunks.push(local, blob); central.push(directory); offset += local.length + blob.size; count++;
  };
  delete manifest.annotations; delete manifest.entries['annotations.json'];
  for (const [name, entry] of selected.entries) {
    if (name === 'manifest.json' || name === 'annotations.json') continue;
    const blob = await selected.blob(name);
    requireMagic(await sha(blob) === manifest.entries[name].sha256, '원본 파일 검증에 실패했습니다.');
    put(name, blob, entry.crc);
  }
  if (ink.pages.length) {
    const bytes = encoder.encode(JSON.stringify(ink)), blob = new Blob([bytes]);
    requireMagic(bytes.length <= INK_LIMIT, '필기 데이터가 너무 큽니다.');
    manifest.annotations = 'annotations.json';
    manifest.entries['annotations.json'] = {bytes: blob.size, sha256: await sha(blob)};
    put('annotations.json', blob, crc(bytes));
  }
  const bytes = encoder.encode(JSON.stringify(manifest)); put('manifest.json', new Blob([bytes]), crc(bytes));
  const size = central.reduce((n, c) => n + c.length, 0), end = new Uint8Array(22), e = new DataView(end.buffer);
  e.setUint32(0, 0x06054b50, true); e.setUint16(8, count, true); e.setUint16(10, count, true); e.setUint32(12, size, true); e.setUint32(16, offset, true);
  const result = new Blob([...chunks, ...central, end], {type: 'application/octet-stream'});
  requireMagic(result.size <= MAGIC_LIMIT, '연습 파일은 최대 1 GB입니다.'); return result;
}
// Chromium HeuristicStylusPalmDetectionFilter (Copyright 2019 The Chromium Authors,
// BSD-3-Clause), adapted for Pointer Events. See THIRD_PARTY_NOTICES.md.
const PEN_GUARD_MS = 400;
// 펜이 닿기 직전 끝난 짧은 터치도 되돌릴 수 있도록 화면 표시와 확정을 나눈다.
const TOUCH_SETTLE_MS = 100;
const wideTouch = event => Math.min(event.width, event.height) >= 64;
const Ink = {
  guardUntil: 0, lastContact: null,
  dirty: false, history: [], redo: [], drawing: null, color: INK_COLORS[0], saving: false, revision: 0, enabled: true, editing: false,
  reset() { this.cancel(); this.dirty = false; this.history = []; this.redo = []; this.controls(); },
  strokes(index) { return archive?.ink.pages.find(p => p.track === archive.activePart.track && p.page === index)?.strokes || EMPTY_INK_STROKES; },
  attach(slot, index) {
    const canvas = document.createElement('canvas'); canvas.className = 'ink-canvas'; canvas.setAttribute('aria-label', `필기 ${index + 1}페이지`);
    slot.element.append(canvas); slot.ink = canvas;
    // Safari also has touch/callout defaults independent of pointer capture.
    for (const type of ['touchstart', 'touchmove', 'touchend', 'contextmenu', 'selectstart', 'dragstart']) {
      canvas.addEventListener(type, event => {
        if (this.enabled && this.editing && $('inkTool').value !== 'move') event.preventDefault();
      }, {passive: false});
    }
    canvas.onpointerdown = event => this.start(event, canvas, index);
    canvas.onpointermove = event => this.move(event);
    canvas.onpointerup = event => {
      if (!this.owns(event)) return;
      this.move(event);
      const d = this.drawing;
      if (!d) return;
      if (d.kind !== 'touch') return this.finish();
      // 브라우저가 up 직후 보내는 lostpointercapture는 이미 끝난 획을 취소하지 않는다.
      d.pending = setTimeout(() => { if (this.drawing === d) this.finish(); }, TOUCH_SETTLE_MS);
    };
    canvas.onpointercancel = canvas.onlostpointercapture = event => {
      if (this.owns(event)) this.cancel();
    };
  },
  owns(event) {
    const d = this.drawing;
    return !!d && !d.pending && d.canvas === event.currentTarget && d.pointer === event.pointerId &&
      (!event.pointerType || event.pointerType === d.kind);
  },
  observeContact(event) {
    if (!this.editing || !this.enabled || $('inkTool').value === 'move') return;
    const now = performance.now(), kind = event.pointerType;
    // AOSP UnwantedInteractionBlocker처럼 손이 먼저 닿아도 펜이 우선이다.
    if (kind === 'pen') {
      this.guardUntil = now + PEN_GUARD_MS;
      if (this.drawing?.kind === 'touch') this.cancel();
    }
    if (kind === 'touch' && event.type === 'pointerdown' &&
        this.drawing?.kind === 'touch' && !this.drawing.pending) {
      // 두 번째 손이 페이지 사이의 여백에 닿아도 첫 번째 획을 취소한다.
      this.cancel();
      event.preventDefault();
      event.stopPropagation();
    }
    if ((kind === 'touch' || kind === 'pen') &&
        ['pointerdown', 'pointerup', 'pointercancel'].includes(event.type)) {
      this.lastContact = {x: event.clientX, y: event.clientY, time: now};
    }
  },
  fromTouch(event) {
    // 일부 기기는 터치 뒤 같은 좌표를 마우스로 한 번 더 알린다.
    const previous = this.lastContact;
    return event.sourceCapabilities?.firesTouchEvents ?? (previous &&
      performance.now() - previous.time < PEN_GUARD_MS &&
      Math.hypot(event.clientX - previous.x, event.clientY - previous.y) < 16);
  },
  start(event, canvas, index) {
    if (!this.enabled || !this.editing || !archive || !ready || this.saving || $('inkTool').value === 'move') return;
    event.preventDefault();
    const kind = event.pointerType;
    // 기기가 종류를 비워 보내도 펜으로 간주하지 않는다. 일반 마우스는 계속 쓸 수 있다.
    if ($('inkPenOnly').checked && kind !== 'pen' && kind !== 'mouse') return;
    if (kind === 'mouse' && this.fromTouch(event)) return;
    if (this.drawing?.pending) this.finish();
    if (kind === 'touch') {
      if (!event.isPrimary || wideTouch(event) || performance.now() < this.guardUntil) return;
    }
    const eraser = kind === 'pen' && (event.button === 5 || (event.buttons & 32));
    if (this.drawing || (event.button !== 0 && !eraser)) return;
    try { canvas.setPointerCapture(event.pointerId); }
    catch (_) { return; }
    window.getSelection()?.removeAllRanges(); $('follow').checked = false; resetFollow();
    const tool = eraser ? 'erase' : $('inkTool').value;
    const size = Math.max(1, Math.min(30, Number($('inkWidth').value) || 3));
    const width = Math.min(.1, size / 1000 * (tool === 'pen' ? 1 : 4));
    this.drawing = {selected: archive, track: archive.activePart.track, canvas, index, pointer: event.pointerId,
      kind, tool, width, strokes: copyInk(this.strokes(index))};
    if (tool !== 'object') this.drawing.strokes.push({tool, color: this.color, width, points: []});
    this.move(event);
  },
  move(event) {
    if (!this.owns(event)) return;
    const d = this.drawing;
    if (d.kind === 'touch' && wideTouch(event)) return this.cancel();
    if (d.kind === 'pen' && event.type === 'pointermove' && !event.buttons) return this.cancel();
    event.preventDefault(); const rect = d.canvas.getBoundingClientRect();
    const samples = event.getCoalescedEvents?.();
    for (const e of samples?.length ? samples : [event]) {
      const p = [Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width)), Math.max(0, Math.min(1, (e.clientY - rect.top) / rect.height))].map(v => Math.round(v * 1e6) / 1e6);
      if (d.tool === 'object') d.strokes = d.strokes.filter(s => s.tool !== 'pen' || !inkHit(s, p, rect.height / rect.width, d.width / 2, d.previous));
      else { const points = d.strokes.at(-1).points; if (points.length < 10000 && (!points.length || p.some((v, i) => v !== points.at(-1)[i]))) points.push(p); }
      d.previous = p;
    }
    this.revision++; this.render(d.index);
  },
  release() {
    const d = this.drawing;
    if (!d) return;
    this.drawing = null;
    if (d.pending) clearTimeout(d.pending);
    else if (d.canvas.hasPointerCapture(d.pointer)) d.canvas.releasePointerCapture(d.pointer);
    return d;
  },
  finish() {
    const d = this.release();
    if (!d || d.selected !== archive || d.track !== archive.activePart.track) return;
    let errorMessage = '';
    try {
      const data = copyInk(archive.ink);
      data.pages = data.pages.filter(p => !(p.track === archive.activePart.track && p.page === d.index));
      if (d.strokes.length) data.pages.push({track: archive.activePart.track, page: d.index, strokes: d.strokes});
      validateInk(data, archive.parts);
      if (JSON.stringify(data) !== JSON.stringify(archive.ink)) {
        this.history.push(archive.ink); this.history = this.history.slice(-20); this.redo = [];
        archive.ink = data; this.dirty = true;
      }
    } catch (error) { errorMessage = error.message; }
    this.render(d.index); this.controls();
    if (errorMessage) $('inkStatus').textContent = errorMessage;
  },
  cancel() {
    const d = this.release();
    if (d) this.render(d.index);
  },
  travel(redo) {
    this.finish(); const from = redo ? this.redo : this.history, to = redo ? this.history : this.redo;
    if (!archive || !from.length || this.saving) return;
    to.push(archive.ink); archive.ink = from.pop(); this.dirty = true; this.refresh(); this.controls();
  },
  render(index) {
    const slot = pageSlots[index]; if (!slot?.ink || !archive) return;
    const rect = slot.element.getBoundingClientRect();
    if (!wantedPages.has(index)) { slot.ink.width = slot.ink.height = 1; slot.inkStamp = null; return; }
    const scale = Math.min(devicePixelRatio || 1, 2200 / Math.max(rect.width, rect.height));
    const strokes = this.drawing?.index === index ? this.drawing.strokes : this.strokes(index);
    const width = Math.round(rect.width * scale), height = Math.round(rect.height * scale);
    const revision = this.drawing?.index === index ? this.revision : -1;
    const stamp = slot.inkStamp;
    if (stamp && stamp.strokes === strokes && stamp.width === width && stamp.height === height && stamp.revision === revision) return;
    paintInk(slot.ink, strokes, width, height);
    slot.inkStamp = {strokes, width, height, revision};
  },
  refresh() { pageSlots.forEach((_, i) => this.render(i)); },
  controls() {
    $('inkUndo').disabled = !this.history.length || this.saving; $('inkRedo').disabled = !this.redo.length || this.saving;
    $('inkSave').disabled = !archive || this.saving;
    const input = $('inkPenOnly').checked ? '손가락 필기 꺼짐 · 펜과 마우스를 사용하세요.' : '펜을 쓰는 동안 손 터치를 무시합니다.';
    $('inkStatus').textContent = this.dirty ? '저장하지 않은 필기 · .magic 저장으로 복사본을 받으세요.' :
      input + ' 펜·지우개를 고르면 자동 따라가기가 꺼집니다.';
    document.body.classList.toggle('inking', this.enabled && this.editing && $('inkTool').value !== 'move');
    document.body.classList.toggle('markup-enabled', this.enabled);
    $('inkToolbar').hidden = !this.editing;
    $('inkStatus').hidden = !this.editing && !this.dirty && !this.saving;
    $('inkSave').hidden = !this.editing && !this.dirty && !this.saving;
    $('markupToggle').querySelector('span').textContent = this.enabled ? '필기 숨기기' : '필기 보기';
    $('markupToggle').setAttribute('aria-pressed', this.enabled);
    $('markupEdit').querySelector('span').textContent = this.editing ? '수정 완료' : '필기 수정';
    $('markupEdit').setAttribute('aria-pressed', this.editing);
  },
  async save() {
    if (!archive || this.saving) return; this.finish();
    this.saving = true; this.controls(); const selected = archive, snapshot = copyInk(archive.ink);
    $('inkStatus').textContent = '음원·악보를 보존하며 필기를 저장합니다…';
    try {
      const blob = await markedArchive(selected, snapshot), url = URL.createObjectURL(blob), link = document.createElement('a');
      link.href = url; link.download = (selected.file.name || 'practice.magic').replace(/\.magic$/i, '') + '-marked.magic';
      document.body.append(link); link.click(); link.remove(); setTimeout(() => URL.revokeObjectURL(url), 60000);
      if (archive === selected && JSON.stringify(archive.ink) === JSON.stringify(snapshot)) this.dirty = false;
      this.saving = false; this.controls(); $('inkStatus').textContent = '복사본 다운로드를 요청했습니다. 파일 저장을 완료해 주세요.';
    } catch (error) { this.saving = false; this.controls(); $('inkStatus').textContent = '저장 실패: ' + error.message; }
  },
  init() {
    const penOnly = $('inkPenOnly');
    try { penOnly.checked = localStorage.getItem('magic-ink-pen-only') === 'true'; } catch (_) {}
    penOnly.onchange = () => {
      if (penOnly.checked && this.drawing?.kind === 'touch') this.cancel();
      this.controls();
      try { localStorage.setItem('magic-ink-pen-only', String(penOnly.checked)); }
      catch (_) { $('inkStatus').textContent += ' 현재 화면에만 적용됩니다.'; }
    };
    // 악보의 다른 페이지에서 펜을 감지해도 먼저 닿은 손의 미리보기를 거둔다.
    for (const type of ['pointerover', 'pointerenter', 'pointermove', 'pointerdown', 'pointerup', 'pointercancel', 'lostpointercapture']) {
      $('viewport').addEventListener(type, event => this.observeContact(event), true);
    }
    const interrupt = () => this.drawing?.pending ? this.finish() : this.cancel();
    window.addEventListener('blur', interrupt);
    document.addEventListener('visibilitychange', () => { if (document.hidden) interrupt(); });
    $('markupToggle').onclick = () => {
      this.finish(); this.enabled = !this.enabled;
      if (!this.enabled) { this.editing = false; $('inkTool').value = 'move'; }
      this.controls(); resizePaper(); this.refresh();
    };
    $('markupEdit').onclick = () => {
      this.finish(); this.editing = !this.editing;
      if (this.editing) {
        this.enabled = true;
        if ($('inkTool').value === 'move') $('inkTool').value = 'pen';
        $('follow').checked = false; resetFollow();
      } else $('inkTool').value = 'move';
      this.controls(); resizePaper(); this.refresh();
      if (this.editing && document.body.classList.contains('score-expanded')) {
        $('inkToolbar').scrollIntoView({block: 'nearest'});
      }
    };
    for (const type of ['contextmenu', 'selectstart', 'dragstart']) {
      $('paper').addEventListener(type, event => {
        if (this.editing) event.preventDefault();
      });
    }
    for (const color of INK_COLORS) {
      const button = document.createElement('button'); button.className = 'ink-color'; button.style.background = color;
      button.setAttribute('aria-label', `펜 색상 ${color}`); button.setAttribute('aria-pressed', color === this.color);
      button.onclick = () => { this.color = color; this.palette(); }; $('inkColors').append(button);
    }
    $('inkCustom').oninput = () => {
      if (!/^#[0-9a-f]{6}$/i.test($('inkCustom').value)) return;
      this.color = $('inkCustom').value; this.palette();
    };
    $('inkTool').onchange = () => { this.finish(); if ($('inkTool').value !== 'move') { $('follow').checked = false; resetFollow(); } this.controls(); };
    $('inkUndo').onclick = () => this.travel(false); $('inkRedo').onclick = () => this.travel(true); $('inkSave').onclick = () => this.save();
    window.addEventListener('beforeunload', e => { if (this.dirty || this.saving || this.drawing?.pending) { e.preventDefault(); e.returnValue = ''; } });
    this.controls();
  },
  palette() { [...$('inkColors').children].forEach((b, i) => b.setAttribute('aria-pressed', INK_COLORS[i] === this.color)); },
};

/* SPDX-License-Identifier: GPL-3.0-only */
'use strict';
const MAGIC_LIMIT = 1024 * 1024 * 1024;
const AUDIO_LIMIT = 512 * 1024 * 1024;
const COMBINED_AUDIO_LIMIT = 128;
const REMOVAL_TARGETS = ['vocals', 'guitar', 'drums', 'bass', 'keys', 'piano', 'synth'];
const AUDIO_VARIANT_SPECS = {
  no_vocals: ['without', 'vocals'], vocals: ['stem', 'vocals'],
  no_guitar: ['without', 'guitar'], guitar: ['stem', 'guitar'],
  no_drums: ['without', 'drums'], drums: ['stem', 'drums'],
  no_bass: ['without', 'bass'], bass: ['stem', 'bass'],
  no_piano: ['without', 'piano'], piano: ['stem', 'piano'],
  no_keys: ['without', 'keys'], keys: ['stem', 'keys'],
  no_synth: ['without', 'synth'], synth: ['stem', 'synth'], original: ['original', null]
};
function combinedTargets(identifier) {
  if (typeof identifier !== 'string' || !identifier.startsWith('no_')) return null;
  const targets = identifier.slice(3).split('_');
  if (targets.length < 2 || targets.length > REMOVAL_TARGETS.length) return null;
  const ordered = REMOVAL_TARGETS.filter(target => targets.includes(target));
  return targets.length === ordered.length && targets.every((target, index) => target === ordered[index]) ? targets : null;
}
function variantEntry(name) {
  const match = /^audio\/variants\/([a-z_]+)\.(wav|mp3)$/.exec(name);
  return match && (Object.hasOwn(AUDIO_VARIANT_SPECS, match[1]) || combinedTargets(match[1]));
}
const decoder = new TextDecoder('utf-8', {fatal: true});
function requireMagic(test, message) { if (!test) throw new Error(message); }
const crcTable = Uint32Array.from({length: 256}, (_, n) => {
  for (let k = 0; k < 8; k++) n = n & 1 ? 0xedb88320 ^ (n >>> 1) : n >>> 1;
  return n >>> 0;
});
function validateMp3(data, audio) {
  const bytes = new DataView(data), error = 'MP3 반주 정보가 손상되었거나 지원하지 않는 형식입니다. 데스크톱에서 다시 저장해 주세요.';
  const rates = [0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320, 0];
  let at = 0, count = 0, declared = 0;
  while (at < bytes.byteLength) {
    requireMagic(at + 4 <= bytes.byteLength, error);
    const header = bytes.getUint32(at), bitrate = rates[(header >>> 12) & 15];
    requireMagic((header >>> 21) === 0x7ff && ((header >>> 19) & 3) === 3 && ((header >>> 17) & 3) === 1 && ((header >>> 10) & 3) === 0 && ((header >>> 6) & 3) !== 3 && bitrate === audio.bitrate_kbps, error);
    const size = Math.floor(144000 * bitrate / 44100) + ((header >>> 9) & 1);
    requireMagic(at + size <= bytes.byteLength, error);
    if (!count) {
      // The first frame carries Info/Xing; only subsequent frames contain audio.
      const tag = 4 + ((header & 0x10000) ? 0 : 2) + 32;
      requireMagic(tag + 16 <= size && [0x496e666f, 0x58696e67].includes(bytes.getUint32(tag)), error);
      const flags = bytes.getUint32(tag + 4);
      requireMagic((flags & 3) === 3 && (flags & ~15) === 0, error);
      declared = bytes.getUint32(tag + 8);
      requireMagic(bytes.getUint32(tag + 12) === bytes.byteLength, error);
      const lame = tag + 16 + ((flags & 4) ? 100 : 0) + ((flags & 8) ? 4 : 0);
      requireMagic(lame + 36 <= size && [0x4c414d45, 0x4c617663, 0x4c617666].includes(bytes.getUint32(lame)), error);
      const padding = bytes.getUint8(lame + 21) * 65536 + bytes.getUint16(lame + 22);
      const samples = declared * 1152 - (padding >>> 12) - (padding & 4095);
      requireMagic(declared > 0 && samples === audio.frames && samples * 4 <= AUDIO_LIMIT, error);
    }
    at += size; count++;
    requireMagic(count <= declared + 1 && (count - 1) * 1152 <= AUDIO_LIMIT / 4 + 8190, error);
  }
  requireMagic(count === declared + 1, error);
}
function validateWav(data, audio) {
  const bytes = new DataView(data), error = 'WAV 음원 길이·형식이 올바르지 않습니다. 컴퓨터에서 다시 저장해 주세요.';
  requireMagic(bytes.byteLength >= 44 && bytes.getUint32(0) === 0x52494646 && bytes.getUint32(8) === 0x57415645 && bytes.getUint32(4, true) === bytes.byteLength - 8, error);
  let at = 12, frames = null, format = false, chunks = 0;
  while (at < bytes.byteLength) {
    requireMagic(at + 8 <= bytes.byteLength && ++chunks <= 1024, error);
    const type = bytes.getUint32(at), size = bytes.getUint32(at + 4, true), from = at + 8;
    requireMagic(from + size <= bytes.byteLength, error);
    if (type === 0x666d7420) {
      requireMagic(!format && size >= 16 && bytes.getUint16(from, true) === 1 && bytes.getUint16(from + 2, true) === 2 && bytes.getUint32(from + 4, true) === 44100 && bytes.getUint32(from + 8, true) === 176400 && bytes.getUint16(from + 12, true) === 4 && bytes.getUint16(from + 14, true) === 16, error);
      format = true;
    } else if (type === 0x64617461) {
      requireMagic(frames === null && size > 0 && size % 4 === 0, error); frames = size / 4;
    }
    at = from + size + (size % 2);
  }
  requireMagic(at === bytes.byteLength && format && frames === audio.frames && frames * 4 <= AUDIO_LIMIT, error);
}
function sameAudio(a, b) {
  return a && b && Object.keys(a).length === Object.keys(b).length && Object.keys(a).every(key => a[key] === b[key]);
}
function validateVariantAudio(audio, identifier) {
  requireMagic(audio && ['wav', 'mp3'].includes(audio.codec) && audio.path === `audio/variants/${identifier}.${audio.codec}`, '재생 음원 경로·형식이 올바르지 않습니다.');
  requireMagic(audio.channels === 2 && audio.sample_rate === 44100 && Number.isInteger(audio.pitch_semitones) && Math.abs(audio.pitch_semitones) <= 12 && Number.isSafeInteger(audio.frames) && audio.frames > 0 && audio.frames * 4 <= AUDIO_LIMIT && audio.duration === audio.frames / 44100, '재생 음원의 길이·키·채널 정보가 올바르지 않습니다.');
  requireMagic(typeof audio.source_sha256 === 'string' && /^[a-f0-9]{64}$/.test(audio.source_sha256), '원곡 식별 정보가 올바르지 않습니다.');
  const fields = ['path', 'codec', 'frames', 'sample_rate', 'channels', 'duration', 'pitch_semitones', 'source_sha256'];
  if (audio.codec === 'mp3') {
    requireMagic([128, 192, 256, 320].includes(audio.bitrate_kbps), 'MP3 음질 정보가 올바르지 않습니다.'); fields.push('bitrate_kbps');
  }
  requireMagic(Object.keys(audio).length === fields.length && fields.every(key => Object.hasOwn(audio, key)), '재생 음원 정보가 올바르지 않습니다.');
}
function gpHeader(bytes) {
  requireMagic(bytes.length === 31 && bytes[0] >= 1 && bytes[0] <= 30, 'GP 파일 헤더가 없거나 손상되었습니다.');
  const header = String.fromCharCode(...bytes.subarray(1, 1 + bytes[0]));
  const match = /^(?:FICHIER GUITAR PRO (?:v(3\.00|4\.00|4\.06|5\.00|5\.10)|L(4\.06))|CLIPBOARD GUITAR PRO (4\.0) \[c6\]|CLIPBOARD GP (5\.[012]))$/.exec(header);
  requireMagic(match, '지원하지 않거나 손상된 GP 파일 헤더입니다.');
  return {version: Number(match.slice(1).find(Boolean)), clipboard: header.startsWith('CLIPBOARD')};
}
function validateGpHeader(bytes, score) {
  requireMagic(score.encoding === undefined || ['utf-8', 'cp932', 'cp949', 'cp1252'].includes(score.encoding), 'GP 문자 인코딩 정보가 올바르지 않습니다.');
  const version = Math.floor(gpHeader(bytes).version);
  requireMagic(score.path.endsWith('.gp' + version), 'GP 확장자와 파일 헤더가 일치하지 않습니다.');
}

// Follow-up만 원본 GP의 발음 시점을 읽는다. 반복·이동·보정은 기존 시간표가 맡는다.
function gpFollowNotes(bytes, track) {
  const check = ok => { if (!ok) throw new Error('GP 음표를 읽을 수 없습니다.'); };
  check(bytes.length <= 16 * 1024 * 1024);
  const {version, clipboard} = gpHeader(bytes.subarray(0, 31));
  const gp3 = version === 3, gp5 = version >= 5, newer = version > 5;
  const data = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  let pos = 31;
  const skip = n => { check(n >= 0 && pos + n <= data.byteLength); pos += n; };
  const flag = () => data.getUint8(pos++);
  const signed = () => data.getInt8(pos++);
  const int = () => { const v = data.getInt32(pos, true); pos += 4; return v; };
  const count = limit => { const n = int(); check(n >= 0 && n <= limit); return n; };
  const strings = n => { for (let i = 0; i < n; i++) skip(int()); };

  if (clipboard) skip(gp5 ? 28 : 16);
  strings(gp5 ? 9 : 8); // 곡 정보
  strings(count(10000));
  if (!gp5) skip(1);
  if (!gp3) {
    skip(4);
    for (let i = 0; i < 5; i++) { skip(4); strings(1); }
  }
  if (gp5) {
    if (newer) skip(19); // RSE
    skip(30);
    strings(11); // 인쇄 설정과 템포 이름
  }
  skip((gp3 ? 8 : newer ? 10 : 9) + 64 * 12); // 템포, 조표, MIDI 채널
  if (gp5) skip(42);
  const bars = count(2000), parts = count(64);
  check(bars && Number.isInteger(track) && track >= 1 && track <= parts);
  let numerator = 0, denominator = 0;
  const lengths = Array.from({length: bars}, (_, bar) => {
    if (gp5 && bar) skip(1);
    const bits = flag();
    if (bits & 1) numerator = flag();
    if (bits & 2) denominator = flag();
    check(numerator && denominator && denominator <= 128 && !(denominator & (denominator - 1)));
    if (bits & 8) skip(1);
    if (!gp5 && bits & 16) skip(1);
    if (bits & 32) { strings(1); skip(4); }
    if (bits & 64) skip(2);
    if (gp5) skip(bits & 3 ? 6 : 2); // 빔 묶음, 반복 기호 또는 여백, 셔플
    return numerator * 4 / denominator;
  });
  const tracks = Array.from({length: parts}, (_, index) => {
    if (gp5 && (!index || !newer)) skip(1);
    const percussion = flag() & 1;
    skip(41);
    const size = count(7), tuning = Array.from({length: 7}, int).slice(0, size);
    skip(4);
    const channel = int();
    skip(8);
    const capo = int();
    skip(4);
    if (gp5) {
      skip(newer ? 49 : 44); // 표시 설정과 RSE 악기
      if (newer) strings(2);
    }
    return {tuning, capo, percussion: percussion || channel === 10};
  });
  if (tracks[track - 1].percussion) return null;
  if (gp5) skip(newer ? 1 : 2);

  function bend() {
    skip(5);
    skip(9 * count(4096));
  }
  function decorations(bits) {
    if (bits & 2) {
      if (flag()) skip(gp3 ? 124 : 106);
      else { strings(1); if (int()) skip(24); }
    }
    if (bits & 4) strings(1);
    if (bits & 8) {
      const effects = flag(), extra = gp3 ? 0 : flag();
      if (effects & 32) skip(gp3 ? 5 : 1);
      if (extra & 4) bend();
      if (effects & 64) skip(2);
      if (extra & 2) skip(1);
    }
    if (bits & 16) {
      skip(gp5 ? 17 : 1);
      let changes = 0;
      for (let i = 0; i < 6; i++) if (signed() >= 0) changes++;
      if (gp5) strings(1);
      if (int() >= 0) changes += newer ? 2 : 1;
      skip(changes + (gp5 ? 2 : gp3 ? 0 : 1));
      if (newer) strings(2);
    }
  }
  function readFret() {
    const bits = flag(), type = bits & 32 ? flag() : 0;
    if (!gp5 && bits & 1) skip(2);
    if (bits & 16) skip(1);
    const fret = bits & 32 ? signed() : -1;
    if (bits & 128) skip(2);
    if (gp5) skip(bits & 1 ? 9 : 1);
    if (bits & 8) {
      const effects = flag(), extra = gp3 ? 0 : flag();
      if (effects & 1) bend();
      if (effects & 16) skip(gp5 ? 5 : 4);
      if (extra & 4) skip(1);
      if (extra & 8) skip(1);
      if (extra & 16) {
        const harmonic = flag();
        if (gp5 && harmonic === 2) skip(3);
        if (gp5 && harmonic === 3) skip(1);
      }
      if (extra & 32) skip(2);
    }
    return type === 1 && fret < 100 ? fret : -1; // 붙임줄과 뮤트는 새 발음이 아니다.
  }

  let budget = 250000, attacks = 0;
  const score = lengths.map(length => {
    const onsets = new Map();
    for (let p = 0; p < parts; p++) {
      const {tuning, capo} = tracks[p];
      for (let v = 0; v < (gp5 ? 2 : 1); v++) {
        const beats = count(2048);
        budget -= beats;
        check(budget >= 0);
        let elapsed = 0;
        for (let b = 0; b < beats; b++) {
          const bits = flag(), status = bits & 64 ? flag() : 1, power = signed();
          check(status <= 2 && power >= -2 && power <= 5);
          let duration = (bits & 1 ? 1.5 : 1) / 2 ** power;
          if (bits & 32) {
            const tuplet = int();
            check(tuplet >= 3 && tuplet <= 13 && tuplet !== 4 && tuplet !== 8);
            duration *= (tuplet === 3 ? 2 : tuplet <= 7 ? 4 : 8) / tuplet;
          }
          decorations(bits);
          const mask = flag(), at = Math.round(elapsed / length * 1e9) / 1e9;
          for (let s = 0; s < tuning.length; s++) {
            if (!(mask & (64 >> s))) continue;
            const fret = readFret();
            if (p + 1 !== track || status !== 1 || fret < 0) continue;
            const midi = tuning[s] + capo + fret;
            check(midi >= 0 && midi <= 127 && at < 1);
            if (!onsets.has(at)) {
              check(++attacks <= 100000);
              onsets.set(at, new Set());
            }
            onsets.get(at).add(midi);
          }
          if (gp5) { skip(1); if (flag() & 8) skip(1); }
          if (status) elapsed += duration;
        }
      }
      // 일부 GP5는 파일 맨 끝의 줄바꿈 표시를 생략한다.
      if (gp5 && pos < bytes.length) skip(1);
    }
    return Array.from(onsets, ([at, keys]) => ({at, notes: [...keys].sort((a, b) => a - b)}))
      .sort((a, b) => a.at - b.at);
  });
  return attacks ? score : null;
}

class MagicArchive {
  constructor(file) { this.file = file; this.entries = new Map(); }
  async open() {
    const file = this.file;
    requireMagic(file.size >= 22 && file.size <= MAGIC_LIMIT, '연습 파일은 최대 1 GB까지 열 수 있습니다.');
    const tail = new DataView(await file.slice(Math.max(0, file.size - 65557)).arrayBuffer());
    let end = -1;
    for (let i = tail.byteLength - 22; i >= 0; i--) {
      if (tail.getUint32(i, true) === 0x06054b50 && i + 22 + tail.getUint16(i + 20, true) === tail.byteLength) { end = i; break; }
    }
    requireMagic(end >= 0, '올바른 .magic 파일이 아닙니다. 데스크톱에서 다시 저장해 주세요.');
    const count = tail.getUint16(end + 10, true), size = tail.getUint32(end + 12, true), start = tail.getUint32(end + 16, true);
    const endOffset = file.size - tail.byteLength + end;
    requireMagic(!tail.getUint16(end + 4, true) && !tail.getUint16(end + 6, true) && tail.getUint16(end + 8, true) === count && count >= 5 && count <= 1200 && size <= 300000 && start + size === endOffset, '지원하지 않거나 손상된 연습 파일입니다.');
    const central = new DataView(await file.slice(start, start + size).arrayBuffer());
    let cursor = 0; const spans = [];
    for (let i = 0; i < count; i++) {
      requireMagic(cursor + 46 <= size && central.getUint32(cursor, true) === 0x02014b50, '파일 목록이 손상되었습니다.');
      const flags = central.getUint16(cursor + 8, true), method = central.getUint16(cursor + 10, true);
      const crc = central.getUint32(cursor + 16, true), packed = central.getUint32(cursor + 20, true), bytes = central.getUint32(cursor + 24, true);
      const names = central.getUint16(cursor + 28, true), extra = central.getUint16(cursor + 30, true), comment = central.getUint16(cursor + 32, true), offset = central.getUint32(cursor + 42, true);
      requireMagic((flags & ~0x800) === 0 && method === 0 && packed === bytes && bytes <= AUDIO_LIMIT && offset + 30 < start && cursor + 46 + names + extra + comment <= size && central.getUint16(cursor + 34, true) === 0, '압축·암호화·분할 파일은 지원하지 않습니다. .magic 저장으로 다시 만들어 주세요.');
      const name = decoder.decode(new Uint8Array(central.buffer, cursor + 46, names));
      requireMagic((/^(manifest\.json|annotations\.json|timeline\.json|audio\/instrumental\.(wav|mp3)|score\/source\.(pdf|gp3|gp4|gp5)|pages\/\d{4}\.png|parts\/\d{2}\/(timeline\.json|pages\/\d{4}\.png))$/.test(name) || variantEntry(name)) && !this.entries.has(name), '중복되거나 허용되지 않은 파일 이름입니다.');
      const local = new DataView(await file.slice(offset, offset + 30).arrayBuffer());
      requireMagic(local.getUint32(0, true) === 0x04034b50 && local.getUint16(6, true) === flags && local.getUint16(8, true) === method && local.getUint32(14, true) === crc && local.getUint32(18, true) === bytes && local.getUint32(22, true) === bytes && local.getUint16(26, true) === names, '파일 정보가 일치하지 않습니다.');
      const from = offset + 30 + names + local.getUint16(28, true), to = from + bytes;
      requireMagic(to <= start && decoder.decode(await file.slice(offset + 30, offset + 30 + names).arrayBuffer()) === name, '파일 위치가 올바르지 않습니다.');
      spans.push([offset, to]); this.entries.set(name, {from, to, bytes, crc});
      cursor += 46 + names + extra + comment;
    }
    spans.sort((a, b) => a[0] - b[0]);
    requireMagic(cursor === size && spans.every((s, i) => !i || s[0] >= spans[i - 1][1]), '파일 영역이 겹치거나 손상되었습니다.');
    const manifest = await this.json('manifest.json', 1000000);
    requireMagic(manifest.format === 'Magic-Instrumental' && [1, 2, 3, 4, 5].includes(manifest.version), '이 .magic 버전은 지원하지 않습니다. 재생기를 업데이트해 주세요.');
    requireMagic(typeof manifest.title === 'string' && manifest.title.length <= 200 && Array.isArray(manifest.pages) && manifest.pages.length >= 1 && manifest.pages.length <= 200, '곡·악보 정보가 올바르지 않습니다.');
    const audio = manifest.audio, score = manifest.score;
    requireMagic(audio && Number.isFinite(audio.duration) && audio.duration > 0 && audio.duration <= 3600 && audio.channels === 2 && audio.sample_rate === 44100 && Number.isInteger(audio.pitch_semitones) && Math.abs(audio.pitch_semitones) <= 12 && manifest.timeline === 'timeline.json', '반주 정보가 올바르지 않습니다.');
    if ([4, 5].includes(manifest.version)) {
      requireMagic(Number.isFinite(manifest.audio_gain) && manifest.audio_gain > 0 && manifest.audio_gain <= 1, '음원 공통 음량 정보가 올바르지 않습니다.');
      requireMagic(Array.isArray(manifest.audio_variants) && manifest.audio_variants.length >= 1 && manifest.audio_variants.length <= (manifest.version === 5 ? COMBINED_AUDIO_LIMIT : Object.keys(AUDIO_VARIANT_SPECS).length) && typeof manifest.default_audio_variant === 'string', '저장된 재생 음원 목록이 올바르지 않습니다.');
      const identifiers = new Set(), shared = ['frames', 'sample_rate', 'channels', 'duration', 'pitch_semitones', 'source_sha256'];
      for (const variant of manifest.audio_variants) {
        const targets = variant && manifest.version === 5 ? combinedTargets(variant.id) : null;
        const spec = variant && Object.hasOwn(AUDIO_VARIANT_SPECS, variant.id) ? AUDIO_VARIANT_SPECS[variant.id] : targets ? ['without', null] : null;
        requireMagic(spec && typeof variant.id === 'string' && !identifiers.has(variant.id) && typeof variant.label === 'string' && variant.label.trim().length > 0 && [...variant.label].length <= 100 && variant.mode === spec[0] && Object.hasOwn(variant, 'target') && variant.target === spec[1], '재생 음원 이름·악기·분리 방식이 올바르지 않습니다.');
        requireMagic(targets ? Array.isArray(variant.targets) && variant.targets.length === targets.length && variant.targets.every((target, index) => target === targets[index]) : !Object.hasOwn(variant, 'targets'), '함께 제거할 악기 조합이 올바르지 않습니다.');
        identifiers.add(variant.id); validateVariantAudio(variant.audio, variant.id);
        requireMagic(shared.every(key => variant.audio[key] === audio[key]), '재생 음원들의 원곡·길이·키가 일치하지 않습니다.');
      }
      requireMagic(manifest.version !== 5 || manifest.audio_variants.some(variant => combinedTargets(variant.id)), '함께 제거한 음원이 없는 조합 파일입니다.');
      this.audioVariants = manifest.audio_variants;
      this.activeAudioVariant = this.audioVariants.find(item => item.id === manifest.default_audio_variant);
      requireMagic(this.activeAudioVariant && sameAudio(audio, this.activeAudioVariant.audio), '처음 재생할 음원이 목록과 일치하지 않습니다.');
    } else if (manifest.version === 3) {
      requireMagic(audio.path === 'audio/instrumental.mp3' && audio.codec === 'mp3' && [128, 192, 256, 320].includes(audio.bitrate_kbps), 'MP3 반주 형식이 올바르지 않습니다.');
      requireMagic(Number.isSafeInteger(audio.frames) && audio.frames > 0 && audio.frames * 4 <= AUDIO_LIMIT && audio.duration === audio.frames / audio.sample_rate, 'MP3 원본 길이가 올바르지 않거나 재생 메모리 한도를 넘습니다.');
      requireMagic(typeof audio.source_sha256 === 'string' && /^[a-f0-9]{64}$/.test(audio.source_sha256), '원곡 식별 정보가 올바르지 않습니다.');
    } else {
      requireMagic(audio.path === 'audio/instrumental.wav' && audio.codec === undefined, '기존 연습 파일에는 WAV 반주가 필요합니다. 재생기를 업데이트하거나 파일을 다시 저장해 주세요.');
    }
    if (![4, 5].includes(manifest.version)) {
      requireMagic(manifest.audio_variants === undefined && manifest.default_audio_variant === undefined, '여러 재생 음원은 새 .magic 형식이 필요합니다. 재생기를 업데이트해 주세요.');
      this.audioVariants = [{id: 'no_vocals', label: '보컬 제거', mode: 'without', target: 'vocals', audio}];
      this.activeAudioVariant = this.audioVariants[0];
    }
    requireMagic(['pdf', 'gp'].includes(score?.kind) && typeof score.part === 'string' && score.part.length <= 500 && (score.kind === 'pdf' ? score.path === 'score/source.pdf' : /^score\/source\.gp[345]$/.test(score.path)), '악보 종류가 올바르지 않습니다.');
    const expected = new Set(['manifest.json', 'timeline.json', score.path, ...this.audioVariants.map(item => item.audio.path)]);
    const addPages = (pages, prefix) => {
      requireMagic(Array.isArray(pages) && pages.length >= 1 && pages.length <= 200, '파트 페이지 수가 올바르지 않습니다.');
      for (const [i, page] of pages.entries()) {
        requireMagic(page.path === `${prefix}/${String(i + 1).padStart(4, '0')}.png` && Number.isInteger(page.width) && Number.isInteger(page.height) && page.width > 0 && page.height > 0 && page.width <= 2201 && page.height <= 2201, '악보 화면 정보가 올바르지 않습니다.');
        expected.add(page.path);
      }
    };
    addPages(manifest.pages, 'pages');
    this.parts = [{track: score.track ?? 1, name: score.part || '악보', pages: manifest.pages, timeline: manifest.timeline}];
    if (manifest.version === 2 || ([3, 4, 5].includes(manifest.version) && score.kind === 'gp')) {
      requireMagic(score.kind === 'gp' && Array.isArray(manifest.parts) && manifest.parts.length >= 1 && manifest.parts.length <= 64 && manifest.timing_basis?.shared === true && manifest.timing_basis.track === score.track, '전체 파트 정보가 올바르지 않습니다.');
      const tracks = new Set(); let total = 0;
      for (const part of manifest.parts) {
        requireMagic(Number.isInteger(part.track) && part.track >= 1 && part.track <= 64 && !tracks.has(part.track) && typeof part.name === 'string' && part.name.length <= 500 && typeof part.percussion === 'boolean', '파트 이름이나 번호가 올바르지 않습니다.');
        tracks.add(part.track);
        const selected = part.track === score.track, prefix = `parts/${String(part.track).padStart(2, '0')}`;
        requireMagic(part.timeline === (selected ? 'timeline.json' : `${prefix}/timeline.json`), '파트 시간표 경로가 올바르지 않습니다.');
        if (selected) requireMagic(JSON.stringify(part.pages) === JSON.stringify(manifest.pages), '기준 파트의 페이지가 다릅니다.');
        addPages(part.pages, selected ? 'pages' : `${prefix}/pages`);
        expected.add(part.timeline); total += part.pages.length;
      }
      requireMagic(tracks.has(score.track) && total <= 1000, '기준 파트가 없거나 전체 페이지가 너무 많습니다.');
      this.parts = manifest.parts;
    } else if ([3, 4, 5].includes(manifest.version)) {
      requireMagic(manifest.parts === undefined && manifest.timing_basis === undefined, 'PDF 파트 정보가 올바르지 않습니다.');
    }
    if (manifest.annotations !== undefined) {
      requireMagic(manifest.annotations === 'annotations.json' && this.entries.get('annotations.json')?.bytes <= INK_LIMIT, '필기 파일 정보가 올바르지 않습니다.');
      expected.add('annotations.json');
    }
    requireMagic(expected.size === this.entries.size && [...expected].every(n => this.entries.has(n)), '연습 파일의 구성 요소가 빠졌습니다.');
    if ([4, 5].includes(manifest.version)) requireMagic(manifest.entries && Object.keys(manifest.entries).length === expected.size - 1, '재생 음원 파일 검증 목록이 올바르지 않습니다.');
    for (const name of expected) if (name !== 'manifest.json') {
      const entry = manifest.entries?.[name];
      requireMagic(entry?.bytes === this.entries.get(name).bytes && /^[a-f0-9]{64}$/.test(entry.sha256), '파일 검증 정보가 올바르지 않습니다.');
    }
    this.manifest = manifest;
    if (score.kind === 'gp') {
      const bytes = await this.checkedBytes(score.path, 16 * 1024 * 1024, 'GP 원본');
      validateGpHeader(new Uint8Array(bytes).subarray(0, 31), score);
    }
    this.ink = manifest.annotations ? validateInk(await this.json('annotations.json', INK_LIMIT), this.parts) : emptyInk();
    const timing = await this.readTiming(this.parts.find(p => p.track === (score.track ?? 1)));
    this.baseTiming = timing; this.timing = timing;
    this.activePart = this.parts.find(p => p.track === (score.track ?? 1)); return this;
  }
  get pages() { return this.activePart.pages; }
  async followNotes(track = this.activePart.track) {
    const {score} = this.manifest;
    const part = this.parts.find(p => p.track === track);
    if (score.kind !== 'gp' || !part || part.percussion) return null;
    try {
      const bytes = await this.checkedBytes(score.path, 16 * 1024 * 1024, 'GP 원본');
      return gpFollowNotes(new Uint8Array(bytes), track);
    } catch {
      // 기존 파일은 악보 음표를 읽지 못해도 주파수 모드로 연습할 수 있다.
      return null;
    }
  }
  get activeAudio() { return this.activeAudioVariant.audio; }
  audioVariant(identifier) {
    const variant = this.audioVariants.find(item => item.id === identifier);
    requireMagic(variant, '선택한 재생 음원이 없습니다.'); return variant;
  }
  async readTiming(part) {
    const timing = await this.json(part.timeline, 8000000);
    requireMagic(timing.camera_mode === undefined || timing.camera_mode === 'system', '악보 화면 이동 방식이 올바르지 않습니다.');
    requireMagic(Array.isArray(timing.cues) && timing.cues.length > 0 && timing.cues.length <= 20000 && Number.isFinite(timing.offset) && Math.abs(timing.offset) <= 3600, '마디 시간표가 올바르지 않습니다.');
    let previous = -1;
    for (const cue of timing.cues) {
      requireMagic(Number.isFinite(cue.start) && cue.start >= 0 && cue.start > previous && cue.start < 86400 && Number.isInteger(cue.page) && cue.page >= 0 && cue.page < part.pages.length && String(cue.measure).length <= 32 && Number.isInteger(cue.visit) && cue.visit > 0 && Number.isInteger(cue.source_index) && cue.source_index >= 0, '마디 순서나 페이지가 올바르지 않습니다.');
      const b = cue.box;
      requireMagic(b && ['left', 'right', 'top', 'bottom', 'next_top'].every(k => Number.isFinite(b[k]) && b[k] >= 0 && b[k] <= 1) && b.right > b.left && b.bottom > b.top, '마디 위치가 올바르지 않습니다.');
      previous = cue.start;
    }
    requireMagic(Number.isFinite(timing.end) && timing.end > previous && timing.end <= 86400, '악보 끝 시간이 올바르지 않습니다.');
    if (this.baseTiming) {
      const base = this.baseTiming;
      requireMagic(timing.end === base.end && timing.offset === base.offset && timing.cues.length === base.cues.length && timing.cues.every((c, i) => ['start', 'source_index', 'visit'].every(k => c[k] === base.cues[i][k])), '파트 간 연주 시간이 다릅니다. 컴퓨터에서 다시 저장하세요.');
    }
    return timing;
  }
  async selectPart(track) {
    const part = this.parts.find(p => p.track === track);
    requireMagic(part, '선택한 파트가 없습니다.');
    const timing = await this.readTiming(part);
    this.timing = timing; this.activePart = part;
  }
  async blob(name, limit = AUDIO_LIMIT) {
    const entry = this.entries.get(name);
    requireMagic(entry && entry.bytes <= limit, '필요한 파일이 없거나 너무 큽니다.');
    const blob = this.file.slice(entry.from, entry.to); let crc = 0xffffffff;
    for (let at = 0; at < blob.size; at += 4194304) {
      const bytes = new Uint8Array(await blob.slice(at, at + 4194304).arrayBuffer());
      for (const byte of bytes) crc = crcTable[(crc ^ byte) & 255] ^ (crc >>> 8);
    }
    requireMagic(((crc ^ 0xffffffff) >>> 0) === entry.crc, '파일 내용이 손상되었습니다. 원본에서 다시 가져와 주세요.');
    return blob;
  }
  async checkedBytes(name, limit, label) {
    const blob = await this.blob(name, limit);
    const bytes = await blob.arrayBuffer();
    if (this.manifest && crypto.subtle) {
      const digest = [...new Uint8Array(await crypto.subtle.digest('SHA-256', bytes))].map(b => b.toString(16).padStart(2, '0')).join('');
      requireMagic(digest === this.manifest.entries[name].sha256, label + ' 검증에 실패했습니다. 다시 가져와 주세요.');
    }
    return bytes;
  }
  async json(name, limit) {
    const bytes = await this.checkedBytes(name, limit, '마디 시간표');
    let text;
    try { text = decoder.decode(bytes); }
    catch { throw new Error('연습 파일의 JSON 문자 인코딩 오류입니다. UTF-8이 필요합니다.'); }
    try { return JSON.parse(text); }
    catch { throw new Error('연습 파일의 JSON 정보가 손상되었습니다.'); }
  }
}
