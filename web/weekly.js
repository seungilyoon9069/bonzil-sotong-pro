/* ─────────────────────────────────────────────────────────────
   weekly.js — 1개월 계약 업체 1·2·3주차 전화 점검 및 전·후 추적
   ───────────────────────────────────────────────────────────── */
(function () {
  'use strict';
  const App = window.App, $ = App.$;
  const esc = App.util.escapeHtml;

  const st = { items: [], selectedId: null, weekTab: '1', history: [], recheckTimer: null };
  function api(path, opts) { return App.api(path, opts); }

  async function render() {
    await Promise.all([loadList(), loadHistory()]);
    bindAddForm();
  }

  async function loadHistory() {
    try {
      const r = await api('/api/diag/history');
      st.history = (r && r.items) || [];
      const sel = $('#wkHistSelect');
      if (sel) {
        const opts = ['<option value="">직접 입력 또는 진단 기록 선택</option>'].concat(
          st.history.map((h, i) => `<option value="${i}">${esc(h.name)} (${esc(h.date)} · ${h.score}점)</option>`)
        );
        sel.innerHTML = opts.join('');
      }
    } catch (e) { }
  }

  async function loadList() {
    try {
      const r = await api('/api/weekly/list');
      st.items = (r && r.items) || [];
      if (!st.selectedId && st.items.length > 0) st.selectedId = st.items[0].id;
      if (st.selectedId && !st.items.some(x => x.id === st.selectedId)) {
        st.selectedId = st.items.length ? st.items[0].id : null;
      }
      renderList();
      renderDetail();
    } catch (e) { }
  }

  function renderList() {
    const cnt = $('#wkCount');
    if (cnt) cnt.textContent = String(st.items.length);
    const box = $('#wkList');
    if (!box) return;
    if (!st.items.length) {
      box.innerHTML = '<div class="muted" style="font-size:12.5px">등록된 1개월 관리 업체가 없습니다.</div>';
      return;
    }
    box.innerHTML = st.items.map(it => {
      const on = it.id === st.selectedId ? 'style="border:2px solid #2563eb;background:#eff6ff;"' : 'style="border:1px solid #e2e8f0;background:#fff;"';
      const wks = it.weeks || {};
      const nextW = ['1', '2', '3'].find(w => !(wks[w] && wks[w].done)) || '3';
      const sch = (it.schedule && it.schedule[nextW]) || {};
      const doneCnt = ['1', '2', '3'].filter(w => wks[w] && wks[w].done).length;
      return `<button type="button" class="wk-item-btn" data-id="${esc(it.id)}" ${on}
        style="text-align:left;padding:10px;border-radius:10px;cursor:pointer;display:flex;justify-content:space-between;align-items:center">
        <div>
          <div style="font-weight:700;font-size:13.5px;color:#0f172a">${esc(it.name)}</div>
          <div style="font-size:11.5px;color:#64748b;margin-top:2px">${nextW}주차 ${esc(sch.date || '')} (${esc(sch.dday || '')})</div>
        </div>
        <span class="chip ${doneCnt === 3 ? 'ok' : ''}" style="font-size:11px">${doneCnt}/3주</span>
      </button>`;
    }).join('');
    box.querySelectorAll('.wk-item-btn').forEach(btn => {
      btn.onclick = () => { st.selectedId = btn.dataset.id; renderList(); renderDetail(); };
    });
  }

  function renderDetail() {
    const box = $('#wkDetail');
    if (!box) return;
    const it = st.items.find(x => x.id === st.selectedId);
    if (!it) {
      box.innerHTML = '<div class="muted">왼쪽에서 업체를 선택하거나 \'+ 1개월 업체 등록\'으로 추가해 주세요.</div>';
      return;
    }
    const diff = it.diff || { improved: [], pending: [], rows: [] };
    const wks = it.weeks || {};
    const sch = it.schedule || {};
    const w = st.weekTab || '1';
    const wData = wks[w] || {};

    const schedHtml = ['1', '2', '3', 'end'].map(k => {
      const label = k === 'end' ? '종료(4주)' : `${k}주차`;
      const s = sch[k] || {};
      const done = k !== 'end' && wks[k] && wks[k].done;
      const badge = done ? '✅ 완료' : (s.dday || '');
      return `<div style="flex:1;padding:8px 10px;border-radius:10px;border:1px solid ${done ? '#86efac' : '#e2e8f0'};background:${done ? '#f0fdf4' : '#f8fafc'};text-align:center">
        <div style="font-size:11.5px;font-weight:700;color:#475569">${label}</div>
        <div style="font-size:12px;margin-top:2px">${esc(s.date || '')}</div>
        <div style="font-size:11.5px;font-weight:700;color:${done ? '#15803d' : '#2563eb'}">${esc(badge)}</div>
      </div>`;
    }).join('');

    const impHtml = diff.improved.length
      ? diff.improved.map(t => `<li style="margin:4px 0">${esc(t)}</li>`).join('')
      : '<li class="muted">기준 대비 새로 확인된 개선 사항이 아직 없습니다.</li>';

    const penHtml = diff.pending.length
      ? diff.pending.map(t => `<li style="margin:4px 0">${esc(t)}</li>`).join('')
      : '<li style="color:#15803d">남은 미개선 항목이 없습니다!</li>';

    const rowsHtml = (diff.rows || []).map(r => {
      const badge = r.status === 'up' ? '<span style="color:#15803d;font-weight:700">개선됨</span>'
        : r.status === 'ok' ? '<span style="color:#2563eb;font-weight:700">양호</span>'
        : r.status === 'warn' ? '<span style="color:#d97706;font-weight:700">미개선</span>'
        : '<span style="color:#64748b">동일</span>';
      return `<tr><td style="padding:7px;font-weight:600">${esc(r.label)}</td><td style="padding:7px;color:#64748b">${esc(r.before)}</td><td style="padding:7px;font-weight:700">${esc(r.after)}</td><td style="padding:7px;text-align:center">${badge}</td></tr>`;
    }).join('');

    box.innerHTML = `
      <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:10px;flex-wrap:wrap;border-bottom:1px solid #e2e8f0;padding-bottom:12px;margin-bottom:12px">
        <div>
          <h3 style="margin:0;font-size:18px">${esc(it.name)}</h3>
          <div style="font-size:12.5px;color:#64748b;margin-top:3px">진단 발송일: ${esc(it.start_date)} ${it.phone ? '· 연락처: ' + esc(it.phone) : ''}</div>
          ${it.place_url ? `<div style="font-size:12px;margin-top:2px"><a href="${esc(it.place_url)}" target="_blank">${esc(it.place_url)}</a></div>` : ''}
        </div>
        <div class="btn-row">
          <button type="button" class="primary" id="wkRecheckBtn">지금 상태 재점검 (전·후 비교)</button>
          <button type="button" class="ghost" id="wkDelBtn">삭제</button>
        </div>
      </div>

      <div id="wkRecheckLog" class="hidden" style="background:#0f172a;color:#e2e8f0;padding:10px;border-radius:8px;font-size:12px;margin-bottom:12px;white-space:pre-wrap"></div>

      <div style="display:flex;gap:8px;margin-bottom:14px">${schedHtml}</div>

      <div style="display:grid;grid-template-columns:1fr 1fr;gap:12px;margin-bottom:14px">
        <div style="background:#f0fdf4;border:1px solid #bbf7d0;border-radius:12px;padding:12px">
          <div style="font-weight:700;color:#15803d;margin-bottom:6px">✅ 지금까지 개선된 부분</div>
          <ul style="margin:0;padding-left:18px;font-size:12.5px;line-height:1.5">${impHtml}</ul>
        </div>
        <div style="background:#fff7ed;border:1px solid #fed7aa;border-radius:12px;padding:12px">
          <div style="font-weight:700;color:#c2410c;margin-bottom:6px">⬜ 아직 개선 안 된 부분 (남은 할 일)</div>
          <ul style="margin:0;padding-left:18px;font-size:12.5px;line-height:1.5">${penHtml}</ul>
        </div>
      </div>

      ${rowsHtml ? `
      <details style="margin-bottom:14px" open>
        <summary style="cursor:pointer;font-weight:700;font-size:13px;margin-bottom:6px">플레이스 지표 전·후 상세 표</summary>
        <table style="width:100%;border-collapse:collapse;font-size:12.5px;border:1px solid #e2e8f0">
          <thead><tr style="background:#f8fafc;border-bottom:1px solid #cbd5e1"><th style="padding:7px;text-align:left">항목</th><th style="padding:7px;text-align:left">처음(진단 시)</th><th style="padding:7px;text-align:left">현재</th><th style="padding:7px;text-align:center">상태</th></tr></thead>
          <tbody>${rowsHtml}</tbody>
        </table>
      </details>` : ''}

      <div style="border-top:1px solid #e2e8f0;padding-top:12px">
        <div class="seg" style="margin-bottom:10px">
          ${['1', '2', '3'].map(k => `<button type="button" class="wk-tab-btn ${w === k ? 'on' : ''}" data-w="${k}">${k}주차 통화 기록${wks[k] && wks[k].done ? ' ✓' : ''}</button>`).join('')}
        </div>
        <div class="form-grid">
          <label style="display:flex;align-items:center;gap:8px;flex-direction:row">
            <input type="checkbox" id="wkCallDone" ${wData.done ? 'checked' : ''} style="width:auto"> <b>${w}주차 전화 점검 완료</b>
          </label>
          <label>통화 날짜
            <input type="date" id="wkCalledAt" value="${esc(wData.called_at || new Date().toISOString().slice(0, 10))}">
          </label>
          <label class="span2">대표님이 잘 안 되거나 막혀 하는 부분 (애로사항)
            <textarea id="wkBlocked" rows="2" placeholder="예: 사진 30장 채우는 게 어렵다고 하심 / 톡톡 설정 방법 모르겠다고 하심">${esc(wData.blocked || '')}</textarea>
          </label>
          <label class="span2">다음 주까지 해오실 과제 · 통화 메모
            <textarea id="wkTodo" rows="2" placeholder="예: 주말까지 객실·외관 사진 10장 더 올리기로 함">${esc(wData.next_todo || '')}</textarea>
          </label>
        </div>
        <div class="btn-row" style="margin-top:8px">
          <button type="button" class="primary" id="wkSaveWeek">${w}주차 기록 저장</button>
        </div>
      </div>
    `;

    box.querySelectorAll('.wk-tab-btn').forEach(b => {
      b.onclick = () => { st.weekTab = b.dataset.w; renderDetail(); };
    });

    const saveBtn = $('#wkSaveWeek');
    if (saveBtn) saveBtn.onclick = async () => {
      const patch = {};
      patch[w] = {
        done: !!($('#wkCallDone') && $('#wkCallDone').checked),
        called_at: ($('#wkCalledAt') && $('#wkCalledAt').value) || '',
        blocked: ($('#wkBlocked') && $('#wkBlocked').value) || '',
        next_todo: ($('#wkTodo') && $('#wkTodo').value) || '',
      };
      await api('/api/weekly/save', { method: 'POST', body: JSON.stringify({ id: it.id, weeks: patch }) });
      App.toast(`${w}주차 전화 점검 기록을 저장했습니다.`);
      await loadList();
    };

    const delBtn = $('#wkDelBtn');
    if (delBtn) delBtn.onclick = async () => {
      if (!confirm(`'${it.name}' 1개월 점검 목록에서 삭제할까요?`)) return;
      await api('/api/weekly/delete', { method: 'POST', body: JSON.stringify({ id: it.id }) });
      App.toast('삭제했습니다.');
      await loadList();
    };

    const recBtn = $('#wkRecheckBtn');
    if (recBtn) recBtn.onclick = async () => {
      const logBox = $('#wkRecheckLog');
      if (logBox) { logBox.classList.remove('hidden'); logBox.textContent = '플레이스 현재 상태를 다시 수집하고 있습니다...'; }
      recBtn.disabled = true;
      try {
        const res = await api('/api/weekly/recheck', { method: 'POST', body: JSON.stringify({ id: it.id }) });
        const jid = res.job;
        if (st.recheckTimer) clearInterval(st.recheckTimer);
        st.recheckTimer = setInterval(async () => {
          try {
            const jr = await api('/api/diag/job/' + encodeURIComponent(jid));
            const job = jr.job || {};
            if (logBox && Array.isArray(job.logs)) logBox.textContent = job.logs.join('\n');
            if (job.status === 'done') {
              clearInterval(st.recheckTimer);
              recBtn.disabled = false;
              App.toast('현재 상태 재점검이 완료됐습니다!');
              await loadList();
            } else if (job.status === 'error') {
              clearInterval(st.recheckTimer);
              recBtn.disabled = false;
              App.toast(job.error || '재점검 중 오류가 났습니다.', true);
            }
          } catch (e) { }
        }, 1200);
      } catch (e) {
        recBtn.disabled = false;
        App.toast(e.message || '재점검을 시작하지 못했습니다.', true);
      }
    };
  }

  let _bound = false;
  function bindAddForm() {
    if (_bound) return;
    _bound = true;
    const card = $('#wkAddCard');
    const tog = $('#wkToggleAdd');
    const cancel = $('#wkCancelNew');
    const sd = $('#wkStartDate');
    if (sd && !sd.value) sd.value = new Date().toISOString().slice(0, 10);
    if (tog && card) tog.onclick = () => card.classList.toggle('hidden');
    if (cancel && card) cancel.onclick = () => card.classList.add('hidden');

    const sel = $('#wkHistSelect');
    if (sel) sel.onchange = () => {
      const idx = sel.value;
      if (idx === '') return;
      const h = st.history[Number(idx)];
      if (!h) return;
      if ($('#wkName')) $('#wkName').value = h.name || '';
      if ($('#wkStartDate') && h.date) $('#wkStartDate').value = h.date;
      sel.dataset.beforePath = h.path || '';
    };

    const save = $('#wkSaveNew');
    if (save) save.onclick = async () => {
      const name = ($('#wkName') && $('#wkName').value.trim()) || '';
      const place = ($('#wkPlace') && $('#wkPlace').value.trim()) || '';
      if (!name || !place) { App.toast('업체명과 네이버 플레이스 주소를 입력해 주세요.', true); return; }
      const r = await api('/api/weekly/save', {
        method: 'POST',
        body: JSON.stringify({
          name,
          place_url: place,
          keyword: ($('#wkKeyword') && $('#wkKeyword').value.trim()) || '',
          phone: ($('#wkPhone') && $('#wkPhone').value.trim()) || '',
          start_date: ($('#wkStartDate') && $('#wkStartDate').value) || '',
          before_path: (sel && sel.dataset.beforePath) || '',
        }),
      });
      if (card) card.classList.add('hidden');
      if (r && r.item) st.selectedId = r.item.id;
      App.toast('1개월 관리 업체로 등록했습니다.');
      await loadList();
    };
  }

  App.register('weekly', { render });
})();
