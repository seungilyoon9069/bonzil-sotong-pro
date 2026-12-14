/* ─────────────────────────────────────────────────────────────
   calendar.js — 월 달력 · 발표/전화/재통 · .ics 내보내기
   ───────────────────────────────────────────────────────────── */
(function () {
  'use strict';
  const App = window.App, $ = App.$, $$ = App.$$, MC = window.MemoCore;
  const U = App.util, esc = U.escapeHtml;
  const state = App.state;

  const view = { y: 0, m: 0, selected: '' };

  function rows() { return (state.data && state.data.rows) || []; }
  function callRows() { return rows().filter(r => !r.kind); }
  function annRows() { return rows().filter(r => r.kind === 'announcement'); }
  function clientOf(r) { return state.clients[MC.clientKey(r)] || null; }

  function ensureView() {
    if (view.y) return;
    const d = new Date();
    view.y = d.getFullYear();
    view.m = d.getMonth() + 1;
    view.selected = state.today;
  }

  function ymKey(y, m) { return `${y}-${U.pad(m)}`; }

  function dayItems(day) {
    const out = { ann: [], call: [], cb: [] };
    annRows().filter(r => r.announcedOn === day).forEach(r => out.ann.push(r));
    // 발표 행(announcement)의 day 는 '+3영업일 전화 대상일'이다. 전화 목록에도 넣는다.
    rows().filter(r => r.day === day).forEach(r => {
      if (r.time) out.cb.push(r); else out.call.push(r);
    });
    return out;
  }

  function render() {
    ensureView();
    $('#calTitle').textContent = `${view.y}년 ${view.m}월`;
    renderGrid();
    renderDay();
  }

  function doneDaysKey() { return 'bonjil-cal-done-days:' + ((state.memo && state.memo.path) || 'default'); }
  function doneDaysSet() {
    const s = new Set();
    const addArr = arr => { if (Array.isArray(arr)) arr.forEach(d => { if (d) s.add(d); }); };
    try { addArr(JSON.parse(localStorage.getItem(doneDaysKey()) || '[]')); } catch (e) { }
    try { addArr(JSON.parse(localStorage.getItem('bonjil-cal-done-days:global') || '[]')); } catch (e) { }
    for (let i = 0; i < localStorage.length; i++) {
      const k = localStorage.key(i) || '';
      if (k.startsWith('bonjil-cal-done-days:')) {
        try { addArr(JSON.parse(localStorage.getItem(k) || '[]')); } catch (e) { }
      }
    }
    return s;
  }
  function toggleDoneDay(day) {
    const set = doneDaysSet();
    const adding = !set.has(day);
    if (adding) set.add(day); else set.delete(day);
    const arr = [...set];
    try {
      localStorage.setItem(doneDaysKey(), JSON.stringify(arr));
      localStorage.setItem('bonjil-cal-done-days:global', JSON.stringify(arr));
    } catch (e) { }
    if (App.syncUiStateToServer) App.syncUiStateToServer({ done_days: arr });
    return adding;
  }

  function renderGrid() {
    const grid = $('#calGrid');
    const doneSet = doneDaysSet();
    const cells = [];
    ['일', '월', '화', '수', '목', '금', '토'].forEach((d, i) => {
      cells.push(`<div class="cal-dow ${i === 0 ? 'sun' : i === 6 ? 'sat' : ''}">${d}</div>`);
    });
    const first = new Date(view.y, view.m - 1, 1);
    const start = new Date(first);
    start.setDate(1 - first.getDay());
    const today = state.today;
    for (let i = 0; i < 42; i++) {
      const d = new Date(start);
      d.setDate(start.getDate() + i);
      const iso = U.isoToday(d);
      const inMonth = d.getMonth() === view.m - 1;
      const items = dayItems(iso);
      const isX = r => App.xMark ? App.xMark.isX(r) : false;
      const annOpen = items.ann.filter(r => !isX(r)).length;
      const callOpen = items.call.filter(r => !isX(r)).length;
      const cbOpen = items.cb.filter(r => !isX(r)).length;
      const tags = [];
      const pushTag = (cls, label) => { if (tags.length < 3) tags.push(`<span class="cal-tag ${cls}">${esc(label)}</span>`); };
      if (annOpen) pushTag('ann', `발표 ${annOpen}`);
      if (callOpen) pushTag('call', `전화 ${callOpen}`);
      if (cbOpen) pushTag('cb', `재통 ${cbOpen}`);
      const more = (annOpen + callOpen + cbOpen) - tags.length;
      const decToday = Object.values(state.clients || {}).filter(c => c.decision && ((c.history || [])[0] || {}).day === iso).length;
      const dayKeys = new Set([...items.ann, ...items.call, ...items.cb].map(r => MC.clientKey(r)).filter(Boolean));
      let xCount = 0;
      dayKeys.forEach(k => { if (App.xMark && App.xMark.isX(k)) xCount++; });
      const allX = dayKeys.size > 0 && xCount === dayKeys.size;
      const isDoneDay = doneSet.has(iso) || allX;
      const xBadge = isDoneDay
        ? '<span class="cal-x-all">✕</span>'
        : (xCount > 0 ? `<span class="cal-x-part">✕${xCount}</span>` : '');
      cells.push(`<div class="cal-cell${inMonth ? '' : ' out'}${iso === today ? ' today' : ''}${iso === view.selected ? ' sel' : ''}${isDoneDay ? ' done-day' : ''}" data-day="${iso}" tabindex="0">
        <div class="cal-day"><span>${d.getDate()}</span>${decToday ? '<em>★</em>' : ''}${xBadge}</div>
        <div class="cal-tags">${tags.join('')}${more > 0 ? `<span class="cal-more">+${more}</span>` : ''}</div>
      </div>`);
    }
    grid.innerHTML = cells.join('');
    $$('.cal-cell', grid).forEach(el => el.onclick = () => {
      const day = el.dataset.day;
      view.selected = day;
      // 다른 달 칸을 누르면 그 달로 이동한다(연속 탐색).
      const [y, m] = day.split('-').map(Number);
      if (y !== view.y || m !== view.m) { view.y = y; view.m = m; }
      render();
      const sel = $(`.cal-cell[data-day="${day}"]`);
      if (sel) sel.scrollIntoView({ block: 'nearest' });
    });
  }

  function renderDay() {
    const day = view.selected || state.today;
    const d = new Date(day + 'T12:00:00');
    $('#dayTitle').textContent = `${d.getMonth() + 1}월 ${d.getDate()}일 ${'일월화수목금토'[d.getDay()]}요일`;
    const items = dayItems(day);
    const total = items.ann.length + items.call.length + items.cb.length;
    const isX = r => App.xMark ? App.xMark.isX(r) : false;
    const annOpen = items.ann.filter(r => !isX(r)).length, annX = items.ann.length - annOpen;
    const callOpen = items.call.filter(r => !isX(r)).length, callX = items.call.length - callOpen;
    const cbOpen = items.cb.filter(r => !isX(r)).length, cbX = items.cb.length - cbOpen;
    const dayKeys = new Set([...items.ann, ...items.call, ...items.cb].map(r => MC.clientKey(r)).filter(Boolean));
    let xCount = 0;
    dayKeys.forEach(k => { if (App.xMark && App.xMark.isX(k)) xCount++; });
    $('#daySummary').textContent = `${day} · 발표 ${annOpen}${annX ? `(✕${annX})` : ''} · 전화 ${callOpen}${callX ? `(✕${callX})` : ''} · 재통 ${cbOpen}${cbX ? `(✕${cbX})` : ''}${xCount ? ` · 총 ✕${xCount}` : ''}`;
    const doneBtn = $('#dayDoneBtn');
    if (doneBtn) {
      const isDone = doneDaysSet().has(day);
      doneBtn.classList.toggle('on', isDone);
      doneBtn.textContent = isDone ? '✓ 확인 완료 (해제)' : '✓ 확인 완료';
      doneBtn.onclick = () => {
        const added = toggleDoneDay(day);
        App.toast(added ? `${day} · 확인 완료로 표시했습니다.` : `${day} · 확인 완료 표시를 해제했습니다.`);
        renderGrid();
        renderDay();
      };
    }
    const box = $('#dayList');
    if (!total) {
      box.innerHTML = '<div class="empty small">이 날짜에 잡힌 일정이 없습니다.</div>';
      return;
    }
    const ordered = [];
    const group = (title, list, cls) => {
      if (!list.length) return '';
      const openN = list.filter(r => !isX(r)).length;
      const xN = list.length - openN;
      return `<div class="day-group-title">${title} · ${openN}${xN ? ` (✕${xN})` : ''}</div>` + list.map(r => {
        const c = clientOf(r);
        const done = !!r.memoDone;
        const key = MC.clientKey(r);
        const markedX = App.xMark ? App.xMark.isX(r) : false;
        const idx = ordered.length;
        ordered.push({ key, client: c, row: r });
        return `<div class="day-item${markedX ? ' is-x' : ''}" data-idx="${idx}" data-key="${esc(key)}" data-day="${esc(r.day || '')}">
          <b><span class="day-name">${esc(r.name)}</span> ${r.time ? `<span class="badge time">${esc(r.time)}</span>` : ''} ${done ? '<span class="badge">기록됨</span>' : ''}<button type="button" class="day-x-btn${markedX ? ' on' : ''}" data-x="${esc(key)}" title="이 업체 ✕ 표시">✕</button></b>
          <span>${esc([(c || {}).manager, cls === 'ann' ? '발표일' : cls === 'cb' ? '재통 예약' : '전화 대상'].filter(Boolean).join(' · '))}</span>
        </div>`;
      }).join('');
    };
    box.innerHTML = group('발표', items.ann, 'ann') + group('재통', items.cb, 'cb') + group('전화', items.call, 'call');
    state.calendarDrawerList = ordered.filter(x => x.client);
    $$('.day-x-btn', box).forEach(btn => btn.onclick = e => {
      e.stopPropagation();
      if (App.xMark) App.xMark.toggle(btn.dataset.x);
      renderGrid();
      renderDay();
    });
    $$('.day-item', box).forEach(el => el.onclick = () => {
      const it = ordered[Number(el.dataset.idx)];
      const c = (it && it.client) || state.clients[el.dataset.key];
      const r = (it && it.row) || rows().find(x => MC.clientKey(x) === el.dataset.key && x.day === el.dataset.day) || null;
      if (c) state.pages.home.openDrawer(c, r, 'calendar');
    });
  }

  /* ── .ics ─────────────────────────────────────────────────── */
  function icsTime(day, time) {
    if (time) return `DTSTART;TZID=Asia/Seoul:${day.replace(/-/g, '')}T${time.replace(':', '')}00`;
    return `DTSTART;VALUE=DATE:${day.replace(/-/g, '')}`;
  }
  function fold(line) {
    const out = [];
    let s = line;
    while (s.length > 73) { out.push(s.slice(0, 73)); s = ' ' + s.slice(73); }
    out.push(s);
    return out.join('\r\n');
  }
  function buildIcs(scope) {
    const nowStamp = new Date().toISOString().replace(/[-:]/g, '').split('.')[0] + 'Z';
    const lines = [
      'BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//Bonzil//Sotong PRO//KO',
      'CALSCALE:GREGORIAN', 'METHOD:PUBLISH', 'X-WR-CALNAME:소통달력 PRO',
    ];
    const seen = new Set();
    const add = (day, time, summary, desc) => {
      if (!day) return;
      if (scope === 'month' && day.slice(0, 7) !== ymKey(view.y, view.m)) return;
      const id = `${day}|${time}|${summary}`;
      if (seen.has(id)) return;
      seen.add(id);
      const uid = 'sotong-' + Math.abs(hash(id)) + '@bonzil';
      lines.push('BEGIN:VEVENT');
      lines.push(fold(icsTime(day, time)));
      lines.push('DTSTAMP:' + nowStamp);
      lines.push('UID:' + uid);
      lines.push(fold('SUMMARY:' + summary));
      if (desc) lines.push(fold('DESCRIPTION:' + desc.replace(/\n/g, '\\n')));
      lines.push('END:VEVENT');
    };
    annRows().forEach(r => {
      const c = clientOf(r) || {};
      add(r.announcedOn, '', `[발표] ${r.name}`, [c.manager, c.address].filter(Boolean).join(' · '));
    });
    callRows().forEach(r => {
      const c = clientOf(r) || {};
      add(r.day, r.time || '', r.time ? `[재통] ${r.name}` : `[전화] ${r.name}`, [c.manager, c.phone].filter(Boolean).join(' · '));
    });
    lines.push('END:VCALENDAR');
    return lines.join('\r\n');
  }
  function hash(s) { let h = 0; for (let i = 0; i < s.length; i++) { h = (h << 5) - h + s.charCodeAt(i); h |= 0; } return h; }

  function download(name, text) {
    const blob = new Blob(['\ufeff' + text], { type: 'text/calendar;charset=utf-8' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = name;
    document.body.appendChild(a); a.click();
    setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 500);
  }

  const INFORM_KEY = 'bonjil-inform-personal:pro';
  const CAL_INFORM_CLOSED = 'bonjil-inform-cal-closed';

  function setCalInformOpen(open) {
    const layout = $('#calLayout');
    const panel = $('#calInformPanel');
    const reopen = $('#calInformOpen');
    const toggle = $('#calInformToggle');
    if (panel) panel.classList.toggle('collapsed', !open);
    if (layout) layout.classList.toggle('with-inform', open);
    if (reopen) reopen.classList.toggle('hidden', open);
    if (toggle) toggle.setAttribute('aria-expanded', open ? 'true' : 'false');
    try { localStorage.setItem(CAL_INFORM_CLOSED, open ? '0' : '1'); } catch (e) { }
  }

  const INFORM_SUB_KEY = 'bonjil-inform-sub:pro';
  const INFORM_SUB_CLOSED = 'bonjil-inform-sub-closed';

  function setCalSubOpen(open) {
    const subField = $('#calInformSubText');
    const subToggle = $('#calInformSubToggle');
    if (subField) subField.classList.toggle('hidden', !open);
    if (subToggle) {
      subToggle.textContent = open ? '접기' : '열기';
      subToggle.setAttribute('aria-expanded', open ? 'true' : 'false');
    }
    try { localStorage.setItem(INFORM_SUB_CLOSED, open ? '0' : '1'); } catch (e) { }
  }

  function syncCalInform() {
    const field = $('#calInformText');
    const subField = $('#calInformSubText');
    if (!field) return;
    try {
      const saved = localStorage.getItem(INFORM_KEY);
      if (saved != null && field.value !== saved) field.value = saved;
      if (subField) {
        const subSaved = localStorage.getItem(INFORM_SUB_KEY);
        if (subSaved != null && subField.value !== subSaved) subField.value = subSaved;
        setCalSubOpen(localStorage.getItem(INFORM_SUB_CLOSED) !== '1');
      }
      const closed = localStorage.getItem(CAL_INFORM_CLOSED) === '1';
      setCalInformOpen(!closed);
    } catch (e) { setCalInformOpen(true); }
  }

  function wireCalInform() {
    const field = $('#calInformText');
    const subField = $('#calInformSubText');
    const subToggle = $('#calInformSubToggle');
    const status = $('#calInformStatus');
    const toggle = $('#calInformToggle');
    const reopen = $('#calInformOpen');
    const reset = $('#calInformReset');
    const panel = $('#calInformPanel');
    const layout = $('#calLayout');

    const resetWidth = () => {
      const defaultW = 280;
      if (panel) {
        panel.style.width = defaultW + 'px';
        panel.style.removeProperty('height');
      }
      if (layout) layout.style.setProperty('--inform-w', defaultW + 'px');
      const workGrid = $('.work-grid');
      if (workGrid) workGrid.style.setProperty('--inform-w', defaultW + 'px');
      try { localStorage.setItem('bonjil-inform-size', JSON.stringify({ w: defaultW })); } catch (e) { }
      App.toast('인폼 너비를 기본 크기(280px)로 초기화했습니다.');
    };

    if (reset) reset.onclick = resetWidth;
    if (toggle) toggle.onclick = () => setCalInformOpen(false);
    if (reopen) reopen.onclick = () => setCalInformOpen(true);
    if (subToggle) subToggle.onclick = () => setCalSubOpen(subField && subField.classList.contains('hidden'));
    if (field) {
      field.addEventListener('input', () => {
        try {
          localStorage.setItem(INFORM_KEY, field.value);
          const homeField = $('#informText');
          if (homeField && homeField.value !== field.value) homeField.value = field.value;
          if (status) status.textContent = '저장됨 · ' + new Date().toTimeString().slice(0, 5);
        } catch (e) { }
      });
    }
    if (subField) {
      subField.addEventListener('input', () => {
        try {
          localStorage.setItem(INFORM_SUB_KEY, subField.value);
          const homeSub = $('#informSubText');
          if (homeSub && homeSub.value !== subField.value) homeSub.value = subField.value;
          if (status) status.textContent = '저장됨 · ' + new Date().toTimeString().slice(0, 5);
        } catch (e) { }
      });
    }
    const saveCalSize = (patch) => {
      try {
        const cur = JSON.parse(localStorage.getItem('bonjil-inform-size') || '{}') || {};
        localStorage.setItem('bonjil-inform-size', JSON.stringify(Object.assign(cur, patch)));
      } catch (e) { }
    };
    try {
      const saved = JSON.parse(localStorage.getItem('bonjil-inform-size') || 'null');
      const maxInit = Math.max(240, Math.round(window.innerWidth * 0.36));
      const w = (saved && saved.w) ? Math.min(Math.max(210, Number(saved.w)), maxInit) : 280;
      if (layout) layout.style.setProperty('--inform-w', w + 'px');
      if (panel) {
        panel.style.width = w + 'px';
        if (saved && saved.h) panel.style.setProperty('--inform-h', saved.h + 'px');
        if (saved && saved.subH) panel.style.setProperty('--sub-h', saved.subH + 'px');
      }
    } catch (e) { }
    if (panel && layout && typeof ResizeObserver !== 'undefined') {
      let rt = null;
      new ResizeObserver(() => {
        if (panel.classList.contains('collapsed')) return;
        const w = Math.round(panel.getBoundingClientRect().width);
        const h = Math.round(panel.getBoundingClientRect().height);
        const maxAllowed = Math.max(240, Math.round(window.innerWidth * 0.40));
        const clampedW = Math.min(Math.max(210, w), maxAllowed);
        layout.style.setProperty('--inform-w', clampedW + 'px');
        const workGrid = $('.work-grid');
        if (workGrid) workGrid.style.setProperty('--inform-w', clampedW + 'px');
        clearTimeout(rt);
        rt = setTimeout(() => {
          saveCalSize({ w: clampedW, h });
        }, 100);
      }).observe(panel);
    }
    if (panel) {
      const subHead = panel.querySelector('.inform-sub-head');
      if (subHead && subField) {
        subHead.addEventListener('mousedown', (e) => {
          if (e.target.closest('button') || subField.classList.contains('hidden')) return;
          e.preventDefault();
          const startY = e.clientY;
          const startH = Math.round(subField.getBoundingClientRect().height) || 110;
          const maxH = Math.max(120, Math.round(panel.getBoundingClientRect().height) - 180);
          let lastH = startH;
          const onMove = (ev) => {
            lastH = Math.min(maxH, Math.max(44, startH + (startY - ev.clientY)));
            panel.style.setProperty('--sub-h', lastH + 'px');
            const homePanel = $('#informPanel');
            if (homePanel) homePanel.style.setProperty('--sub-h', lastH + 'px');
          };
          const onUp = () => {
            window.removeEventListener('mousemove', onMove);
            window.removeEventListener('mouseup', onUp);
            saveCalSize({ subH: lastH });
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
            const homePanel = $('#informPanel');
            if (homePanel) homePanel.style.setProperty('--inform-h', lastH + 'px');
          };
          const onUp = () => {
            window.removeEventListener('mousemove', onMove);
            window.removeEventListener('mouseup', onUp);
            saveCalSize({ h: lastH });
          };
          window.addEventListener('mousemove', onMove);
          window.addEventListener('mouseup', onUp);
        });
      }
    }
    syncCalInform();
  }

  $('#calPrev').onclick = () => { view.m--; if (view.m < 1) { view.m = 12; view.y--; } render(); };
  $('#calNext').onclick = () => { view.m++; if (view.m > 12) { view.m = 1; view.y++; } render(); };
  $('#calToday').onclick = () => { const d = new Date(); view.y = d.getFullYear(); view.m = d.getMonth() + 1; view.selected = state.today; render(); };
  $('#icsMonth').onclick = () => download(`소통달력_${view.y}-${U.pad(view.m)}.ics`, buildIcs('month'));
  $('#icsAll').onclick = () => download('소통달력_전체.ics', buildIcs('all'));
  wireCalInform();

  // 화면 전환 때 부르는 이름은 이 안의 render() 다. (예전에 renderMonth() 로 잘못 적혀 있어 달력이 비어 있었다)
  App.register('calendar', { render: () => { if (state.tab !== 'calendar') return; syncCalInform(); render(); }, refresh: () => { if (state.tab !== 'calendar') return; syncCalInform(); render(); } });
})();
