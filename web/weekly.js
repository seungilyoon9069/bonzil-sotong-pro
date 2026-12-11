/* ─────────────────────────────────────────────────────────────
   weekly.js — 1개월 계약 업체 4주 커리큘럼(1·2·3·4주차 전화 점검 & 전·후 추적)
   ───────────────────────────────────────────────────────────── */
(function () {
  'use strict';
  const App = window.App, $ = App.$;
  const esc = App.util.escapeHtml;

  const CURRICULUM = {
    '1': {
      title: '1주차 · 기초 세팅 점검 (검색에 걸리는 몸만들기)',
      script: '잘 고쳐진 부분 2가지 먼저 칭찬 → 안 바뀐 1~2개 확인 → "어디서 막히셨어요?" 묻고 막힌 화면·문구 카톡으로 바로 지원',
      tasks: [
        { id: 'w1_cat', label: '업종 분류 확인 (민박 → 펜션/풀빌라 등 정석 전환)' },
        { id: 'w1_kw', label: '대표키워드 5개 채우기 (지역·업종 반복 빼고 독채·온수풀·애견 등 특징 중심)' },
        { id: 'w1_desc', label: '업체 소개글 300자 이상 보강 (AI 검색용 특장점·이용안내)' },
        { id: 'w1_base', label: '0507 안심번호 · 네이버 톡톡 · 예약 · 가격표 확인' },
        { id: 'w1_clip', label: '[병행] 네이버 클립 1~5건 업로드 시작' },
      ],
    },
    '2': {
      title: '2주차 · 전환 & 신뢰 점검 (들어온 손님이 예약하게)',
      script: '"사진이랑 쿠폰이 들어가야 체험단 글 보고 들어온 손님이 바로 예약으로 넘어옵니다" 안내 + 1주차 미완료 독려',
      tasks: [
        { id: 'w2_photo', label: '플레이스 사진 30장 이상 & 대표사진 5장(외관·객실·부대시설) 정리' },
        { id: 'w2_coupon', label: '쿠폰 · 새소식 공지 등록' },
        { id: 'w2_carry', label: '1주차에 못 고친 항목 완료 확인' },
        { id: 'w2_review', label: '영수증/방문자 리뷰 답글 시작' },
        { id: 'w2_exp', label: '[병행] 블로그 체험단 1회 · 인스타 체험단 1회 진행 + 클립 6~10건 마무리' },
      ],
    },
    '3': {
      title: '3주차 · 노출 & 반응 점검 (실제 순위·유입 확인)',
      script: '"다음 주가 1개월 마감이라 이번 주까지 남은 항목을 채우셔야 전·후 비교 점수가 확 뜁니다" 최종 독려',
      tasks: [
        { id: 'w3_rank', label: '핵심 키워드 검색 순위 변화 확인 (순위 추적)' },
        { id: 'w3_blog', label: '블로그탭 노출 및 체험단·클립 유입 반응 확인' },
        { id: 'w3_left', label: '남아 있는 미개선 항목 마지막 점검 및 완료 요청' },
      ],
    },
    '4': {
      title: '4주차(D+28) · 전·후 비교 & 정규 월 관리 전환',
      script: '"한 달 동안 기본 세팅만 잡았는데도 점수와 노출이 이만큼 올랐습니다. 이제부터는 매달 관리로 예약을 유지할 단계입니다."',
      tasks: [
        { id: 'w4_pdf', label: '개선 전·후 비교 리포트(PDF) 생성 및 발송' },
        { id: 'w4_links', label: '클립 10건 · 블로그/인스타 체험단 결과 링크 묶음 발송' },
        { id: 'w4_upsell', label: '정규 월 관리 재계약 제안 및 의사 확인' },
      ],
    },
  };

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
      const nextW = ['1', '2', '3', '4'].find(w => !(wks[w] && wks[w].done)) || '4';
      const schKey = nextW === '4' ? 'end' : nextW;
      const sch = (it.schedule && it.schedule[schKey]) || {};
      const doneCnt = ['1', '2', '3', '4'].filter(w => wks[w] && wks[w].done).length;
      return `<button type="button" class="wk-item-btn" data-id="${esc(it.id)}" ${on}
        style="text-align:left;padding:10px;border-radius:10px;cursor:pointer;display:flex;justify-content:space-between;align-items:center">
        <div>
          <div style="font-weight:700;font-size:13.5px;color:#0f172a">${esc(it.name)}</div>
          <div style="font-size:11.5px;color:#64748b;margin-top:2px">${nextW}주차 ${esc(sch.date || '')} (${esc(sch.dday || '')})</div>
        </div>
        <span class="chip ${doneCnt === 4 ? 'ok' : ''}" style="font-size:11px">${doneCnt}/4주</span>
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
    const wChecks = (wData && wData.checks) || {};
    const cur = CURRICULUM[w] || CURRICULUM['1'];

    const schedHtml = ['1', '2', '3', '4'].map(k => {
      const sk = k === '4' ? 'end' : k;
      const label = k === '4' ? '4주차(마감)' : `${k}주차`;
      const s = sch[sk] || {};
      const done = wks[k] && wks[k].done;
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

    const taskHtml = cur.tasks.map(t => {
      const ck = !!wChecks[t.id];
      return `<label style="display:flex;align-items:center;gap:8px;flex-direction:row;margin:5px 0;font-size:13px;cursor:pointer">
        <input type="checkbox" class="wk-task-chk" data-tid="${esc(t.id)}" ${ck ? 'checked' : ''} style="width:auto">
        <span style="${ck ? 'text-decoration:line-through;color:#64748b' : ''}">${esc(t.label)}</span>
      </label>`;
    }).join('');

    box.innerHTML = `
      <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:10px;flex-wrap:wrap;border-bottom:1px solid #e2e8f0;padding-bottom:12px;margin-bottom:12px">
        <div>
          <h3 style="margin:0;font-size:18px">${esc(it.name)}</h3>
          <div style="font-size:12.5px;color:#64748b;margin-top:3px">진단 발송일(0일차): ${esc(it.start_date)} ${it.phone ? '· 연락처: ' + esc(it.phone) : ''}</div>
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
      <details style="margin-bottom:14px">
        <summary style="cursor:pointer;font-weight:700;font-size:13px;margin-bottom:6px">플레이스 지표 전·후 상세 표</summary>
        <table style="width:100%;border-collapse:collapse;font-size:12.5px;border:1px solid #e2e8f0">
          <thead><tr style="background:#f8fafc;border-bottom:1px solid #cbd5e1"><th style="padding:7px;text-align:left">항목</th><th style="padding:7px;text-align:left">처음(진단 시)</th><th style="padding:7px;text-align:left">현재</th><th style="padding:7px;text-align:center">상태</th></tr></thead>
          <tbody>${rowsHtml}</tbody>
        </table>
      </details>` : ''}

      <div style="border-top:1px solid #e2e8f0;padding-top:12px">
        <div class="seg" style="margin-bottom:10px">
          ${['1', '2', '3', '4'].map(k => `<button type="button" class="wk-tab-btn ${w === k ? 'on' : ''}" data-w="${k}">${k}주차${k === '4' ? ' 마감' : ' 점검'}${wks[k] && wks[k].done ? ' ✓' : ''}</button>`).join('')}
        </div>

        <div style="background:#f8fafc;border:1px solid #e2e8f0;border-radius:12px;padding:12px;margin-bottom:12px">
          <div style="font-weight:700;color:#0f172a;font-size:13.5px;margin-bottom:4px">${esc(cur.title)}</div>
          <div style="font-size:12px;color:#2563eb;background:#eff6ff;padding:7px 10px;border-radius:8px;margin-bottom:8px"><b>통화 멘트 포인트:</b> ${esc(cur.script)}</div>
          <div>${taskHtml}</div>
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

    const collectWeekPayload = () => {
      const checks = {};
      box.querySelectorAll('.wk-task-chk').forEach(c => { checks[c.dataset.tid] = !!c.checked; });
      const patch = {};
      patch[w] = {
        done: !!($('#wkCallDone') && $('#wkCallDone').checked),
        called_at: ($('#wkCalledAt') && $('#wkCalledAt').value) || '',
        blocked: ($('#wkBlocked') && $('#wkBlocked').value) || '',
        next_todo: ($('#wkTodo') && $('#wkTodo').value) || '',
        checks,
      };
      return patch;
    };

    const saveBtn = $('#wkSaveWeek');
    if (saveBtn) saveBtn.onclick = async () => {
      await api('/api/weekly/save', { method: 'POST', body: JSON.stringify({ id: it.id, weeks: collectWeekPayload() }) });
      App.toast(`${w}주차 점검 기록을 저장했습니다.`);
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
