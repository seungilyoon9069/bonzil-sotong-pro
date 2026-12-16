/* ══════════════════════════════════════════════════════════════
   rank.js — 애드로그식 네이버 플레이스 · 실시간예약 순위 추적기
   ══════════════════════════════════════════════════════════════ */
(function () {
  'use strict';

  const App = window.App, $ = App.$, $$ = App.$$;
  const esc = App.util.escapeHtml;

  let currentRec = null;
  let timer = null;
  let viewMode = 'both'; // both | place | booking
  let captureMode = false;
  let savedItemsCache = [];

  async function api(path, opts) { return App.api(path, opts); }

  function getFilteredClients(query) {
    const q = (query || '').trim().toLowerCase();
    const clients = Object.values((App.state && App.state.clients) || {})
      .filter(c => c.place && window.MemoCore && window.MemoCore.placeLink(c.place))
      .sort((a, b) => String(a.name || '').localeCompare(String(b.name || ''), 'ko'));
    if (!q) return clients;
    return clients.filter(c =>
      String(c.name || '').toLowerCase().includes(q) ||
      String(c.memo || '').toLowerCase().includes(q)
    );
  }

  function fillClientPicker(query) {
    const sel = $('#rkClientPick');
    const hitsBox = $('#rkClientHits');
    const q = (query !== undefined ? query : ($('#rkClientSearch') && $('#rkClientSearch').value)) || '';
    const clients = getFilteredClients(q);
    if (sel) {
      const label = q.trim() ? `검색 결과 ${clients.length}개…` : `메모 업체에서 고르기 (${clients.length}개)…`;
      sel.innerHTML = `<option value="">${esc(label)}</option>` +
        clients.map(c => `<option value="${esc(window.MemoCore.placeLink(c.place))}">${esc(c.name)}</option>`).join('');
    }
    if (hitsBox) {
      if (!q.trim()) {
        hitsBox.classList.add('hidden');
        hitsBox.innerHTML = '';
      } else {
        hitsBox.classList.remove('hidden');
        if (!clients.length) {
          hitsBox.innerHTML = '<span class="muted" style="font-size:12px">검색된 메모 업체가 없습니다.</span>';
        } else {
          hitsBox.innerHTML = clients.slice(0, 14).map(c => {
            const url = window.MemoCore.placeLink(c.place);
            return `<button type="button" class="ghost small rk-hit-chip" data-url="${esc(url)}" data-name="${esc(c.name)}"
              style="border:1px solid #bfdbfe;background:#eff6ff;color:#1e40af;border-radius:999px;padding:4px 10px;font-size:12px">${esc(c.name)}</button>`;
          }).join('') + (clients.length > 14 ? `<span class="muted" style="font-size:11.5px;align-self:center">외 ${clients.length - 14}개</span>` : '');
          $$('.rk-hit-chip', hitsBox).forEach(b => b.onclick = () => {
            $('#rkUrl').value = b.dataset.url;
            $('#rkKeywords').value = '';
            App.toast(`'${b.dataset.name}' 선택됨 — 조회 버튼을 눌러 주세요.`);
          });
        }
      }
    }
  }

  function renderSavedList(items, query) {
    const box = $('#rkSavedList');
    if (!box) return;
    const q = (query !== undefined ? query : ($('#rkClientSearch') && $('#rkClientSearch').value) || '').trim().toLowerCase();
    const list = q ? (items || []).filter(it => String(it.name || '').toLowerCase().includes(q)) : (items || []);
    if (!list.length) {
      box.innerHTML = q
        ? '<div class="empty small">검색어와 일치하는 저장된 순위 기록이 없습니다.</div>'
        : '<div class="empty small">아직 추적 중인 업체가 없습니다. 위에서 플레이스 주소를 넣고 조회해 보세요.</div>';
      return;
    }
    box.innerHTML = list.map(it => `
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
  }

  async function loadList() {
    fillClientPicker();
    try {
      const d = await api('/api/rank/list');
      savedItemsCache = d.items || [];
      renderSavedList(savedItemsCache);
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
    if (!entry) return '<td class="rk-cell miss">-</td>';
    const r = entry.rank;
    const br = entry.booking_rank;
    const pr = prevEntry ? prevEntry.rank : null;
    const pbr = prevEntry ? prevEntry.booking_rank : null;

    const fmtDelta = (cur, prev) => {
      if (!cur || !prev) return '';
      const d = prev - cur;
      if (d > 0) return ` <span class="rk-up">▲${d}</span>`;
      if (d < 0) return ` <span class="rk-dn">▼${Math.abs(d)}</span>`;
      return '';
    };

    if (viewMode === 'place') {
      if (!r) return '<td class="rk-cell miss">-</td>';
      const cls = r <= 10 ? ' top10' : r <= 30 ? ' top30' : '';
      return `<td class="rk-cell${cls}"><b>${r}위</b>${fmtDelta(r, pr)}</td>`;
    }
    if (viewMode === 'booking') {
      if (!br) return '<td class="rk-cell miss">-</td>';
      const cls = br <= 10 ? ' top10' : br <= 30 ? ' top30' : '';
      return `<td class="rk-cell${cls}"><b>예약 ${br}위</b>${fmtDelta(br, pbr)}</td>`;
    }
    if (!r && !br) return '<td class="rk-cell miss">-</td>';
    const best = Math.min(r || 9999, br || 9999);
    const cls = best <= 10 ? ' top10' : best <= 30 ? ' top30' : '';
    const pLine = r ? `<div class="rk-pl">플 <b>${r}위</b>${fmtDelta(r, pr)}</div>` : '<div class="rk-pl miss">플 -</div>';
    const bLine = br ? `<div class="rk-bk">예 <b>${br}위</b>${fmtDelta(br, pbr)}</div>` : '';
    return `<td class="rk-cell${cls}">${pLine}${bLine}</td>`;
  }

  function sortedKeywords(kws, latestHist) {
    const ranks = (latestHist && latestHist.ranks) || {};
    return [...kws].sort((a, b) => {
      const ea = ranks[a] || {}, eb = ranks[b] || {};
      const va = viewMode === 'booking' ? (ea.booking_rank || 9999)
        : viewMode === 'place' ? (ea.rank || 9999)
        : Math.min(ea.rank || 9999, ea.booking_rank || 9999);
      const vb = viewMode === 'booking' ? (eb.booking_rank || 9999)
        : viewMode === 'place' ? (eb.rank || 9999)
        : Math.min(eb.rank || 9999, eb.booking_rank || 9999);
      return va - vb;
    });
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
    const latestHist = dates.length ? (hist[dates[0]] || {}) : {};
    const kws = sortedKeywords(currentRec.keywords || [], latestHist);

    const capArea = $('#rkCaptureArea');
    const repHead = $('#rkReportHead');
    if (capArea) capArea.classList.toggle('cap-on', captureMode);
    if (repHead) {
      repHead.classList.toggle('hidden', !captureMode);
      if (captureMode) {
        const modeLabel = viewMode === 'booking' ? '실시간예약 순위' : viewMode === 'place' ? '플레이스 순위' : '플레이스 · 실시간예약 순위';
        repHead.innerHTML = `<div><b>${esc(currentRec.name)}</b> · 네이버 ${esc(modeLabel)} 리포트</div><span>기준일 ${esc(dates[0] || '')} · (주)본질을 더하다</span>`;
      }
    }
    const topBox = $('#rkTopBox');
    if (topBox) topBox.classList.toggle('hidden', captureMode);

    const headCols = dates.map(d => {
      const h = hist[d] || {};
      const maxTot = Math.max(0, ...Object.values(h.ranks || {}).map(x => (x && x.total) || 0));
      return `<th><div>${esc(d.slice(5))}</div><div class="rk-rev">방${h.visitor_reviews ?? '-'} · 블${h.blog_reviews ?? '-'}${maxTot ? ` · ~${maxTot}위` : ''}</div></th>`;
    }).join('');

    const vols = currentRec.volumes || {};
    const bodyRows = kws.map(kw => {
      const v = vols[kw];
      const vTxt = typeof v === 'number' && v > 0 ? `${v.toLocaleString()}건` : '-';
      const cells = dates.map((d, idx) => {
        const entry = ((hist[d] || {}).ranks || {})[kw];
        const prevD = dates[idx + 1];
        const prevEntry = prevD ? ((hist[prevD] || {}).ranks || {})[kw] : null;
        return rankCell(entry, prevEntry);
      }).join('');
      return `<tr><td class="rk-kw"><button type="button" class="rk-kw-btn" data-kw="${esc(kw)}">${esc(kw)}</button></td><td class="rk-vol">${vTxt}</td>${cells}</tr>`;
    }).join('');

    $('#rkTableWrap').innerHTML = dates.length
      ? `<table class="rk-table"><thead><tr><th>키워드 (상위 순위순)</th><th>월간 검색량</th>${headCols}</tr></thead><tbody>${bodyRows}</tbody></table>`
      : '<div class="empty small">조회 기록이 없습니다.</div>';

    $$('.rk-kw-btn', $('#rkTableWrap')).forEach(b => b.onclick = () => showTop(b.dataset.kw));
    if (kws.length && !captureMode) showTop(kws[0]);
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
    const search = $('#rkClientSearch');
    if (search) search.addEventListener('input', () => {
      fillClientPicker(search.value);
      renderSavedList(savedItemsCache, search.value);
    });
    const pick = $('#rkClientPick');
    if (pick) pick.addEventListener('change', () => {
      if (pick.value) {
        $('#rkUrl').value = pick.value;
        $('#rkKeywords').value = '';
      }
    });
    const urlInput = $('#rkUrl');
    if (urlInput) urlInput.addEventListener('input', () => {
      if (currentRec && urlInput.value.trim() !== (currentRec.url || '').trim()) {
        $('#rkKeywords').value = '';
      }
    });
    const runBtn = $('#rkRun');
    if (runBtn) runBtn.addEventListener('click', () => runCheck($('#rkUrl').value, $('#rkKeywords').value));
    const reBtn = $('#rkRefresh');
    if (reBtn) reBtn.addEventListener('click', () => {
      if (!currentRec) return;
      runCheck(currentRec.url || $('#rkUrl').value, $('#rkKeywords').value);
    });
    $$('#rkModes [data-mode]').forEach(b => b.addEventListener('click', () => {
      viewMode = b.dataset.mode;
      $$('#rkModes [data-mode]').forEach(x => x.classList.toggle('on', x === b));
      renderRecord();
    }));
    const capBtn = $('#rkCapToggle');
    if (capBtn) capBtn.addEventListener('click', () => {
      captureMode = !captureMode;
      capBtn.classList.toggle('on', captureMode);
      capBtn.textContent = captureMode ? '✕ 일반 화면으로' : '📸 대표 보고용 화면';
      renderRecord();
    });
  });

  App.register('rank', { render: loadList, refresh: loadList });
})();
