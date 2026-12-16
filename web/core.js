/* ─────────────────────────────────────────────────────────────
   core.js — 상태·API·메모 연결·화면 전환
   (analyze.js 의 MemoCore 파서를 그대로 사용한다)
   ───────────────────────────────────────────────────────────── */
(function () {
  'use strict';
  const App = (window.App = window.App || {});
  const $ = (s, root) => (root || document).querySelector(s);
  const $$ = (s, root) => Array.from((root || document).querySelectorAll(s));
  const MC = window.MemoCore;

  App.$ = $; App.$$ = $$;
  App.state = {
    health: null,
    memo: { connected: false },
    data: null,
    clients: {},
    tab: 'home',
    filter: 'today',
    sub: 'week7',
    search: '',
    region: '',
    onlyUndone: false,
    skipped: new Set(),
    selectedRow: null,
    drawerKey: null,
    drawerRow: null,
    goal: 60,
    pages: {},
    today: isoToday(),
  };

  /* ── 기본 도우미 ─────────────────────────────────────────── */
  function pad(n) { return String(n).padStart(2, '0'); }
  function isoToday(d) { d = d || new Date(); return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`; }
  function addDays(iso, n) { const d = new Date(iso + 'T12:00:00'); d.setDate(d.getDate() + n); return isoToday(d); }
  function daysBetween(a, b) { return Math.round((new Date(b + 'T12:00:00') - new Date(a + 'T12:00:00')) / 86400000); }
  function weekdayKo(iso) { if (!iso) return ''; return '일월화수목금토'[new Date(iso + 'T12:00:00').getDay()]; }
  function fmtNum(n) { return (n === null || n === undefined || n === '') ? '—' : Number(n).toLocaleString('ko-KR'); }
  function escapeHtml(s) {
    return String(s === null || s === undefined ? '' : s).replace(/[&<>"']/g, m => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[m]));
  }
  App.util = { pad, isoToday, addDays, daysBetween, weekdayKo, fmtNum, escapeHtml };

  App.toast = function (msg, isErr) {
    const t = $('#toast');
    t.textContent = msg;
    t.classList.toggle('err', !!isErr);
    t.classList.remove('hidden');
    clearTimeout(t._timer);
    t._timer = setTimeout(() => t.classList.add('hidden'), 4200);
  };

  App.api = async function (path, opts) {
    const options = Object.assign({ headers: {} }, opts || {});
    if (options.body && typeof options.body !== 'string') {
      options.headers['Content-Type'] = 'application/json';
      options.body = JSON.stringify(options.body);
    }
    const res = await fetch(path, options);
    let data = {};
    try { data = await res.json(); } catch (e) { data = {}; }
    if (!res.ok || data.ok === false) {
      const err = new Error(data.error || `요청 실패 (${res.status})`);
      err.status = res.status;
      throw err;
    }
    return data;
  };

  /* ── 화면 전환 ───────────────────────────────────────────── */
  App.register = function (name, page) { App.state.pages[name] = page; };

  App.go = function (tab) {
    const pages = ['home', 'calendar', 'secretary', 'diagnosis', 'care', 'weekly', 'rank', 'send', 'fee', 'contract', 'setup'];
    if (!pages.includes(tab)) tab = 'home';
    if (App.state.drawerKey) {
      if (tab !== 'home') {
        const cur = App.state.clients[App.state.drawerKey];
        App.state.returnClient = { key: App.state.drawerKey, name: (cur && cur.name) || '' };
      } else {
        App.state.returnClient = null;
      }
      App.closeDrawer();
    } else if (tab === 'home') {
      App.state.returnClient = null;
    }
    App.state.tab = tab;
    pages.forEach(p => {
      const el = $('#page-' + p);
      if (el) el.classList.toggle('hidden', p !== tab);
    });
    $$('#nav button').forEach(b => b.classList.toggle('on', b.dataset.tab === tab));
    const page = App.state.pages[tab];
    if (page && page.render) { try { page.render(); } catch (e) { console.error(e); } }
    try { history.replaceState(null, '', '#' + tab); } catch (e) { }
  };

  App.backToClient = function () {
    const rc = App.state.returnClient;
    App.state.returnClient = null;
    App.go('home');
    if (rc && rc.key && App.state.clients[rc.key]) {
      App.openDrawer(App.state.clients[rc.key], null);
    }
  };

  /* ── 메모 파싱 ───────────────────────────────────────────── */
  App.parse = function (text) {
    const parsed = MC.analyze(text || '');
    window.data = parsed;           // analyze.js 의 calendarCallHidden 이 참조한다.
    App.state.data = parsed;
    App.state.clients = parsed.clients || {};
    return parsed;
  };

  App.applyMemo = function (info) {
    if (!info) return;
    App.state.memo = info;
    if (info.text !== undefined) App.parse(info.text);
    App.renderChrome();
    if (App.zz) { try { App.zz.render(false); } catch (e) { } }
    Object.values(App.state.pages).forEach(p => { if (p.refresh) { try { p.refresh(); } catch (e) { console.error(e); } } });
  };

  App.loadMemo = async function (quiet) {
    try {
      const d = await App.api('/api/memo');
      App.state.memo = d.memo || { connected: false };
      if (d.memo && d.memo.text !== undefined) App.parse(d.memo.text);
      App.renderChrome();
      if (!quiet) Object.values(App.state.pages).forEach(p => { if (p.refresh) { try { p.refresh(); } catch (e) { console.error(e); } } });
      return d.memo;
    } catch (e) {
      if (!quiet) App.toast(e.message, true);
      return null;
    }
  };

  App.reloadMemo = async function (silent) {
    const info = await App.loadMemo(!!silent);
    if (info && info.connected) App.toast('메모를 새로 읽었습니다.');
  };

  App.canAutoRefresh = function () {
    const dw = $('#drawer');
    if (dw && !dw.classList.contains('hidden')) {
      const memo = $('#dwMemo');
      if (memo && memo.value.trim()) return false;
    }
    return true;
  };

  App.renderChrome = function () {
    const chip = $('#memoChip');
    const memo = App.state.memo || {};
    chip.classList.remove('ok', 'bad');
    if (memo.connected) {
      chip.classList.add('ok');
      chip.querySelector('.chip-label').textContent = memo.name || '메모 연결됨';
      chip.title = `${memo.path} · ${memo.encoding || ''}`;
    } else if (memo.lost) {
      chip.classList.add('bad');
      chip.querySelector('.chip-label').textContent = '메모 확인 필요';
      chip.title = memo.error || '';
    } else {
      chip.querySelector('.chip-label').textContent = '메모 연결';
      chip.title = '원본 메모(.txt)를 연결하세요';
    }
  };

  /* ── 상태 저장(스킵 등) ──────────────────────────────────── */
  const skipKey = () => 'sotong:skip:' + isoToday();
  App.loadSkipped = function () {
    try { App.state.skipped = new Set(JSON.parse(localStorage.getItem(skipKey()) || '[]')); }
    catch (e) { App.state.skipped = new Set(); }
  };
  App.skipRow = function (row) {
    if (!row) return;
    App.state.skipped.add(MC.key(row));
    try { localStorage.setItem(skipKey(), JSON.stringify([...App.state.skipped])); } catch (e) { }
  };
  App.isDoneRow = function (row) {
    if (!row) return true;
    return !!row.memoDone || App.state.skipped.has(MC.key(row));
  };

  /* ── 업체 기록 쓰기 ──────────────────────────────────────── */
  App.writeLog = async function (client, opts) {
    const payload = {
      client: { name: client.name, id: client.id, manager: client.manager, place: client.place },
      status: opts.status || '',
      memo: opts.memo || '',
      calendarDay: opts.calendarDay || '',
      expect: App.state.memo.sha256 || '',
    };
    const d = await App.api('/api/memo/log', { method: 'POST', body: payload });
    App.applyMemo(d.memo);
    return d;
  };

  App.writeChange = async function (client, item, newText) {
    const d = await App.api('/api/memo/change', {
      method: 'POST',
      body: {
        client: { name: client.name, id: client.id, manager: client.manager, place: client.place },
        sourceLine: item.sourceLine,
        oldText: item.text,
        newText: newText,
        expect: App.state.memo.sha256 || '',
      },
    });
    App.applyMemo(d.memo);
    return d;
  };

  App.writeAppend = async function (raw) {
    const d = await App.api('/api/memo/append', {
      method: 'POST',
      body: { raw: raw, expect: App.state.memo.sha256 || '' },
    });
    App.applyMemo(d.memo);
    return d;
  };

  /* ── 복사 ────────────────────────────────────────────────── */
  App.copy = async function (text, okMsg) {
    try {
      await navigator.clipboard.writeText(text);
    } catch (e) {
      const ta = document.createElement('textarea');
      ta.value = text; document.body.appendChild(ta); ta.select();
      try { document.execCommand('copy'); } catch (e2) { }
      ta.remove();
    }
    App.toast(okMsg || '복사했습니다.');
  };

  /* ── 업체 도우미 ─────────────────────────────────────────── */
  App.clientKey = c => MC.clientKey(c);
  App.mobile = c => MC.mobile(c);
  App.signal = c => MC.signal(c);
  App.regionOf = function (client) {
    const addr = (client && client.address) || '';
    const t = addr.trim().split(/\s+/);
    if (!t[0]) return '';
    if (/^(서울|부산|대구|인천|광주|대전|울산|세종|제주)$/.test(t[0])) return t[0];
    return t[0];
  };
  App.rateText = c => (c && c.rateLines && c.rateLines.length) ? c.rateLines.join(' / ') : '';
  App.latest = function (client) {
    const h = (client && client.history) || [];
    return h.length ? h[0] : null;
  };
  App.kakaoName = function (client, day) {
    const d = (day || isoToday()).slice(2).replace(/-/g, '.');
    return `${d} ${client.name}`;
  };

  /* ── 재통/미연결 판정 (원본 pendingFollowup 이식) ─────────── */
  App.pendingFollowup = function (client) {
    let latest = null;
    for (const item of (client && client.history) || []) {
      const text = String(item.text || '').trim();
      const status = text.split(/\s+·\s+/, 1)[0];
      let pendingState;
      if (/^(?:다시 전화 필요 해제|소통\s*완료|통화\s*(?:완료|성공)|인폼\s*(?:풀\s*)?진행|상담\s*완료)(?=$|[\s.!])/.test(status) ||
        /^(?:오늘|내일|\d{4}-\d{2}-\d{2}) \d{1,2}:\d{2} 재통 예정$/.test(status) ||
        /^(?:\d{4}년 |\d{4}-)?\d{1,2}(?:월 |-)\d{1,2}일? 소통\s*예정$/.test(status)) pendingState = false;
      else if (/^(?:부재(?:중)?|전화(?:를)?\s*돌림|전화를?\s*안\s*받음|(?:전화|통화)\s*(?:끊김|끊겼음)|다시 전화 필요)(?=$|[\s.!])/.test(status) &&
        !/^(?:부재(?:중)?|전화(?:를)?\s*돌림)\s*(?:아님|예정|시|여부)/.test(status)) pendingState = !/소통\s*예정$/.test(status);
      else continue;
      if (!latest || item.order > latest.order || (item.order === latest.order && item.sourceLine > latest.sourceLine)) {
        latest = {
          order: item.order, sourceLine: item.sourceLine, day: item.day, pending: pendingState,
          status: /^부재/.test(status) ? '부재' : /^전화(?:를)?\s*돌림/.test(status) ? '전화돌림' : '다시 전화 필요',
        };
      }
    }
    return latest && latest.pending && latest.day >= '2026-08-01' ? latest : null;
  };

  /* ── 드로어 ──────────────────────────────────────────────── */
  App.openDrawer = function (client, row) {
    const page = App.state.pages.home;
    if (page && page.openDrawer) page.openDrawer(client, row);
  };
  App.closeDrawer = function () {
    $('#drawer').classList.add('hidden');
    if ($('#feePop')) $('#feePop').classList.add('hidden');
    $('#overlay').classList.add('hidden');
    App.state.drawerKey = null;
    App.state.drawerRow = null;
  };

  /* ── 부팅 ────────────────────────────────────────────────── */
  App.boot = async function () {
    App.loadSkipped();
    try {
      const h = await App.api('/api/health');
      App.state.health = h;
      App.state.goal = (h.goal || (h.settings && h.settings.call_goal) || 60);
      App.renderChrome();
      if (h.memo && h.memo.connected) {
        await App.loadMemo(true);
      }
      if (App.state.pages.settings && App.state.pages.settings.applyHealth) App.state.pages.settings.applyHealth(h);
      if (h.memo && h.memo.lost) App.toast('메모 파일을 찾지 못했습니다. 설정에서 다시 연결해 주세요.', true);
    } catch (e) {
      App.toast('프로그램과 연결하지 못했습니다. 검은 창이 켜져 있는지 확인하고 새로고침해 주세요.', true);
    }
    const isRankPopup = new URLSearchParams(location.search).get('popup') === 'rank';
    if (isRankPopup) {
      const navEl = $('#nav');
      if (navEl) navEl.classList.add('hidden');
      document.title = '순위 추적 · 소통달력 PRO';
    }
    const hash = (location.hash || '').replace('#', '');
    App.go(isRankPopup ? 'rank' : (pagesInclude(hash) ? hash : 'home'));
    startPolling();
  };
  function pagesInclude(t) { return ['home', 'calendar', 'secretary', 'diagnosis', 'care', 'weekly', 'rank', 'send', 'fee', 'contract'].includes(t); }

  function refreshPages() {
    Object.values(App.state.pages).forEach(p => { if (p.refresh) { try { p.refresh(); } catch (e) { console.error(e); } } });
  }

  function startPolling() {
    setInterval(async () => {
      // 자정이 지나면 '오늘'을 새 날짜로 바꾸고 화면을 다시 그린다.
      const today = isoToday();
      if (today !== App.state.today) {
        App.state.today = today;
        App.loadSkipped();
        App.renderChrome();
        refreshPages();
        if (App.state.pages.home && App.state.pages.home.render) { try { App.state.pages.home.render(); } catch (e) { } }
      }
      if (!App.state.memo || !App.state.memo.connected) return;
      if (!App.canAutoRefresh()) return;
      try {
        const d = await App.api('/api/memo/stat');
        const m = d.memo || {};
        if (!m.connected) {
          if (App.state.memo.connected) { App.state.memo = m; App.renderChrome(); App.toast('메모 연결이 끊겼습니다. 설정에서 다시 연결해 주세요.', true); }
          return;
        }
        if (m.mtime !== App.state.memo.mtime || m.size !== App.state.memo.size) {
          // 메모가 밖에서 바뀌면 내용만 갱신하면 화면이 그대로다. 다시 그리고 목록도 새로 읽는다.
          const info = await App.loadMemo(true);
          if (info && info.connected) refreshPages();
        }
      } catch (e) { /* 조용히 */ }
    }, 4000);
  }

  /* ── 전역 단축키 ─────────────────────────────────────────── */
  document.addEventListener('keydown', e => {
    const typing = /^(INPUT|TEXTAREA|SELECT)$/.test((e.target.tagName || '')) || e.target.isContentEditable;
    if (e.key === 'Escape') {
      App.closeDrawer();
      $('#searchModal').classList.add('hidden');
      $('#settingsModal').classList.add('hidden');
      const zm = $('#zzModal'); if (zm) zm.classList.add('hidden');
      return;
    }
    if (typing) return;
    if (e.key === '/') { e.preventDefault(); $('#searchModal').classList.remove('hidden'); const b = $('#searchBig'); b.value = ''; b.focus(); renderSearch(''); return; }
    if (App.state.tab === 'home' && (e.key === 'j' || e.key === 'k')) {
      e.preventDefault(); App.state.pages.home && App.state.pages.home.move(e.key === 'j' ? 1 : -1);
    }
    if (App.state.tab === 'home' && e.key === 'Enter') {
      const page = App.state.pages.home;
      if (page && page.openSelected) { e.preventDefault(); page.openSelected(); }
    }
  });

  /* ── 검색 모달 ───────────────────────────────────────────── */
  function renderSearch(q) {
    const box = $('#searchResults');
    const needle = (q || '').trim().toLowerCase().replace(/\s+/g, '');
    const list = Object.values(App.state.clients || {});
    const hits = !needle ? list.slice(0, 12) : list.filter(c => {
      const hay = [c.name, c.manager, c.address, c.phone, c.place].join(' ').toLowerCase().replace(/\s+/g, '');
      return hay.includes(needle);
    }).slice(0, 20);
    box.innerHTML = hits.map(c => {
      const dec = c.decision ? ' ★' : '';
      return `<button type="button" class="sr" data-key="${escapeHtml(App.clientKey(c))}"><b>${escapeHtml(c.name)}${dec}</b><span>${escapeHtml([c.manager, App.regionOf(c)].filter(Boolean).join(' · '))}</span></button>`;
    }).join('') || `<div class="empty small">찾는 업체가 없습니다.</div>`;
    $$('.sr', box).forEach(b => b.onclick = () => {
      const c = App.state.clients[b.dataset.key];
      $('#searchModal').classList.add('hidden');
      if (c) App.openDrawer(c, null);
    });
  }
  const searchBig = $('#searchBig');
  if (searchBig) searchBig.addEventListener('input', e => renderSearch(e.target.value));
  $('#btnSearch').onclick = () => {
    $('#searchModal').classList.remove('hidden');
    const b = $('#searchBig'); b.value = ''; renderSearch(''); b.focus();
  };
  $('#searchModal').addEventListener('click', e => { if (e.target.id === 'searchModal') e.currentTarget.classList.add('hidden'); });

  /* ── 상단 버튼 ───────────────────────────────────────────── */
  $$('#nav button').forEach(b => b.onclick = () => {
    if (b.dataset.tab === 'rank' && !new URLSearchParams(location.search).get('popup')) {
      const w = window.open(`${location.pathname}?popup=rank#rank`, 'bonzilRankPopup', 'width=1180,height=860,resizable=yes,scrollbars=yes');
      if (w) {
        try { w.focus(); } catch (e) {}
        return;
      }
      App.toast('팝업이 차단되어 현재 창에서 순위 추적을 엽니다.');
    }
    App.go(b.dataset.tab);
    if (b.dataset.sub) {
      const subBtn = $(`#page-${b.dataset.tab} [data-sec="${b.dataset.sub}"], #page-${b.dataset.tab} .subtabs button[data-sub="${b.dataset.sub}"]`);
      if (subBtn) subBtn.click();
    }
    $$('#nav button').forEach(x => x.classList.toggle('on', x === b));
  });
  $('#brandHome').onclick = () => App.go('home');
  $('#memoChip').onclick = () => { App.state.pages.settings ? App.state.pages.settings.open(true) : null; };
  $('#btnSettings').onclick = () => { App.state.pages.settings ? App.state.pages.settings.open() : null; };
  $('#dwClose').onclick = () => App.closeDrawer();

  /* ── 스킨(테마) 전환 ─────────────────────────────────────── */
  const THEMES = [
    { id: 'ivory', label: '아이보리' },
    { id: 'midnight', label: '미드나잇' },
    { id: 'classic', label: '클래식' },
  ];
  function applyTheme(id) {
    const t = THEMES.find(x => x.id === id) || THEMES[0];
    if (t.id === 'ivory') document.documentElement.removeAttribute('data-theme');
    else document.documentElement.setAttribute('data-theme', t.id);
    if ($('#themeLabel')) $('#themeLabel').textContent = t.label;
    try { localStorage.setItem('bonjil-sotong-theme', t.id); } catch (e) { }
  }
  applyTheme((() => { try { return localStorage.getItem('bonjil-sotong-theme') || 'ivory'; } catch (e) { return 'ivory'; } })());
  if ($('#themeBtn')) $('#themeBtn').onclick = () => {
    const cur = document.documentElement.getAttribute('data-theme') || 'ivory';
    const idx = THEMES.findIndex(x => x.id === cur);
    const next = THEMES[(idx + 1) % THEMES.length];
    applyTheme(next.id);
    App.toast(`스킨 변경: ${next.label}`);
  };

  document.addEventListener('DOMContentLoaded', App.boot);
  window.addEventListener('hashchange', () => {
    const t = location.hash.replace('#', '');
    if (pagesInclude(t) && t !== App.state.tab) App.go(t);
  });
})();
