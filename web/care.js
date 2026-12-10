/* ─────────────────────────────────────────────────────────────
   care.js — 기존 계약 업체용 정기 관리 점검 리포트 (4~7쪽, 노출 캡처 수에 따라)
   ───────────────────────────────────────────────────────────── */
(function () {
  'use strict';
  const App = window.App, $ = App.$, $$ = App.$$;
  const esc = App.util.escapeHtml;

  const PAGE_LABELS = ['1쪽 표지', '2쪽 세팅점검', '3쪽 키워드노출', '4쪽 블로그노출', '5쪽 운영제안'];
  const cr = { collectJob: null, facts: null, prompt: '', aiJob: null, reportJob: null, meta: null, timer: null };

  function api(path, opts) { return App.api(path, opts); }

  function render() {
    loadHealth();
    loadRecent();
  }

  async function loadHealth() {
    try {
      const h = await api('/api/diag/health');
      const b = h.browser || {};
      const chip = $('#careChipBrowser');
      const name = (b.browser_name || '').toLowerCase().includes('edge') ? 'Edge' : (b.browser_name || '').toLowerCase().includes('chrome') ? 'Chrome' : '';
      if (b.mode === 'none') { chip.textContent = '브라우저 없음'; chip.className = 'chip bad'; }
      else { chip.textContent = '브라우저 ' + (name || '준비됨'); chip.className = 'chip ok'; }
      const g = $('#careChipGemini');
      const has = h.key && h.key.has_key;
      g.textContent = has ? 'Gemini 연결됨' : 'Gemini 키 없음';
      g.className = 'chip ' + (has ? 'ok' : 'bad');
      $('#crGeminiKeyLine').textContent = has
        ? `Gemini 키가 준비되어 있습니다 (${h.key.source}). 바로 실행할 수 있습니다.`
        : 'Gemini 키가 없습니다. 설정에서 키를 넣거나 A(복붙) 모드를 쓰세요.';
      $('#crGeminiKeyLine').className = 'keyline' + (has ? ' ok' : '');
      const s = h.settings || {};
      $('#crClaudeKeyLine').textContent = s.has_anthropic
        ? `${s.model_claude} 모델로 실행합니다.` : 'Claude 키가 없습니다. 설정에서 넣어 주세요. (크레딧 필요)';
      $('#crClaudeKeyLine').className = 'keyline' + (s.has_anthropic ? ' ok' : '');
      $('#crClaudeModel').textContent = s.model_claude || '';
    } catch (e) { /* 조용히 */ }
  }

  function showLog(title) {
    $('#careLogCard').classList.remove('hidden');
    $('#careLogTitle').textContent = title;
    $('#careLogState').textContent = '';
    $('#careSpinner').className = 'spinner';
    $('#careLog').textContent = '';
    $('#careLogCard').scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  }

  function renderJob(job) {
    const pre = $('#careLog');
    const atBottom = pre.scrollTop + pre.clientHeight >= pre.scrollHeight - 30;
    pre.textContent = (job.log || []).join('\n');
    if (atBottom) pre.scrollTop = pre.scrollHeight;
    if (job.status === 'done') {
      $('#careSpinner').className = 'spinner done';
      $('#careLogState').textContent = '완료';
      $('#careLogTitle').textContent = job.kind === 'collect' ? '자동 수집 완료' : job.kind === 'ai' ? '관리 점검 작성 완료' : '관리 리포트 생성 완료';
    } else if (job.status === 'error') {
      $('#careSpinner').className = 'spinner err';
      $('#careLogTitle').textContent = job.error || '오류가 났습니다';
      $('#careLogState').textContent = '오류';
    }
  }

  function poll(jobId, onDone, onFail) {
    clearInterval(cr.timer);
    let misses = 0;
    cr.timer = setInterval(async () => {
      let job;
      try {
        job = await api('/api/diag/job/' + jobId);
        misses = 0;
      } catch (e) {
        // 프로그램을 다시 켜면 작업 목록이 사라져 404가 계속 온다. 그때는 폴링을 멈춘다.
        if (e.status === 404 && ++misses >= 5) {
          clearInterval(cr.timer);
          $('#careSpinner').className = 'spinner err';
          $('#careLogState').textContent = '중단';
          $('#careLogTitle').textContent = '진행 상황을 찾지 못했습니다';
          App.toast('프로그램이 다시 시작되어 진행 상황이 사라졌습니다. 1단계 수집부터 다시 실행해 주세요.', true);
          onFail && onFail({ error: '작업 정보를 찾지 못했습니다. 수집부터 다시 실행해 주세요.' });
        }
        return;
      }
      renderJob(job);
      if (job.status === 'done') { clearInterval(cr.timer); onDone(job); }
      else if (job.status === 'error') { clearInterval(cr.timer); onFail && onFail(job); }
    }, 1100);
  }

  /* ── 1단계 수집 ─────────────────────────────────────────── */
  $('#careForm').addEventListener('submit', async ev => {
    ev.preventDefault();
    const place = $('#crPlace').value.trim();
    if (!place) { App.toast('네이버 플레이스 주소를 넣어 주세요.', true); $('#crPlace').focus(); return; }
    const btn = $('#crCollect');
    btn.disabled = true; btn.textContent = '수집 중…';
    showLog('플레이스 현황 수집 중');
    try {
      const { job } = await api('/api/diag/collect', {
        method: 'POST',
        body: {
          business_name: $('#crName').value.trim(),
          keyword: $('#crKeyword').value.trim(),
          place_url: place,
          homepage_url: '',
        },
      });
      cr.collectJob = job;
      poll(job, async j => {
        btn.disabled = false; btn.textContent = '자동 수집 다시 실행';
        cr.facts = j.result || {};
        showSummary(cr.facts);
        $('#careStep2').classList.remove('hidden');
        try {
          const p = await api('/api/care/prompt/' + job);
          cr.prompt = p.prompt || '';
          $('#crPromptBox').value = cr.prompt;
          $('#crPromptLen').textContent = `프롬프트 ${cr.prompt.length.toLocaleString()}자 준비됨`;
        } catch (e) { /* 조용히 */ }
        $('#careStep2').scrollIntoView({ behavior: 'smooth', block: 'nearest' });
      }, () => { btn.disabled = false; btn.textContent = '자동 수집 시작'; });
    } catch (e) {
      btn.disabled = false; btn.textContent = '자동 수집 시작';
      App.toast(e.message, true);
    }
  });

  function showSummary(r) {
    $('#careSummary').classList.remove('hidden');
    $('#crSumName').textContent = `${r.name || '업체'} · ${r.address || ''}`;
    const kws = (r.keywords || []).slice(0, 5).join(', ') || '확인 중';
    const items = [
      ['방문자 리뷰', (r.reviews ?? '-') + '건'],
      ['등록 사진', (r.photos ?? '-') + '장'],
      ['대표 키워드', kws],
      ['캡처', (r.screenshots || []).length + '장'],
    ];
    $('#crStats').innerHTML = items.map(([k, v]) => `<div class="stat"><div class="k">${esc(k)}</div><div class="v">${esc(v)}</div></div>`).join('');
  }

  /* ── 2단계 모드 전환 & 실행 ─────────────────────────────── */
  $('#careModes').addEventListener('click', ev => {
    const btn = ev.target.closest('button[data-mode]');
    if (!btn) return;
    const mode = btn.dataset.mode;
    $$('#careModes button').forEach(b => b.classList.toggle('on', b === btn));
    $('#carePanePaste').classList.toggle('hidden', mode !== 'paste');
    $('#carePaneGemini').classList.toggle('hidden', mode !== 'gemini');
    $('#carePaneClaude').classList.toggle('hidden', mode !== 'claude');
  });

  $('#crCopyPrompt').addEventListener('click', () => {
    if (!cr.prompt) { App.toast('먼저 1단계 수집을 마쳐 주세요.', true); return; }
    App.copy(cr.prompt, '관리 리포트 프롬프트를 복사했습니다.');
  });
  $('#crShowPrompt').addEventListener('click', () => {
    $('#crPromptBox').classList.toggle('hidden');
  });

  async function runCareAI(provider, text) {
    if (!cr.collectJob) { App.toast('먼저 1단계 수집을 마쳐 주세요.', true); return; }
    showLog('관리 점검 내용 작성 중');
    try {
      const { job } = await api('/api/care/ai', {
        method: 'POST',
        body: { job_id: cr.collectJob, provider, text: text || '' },
      });
      cr.aiJob = job;
      poll(job, () => runCareReport(), null);
    } catch (e) { App.toast(e.message, true); }
  }

  $('#crPasteRun').addEventListener('click', () => {
    const txt = $('#crPasteBox').value.trim();
    if (!txt) { App.toast('AI가 준 JSON을 붙여넣어 주세요.', true); return; }
    runCareAI('paste', txt);
  });
  $('#crGeminiRun').addEventListener('click', () => runCareAI('gemini', ''));
  $('#crClaudeRun').addEventListener('click', () => runCareAI('claude', ''));

  async function runCareReport() {
    showLog('관리 리포트 PDF · 이미지 생성 중');
    try {
      const { job } = await api('/api/care/report', {
        method: 'POST',
        body: { job_id: cr.collectJob },
      });
      cr.reportJob = job;
      poll(job, j => showResult(j.result || {}, j.warnings || []), null);
    } catch (e) { App.toast(e.message, true); }
  }

  function showResult(meta, warns) {
    cr.meta = meta;
    $('#careStep3').classList.remove('hidden');
    $('#crResultName').textContent = `${meta.name || '관리 업체'} · ${meta.date || ''}`;
    const imgs = meta.images || [];
    const labels = (meta.page_labels && meta.page_labels.length) ? meta.page_labels : PAGE_LABELS;
    $('#crOpenImages').textContent = `카톡용 이미지(${imgs.length}장) 폴더 열기`;
    $('#crThumbs').innerHTML = imgs.map((p, i) => {
      const label = labels[i] || `${i + 1}쪽`;
      const url = '/file?path=' + encodeURIComponent(p);
      return `<a class="thumb" href="${url}" target="_blank" rel="noreferrer"><img src="${url}" alt="${esc(label)}"><div class="cap"><b>${esc(label)}</b><span class="muted">PNG</span></div></a>`;
    }).join('');
    if (meta.kakao_message) {
      $('#crKakaoBox').classList.remove('hidden');
      $('#crKakaoText').value = meta.kakao_message;
    } else {
      $('#crKakaoBox').classList.add('hidden');
    }
    const wb = $('#crWarnBox');
    const lines = [...(warns || []), ...((meta.errors || []) || [])];
    if (lines.length) {
      wb.classList.remove('hidden');
      wb.textContent = lines.join('\n');
    } else {
      wb.classList.add('hidden');
    }
    loadRecent();
    $('#careStep3').scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  }

  $('#crCopyKakao').addEventListener('click', () => {
    const txt = $('#crKakaoText').value.trim();
    if (!txt) return;
    App.copy(txt, '카톡 안내 멘트를 복사했습니다.');
  });

  async function openPath(p) {
    if (!p) { App.toast('파일이 아직 생성되지 않았습니다.', true); return; }
    await api('/api/diag/open', { method: 'POST', body: { path: p } });
  }
  $('#crOpenPdf').addEventListener('click', () => openPath(cr.meta && cr.meta.pdf));
  $('#crOpenImages').addEventListener('click', () => openPath(cr.meta && cr.meta.image_folder));
  $('#crOpenFolder').addEventListener('click', () => openPath(cr.meta && cr.meta.folder));
  $('#crSendReport').addEventListener('click', () => {
    const folder = cr.meta && (cr.meta.image_folder || cr.meta.folder);
    if (!folder) { App.toast('먼저 리포트를 만들어 주세요.', true); return; }
    const page = App.state.pages && App.state.pages.send;
    App.go('send');
    if (page && page.setFolder) page.setFolder(folder);
  });

  $('#careRecentBtn').addEventListener('click', () => {
    loadRecent();
    $('#careRecentCard').classList.remove('hidden');
    $('#careRecentCard').scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  });

  async function loadRecent() {
    try {
      const r = await api('/api/care/recent');
      const items = r.items || [];
      const card = $('#careRecentCard');
      const box = $('#careRecentList');
      if (!items.length) { card.classList.add('hidden'); return; }
      card.classList.remove('hidden');
      box.innerHTML = items.map(m => `
        <div class="recent-item">
          <div><b>${esc(m.name || '관리 리포트')}</b> <span class="muted">${esc(m.date || '')}</span></div>
          <div class="btn-row">
            ${m.kakao_message ? `<button type="button" class="ghost small" data-kakao="${esc(m.folder)}">카톡 멘트</button>` : ''}
            ${m.pdf ? `<button type="button" class="ghost small" data-open="${esc(m.pdf)}">PDF</button>` : ''}
            <button type="button" class="ghost small" data-open="${esc(m.folder)}">폴더</button>
            <button type="button" class="ghost small danger" data-del="${esc(m.folder)}">삭제</button>
          </div>
        </div>`).join('');
      box.querySelectorAll('button[data-kakao]').forEach(b => b.addEventListener('click', () => {
        const found = items.find(x => x.folder === b.dataset.kakao);
        if (found) showResult(found);
      }));
      box.querySelectorAll('button[data-open]').forEach(b => b.addEventListener('click', () => openPath(b.dataset.open)));
      box.querySelectorAll('button[data-del]').forEach(b => b.addEventListener('click', async () => {
        if (!confirm('이 관리 리포트를 삭제할까요?')) return;
        await api('/api/care/delete', { method: 'POST', body: { folder: b.dataset.del } });
        loadRecent();
      }));
    } catch (e) { /* 조용히 */ }
  }

  /* ── 홈의 '금일 관리 리포트 발송 업체'에서 업체를 넘겨받아 채운다 ── */
  function prefill(client) {
    if (!client) return;
    const nm = $('#crName');
    if (nm && client.name) nm.value = client.name;
    const placeEl = $('#crPlace');
    const mc = window.MemoCore;
    const link = (mc && mc.placeLink) ? mc.placeLink(client.place || '') : '';
    if (placeEl && link) placeEl.value = link;
    const form = $('#careForm');
    if (form) form.scrollIntoView({ behavior: 'smooth', block: 'start' });
    if (placeEl) {
      placeEl.focus();
      if (!link) App.toast(`${client.name || '업체'} 플레이스 주소가 메모에 없습니다. 주소를 넣어 주세요.`, true);
    }
  }

  App.register('care', { render, refresh: loadHealth, prefill });
})();
