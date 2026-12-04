/* ─────────────────────────────────────────────────────────────
   secretary.js — 짱구비서 (펜션 영업 브리핑 · 카톡 답장)
   ───────────────────────────────────────────────────────────── */
(function () {
  'use strict';
  const App = window.App, $ = App.$, $$ = App.$$;
  const esc = App.util.escapeHtml;
  const state = App.state;

  let brief = null;
  let briefPayload = null;
  let replyResult = null;

  function rateFromClient(c) {
    const text = (c && c.rateLines || []).join(' ');
    const nums = [...text.matchAll(/(\d[\d,]*(?:\.\d+)?)\s*만/g)].map(m => Number(m[1].replace(/,/g, '')));
    if (!nums.length) return '';
    const avg = nums.reduce((a, b) => a + b, 0) / nums.length;
    return String(Math.round(avg));
  }

  function payload() {
    return {
      region: ($('#brRegion').value || '').trim(),
      name: ($('#brName').value || '').trim(),
      category: $('#brCategory').value,
      rate: Number($('#brRate').value || 0),
      topic: $('#brTopic').value,
    };
  }

  function autoGrow(el) {
    if (!el) return;
    el.style.height = 'auto';
    el.style.height = Math.max(el.scrollHeight + 4, 300) + 'px';
  }

  function setBusy(btn, busy, label) {
    if (!btn) return;
    btn.disabled = busy;
    if (busy) { btn.dataset.label = btn.textContent; btn.textContent = label || '만드는 중…'; }
    else if (btn.dataset.label) { btn.textContent = btn.dataset.label; delete btn.dataset.label; }
  }

  function showResult(res) {
    brief = res;
    briefPayload = payload();
    $('#brHeadline').textContent = res.headline || '브리핑';
    $('#brOut').value = res.kakao || '';
    $('#brChars').textContent = `${(res.kakao || '').length}자`;
    const engine = res.engine === 'gemini' ? 'Gemini' : res.engine === 'paste' ? '붙여넣기' : '기본 엔진';
    $('#brMeta').textContent = `${res.week || ''} · ${res.topic_label || ''} · ${engine}`;
    renderWarnings(res.warnings || [], '#brWarn');
    const src = $('#brSourceList');
    src.innerHTML = (res.sources || []).map(f => `<p>· ${esc(f.text)} <span style="color:#a6b2c1">(${esc(f.source)})</span></p>`).join('')
      || '<p>이 주제는 수치 없이 원칙만 사용했습니다.</p>';
    const experts = res.experts || [];
    if (experts.length) src.innerHTML += `<p style="margin-top:8px">${experts.map(e => `<b>${esc(e.name)}</b> ${esc(e.lens)}`).join(' · ')}</p>`;
    $('#brSources').open = (res.warnings || []).length > 0;
    autoGrow($('#brOut'));
    // 마지막 결과에서 업체명이 있으면 발송 준비 버튼 활성화
    $('#brSendFirm').disabled = !briefPayload.name;
  }

  function renderWarnings(list, sel) {
    const box = $(sel);
    if (!list || !list.length) { box.classList.add('hidden'); box.innerHTML = ''; return; }
    box.classList.remove('hidden');
    box.innerHTML = '<b>확인해 주세요</b><ul>' + list.map(w => `<li>${esc(w)}</li>`).join('') + '</ul>';
  }

  async function build() {
    const btn = $('#brBuild');
    setBusy(btn, true);
    try {
      const d = await App.api('/api/briefing/build', { method: 'POST', body: { payload: payload() } });
      showResult(d.result);
      App.toast('브리핑을 만들었습니다. 문안을 확인해 보세요.');
    } catch (e) { App.toast(e.message, true); }
    finally { setBusy(btn, false); }
  }

  async function aiBuild() {
    const btn = $('#brAi');
    setBusy(btn, true, 'Gemini 작성 중…');
    try {
      const d = await App.api('/api/briefing/ai', { method: 'POST', body: { payload: payload() } });
      showResult(d.result);
      App.toast('Gemini 브리핑을 만들었습니다.');
    } catch (e) { App.toast(e.message, true); }
    finally { setBusy(btn, false); }
  }

  async function copyPrompt() {
    try {
      const d = await App.api('/api/briefing/prompt', { method: 'POST', body: { payload: payload() } });
      await App.copy(d.prompt, '프롬프트를 복사했습니다. Claude·ChatGPT에 붙여넣고 결과를 아래 칸에 넣으세요.');
    } catch (e) { App.toast(e.message, true); }
  }

  async function usePaste() {
    const text = ($('#brPaste').value || '').trim();
    if (!text) return App.toast('AI 결과를 붙여넣어 주세요.', true);
    const btn = $('#brUsePaste');
    setBusy(btn, true);
    try {
      const d = await App.api('/api/briefing/paste', { method: 'POST', body: { payload: payload(), text } });
      showResult(d.result);
      App.toast('붙여넣은 결과로 브리핑을 채웠습니다.');
    } catch (e) { App.toast(e.message, true); }
    finally { setBusy(btn, false); }
  }

  async function saveBrief() {
    if (!brief) return App.toast('먼저 브리핑을 만들어 주세요.', true);
    const result = Object.assign({}, brief, { kakao: $('#brOut').value });
    try {
      const d = await App.api('/api/briefing/save', { method: 'POST', body: { result, payload: briefPayload || payload() } });
      App.toast('보관함에 저장했습니다. (' + d.saved.when + ')');
      loadRecent();
    } catch (e) { App.toast(e.message, true); }
  }

  function prepSend() {
    if (!briefPayload || !briefPayload.name) return App.toast('업체명을 넣으면 카톡 검색 이름까지 준비합니다.', true);
    const day = state.today;
    const searchName = `${day.slice(2).replace(/-/g, '.')} ${briefPayload.name}`;
    App.copy($('#brOut').value, `브리핑을 복사했습니다. 카톡에서 '${searchName}'을 검색해 붙여넣으세요.`);
  }

  async function loadRecent() {
    try {
      const d = await App.api('/api/briefing/recent');
      const box = $('#brRecent');
      box.innerHTML = (d.items || []).length ? (d.items || []).map(it => `<div class="rb" data-i="${esc(it.path)}"><span style="color:inherit;font-size:12px">${esc(it.headline || it.topic_label || '브리핑')}</span><span>${esc(it.when.slice(5))}</span></div>`).join('')
        : '<div class="empty small">저장한 브리핑이 없습니다.</div>';
      $$('.rb', box).forEach(el => el.onclick = () => {
        const it = (d.items || []).find(x => x.path === el.dataset.i);
        if (!it) return;
        $('#brOut').value = it.kakao || '';
        $('#brHeadline').textContent = it.headline || '저장한 브리핑';
        $('#brChars').textContent = `${(it.kakao || '').length}자`;
        $('#brMeta').textContent = `${it.when} · ${it.topic_label || ''}`;
        autoGrow($('#brOut'));
      });
    } catch (e) { /* 조용히 */ }
  }

  /* ── 답장 ─────────────────────────────────────────────────── */
  async function replyAi() {
    const btn = $('#rpAi');
    setBusy(btn, true, '작성 중…');
    try {
      const d = await App.api('/api/reply/ai', {
        method: 'POST',
        body: { received: $('#rpReceived').value, request: $('#rpRequest').value },
      });
      showReply(d.result);
      App.toast('답장 초안을 만들었습니다.');
    } catch (e) { App.toast(e.message, true); }
    finally { setBusy(btn, false); }
  }

  function showReply(res) {
    replyResult = res;
    $('#rpOut').value = res.answer || '';
    $('#rpChars').textContent = `${(res.answer || '').length}자`;
    $('#rpMeta').textContent = (res.engine === 'gemini' ? 'Gemini' : '붙여넣기') + ' · ' + (res.generated_at || '').replace('T', ' ').slice(5, 16);
    renderWarnings(res.warnings || [], '#rpWarn');
    autoGrow($('#rpOut'));
  }

  async function replyPrompt() {
    try {
      const d = await App.api('/api/reply/prompt', {
        method: 'POST',
        body: { received: $('#rpReceived').value, request: $('#rpRequest').value },
      });
      await App.copy(d.prompt, '프롬프트를 복사했습니다. AI에 붙여넣고 답을 아래 칸에 넣으세요.');
    } catch (e) { App.toast(e.message, true); }
  }

  async function replyPaste() {
    const text = ($('#rpPaste').value || '').trim();
    if (!text) return App.toast('답장을 붙여넣어 주세요.', true);
    try {
      const d = await App.api('/api/reply/paste', { method: 'POST', body: { text } });
      showReply(d.result);
      App.toast('붙여넣은 답장을 정리했습니다.');
    } catch (e) { App.toast(e.message, true); }
  }

  /* ── 키 상태 ─────────────────────────────────────────────── */
  async function keyState() {
    try {
      const h = await App.api('/api/health');
      const k = h.key || {};
      const text = k.has_key ? `Gemini 연결됨 · ${k.source}` : 'Gemini 키 없음 · 기본 엔진이나 복붙 모드를 쓰세요';
      $('#brKeyState').textContent = text;
      $('#rpKeyState').textContent = text;
    } catch (e) { /* 조용히 */ }
  }

  /* ── 업체 prefill ────────────────────────────────────────── */
  function prefillBrief(client) {
    switchTab('brief');
    if (!client) return;
    $('#brRegion').value = App.regionOf(client);
    $('#brName').value = client.name || '';
    $('#brRate').value = rateFromClient(client);
    const addr = client.address || '';
    const cat = /캠핑/.test(addr + client.name) ? '캠핑장' : /글램핑/.test(addr + client.name) ? '글램핑' : /풀빌라/.test(client.name) ? '풀빌라' : '펜션';
    $('#brCategory').value = cat;
    App.toast(client.name + ' 기준으로 채웠습니다. 주제를 고르고 브리핑을 만드세요.');
  }

  function switchTab(which, passive) {
    if (!['live', 'brief', 'reply'].includes(which)) which = 'live';
    $$('#secTabs button').forEach(b => b.classList.toggle('on', b.dataset.sec === which));
    $('#secLive').classList.toggle('hidden', which !== 'live');
    $('#secBrief').classList.toggle('hidden', which !== 'brief');
    $('#secReply').classList.toggle('hidden', which !== 'reply');
    if (which === 'live' && !passive) ensureLive();
  }

  function fillFirms() {
    const list = Object.values(state.clients || {}).map(c => c.name).filter(Boolean);
    $('#firmNames').innerHTML = list.slice(0, 300).map(n => `<option value="${esc(n)}"></option>`).join('');
  }

  /* ── 이벤트 ──────────────────────────────────────────────── */
  $$('#secTabs button').forEach(b => b.onclick = () => switchTab(b.dataset.sec));
  $('#brBuild').onclick = build;
  $('#brAi').onclick = aiBuild;
  $('#brPrompt').onclick = copyPrompt;
  $('#brUsePaste').onclick = usePaste;
  $('#brCopy').onclick = () => {
    const text = $('#brOut').value.trim();
    if (!text) return App.toast('복사할 문안이 없습니다.', true);
    App.copy(text, '카톡에 붙여넣을 문안을 복사했습니다.');
  };
  $('#brSave').onclick = saveBrief;
  $('#brSendFirm').onclick = prepSend;
  $('#brOut').addEventListener('input', () => { $('#brChars').textContent = `${$('#brOut').value.length}자`; });
  $('#brFill').onclick = () => {
    const c = Object.values(state.clients || {}).find(x => x.name === $('#brName').value.trim());
    if (!c) return App.toast('메모에 있는 업체명을 먼저 넣어 주세요.', true);
    $('#brRegion').value = App.regionOf(c);
    const rate = rateFromClient(c);
    if (rate) $('#brRate').value = rate;
    App.toast(c.name + ' 의 주소·객단가로 채웠습니다.');
  };

  $('#rpAi').onclick = replyAi;
  $('#rpPrompt').onclick = replyPrompt;
  $('#rpPasteUse').onclick = replyPaste;
  $('#rpCopy').onclick = () => {
    const text = $('#rpOut').value.trim();
    if (!text) return App.toast('복사할 답장이 없습니다.', true);
    App.copy(text, '답장을 복사했습니다.');
  };
  $('#rpOut').addEventListener('input', () => { $('#rpChars').textContent = `${$('#rpOut').value.length}자`; });


  /* ── 실시간 지역 브리핑 ─────────────────────────────────────── */
  const liveState = { result: null, region: '', firm: '', regions: [], selected: new Set(), sent: {}, busy: false, fetched: '', regionHint: '', booted: false, autoTried: false };

  // 지역 빠른 선택 — 자주 가는 지역은 눌러서 바로 고른다.
  const PRESETS = [
    { key: '제주', label: '제주', regions: ['제주', '서귀포'], provinces: ['제주'], fallback: '제주' },
    { key: '가평', label: '가평', regions: ['가평'] },
    { key: '강원', label: '강원', provinces: ['강원'], fallback: '강원' },
    { key: '경주', label: '경주', regions: ['경주'] },
    { key: '부산', label: '부산', provinces: ['부산'], fallback: '부산' },
    { key: '서울', label: '서울', provinces: ['서울'], fallback: '서울' },
    { key: '남양주/양평', label: '남양주/양평', regions: ['남양주', '양평'] },
    { key: '여수/남해', label: '여수/남해', regions: ['여수', '남해'] },
  ];

  function memoRegion(label) {
    return liveState.regions.find(r => r.label === label) || null;
  }

  function presetLabels(p) {
    const hit = [];
    if (p.regions) hit.push(...p.regions);
    if (p.provinces) {
      liveState.regions.forEach(r => {
        if (p.provinces.includes(r.province) && !hit.includes(r.label)) hit.push(r.label);
      });
    }
    const labels = hit.filter(Boolean);
    if (!labels.length && p.fallback) return [p.fallback];
    return labels;
  }

  function presetCount(p) {
    return presetLabels(p).reduce((sum, l) => sum + ((memoRegion(l) || {}).count || 0), 0);
  }

  function toggleLabel(label) {
    if (!label) return;
    if (liveState.selected.has(label)) liveState.selected.delete(label);
    else liveState.selected.add(label);
    rememberRegions([...liveState.selected]);
    renderRegionChips();
  }

  function sentKey() { return 'brief-recipients:regions:' + state.today; }
  function loadSent() {
    try { liveState.sent = JSON.parse(localStorage.getItem(sentKey()) || '{}') || {}; }
    catch (e) { liveState.sent = {}; }
  }
  function saveSent() { try { localStorage.setItem(sentKey(), JSON.stringify(liveState.sent)); } catch (e) { } }
  function selectedRegions() {
    const stored = localStorage.getItem('brief-regions');
    if (stored) {
      try { return JSON.parse(stored); } catch (e) { }
    }
    return [];
  }
  function rememberRegions(list) { try { localStorage.setItem('brief-regions', JSON.stringify(list)); } catch (e) { } }

  async function loadLiveRegions() {
    try {
      const d = await App.api('/api/briefing/regions', { method: 'POST', body: { clients: slimClients() } });
      liveState.regions = d.regions || [];
      const saved = selectedRegions();
      if (!liveState.selected.size) {
        const pick = saved.length ? saved : liveState.regions.slice(0, 4).map(r => r.label);
        pick.forEach(l => liveState.selected.add(l));
      }
      if (liveState.regionHint) {
        liveState.selected.add(liveState.regionHint);
        liveState.regionHint = '';
      }
      renderRegionChips();
      const sel = $('#liveRegionSelect');
      if (sel) sel.onchange = () => { liveState.region = sel.value; renderLive(); };
    } catch (e) { renderRegionChips(); }
  }

  function renderRegionChips() {
    // ① 자주 쓰는 지역 버튼
    const presets = $('#livePresets');
    if (presets) {
      presets.innerHTML = '<span class="rp-k">빠른 선택</span>' + PRESETS.map(p => {
        const labels = presetLabels(p);
        const on = labels.length && labels.every(l => liveState.selected.has(l));
        const n = presetCount(p);
        return `<button type="button" class="rp-chip${on ? ' on' : ''}" data-preset="${esc(p.key)}"
          title="${esc(labels.join(', ') || p.label)}">${esc(p.label)}${n ? `<em>${n}</em>` : ''}</button>`;
      }).join('');
    }
    $$('#livePresets [data-preset]').forEach(b => b.onclick = () => {
      const p = PRESETS.find(x => x.key === b.dataset.preset);
      if (!p) return;
      const labels = presetLabels(p);
      const on = labels.length && labels.every(l => liveState.selected.has(l));
      labels.forEach(l => { if (on) liveState.selected.delete(l); else liveState.selected.add(l); });
      rememberRegions([...liveState.selected]);
      renderRegionChips();
    });
    // ② 메모에서 찾은 지역
    const box = $('#liveMemoChips');
    if (box) {
      const rows = liveState.regions.slice(0, 16);
      box.innerHTML = rows.length ? rows.map(r => {
        const on = liveState.selected.has(r.label);
        return `<button type="button" class="rp-chip memo${on ? ' on' : ''}" data-region="${esc(r.label)}"
          title="${esc((r.firms || []).slice(0, 5).join(', '))}">${esc(r.label)} <em>${r.count}</em></button>`;
      }).join('') : '<span class="rp-empty">메모에서 주소가 있는 업체를 찾지 못했습니다. 위 빠른 선택이나 직접 입력으로 골라 주세요.</span>';
      $$('#liveMemoChips .rchip, #liveMemoChips [data-region]').forEach(b => b.onclick = () => toggleLabel(b.dataset.region));
    }
    // ③ 직접 입력 목록
    const list = $('#liveRegionList');
    if (list) {
      list.innerHTML = liveState.regions.slice(0, 40).map(r => `<option value="${esc(r.label)}"></option>`).join('');
    }
    // ④ 선택 요약
    const note = $('#livePickNote');
    if (note) {
      const picked = [...liveState.selected];
      note.textContent = picked.length
        ? `선택한 지역 ${picked.length}곳 · ${picked.slice(0, 6).join(', ')}${picked.length > 6 ? ' 외' : ''} — [실시간으로 가져오기]를 누르면 이 지역으로 브리핑을 만듭니다.`
        : '지역을 하나도 고르지 않으면 메모에서 업체가 많은 지역 순으로 자동 선택합니다.';
    }
    const dt = $('#liveDate');
    if (dt) dt.textContent = `${state.today.replace(/-/g, '.')} 기준`;
    const mirror = $('#liveRegionsChips');
    if (mirror) {
      const picked = [...liveState.selected];
      mirror.innerHTML = picked.length
        ? picked.map(l => `<button type="button" class="rchip on" data-unpick="${esc(l)}" title="빼기">${esc(l)} ✕</button>`).join('')
        : '<span class="muted">위 [지역 선택]에서 조회할 지역을 고르세요.</span>';
      $$('#liveRegionsChips [data-unpick]').forEach(b => b.onclick = () => toggleLabel(b.dataset.unpick));
    }
  }

  function selectMemoRegions() {
    const rows = liveState.regions.slice(0, 6);
    if (!rows.length) {
      const carry = [...liveState.selected];
      App.toast(carry.length ? '메모에서 지역을 찾지 못했습니다. 지금 고른 지역으로 브리핑을 만듭니다.' :
        '메모에서 주소가 있는 업체를 찾지 못했습니다. 위 빠른 선택이나 직접 입력으로 지역을 골라 주세요.', !carry.length);
      return;
    }
    liveState.selected = new Set(rows.map(r => r.label));
    rememberRegions([...liveState.selected]);
    renderRegionChips();
    App.toast(`메모 지역 ${rows.length}곳을 선택했습니다. [실시간으로 가져오기]를 눌러 주세요.`);
  }

  function addCustomRegion() {
    const inp = $('#liveRegionInput');
    const value = (inp.value || '').trim();
    if (!value) return App.toast('지역 이름을 입력해 주세요.', true);
    value.split(/[,/·]/).map(v => v.trim()).filter(Boolean).forEach(v => liveState.selected.add(v));
    rememberRegions([...liveState.selected]);
    inp.value = '';
    renderRegionChips();
  }

  function slimClients() {
    return Object.values(state.clients || {}).map(c => ({
      name: c.name, id: c.id, manager: c.manager, address: c.address, phone: c.phone,
      place: c.place, registeredOn: c.registeredOn || c.kStart || '',
      history: (c.history || []).slice(0, 6),
    }));
  }

  async function runLive(refresh) {
    if (liveState.busy) return;
    if (!liveState.selected.size) {
      liveState.regions.slice(0, 4).forEach(r => liveState.selected.add(r.label));
      renderRegionChips();
    }
    liveState.busy = true;
    const btn = $('#liveRefresh');
    const label = btn ? btn.textContent : '';
    if (btn) { btn.disabled = true; btn.textContent = refresh ? '실시간으로 가져오는 중…' : '불러오는 중…'; }
    const st = $('#liveStatus');
    if (st) st.textContent = '날씨·뉴스를 확인하는 중입니다. 10~20초 걸립니다.';
    try {
      const d = await App.api('/api/briefing/live', {
        method: 'POST',
        body: {
          regions: [...liveState.selected],
          clients: slimClients(),
          refresh: !!refresh,
        },
      });
      liveState.result = d.result;
      liveState.fetched = (d.result.fetched_at || '').replace('T', ' ');
      const first = (d.result.regions || [])[0];
      liveState.region = liveState.region || (first ? first.label : '');
      loadSent();
      renderLive();
      const notes = d.result.notices || [];
      if (st) st.textContent = `마지막 확인 ${liveState.fetched}`
        + (d.result.errors && d.result.errors.length ? ` · 일부 실패 ${d.result.errors.length}건` : '')
        + (notes.length ? ` · ${notes[0]}` : '');
      App.toast('실시간 브리핑을 준비했습니다.');
    } catch (e) {
      if (st) st.textContent = e.message;
      App.toast(e.message, true);
    } finally {
      liveState.busy = false;
      if (btn) { btn.disabled = false; btn.textContent = label; }
    }
  }

  function regionResult(label) {
    const list = (liveState.result || {}).regions || [];
    return list.find(r => r.label === label) || list[0] || null;
  }

  function fmtDay(d) {
    return `${Number(d.date.slice(5, 7))}월 ${Number(d.date.slice(8, 10))}일(${d.dow})`;
  }

  function renderLive() {
    const res = liveState.result;
    if (!res) {
      const st = $('#liveStatus');
      if (st && st.textContent === '—') st.textContent = '지역을 고르고 실시간으로 가져오기를 누르세요.';
      return;
    }
    const noticeText = (res.notices && res.notices[0]) || '';
    $('#liveHeadline').textContent = (res.regions || []).length
      ? (res.headline || '')
      : (noticeText || '위 [지역 선택]에서 지역을 고르고 [실시간으로 가져오기]를 눌러 주세요.');
    // 업계 소식
    const ind = res.industry || [];
    $('#liveIndustry').innerHTML = ind.length ? ind.map(n => `<li>
        <a href="${esc(n.link || '#')}" target="_blank" rel="noreferrer">${esc(n.title)}</a>
        <span class="src">${esc(n.source || '뉴스')}${n.date ? ' · ' + esc(n.date) : ''}</span>
      </li>`).join('') : '<li class="empty small">최근 확인된 업계 소식이 없습니다.</li>';
    // 지역 select
    const sel = $('#liveRegionSelect');
    const regions = res.regions || [];
    sel.innerHTML = regions.map(r => `<option value="${esc(r.label)}"${r.label === liveState.region ? ' selected' : ''}>${esc(r.label)} · ${r.count}곳</option>`).join('') || '<option value="">지역 없음</option>';
    if (!liveState.region && regions.length) liveState.region = regions[0].label;
    const region = regionResult(liveState.region);
    $('#liveDemandRegion').textContent = region ? `${region.label} · 날씨/행사` : '지역 기준';
    // 날씨 요약 + 수요
    const demand = region ? (region.demand || []) : [];
    const weatherLine = region && region.weather && region.weather.days.length
      ? `<li class="weather-strip">${region.weather.days.slice(0, 5).map(d => `<span class="${(d.pop >= 60 || d.code >= 61) ? 'wet' : ''}"><b>${d.dow}</b><i>${d.text}</i><em>${d.tmin}~${d.tmax}°</em><u>${d.pop}%</u></span>`).join('')}</li>`
      : '';
    $('#liveDemand').innerHTML = weatherLine + (demand.length ? demand.map(n => `<li>
        <b>${esc(n.when)}</b> ${esc(n.text)}
        <span class="src">${n.link ? `<a href="${esc(n.link)}" target="_blank" rel="noreferrer">${esc(n.source)}</a>` : esc(n.source)}</span>
      </li>`).join('') : '<li class="empty small">확인된 소식이 없습니다.</li>');
    // 업체 · 문구
    const firms = region ? (region.firms || []) : [];
    const fsel = $('#liveFirm');
    const prev = fsel.value;
    fsel.innerHTML = firms.map(f => `<option value="${esc(f.key)}">${esc(f.name)}${f.recent6 ? '' : ' (6개월 이전)'}</option>`).join('') || '<option value="">업체 없음</option>';
    if (prev && firms.some(f => f.key === prev)) fsel.value = prev;
    else if (firms.length) fsel.value = firms[0].key;
    fsel.onchange = () => { liveState.firm = fsel.value; renderMessage(region); };
    renderMessage(region);
    // 발송 목록
    renderFirmList();
  }

  function renderMessage(region) {
    if (!region) { $('#liveMsg').value = ''; return; }
    const firms = region.firms || [];
    const f = firms.find(x => x.key === $('#liveFirm').value) || firms[0];
    liveState.firm = f ? f.key : '';
    const text = f && region.messageFor ? region.messageFor[f.key] : '';
    // 서버는 대표 문구(첫 업체)를 보낸다. 업체별로 이름만 바꿔 쓴다.
    let msg = region.message || '';
    if (f && f.name && msg) {
      msg = msg.replace(new RegExp(escapeRe(region.label + ' ' + (firms[0] ? firms[0].name : '')), 'g'), region.label + ' ' + f.name);
      if (!msg.includes(f.name)) {
        msg = msg.replace(new RegExp('^' + escapeRe('대표님, 안녕하세요.'), 'm'), '대표님, 안녕하세요.');
      }
    }
    $('#liveMsg').value = msg;
    $('#liveMsgMeta').textContent = f ? `${f.name} · ${f.recent6 ? '최근 6개월 연락' : '기록 없음'}` : '';
    const src = [];
    const w = region.weather;
    if (w) src.push(`날씨 · ${w.source} ${w.fetched_at || ''} 조회`);
    (region.events || []).slice(0, 2).forEach(e => src.push(`${e.source || '뉴스'} · ${e.date || ''}`));
    (region.news || []).slice(0, 1).forEach(e => src.push(`${e.source || '뉴스'} · ${e.date || ''}`));
    $('#liveMsgSrc').innerHTML = src.length ? '<b>출처</b> ' + src.map(esc).join(' · ') : '';
  }

  function escapeRe(s) { return String(s).replace(/[.*+?^${}()|[\]\\]/g, '\\$&'); }

  function renderFirmList() {
    const res = liveState.result;
    if (!res) return;
    const all = res.regions || [];
    const filterRegion = liveState.region;
    const showAll = $('#liveAllFirms').checked;
    const groups = [];
    all.forEach(r => {
      const firms = (r.firms || []).filter(f => filterRegion ? r.label === filterRegion : true)
        .filter(f => showAll ? true : f.recent6);
      if (firms.length) groups.push({ label: r.label, firms });
    });
    const every = [];
    all.forEach(r => (r.firms || []).forEach(f => { if (!filterRegion || r.label === filterRegion) every.push(f); }));
    const recent = every.filter(f => f.recent6).length;
    const sentCount = every.filter(f => liveState.sent[f.key]).length;
    $('#liveCounts').textContent =
      `지역 일치 ${every.length}곳 · 최근 6개월 ${recent}곳 · 이전 기록 또는 기록 없음 ${every.length - recent}곳 · 발송 대기 ${every.length - sentCount}곳 · 완료 ${sentCount}곳`;
    const short = $('#liveCountsShort');
    if (short) short.textContent = `${every.length}곳`;
    const box = $('#liveFirmList');
    box.innerHTML = groups.length ? groups.map(g => `
      <div class="sgroup"><div class="sgroup-head">${esc(g.label)} <em>${g.firms.length}</em></div>
      ${g.firms.map(f => `<div class="srow${liveState.sent[f.key] ? ' done' : ''}" data-key="${esc(f.key)}" data-region="${esc(g.label)}" tabindex="0">
        <input type="checkbox" ${liveState.sent[f.key] ? 'checked' : ''} aria-label="발송 완료">
        <div class="srow-body"><b>${esc(f.name)}</b><span>${esc(f.lastMemo || '기록 없음')}</span></div>
        <span class="srow-day">${esc((f.lastDay || '').replace(/-/g, '.'))}</span>
      </div>`).join('')}</div>`).join('')
      : '<div class="empty small">이 조건에 맞는 업체가 없습니다. [6개월 이전·기록 없는 업체도 보기]를 켜 보세요.</div>';
    $$('#liveFirmList .srow').forEach(row => {
      const key = row.dataset.key;
      const check = row.querySelector('input');
      check.onchange = () => {
        if (check.checked) liveState.sent[key] = true; else delete liveState.sent[key];
        saveSent();
        renderFirmList();
      };
      row.onclick = e => {
        if (e.target === check) return;
        liveState.region = row.dataset.region;
        const sel = $('#liveRegionSelect'); if (sel) sel.value = row.dataset.region;
        const region = regionResult(liveState.region);
        if (region) {
          const fsel = $('#liveFirm');
          if (fsel && [...fsel.options].some(o => o.value === key)) { fsel.value = key; }
          renderMessage(region);
        }
        window.scrollTo({ top: 0, behavior: 'smooth' });
      };
    });
  }

  async function autoLoadLive() {
    if (liveState.autoTried) return;
    liveState.autoTried = true;
    // ① 마지막으로 받아 둔 브리핑이 있으면 바로 보여 준다(빈 화면 방지).
    try {
      const d = await App.api('/api/briefing/live', {
        method: 'POST',
        body: { regions: [...liveState.selected], clients: slimClients(), cache_only: true },
      });
      if (d.result && (d.result.regions || []).length) {
        liveState.result = d.result;
        liveState.fetched = (d.result.fetched_at || '').replace('T', ' ');
        const first = (d.result.regions || [])[0];
        liveState.region = liveState.region || (first ? first.label : '');
        loadSent();
        renderLive();
        const st = $('#liveStatus');
        if (st) st.textContent = `저장된 브리핑 ${liveState.fetched} · 최신은 [실시간으로 가져오기]`;
        return;
      }
    } catch (e) { /* 캐시가 없으면 아래에서 바로 받는다 */ }
    // ② 캐시도 없으면 지역을 골라 한 번 자동으로 가져온다.
    await runLive(false);
  }

  async function ensureLive() {
    if (!liveState.regions.length) await loadLiveRegions();
    await autoLoadLive();
  }

  function bindLive() {
    const run = $('#liveRefresh');
    if (run) run.onclick = () => runLive(true);
    const reload = $('#liveReload');
    if (reload) reload.onclick = () => runLive(false);
    const fetchBtn = $('#liveFetch');
    if (fetchBtn) fetchBtn.onclick = () => runLive(true);
    const memoPick = $('#liveMemoPick');
    if (memoPick) memoPick.onclick = selectMemoRegions;
    const addBtn = $('#liveRegionAdd');
    if (addBtn) addBtn.onclick = addCustomRegion;
    const custom = $('#liveRegionInput');
    if (custom) custom.onkeydown = e => { if (e.key === 'Enter') { e.preventDefault(); addCustomRegion(); } };
    const all = $('#liveAllFirms');
    if (all) all.onchange = renderFirmList;
    const copy = $('#liveMsgCopy');
    if (copy) copy.onclick = () => {
      const t = $('#liveMsg').value.trim();
      if (!t) return App.toast('보낼 문구가 없습니다.', true);
      App.copy(t, '카톡에 붙여넣을 문구를 복사했습니다.');
    };
    const name = $('#liveNameCopy');
    if (name) name.onclick = () => {
      const region = regionResult(liveState.region);
      const f = region && (region.firms || []).find(x => x.key === $('#liveFirm').value);
      if (!f) return App.toast('업체를 먼저 고르세요.', true);
      App.copy(App.kakaoName({ name: f.name }, state.today), '카톡 검색용 이름을 복사했습니다.');
    };
    $$('#secTabs button').forEach(b => b.onclick = () => switchTab(b.dataset.sec));
    switchTab('live', true);
  }
  document.addEventListener('DOMContentLoaded', bindLive);

  App.register('secretary', {
    render() {
      fillFirms(); keyState(); loadRecent();
      if (!(liveState.result && (liveState.result.regions || []).length)) liveState.autoTried = false;
      ensureLive();
    },
    refresh() { fillFirms(); },
    prefillBrief,
    prefillLive(client) { switchTab('live'); if (client) liveState.regionHint = App.regionOf(client); },
  });
})();
