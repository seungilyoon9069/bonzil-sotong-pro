/* ══════════════════════════════════════════════════════════════
   rank.js — 애드로그식 네이버 플레이스 · 실시간예약 순위 추적기
   ══════════════════════════════════════════════════════════════ */
(function () {
  'use strict';

  const App = window.App, $ = App.$, $$ = App.$$;
  const esc = App.util.escapeHtml;

  let currentRec = null;
  let timer = null;

  async function api(path, opts) { return App.api(path, opts); }

  function fillClientPicker() {
    const sel = $('#rkClientPick');
    if (!sel) return;
    const clients = Object.values((App.state && App.state.clients) || {})
      .filter(c => c.place && window.MemoCore && window.MemoCore.placeLink(c.place))
      .sort((a, b) => String(a.name || '').localeCompare(String(b.name || ''), 'ko'));
    sel.innerHTML = '<option value="">메모 업체에서 고르기…</option>' +
      clients.map(c => `<option value="${esc(window.MemoCore.placeLink(c.place))}">${esc(c.name)}</option>`).join('');
  }

  async function loadList() {
    fillClientPicker();
    try {
      const d = await api('/api/rank/list');
      const items = d.items || [];
      const box = $('#rkSavedList');
      if (!box) return;
      if (!items.length) {
        box.innerHTML = '<div class="empty small">아직 추적 중인 업체가 없습니다. 위에서 플레이스 주소를 넣고 조회해 보세요.</div>';
        return;
      }
      box.innerHTML = items.map(it => `
        <div class="rk-saved-item${currentRec && currentRec.pid === it.pid ? ' on' : ''}" data-pid="${esc(it.pid)}">
          <div>
            <b>${esc(it.name)}</b>
            <span class="muted"> · 키워드 ${it.keyword_count}개 · 방문자 ${it.visitor_reviews} / 블로그 ${it.blog_reviews} · 최근 ${esc(it.last_checked || '-')}</span>
          </div>
          <div class="rk-saved-btns">
            <button type="button" class="ghost small" data-open="${esc(it.pid)}">보기</button>
            <button type="button" class="ghost small" data-del="${esc(it.pid)}">삭제</button>
          </div>
        </div>
      `).join('');
      $$('[data-open]', box).forEach(b => b.onclick = () => openRecord(b.dataset.open));
      $$('[data-del]', box).forEach(b => b.onclick = async () => {
        if (!confirm('이 업체의 순위 기록을 삭제할까요?')) return;
        await api('/api/rank/delete', { method: 'POST', body: { pid: b.dataset.del } });
        if (currentRec && currentRec.pid === b.dataset.del) {
          currentRec = null;
          $('#rkResultCard').classList.add('hidden');
        }
        loadList();
      });
    } catch (e) { /* 조용히 */ }
  }

  async function openRecord(pid) {
    try {
      const d = await api('/api/rank/detail/' + encodeURIComponent(pid));
      if (d && d.record) {
        currentRec = d.record;
        renderRecord();
      }
    } catch (e) { App.toast(e.message, true); }
  }

  function rankCell(entry, prevEntry) {
    if (!entry || !entry.rank) {
      return '<td class="rk-cell miss">-</td>';
    }
    const r = entry.rank;
    const br = entry.booking_rank;
    let delta = '';
    if (prevEntry && prevEntry.rank) {
      const diff = prevEntry.rank - r;
      if (diff > 0) delta = ` <span class="rk-up">▲${diff}</span>`;
      else if (diff < 0) delta = ` <span class="rk-dn">▼${Math.abs(diff)}</span>`;
    }
    const bk = br ? `<div class="rk-bk">예약 ${br}위</div>` : '';
    const cls = r <= 10 ? ' top10' : r <= 30 ? ' top30' : '';
    return `<td class="rk-cell${cls}"><b>${r}위</b>${delta}${bk}</td>`;
  }

  function renderRecord() {
    const card = $('#rkResultCard');
    if (!card || !currentRec) return;
    card.classList.remove('hidden');
    $('#rkTitle').textContent = `${currentRec.name || '업체'} · 순위 추적`;
    $('#rkSub').textContent = [currentRec.category, currentRec.address].filter(Boolean).join(' · ');
    $('#rkUrl').value = currentRec.url || '';
    $('#rkKeywords').value = (currentRec.keywords || []).join(', ');

    const dates = (currentRec.dates || []).slice(0, 14);
    const hist = currentRec.history || {};
    const kws = currentRec.keywords || [];

    const headCols = dates.map(d => {
      const h = hist[d] || {};
      return `<th><div>${esc(d.slice(5))}</div><div class="rk-rev">방${h.visitor_reviews ?? '-'} · 블${h.blog_reviews ?? '-'}</div></th>`;
    }).join('');

    const bodyRows = kws.map(kw => {
      const cells = dates.map((d, idx) => {
        const entry = ((hist[d] || {}).ranks || {})[kw];
        const prevD = dates[idx + 1];
        const prevEntry = prevD ? ((hist[prevD] || {}).ranks || {})[kw] : null;
        return rankCell(entry, prevEntry);
      }).join('');
      return `<tr><td class="rk-kw"><button type="button" class="rk-kw-btn" data-kw="${esc(kw)}">${esc(kw)}</button></td>${cells}</tr>`;
    }).join('');

    $('#rkTableWrap').innerHTML = dates.length
      ? `<table class="rk-table"><thead><tr><th>키워드 (누르면 상위 15곳)</th>${headCols}</tr></thead><tbody>${bodyRows}</tbody></table>`
      : '<div class="empty small">조회 기록이 없습니다.</div>';

    $$('.rk-kw-btn', $('#rkTableWrap')).forEach(b => b.onclick = () => showTop(b.dataset.kw));
    if (kws.length) showTop(kws[0]);
  }

  function showTop(kw) {
    const box = $('#rkTopBox');
    if (!box || !currentRec) return;
    const list = (currentRec.latest_top || {})[kw] || [];
    if (!list.length) {
      box.innerHTML = `<div class="muted">'${esc(kw)}' 상위 업체 데이터가 없습니다.</div>`;
      return;
    }
    box.innerHTML = `<div class="rk-top-head"><b>'${esc(kw)}' 상위 ${list.length}곳</b><span class="muted">방문자 리뷰 · 블로그 리뷰 · 실시간예약</span></div>` +
      `<div class="rk-top-list">` +
      list.map(it => {
        const isMe = String(it.id) === String(currentRec.pid);
        return `<div class="rk-top-row${isMe ? ' me' : ''}">
          <span class="rk-pos">${it.rank}위</span>
          <b class="rk-nm">${esc(it.name)}${isMe ? ' ★우리업체' : ''}</b>
          <span class="rk-meta">방 ${it.visitor_reviews} · 블 ${it.blog_reviews} · ${it.has_booking ? '예약ON' : '예약없음'}</span>
        </div>`;
      }).join('') +
      `</div>`;
  }

  async function runCheck(placeUrl, kwsText) {
    const url = (placeUrl || '').trim();
    if (!url) return App.toast('네이버 플레이스 주소를 넣어 주세요.', true);
    const btn = $('#rkRun');
    const msg = $('#rkMsg');
    if (btn) btn.disabled = true;
    if (msg) msg.textContent = '조회 중… (키워드 수에 따라 10~30초)';
    try {
      const { job } = await api('/api/rank/check', { method: 'POST', body: { place_url: url, keywords: kwsText || '' } });
      if (timer) clearInterval(timer);
      timer = setInterval(async () => {
        try {
          const j = await api('/api/diag/job/' + job);
          const logs = j.log || [];
          if (msg && logs.length) msg.textContent = logs[logs.length - 1];
          if (j.status === 'done') {
            clearInterval(timer); timer = null;
            if (btn) btn.disabled = false;
            currentRec = j.result;
            renderRecord();
            loadList();
            if (msg) msg.textContent = '조회 완료';
            App.toast((currentRec.name || '') + ' 순위 조회 완료');
          } else if (j.status === 'error') {
            clearInterval(timer); timer = null;
            if (btn) btn.disabled = false;
            if (msg) msg.textContent = j.error || '조회 실패';
            App.toast(j.error || '조회 실패', true);
          }
        } catch (e) { clearInterval(timer); timer = null; if (btn) btn.disabled = false; }
      }, 900);
    } catch (e) {
      if (btn) btn.disabled = false;
      if (msg) msg.textContent = '';
      App.toast(e.message, true);
    }
  }

  document.addEventListener('DOMContentLoaded', () => {
    const pick = $('#rkClientPick');
    if (pick) pick.addEventListener('change', () => { if (pick.value) $('#rkUrl').value = pick.value; });
    const runBtn = $('#rkRun');
    if (runBtn) runBtn.addEventListener('click', () => runCheck($('#rkUrl').value, $('#rkKeywords').value));
    const reBtn = $('#rkRefresh');
    if (reBtn) reBtn.addEventListener('click', () => {
      if (!currentRec) return;
      runCheck(currentRec.url || $('#rkUrl').value, $('#rkKeywords').value);
    });
  });

  App.register('rank', { render: loadList, refresh: loadList });
})();
