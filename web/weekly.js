/* ─────────────────────────────────────────────────────────────
   weekly.js — 1개월 계약 업체 주 2회(8회차) 체계적 관리 & 업셀링 시스템
   ───────────────────────────────────────────────────────────── */
(function () {
  'use strict';
  const App = window.App, $ = App.$;
  const esc = App.util.escapeHtml;

  const SESSIONS = ['1', '2', '3', '4', '5', '6', '7', '8'];

  const CURRICULUM = {
    '1': {
      tag: '1주 1차 (D+3)',
      title: '1회차 · 진단서 설명 & 기초 세팅 교육',
      script: '진단리포트 핵심 2가지만 먼저 짚어드리고, "오늘부터 하나씩 같이 잡아갈게요"로 관리 시작 느낌을 확실히 줍니다.',
      kakao: (name) =>
        `안녕하세요 ${name} 대표님! 본질을 더하다 윤승일 팀장입니다 😊\n\n지난번 보내드린 진단 리포트 기준으로 오늘 1주차 첫 점검 안내드립니다.\n이번 주 목표는 [업종 분류 · 대표키워드 5개 · 소개글 보강] 3가지입니다.\n\n혹시 수정하시다가 막히시는 화면이나 문구가 있으시면 지금 편하게 캡처해서 보내주세요! 바로 다듬어 드리겠습니다.`,
      tasks: [
        { id: 's1_cat', label: '업종 분류 확인 (민박 → 펜션/풀빌라 등 정석 전환)' },
        { id: 's1_kw', label: '대표키워드 5개 채우기 (지역·업종 반복 빼고 독채·온수풀·애견 등 특징 중심)' },
        { id: 's1_desc', label: '업체 소개글 300자 이상 보강 (AI 검색용 특장점·이용안내)' },
      ],
    },
    '2': {
      tag: '1주 2차 (D+7)',
      title: '2회차 · 기초 세팅 이행 점검 & 예약/톡톡 지원',
      script: '잘 고쳐진 부분 2가지 먼저 칭찬 → 안 바뀐 1~2개 확인 → 막힌 화면·문구는 카톡으로 바로 보내드려 완료시킵니다.',
      kakao: (name) =>
        `안녕하세요 ${name} 대표님! 1주차 두 번째 점검일입니다 😊\n\n플레이스 확인해 보니 기초 세팅 반영 중이신 것 확인했습니다!\n아직 비어 있는 [0507 안심번호 / 네이버 톡톡 / 예약 연동] 부분만 같이 점검해 보려는데, 오늘 통화 편하신 시간 있으실까요?\n네이버 클립 1차 업로드도 이번 주에 함께 진행하겠습니다.`,
      tasks: [
        { id: 's2_check', label: '1회차 지시(업종·키워드·소개글) 실제 반영 여부 확인' },
        { id: 's2_base', label: '0507 안심번호 · 네이버 톡톡 · 예약 · 가격표 활성화' },
        { id: 's2_clip', label: '[대행] 네이버 클립 1~3건 업로드 & 전달' },
      ],
    },
    '3': {
      tag: '2주 1차 (D+10)',
      title: '3회차 · 사진·비주얼 전환 교육',
      script: '"손님이 들어왔을 때 예약 버튼을 누르게 만드는 건 첫 5장 사진입니다." 대표사진 5장과 전체 30장 기준을 안내합니다.',
      kakao: (name) =>
        `안녕하세요 ${name} 대표님! 2주차 첫 번째 점검 안내드립니다 😊\n\n이번 회차에서는 검색해서 들어온 손님이 바로 예약까지 이어지도록 [대표사진 5장 구성(외관·객실·부대시설) + 전체 사진 30장 채우기]를 점검합니다.\n보유하신 사진 중 고르기 애매한 컷들은 보내주시면 순서까지 잡아드리겠습니다!`,
      tasks: [
        { id: 's3_main', label: '대표사진 5장 구성 교육 (외관 · 주력 객실 · 스파/수영장/바비큐)' },
        { id: 's3_cnt', label: '플레이스 전체 사진 30장 이상 채우기 확인' },
        { id: 's3_left', label: '1주차 미완료 항목 최종 정리' },
      ],
    },
    '4': {
      tag: '2주 2차 (D+14)',
      title: '4회차 · 쿠폰·소식·리뷰 답글 교육 & 체험단',
      script: '"쿠폰과 새소식, 리뷰 답글이 살아있어야 체험단 글 보고 들어온 손님이 믿고 예약합니다."',
      kakao: (name) =>
        `안녕하세요 ${name} 대표님! 어느덧 2주차 두 번째 점검일입니다 😊\n\n오늘 점검 포인트는 [쿠폰·새소식 공지 등록]과 [방문자 리뷰 답글 시작]입니다.\n블로그·인스타 체험단 1차 모집도 병행 중이니, 예약 문의 들어올 때 특이사항 있으시면 바로 말씀해 주세요!`,
      tasks: [
        { id: 's4_coupon', label: '할인/웰컴 쿠폰 및 새소식 공지 등록' },
        { id: 's4_review', label: '방문자·영수증 리뷰 정성 답글 시작 교육' },
        { id: 's4_exp', label: '[대행] 블로그/인스타 체험단 1차 + 클립 4~7건 진행 확인' },
      ],
    },
    '5': {
      tag: '3주 1차 (D+17)',
      title: '5회차 · 중간 순위 · 노출 변화 점검',
      script: '순위 추적 화면으로 키워드 순위·방문자/블로그 리뷰 증가를 직접 짚어 드리며 "세팅 효과가 올라오고 있다"고 체감시킵니다.',
      kakao: (name) =>
        `안녕하세요 ${name} 대표님! 3주차 첫 점검 결과 공유드립니다 😊\n\n지난 2주간 세팅과 클립·체험단 반영 덕분에 핵심 키워드 노출과 지표가 움직이고 있습니다.\n지금 상태 재점검 한 번 돌려서 아직 보완할 부분만 딱 짚어드릴게요!`,
      tasks: [
        { id: 's5_rank', label: '핵심 키워드 검색 순위 변화 확인 (순위 추적)' },
        { id: 's5_blog', label: '블로그탭 노출 및 체험단·클립 유입 반응 확인' },
        { id: 's5_recheck', label: "'지금 상태 재점검' 실행해 진단서 이행률 중간 체크" },
      ],
    },
    '6': {
      tag: '3주 2차 (D+21)',
      title: '6회차 · 마감 1주 전 최종 보완 독려',
      script: '"다음 주가 1개월 마감이라 이번 주말까지 남은 항목을 채우셔야 전·후 비교 점수가 확 뜁니다!" 마지막 집중 보완 요청.',
      kakao: (name) =>
        `안녕하세요 ${name} 대표님! 3주차 두 번째 점검일입니다 😊\n\n다음 주면 1개월 과정 마무리라 이번 주까지 빠진 항목만 마저 채우면 전·후 비교 리포트에서 변화가 훨씬 크게 잡힙니다.\n클립 10건 마무리와 남은 보완 사항만 오늘 짧게 체크하고 넘어가실게요!`,
      tasks: [
        { id: 's6_clip', label: '[대행] 네이버 클립 10건 & 체험단 포스팅 업로드 확인' },
        { id: 's6_left', label: '진단서 미이행 항목 최종 완료 독려' },
        { id: 's6_cs', label: '대표님 불편/개선 요청사항 청취' },
      ],
    },
    '7': {
      tag: '4주 1차 (D+24)',
      title: '7회차 · 전·후 재점검 & 성과 자료 정리',
      script: '재점검 버튼으로 0일차 대비 점수·사진·리뷰·키워드 상승치를 확보하고, 마감 브리핑 자료를 미리 완성합니다.',
      kakao: (name) =>
        `안녕하세요 ${name} 대표님! 4주차 첫 점검일입니다 😊\n\n이번 주 마무리 미팅을 위해 현재 플레이스 전체 지표를 최종 수집하고 있습니다.\n지난 3주 반 동안 고생 많으셨고, 곧 1개월 전·후 비교 리포트 정리해서 바로 보내드리겠습니다!`,
      tasks: [
        { id: 's7_recheck', label: "'지금 상태 재점검' 최종 실행 (0일차 대비 변화 확보)" },
        { id: 's7_pdf', label: '개선 전·후 비교 리포트(PDF) 및 작업 링크 묶음 준비' },
        { id: 's7_plan', label: '정규 월 관리 전환 시 다음 달 운영 전략(키워드·체험단) 구상' },
      ],
    },
    '8': {
      tag: '4주 2차 (D+28 · 마감)',
      title: '8회차 · 전·후 비교 브리핑 & 정식 계약 제안',
      script: '"한 달 동안 기본 세팅만 잡았는데도 점수와 노출이 이만큼 올랐습니다. 이제부터는 매달 관리로 예약을 유지·확장할 단계입니다."',
      kakao: (name) =>
        `안녕하세요 ${name} 대표님! 오늘로 1개월 집중 관리 과정이 마무리됐습니다 😊\n\n처음 시작할 때와 비교한 [진단 점수 · 사진/리뷰 · 키워드 노출 변화 리포트]와 클립·체험단 작업 내역 모두 정리해 보내드립니다.\n이제 기본 틀이 탄탄히 잡혔으니, 다음 달부터는 정규 월 관리로 상위 노출과 예약 전환을 꾸준히 이어가시는 걸 추천드립니다. 편하신 시간에 말씀 나누시죠!`,
      tasks: [
        { id: 's8_pdf', label: '개선 전·후 비교 리포트(PDF) 및 작업 링크 묶음 발송' },
        { id: 's8_upsell', label: '정규 월 관리 재계약(업셀링) 제안 및 의사 확인' },
        { id: 's8_result', label: '전환 결과(계약 완료 / 보류 / 종료) 메모 기록' },
      ],
    },
  };

  const st = { items: [], selectedId: null, weekTab: '1', history: [], recheckTimer: null };
  function api(path, opts) { return App.api(path, opts); }

  function fillClientSelect() {
    const sel = $('#wkClientSelect');
    if (!sel) return;
    const clients = Object.values((App.state && App.state.clients) || {})
      .sort((a, b) => String(a.name || '').localeCompare(String(b.name || ''), 'ko'));
    sel.innerHTML = '<option value="">메모 업체 선택 (선택 사항)</option>' +
      clients.map(c => `<option value="${esc(c.id)}">${esc(c.name)}</option>`).join('');
  }

  async function render() {
    fillClientSelect();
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

  function nextSessionOf(it) {
    const wks = it.weeks || {};
    const sch = it.schedule || {};
    const nextK = SESSIONS.find(k => !(wks[k] && wks[k].done)) || '8';
    const s = sch[nextK] || {};
    const doneAll = SESSIONS.every(k => wks[k] && wks[k].done);
    return { key: nextK, sch: s, doneAll };
  }

  async function loadList() {
    try {
      const r = await api('/api/weekly/list');
      st.items = (r && r.items) || [];
      if (!st.selectedId && st.items.length > 0) st.selectedId = st.items[0].id;
      if (st.selectedId && !st.items.some(x => x.id === st.selectedId)) {
        st.selectedId = st.items.length ? st.items[0].id : null;
      }
      renderTodayBoard();
      renderList();
      renderDetail();
    } catch (e) { }
  }

  function renderTodayBoard() {
    const board = $('#wkTodayBoard');
    if (!board) return;
    if (!st.items.length) {
      board.innerHTML = '<div style="font-size:13px;color:#64748b">📅 1개월 업체를 등록하면 계약일 기준으로 <b>주 2회(총 8회차)</b> 소통 일정이 이곳에 자동으로 정리됩니다.</div>';
      return;
    }
    const due = [];
    const upcoming = [];
    st.items.forEach(it => {
      const { key, sch, doneAll } = nextSessionOf(it);
      if (doneAll) return;
      const diff = typeof sch.diff === 'number' ? sch.diff : 99;
      const entry = { it, key, sch, diff };
      if (diff <= 0) due.push(entry);
      else if (diff <= 3) upcoming.push(entry);
    });
    due.sort((a, b) => a.diff - b.diff);
    upcoming.sort((a, b) => a.diff - b.diff);

    const makeChip = ({ it, key, sch, diff }, isDue) => {
      const cur = CURRICULUM[key] || {};
      const badgeColor = diff < 0 ? '#dc2626' : (diff === 0 ? '#2563eb' : '#0f766e');
      const bg = diff < 0 ? '#fef2f2' : (diff === 0 ? '#eff6ff' : '#f0fdfa');
      const bd = diff < 0 ? '#fecaca' : (diff === 0 ? '#bfdbfe' : '#99f6e4');
      return `<button type="button" class="wk-board-jump" data-id="${esc(it.id)}" data-s="${esc(key)}"
        style="display:flex;align-items:center;gap:8px;padding:7px 11px;border-radius:10px;border:1px solid ${bd};background:${bg};cursor:pointer;text-align:left">
        <span style="font-weight:800;font-size:11.5px;color:${badgeColor}">${esc(sch.dday || '')}</span>
        <span style="font-weight:700;font-size:13px;color:#0f172a">${esc(it.name)}</span>
        <span style="font-size:11.5px;color:#475569">${esc(cur.tag || (key + '회차'))}</span>
      </button>`;
    };

    board.innerHTML = `
      <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:8px">
        <b style="font-size:14px">📅 오늘·임박한 주 2회 소통 일정</b>
        <span class="muted" style="font-size:12px">오늘/지연 ${due.length}건 · 3일 내 예정 ${upcoming.length}건</span>
      </div>
      <div style="display:flex;flex-wrap:wrap;gap:7px">
        ${due.length || upcoming.length
          ? due.map(x => makeChip(x, true)).join('') + upcoming.map(x => makeChip(x, false)).join('')
          : '<span class="muted" style="font-size:12.5px">오늘 예정된 소통 일정이 없습니다. 모든 업체가 일정대로 진행 중이에요 👍</span>'}
      </div>
    `;
    board.querySelectorAll('.wk-board-jump').forEach(b => {
      b.onclick = () => {
        st.selectedId = b.dataset.id;
        st.weekTab = b.dataset.s;
        renderList();
        renderDetail();
      };
    });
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
      const { key, sch, doneAll } = nextSessionOf(it);
      const doneCnt = SESSIONS.filter(w => wks[w] && wks[w].done).length;
      const dueTag = !doneAll && typeof sch.diff === 'number' && sch.diff <= 0
        ? `<span style="color:${sch.diff < 0 ? '#dc2626' : '#2563eb'};font-weight:700">${esc(sch.dday)}</span>`
        : esc(sch.dday || '');
      return `<button type="button" class="wk-item-btn" data-id="${esc(it.id)}" ${on}
        style="text-align:left;padding:10px;border-radius:10px;cursor:pointer;display:flex;justify-content:space-between;align-items:center">
        <div>
          <div style="font-weight:700;font-size:13.5px;color:#0f172a">${esc(it.name)}</div>
          <div style="font-size:11.5px;color:#64748b;margin-top:2px">${doneAll ? '8회차 완료' : `${key}회차 · ${esc(sch.date || '')} (${dueTag})`}</div>
        </div>
        <span class="chip ${doneCnt === 8 ? 'ok' : ''}" style="font-size:11px">${doneCnt}/8회</span>
      </button>`;
    }).join('');
    box.querySelectorAll('.wk-item-btn').forEach(btn => {
      btn.onclick = () => {
        st.selectedId = btn.dataset.id;
        const found = st.items.find(x => x.id === st.selectedId);
        if (found) st.weekTab = nextSessionOf(found).key;
        renderList();
        renderDetail();
      };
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
    const w = SESSIONS.includes(st.weekTab) ? st.weekTab : '1';
    const wData = wks[w] || {};
    const wChecks = (wData && wData.checks) || {};
    const cur = CURRICULUM[w] || CURRICULUM['1'];

    const schedHtml = SESSIONS.map(k => {
      const s = sch[k] || {};
      const done = wks[k] && wks[k].done;
      const isActive = w === k;
      const isDue = !done && typeof s.diff === 'number' && s.diff <= 0;
      const badge = done ? '✅ 완료' : (s.dday || '');
      const border = isActive ? '2px solid #2563eb' : (done ? '1px solid #86efac' : (isDue ? '1px solid #fca5a5' : '1px solid #e2e8f0'));
      const bg = done ? '#f0fdf4' : (isDue ? '#fef2f2' : '#f8fafc');
      return `<button type="button" class="wk-tab-btn" data-w="${k}"
        style="flex:1;min-width:86px;padding:7px 6px;border-radius:10px;border:${border};background:${bg};text-align:center;cursor:pointer">
        <div style="font-size:11px;font-weight:700;color:#475569">${esc(s.label || (k + '회차'))}</div>
        <div style="font-size:11.5px;margin-top:2px;color:#0f172a">${esc((s.date || '').slice(5))}</div>
        <div style="font-size:11px;font-weight:700;color:${done ? '#15803d' : (isDue ? '#dc2626' : '#2563eb')}">${esc(badge)}</div>
      </button>`;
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

    const kakaoDraft = cur.kakao ? cur.kakao(it.name) : '';

    box.innerHTML = `
      <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:10px;flex-wrap:wrap;border-bottom:1px solid #e2e8f0;padding-bottom:12px;margin-bottom:12px">
        <div>
          <h3 style="margin:0;font-size:18px">${esc(it.name)}</h3>
          <div style="font-size:12.5px;color:#64748b;margin-top:3px">계약 시작일(0일차): ${esc(it.start_date)} ${it.phone ? '· 연락처: ' + esc(it.phone) : ''}</div>
          ${it.place_url ? `<div style="font-size:12px;margin-top:2px"><a href="${esc(it.place_url)}" target="_blank">${esc(it.place_url)}</a></div>` : ''}
        </div>
        <div class="btn-row">
          <button type="button" class="primary" id="wkRecheckBtn">지금 상태 재점검 (전·후 비교)</button>
          <button type="button" class="ghost" id="wkDelBtn">삭제</button>
        </div>
      </div>

      <div id="wkRecheckLog" class="hidden" style="background:#0f172a;color:#e2e8f0;padding:10px;border-radius:8px;font-size:12px;margin-bottom:12px;white-space:pre-wrap"></div>

      <div style="font-size:12px;font-weight:700;color:#475569;margin-bottom:6px">주 2회 소통 일정 (클릭하면 해당 회차 교육·체크리스트로 이동)</div>
      <div style="display:grid;grid-template-columns:repeat(4,1fr);gap:7px;margin-bottom:14px">${schedHtml}</div>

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
        <div style="background:#f8fafc;border:1px solid #e2e8f0;border-radius:12px;padding:12px;margin-bottom:12px">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:6px">
            <div style="font-weight:700;color:#0f172a;font-size:14px">${esc(cur.title)} <span style="font-size:12px;color:#2563eb;font-weight:600">(${esc((sch[w] && sch[w].date) || '')})</span></div>
            <button type="button" class="ghost small" id="wkCopyKakao">💬 ${w}회차 카톡 안내 멘트 복사</button>
          </div>
          <div style="font-size:12px;color:#2563eb;background:#eff6ff;padding:7px 10px;border-radius:8px;margin-bottom:8px"><b>소통 포인트:</b> ${esc(cur.script)}</div>
          <div>${taskHtml}</div>
          <details style="margin-top:8px">
            <summary style="cursor:pointer;font-size:12px;color:#475569;font-weight:600">대표님께 보낼 카톡 안내 멘트 미리보기</summary>
            <textarea id="wkKakaoPreview" rows="6" style="width:100%;margin-top:6px;font-size:12.5px;line-height:1.5">${esc(kakaoDraft)}</textarea>
          </details>
        </div>

        <div class="form-grid">
          <label style="display:flex;align-items:center;gap:8px;flex-direction:row">
            <input type="checkbox" id="wkCallDone" ${wData.done ? 'checked' : ''} style="width:auto"> <b>${w}회차 소통·점검 완료</b>
          </label>
          <label>실제 소통 날짜
            <input type="date" id="wkCalledAt" value="${esc(wData.called_at || new Date().toISOString().slice(0, 10))}">
          </label>
          <label class="span2">대표님이 잘 안 되거나 막혀 하는 부분 (애로사항)
            <textarea id="wkBlocked" rows="2" placeholder="예: 사진 30장 채우는 게 어렵다고 하심 / 톡톡 설정 방법 모르겠다고 하심">${esc(wData.blocked || '')}</textarea>
          </label>
          <label class="span2">다음 회차까지 해오실 과제 · 소통 메모
            <textarea id="wkTodo" rows="2" placeholder="예: 이번 주 금요일까지 객실·외관 사진 10장 더 올리기로 함">${esc(wData.next_todo || '')}</textarea>
          </label>
        </div>
        <div class="btn-row" style="margin-top:8px">
          <button type="button" class="primary" id="wkSaveWeek">${w}회차 기록 저장</button>
        </div>
      </div>
    `;

    box.querySelectorAll('.wk-tab-btn').forEach(b => {
      b.onclick = () => { st.weekTab = b.dataset.w; renderDetail(); };
    });

    const copyBtn = $('#wkCopyKakao');
    if (copyBtn) copyBtn.onclick = async () => {
      const txt = ($('#wkKakaoPreview') && $('#wkKakaoPreview').value) || kakaoDraft;
      try {
        await navigator.clipboard.writeText(txt);
        App.toast(`${w}회차 카톡 안내 멘트를 복사했습니다!`);
      } catch (e) {
        App.toast('복사에 실패했습니다. 미리보기에서 직접 복사해 주세요.', true);
      }
    };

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
      App.toast(`${w}회차 점검 기록을 저장했습니다.`);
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

    const csel = $('#wkClientSelect');
    if (csel) csel.onchange = () => {
      const cid = csel.value;
      if (!cid) return;
      const c = ((App.state && App.state.clients) || {})[cid];
      if (!c) return;
      if ($('#wkName')) $('#wkName').value = c.name || '';
      if ($('#wkPhone') && c.phone) $('#wkPhone').value = c.phone;
      if ($('#wkPlace') && c.place) {
        const link = (window.MemoCore && window.MemoCore.placeLink(c.place)) || c.place;
        $('#wkPlace').value = link;
      }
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
      if (r && r.item) {
        st.selectedId = r.item.id;
        st.weekTab = '1';
      }
      App.toast('1개월 관리 업체로 등록했습니다. 주 2회(8회차) 일정이 잡혔어요!');
      await loadList();
    };
  }

  App.register('weekly', { render });
})();
