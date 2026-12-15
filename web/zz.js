/* ─────────────────────────────────────────────────────────────
   zz.js — 짱구 캐릭터(0~12단계 스프라이트) · 계약 원장 · 짱구 비서 모달
   스프라이트: assets/zz (기존 소통달력에 내장된 캐릭터 시트에서 추출)
   ───────────────────────────────────────────────────────────── */
(function () {
  'use strict';
  const App = window.App, $ = App.$, $$ = App.$$, esc = App.util.escapeHtml;
  const state = App.state;

  const WEIGHT = { 1: 0.25, 3: 0.5, 6: 1, 12: 1.5 };
  const AMOUNT = 600000;
  const LIMIT = 12;

  /* ── 계약 원장(localStorage, 기존 키 규칙과 동일) ───────────── */
  function key() { return 'bonjil-contract-ledger:' + (state.memo && state.memo.path ? state.memo.path : 'default'); }
  function readLedger() {
    try {
      const raw = JSON.parse(localStorage.getItem(key()) || '{"entries":[]}');
      if (Array.isArray(raw)) return { entries: raw };
      return { entries: Array.isArray(raw.entries) ? raw.entries : [] };
    } catch (e) { return { entries: [] }; }
  }
  function writeLedger(data) {
    try { localStorage.setItem(key(), JSON.stringify({ entries: data.entries || [] })); return true; }
    catch (e) { App.toast('이 PC에 계약 기록을 저장할 수 없습니다.', true); return false; }
  }
  const thisMonth = () => (state.today || '').slice(0, 7);
  function monthEntries() {
    const m = thisMonth();
    return readLedger().entries.filter(e => (e.month || (e.day || '').slice(0, 7)) === m);
  }
  function unitsOf(entries) {
    return entries.reduce((sum, e) => sum + (WEIGHT[Number(e.months)] || 1), 0);
  }
  function levelOf(units) { return Math.min(LIMIT, Math.max(0, Math.floor(units))); }

  const ledger = {
    all: () => readLedger().entries,
    month: monthEntries,
    units: () => unitsOf(monthEntries()),
    level: () => levelOf(unitsOf(monthEntries())),
    add(entry) {
      const data = readLedger();
      const day = entry.day || state.today;
      const item = {
        key: entry.key || JSON.stringify([entry.name, entry.id || entry.name, entry.manager || '']),
        id: entry.id || entry.name, name: entry.name, manager: entry.manager || '',
        day, month: day.slice(0, 7), months: Number(entry.months) || 6,
        amount: Number(entry.amount) || AMOUNT,
      };
      if (data.entries.some(e => e.key === item.key && (e.month || e.day.slice(0, 7)) === item.month)) {
        return { ok: false, duplicate: true };
      }
      data.entries.unshift(item);
      if (!writeLedger(data)) return { ok: false };
      render(true);
      return { ok: true, item };
    },
    remove(entry) {
      const data = readLedger();
      data.entries = data.entries.filter(e => !(e.key === entry.key && e.day === entry.day));
      writeLedger(data);
      render(true);
    },
  };

  /* ── 스프라이트 ─────────────────────────────────────────────── */
  const zs = {
    manifest: null, level: 0, preview: null, timer: null,
    idleFrame: 0, cheerUntil: 0, lastSrc: '', hidden: false, loaded: false,
    roam: { x: 120, dir: 1, target: 320, walking: false, speed: 52, idleUntil: 0, last: 0, w: 800 },
  };

  function frames(level, kind) {
    if (!zs.manifest) return [];
    const lv = zs.manifest.levels[Math.max(0, Math.min(12, level))] || zs.manifest.levels[0];
    return lv[kind] || lv.idle || [];
  }

  function spritePath(name) { return '/assets/zz/' + name; }

  async function loadManifest() {
    if (zs.manifest) return zs.manifest;
    try {
      const res = await fetch('/assets/zz/manifest.json');
      zs.manifest = await res.json();
    } catch (e) { zs.manifest = { levels: [] }; }
    return zs.manifest;
  }

  function setFrame(src) {
    const img = $('#zzSprite');
    if (!img || !src || zs.lastSrc === src) return;
    zs.lastSrc = src;
    img.src = src;
  }

  function tick() {
    if (!zs.manifest || !zs.manifest.levels.length) return;
    const level = zs.preview != null ? zs.preview : zs.level;
    const now = Date.now();
    if (zs.roam.thrown || zs.roam.dragging) {
      const f = frames(level, 'fly');
      if (f.length) { setFrame(spritePath(f[Math.floor(now / 130) % f.length])); return; }
    }
    if (zs.roam.fallUntil) {
      const f = frames(level, 'land');
      if (f.length) { setFrame(spritePath(f[Math.floor(now / 150) % f.length])); return; }
    }
    if (zs.cheerUntil > now) {
      const f = frames(level, 'cheer');
      if (f.length) setFrame(spritePath(f[Math.floor(now / 150) % f.length]));
      return;
    }
    if (zs.roam.walking) {
      const f = frames(level, 'walk');
      if (f.length) setFrame(spritePath(f[Math.floor(now / 150) % f.length]));
      return;
    }
    const idle = frames(level, 'idle');
    if (!idle.length) return;
    const period = level >= 9 ? 700 : 900;
    zs.idleFrame = Math.floor(now / period) % idle.length;
    setFrame(spritePath(idle[zs.idleFrame]));
  }

  /* ── 화면 아래를 걸어 다니는 짱구 ──────────────────────────── */
  const ROAM_W = 86;

  function roamMeasure() {
    zs.roam.w = Math.max(ROAM_W, window.innerWidth - ROAM_W - 24);
    zs.roam.x = Math.min(Math.max(8, zs.roam.x), zs.roam.w);
  }

  function roamPlace() {
    const el = $('#zzSpriteBtn');
    if (!el) return;
    const r = zs.roam;
    el.style.transform = `translate3d(${r.x.toFixed(1)}px,${(r.y || 0).toFixed(1)}px,0)`;
    const body = $('#zzRoamBody');
    if (body) body.style.transform = `scaleX(${r.dir}) rotate(${(r.rot || 0).toFixed(1)}deg)`;
  }

  function roamPick(now) {
    const r = zs.roam;
    roamMeasure();
    let target = 24 + Math.random() * Math.max(1, r.w - 48);
    if (Math.abs(target - r.x) < 140) target = r.x < r.w / 2 ? r.w - 24 : 24;
    r.target = target;
    r.dir = target >= r.x ? 1 : -1;
    r.speed = 44 + Math.random() * 30;
    r.walking = true;
    r.idleUntil = 0;
    r.last = now;
  }

  function roamLoop() {
    const now = performance.now();
    const r = zs.roam;
    const dt = Math.min(0.05, Math.max(0.001, (now - (r.last || now)) / 1000));
    if (!zs.hidden) {
      if (r.dragging) {
        // 손으로 잡고 움직이는 중
      } else if (r.thrown) {
        roamMeasure();
        r.vy += 2200 * dt;
        r.x += r.vx * dt;
        r.y += r.vy * dt;
        r.rot = (r.rot || 0) + (r.spin || 0) * dt;
        // 좌우 벽 충돌
        if (r.x <= 8) {
          r.x = 8;
          r.vx = Math.abs(r.vx) * 0.68;
          r.dir = 1;
          r.spin = -(r.spin || 240) * 0.7;
        } else if (r.x >= r.w) {
          r.x = r.w;
          r.vx = -Math.abs(r.vx) * 0.68;
          r.dir = -1;
          r.spin = -(r.spin || 240) * 0.7;
        }
        // 천장 충돌
        const topLim = -Math.max(120, window.innerHeight - 130);
        if (r.y <= topLim) {
          r.y = topLim;
          r.vy = Math.abs(r.vy) * 0.62;
        }
        // 바닥 착지·튕김·넘어짐
        if (r.y >= 0) {
          r.y = 0;
          if (Math.abs(r.vy) > 190) {
            r.vy = -Math.abs(r.vy) * 0.42;
            r.vx *= 0.72;
            r.spin *= 0.55;
          } else {
            r.thrown = false;
            r.vx = 0;
            r.vy = 0;
            r.walking = false;
            r.fallUntil = now + 850;
            r.rot = (r.dir || 1) * 78;
            r.idleUntil = now + 1800;
          }
        }
        roamPlace();
      } else if (r.fallUntil) {
        if (now >= r.fallUntil) {
          r.fallUntil = 0;
          r.rot = 0;
          roamPlace();
        }
      } else if (!r.walking) {
        if (!r.idleUntil) r.idleUntil = now + 1200 + Math.random() * 2000;
        else if (now >= r.idleUntil) roamPick(now);
      } else {
        const step = r.speed * dt;
        const dist = r.target - r.x;
        if (Math.abs(dist) <= step) {
          r.x = r.target;
          r.walking = false;
          r.idleUntil = now + 1800 + Math.random() * 3800;
          roamPlace();
        } else {
          r.x += Math.sign(dist) * step;
          roamPlace();
        }
      }
    }
    r.last = now;
    requestAnimationFrame(roamLoop);
  }

  function celebrate() {
    const card = $('#zzCard');
    zs.cheerUntil = Date.now() + 3200;
    if (card) {
      card.classList.remove('levelup');
      void card.offsetWidth;
      card.classList.add('levelup');
      const burst = document.createElement('div');
      burst.className = 'zz-burst';
      burst.innerHTML = Array.from({ length: 14 }, (_, i) =>
        `<i style="--i:${i};--d:${(i % 5) * 0.09}s"></i>`).join('');
      card.appendChild(burst);
      setTimeout(() => burst.remove(), 2800);
      setTimeout(() => card.classList.remove('levelup'), 3400);
    }
    beep();
  }

  /* ── 화면 ───────────────────────────────────────────────────── */
  function render(compare) {
    if (!zs.manifest) return;
    const before = zs.level;
    const entries = monthEntries();
    const units = unitsOf(entries);
    const level = levelOf(units);
    zs.level = level;
    const lv = zs.manifest.levels[level] || { label: '기본 짱구' };
    const show = zs.preview != null ? zs.preview : level;
    const showLv = zs.manifest.levels[show] || lv;

    const set = (id, text) => { const el = $('#' + id); if (el) el.textContent = text; };
    set('zzLevel', `Lv.${show}${zs.preview != null ? ' (미리보기)' : ''} · ${showLv.label}`);
    set('zzUnits', String(Math.round(units * 10) / 10));
    set('zzCount', String(entries.length));
    set('zzAmount', (entries.length * AMOUNT).toLocaleString('ko-KR'));
    const bar = $('#zzBar');
    if (bar) bar.style.width = Math.min(100, Math.round(units / LIMIT * 100)) + '%';
    const bubble = $('#zzBubble');
    if (bubble) {
      bubble.textContent = entries.length
        ? `이번 달 ${entries.length}건 · 환산 ${Math.round(units * 10) / 10}개`
        : '이번 달 계약을 등록하면 짱구가 자랍니다';
    }
    const tip = $('#zzRoamMeta');
    if (tip) tip.textContent = `Lv.${show} · ${showLv.label} · 이번 달 계약 ${entries.length}건`;
    renderList(entries);
    renderSales(units, entries);
    fillPreview();
    if (compare && level > before) {
      celebrate();
      App.toast(`짱구 Lv.${level} · ${lv.label} 로 성장했습니다!`, false);
    }
    tick();
  }

  function renderList(entries) {
    const box = $('#zzList');
    if (!box) return;
    box.innerHTML = entries.length ? entries.map(e => `
      <div class="zz-row">
        <b>${esc(e.name)}</b>
        <span>${Number(e.months)}개월 · ${esc((e.day || '').slice(5).replace('-', '.'))}</span>
        <button type="button" data-del="${esc(e.key)}|${esc(e.day)}" title="계약 취소">✕</button>
      </div>`).join('') : '<div class="empty small">이번 달 계약이 없습니다. 위에서 등록하세요.</div>';
    $$('#zzList [data-del]').forEach(b => b.onclick = () => {
      const [k, day] = b.dataset.del.split('|');
      if (!confirm('이 계약 기록을 취소할까요? (원본 메모는 바뀌지 않습니다)')) return;
      ledger.remove({ key: k, day });
    });
  }

  function renderSales(units, entries) {
    const target = Number(localStorage.getItem('bonjil-monthly-sales-target') || 10000000);
    const actual = entries.length * AMOUNT;
    const pct = target > 0 ? Math.min(100, Math.round(actual / target * 100)) : 0;
    const set = (id, text) => { const el = $('#' + id); if (el) el.textContent = text; };
    set('salesActual', actual.toLocaleString('ko-KR') + '원');
    set('salesTargetText', '/ ' + target.toLocaleString('ko-KR') + '원');
    set('salesPct', pct + '%');
    set('salesTargetText2', target.toLocaleString('ko-KR'));
    const bar = $('#salesBar');
    if (bar) bar.style.width = pct + '%';
    const input = $('#salesTarget');
    if (input && document.activeElement !== input) input.value = String(Math.round(target / 10000));
  }

  function fillPreview() {
    const sel = $('#zzPreview');
    if (!sel || !zs.manifest) return;
    if (sel.options.length > 1) return;
    sel.innerHTML = '<option value="">단계 미리보기</option>' +
      zs.manifest.levels.map(l => `<option value="${l.level}">Lv.${l.level} · ${esc(l.label)}</option>`).join('');
  }

  function applyHidden(hidden, quiet) {
    zs.hidden = hidden;
    const char = $('#zzSpriteBtn');
    if (char) char.classList.toggle('zz-hidden', hidden);
    const card = $('#zzCard');
    if (card) card.classList.remove('zz-hidden');
    const btn = $('#zzHide');
    if (btn) {
      btn.classList.toggle('off', hidden);
      btn.setAttribute('aria-pressed', String(hidden));
      const label = btn.querySelector('.zz-label');
      if (label) label.textContent = hidden ? '캐릭터 보이기' : '캐릭터 숨기기';
    }
    try { localStorage.setItem('bonjil-knight-hidden', hidden ? '1' : '0'); } catch (e) { }
    if (!quiet) App.toast(hidden ? '짱구를 숨겼습니다. 상단 [캐릭터 보이기]로 다시 켤 수 있습니다.' : '짱구를 다시 보여줍니다.');
  }

  /* ── 짱구 비서 모달 ─────────────────────────────────────────── */
  function openSecretary(client) {
    const modal = $('#zzModal');
    if (!modal) return;
    modal.classList.remove('hidden');
    if (client) {
      const req = $('#zrRequest');
      if (req && !req.value.trim()) req.value = `${client.name} 대표님께 보낼 답장을 정중하게.`;
    }
    setTimeout(() => { const r = $('#zrReceived'); if (r) r.focus(); }, 80);
  }
  function closeSecretary() { const m = $('#zzModal'); if (m) m.classList.add('hidden'); }

  async function zzReply(kind) {
    const received = ($('#zrReceived') || {}).value || '';
    const request = ($('#zrRequest') || {}).value || '';
    const out = $('#zrOut');
    if (kind === 'paste') {
      const text = ($('#zrPaste') || {}).value || '';
      if (!text.trim()) return App.toast('붙여넣은 답장이 없습니다.', true);
      try {
        const d = await App.api('/api/reply/paste', { method: 'POST', body: { text } });
        out.value = d.result.answer || '';
        $('#zrChars').textContent = `${out.value.length}자`;
        $('#zrMeta').textContent = '붙여넣기';
        return;
      } catch (e) { return App.toast(e.message, true); }
    }
    if (kind === 'prompt') {
      try {
        const d = await App.api('/api/reply/prompt', { method: 'POST', body: { received, request } });
        return App.copy(d.prompt, '프롬프트를 복사했습니다. Claude·ChatGPT에 붙여넣고 결과를 아래 칸에 넣으세요.');
      } catch (e) { return App.toast(e.message, true); }
    }
    const btn = $('#zrRun');
    const label = btn ? btn.textContent : '';
    if (btn) { btn.disabled = true; btn.textContent = '작성 중…'; }
    try {
      const d = await App.api('/api/reply/ai', { method: 'POST', body: { received, request } });
      out.value = d.result.answer || '';
      $('#zrChars').textContent = `${out.value.length}자`;
      $('#zrMeta').textContent = (d.result.engine === 'gemini' ? 'Gemini' : '붙여넣기') + ' · 방금';
      const warns = d.result.warnings || [];
      const box = $('#zrWarn');
      if (warns.length) { box.classList.remove('hidden'); box.innerHTML = '<b>확인해 주세요</b><ul>' + warns.map(w => `<li>${esc(w)}</li>`).join('') + '</ul>'; }
      else box.classList.add('hidden');
      App.toast('답장 초안을 만들었습니다.');
    } catch (e) { App.toast(e.message, true); }
    finally { if (btn) { btn.disabled = false; btn.textContent = label; } }
  }

  /* ── 소리 ──────────────────────────────────────────────────── */
  function beep(times) {
    try {
      const Ctx = window.AudioContext || window.webkitAudioContext;
      if (!Ctx) return;
      const ctx = new Ctx();
      const n = times || 2;
      for (let i = 0; i < n; i++) {
        const o = ctx.createOscillator(), g = ctx.createGain();
        o.type = 'sine'; o.frequency.value = i === 0 ? 880 : 1180;
        g.gain.value = 0.0001;
        o.connect(g); g.connect(ctx.destination);
        const t = ctx.currentTime + i * 0.22;
        g.gain.exponentialRampToValueAtTime(0.12, t + 0.02);
        g.gain.exponentialRampToValueAtTime(0.0001, t + 0.2);
        o.start(t); o.stop(t + 0.22);
      }
      setTimeout(() => ctx.close(), 800);
    } catch (e) { }
  }
  App.beep = beep;

  /* ── 이벤트 ────────────────────────────────────────────────── */
  function bind() {
    const add = $('#zzAdd');
    if (add) add.onclick = () => {
      const name = ($('#zzName').value || '').trim();
      if (!name) return App.toast('업체명을 넣어 주세요.', true);
      const months = Number(($('#zzMonths') || {}).value || 6);
      const client = Object.values(state.clients || {}).find(c => c.name === name);
      const res = ledger.add({ name, months, id: client ? client.id : name, manager: client ? client.manager : '' });
      if (res.duplicate) return App.toast('이번 달에 이미 등록된 업체입니다.', true);
      if (!res.ok) return;
      $('#zzName').value = '';
      App.toast(`${name} · ${months}개월 계약을 등록했습니다.`);
    };
    const sp = $('#zzSpriteBtn');
    if (sp) {
      let drag = null;
      sp.addEventListener('pointerdown', e => {
        if (e.button !== 0) return;
        const r = zs.roam;
        drag = {
          id: e.pointerId, sx: e.clientX, sy: e.clientY,
          ox: r.x, oy: r.y || 0, moved: false,
          pts: [{ x: e.clientX, y: e.clientY, t: performance.now() }],
        };
        sp.setPointerCapture(e.pointerId);
      });
      sp.addEventListener('pointermove', e => {
        if (!drag || e.pointerId !== drag.id) return;
        const dx = e.clientX - drag.sx, dy = e.clientY - drag.sy;
        if (!drag.moved && Math.hypot(dx, dy) > 7) {
          drag.moved = true;
          zs.roam.dragging = true;
          zs.roam.thrown = false;
          zs.roam.walking = false;
          zs.roam.fallUntil = 0;
          zs.roam.rot = 0;
        }
        if (drag.moved) {
          roamMeasure();
          zs.roam.x = Math.min(Math.max(8, drag.ox + dx), zs.roam.w);
          zs.roam.y = Math.min(0, Math.max(-(window.innerHeight - 130), drag.oy + dy));
          if (Math.abs(dx) > 4) zs.roam.dir = dx >= 0 ? 1 : -1;
          roamPlace();
          const now = performance.now();
          drag.pts.push({ x: e.clientX, y: e.clientY, t: now });
          if (drag.pts.length > 6) drag.pts.shift();
        }
      });
      const endDrag = e => {
        if (!drag || e.pointerId !== drag.id) return;
        const wasMoved = drag.moved;
        const pts = drag.pts;
        drag = null;
        zs.roam.dragging = false;
        if (!wasMoved) { openSecretary(); return; }
        const first = pts[0], last = pts[pts.length - 1];
        const dt = Math.max(0.016, (last.t - first.t) / 1000);
        const clamp = (v, m) => Math.max(-m, Math.min(m, v));
        const vx = clamp((last.x - first.x) / dt, 1500);
        const vy = clamp((last.y - first.y) / dt, 1500);
        if (Math.hypot(vx, vy) > 120 || (zs.roam.y || 0) < -6) {
          zs.roam.thrown = true;
          zs.roam.vx = vx;
          zs.roam.vy = vy;
          zs.roam.spin = (vx >= 0 ? 1 : -1) * Math.min(540, Math.max(180, Math.abs(vx) * 0.45));
          zs.roam.last = performance.now();
        } else {
          zs.roam.y = 0;
          zs.roam.rot = 0;
          roamPlace();
        }
      };
      sp.addEventListener('pointerup', endDrag);
      sp.addEventListener('pointercancel', endDrag);
      sp.onkeydown = e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); openSecretary(); } };
    }
    const open = $('#zzOpen');
    if (open) open.onclick = () => openSecretary();
    const hide = $('#zzHide');
    if (hide) hide.onclick = () => applyHidden(!zs.hidden);
    const hideMini = $('#zzHideMini');
    if (hideMini) hideMini.onclick = () => applyHidden(true);
    const prev = $('#zzPreview');
    if (prev) prev.onchange = () => {
      zs.preview = prev.value === '' ? null : Number(prev.value);
      try {
        if (zs.preview == null) localStorage.removeItem('bonjil-zz-preview');
        else localStorage.setItem('bonjil-zz-preview', String(zs.preview));
      } catch (e) { }
      render(false);
    };
    const test = $('#zzTest');
    if (test) test.onclick = () => {
      zs.preview = zs.preview == null ? Math.min(12, zs.level + 1) : (zs.preview + 1) % 13;
      if (prev) prev.value = String(zs.preview);
      try { localStorage.setItem('bonjil-zz-preview', String(zs.preview)); } catch (e) { }
      render(false);
      celebrate();
      App.toast(`미리보기 Lv.${zs.preview} · ${(zs.manifest.levels[zs.preview] || {}).label || ''}`);
    };
    const qz = $('#quickZz');
    if (qz) qz.onclick = () => openSecretary();
    const sales = $('#salesTarget');
    if (sales) sales.onchange = () => {
      const v = Math.max(0, Number(sales.value || 0)) * 10000;
      try { localStorage.setItem('bonjil-monthly-sales-target', String(v)); } catch (e) { }
      render(false);
    };
    $$('#goalMode button').forEach(b => b.onclick = () => {
      const salesMode = b.dataset.goal === 'sales';
      $$('#goalMode button').forEach(x => x.classList.toggle('on', x === b));
      $('#goalCallView').classList.toggle('hidden', salesMode);
      $('#goalSalesView').classList.toggle('hidden', !salesMode);
      try { localStorage.setItem('bonjil-goal-mode', b.dataset.goal); } catch (e) { }
    });
    // 모달
    $$('#zzModal [data-close]').forEach(b => b.onclick = closeSecretary);
    const modal = $('#zzModal');
    if (modal) modal.addEventListener('click', e => { if (e.target.id === 'zzModal') closeSecretary(); });
    if ($('#zrRun')) $('#zrRun').onclick = () => zzReply('ai');
    if ($('#zrPrompt')) $('#zrPrompt').onclick = () => zzReply('prompt');
    if ($('#zrUsePaste')) $('#zrUsePaste').onclick = () => zzReply('paste');
    if ($('#zrCopy')) $('#zrCopy').onclick = () => {
      const t = ($('#zrOut').value || '').trim();
      if (!t) return App.toast('복사할 답장이 없습니다.', true);
      App.copy(t, '답장을 복사했습니다. 카톡에 붙여넣으세요.');
    };
    if ($('#zrOut')) $('#zrOut').addEventListener('input', () => { $('#zrChars').textContent = `${$('#zrOut').value.length}자`; });
    // 저장된 숨김 · 목표 모드
    let hidden = false;
    try { hidden = localStorage.getItem('bonjil-knight-hidden') === '1'; } catch (e) { }
    applyHidden(hidden, true);
    let mode = 'call';
    try { mode = localStorage.getItem('bonjil-goal-mode') || 'call'; } catch (e) { }
    const gb = $(`#goalMode button[data-goal="${mode}"]`);
    if (gb) gb.click();
  }

  async function boot() {
    await loadManifest();
    zs.loaded = true;
    try {
      const sp = localStorage.getItem('bonjil-zz-preview');
      if (sp !== null && sp !== '') zs.preview = Number(sp);
    } catch (e) { }
    fillPreview();
    if (zs.preview != null && $('#zzPreview')) $('#zzPreview').value = String(zs.preview);
    render(false);
    roamMeasure();
    zs.roam.x = Math.min(zs.roam.w, Math.max(24, Math.round(window.innerWidth * 0.62)));
    roamPlace();
    window.addEventListener('resize', () => { roamMeasure(); roamPlace(); });
    clearInterval(zs.timer);
    zs.timer = setInterval(tick, 160);
    requestAnimationFrame(roamLoop);
  }

  App.zz = { open: openSecretary, close: closeSecretary, render, ledger, celebrate, beep };
  document.addEventListener('DOMContentLoaded', () => { bind(); boot(); });
})();
