/* ─────────────────────────────────────────────────────────────
   diagnosis.js — 9쪽 진단 리포트 (기존 생성기 흐름 그대로)
   ───────────────────────────────────────────────────────────── */
(function () {
  'use strict';
  const App = window.App, $ = App.$, $$ = App.$$;
  const esc = App.util.escapeHtml;
  const state = App.state;

  const PAGE_LABELS = ['1쪽 표지', '2쪽 점수표', '3쪽 경쟁 비교', '4쪽 문제점', '5쪽 AI 검색', '6쪽 수정 문안', '7쪽 체크리스트', '8쪽 키워드순위', '9쪽 블로그노출'];
  const dg = { collectJob: null, facts: null, prompt: '', aiJob: null, reportJob: null, meta: null, timer: null };

  function api(path, opts) { return App.api(path, opts); }

  function render() {
    loadHealth();
    loadRecent();
  }

  async function loadHealth() {
    try {
      const h = await api('/api/diag/health');
      const b = h.browser || {};
      const chip = $('#diagChipBrowser');
      const name = (b.browser_name || '').toLowerCase().includes('edge') ? 'Edge' : (b.browser_name || '').toLowerCase().includes('chrome') ? 'Chrome' : '';
      if (b.mode === 'none') { chip.textContent = '브라우저 없음'; chip.className = 'chip bad'; }
      else { chip.textContent = '브라우저 ' + (name || '준비됨'); chip.className = 'chip ok'; }
      const g = $('#diagChipGemini');
      const has = h.key && h.key.has_key;
      g.textContent = has ? 'Gemini 연결됨' : 'Gemini 키 없음';
      g.className = 'chip ' + (has ? 'ok' : 'bad');
      $('#dgGeminiKeyLine').textContent = has
        ? `Gemini 키가 준비되어 있습니다 (${h.key.source}). 바로 실행할 수 있습니다.`
        : 'Gemini 키가 없습니다. 설정에서 키를 넣거나 A(복붙) 모드를 쓰세요.';
      $('#dgGeminiKeyLine').className = 'keyline' + (has ? ' ok' : '');
      const s = h.settings || {};
      $('#dgClaudeKeyLine').textContent = s.has_anthropic
        ? `${s.model_claude} 모델로 실행합니다.` : 'Claude 키가 없습니다. 설정에서 넣어 주세요. (크레딧 필요)';
      $('#dgClaudeKeyLine').className = 'keyline' + (s.has_anthropic ? ' ok' : '');
      $('#dgClaudeModel').textContent = s.model_claude || '';
    } catch (e) { /* 조용히 */ }
  }

  /* ── 로그·폴링 ───────────────────────────────────────────── */
  function showLog(title) {
    $('#diagLogCard').classList.remove('hidden');
    $('#diagLogTitle').textContent = title;
    $('#diagLogState').textContent = '';
    $('#diagSpinner').className = 'spinner';
    $('#diagLog').textContent = '';
    $('#diagLogCard').scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  }

  function renderJob(job) {
    const pre = $('#diagLog');
    const atBottom = pre.scrollTop + pre.clientHeight >= pre.scrollHeight - 30;
    pre.textContent = (job.log || []).join('\n');
    if (atBottom) pre.scrollTop = pre.scrollHeight;
    if (job.status === 'done') {
      $('#diagSpinner').className = 'spinner done';
      $('#diagLogState').textContent = '완료';
      $('#diagLogTitle').textContent = job.kind === 'collect' ? '자동 수집 완료' : job.kind === 'ai' ? 'AI 진단 완료' : '리포트 생성 완료';
    } else if (job.status === 'error') {
      $('#diagSpinner').className = 'spinner err';
      $('#diagLogTitle').textContent = job.error || '오류가 났습니다';
      $('#diagLogState').textContent = '오류';
    }
  }

  function poll(jobId, onDone, onFail) {
    clearInterval(dg.timer);
    let misses = 0;
    dg.timer = setInterval(async () => {
      let job;
      try {
        job = await api('/api/diag/job/' + jobId);
        misses = 0;
      } catch (e) {
        // 프로그램을 다시 켜면 작업 목록이 사라져 404가 계속 온다. 그때는 폴링을 멈춘다.
        if (e.status === 404 && ++misses >= 5) {
          clearInterval(dg.timer);
          $('#diagSpinner').className = 'spinner err';
          $('#diagLogState').textContent = '중단';
          $('#diagLogTitle').textContent = '진행 상황을 찾지 못했습니다';
          App.toast('프로그램이 다시 시작되어 진행 상황이 사라졌습니다. 1단계 수집부터 다시 실행해 주세요.', true);
          onFail && onFail({ error: '작업 정보를 찾지 못했습니다. 수집부터 다시 실행해 주세요.' });
        }
        return;
      }
      renderJob(job);
      if (job.status === 'done') { clearInterval(dg.timer); onDone(job); }
      else if (job.status === 'error') { clearInterval(dg.timer); onFail && onFail(job); }
    }, 1100);
  }

  /* ── 1단계 ───────────────────────────────────────────────── */
  $('#diagForm').addEventListener('submit', async ev => {
    ev.preventDefault();
    const place = $('#dgPlace').value.trim();
    if (!place) { App.toast('네이버 플레이스 주소를 넣어 주세요.', true); $('#dgPlace').focus(); return; }
    const btn = $('#dgCollect');
    btn.disabled = true; btn.textContent = '수집 중…';
    showLog('자동 수집 중');
    try {
      const { job } = await api('/api/diag/collect', {
        method: 'POST',
        body: {
          business_name: $('#dgName').value.trim(),
          place_url: place,
          homepage_url: $('#dgHome').value.trim(),
          keyword: $('#dgKeyword').value.trim(),
          force_refresh: !!($('#dgForce') && $('#dgForce').checked),
        },
      });
      dg.collectJob = job;
      poll(job, onCollected, j => {
        btn.disabled = false; btn.textContent = '자동 수집 시작';
        App.toast(j.error || '수집에 실패했습니다.', true);
      });
    } catch (e) {
      btn.disabled = false; btn.textContent = '자동 수집 시작';
      App.toast(e.message, true);
    }
  });

  async function onCollected(job) {
    const btn = $('#dgCollect');
    btn.disabled = false; btn.textContent = '자동 수집 시작';
    dg.facts = job.result || {};
    renderSummary(job);
    fillGeo(job.result || {});
    $('#diagStep2').classList.remove('hidden');
    $('#diagStep3').classList.add('hidden');
    loadPrompt();
    App.toast('수집이 끝났습니다. 2단계에서 진단을 실행하세요.');
    $('#diagStep2').scrollIntoView({ behavior: 'smooth', block: 'start' });
  }

  const num = v => (v === null || v === undefined || v === '') ? '—' : Number(v).toLocaleString();

  function renderSummary(job) {
    const r = job.result || {};
    $('#diagSummary').classList.remove('hidden');
    $('#dgSumName').textContent = [r.name, r.address].filter(Boolean).join(' · ');
    const market = r.market || {}, kakao = r.kakao || {}, google = r.google || {};
    const items = [
      ['사진', `<b>${num(r.photos)}</b><small>장</small>`],
      ['방문자 리뷰', `<b>${num(r.reviews)}</b><small>건</small>`],
      ['검색 순위', `<b>${r.rank ? r.rank + '위' : '100위 밖'}</b>`],
      ['경쟁사', `<b>${(r.competitors || []).length}</b><small>곳 비교</small>`],
      ['카카오맵', kakao.found ? `<b>등록</b><small>리뷰 ${num(kakao.reviews)}</small>` : '<b>미확인</b>'],
      ['구글 지도', google.found ? `<b>${esc(google.name || '등록')}</b><small>${esc(google.category || '')}</small>` : '<b>미확인</b>'],
      ['화면 캡처', `<b>${(r.screenshots || []).length}</b><small>장</small>`],
      ['상위 100곳', `<b>0507 ${num(market.with_0507 || 0)}</b><small>톡톡 ${num(market.with_talktalk || 0)}</small>`],
    ];
    $('#dgStats').innerHTML = items.map(([k, v]) => `<div class="stat"><div class="k">${k}</div><div class="v">${v}</div></div>`).join('');
  }

  /* ── 프롬프트 ───────────────────────────────────────────── */
  async function loadPrompt() {
    if (!dg.collectJob) return;
    $('#dgPromptLen').textContent = '프롬프트 준비 중…';
    try {
      const d = await api('/api/diag/prompt/' + dg.collectJob);
      dg.prompt = d.prompt || '';
      $('#dgPromptLen').textContent = `${dg.prompt.length.toLocaleString()}자`;
      $('#dgPromptBox').value = dg.prompt;
    } catch (e) { $('#dgPromptLen').textContent = '프롬프트를 만들지 못했습니다.'; }
  }

  $('#dgCopyPrompt').onclick = async () => {
    if (!dg.prompt) await loadPrompt();
    if (!dg.prompt) return App.toast('프롬프트가 없습니다.', true);
    App.copy(dg.prompt, '프롬프트를 복사했습니다. Claude·ChatGPT에 붙여넣으세요.');
  };
  $('#dgShowPrompt').onclick = async () => {
    if (!dg.prompt) await loadPrompt();
    $('#dgPromptBox').classList.toggle('hidden');
  };

  /* ── 2단계 ───────────────────────────────────────────────── */
  $$('#diagModes button').forEach(b => b.onclick = () => {
    $$('#diagModes button').forEach(x => x.classList.toggle('on', x === b));
    const mode = b.dataset.mode;
    $('#panePaste').classList.toggle('hidden', mode !== 'paste');
    $('#paneGemini').classList.toggle('hidden', mode !== 'gemini');
    $('#paneClaude').classList.toggle('hidden', mode !== 'claude');
  });

  async function startAi(provider, text) {
    if (!dg.collectJob) return App.toast('먼저 1단계 수집을 해 주세요.', true);
    showLog(provider === 'paste' ? '붙여넣은 결과 확인 중' : 'AI 진단 중');
    try {
      const { job } = await api('/api/diag/ai', { method: 'POST', body: { job_id: dg.collectJob, provider, text: text || '' } });
      dg.aiJob = job;
      poll(job, () => {
        App.toast('진단이 끝났습니다. 리포트를 만듭니다.');
        startReport();
      }, j => App.toast(j.error || 'AI 진단에 실패했습니다.', true));
    } catch (e) { App.toast(e.message, true); }
  }

  $('#dgPasteRun').onclick = () => {
    const text = $('#dgPasteBox').value.trim();
    if (text.length < 50) return App.toast('AI가 준 결과를 붙여넣어 주세요.', true);
    if (!/[{]/.test(text)) return App.toast('JSON 형식이 아닙니다. 답변 전체를 복사해 주세요.', true);
    startAi('paste', text);
  };
  $('#dgGeminiRun').onclick = () => startAi('gemini');
  $('#dgClaudeRun').onclick = () => startAi('claude');

  /* ── 3단계 ───────────────────────────────────────────────── */
  async function startReport() {
    if (!dg.collectJob) return;
    showLog('9쪽 리포트 생성 중');
    try {
      const { job } = await api('/api/diag/report', { method: 'POST', body: { job_id: dg.collectJob } });
      dg.reportJob = job;
      poll(job, showResult, j => App.toast(j.error || '리포트 생성에 실패했습니다.', true));
    } catch (e) { App.toast(e.message, true); }
  }

  function showResult(job) {
    dg.meta = job.result || {};
    const m = dg.meta;
    $('#diagStep3').classList.remove('hidden');
    const imgs = m.images || [];
    $('#dgResultName').textContent = `${m.name} · ${m.pdf ? 'PDF 완료' : 'PDF 실패'} · 이미지 ${imgs.length}장`;
    $('#dgOpenImages').textContent = `카톡용 이미지(${imgs.length}장) 폴더 열기`;
    $('#dgThumbs').innerHTML = imgs.map((p, i) => {
      const url = '/file?path=' + encodeURIComponent(p);
      const label = (m.page_labels && m.page_labels[i]) || PAGE_LABELS[i] || ((i + 1) + '쪽');
      return `<a class="thumb" href="${url}" target="_blank" rel="noreferrer"><img src="${url}" alt="${label}"><div class="cap"><b>${label}</b><span class="muted">PNG</span></div></a>`;
    }).join('') || '<div class="muted">이미지를 만들지 못했습니다.</div>';
    const warn = (job.warnings && job.warnings.length)
      ? job.warnings.slice()
      : (job.log || []).filter(l => l.includes('확인 · ')).map(l => l.replace(/^.*확인 · /, ''));
    const box = $('#dgWarnBox');
    if (warn.length) {
      box.classList.remove('hidden');
      box.innerHTML = '<b>확인해 두실 것</b><ul>' + warn.map(w => `<li>${esc(w)}</li>`).join('') + '</ul>';
    } else box.classList.add('hidden');
    $('#diagStep3').scrollIntoView({ behavior: 'smooth', block: 'start' });
    loadRecent();
    App.toast('PDF와 카톡용 이미지를 만들었습니다.');
  }

  function openTarget(target) {
    if (dg.meta && dg.meta[target === 'pdf' ? 'pdf' : target === 'images' ? 'image_folder' : 'folder']) {
      const p = dg.meta[target === 'pdf' ? 'pdf' : target === 'images' ? 'image_folder' : 'folder'];
      return api('/api/open', { method: 'POST', body: { path: p } }).catch(e => App.toast(e.message, true));
    }
    if (!dg.reportJob) return App.toast('먼저 리포트를 만들어 주세요.', true);
    api('/api/diag/open', { method: 'POST', body: { job_id: dg.reportJob, target } }).catch(e => App.toast(e.message, true));
  }
  $('#dgOpenPdf').onclick = () => openTarget('pdf');
  $('#dgOpenImages').onclick = () => openTarget('images');
  $('#dgOpenFolder').onclick = () => openTarget('folder');
  $('#dgSendReport').onclick = () => {
    const folder = dg.meta && (dg.meta.image_folder || dg.meta.folder);
    if (!folder) return App.toast('먼저 리포트를 만들어 주세요.', true);
    const page = state.pages.send;
    App.go('send');
    if (page && page.setFolder) page.setFolder(folder);
  };

  /* ── AI 검색 실측 ───────────────────────────────────────── */
  function fillGeo(r) {
    const q = r.queries || {};
    $('#dgGeoLocal').value = q.local || '';
    $('#dgGeoBrand').value = q.brand || '';
    const checks = r.geo_checks || {};
    $$('.geo-table tr[data-engine]').forEach(tr => {
      const c = checks[tr.dataset.engine] || {};
      tr.querySelector('[data-slot="local"]').value = c.local || '미측정';
      tr.querySelector('[data-slot="brand"]').value = c.brand || '미측정';
      tr.querySelector('[data-slot="note"]').value = c.note || '';
    });
    $('#dgGeoMsg').textContent = r.has_homepage ? '홈페이지 SEO 항목도 함께 진단합니다.' : '홈페이지가 없어 플레이스·지도 기준으로 진단합니다.';
  }
  function readGeo() {
    const checks = {};
    $$('.geo-table tr[data-engine]').forEach(tr => {
      checks[tr.dataset.engine] = {
        local: tr.querySelector('[data-slot="local"]').value,
        brand: tr.querySelector('[data-slot="brand"]').value,
        note: tr.querySelector('[data-slot="note"]').value.trim(),
      };
    });
    return { checks, queries: { local: $('#dgGeoLocal').value.trim(), brand: $('#dgGeoBrand').value.trim() } };
  }
  $('#dgGeoSave').onclick = async () => {
    if (!dg.collectJob) return App.toast('먼저 1단계 수집을 해 주세요.', true);
    try {
      await api('/api/diag/geo', { method: 'POST', body: Object.assign({ job_id: dg.collectJob }, readGeo()) });
      $('#dgGeoMsg').textContent = '실측값을 저장했습니다. 리포트 5쪽에 반영됩니다.';
      App.toast('AI 검색 실측값을 저장했습니다.');
    } catch (e) { App.toast(e.message, true); }
  };
  $('#dgGeoGemini').onclick = async () => {
    if (!dg.collectJob) return App.toast('먼저 1단계 수집을 해 주세요.', true);
    $('#dgGeoMsg').textContent = 'Gemini에 질문하는 중…';
    try {
      await api('/api/diag/geo', { method: 'POST', body: Object.assign({ job_id: dg.collectJob }, readGeo()) });
      const { job } = await api('/api/diag/geo/gemini', { method: 'POST', body: { job_id: dg.collectJob } });
      poll(job, j => {
        const r = j.result || {};
        const loc = r.local && r.local.measured ? (r.local.mentioned ? '언급됨' : '언급 없음') : '측정 실패';
        const br = r.brand && r.brand.measured ? (r.brand.mentioned ? '언급됨' : '언급 없음') : '측정 실패';
        $('#dgGeoMsg').textContent = `Gemini 확인 · 지역+업종 ${loc} · 업체명 ${br}`;
        App.toast('Gemini 확인을 마쳤습니다.');
      }, j => App.toast(j.error || '확인 실패', true));
    } catch (e) { App.toast(e.message, true); }
  };

  /* ── 샘플·최근 ──────────────────────────────────────────── */
  $('#dgDemo').onclick = async () => {
    showLog('샘플 리포트 생성 중');
    try {
      const { job } = await api('/api/diag/demo', { method: 'POST', body: {} });
      dg.reportJob = job;
      poll(job, j => { $('#diagSummary').classList.add('hidden'); showResult(j); },
        j => App.toast(j.error || '샘플 생성에 실패했습니다.', true));
    } catch (e) { App.toast(e.message, true); }
  };

  async function loadHistory() {
    try {
      const d = await api('/api/diag/history');
      const items = d.items || [];
      const card = $('#diagCompareCard');
      if (!card) return;
      card.classList.toggle('hidden', items.length < 2);
      if (items.length < 2) return;
      const opts = items.map(it =>
        `<option value="${esc(it.path)}">${esc(it.name)} · ${esc(it.saved_at)} (${it.score}점 ${esc(it.grade)}등급)</option>`
      ).join('');
      const bSel = $('#dgCmpBefore'), aSel = $('#dgCmpAfter');
      bSel.innerHTML = opts;
      aSel.innerHTML = opts;
      // 같은 업체 스냅샷이 2개 이상이면 최신과 그 직전을 자동 선택
      const first = items[0];
      const prevSame = items.find((it, idx) => idx > 0 && it.name === first.name);
      aSel.value = first.path;
      bSel.value = (prevSame || items[1]).path;
    } catch (e) { /* 조용히 */ }
  }

  const cmpBtn = $('#dgCmpRun');
  if (cmpBtn) cmpBtn.onclick = async () => {
    const bp = $('#dgCmpBefore').value, ap = $('#dgCmpAfter').value;
    if (!bp || !ap || bp === ap) return App.toast('서로 다른 두 시점의 진단을 골라 주세요.', true);
    showLog('전·후 비교 리포트 생성 중');
    try {
      const { job } = await api('/api/diag/compare', { method: 'POST', body: { before_path: bp, after_path: ap } });
      dg.reportJob = job;
      poll(job, j => { showResult(j); loadRecent(); },
        j => App.toast(j.error || '비교 리포트 생성에 실패했습니다.', true));
    } catch (e) { App.toast(e.message, true); }
  };

  async function loadRecent() {
    try {
      const d = await api('/api/diag/recent');
      const items = d.items || [];
      $('#diagRecentCard').classList.toggle('hidden', !items.length);
      $('#diagRecentList').innerHTML = items.map((it, i) => `<div class="rr" data-i="${i}"><div style="flex:1;min-width:0"><b>${esc(it.name)}</b> <span>${esc(it.when)} · ${it.pdf ? 'PDF' : 'HTML'} · 이미지 ${(it.images || []).length}</span></div><button type="button" class="ghost small" data-del="${i}" title="리포트 삭제">삭제</button></div>`).join('');
      $$('#diagRecentList .rr').forEach(el => el.onclick = e => {
        if (e.target.closest('[data-del]')) return;
        const it = items[Number(el.dataset.i)];
        if (!it) return;
        dg.meta = { name: it.name, folder: it.folder, image_folder: it.folder, pdf: it.pdf, images: it.images, html: it.html };
        dg.reportJob = null;
        showResult({ result: dg.meta, log: [] });
      });
      $$('#diagRecentList [data-del]').forEach(btn => btn.onclick = async e => {
        e.stopPropagation();
        const it = items[Number(btn.dataset.del)];
        if (!it || !confirm(`'${it.name}' 리포트를 삭제할까요?`)) return;
        await api('/api/diag/delete', { method: 'POST', body: { folder: it.folder } });
        if (dg.meta && dg.meta.folder === it.folder) {
          dg.meta = null;
          $('#diagStep3').classList.add('hidden');
        }
        App.toast(it.name + ' 리포트 삭제 완료');
        loadRecent();
      });
      $('#diagRecentBtn').onclick = () => {
        App.go('diagnosis');
        $('#diagRecentCard').classList.remove('hidden');
        $('#diagRecentCard').scrollIntoView({ behavior: 'smooth', block: 'start' });
      };
    } catch (e) { /* 조용히 */ }
    loadHistory();
  }

  /* ── 업체에서 넘어오기 ──────────────────────────────────── */
  function prefill(client) {
    if (!client) return;
    $('#dgName').value = client.name || '';
    const place = window.MemoCore.placeLink(client.place || '');
    $('#dgPlace').value = place || '';
    $('#dgHome').value = '';
    $('#dgKeyword').value = '';
    $('#diagStep1').scrollIntoView({ behavior: 'smooth', block: 'start' });
    setTimeout(() => { (place ? $('#dgKeyword') : $('#dgPlace')).focus(); }, 300);
    App.toast(client.name + ' 정보를 채웠습니다. 플레이스 주소만 확인하고 수집을 시작하세요.');
  }

  App.register('diagnosis', { render, refresh: loadHealth, prefill });
})();
