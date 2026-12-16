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
  let periodMode = 'daily'; // daily | weekly | monthly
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

  function parseYmd(ymd) {
    const [y, m, d] = String(ymd || '').split('-').map(Number);
    if (!y || !m || !d) return null;
    return new Date(y, m - 1, d);
  }

  function diffDays(laterYmd, earlierYmd) {
    const a = parseYmd(laterYmd), b = parseYmd(earlierYmd);
    if (!a || !b) return 0;
    return Math.round((a - b) / 86400000);
  }

  function weekStartYmd(ymd) {
    const dt = parseYmd(ymd);
    if (!dt) return ymd;
    const day = dt.getDay(); // 0=일..6=토
    const diff = day === 0 ? -6 : 1 - day; // 월요일 시작
    dt.setDate(dt.getDate() + diff);
    const mm = String(dt.getMonth() + 1).padStart(2, '0');
    const dd = String(dt.getDate()).padStart(2, '0');
    return `${dt.getFullYear()}-${mm}-${dd}`;
  }

  function weekLabel(startYmd) {
    const dt = parseYmd(startYmd);
    if (!dt) return startYmd;
    const end = new Date(dt);
    end.setDate(end.getDate() + 6);
    const f = x => `${String(x.getMonth() + 1).padStart(2, '0')}/${String(x.getDate()).padStart(2, '0')}`;
    return `${f(dt)}~${f(end)}`;
  }

  function findCompareDate(allDatesDesc, baseYmd, minDays, maxDays, targetDays) {
    let best = null;
    let bestDist = 9999;
    for (const d of allDatesDesc) {
      if (d >= baseYmd) continue;
      const gap = diffDays(baseYmd, d);
      if (gap < minDays || gap > maxDays) continue;
      const dist = Math.abs(gap - targetDays);
      if (dist < bestDist) {
        bestDist = dist;
        best = d;
      }
    }
    return best;
  }

  function deltaBadge(cur, prev) {
    if (!cur || !prev) return '<span class="rk-eq">-</span>';
    const d = prev - cur;
    if (d > 0) return `<span class="rk-up">▲${d}</span>`;
    if (d < 0) return `<span class="rk-dn">▼${Math.abs(d)}</span>`;
    return '<span class="rk-eq">-</span>';
  }

  function deltaCell(curEntry, refEntry) {
    if (!curEntry || !refEntry) return '<td class="rk-cell rk-delta-col miss">-</td>';
    const r = curEntry.rank, br = curEntry.booking_rank;
    const rr = refEntry.rank, rbr = refEntry.booking_rank;
    if (viewMode === 'place') {
      return `<td class="rk-cell rk-delta-col">${deltaBadge(r, rr)}</td>`;
    }
    if (viewMode === 'booking') {
      return `<td class="rk-cell rk-delta-col">${deltaBadge(br, rbr)}</td>`;
    }
    const pPart = (r && rr) ? `<div class="rk-pl">플 ${deltaBadge(r, rr)}</div>` : '<div class="rk-pl miss">플 -</div>';
    const bPart = (br && rbr) ? `<div class="rk-bk">예 ${deltaBadge(br, rbr)}</div>` : '';
    return `<td class="rk-cell rk-delta-col">${pPart}${bPart}</td>`;
  }

  function summarizeDelta(kws, curHist, prevHist) {
    if (!curHist || !prevHist) return null;
    const cRanks = curHist.ranks || {};
    const pRanks = prevHist.ranks || {};
    let up = 0, dn = 0, eq = 0;
    let best = null, worst = null;
    for (const kw of kws) {
      const ce = cRanks[kw] || {}, pe = pRanks[kw] || {};
      const cur = viewMode === 'booking' ? ce.booking_rank : (ce.rank || (viewMode === 'both' ? ce.booking_rank : null));
      const prev = viewMode === 'booking' ? pe.booking_rank : (pe.rank || (viewMode === 'both' ? pe.booking_rank : null));
      if (!cur || !prev) continue;
      const d = prev - cur;
      if (d > 0) {
        up++;
        if (!best || d > best.d) best = { kw, d };
      } else if (d < 0) {
        dn++;
        if (!worst || d < worst.d) worst = { kw, d };
      } else {
        eq++;
      }
    }
    if (up + dn + eq === 0) return null;
    return { up, dn, eq, best, worst };
  }

  function renderSummaryChip(title, stat) {
    if (!stat) return '';
    const parts = [];
    if (stat.up) parts.push(`<span class="rk-sum-up">▲상승 ${stat.up}</span>`);
    if (stat.dn) parts.push(`<span class="rk-sum-dn">▼하락 ${stat.dn}</span>`);
    if (stat.eq) parts.push(`유지 ${stat.eq}`);
    const hl = stat.best ? ` · 최고 <b>${esc(stat.best.kw)}</b> <span class="rk-sum-up">▲${stat.best.d}</span>` : '';
    return `<div class="rk-sum-chip"><b>${esc(title)}</b> ${parts.join(' · ')}${hl}</div>`;
  }

  function buildPeriodColumns(allDatesDesc, hist) {
    if (periodMode === 'daily') {
      const cols = allDatesDesc.slice(0, 14).map(d => ({
        key: d,
        label: d.slice(5),
        date: d,
        hist: hist[d] || {},
      }));
      return cols;
    }
    const groups = new Map();
    for (const d of allDatesDesc) {
      const key = periodMode === 'weekly' ? weekStartYmd(d) : d.slice(0, 7);
      if (!groups.has(key)) groups.set(key, d); // 내림차순이므로 첫 날짜가 해당 주/월의 최신일
    }
    const maxCols = periodMode === 'weekly' ? 12 : 12;
    return Array.from(groups.entries()).slice(0, maxCols).map(([key, repDate]) => ({
      key,
      label: periodMode === 'weekly' ? weekLabel(key) : key.replace('-', '.'),
      subDate: repDate.slice(5),
      date: repDate,
      hist: hist[repDate] || {},
    }));
  }

  function renderRecord() {
    const card = $('#rkResultCard');
    if (!card || !currentRec) return;
    card.classList.remove('hidden');
    $('#rkTitle').textContent = `${currentRec.name || '업체'} · 순위 추적`;
    $('#rkSub').textContent = [currentRec.category, currentRec.address].filter(Boolean).join(' · ');
    $('#rkUrl').value = currentRec.url || '';
    $('#rkKeywords').value = (currentRec.keywords || []).join(', ');

    const hist = currentRec.history || {};
    const allDates = Object.keys(hist).length
      ? Object.keys(hist).sort((a, b) => b.localeCompare(a))
      : [...(currentRec.dates || [])].sort((a, b) => b.localeCompare(a));
    const latestDate = allDates[0] || '';
    const latestHist = latestDate ? (hist[latestDate] || {}) : {};
    const kws = sortedKeywords(currentRec.keywords || [], latestHist);

    const cols = buildPeriodColumns(allDates, hist);
    const weekRefDate = latestDate ? findCompareDate(allDates, latestDate, 5, 10, 7) : null;
    const monthRefDate = latestDate ? findCompareDate(allDates, latestDate, 21, 40, 30) : null;

    const capArea = $('#rkCaptureArea');
    const repHead = $('#rkReportHead');
    if (capArea) capArea.classList.toggle('cap-on', captureMode);
    if (repHead) {
      repHead.classList.toggle('hidden', !captureMode);
      if (captureMode) {
        const modeLabel = viewMode === 'booking' ? '실시간예약 순위' : viewMode === 'place' ? '플레이스 순위' : '플레이스 · 실시간예약 순위';
        const periodLabel = periodMode === 'weekly' ? '주별 추이' : periodMode === 'monthly' ? '월별 추이' : '일별 추이';
        repHead.innerHTML = `<div><b>${esc(currentRec.name)}</b> · 네이버 ${esc(modeLabel)} (${esc(periodLabel)})</div><span>기준일 ${esc(latestDate)} · (주)본질을 더하다</span>`;
      }
    }
    const topBox = $('#rkTopBox');
    if (topBox) topBox.classList.toggle('hidden', captureMode);

    const sumBar = $('#rkChangeSummary');
    if (sumBar) {
      let chips = [];
      if (periodMode === 'daily') {
        if (allDates.length >= 2) {
          chips.push(renderSummaryChip(`직전(${allDates[1].slice(5)}) 대비`, summarizeDelta(kws, latestHist, hist[allDates[1]])));
        }
        if (weekRefDate && weekRefDate !== allDates[1]) {
          chips.push(renderSummaryChip(`주간(${weekRefDate.slice(5)}) 대비`, summarizeDelta(kws, latestHist, hist[weekRefDate])));
        }
        if (monthRefDate && monthRefDate !== allDates[1] && monthRefDate !== weekRefDate) {
          chips.push(renderSummaryChip(`월간(${monthRefDate.slice(5)}) 대비`, summarizeDelta(kws, latestHist, hist[monthRefDate])));
        }
        if (!chips.filter(Boolean).length && allDates.length === 1) {
          chips.push('<div class="rk-sum-chip">누적 1일차 · 일주일/한 달 뒤 조회하면 주간·월간 등락이 자동 계산됩니다.</div>');
        }
      } else if (periodMode === 'weekly') {
        if (cols.length >= 2) {
          chips.push(renderSummaryChip(`최근 주 vs 직전 주(${cols[1].label})`, summarizeDelta(kws, cols[0].hist, cols[1].hist)));
        } else {
          chips.push('<div class="rk-sum-chip">주별 비교는 2주 이상 기록이 쌓이면 표시됩니다.</div>');
        }
      } else if (periodMode === 'monthly') {
        if (cols.length >= 2) {
          chips.push(renderSummaryChip(`${cols[0].label} vs ${cols[1].label}`, summarizeDelta(kws, cols[0].hist, cols[1].hist)));
        } else {
          chips.push('<div class="rk-sum-chip">월별 비교는 2개월 이상 기록이 쌓이면 표시됩니다.</div>');
        }
      }
      const html = chips.filter(Boolean).join('');
      sumBar.innerHTML = html;
      sumBar.classList.toggle('hidden', !html);
    }

    const extraHead = periodMode === 'daily'
      ? `<th class="rk-delta-col">주간<div class="rk-rev">${weekRefDate ? `${esc(weekRefDate.slice(5))} 대비` : '7일 전'}</div></th>` +
        `<th class="rk-delta-col">월간<div class="rk-rev">${monthRefDate ? `${esc(monthRefDate.slice(5))} 대비` : '30일 전'}</div></th>`
      : '';

    const headCols = cols.map(c => {
      const h = c.hist || {};
      const maxTot = Math.max(0, ...Object.values(h.ranks || {}).map(x => (x && x.total) || 0));
      const dtSub = c.subDate ? `(${esc(c.subDate)}) ` : '';
      return `<th><div>${esc(c.label)}</div><div class="rk-rev">${dtSub}방${h.visitor_reviews ?? '-'} · 블${h.blog_reviews ?? '-'}${maxTot ? ` · ~${maxTot}위` : ''}</div></th>`;
    }).join('');

    const vols = currentRec.volumes || {};
    const nsCounts = {};
    for (const kw of kws) {
      const ns = kw.replace(/\s+/g, '');
      nsCounts[ns] = (nsCounts[ns] || 0) + 1;
    }
    const formatKwHtml = kw => {
      const hasSpace = /\s/.test(kw);
      const hasPair = (nsCounts[kw.replace(/\s+/g, '')] || 0) > 1;
      const body = (!captureMode && hasSpace)
        ? esc(kw).replace(/ /g, '<span class="rk-sp-dot" title="띄어쓰기">␣</span>')
        : esc(kw);
      const tag = hasSpace
        ? '<span class="rk-sp-tag">띄어</span>'
        : (hasPair ? '<span class="rk-ns-tag">붙여</span>' : '');
      return `${body}${tag}`;
    };

    const bodyRows = kws.map(kw => {
      const v = vols[kw];
      const vTxt = typeof v === 'number' && v > 0 ? `${v.toLocaleString()}건` : '-';
      const deltaCols = periodMode === 'daily'
        ? deltaCell((latestHist.ranks || {})[kw], weekRefDate ? ((hist[weekRefDate] || {}).ranks || {})[kw] : null) +
          deltaCell((latestHist.ranks || {})[kw], monthRefDate ? ((hist[monthRefDate] || {}).ranks || {})[kw] : null)
        : '';
      const cells = cols.map((c, idx) => {
        const entry = ((c.hist || {}).ranks || {})[kw];
        const prevCol = cols[idx + 1];
        const prevEntry = prevCol ? (((prevCol.hist || {}).ranks || {})[kw]) : null;
        return rankCell(entry, prevEntry);
      }).join('');
      return `<tr><td class="rk-kw"><button type="button" class="rk-kw-btn" data-kw="${esc(kw)}">${formatKwHtml(kw)}</button></td><td class="rk-vol">${vTxt}</td>${deltaCols}${cells}</tr>`;
    }).join('');

    $('#rkTableWrap').innerHTML = cols.length
      ? `<table class="rk-table"><thead><tr><th>키워드 (상위 순위순)</th><th>월간 검색량</th>${extraHead}${headCols}</tr></thead><tbody>${bodyRows}</tbody></table>`
      : '<div class="empty small">조회 기록이 없습니다.</div>';

    $$('.rk-kw-btn', $('#rkTableWrap')).forEach(b => b.onclick = () => showTop(b.dataset.kw));
    if (kws.length && !captureMode) showTop(kws[0]);
  }

  function showTop(kw) {
    const box = $('#rkTopBox');
    if (!box || !currentRec) return;
    const isBk = viewMode === 'booking';
    const bkList = (currentRec.latest_booking_top || {})[kw] || [];
    const list = (isBk && bkList.length) ? bkList : ((currentRec.latest_top || {})[kw] || []);
    if (!list.length) {
      box.innerHTML = `<div class="muted">'${esc(kw)}' 상위 업체 데이터가 없습니다.</div>`;
      return;
    }
    const label = (isBk && bkList.length) ? '실시간예약 상위' : '플레이스 상위';
    box.innerHTML = `<div class="rk-top-head"><b>'${esc(kw)}' ${label} ${list.length}곳</b><span class="muted">${isBk ? '실시간 예약 검색 기준(광고 제외)' : '방문자 리뷰 · 블로그 리뷰 · 실시간예약'}</span></div>` +
      `<div class="rk-top-list">` +
      list.map(it => {
        const isMe = String(it.id) === String(currentRec.pid);
        const rev = (it.visitor_reviews != null && it.blog_reviews != null) ? `방 ${it.visitor_reviews} · 블 ${it.blog_reviews} · ` : '';
        const bkTxt = (it.has_booking || it.hasBooking) ? '예약ON' : '예약없음';
        return `<div class="rk-top-row${isMe ? ' me' : ''}">
          <span class="rk-pos">${it.rank}위</span>
          <b class="rk-nm">${esc(it.name)}${isMe ? ' ★우리업체' : ''}</b>
          <span class="rk-meta">${rev}${bkTxt}</span>
        </div>`;
      }).join('') +
      `</div>`;
  }

  async function runCheck(placeUrl, kwsText, reExtract = false) {
    const url = (placeUrl || '').trim();
    if (!url) return App.toast('네이버 플레이스 주소를 넣어 주세요.', true);
    const btn = $('#rkRun');
    const msg = $('#rkMsg');
    if (btn) btn.disabled = true;
    if (msg) msg.textContent = '조회 중… (키워드 수에 따라 10~30초)';
    try {
      const { job } = await api('/api/rank/check', { method: 'POST', body: { place_url: url, keywords: reExtract ? '' : (kwsText || ''), re_extract: !!reExtract } });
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
      runCheck(currentRec.url || $('#rkUrl').value, $('#rkKeywords').value, false);
    });
    const reExtBtn = $('#rkReExtract');
    if (reExtBtn) reExtBtn.addEventListener('click', () => {
      if (!currentRec) return;
      $('#rkKeywords').value = '';
      runCheck(currentRec.url || $('#rkUrl').value, '', true);
    });
    $$('#rkModes [data-mode]').forEach(b => b.addEventListener('click', () => {
      viewMode = b.dataset.mode;
      $$('#rkModes [data-mode]').forEach(x => x.classList.toggle('on', x === b));
      renderRecord();
    }));
    $$('#rkPeriodModes [data-period]').forEach(b => b.addEventListener('click', () => {
      periodMode = b.dataset.period;
      $$('#rkPeriodModes [data-period]').forEach(x => x.classList.toggle('on', x === b));
      renderRecord();
    }));
    const spacePairBtn = $('#rkAddSpacePairs');
    if (spacePairBtn) spacePairBtn.addEventListener('click', () => {
      const kwInput = $('#rkKeywords');
      const raw = ((kwInput && kwInput.value) || '').trim() || ((currentRec && currentRec.keywords) || []).join(', ');
      if (!raw) return App.toast('먼저 키워드를 입력하거나 조회해 주세요.', true);
      const list = raw.split(',').map(s => s.trim().replace(/\s+/g, ' ')).filter(Boolean);
      const set = new Set(list);
      const tokens = ['독채', '풀빌라', '글램핑', '캠핑장', '한옥', '온수풀', '스파', '자쿠지', '애견', '반려견', '바베큐', '키즈', '가족', '커플', '오션뷰', '계곡', '감성', '신축', '펜션', '숙소', '추천'];
      let added = 0;
      for (const kw of [...list]) {
        if (/\s/.test(kw)) {
          const tight = kw.replace(/\s+/g, '');
          if (tight && !set.has(tight)) { set.add(tight); added++; }
        } else {
          let spaced = kw;
          for (const tk of tokens) {
            const idx = spaced.indexOf(tk);
            if (idx > 0 && spaced[idx - 1] !== ' ') {
              spaced = spaced.slice(0, idx) + ' ' + spaced.slice(idx);
            }
          }
          if (spaced !== kw && !set.has(spaced)) { set.add(spaced); added++; }
        }
      }
      if (kwInput) {
        kwInput.value = Array.from(set).slice(0, 28).join(', ');
        kwInput.focus();
      }
      if (added > 0) {
        App.toast(`띄어쓰기·붙여쓰기 짝 ${added}개 추가됨 — 바로 순위 조회를 시작합니다.`);
        if (currentRec && !($('#rkRun') && $('#rkRun').disabled)) {
          runCheck(currentRec.url || ($('#rkUrl') && $('#rkUrl').value) || '', kwInput ? kwInput.value : '', false);
        }
      } else {
        App.toast('이미 현재 키워드들의 띄어쓰기·붙여쓰기 짝이 모두 들어가 있습니다.');
      }
    });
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
