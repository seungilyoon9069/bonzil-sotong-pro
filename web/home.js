/* ─────────────────────────────────────────────────────────────
   home.js — 통화 큐 대시보드 · 업체 드로어
   ───────────────────────────────────────────────────────────── */
(function () {
  'use strict';
  const App = window.App, $ = App.$, $$ = App.$$, MC = window.MemoCore;
  const U = App.util, esc = U.escapeHtml;
  const state = App.state;

  const FILTER_META = {
    today: { title: '오늘 통화약속', hint: '오늘 발표 +3영업일 · 재통 예약' },
    late: { title: '밀린 발표', hint: '지난 발표 중 아직 기록이 없는 업체' },
    decision: { title: '★ 결정업체', hint: '계약·진행이 확정된 업체' },
    signal: { title: '추천 · 주요업체', hint: '통화 메모에 계약·조건·회신 의사가 보이는 곳' },
  };

  function data() { return state.data || { rows: [], clients: {}, notes: {} }; }
  // 큐에는 발표(+3영업일) 행과 재통 행이 모두 필요하다. analyze() 의 rows 전체를 쓴다.
  function rows() { return (data().rows || []); }
  function callRows() { return (data().rows || []).filter(r => !r.kind); }
  function annRows() { return (data().rows || []).filter(r => r.kind === 'announcement'); }
  function clientOf(row) { return state.clients[MC.clientKey(row)] || null; }
  function isDone(row) { return App.isDoneRow(row); }
  function dayOf(row) { return row.day || ''; }
  function timeOf(row) { return row.time || ''; }

  function rowSort(a, b) {
    const ta = a.time || '99:99', tb = b.time || '99:99';
    if (ta !== tb) return ta.localeCompare(tb);
    return String(a.name || '').localeCompare(String(b.name || ''), 'ko');
  }

  /* ── 큐 만들기 ───────────────────────────────────────────── */
  function itemsFor(filter, sub) {
    const today = state.today;
    if (filter === 'today') {
      const byKey = new Map();
      rows().filter(r => dayOf(r) === today).sort(rowSort).forEach(r => {
        const key = MC.clientKey(r);
        const prev = byKey.get(key);
        if (!prev) { byKey.set(key, r); return; }
        // 같은 업체에 발표 행과 재통 행이 겹치면 시간이 있는 쪽을 대표로 쓴다.
        if (!prev.time && r.time) byKey.set(key, r);
        else if (prev.kind === 'announcement' && r.kind !== 'announcement' && !prev.time) byKey.set(key, r);
      });
      return [...byKey.entries()].map(([key, r]) => ({ key, row: r, client: clientOf(r), type: r.kind === 'announcement' ? 'ann' : 'cb' }));
    }
    if (filter === 'late') {
      if (sub === 'followup') return followupItems();
      const cut = U.addDays(today, -6);
      const seen = new Set();
      const list = [];
      rows().filter(r => dayOf(r) && dayOf(r) < today && !isDone(r))
        .filter(r => sub === 'over7' ? dayOf(r) < cut : dayOf(r) >= cut)
        .sort((a, b) => dayOf(a).localeCompare(dayOf(b)) || rowSort(a, b))
        .forEach(r => {
          const key = MC.clientKey(r);
          if (seen.has(key)) return;
          seen.add(key);
          list.push({ key, row: r, client: clientOf(r), type: r.kind === 'announcement' ? 'ann' : 'cb', late: U.daysBetween(dayOf(r), today) });
        });
      return list;
    }
    if (filter === 'decision') {
      const seen = new Set();
      const contracted = c => !!(App.zz && App.zz.ledger && App.zz.ledger.month().some(e => e.key === MC.clientKey(c)));
      return Object.values(state.clients || {}).filter(c => {
        if (c.decision !== true || contracted(c)) return false;
        const nm = String(c.name || '').replace(/\s+/g, '').toLowerCase() || MC.clientKey(c);
        if (seen.has(nm)) return false;
        seen.add(nm);
        return true;
      }).map(c => {
        const r = rows().filter(x => MC.clientKey(x) === MC.clientKey(c)).sort((a, b) => (b.day || '').localeCompare(a.day || ''))[0];
        return { key: MC.clientKey(c), row: r || null, client: c, type: 'dec' };
      }).sort((a, b) => String(b.row ? b.row.day : '').localeCompare(String(a.row ? a.row.day : '')));
    }
    if (filter === 'signal') {
      const pri = prioritySet();
      return Object.values(state.clients || {}).filter(c => !c.decision && !c.excluded && !isXVendor(c) && (MC.signal(c) || pri.has(MC.clientKey(c)))).map(c => {
        const sig = MC.signal(c);
        const cRows = rows().filter(x => MC.clientKey(x) === MC.clientKey(c));
        const r = cRows.find(x => dayOf(x) === today && x.kind !== 'announcement')
          || cRows.find(x => dayOf(x) === today)
          || cRows.sort((a, b) => (b.day || '').localeCompare(a.day || ''))[0];
        return { key: MC.clientKey(c), row: r || null, client: c, type: 'sig', reason: sig ? sig.reason : '주요업체' };
      }).sort((a, b) => String(b.row ? b.row.day : '').localeCompare(String(a.row ? a.row.day : '')));
    }
    return [];
  }

  function followupItems() {
    const out = [];
    const annMap = new Map();
    annRows().forEach(r => {
      const d = (r.line || '').match(/^(\d{4}-\d{2}-\d{2}) 발표/);
      if (d) annMap.set(MC.clientKey(r), d[1]);
    });
    Object.values(state.clients || {}).filter(c => App.pendingFollowup(c)).forEach(c => {
      const latest = App.pendingFollowup(c);
      out.push({ key: MC.clientKey(c), row: null, client: c, type: 'follow', follow: latest, day: latest.day });
    });
    return out.sort((a, b) => String(annMap.get(b.key) || '').localeCompare(String(annMap.get(a.key) || '')) || a.client.name.localeCompare(b.client.name, 'ko'));
  }

  function allSearchItems() {
    const latestRowByKey = new Map();
    rows().forEach(r => {
      const k = MC.clientKey(r);
      const prev = latestRowByKey.get(k);
      if (!prev || String(r.day || '').localeCompare(String(prev.day || '')) > 0) {
        latestRowByKey.set(k, r);
      }
    });
    return Object.values(state.clients || {})
      .map(c => {
        const key = MC.clientKey(c);
        return { key, row: latestRowByKey.get(key) || null, client: c, type: 'search' };
      })
      .sort((a, b) => String((b.row && b.row.day) || '').localeCompare(String((a.row && a.row.day) || '')) || String((a.client && a.client.name) || '').localeCompare(String((b.client && b.client.name) || ''), 'ko'));
  }

  function activeQueueList() {
    const q = (state.search || '').trim();
    const base = q ? allSearchItems() : itemsFor(state.filter, state.sub);
    return applyLocal(base);
  }

  function applyLocal(list) {
    const q = (state.search || '').trim().toLowerCase().replace(/\s+/g, '');
    const qDigits = q.replace(/-/g, '');
    return list.filter(it => {
      const c = it.client || {};
      const r = it.row || {};
      if (state.region && App.regionOf(c) !== state.region) return false;
      if (!q && state.onlyUndone) {
        if (it.type === 'follow' || it.type === 'dec' || it.type === 'sig' || it.type === 'search') { /* 항상 표시 */ }
        else if (isDone(r)) return false;
      }
      if (!q) return true;
      const phoneDigits = String(c.phone || '').replace(/\D/g, '');
      const hay = [c.name, r.name, c.manager, r.manager, c.address, c.phone, c.place, phoneDigits].join(' ').toLowerCase().replace(/\s+/g, '');
      return hay.includes(q) || (qDigits && hay.includes(qDigits));
    });
  }

  function counts() {
    const today = state.today;
    const todayItems = itemsFor('today');
    const week7 = itemsFor('late', 'week7').length;
    const over7 = itemsFor('late', 'over7').length;
    const decSeen = new Set();
    const contracted = c => !!(App.zz && App.zz.ledger && App.zz.ledger.month().some(e => e.key === MC.clientKey(c)));
    const decision = Object.values(state.clients || {}).filter(c => {
      if (c.decision !== true || contracted(c)) return false;
      const nm = String(c.name || '').replace(/\s+/g, '').toLowerCase() || MC.clientKey(c);
      if (decSeen.has(nm)) return false;
      decSeen.add(nm);
      return true;
    }).length;
    const pri = prioritySet();
    const signal = Object.values(state.clients || {}).filter(c => !c.decision && !c.excluded && !isXVendor(c) && (MC.signal(c) || pri.has(MC.clientKey(c)))).length;
    return {
      today: todayItems.length,
      todayAnn: todayItems.filter(i => i.type === 'ann').length,
      late: week7 + over7,
      week7, over7,
      followup: followupItems().length,
      decision, signal,
    };
  }

  /* ── 렌더 ────────────────────────────────────────────────── */
  function render() {
    if (state.tab !== 'home') return;
    renderKpis();
    renderChips();
    renderCareDue();
    renderQueue();
    renderSide();
    renderRegions();
    if (window.App.zz) App.zz.render(false);
    if (state.drawerKey) renderDrawer();
  }

  /* ── 오늘 신규 등록 · 오늘 발표 칩 ─────────────────────────── */
  function todayNewItems() {
    return Object.values(state.clients || {})
      .filter(c => (c.registeredOn || c.kStart) === state.today)
      .map(c => ({ key: MC.clientKey(c), row: null, client: c, type: 'new' }));
  }

  function todayAnnItems() {
    const anns = [];
    const seen = new Set();
    rows().filter(r => r.kind === 'announcement' && r.announcedOn === state.today).forEach(r => {
      const key = MC.clientKey(r);
      if (seen.has(key)) return;
      seen.add(key);
      const c = clientOf(r);
      if (c) anns.push({ key, row: r, client: c, type: 'ann' });
    });
    return anns;
  }

  /* ── 금일 관리 리포트 발송 업체 ───────────────────────────────
     계약 완료(계약 원장)에 기록한 계약일을 기준으로, 한 달 뒤부터 매달 같은 날짜에
     그 업체의 정기 관리 리포트를 보낸다. 오늘 도래한 업체를 홈 화면 맨 위에 모아 보여 준다. */
  const CARE_SENT_PREFIX = 'bonjil-care-sent:';
  function careSentKey() { return CARE_SENT_PREFIX + (state.memo && state.memo.path ? state.memo.path : 'default'); }
  function syncUiStateToServer(patch) {
    try {
      fetch('/api/ui-state', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ state: patch }),
      }).catch(() => {});
    } catch (e) { }
  }
  App.syncUiStateToServer = syncUiStateToServer;

  let _uiSyncDone = false;
  async function syncUiStateInit(force) {
    if (_uiSyncDone && !force) return;
    _uiSyncDone = true;
    try {
      const res = await fetch('/api/ui-state');
      const j = await res.json();
      const srv = (j && j.ok && j.state) || {};
      const patch = {};
      let changed = false;

      const localInf = localStorage.getItem(INFORM_KEY) || '';
      if (localInf && localInf !== INFORM_DEFAULT && (!srv.inform || localInf.length >= srv.inform.length)) {
        if (localInf !== srv.inform) patch.inform = localInf;
      } else if (srv.inform && localInf !== srv.inform) {
        localStorage.setItem(INFORM_KEY, srv.inform);
        const f = $('#informText'); if (f) f.value = srv.inform;
        const cf = $('#calInformText'); if (cf) cf.value = srv.inform;
      }

      const SUB_KEY_N = 'bonjil-inform-sub:pro';
      const localSub = localStorage.getItem(SUB_KEY_N) || '';
      if (localSub && (!srv.sub_inform || localSub.length >= srv.sub_inform.length)) {
        if (localSub !== srv.sub_inform) patch.sub_inform = localSub;
      } else if (srv.sub_inform && localSub !== srv.sub_inform) {
        localStorage.setItem(SUB_KEY_N, srv.sub_inform);
        const sf = $('#informSubText'); if (sf) sf.value = srv.sub_inform;
        const csf = $('#calInformSubText'); if (csf) csf.value = srv.sub_inform;
      }

      const pk = priorityKey();
      let localPri = [];
      try { localPri = JSON.parse(localStorage.getItem(pk) || '[]') || []; } catch (e) { localPri = []; }
      // state.memo.path 로드 전/후를 모두 커버하기 위해 모든 bonjil-priority:* 키 중 가장 큰 목록도 확인
      for (let i = 0; i < localStorage.length; i++) {
        const k = localStorage.key(i) || '';
        if (k.startsWith('bonjil-priority:')) {
          try {
            const arr = JSON.parse(localStorage.getItem(k) || '[]') || [];
            if (Array.isArray(arr) && arr.length > localPri.length) localPri = arr;
          } catch (e) { }
        }
      }
      const srvPri = Array.isArray(srv.priority) ? srv.priority : [];
      if (localPri.length > srvPri.length) {
        patch.priority = localPri;
        try { localStorage.setItem(pk, JSON.stringify(localPri)); } catch (e) { }
        changed = true;
      } else if (srvPri.length > localPri.length) {
        localStorage.setItem(pk, JSON.stringify(srvPri));
        changed = true;
      }

      const ck = careSentKey();
      const localCare = JSON.parse(localStorage.getItem(ck) || '{}');
      if (Object.keys(localCare).length > 0 && !srv.care_sent) {
        patch.care_sent = localCare;
      } else if (Object.keys(localCare).length === 0 && srv.care_sent && typeof srv.care_sent === 'object') {
        localStorage.setItem(ck, JSON.stringify(srv.care_sent));
        changed = true;
      }

      // x_vendors (✕ 제외 표시 업체 — 모든 파일·서버 영구 보관)
      const xk = xKey();
      const allXSet = new Set(Array.isArray(srv.x_vendors) ? srv.x_vendors : []);
      for (let i = 0; i < localStorage.length; i++) {
        const k = localStorage.key(i) || '';
        if (k.startsWith('bonjil-x-vendors:')) {
          try {
            const arr = JSON.parse(localStorage.getItem(k) || '[]') || [];
            if (Array.isArray(arr)) arr.forEach(x => { if (x) allXSet.add(x); });
          } catch (e) { }
        }
      }
      const mergedX = [...allXSet];
      try {
        localStorage.setItem(xk, JSON.stringify(mergedX));
        localStorage.setItem('bonjil-x-vendors:global', JSON.stringify(mergedX));
      } catch (e) { }
      if (!srv.x_vendors || mergedX.length !== srv.x_vendors.length) {
        patch.x_vendors = mergedX;
        changed = true;
      }

      // done_days (달력 날짜별 확인 완료 — 모든 파일·서버 영구 보관)
      const ddk = 'bonjil-cal-done-days:' + ((state.memo && state.memo.path) || 'default');
      const allDoneSet = new Set(Array.isArray(srv.done_days) ? srv.done_days : []);
      for (let i = 0; i < localStorage.length; i++) {
        const k = localStorage.key(i) || '';
        if (k.startsWith('bonjil-cal-done-days:')) {
          try {
            const arr = JSON.parse(localStorage.getItem(k) || '[]') || [];
            if (Array.isArray(arr)) arr.forEach(d => { if (d) allDoneSet.add(d); });
          } catch (e) { }
        }
      }
      const mergedDone = [...allDoneSet];
      try {
        localStorage.setItem(ddk, JSON.stringify(mergedDone));
        localStorage.setItem('bonjil-cal-done-days:global', JSON.stringify(mergedDone));
      } catch (e) { }
      if (!srv.done_days || mergedDone.length !== srv.done_days.length) {
        patch.done_days = mergedDone;
        changed = true;
      }

      if (Object.keys(patch).length > 0) syncUiStateToServer(patch);
      if (changed) {
        render();
        if (state.pages.calendar && state.pages.calendar.refresh) state.pages.calendar.refresh();
      }
    } catch (e) { }
  }

  function careSentMap() {
    try { return JSON.parse(localStorage.getItem(careSentKey()) || '{}') || {}; } catch (e) { return {}; }
  }
  function writeCareSent(map) {
    try { localStorage.setItem(careSentKey(), JSON.stringify(map)); syncUiStateToServer({ care_sent: map }); return true; }
    catch (e) { App.toast('이 PC에 발송 기록을 저장할 수 없습니다.', true); return false; }
  }
  function daysInMonth(y, m) { return new Date(y, m, 0).getDate(); }
  function isoOf(y, m, d) { return `${y}-${String(m).padStart(2, '0')}-${String(d).padStart(2, '0')}`; }

  // 계약일(YYYY-MM-DD)의 n개월차가 오늘과 같은지 → 같으면 n, 아니면 0
  function careDueMonth(contractDay, today) {
    if (!/^\d{4}-\d{2}-\d{2}$/.test(contractDay || '') || !/^\d{4}-\d{2}-\d{2}$/.test(today || '')) return 0;
    const cy = +contractDay.slice(0, 4), cm = +contractDay.slice(5, 7), cd = +contractDay.slice(8, 10);
    const ty = +today.slice(0, 4), tm = +today.slice(5, 7), td = +today.slice(8, 10);
    const months = (ty - cy) * 12 + (tm - cm);
    if (months < 1) return 0;                       // 계약 당일은 제외하고 한 달 뒤부터
    const dueDay = Math.min(cd, daysInMonth(ty, tm));  // 31일 계약 → 그 달 말일
    return td === dueDay ? months : 0;
  }

  // 오늘 이후 가장 가까운 도래일
  function careNextDue(contractDay, today) {
    if (!/^\d{4}-\d{2}-\d{2}$/.test(contractDay || '') || !/^\d{4}-\d{2}-\d{2}$/.test(today || '')) return '';
    const cd = +contractDay.slice(8, 10);
    const ty = +today.slice(0, 4), tm = +today.slice(5, 7);
    for (let k = 0; k < 36; k++) {
      const y = ty + Math.floor((tm - 1 + k) / 12), m = ((tm - 1 + k) % 12) + 1;
      const due = isoOf(y, m, Math.min(cd, daysInMonth(y, m)));
      if (due > contractDay && due >= today) return due;
    }
    return '';
  }

  // 같은 업체가 여러 번 계약했으면 가장 최근 계약일만 쓴다.
  function latestContracts() {
    const map = new Map();
    if (!App.zz || !App.zz.ledger) return map;
    (App.zz.ledger.all() || []).forEach(e => {
      const day = String(e.day || (e.month ? e.month + '-01' : '')).slice(0, 10);
      if (!/^\d{4}-\d{2}-\d{2}$/.test(day) || !e.name) return;
      const k = e.key || e.name;
      const prev = map.get(k);
      if (!prev || day > prev.day) map.set(k, Object.assign({}, e, { day }));
    });
    return map;
  }

  let careDueCache = [];

  function careDueState() {
    const today = state.today || '';
    const sent = careSentMap();
    const due = [];
    const upcoming = [];
    latestContracts().forEach(e => {
      const months = careDueMonth(e.day, today);
      if (months) {
        const client = state.clients[e.key] || Object.values(state.clients || {}).find(c => c.name === e.name) || null;
        due.push({ key: e.key, name: e.name, day: e.day, months, client, sentAt: sent[e.key + '|' + today] || '' });
      }
      const nd = careNextDue(e.day, today);
      if (nd) upcoming.push({ name: e.name, date: nd });
    });
    due.sort((a, b) => a.months - b.months || String(a.name).localeCompare(String(b.name), 'ko'));
    upcoming.sort((a, b) => a.date.localeCompare(b.date));
    return { due, next: upcoming[0] || null, today };
  }

  function renderCareDue() {
    const box = $('#careDueList');
    if (!box) return;
    const { due, next, today } = careDueState();
    careDueCache = due;
    const todo = due.filter(x => !x.sentAt);
    $('#careDueCount').textContent = String(todo.length);
    const nextEl = $('#careDueNext');
    if (nextEl) {
      if (next) {
        const dd = U.daysBetween(today, next.date);
        nextEl.textContent = `다음 발송 ${next.date.slice(5).replace('-', '.')} · ${next.name}${dd > 0 ? ' · D-' + dd : ' · 오늘'}`;
      } else {
        nextEl.textContent = '';
      }
    }
    if (!due.length) {
      box.innerHTML = '<div class="care-due-empty">오늘 발송할 관리 리포트가 없습니다.</div>';
      return;
    }
    box.innerHTML = due.map(x => `
      <div class="care-due-row${x.sentAt ? ' done' : ''}">
        <div class="cd-main">
          <b>${esc(x.name)}</b>
          <span class="cd-meta">${esc(x.day.replace(/-/g, '.'))} 계약 · <em>${x.months}개월차</em></span>
        </div>
        <div class="cd-btns">
          <button type="button" class="ghost small" data-care-write="${esc(x.key)}">관리 리포트 작성</button>
          <button type="button" class="small ${x.sentAt ? 'ghost' : 'primary'}" data-care-sent="${esc(x.key)}">${x.sentAt ? '발송 완료 ✓' : '발송 완료 체크'}</button>
        </div>
      </div>`).join('');
    $$('#careDueList [data-care-write]').forEach(b => b.onclick = () => {
      const item = careDueCache.find(x => x.key === b.dataset.careWrite);
      if (!item) return;
      const page = state.pages.care;
      App.go('care');
      if (page && page.prefill) page.prefill(item.client || { name: item.name });
    });
    $$('#careDueList [data-care-sent]').forEach(b => b.onclick = () => {
      const item = careDueCache.find(x => x.key === b.dataset.careSent);
      if (!item) return;
      const map = careSentMap();
      const k = item.key + '|' + today;
      if (map[k]) {
        delete map[k];
        writeCareSent(map);
        App.toast(item.name + ' 발송 완료를 해제했습니다.');
      } else {
        map[k] = new Date().toISOString();
        if (!writeCareSent(map)) return;
        App.toast(item.name + ' 관리 리포트 발송 완료로 표시했습니다.');
      }
      renderCareDue();
    });
  }
  App.careDue = { state: careDueState, render: renderCareDue, dueMonth: careDueMonth, nextDue: careNextDue };

  function chipClients(list, boxSel, countSel, moreSel, label, source) {
    const box = $(boxSel);
    if (!box) return;
    const limit = box.dataset.expanded === '1' ? list.length : 18;
    box.innerHTML = list.length
      ? list.slice(0, limit).map(c => `<button type="button" class="fchip" data-key="${esc(MC.clientKey(c))}" title="${esc([c.manager, App.regionOf(c)].filter(Boolean).join(' · '))}">${esc(c.name)}</button>`).join('')
        + (list.length > limit ? `<span class="chips-more">+${list.length - limit}</span>` : '')
      : `<span class="chips-empty">${label}</span>`;
    const more = $(moreSel);
    if (more) {
      more.hidden = list.length <= 18;
      more.textContent = box.dataset.expanded === '1' ? '접기' : '전체 보기';
      more.onclick = () => {
        box.dataset.expanded = box.dataset.expanded === '1' ? '0' : '1';
        renderChips();
      };
    }
    $$(boxSel + ' .fchip').forEach(b => b.onclick = () => {
      const c = state.clients[b.dataset.key];
      if (c) openDrawer(c, null, source);
    });
  }

  function renderChips() {
    const news = todayNewItems().map(x => x.client);
    const anns = todayAnnItems().map(x => x.client);
    $('#newChipsCount').textContent = news.length;
    $('#annChipsCount').textContent = anns.length;
    chipClients(news, '#newChips', '#newChipsCount', '#newChipsMore', '오늘 등록된 업체가 없습니다.', 'newChips');
    chipClients(anns, '#annChips', '#annChipsCount', '#annChipsMore', '오늘 발표가 없습니다.', 'annChips');
  }

  /* ── 통화 인폼(스크립트) 패널 ───────────────────────────────── */
  const INFORM_KEY = 'bonjil-inform-personal:pro';
  const INFORM_CLOSED = 'bonjil-inform-personal-closed';
  const INFORM_DEFAULT = [
    '(독채 반론)',
    '아 대표님, 어떤 말씀인지 이해합니다. 아무래도 객실이 하나다 보니까 광고비까지 지출하는 게 부담스럽다 생각할 수 있죠.',
    '그런데 대표님, 저는 오히려 객실이 하나이기 때문에 네이버 노출이나 예약 관리가 더 중요하다고 생각하거든요.',
    '객실이 여러 개 있는 곳은 하루에 한두 객실이 비어도 다른 객실에서 매출이 발생하지만, 대표님처럼 독채 하나를 운영하시는 곳은 예약이 없는 날에는 그날 매출 자체가 없는 거잖아요.',
    '그렇기 때문에 무조건 광고비를 많이 쓰자는 게 아니라, 고객들이 네이버에서 대표님 업체를 잘 찾을 수 있도록 설정하고, 예약으로 이어질 수 있는 환경을 제대로 만들어 놓는 게 중요하다는 말씀을 드리는 거예요.',
    '결국 중요한 건 광고비를 쓰느냐가 아니라, 그 비용을 통해 실제로 예약이 얼마나 더 확보할 수 있냐가 아니겠습니까?',
    '그래서 우선 대표님 업체에서 어떤 부분을 보완하면 더 좋을지부터 안내해 드리고 싶은 겁니다.',
    '',
    '(초반 반론)',
    '우선 바로 광고를 하시려거나 계약하자는 게 아니고요, 대표님.',
    '지금 네이버 플레이스에서 손님이 검색하고 들어와도 예약으로 이어지지 않는 부분부터 짚어 드리려고 합니다.',
    '사진은 많은데 상세설명이 비어 있거나, 예약 버튼이 없거나, 전화가 개인 번호로 걸려 있는 경우가 대표적입니다.',
    '오늘은 그중에 하나만 짚어 드리고, 고치면 어떻게 달라지는지 같이 보시면 좋겠습니다. 대표님이 판단하시고 필요하실 때 말씀 주세요.',
    '',
    '(예약 문의 대응)',
    '가능한 날짜와 요금을 먼저 안내하고, 예약 링크나 입금 방법을 바로 보내 드립니다.',
    '주차·입실 시간·바비큐 이용 여부는 먼저 말씀드려 문의가 두 번 오지 않게 합니다.',
    '',
    '※ 기본 예시입니다. 대표님 표현으로 고쳐 쓰면 이 PC에 자동 저장됩니다.',
  ].join('\n');

  function setInformOpen(open, quiet) {
    const panel = $('#informPanel');
    const reopen = $('#informOpen');
    const btn = $('#informToggle');
    if (panel) panel.classList.toggle('collapsed', !open);
    if (reopen) reopen.classList.toggle('hidden', open);
    if (btn) { btn.textContent = open ? '인폼 접기' : '인폼 열기'; btn.setAttribute('aria-expanded', String(open)); }
    try { localStorage.setItem(INFORM_CLOSED, open ? '0' : '1'); } catch (e) { }
    if (!quiet && open) { const t = $('#informText'); if (t) t.focus(); }
  }

  function initInform() {
    const field = $('#informText');
    if (!field) return;
    let text = '';
    try {
      text = localStorage.getItem(INFORM_KEY) || '';
      if (localStorage.getItem(INFORM_CLOSED) === '1') setInformOpen(false, true);
    } catch (e) { }
    if (!text) {
      text = INFORM_DEFAULT;
      try { localStorage.setItem(INFORM_KEY, text); } catch (e) { }
    }
    field.value = text;
    const panel = $('#informPanel');
    const grid = $('.work-grid');
    const saveInformSize = (patch) => {
      try {
        const cur = JSON.parse(localStorage.getItem('bonjil-inform-size') || '{}') || {};
        localStorage.setItem('bonjil-inform-size', JSON.stringify(Object.assign(cur, patch)));
      } catch (e) { }
    };
    const applyInformSize = () => {
      try {
        const saved = JSON.parse(localStorage.getItem('bonjil-inform-size') || 'null');
        if (saved && saved.w && grid) grid.style.setProperty('--inform-w', saved.w + 'px');
        if (saved && saved.h && panel) panel.style.setProperty('--inform-h', saved.h + 'px');
        if (saved && saved.subH && panel) panel.style.setProperty('--sub-h', saved.subH + 'px');
      } catch (e) { }
    };
    applyInformSize();
    if (panel && grid && typeof ResizeObserver !== 'undefined') {
      let rt = null;
      new ResizeObserver(() => {
        if (panel.classList.contains('collapsed') || window.innerWidth <= 780) return;
        const w = Math.round(panel.getBoundingClientRect().width);
        const h = Math.round(panel.getBoundingClientRect().height);
        if (w >= 210 && w <= 620) grid.style.setProperty('--inform-w', w + 'px');
        clearTimeout(rt);
        rt = setTimeout(() => {
          saveInformSize({ w, h });
        }, 120);
      }).observe(panel);
    }
    if (panel) {
      const subHead = panel.querySelector('.inform-sub-head');
      const subArea = $('#informSubText');
      if (subHead && subArea) {
        subHead.addEventListener('mousedown', (e) => {
          if (e.target.closest('button') || subArea.classList.contains('hidden')) return;
          e.preventDefault();
          const startY = e.clientY;
          const startH = Math.round(subArea.getBoundingClientRect().height) || 110;
          const maxH = Math.max(120, Math.round(panel.getBoundingClientRect().height) - 180);
          let lastH = startH;
          const onMove = (ev) => {
            lastH = Math.min(maxH, Math.max(44, startH + (startY - ev.clientY)));
            panel.style.setProperty('--sub-h', lastH + 'px');
            const calPanel = $('#calInformPanel');
            if (calPanel) calPanel.style.setProperty('--sub-h', lastH + 'px');
          };
          const onUp = () => {
            window.removeEventListener('mousemove', onMove);
            window.removeEventListener('mouseup', onUp);
            saveInformSize({ subH: lastH });
          };
          window.addEventListener('mousemove', onMove);
          window.addEventListener('mouseup', onUp);
        });
      }
      const foot = panel.querySelector('.inform-foot');
      if (foot) {
        foot.addEventListener('mousedown', (e) => {
          if (e.target.closest('button')) return;
          e.preventDefault();
          const startY = e.clientY;
          const startH = Math.round(panel.getBoundingClientRect().height) || 500;
          let lastH = startH;
          const onMove = (ev) => {
            lastH = Math.min(1600, Math.max(240, startH + (ev.clientY - startY)));
            panel.style.setProperty('--inform-h', lastH + 'px');
            const calPanel = $('#calInformPanel');
            if (calPanel) calPanel.style.setProperty('--inform-h', lastH + 'px');
          };
          const onUp = () => {
            window.removeEventListener('mousemove', onMove);
            window.removeEventListener('mouseup', onUp);
            saveInformSize({ h: lastH });
          };
          window.addEventListener('mousemove', onMove);
          window.addEventListener('mouseup', onUp);
        });
      }
    }
    const toTop = () => { try { field.scrollTop = 0; field.setSelectionRange(0, 0); } catch (e) { } };
    toTop();
    setTimeout(toTop, 60);
    window.addEventListener('load', toTop);
    let timer = null;
    field.oninput = () => {
      const status = $('#informStatus');
      if (status) status.textContent = '저장 중…';
      clearTimeout(timer);
      timer = setTimeout(() => {
        try {
          localStorage.setItem(INFORM_KEY, field.value);
          syncUiStateToServer({ inform: field.value });
          const calField = $('#calInformText');
          if (calField && calField.value !== field.value) calField.value = field.value;
          if (status) status.textContent = '이 PC에 자동 저장됨 · ' + new Date().toLocaleTimeString('ko-KR', { hour: '2-digit', minute: '2-digit' });
        } catch (e) {
          if (status) status.textContent = '저장 실패 · 내용을 복사해 두세요';
        }
      }, 350);
    };
    const toggle = $('#informToggle');
    if (toggle) toggle.onclick = () => setInformOpen($('#informPanel').classList.contains('collapsed'), false);
    const subField = $('#informSubText');
    const subToggle = $('#informSubToggle');
    const SUB_KEY = 'bonjil-inform-sub:pro';
    const SUB_CLOSED = 'bonjil-inform-sub-closed';
    const setSubOpen = (open) => {
      if (subField) subField.classList.toggle('hidden', !open);
      if (subToggle) {
        subToggle.textContent = open ? '접기' : '열기';
        subToggle.setAttribute('aria-expanded', open ? 'true' : 'false');
      }
      try { localStorage.setItem(SUB_CLOSED, open ? '0' : '1'); } catch (e) { }
    };
    if (subField) {
      try {
        subField.value = localStorage.getItem(SUB_KEY) || '';
        if (localStorage.getItem(SUB_CLOSED) === '1') setSubOpen(false);
      } catch (e) { }
      let subTimer = null;
      subField.oninput = () => {
        const status = $('#informStatus');
        if (status) status.textContent = '저장 중…';
        clearTimeout(subTimer);
        subTimer = setTimeout(() => {
          try {
            localStorage.setItem(SUB_KEY, subField.value);
            syncUiStateToServer({ sub_inform: subField.value });
            const calSub = $('#calInformSubText');
            if (calSub && calSub.value !== subField.value) calSub.value = subField.value;
            if (status) status.textContent = '이 PC에 자동 저장됨 · ' + new Date().toLocaleTimeString('ko-KR', { hour: '2-digit', minute: '2-digit' });
          } catch (e) { }
        }, 250);
      };
    }
    if (subToggle) subToggle.onclick = () => setSubOpen(subField && subField.classList.contains('hidden'));
    const reopen = $('#informOpen');
    if (reopen) reopen.onclick = () => setInformOpen(true, false);
    const nw = $('#informNewClient');
    if (nw) nw.onclick = openNewClient;
  }

  function renderKpis() {
    const c = counts();
    $('#kpiToday').textContent = c.today;
    $('#kpiTodaySub').textContent = `발표+3일 ${c.todayAnn} · 재통 ${c.today - c.todayAnn}`;
    $('#kpiLate').textContent = c.late;
    $('#kpiLateSub').textContent = `7일 이내 ${c.week7} · 7일 초과 ${c.over7}`;
    $('#kpiDecision').textContent = c.decision;
    $('#kpiSignal').textContent = c.signal;
    $$('.kpi').forEach(b => b.classList.toggle('on', b.dataset.filter === state.filter));
    $('#lateFilters').hidden = state.filter !== 'late';
    $$('#lateFilters button').forEach(b => b.classList.toggle('on', b.dataset.sub === state.sub));
    const meta = FILTER_META[state.filter] || FILTER_META.today;
    $('#queueTitle').textContent = meta.title;
    $('#queueHint').textContent = meta.hint;
  }

  function renderQueue() {
    const q = (state.search || '').trim();
    const list = activeQueueList();
    if (q) {
      $('#queueTitle').textContent = '전체 업체 검색';
      $('#queueHint').textContent = `'${q}' 검색 결과 ${list.length}곳`;
    } else {
      const meta = FILTER_META[state.filter] || FILTER_META.today;
      $('#queueTitle').textContent = meta.title;
      $('#queueHint').textContent = meta.hint;
    }
    const box = $('#queueList');
    if (!state.memo.connected) {
      box.innerHTML = `<div class="empty">
        <p style="margin-bottom:10px">원본 메모(.txt)를 연결하면 오늘 전화할 업체가 자동으로 모입니다.</p>
        <button type="button" class="primary" id="connectNow">원본 메모 연결</button>
      </div>`;
      const btn = $('#connectNow');
      if (btn) btn.onclick = () => state.pages.settings.open(true);
      return;
    }
    if (!list.length) {
      const msg = q ? `'${esc(q)}'와 일치하는 업체가 전체 목록에 없습니다.`
        : state.filter === 'today' ? '오늘 전화할 업체가 없습니다. 밀린 발표를 확인해 보세요.'
        : state.filter === 'late' ? (state.sub === 'followup' ? '다시 연락할 업체가 없습니다.' : '이 구간에 밀린 업체가 없습니다.')
          : state.filter === 'decision' ? '결정업체로 표시한 곳이 없습니다. 업체 카드에서 ★를 누르면 모입니다.'
            : '메모에 계약·조건 문의가 보이는 업체가 아직 없습니다.';
      box.innerHTML = `<div class="empty">${msg}</div>`;
      return;
    }
    box.innerHTML = list.map((it, i) => rowHtml(it, i)).join('');
    const c = counts();
    const jumps = [];
    if (state.filter !== 'late' && c.late) jumps.push(`<button type="button" data-jump="late">밀린 발표 ${c.late}곳</button>`);
    if (state.filter !== 'signal' && c.signal) jumps.push(`<button type="button" data-jump="signal">추천 ${c.signal}곳</button>`);
    if (state.filter !== 'decision' && c.decision) jumps.push(`<button type="button" data-jump="decision">결정업체 ${c.decision}곳</button>`);
    if (jumps.length) box.insertAdjacentHTML('beforeend', `<div class="queue-foot"><span>다음 할 일</span>${jumps.join('')}</div>`);
    $$('.queue-foot [data-jump]', box).forEach(b => b.onclick = () => { state.filter = b.dataset.jump; render(); });
    $$('.qrow', box).forEach(el => {
      const key = el.dataset.key;
      el.onclick = () => {
        const it = list.find(x => x.key === key);
        if (it) { state.selectedRow = it; openDrawer(it.client, it.row); }
      };
      $$('button[data-act]', el).forEach(b => b.onclick = ev => {
        ev.stopPropagation();
        quickAct(b.dataset.act, key);
      });
    });
  }

  function rowHtml(it, i) {
    const c = it.client || {};
    const r = it.row || {};
    const sig = MC.signal(c);
    const badges = [];
    if (c.decision) badges.push('<span class="star" title="결정업체">★</span>');
    if (sig) badges.push('<span class="badge sig">' + esc(sig.reason) + '</span>');
    if (it.type === 'follow') badges.push('<span class="badge over">' + esc(it.follow.status) + '</span>');
    let when = '', whenCls = '';
    if (it.type === 'follow') { when = '연락 필요'; whenCls = 'over'; }
    else if (it.type === 'dec') { when = r.day ? r.day.slice(5).replace('-', '.') : '일정 없음'; whenCls = 'dec'; }
    else if (it.type === 'sig') { when = r.day ? r.day.slice(5).replace('-', '.') : '일정 없음'; whenCls = 'sig'; }
    else {
      const day = dayOf(r);
      if (day === state.today) { when = '오늘'; whenCls = 'today'; }
      else if (day && day < state.today) {
        const diff = U.daysBetween(day, state.today);
        when = diff > 6 ? `+${diff}일` : `${diff}일 밀림`;
        whenCls = diff > 6 ? 'over' : 'late';
      } else if (day) { when = day.slice(5).replace('-', '.'); whenCls = 'time'; }
      if (r.kind === 'announcement') when += ' · 발표';
      else if (r.time) when += ' · 재통';
    }
    const recentHist = (c.history || []).slice(0, 3);
    const fallbackNote = (data().notes[it.key] || {}).text || '';
    const memoHtml = recentHist.length
      ? recentHist.map((h, idx) => {
          const d = (h.day || '').slice(5).replace('-', '.');
          const t = h.time || (h.order && h.order.length >= 16 ? h.order.slice(11, 16) : '');
          const whenLabel = t ? `${d} ${t}` : d;
          return `<div class="qmemo-line${idx === 0 ? ' latest' : ''}"><span>${esc(whenLabel)}</span>${esc(h.text)}</div>`;
        }).join('')
      : (fallbackNote ? `<div class="qmemo-line latest">${esc(fallbackNote)}</div>` : '<span class="qmemo-empty">기록 없음</span>');
    const phone = App.mobile(c) || c.phone || '';
    const avatarCls = it.type === 'dec' ? 'dec' : (it.type === 'ann' ? '' : (r.kind === 'announcement' ? '' : 'cb'));
    const doneCls = (it.row && isDone(it.row)) ? ' done' : '';
    return `<div class="qrow${doneCls}" role="listitem" data-key="${esc(it.key)}" tabindex="0">
      <div class="qavatar ${avatarCls}">${esc((c.name || '?').slice(0, 1))}</div>
      <div style="min-width:0">
        <div class="qname"><span>${esc(c.name || r.name || '')}</span>${badges.join('')}</div>
        <div class="qmeta">${esc([c.manager || r.manager, App.regionOf(c)].filter(Boolean).join(' · ') || '담당자 미기재')}</div>
      </div>
      <div class="qwhen"><span class="badge ${whenCls}">${esc(when)}</span>${r.time ? `<span class="badge time" style="margin-top:2px">${esc(r.time)}</span>` : ''}</div>
      <div class="qphone">${esc(phone || '번호 없음')}</div>
      <div class="qmemo">${memoHtml}</div>
      <div class="qa">
        ${c.decision ? '<button type="button" data-act="undecide" title="결정업체 해제">해제</button>' : ''}
        <button type="button" data-act="done" title="소통완료">완료</button>
        <button type="button" data-act="absent" title="부재">부재</button>
        <button type="button" data-act="open" title="상세 열기">열기</button>
      </div>
    </div>`;
  }

  function openDrawer(client, row, source) {
    if (!client) return;
    state.drawerKey = MC.clientKey(client);
    state.drawerRow = row || null;
    state.drawerSource = source || 'queue';
    $('#drawer').classList.remove('hidden');
    renderDrawer();
    const memo = $('#dwMemo'); if (memo) memo.value = '';
    setTimeout(() => { const m = $('#dwMemo'); if (m) m.focus(); }, 60);
  }

  function xKey() { return 'bonjil-x-vendors:' + ((state.memo && state.memo.path) || 'default'); }
  function xSet() {
    const s = new Set();
    const addArr = arr => { if (Array.isArray(arr)) arr.forEach(k => { if (k) s.add(k); }); };
    try { addArr(JSON.parse(localStorage.getItem(xKey()) || '[]')); } catch (e) { }
    try { addArr(JSON.parse(localStorage.getItem('bonjil-x-vendors:global') || '[]')); } catch (e) { }
    for (let i = 0; i < localStorage.length; i++) {
      const k = localStorage.key(i) || '';
      if (k.startsWith('bonjil-x-vendors:')) {
        try { addArr(JSON.parse(localStorage.getItem(k) || '[]')); } catch (e) { }
      }
    }
    return s;
  }
  function isXVendor(clientOrKey) {
    if (!clientOrKey) return false;
    const k = typeof clientOrKey === 'string' ? clientOrKey : MC.clientKey(clientOrKey);
    const set = xSet();
    if (k && set.has(k)) return true;
    let name = '';
    if (typeof clientOrKey === 'object' && clientOrKey.name) {
      name = String(clientOrKey.name).trim();
    } else if (typeof clientOrKey === 'string' && clientOrKey.startsWith('[')) {
      try {
        const arr = JSON.parse(clientOrKey);
        if (Array.isArray(arr) && arr[0]) name = String(arr[0]).trim();
      } catch (e) { }
    } else if (typeof clientOrKey === 'string') {
      name = clientOrKey.trim();
    }
    if (name) {
      for (const item of set) {
        if (item === name) return true;
        if (typeof item === 'string' && item.startsWith('[')) {
          try {
            const arr = JSON.parse(item);
            if (Array.isArray(arr) && String(arr[0]).trim() === name) return true;
          } catch (e) { }
        }
      }
    }
    return false;
  }
  function toggleXVendor(clientOrKey) {
    const k = typeof clientOrKey === 'string' ? clientOrKey : MC.clientKey(clientOrKey);
    if (!k) return false;
    const set = xSet();
    const currentlyX = isXVendor(clientOrKey);
    let name = '';
    if (typeof clientOrKey === 'object' && clientOrKey.name) {
      name = String(clientOrKey.name).trim();
    } else if (typeof k === 'string' && k.startsWith('[')) {
      try {
        const arr = JSON.parse(k);
        if (Array.isArray(arr) && arr[0]) name = String(arr[0]).trim();
      } catch (e) { }
    }
    if (currentlyX) {
      set.delete(k);
      if (name) {
        for (const item of [...set]) {
          if (item === name) set.delete(item);
          else if (typeof item === 'string' && item.startsWith('[')) {
            try {
              const arr = JSON.parse(item);
              if (Array.isArray(arr) && String(arr[0]).trim() === name) set.delete(item);
            } catch (e) { }
          }
        }
      }
    } else {
      set.add(k);
    }
    const arr = [...set];
    try {
      localStorage.setItem(xKey(), JSON.stringify(arr));
      localStorage.setItem('bonjil-x-vendors:global', JSON.stringify(arr));
    } catch (e) { }
    syncUiStateToServer({ x_vendors: arr });
    return !currentlyX;
  }
  App.xMark = { xSet, isX: isXVendor, toggle: toggleXVendor };

  /* ── 주요업체(수동 지정) ───────────────────────────────────── */
  function priorityKey() { return 'bonjil-priority:' + (state.memo && state.memo.path ? state.memo.path : 'default'); }
  function prioritySet() {
    try { return new Set(JSON.parse(localStorage.getItem(priorityKey()) || '[]')); } catch (e) { return new Set(); }
  }
  function togglePriority(key) {
    const set = prioritySet();
    if (set.has(key)) set.delete(key); else set.add(key);
    const arr = [...set];
    try { localStorage.setItem(priorityKey(), JSON.stringify(arr)); } catch (e) { }
    syncUiStateToServer({ priority: arr });
    render();
    return set.has(key);
  }
  App.isPriority = c => prioritySet().has(MC.clientKey(c));

  function annDateOf(clientOrRow) {
    const k = MC.clientKey(clientOrRow);
    const list = rows().filter(r => r.kind === 'announcement' && MC.clientKey(r) === k)
      .sort((a, b) => String(b.announcedOn || '').localeCompare(String(a.announcedOn || '')));
    return (list[0] || {}).announcedOn || '';
  }

  function renderDrawer() {
    const c = state.clients[state.drawerKey];
    if (!c) { App.closeDrawer(); return; }
    const row = state.drawerRow;
    const sig = MC.signal(c);
    const follow = App.pendingFollowup(c);
    const annDay = annDateOf(c);
    const priority = prioritySet().has(state.drawerKey);
    const badges = [];
    if (annDay) badges.push(`<span class="badge ann-day">발표일 ${esc(annDay)}</span>`);
    if (c.decision) badges.push('<span class="badge dec">★ 결정업체</span>');
    if (priority) badges.push('<span class="badge pri">주요업체</span>');
    if (sig) badges.push('<span class="badge sig">추천 · ' + esc(sig.reason) + '</span>');
    if (follow) badges.push('<span class="badge over">' + esc(follow.status) + '</span>');
    if (row && row.kind === 'announcement' && !annDay) badges.push('<span class="badge today">발표 +3영업일</span>');
    if (c.excluded) badges.push('<span class="badge">추천 제외</span>');
    $('#dwBadges').innerHTML = badges.join('') || '<span class="badge time">일반 업체</span>';
    $('#dwName').textContent = c.name;
    $('#dwSub').textContent = [c.manager, App.regionOf(c), row && row.day ? '대상 ' + row.day.slice(5).replace('-', '.') : ''].filter(Boolean).join(' · ');
    $('#dwRate').textContent = App.rateText(c) || '미기재';

    const priBtn = $('#dwPriority');
    if (priBtn) {
      priBtn.textContent = priority ? '주요업체 해제' : '주요업체 지정';
      priBtn.classList.toggle('on', priority);
    }
    const xTop = $('#dwXTop');
    if (xTop) {
      const marked = isXVendor(c);
      xTop.classList.toggle('on', marked);
      xTop.textContent = marked ? '✕ 해제' : '✕ 제외';
      xTop.onclick = () => statusAct('xmark', c);
    }
    const done = App.zz && App.zz.ledger
      ? App.zz.ledger.month().some(e => e.key === state.drawerKey)
      : false;
    const cd = $('#dwContractDone');
    if (cd) {
      cd.textContent = done ? '계약 완료 ✓' : '계약 완료';
      cd.disabled = done;
      cd.classList.toggle('done', done);
    }

    // 최근 소통 메모 (최대 3건)
    const histAll = c.history || [];
    const recent = histAll.slice(0, 3);
    const lastBox = $('#dwLastMemo');
    if (lastBox) {
      lastBox.innerHTML = recent.length
        ? `<div class="lm-head"><b>최근 소통 메모</b><span>최근 ${recent.length}건 · 전체 ${histAll.length}건</span></div>
           <div class="lm-list">${recent.map((item, i) => `
             <div class="lm-item" data-i="${i}">
               <div class="lm-meta">
                 <span class="lm-day">${esc((item.day || '').replace(/-/g, '.'))}</span>
                 ${item.initial ? '<span class="lm-tag">최초</span>' : ''}
                 <span class="lm-btns">
                   <button type="button" data-lm="edit">수정</button>
                   ${item.initial ? '' : '<button type="button" data-lm="del">삭제</button>'}
                 </span>
               </div>
               <p>${esc(item.text)}</p>
             </div>`).join('')}</div>`
        : `<div class="lm-head"><b>최근 소통 메모</b><span>0건</span></div><p class="muted">아직 기록이 없습니다.</p>`;
      $$('.lm-item', lastBox).forEach(el => {
        const item = recent[Number(el.dataset.i)];
        if (!item) return;
        const edit = el.querySelector('[data-lm="edit"]');
        const del = el.querySelector('[data-lm="del"]');
        if (edit) edit.onclick = () => {
          const text = prompt('기록을 수정합니다.', item.text);
          if (text == null) return;
          const val = text.trim();
          if (!val || val === item.text) return;
          App.writeChange(c, item, val).then(() => { App.toast('기록을 수정했습니다.'); renderDrawer(); }).catch(e => App.toast(e.message, true));
        };
        if (del && !item.initial) del.onclick = () => deleteEntry(c, item);
      });
    }

    // 복사 · 링크
    const phone = App.mobile(c) || c.phone || '';
    const place = MC.placeLink(c.place || '') || '';
    const links = [];
    links.push(`<button type="button" data-a="kakaoname">친구 이름 복사</button>`);
    if (phone) links.push(`<button type="button" data-a="phone">번호 복사</button>`);
    if (place) links.push(`<button type="button" data-a="copylink">링크 복사</button>`);
    if (place) links.push(`<button type="button" data-a="place">플레이스 열기 ↗</button>`);
    links.push(`<button type="button" class="diag" data-a="diag">📊 진단 리포트</button>`);
    links.push(`<button type="button" data-a="brief">짱구 브리핑</button>`);
    $('#dwLinks').innerHTML = links.join('');
    $$('#dwLinks button').forEach(b => b.onclick = () => drawerAction(b.dataset.a, c));

    const kSent = Object.entries(c.kSent || {}).filter(([, v]) => v).map(([d]) => d).sort().pop();
    const kv = [
      ['대표', (c.manager || '미기재') + (phone ? ` · ${phone}` : '')],
      ['연령·성별', c.demographic || '미기재'],
      ['업체 주소', c.address || '미기재'],
      ['신규 등록', c.registeredOn || c.kStart || '미기재'],
      ['카톡 발송', kSent || '기록 없음'],
    ];
    $('#dwInfo').innerHTML = kv.map(([k, v]) => `<div class="kv"><b>${k}</b><span title="${esc(v)}">${esc(v)}</span></div>`).join('');

    const statusButtons = [
      ['부재', 'absent'], ['전화돌림', 'divert'], ['소통완료', 'done'], ['다시통화', 'need'], ['넘기기', 'skip'],
    ];
    $('#dwStatus').innerHTML =
      `<div class="status-main">` + statusButtons.map(([label, act]) =>
        `<button type="button" class="${act === 'done' ? 'primary' : act === 'need' ? 'warn' : ''}" data-s="${act}">${label}</button>`).join('') +
      `</div><div class="status-sub">` +
      `<button type="button" class="star" data-s="decision">${c.decision ? '★ 결정업체 해제' : '☆ 결정업체 등록'}</button>` +
      `<button type="button" class="x-btn${isXVendor(c) ? ' on' : ''}" data-s="xmark">${isXVendor(c) ? '✕ 표시 해제' : '✕ 제외 표시'}</button></div>`;
    $$('#dwStatus button').forEach(b => b.onclick = () => statusAct(b.dataset.s, c));

    const cbDay = $('#dwCbDay'), cbTime = $('#dwCbTime');
    if (cbDay && !cbDay.value) cbDay.value = state.today;
    if (cbTime && !cbTime.value) {
      const d = new Date(); d.setMinutes(0, 0, 0); d.setHours(d.getHours() + 1);
      cbTime.value = `${U.pad(d.getHours())}:${U.pad(d.getMinutes())}`;
    }

    const hist = (c.history || []).slice();
    $('#dwHistCount').textContent = `${hist.length}건`;
    $('#dwHistory').innerHTML = hist.length ? hist.map((h, i) => {
      const stamp = h.time || (h.order && h.order.length >= 16 ? h.order.slice(11, 16) : '');
      const day = h.day || '';
      return `<div class="hentry" data-i="${i}">
        <div class="h-top"><b>${esc(day.slice(5).replace('-', '.'))}</b>${stamp ? `<span class="h-time">${esc(stamp)}</span>` : ''}${h.initial ? '<span>최초 상담</span>' : ''}</div>
        <p>${esc(h.text)}</p>
        <div class="h-actions">
          <button type="button" data-h="edit">수정</button>
          ${h.initial ? '' : '<button type="button" data-h="del">삭제</button>'}
        </div>
      </div>`;
    }).join('') : '<div class="empty small">아직 통화 기록이 없습니다. 위에 적고 저장하세요.</div>';
    $$('#dwHistory .hentry').forEach(el => {
      const item = hist[Number(el.dataset.i)];
      const editBtn = el.querySelector('[data-h="edit"]');
      const delBtn = el.querySelector('[data-h="del"]');
      if (editBtn) editBtn.onclick = () => startEdit(el, c, item);
      if (delBtn) delBtn.onclick = () => deleteEntry(c, item);
    });
  }

  function startEdit(el, client, item) {
    const p = el.querySelector('p');
    const pText = item.text;
    el.querySelector('.h-actions').outerHTML = `<div class="history-edit">
      <input type="text" value="${esc(pText)}" aria-label="기록 수정">
      <button type="button" class="primary" data-h="save">저장</button>
      <button type="button" class="ghost" data-h="cancel">취소</button>
    </div>`;
    p.style.display = 'none';
    const input = el.querySelector('.history-edit input');
    input.focus(); input.setSelectionRange(input.value.length, input.value.length);
    const done = async () => {
      const val = input.value.trim();
      if (!val) return App.toast('내용을 입력해 주세요.', true);
      if (val === pText) return renderDrawer();
      try {
        await App.writeChange(client, item, val);
        App.toast('기록을 수정했습니다.');
        renderDrawer();
      } catch (e) { App.toast(e.message, true); }
    };
    el.querySelector('[data-h="save"]').onclick = done;
    el.querySelector('[data-h="cancel"]').onclick = () => renderDrawer();
    input.onkeydown = e => { if (e.key === 'Enter') { e.preventDefault(); done(); } };
  }

  async function deleteEntry(client, item) {
    if (!confirm('이 기록을 원본 메모에서 지울까요? (줄 전체가 지워집니다)')) return;
    try {
      await App.writeChange(client, item, null);
      App.toast('기록을 지웠습니다.');
      renderDrawer();
    } catch (e) { App.toast(e.message, true); }
  }

  async function statusAct(act, client) {
    const memo = ($('#dwMemo').value || '').trim();
    const calendarDay = state.drawerRow ? state.drawerRow.day : '';
    if (act === 'skip') { advance(client, false, true); return; }
    if (act === 'xmark') {
      const added = toggleXVendor(client);
      App.toast((client.name || '') + (added ? ' · ✕ 표시했습니다.' : ' · ✕ 표시를 해제했습니다.'));
      renderDrawer();
      if (state.tab === 'calendar' && state.pages.calendar && state.pages.calendar.refresh) state.pages.calendar.refresh();
      else renderQueue();
      return;
    }
    const map = { absent: '부재', divert: '전화돌림', done: '소통완료', need: '다시 전화 필요' };
    const label = map[act];
    const wasDecision = !!client.decision;
    const wasExcluded = !!client.excluded;
    try {
      if (act === 'decision') await App.writeLog(client, { status: wasDecision ? '결정업체 해제' : '결정업체 등록' });
      else if (act === 'exclude') await App.writeLog(client, { status: wasExcluded ? '추천 복원' : '추천에서 제외' });
      else await App.writeLog(client, { status: label, memo, calendarDay });
      $('#dwMemo').value = '';
      const shown = act === 'decision' ? (wasDecision ? '결정업체 해제' : '결정업체 등록')
        : act === 'exclude' ? (wasExcluded ? '추천 복원' : '추천 제외') : label;
      App.toast((client.name || '') + ' · ' + shown + ' 저장');
      renderDrawer();
      if (['done', 'absent', 'divert', 'need'].includes(act) && autoNextOn()) {
        setTimeout(() => advance(client, act === 'done', false), 320);
      }
    } catch (e) { App.toast(e.message, true); }
  }

  async function saveMemoOnly(keep) {
    const c = state.clients[state.drawerKey]; if (!c) return;
    const memo = ($('#dwMemo').value || '').trim();
    if (!memo) return App.toast('적을 내용을 입력해 주세요.', true);
    try {
      await App.writeLog(c, { status: '', memo, calendarDay: state.drawerRow ? state.drawerRow.day : '' });
      $('#dwMemo').value = '';
      App.toast('통화 내용을 원본 메모에 저장했습니다.');
      renderDrawer();
      if (autoNextOn()) setTimeout(() => advance(c, false, false), 260);
    } catch (e) { App.toast(e.message, true); }
  }

  function autoNextOn() {
    const el = $('#dwAutoNext');
    if (!el) return true;
    return el.checked;
  }

  async function bookCallback() {
    const c = state.clients[state.drawerKey]; if (!c) return;
    const day = $('#dwCbDay').value, time = $('#dwCbTime').value;
    if (!day || !time) return App.toast('재통 날짜와 시간을 넣어 주세요.', true);
    const memo = ($('#dwMemo').value || '').trim();
    const label = (day === state.today ? '오늘' : day) + ' ' + time + ' 재통 예정';
    try {
      await App.writeLog(c, { status: label, memo, calendarDay: state.drawerRow ? state.drawerRow.day : '' });
      $('#dwMemo').value = '';
      App.toast(day + ' ' + time + ' 재통으로 기록했습니다.');
      renderDrawer();
    } catch (e) { App.toast(e.message, true); }
  }

  function retreat(client) {
    const src = state.drawerSource || 'queue';
    if (src === 'calendar') {
      const list = state.calendarDrawerList || [];
      if (!list.length) return;
      const idx = list.findIndex(x => x.client && MC.clientKey(x.client) === MC.clientKey(client));
      const prev = idx > 0 ? list[idx - 1] : null;
      if (prev && prev.client) openDrawer(prev.client, prev.row || null, 'calendar');
      else App.toast('이 날짜 목록의 첫 번째 업체입니다.');
      return;
    }
    if (src === 'annChips' || src === 'newChips') {
      const list = src === 'annChips' ? todayAnnItems() : todayNewItems();
      if (!list.length) return;
      const idx = list.findIndex(x => x.client && MC.clientKey(x.client) === MC.clientKey(client));
      const prev = idx > 0 ? list[idx - 1] : null;
      if (prev && prev.client) openDrawer(prev.client, null, src);
      else App.toast('목록의 첫 번째 업체입니다.');
      return;
    }
    const list = activeQueueList();
    if (!list.length) return;
    const idx = list.findIndex(x => x.client && MC.clientKey(x.client) === MC.clientKey(client));
    const prev = idx > 0 ? list[idx - 1] : null;
    if (prev && prev.client) {
      openDrawer(prev.client, prev.row, 'queue');
      state.selectedRow = prev;
      const rowEl = $(`.qrow[data-key="${CSS.escape(prev.key)}"]`);
      if (rowEl) rowEl.scrollIntoView({ block: 'nearest' });
    } else {
      App.toast('이 목록의 첫 번째 업체입니다.');
    }
  }

  function advance(client, completed, markSkip) {
    const src = state.drawerSource || 'queue';
    if (src === 'calendar') {
      const list = state.calendarDrawerList || [];
      if (!list.length) return;
      const idx = list.findIndex(x => x.client && MC.clientKey(x.client) === MC.clientKey(client));
      const next = idx >= 0 ? list[idx + 1] : list[0];
      if (next && next.client) {
        openDrawer(next.client, next.row || null, 'calendar');
      } else {
        App.toast('이 날짜 목록의 마지막 업체입니다. 기록은 저장되었습니다.');
        renderDrawer();
      }
      return;
    }
    if (src === 'annChips' || src === 'newChips') {
      const list = src === 'annChips' ? todayAnnItems() : todayNewItems();
      if (!list.length) return;
      const idx = list.findIndex(x => x.client && MC.clientKey(x.client) === MC.clientKey(client));
      const next = idx >= 0 ? list[idx + 1] : list[0];
      if (next && next.client) {
        openDrawer(next.client, null, src);
      } else {
        App.toast(src === 'annChips' ? '오늘 발표 목록의 마지막 업체입니다. 기록은 저장되었습니다.' : '오늘 신규 등록 목록의 마지막 업체입니다. 기록은 저장되었습니다.');
        renderDrawer();
      }
      return;
    }
    const list = activeQueueList();
    if (!list.length) return;
    let idx = list.findIndex(x => x.client && MC.clientKey(x.client) === MC.clientKey(client));
    if (idx < 0) idx = -1;
    const current = idx >= 0 ? list[idx] : null;
    // '다음 업체로 →'로 직접 건너뛸 때만 오늘 목록에서 숨긴다.
    // 부재·전화돌림 기록 후에는 목록에 남아 있어야 다시 걸 수 있다.
    if (markSkip && current && !completed && current.row) App.skipRow(current.row);
    const next = list.slice(idx + 1).find(x => !x.row || !isDone(x.row)) || list.find(x => (!x.row || !isDone(x.row)) && x !== current);
    if (next && next.client) {
      openDrawer(next.client, next.row, 'queue');
      state.selectedRow = next;
      const rowEl = $(`.qrow[data-key="${CSS.escape(next.key)}"]`);
      if (rowEl) rowEl.scrollIntoView({ block: 'nearest' });
    } else if (current) {
      // 다음 업체가 없으면 이 업체에 그대로 머문다(기록은 이미 저장됨).
      App.toast('이 목록의 마지막 업체입니다. 기록은 저장되었습니다.');
      renderDrawer();
    } else {
      App.closeDrawer();
      App.toast('이 목록의 마지막 업체입니다.');
    }
  }

  async function quickAct(act, key) {
    const c = state.clients[key]; if (!c) return;
    if (act === 'open') { openDrawer(c, null); return; }
    if (act === 'undecide') {
      try {
        await App.writeLog(c, { status: '결정업체 해제' });
        App.toast(c.name + ' · 결정업체 해제');
      } catch (e) { App.toast(e.message, true); }
      return;
    }
    try {
      await App.writeLog(c, { status: act === 'done' ? '소통완료' : '부재' });
      App.toast(c.name + ' · ' + (act === 'done' ? '소통완료' : '부재') + ' 저장');
    } catch (e) { App.toast(e.message, true); }
  }

  function drawerAction(act, c) {
    if (act === 'phone') return App.copy(App.mobile(c) || c.phone || '', '전화번호를 복사했습니다.');
    if (act === 'place') {
      const url = MC.placeLink(c.place || '');
      if (url) window.open(url, '_blank', 'noopener');
      else App.toast('플레이스 링크가 없습니다.', true);
      return;
    }
    if (act === 'kakaoname') return App.copy(App.kakaoName(c, state.drawerRow ? state.drawerRow.day : state.today), '카톡 검색용 이름을 복사했습니다.');
    if (act === 'copylink') {
      const url = MC.placeLink(c.place || '');
      if (!url) return App.toast('플레이스 링크가 없습니다.', true);
      return App.copy(url, '플레이스 링크를 복사했습니다.');
    }
    if (act === 'diag') {
      const page = state.pages.diagnosis;
      App.go('diagnosis');
      if (page && page.prefill) page.prefill(c);
      return;
    }
    if (act === 'fee') {
      const page = state.pages.fee;
      if (page && page.openPop) page.openPop(c);
      else { App.go('fee'); if (page && page.prefill) page.prefill(c); }
      return;
    }
    if (act === 'contract') {
      const page = state.pages.contract;
      App.go('contract');
      if (page && page.prefill) page.prefill(c);
      return;
    }
    if (act === 'brief') {
      const page = state.pages.secretary;
      App.go('secretary');
      if (page && page.prefillBrief) page.prefillBrief(c);
      return;
    }
  }

  /* ── 사이드 ──────────────────────────────────────────────── */
  function renderSide() {
    const calls = MC.countCallRecords(state.clients, state.today);
    const goal = state.goal || 60;
    const pct = Math.min(100, Math.round(calls / goal * 100));
    $('#goalNow').textContent = calls;
    $('#goalTotal').textContent = `/ ${goal}건`;
    $('#goalBar').style.width = pct + '%';
    $('#goalPct').textContent = pct + '%';
    $('#ringPct').textContent = pct + '%';
    $('#ringFg').style.strokeDashoffset = String(326.7 * (1 - pct / 100));
    $('#pulseCalls').textContent = calls;
    $('#pulseAnn').textContent = annRows().filter(r => r.announcedOn === state.today).length;
    $('#pulseNew').textContent = Object.values(state.clients || {}).filter(c => (c.registeredOn || c.kStart) === state.today).length;
    let absent = 0;
    Object.values(state.clients || {}).forEach(c => (c.history || []).forEach(h => {
      if (h.day === state.today && MC.calendarCallIsAbsent(h.text)) absent++;
    }));
    $('#pulseAbsent').textContent = absent;
    const d = new Date();
    $('#pulseDate').textContent = `${d.getMonth() + 1}월 ${d.getDate()}일 ${'일월화수목금토'[d.getDay()]}요일`;

    const timed = rows().filter(r => r.day === state.today && r.time && !isDone(r)).sort(rowSort);
    $('#timeline').innerHTML = timed.length ? timed.map(r => `<div class="tl-item" data-key="${esc(MC.clientKey(r))}">
      <span class="tl-time">${esc(r.time)}</span>
      <div class="tl-body"><b>${esc(r.name)}</b><span>${esc((clientOf(r) || {}).manager || '')} ${r.kind === 'announcement' ? '· 발표 전화' : '· 재통'}</span></div>
    </div>`).join('') : '<div class="empty small">오늘 시간이 잡힌 재통이 없습니다.</div>';
    $$('#timeline .tl-item').forEach(el => el.onclick = () => {
      const c = state.clients[el.dataset.key];
      const r = rows().find(x => MC.clientKey(x) === el.dataset.key && x.day === state.today);
      if (c) openDrawer(c, r);
    });

    // 필터 버튼
    $$('.kpi').forEach(b => b.onclick = () => { state.filter = b.dataset.filter; render(); });
    $$('#lateFilters button').forEach(b => b.onclick = () => { state.sub = b.dataset.sub; render(); });
    $$('.quick[data-go]').forEach(b => b.onclick = () => App.go(b.dataset.go));
  }

  function renderRegions() {
    const sel = $('#regionFilter');
    const list = [...new Set(Object.values(state.clients || {}).map(App.regionOf).filter(Boolean))].sort((a, b) => a.localeCompare(b, 'ko'));
    const cur = state.region;
    sel.innerHTML = '<option value="">전체 지역</option>' + list.map(r => `<option value="${esc(r)}"${r === cur ? ' selected' : ''}>${esc(r)}</option>`).join('');
    sel.onchange = () => { state.region = sel.value; renderQueue(); };
    const search = $('#searchInput');
    if (document.activeElement !== search) search.value = state.search;
    search.oninput = () => { state.search = search.value; renderQueue(); };
    $('#onlyUndone').checked = state.onlyUndone;
    $('#onlyUndone').onchange = e => { state.onlyUndone = e.target.checked; renderQueue(); };
  }

  /* ── 키보드 이동 ─────────────────────────────────────────── */
  function move(dir) {
    const list = activeQueueList();
    if (!list.length) return;
    let idx = state.selectedRow ? list.findIndex(x => x.key === state.selectedRow.key) : -1;
    idx = Math.max(0, Math.min(list.length - 1, idx + dir));
    state.selectedRow = list[idx];
    renderQueue();
    const el = $(`.qrow[data-key="${CSS.escape(list[idx].key)}"]`);
    if (el) el.scrollIntoView({ block: 'nearest' });
  }
  function openSelected() {
    if (state.selectedRow) openDrawer(state.selectedRow.client, state.selectedRow.row);
  }

  /* ── 신규 업체 등록 ──────────────────────────────────────── */
  function nwBuild() {
    const day = $('#nwDate').value || state.today;
    const name = $('#nwName').value.trim();
    const fmt = iso => iso.slice(5).replace('-', '.');
    const divider = '*'.repeat(31);
    const lines = [`${divider} ${fmt(day)}발표 ${divider}`, `*업체명(상호) : ${name}`];
    const add = (label, value) => { if (value) lines.push(`${label} : ${value}`); };
    add('담당자(대표) 정보', $('#nwManager').value.trim());
    add('매장 연락처', $('#nwPhone').value.trim());
    add('플레이스 URL', $('#nwPlace').value.trim());
    add('업체 주소', $('#nwAddress').value.trim());
    add('연령 및 성별', $('#nwDemo').value.trim());
    add('객실가격', $('#nwRate').value.trim());
    add('신규 등록일', state.today);
    add('통화내용', $('#nwMemo').value.trim().replace(/\s*[\r\n]+\s*/g, ' '));
    return lines.join('\n');
  }

  function rawHeader() {
    const fmt = (state.today || '').slice(5).replace('-', '.');
    return '*'.repeat(31) + ' ' + fmt + '발표 ' + '*'.repeat(31) + '\n' + '*'.repeat(23) + '\n\n';
  }

  function switchNwMode(mode) {
    $$('#nwTabs button').forEach(b => b.classList.toggle('on', b.dataset.nw === mode));
    $('#nwStructPane').classList.toggle('hidden', mode !== 'struct');
    $('#nwRawPane').classList.toggle('hidden', mode !== 'raw');
    $('#nwSave').textContent = mode === 'raw' ? '붙여넣은 내용을 메모에 추가' : '메모에 등록';
    if (mode === 'raw') {
      const raw = $('#nwRaw');
      if (raw && !raw.value.trim()) raw.value = rawHeader();
      setTimeout(() => { const r = $('#nwRaw'); if (r) { r.focus(); r.setSelectionRange(r.value.length, r.value.length); } }, 60);
    }
  }

  function openNewClient() {
    ['nwName', 'nwManager', 'nwPhone', 'nwPlace', 'nwAddress', 'nwRate', 'nwDemo', 'nwMemo'].forEach(id => { $('#' + id).value = ''; });
    $('#nwDate').value = state.today;
    $('#nwMsg').textContent = '';
    const raw = $('#nwRaw'); if (raw) raw.value = rawHeader();
    switchNwMode('struct');
    updatePreview();
    $('#newClientModal').classList.remove('hidden');
    setTimeout(() => $('#nwName').focus(), 80);
  }
  function updatePreview() {
    $('#nwPreview').textContent = nwBuild();
  }
  async function saveNewClient() {
    if (!state.memo.connected) return App.toast('원본 메모를 먼저 연결해 주세요.', true);
    const rawMode = !$('#nwRawPane').classList.contains('hidden');
    let raw = '', name = '';
    if (rawMode) {
      raw = ($('#nwRaw').value || '').trim();
      const m = raw.match(/^\*?\s*업체명(?:\s*\(상호\))?\s*[:：]\s*(.+)$/m);
      if (!m) return App.toast('업체명(상호) 줄이 있는지 확인해 주세요.', true);
      name = (m[1].match(/^\(([^)]+)\)/) || m)[1].trim();
    } else {
      name = $('#nwName').value.trim();
      if (!name) return App.toast('업체명을 넣어 주세요.', true);
      raw = nwBuild();
    }
    const parsed = MC.analyze(raw);
    if (parsed.blocks < 1) return App.toast('업체명 형식을 확인해 주세요.', true);
    const client = Object.values(parsed.clients)[0];
    const place = MC.placeLink(client.place || '');
    const dup = Object.values(state.clients || {}).find(c => (place && MC.placeLink(c.place || '') === place) || (c.name === client.name && (c.manager || '') === (client.manager || '')));
    if (dup) return App.toast('같은 업체가 이미 메모에 있습니다: ' + dup.name, true);
    const btn = $('#nwSave');
    btn.disabled = true;
    try {
      await App.writeAppend(raw);
      $('#newClientModal').classList.add('hidden');
      App.toast(name + ' 을(를) 원본 메모에 등록했습니다.');
      if (state.tab !== 'home') App.go('home');
      else render();
    } catch (e) { $('#nwMsg').textContent = e.message; App.toast(e.message, true); }
    finally { btn.disabled = false; }
  }
  $('#btnNewClient').onclick = openNewClient;
  const hdrNew = $('#headerNewClient');
  if (hdrNew) hdrNew.onclick = openNewClient;
  $$('#newClientModal [data-close]').forEach(b => b.onclick = () => $('#newClientModal').classList.add('hidden'));
  $('#newClientModal').addEventListener('click', e => { if (e.target.id === 'newClientModal') e.currentTarget.classList.add('hidden'); });
  ['nwDate', 'nwName', 'nwManager', 'nwPhone', 'nwPlace', 'nwAddress', 'nwRate', 'nwDemo', 'nwMemo'].forEach(id => {
    const el = $('#' + id); if (el) el.addEventListener('input', updatePreview);
  });
  $('#nwSave').onclick = saveNewClient;
  $$('#nwTabs button').forEach(b => b.onclick = () => switchNwMode(b.dataset.nw));
  if ($('#nwRaw')) $('#nwRaw').addEventListener('keydown', e => {
    if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') { e.preventDefault(); saveNewClient(); }
  });

  /* ── 이벤트 ──────────────────────────────────────────────── */
  $('#dwSaveMemo').onclick = saveMemoOnly;
  $('#dwCbSave').onclick = bookCallback;
  $('#dwPrev').onclick = () => {
    const c = state.clients[state.drawerKey];
    if (c) retreat(c);
  };
  $('#dwNext').onclick = () => {
    const c = state.clients[state.drawerKey];
    if (c) advance(c, false, true);
  };
  const dwMemo = $('#dwMemo');
  dwMemo.addEventListener('keydown', e => {
    if (e.key !== 'Enter' || e.isComposing) return;
    if (e.shiftKey) return;                 // Shift+Enter = 줄바꿈
    e.preventDefault();
    saveMemoOnly();
  });

  /* ── 드로어 추가 버튼 ─────────────────────────────────────── */
  function currentClient() { return state.clients[state.drawerKey] || null; }

  const feeQ = $('#dwFeeQuick');
  if (feeQ) feeQ.onclick = () => {
    const c = currentClient(); if (!c) return;
    const page = state.pages.fee;
    if (page && page.openPop) page.openPop(c);
    else { App.go('fee'); if (page && page.prefill) page.prefill(c); }
  };
  const pri = $('#dwPriority');
  if (pri) pri.onclick = () => {
    const c = currentClient(); if (!c) return;
    const on = togglePriority(MC.clientKey(c));
    App.toast(on ? c.name + ' · 주요업체로 지정했습니다.' : c.name + ' · 주요업체 지정을 해제했습니다.');
    renderDrawer();
  };
  const cbQuick = $('#dwCbQuick');
  if (cbQuick) cbQuick.onclick = () => {
    const rowEl = $('#dwCallbackRow');
    if (rowEl) {
      rowEl.classList.add('focus');
      const d = $('#dwCbDay'); if (d) d.focus();
      setTimeout(() => rowEl.classList.remove('focus'), 1800);
    }
  };
  const paste = $('#dwPasteAnswer');
  if (paste) paste.onclick = async () => {
    try {
      const text = await navigator.clipboard.readText();
      if (!text || !text.trim()) return App.toast('클립보드가 비어 있습니다.', true);
      const memo = $('#dwMemo');
      memo.value = (memo.value ? memo.value.trim() + ' ' : '') + text.trim();
      memo.focus();
      App.toast('복사한 답변을 붙여넣었습니다. Enter로 저장하세요.');
    } catch (e) { App.toast('브라우저가 클립보드 읽기를 막았습니다. Ctrl+V로 붙여넣어 주세요.', true); }
  };
  const editBtn = $('#dwEdit');
  if (editBtn) editBtn.onclick = () => {
    const c = currentClient(); if (!c) return;
    $('#edName').value = c.name || '';
    $('#edManager').value = c.manager || '';
    $('#edPhone').value = (App.mobile(c) || c.phone || '');
    $('#edDemo').value = c.demographic || '';
    $('#edAddress').value = c.address || '';
    $('#edRate').value = App.rateText(c) || '';
    $('#edPlace').value = MC.placeLink(c.place || '') || '';
    $('#edMsg').textContent = '';
    $('#editClientModal').classList.remove('hidden');
    setTimeout(() => $('#edName').focus(), 60);
  };
  const edSave = $('#edSave');
  if (edSave) edSave.onclick = async () => {
    const c = currentClient(); if (!c) return;
    const fields = {
      name: $('#edName').value.trim(),
      manager: $('#edManager').value.trim(),
      phone: $('#edPhone').value.trim(),
      demographic: $('#edDemo').value.trim(),
      address: $('#edAddress').value.trim(),
      rate: $('#edRate').value.trim(),
      place: $('#edPlace').value.trim(),
    };
    if (!fields.name) return App.toast('업체명을 넣어 주세요.', true);
    edSave.disabled = true;
    try {
      const d = await App.api('/api/memo/update', {
        method: 'POST',
        body: {
          client: { name: c.name, manager: c.manager, id: c.id, place: c.place },
          fields,
          expect: state.memo.sha256 || '',
        },
      });
      App.applyMemo(d.memo);
      $('#editClientModal').classList.add('hidden');
      App.toast('업체 정보를 원본 메모에 저장했습니다.');
      const next = Object.values(state.clients || {}).find(x => x.name === fields.name && (x.manager || '') === fields.manager);
      if (next) { state.drawerKey = MC.clientKey(next); renderDrawer(); }
    } catch (e) { $('#edMsg').textContent = e.message; App.toast(e.message, true); }
    finally { edSave.disabled = false; }
  };
  $$('#editClientModal [data-close]').forEach(b => b.onclick = () => $('#editClientModal').classList.add('hidden'));
  $('#editClientModal').addEventListener('click', e => { if (e.target.id === 'editClientModal') e.currentTarget.classList.add('hidden'); });

  const contractBtn = $('#dwContract');
  if (contractBtn) contractBtn.onclick = () => {
    const c = currentClient(); if (!c) return;
    const page = state.pages.contract;
    App.go('contract');
    if (page && page.prefill) page.prefill(c);
  };
  const contractDone = $('#dwContractDone');
  if (contractDone) contractDone.onclick = async () => {
    const c = currentClient(); if (!c) return;
    if (!App.zz || !App.zz.ledger) return App.toast('계약 원장을 불러오지 못했습니다.', true);
    const months = Number(prompt(c.name + ' 계약 기간(개월)을 입력하세요: 1 / 3 / 6 / 12', '6'));
    if (![1, 3, 6, 12].includes(months)) return App.toast('1·3·6·12개월 중에서 골라 주세요.', true);
    const res = App.zz.ledger.add({ name: c.name, months, day: state.today, id: c.id, manager: c.manager });
    if (res.duplicate) return App.toast('이번 달에 이미 등록된 계약입니다.', true);
    if (!res.ok) return;
    if (c.decision) {
      try { await App.writeLog(c, { status: '결정업체 해제' }); } catch (e) {}
    }
    App.toast(c.name + ' · ' + months + '개월 계약 완료. 짱구가 자랐는지 확인해 보세요.');
    renderDrawer();
    render();
  };

  initInform();
  syncUiStateInit();
  setTimeout(() => syncUiStateInit(true), 1200);
  App.register('home', { render, refresh: render, openDrawer, move, openSelected });

  // 다른 모듈에서 현재 큐가 필요할 때
  App.homeApi = { itemsFor, applyLocal, counts, openDrawer, advance };
})();
