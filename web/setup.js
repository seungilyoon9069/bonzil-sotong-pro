/* ─────────────────────────────────────────────────────────────
   setup.js — 플레이스 자동 세팅 (수집 + 체크박스 + AI 세팅안 + 확장프로그램 연동)
   ───────────────────────────────────────────────────────────── */
(function () {
  'use strict';
  const App = window.App;
  const { $, $$, api, toast, util } = App;
  const { escapeHtml } = util;

  const CHECKBOX_ITEMS = [
    { key: 'basic', label: '1. 기본정보 (상세설명·대표키워드·길)' },
    { key: 'additional', label: '2. 부가정보 (부가서비스·주차·SNS)' },
    { key: 'room', label: '3. 객실정보 (입퇴실·성수기·추가요금)' },
    { key: 'holiday', label: '4. 휴무일 (연중무휴 등)' },
    { key: 'ai', label: '5. AI 정보 (마이크로리뷰·브리핑)' },
    { key: 'booking_option', label: '6. 예약 옵션 (바베큐·인원추가)' },
    { key: 'booking_request', label: '7. 예약자 정보 요청' },
    { key: 'smartcall', label: '8. 스마트콜 안내' },
    { key: 'coupon', label: '9. 플레이스 쿠폰 (선택)' },
  ];

  const S = {
    record: null,
    history: [],
    diagSources: [],
    polling: null,
  };

  function renderCheckboxes(opts) {
    const box = $('#suCheckboxes');
    if (!box) return;
    const o = opts || {
      basic: true, additional: true, room: true, holiday: true, ai: true,
      booking_option: true, booking_request: true, smartcall: false, coupon: false,
    };
    box.innerHTML = CHECKBOX_ITEMS.map((it) => `
      <label class="su-chk">
        <input type="checkbox" data-su-opt="${it.key}" ${o[it.key] ? 'checked' : ''}>
        <span>${escapeHtml(it.label)}</span>
      </label>
    `).join('');
  }

  function readCheckboxes() {
    const out = {};
    $$('[data-su-opt]').forEach((el) => {
      out[el.dataset.suOpt] = !!el.checked;
    });
    return out;
  }

  async function loadLists() {
    try {
      const [listRes, latestRes] = await Promise.all([
        api('/api/setup/list'),
        api('/api/setup/latest'),
      ]);
      S.history = listRes.items || [];
      S.diagSources = listRes.diag_sources || [];
      if (latestRes.record && !S.record) S.record = latestRes.record;
      renderDropdowns();
      renderPlan();
    } catch (e) {
      console.error(e);
    }
  }

  function renderDropdowns() {
    const diagSel = $('#suDiagSelect');
    if (diagSel) {
      diagSel.innerHTML = '<option value="">-- 최근 진단 리포트에서 불러오기 --</option>' +
        S.diagSources.map((d) => `<option value="${escapeHtml(d.work_dir || '')}" data-url="${escapeHtml(d.place_url || '')}">${escapeHtml(d.name || '업체')} (${d.score != null ? d.score + '점' : '-'}) · ${escapeHtml(d.date || '')}</option>`).join('');
    }
    const histSel = $('#suHistorySelect');
    if (histSel) {
      histSel.innerHTML = '<option value="">-- 저장된 세팅안 불러오기 --</option>' +
        S.history.map((h, i) => `<option value="${i}">${escapeHtml(h.place_name || '업체')} · ${escapeHtml(h.updated_at || '')}</option>`).join('');
    }
  }

  function copyText(txt, label) {
    if (!txt) { toast('복사할 내용이 없습니다.', true); return; }
    navigator.clipboard.writeText(txt).then(
      () => toast(`${label || '문구'} 복사 완료`),
      () => toast('복사에 실패했습니다.', true)
    );
  }

  function fieldBlock(title, id, val, rows, maxLen, copyLabel) {
    const str = val == null ? '' : String(val);
    const countInfo = maxLen ? `<span class="muted">${str.length}/${maxLen}자</span>` : '';
    return `
      <div class="su-field">
        <div class="su-field-head">
          <strong>${escapeHtml(title)}</strong>
          <div>${countInfo} <button type="button" class="ghost small" data-su-copy="${escapeHtml(id)}" data-label="${escapeHtml(copyLabel || title)}">복사</button></div>
        </div>
        ${rows > 1
          ? `<textarea id="${escapeHtml(id)}" rows="${rows}">${escapeHtml(str)}</textarea>`
          : `<input id="${escapeHtml(id)}" value="${escapeHtml(str)}">`}
      </div>
    `;
  }

  function renderPlan() {
    const host = $('#suPlanHost');
    if (!host) return;
    if (!S.record || !S.record.plan) {
      host.innerHTML = '<div class="empty-box">왼쪽에서 업체명·플레이스 링크(또는 진단리포트)를 넣고 <b>정보 수집 + 세팅안 생성</b>을 눌러 주세요.</div>';
      return;
    }
    const rec = S.record;
    const p = rec.plan || {};
    const src = rec.sources || {};
    const b = p.basic || {};
    const a = p.additional || {};
    const r = p.room || {};
    const h = p.holiday || {};
    const ai = p.ai || {};
    const bo = p.booking_option || {};
    const br = p.booking_request || {};
    const sc = p.smartcall || {};
    const cp = p.coupon || {};

    const srcBadges = [
      src.naver_place ? '<span class="su-badge ok">네이버 플레이스 ✓</span>' : '',
      src.kakao ? '<span class="su-badge ok">카카오맵 ✓</span>' : '',
      src.ota_web ? '<span class="su-badge ok">야놀자·여기어때 웹 ✓</span>' : '',
      src.google ? '<span class="su-badge ok">구글 검색 ✓</span>' : '',
      src.homepage ? '<span class="su-badge ok">공식 홈페이지 ✓</span>' : '',
      src.diag_report ? '<span class="su-badge ok">진단리포트 반영 ✓</span>' : '',
    ].filter(Boolean).join('');

    host.innerHTML = `
      <div class="su-summary-bar">
        <div>
          <h3 style="margin:0">${escapeHtml(rec.place_name || '업체')} <span class="muted">(${escapeHtml(rec.place_id || '-')})</span></h3>
          <div class="su-badges">${srcBadges || '<span class="su-badge">수집 정보 기반</span>'}</div>
        </div>
        <div class="su-actions-top">
          <button type="button" class="primary" id="suSaveChanges">💾 수정 저장 (확장프로그램 즉시 반영)</button>
        </div>
      </div>

      ${b.enabled !== false ? `
      <section class="su-sec card">
        <h4>1. 기본정보</h4>
        <div class="su-grid2">
          ${fieldBlock('업체명', 'su_b_name', b.name || rec.place_name, 1, 30)}
          ${fieldBlock('영문명', 'su_b_eng', b.english_name || '', 1, 90)}
        </div>
        ${fieldBlock('대표키워드 (쉼표 구분 · 최대 5개)', 'su_b_kw', (b.keywords || []).join(', '), 1, 80, '대표키워드')}
        ${fieldBlock('상세설명 (2000자 이내)', 'su_b_desc', b.description || '', 8, 2000, '상세설명')}
        ${fieldBlock('찾아오는 길 설명 (400자 이내)', 'su_b_dir', b.directions || '', 3, 400, '찾아오는 길')}
        ${b.photo_guide ? `<p class="fine">📷 사진 가이드: ${escapeHtml(b.photo_guide)}</p>` : ''}
      </section>` : ''}

      ${a.enabled !== false ? `
      <section class="su-sec card">
        <h4>2. 부가정보</h4>
        ${fieldBlock('부가서비스 태그 (쉼표 구분)', 'su_a_fac', (a.facilities || []).join(', '), 2, 0, '부가서비스')}
        <div class="su-grid2">
          ${fieldBlock('주차 가능 / 요금', 'su_a_park', `${a.parking_available || '가능'} / ${a.parking_fee || '무료'}`, 1)}
          ${fieldBlock('운영중인 홈페이지/SNS (쉼표 구분)', 'su_a_urls', (a.urls || []).join(', '), 1)}
        </div>
        ${fieldBlock('주차 위치 등 상세 안내 (400자 이내)', 'su_a_pdetail', a.parking_detail || '', 4, 400, '주차 안내')}
      </section>` : ''}

      ${r.enabled !== false ? `
      <section class="su-sec card">
        <h4>3. 객실정보</h4>
        <div class="su-grid2">
          ${fieldBlock('입실 시간', 'su_r_in', r.checkin || '15:00', 1)}
          ${fieldBlock('퇴실 시간', 'su_r_out', r.checkout || '11:00', 1)}
        </div>
        ${fieldBlock('준성수기·성수기 요금 정보 (200자 이내)', 'su_r_peak', r.peak_season_note || '', 3, 200, '성수기 안내')}
        ${fieldBlock('추가요금 정보 (200자 이내)', 'su_r_extra', r.extra_fee_note || '', 3, 200, '추가요금')}
        ${r.room_tips ? `<p class="fine">🛏️ 객실 팁: ${escapeHtml(r.room_tips)}</p>` : ''}
      </section>` : ''}

      ${h.enabled !== false ? `
      <section class="su-sec card">
        <h4>4. 휴무일</h4>
        <p class="fine">권장 설정: <b>${h.has_holiday ? '휴무일이 있어요' : '휴무일이 없어요 (연중무휴)'}</b> ${h.note ? '· ' + escapeHtml(h.note) : ''}</p>
      </section>` : ''}

      ${ai.enabled !== false ? `
      <section class="su-sec card">
        <h4>5. AI 정보 (마이크로 리뷰 · AI 브리핑)</h4>
        ${fieldBlock('마이크로 리뷰 사장님 pick 문구', 'su_ai_pick', ai.micro_review_pick || '', 1, 60, '사장님 pick')}
        <p class="fine">마이크로 리뷰 노출: <b>${ai.micro_review_on !== false ? 'ON' : 'OFF'}</b> · AI 브리핑 노출: <b>${ai.ai_briefing_on !== false ? 'ON' : 'OFF'}</b></p>
      </section>` : ''}

      ${bo.enabled !== false ? `
      <section class="su-sec card">
        <h4>6. 예약 옵션 추천</h4>
        ${(bo.items || []).map((it, idx) => `
          <div class="su-opt-row">
            <b>${idx + 1}. ${escapeHtml(it.name || '')}</b> (${escapeHtml(it.price || '')}) — <span class="muted">${escapeHtml(it.desc || '')}</span>
          </div>
        `).join('') || '<p class="muted">추천 옵션 없음</p>'}
      </section>` : ''}

      ${br.enabled !== false ? `
      <section class="su-sec card">
        <h4>7. 예약자 정보 요청</h4>
        ${fieldBlock('요청 질문 추천 (줄바꿈 구분)', 'su_br_qs', (br.questions || []).join('\n'), 3, 0, '예약자 질문')}
        <p class="fine">기타 요청사항 노출: <b>${br.etc_request_on !== false ? 'ON' : 'OFF'}</b> · 방문자 정보 노출: <b>${br.visitor_info_on !== false ? 'ON' : 'OFF'}</b></p>
      </section>` : ''}

      ${sc.enabled ? `
      <section class="su-sec card">
        <h4>8. 스마트콜</h4>
        ${fieldBlock('스마트콜 안내·ARS 추천', 'su_sc_tip', sc.ars_tip || '', 2, 0, '스마트콜')}
      </section>` : ''}

      ${cp.enabled ? `
      <section class="su-sec card">
        <h4>9. 플레이스 쿠폰 추천</h4>
        ${(cp.coupons || []).map((c, idx) => `
          <div class="su-opt-row">
            <b>${idx + 1}. ${escapeHtml(c.title || '')}</b> [${escapeHtml(c.type || '')}] — ${escapeHtml(c.benefit || '')} <span class="muted">(${escapeHtml(c.target || '')} / ${escapeHtml(c.condition || '')})</span>
          </div>
        `).join('') || '<p class="muted">추천 쿠폰 없음</p>'}
      </section>` : ''}
    `;

    $$('[data-su-copy]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const el = document.getElementById(btn.dataset.suCopy);
        copyText(el ? el.value : '', btn.dataset.label);
      });
    });

    const saveBtn = $('#suSaveChanges');
    if (saveBtn) saveBtn.addEventListener('click', saveEditedPlan);
  }

  async function saveEditedPlan() {
    if (!S.record || !S.record.plan) return;
    const p = S.record.plan;
    if (p.basic && $('#su_b_desc')) {
      p.basic.name = ($('#su_b_name')?.value || '').trim();
      p.basic.english_name = ($('#su_b_eng')?.value || '').trim();
      p.basic.keywords = ($('#su_b_kw')?.value || '').split(',').map((s) => s.replace(/\s+/g, '').trim()).filter(Boolean).slice(0, 5);
      p.basic.description = $('#su_b_desc').value;
      p.basic.directions = $('#su_b_dir')?.value || '';
    }
    if (p.additional && $('#su_a_fac')) {
      p.additional.facilities = $('#su_a_fac').value.split(',').map((s) => s.trim()).filter(Boolean);
      p.additional.parking_detail = $('#su_a_pdetail')?.value || '';
      p.additional.urls = ($('#su_a_urls')?.value || '').split(',').map((s) => s.trim()).filter(Boolean);
    }
    if (p.room && $('#su_r_peak')) {
      p.room.checkin = ($('#su_r_in')?.value || '15:00').trim();
      p.room.checkout = ($('#su_r_out')?.value || '11:00').trim();
      p.room.peak_season_note = $('#su_r_peak').value;
      p.room.extra_fee_note = $('#su_r_extra')?.value || '';
    }
    if (p.ai && $('#su_ai_pick')) {
      p.ai.micro_review_pick = $('#su_ai_pick').value;
    }
    if (p.booking_request && $('#su_br_qs')) {
      p.booking_request.questions = $('#su_br_qs').value.split('\n').map((s) => s.trim()).filter(Boolean);
    }
    try {
      const res = await api('/api/setup/save', { method: 'POST', body: S.record });
      S.record = res.record;
      toast('저장 완료! 이제 Chrome 확장프로그램에서 바로 입력할 수 있습니다.');
      renderPlan();
    } catch (e) {
      toast(e.message, true);
    }
  }

  async function startGenerate() {
    const target = ($('#suTargetInput')?.value || '').trim();
    const diagDir = ($('#suDiagSelect')?.value || '').trim();
    const extraInfo = ($('#suExtraInput')?.value || '').trim();
    if (!target && !diagDir) {
      toast('업체명, 플레이스 링크, 또는 진단 리포트를 선택해 주세요.', true);
      return;
    }
    const btn = $('#suRunBtn');
    const logBox = $('#suLogBox');
    btn.disabled = true;
    logBox.textContent = '정보 수집 및 세팅안 생성 시작 중…';
    try {
      const res = await api('/api/setup/start', {
        method: 'POST',
        body: {
          target,
          diag_work_dir: diagDir,
          extra_info: extraInfo,
          options: readCheckboxes(),
        },
      });
      pollJob(res.job);
    } catch (e) {
      btn.disabled = false;
      logBox.textContent = '오류: ' + e.message;
      toast(e.message, true);
    }
  }

  function pollJob(jobId) {
    clearInterval(S.polling);
    const btn = $('#suRunBtn');
    const logBox = $('#suLogBox');
    S.polling = setInterval(async () => {
      try {
        const res = await api('/api/diag/job?id=' + encodeURIComponent(jobId));
        const j = res.job || {};
        if (Array.isArray(j.logs) && j.logs.length) {
          logBox.textContent = j.logs.join('\n');
        }
        if (j.status === 'done') {
          clearInterval(S.polling);
          btn.disabled = false;
          if (j.result) {
            S.record = j.result;
            renderPlan();
            loadLists();
            toast('세팅안 생성 완료! Chrome 확장프로그램으로 바로 입력하세요.');
          }
        } else if (j.status === 'error') {
          clearInterval(S.polling);
          btn.disabled = false;
          toast(j.error || '세팅안 생성 실패', true);
        }
      } catch (e) {
        clearInterval(S.polling);
        btn.disabled = false;
      }
    }, 1000);
  }

  function init() {
    renderCheckboxes();
    $('#suRunBtn')?.addEventListener('click', startGenerate);
    $('#suDiagSelect')?.addEventListener('change', (e) => {
      const opt = e.target.selectedOptions[0];
      if (opt && opt.dataset.url && !$('#suTargetInput').value.trim()) {
        $('#suTargetInput').value = opt.dataset.url;
      }
    });
    $('#suHistorySelect')?.addEventListener('change', (e) => {
      const idx = e.target.value;
      if (idx !== '' && S.history[idx]) {
        S.record = S.history[idx].record;
        renderCheckboxes(S.record.options);
        if ($('#suExtraInput')) $('#suExtraInput').value = S.record.extra_info || '';
        renderPlan();
      }
    });
    $('#suOpenExtBtn')?.addEventListener('click', async () => {
      try {
        const res = await api('/api/setup/open-ext', { method: 'POST', body: {} });
        toast('확장프로그램 폴더 열림: ' + (res.path || 'extension'));
      } catch (e) {
        toast(e.message, true);
      }
    });
  }

  App.register('setup', {
    render() {
      loadLists();
    },
  });

  document.addEventListener('DOMContentLoaded', init);
})();
