/* ─────────────────────────────────────────────────────────────
   alerts.js — 재통·오늘 할 일 알림 (브라우저 알림 + 화면 배너 + 소리)
   20초마다 확인하고, 5분 전과 정각에 알린다. 같은 알림은 하루에 한 번.
   ───────────────────────────────────────────────────────────── */
(function () {
  'use strict';
  const App = window.App, $ = App.$, esc = App.util.escapeHtml;
  const state = App.state;
  const POLL = 20000;

  const on = () => { try { return localStorage.getItem('sotong:notify') === '1'; } catch (e) { return false; } };
  const setOn = v => { try { localStorage.setItem('sotong:notify', v ? '1' : '0'); } catch (e) { } };

  function todayKey() { return 'sotong:alerted:' + state.today; }
  function fired() {
    try { return new Set(JSON.parse(localStorage.getItem(todayKey()) || '[]')); } catch (e) { return new Set(); }
  }
  function markFired(set) {
    try { localStorage.setItem(todayKey(), JSON.stringify([...set].slice(-200))); } catch (e) { }
  }

  function label() {
    const b = $('#notifyToggle');
    if (!b) return;
    const granted = ('Notification' in window) && Notification.permission === 'granted';
    b.classList.toggle('on', on());
    b.setAttribute('aria-pressed', String(on()));
    const t = b.querySelector('.nt-label');
    if (t) t.textContent = on() ? (granted ? '알림 켜짐' : '화면 알림만') : '알림 켜기';
    b.title = on()
      ? '재통·오늘 할 일을 5분 전과 정각에 알립니다. 끄려면 누르세요.'
      : '누르면 브라우저 알림을 허용하고 재통·할 일 알림을 켭니다.';
  }

  async function toggle() {
    if (on()) {
      setOn(false);
      label();
      App.toast('알림을 껐습니다.');
      return;
    }
    setOn(true);
    if ('Notification' in window && Notification.permission === 'default') {
      try { await Notification.requestPermission(); } catch (e) { }
    }
    label();
    const granted = ('Notification' in window) && Notification.permission === 'granted';
    App.toast(granted ? '알림을 켰습니다. 재통 5분 전과 정각에 알려 드립니다.'
      : '알림을 켰습니다. 브라우저가 알림을 막아 화면 배너로 알려 드립니다.', !granted);
    poll(true);
  }

  function notify(title, body, clientKey) {
    if ('Notification' in window && Notification.permission === 'granted' && on()) {
      try {
        const n = new Notification(title, { body, tag: 'sotong-' + (clientKey || body).slice(0, 40), silent: false });
        n.onclick = () => {
          window.focus();
          if (clientKey && state.clients[clientKey]) App.openDrawer(state.clients[clientKey], null);
          n.close();
        };
      } catch (e) { }
    }
    banner(title, body, clientKey);
    if (App.beep) App.beep(2);
  }

  function banner(title, body, clientKey) {
    const host = $('#alertHost');
    if (!host) return;
    const el = document.createElement('div');
    el.className = 'alert-card';
    el.innerHTML = `<div class="alert-ico">🔔</div>
      <div class="alert-body"><b>${esc(title)}</b><span>${esc(body)}</span></div>
      ${clientKey ? '<button type="button" class="ghost small" data-open>업체 열기</button>' : ''}
      <button type="button" class="alert-x" aria-label="닫기">✕</button>`;
    host.appendChild(el);
    requestAnimationFrame(() => el.classList.add('in'));
    const close = () => { el.classList.remove('in'); setTimeout(() => el.remove(), 250); };
    const x = el.querySelector('.alert-x'); if (x) x.onclick = close;
    const op = el.querySelector('[data-open]');
    if (op) op.onclick = () => {
      close();
      if (clientKey && state.clients[clientKey]) App.openDrawer(state.clients[clientKey], null);
    };
    setTimeout(close, 22000);
  }

  function minutesOf(t) {
    const m = String(t || '').match(/^(\d{1,2}):(\d{2})$/);
    return m ? Number(m[1]) * 60 + Number(m[2]) : null;
  }

  function poll(force) {
    if (!on()) return;
    if (!state.data || !state.data.rows) return;
    const now = new Date();
    const nowMin = now.getHours() * 60 + now.getMinutes();
    const dones = fired();
    let changed = false;

    const due = [];
    (state.data.rows || []).forEach(row => {
      if (row.day !== state.today) return;
      if (App.isDoneRow(row)) return;
      const mins = minutesOf(row.time);
      if (mins == null) return;
      const key = `${App.clientKey(row)}|${row.day}|${row.time}`;
      if (nowMin >= mins - 5 && nowMin <= mins + 30) {
        const pre = nowMin < mins;
        const id = key + (pre ? '|pre' : '|now');
        if (!dones.has(id)) { due.push({ row, pre, id }); }
      }
    });
    due.slice(0, 4).forEach(({ row, pre, id }) => {
      dones.add(id);
      changed = true;
      const name = row.name || '업체';
      const c = state.clients[App.clientKey(row)] || null;
      notify(pre ? `${row.time} 재통 5분 전` : `${row.time} 재통 시간입니다`,
        pre ? `${name} 대표님께 ${row.time}에 전화하기로 했습니다.` : `${name} 대표님께 전화할 시간입니다.`,
        App.clientKey(row));
      if (c) state.selectedRow = { key: App.clientKey(row), row, client: c };
    });

    // 오늘 할 일(발표 전화) — 하루 한 번, 오전 8시 30분 이후
    const anns = (state.data.rows || []).filter(r => r.kind === 'announcement' && r.day === state.today && !App.isDoneRow(r));
    const todoId = 'todo|' + state.today;
    if (anns.length && nowMin >= 8 * 60 + 30 && (!dones.has(todoId) || force)) {
      dones.add(todoId);
      changed = true;
      notify('오늘 할 일 · 발표 전화', `${anns.slice(0, 4).map(r => r.name).join(', ')}${anns.length > 4 ? ' 외 ' + (anns.length - 4) + '곳' : ''} — 오늘 전화할 업체 ${anns.length}곳입니다.`);
    }
    if (changed) markFired(dones);
    label();
  }

  function bind() {
    const btn = $('#notifyToggle');
    if (btn) btn.onclick = toggle;
    label();
    setInterval(() => poll(false), POLL);
    document.addEventListener('visibilitychange', () => { if (!document.hidden) poll(false); });
    setTimeout(() => poll(false), 4000);
  }

  App.alerts = { poll, notify, toggle, isOn: on };
  document.addEventListener('DOMContentLoaded', bind);
})();
