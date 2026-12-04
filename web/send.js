/* ─────────────────────────────────────────────────────────────
   send.js — 카톡 발송 센터 (보고서 · 숙박업 자료 25칸)
   ───────────────────────────────────────────────────────────── */
(function () {
  'use strict';
  const App = window.App, $ = App.$, $$ = App.$$;
  const esc = App.util.escapeHtml;
  const state = App.state;
  const sd = { materials: null, timer: null, running: false };

  function render() { loadState(); }

  async function loadState() {
    try {
      const d = await App.api('/api/send/state');
      renderStudio(d.studio);
      sd.materials = d.materials;
      renderMaterials(d.materials);
      renderHistory(d.history || []);
      if (d.job) renderJob(d.job);
      if (d.job && d.job.state === 'running') startPoll();
    } catch (e) { App.toast(e.message, true); }
  }

  function renderStudio(st) {
    const row = $('#studioRow');
    const items = [
      ['KakaoBatchSender.exe', '카톡 자동 발송기'],
      ['LodgingSend.exe', '사진 폴더 · 클립보드'],
      ['StudioGeminiKey.exe', 'Gemini 키 보관소'],
    ];
    row.innerHTML = items.map(([exe, label]) => {
      const e = (st.exes || {})[exe] || {};
      return `<div class="studio ${e.found ? 'ok' : 'bad'}">
        <b><i class="st"></i>${esc(label)}</b>
        <span title="${esc(e.path || '')}">${e.found ? esc(e.path.split('\\').slice(-2).join('\\')) + ' · ' + (e.size / 1024).toFixed(0) + 'KB' : '찾지 못했습니다'}</span>
      </div>`;
    }).join('');
    if (!st.windows) row.innerHTML += `<div class="studio bad"><b><i class="st"></i>Windows 전용</b><span>카톡 자동 발송은 대표님 PC(윈도우)에서 동작합니다.</span></div>`;
    else if (!st.exists) row.innerHTML += `<div class="studio bad"><b><i class="st"></i>기존 폴더 없음</b><span>%LOCALAPPDATA%\\BonjilDailyContactsTeam 을 찾지 못했습니다.</span></div>`;
  }

  /* ── 보고서 발송 ─────────────────────────────────────────── */
  $('#rpPick').onclick = async () => {
    try {
      const d = await App.api('/api/send/pick-folder', { method: 'POST', body: { title: '보고문안.txt 와 사진이 있는 폴더' } });
      $('#rpFolder').value = d.path;
      inspect();
    } catch (e) { App.toast(e.message, true); }
  };
  $('#rpInspect').onclick = () => inspect();
  async function inspect() {
    const folder = $('#rpFolder').value.trim();
    if (!folder) return App.toast('보낼 폴더를 먼저 고르세요.', true);
    $('#rpPreview').textContent = '폴더를 확인하는 중…';
    try {
      const d = await App.api('/api/send/report/inspect', { method: 'POST', body: { folder } });
      const r = d.result || {};
      const lines = [];
      if (r.state) lines.push('상태 · ' + r.state);
      if (r.text) lines.push('문안 · ' + String(r.text).slice(0, 300));
      if (r.texts != null) lines.push('문안 파일 · ' + r.texts);
      if (r.images != null) lines.push('사진 · ' + r.images + '장');
      if (r.message) lines.push('안내 · ' + r.message);
      if ((d.files || []).length) lines.push('파일 · ' + d.files.slice(0, 12).join(', '));
      $('#rpPreview').textContent = lines.join('\n') || '확인 결과가 비어 있습니다.';
    } catch (e) { $('#rpPreview').textContent = e.message; App.toast(e.message, true); }
  }
  $('#rpStart').onclick = async () => {
    const folder = $('#rpFolder').value.trim();
    if (!folder) return App.toast('보낼 폴더를 먼저 고르세요.', true);
    if (!confirm('카카오톡 발송을 시작할까요?\n2초 안에 보낼 채팅방을 클릭해야 합니다.')) return;
    try {
      const d = await App.api('/api/send/report/start', { method: 'POST', body: { folder, room: $('#rpRoom').value.trim() } });
      renderJob(d.job); startPoll();
      App.toast('발송을 시작했습니다.');
    } catch (e) { App.toast(e.message, true); }
  };
  $('#rpStop').onclick = stop;

  async function stop() {
    try {
      const d = await App.api('/api/send/stop', { method: 'POST', body: {} });
      renderJob(d.job);
      App.toast('중단을 요청했습니다.');
    } catch (e) { App.toast(e.message, true); }
  }
  $('#matStop').onclick = stop;

  /* ── 숙박업 자료 ─────────────────────────────────────────── */
  function renderMaterials(m) {
    if (!m) return;
    $('#matRoot').textContent = m.root || '연결 안 됨';
    const grid = $('#matGrid');
    const texts = m.texts || {};
    const groups = m.groups || {};
    grid.innerHTML = (m.slots || []).map(s => {
      const n = s.number;
      if (s.type === 'photo') {
        const count = groups[String(n)] || 0;
        const samples = (m.samples && m.samples[String(n)]) || [];
        const thumbs = samples.slice(0, 12).map((_, i) =>
          `<img src="/api/send/materials/photo?number=${n}&i=${i}&t=${Date.now()}" alt="" loading="lazy">`).join('');
        return `<div class="slot photo${count ? '' : ' off'}" data-slot="${n}">
          <div class="sn">${labelInput(n, s.label, 'photo')}</div>
          <div class="ph-thumbs">${thumbs || '<span class="noph">사진 없음</span>'}</div>
          <div class="ph"><b>${count}장</b>${count > 12 ? `<em class="more">전체 ${count}장 중 12장 미리보기</em>` : ''}</div>
          <div class="mini">
            <button type="button" data-copy-img="${n}">복사</button>
            <button type="button" data-reveal="${n}">폴더</button>
            <button type="button" data-pick-slot="${n}">폴더 지정</button>
            <button type="button" data-add-slot="${n}">사진 추가</button>
          </div>
          <div class="drop-hint">사진을 끌어다 놓아도 됩니다</div>
          <input type="file" accept="image/*" multiple hidden data-file-slot="${n}">
        </div>`;
      }
      return `<div class="slot">
        <div class="sn">${labelInput(n, s.label, 'text')}</div>
        <textarea data-text="${n}" rows="4" placeholder="${n}번 문구">${esc(texts[String(n)] || '')}</textarea>
        <div class="mini"><button type="button" data-copy-text="${n}">복사</button></div>
      </div>`;
    }).join('');
    $$('#matGrid [data-label]').forEach(inp => { inp.onchange = () => saveLabels(); });
    $$('#matGrid [data-copy-text]').forEach(b => b.onclick = async () => {
      const n = b.dataset.copyText;
      try {
        await App.api('/api/send/copy-text', { method: 'POST', body: { number: n, text: $('#matGrid textarea[data-text="' + n + '"]').value } });
        App.toast(n + '번 문구를 클립보드에 복사했습니다.');
      } catch (e) { App.toast(e.message, true); }
    });
    $$('#matGrid [data-copy-img]').forEach(b => b.onclick = async () => {
      try {
        const d = await App.api('/api/send/copy-images', { method: 'POST', body: { number: b.dataset.copyImg, root: m.root } });
        App.toast(d.count + '장을 클립보드에 복사했습니다.');
      } catch (e) { App.toast(e.message, true); }
    });
    $$('#matGrid [data-reveal]').forEach(b => b.onclick = async () => {
      try {
        const d = await App.api('/api/send/reveal', { method: 'POST', body: { number: b.dataset.reveal, root: m.root } });
        if (d.count) App.toast(d.count + '장 · ' + d.folder);
      } catch (e) { App.toast(e.message, true); }
    });
    $$('#matGrid [data-pick-slot]').forEach(b => b.onclick = async () => {
      const n = b.dataset.pickSlot;
      try {
        const d = await App.api('/api/send/pick-folder', { method: 'POST', body: { title: n + '번째에 넣을 사진 폴더' } });
        const r = await App.api('/api/send/materials/slot-folder', { method: 'POST', body: { number: n, path: d.path } });
        await refreshMaterials();
        App.toast(`${r.number}번째에 ${r.count}장을 연결했습니다.`);
      } catch (e) { App.toast(e.message, true); }
    });
    $$('#matGrid [data-add-slot]').forEach(b => b.onclick = () => {
      const inp = $(`#matGrid input[data-file-slot="${b.dataset.addSlot}"]`);
      if (inp) inp.click();
    });
    $$('#matGrid input[data-file-slot]').forEach(inp => {
      inp.onchange = () => uploadSlot(inp.dataset.fileSlot, inp.files);
    });
    $$('#matGrid [data-slot]').forEach(card => {
      card.addEventListener('dragover', e => { e.preventDefault(); card.classList.add('drop'); });
      card.addEventListener('dragleave', () => card.classList.remove('drop'));
      card.addEventListener('drop', e => {
        e.preventDefault();
        card.classList.remove('drop');
        const files = [...(e.dataTransfer && e.dataTransfer.files || [])];
        if (files.length) uploadSlot(card.dataset.slot, files);
      });
    });
    const sel = $('#matStartAt');
    const total = (m.slots || []).length;
    if (sel.options.length !== total) {
      sel.innerHTML = Array.from({ length: total }, (_, i) => `<option value="${i + 1}">${i + 1}번</option>`).join('');
    }
  }

  function labelInput(n, label, kind) {
    const tag = kind === 'photo' ? `${n}번째` : `${n}번`;
    return `<span>${tag}</span><input class="slot-label" data-label="${n}" value="${esc(label || '')}" maxlength="40" spellcheck="false" aria-label="${n}번 칸 제목">`;
  }

  async function saveLabels() {
    const labels = {};
    $$('#matGrid [data-label]').forEach(inp => { labels[inp.dataset.label] = inp.value; });
    try {
      const d = await App.api('/api/send/materials/labels', { method: 'POST', body: { labels } });
      if (sd.materials) sd.materials.labels = d.labels;
      App.toast('칸 제목을 저장했습니다.');
    } catch (e) { App.toast(e.message, true); }
  }

  async function refreshMaterials() {
    try {
      const d = await App.api('/api/send/state');
      sd.materials = d.materials;
      renderMaterials(d.materials);
    } catch (e) { App.toast(e.message, true); }
  }

  function readFile(file) {
    return new Promise((resolve, reject) => {
      const fr = new FileReader();
      fr.onload = () => resolve(String(fr.result).split(',', 2)[1] || '');
      fr.onerror = reject;
      fr.readAsDataURL(file);
    });
  }

  async function uploadSlot(number, fileList) {
    const files = [...(fileList || [])].filter(f => f && f.type.startsWith('image/'));
    if (!files.length) return App.toast('사진 파일이 아닙니다.', true);
    // 장수 제한 없이 저장한다. 큰 사진이 많아도 요청이 너무 커지지 않게 묶음으로 나눠 보낸다.
    const MAX_BATCH_BYTES = 12 * 1024 * 1024;
    let saved = 0;
    let batch = [];
    let bytes = 0;
    App.toast(`${files.length}장을 ${number}번째에 저장하는 중…`);
    const flush = async () => {
      if (!batch.length) return;
      const pack = [];
      for (const f of batch) pack.push({ name: f.name, data: await readFile(f) });
      const d = await App.api('/api/send/materials/upload', { method: 'POST', body: { number, files: pack } });
      saved += Number(d.saved || 0);
      batch = []; bytes = 0;
    };
    try {
      for (const f of files) {
        if (bytes && bytes + f.size > MAX_BATCH_BYTES) await flush();
        batch.push(f); bytes += f.size;
      }
      await flush();
      await refreshMaterials();
      App.toast(`${number}번째에 ${saved}장을 저장했습니다. (${files.length}장 중)`);
    } catch (e) { App.toast(e.message, true); }
  }

  $('#matPick').onclick = async () => {
    try {
      const d = await App.api('/api/send/pick-folder', { method: 'POST', body: { title: '번호별 폴더(2번째·4번째…)가 있는 상위 폴더' } });
      const r = await App.api('/api/send/materials/root', { method: 'POST', body: { root: d.path } });
      sd.materials.root = r.root;
      sd.materials.groups = r.groups;
      sd.materials.samples = r.samples;
      renderMaterials(sd.materials);
      const found = Object.keys(r.groups || {}).length;
      App.toast(found ? `사진 폴더를 연결했습니다. ${found}개 묶음` : '이 폴더에는 2번째·4번째… 폴더가 없습니다. [폴더 지정]으로 칸마다 골라 주세요.', !found);
    } catch (e) { App.toast(e.message, true); }
  };
  $('#matReveal').onclick = () => {
    if (!sd.materials || !sd.materials.root) return App.toast('사진 폴더가 연결되지 않았습니다.', true);
    App.api('/api/send/reveal', { method: 'POST', body: { path: sd.materials.root } }).catch(e => App.toast(e.message, true));
  };
  $('#matSave').onclick = saveTexts;
  async function saveTexts() {
    const texts = {};
    $$('#matGrid textarea[data-text]').forEach(t => { texts[t.dataset.text] = t.value; });
    try {
      const d = await App.api('/api/send/materials/save', { method: 'POST', body: { texts } });
      if (sd.materials) sd.materials.texts = d.texts;
      $('#matMsg').textContent = '문구를 저장했습니다.';
      App.toast('25칸 문구를 저장했습니다.');
    } catch (e) { App.toast(e.message, true); }
  }
  $('#matStart').onclick = async () => {
    const texts = {};
    $$('#matGrid textarea[data-text]').forEach(t => { texts[t.dataset.text] = t.value; });
    if (!sd.materials || !sd.materials.root) return App.toast('사진 폴더를 먼저 연결하세요.', true);
    if (!confirm('숙박업 자료를 순서대로 보낼까요?\n발송 중에는 카톡 창을 건드리지 마세요.')) return;
    try {
      const d = await App.api('/api/send/materials/start', {
        method: 'POST',
        body: { root: sd.materials.root, texts, room: $('#matRoom').value.trim(), start: Number($('#matStartAt').value || 1) },
      });
      renderJob(d.job); startPoll();
      App.toast('자료 발송을 시작했습니다.');
    } catch (e) { App.toast(e.message, true); }
  };

  /* ── 진행 ───────────────────────────────────────────────── */
  function renderJob(job) {
    if (!job) return;
    const running = job.state === 'running';
    const kindLabel = { report: '보고서 발송', materials: '숙박업 자료', inspect: '미리보기' }[job.kind] || (job.kind || '대기');
    $('#jobKind').textContent = job.started ? kindLabel : '대기';
    const dot = $('#jobDot');
    dot.className = 'job-dot' + (running ? ' run' : job.state === 'done' ? ' done' : job.state === 'error' ? ' err' : '');
    $('#jobState').textContent = { running: '발송 중', done: '완료', error: '오류', stopped: '중단', idle: '대기 중' }[job.state] || job.state || '대기 중';
    $('#jobPhase').textContent = job.phase || '';
    $('#jobMessage').textContent = job.message || (running ? '진행 중입니다.' : '발송을 시작하면 진행 상황이 여기에 표시됩니다.');
    $('#jobText').textContent = job.sentText || 0;
    $('#jobImages').textContent = job.sentImages || 0;
    $('#jobItem').textContent = job.item != null ? job.item : '-';
    const log = $('#jobLog');
    const atBottom = log.scrollTop + log.clientHeight >= log.scrollHeight - 20;
    log.textContent = (job.log || []).join('\n');
    if (atBottom) log.scrollTop = log.scrollHeight;
    $('#rpStop').disabled = !running;
    $('#matStop').disabled = !running;
    sd.running = running;
  }

  function startPoll() {
    clearInterval(sd.timer);
    sd.timer = setInterval(async () => {
      try {
        const d = await App.api('/api/send/progress');
        renderJob(d.job);
        if (d.job.state !== 'running') {
          clearInterval(sd.timer);
          loadState();
          if (d.job.state === 'done') App.toast('발송이 끝났습니다. 마지막 항목을 카톡에서 확인하세요.');
          if (d.job.state === 'error') App.toast(d.job.message || '발송 중 오류가 났습니다.', true);
        }
      } catch (e) { clearInterval(sd.timer); }
    }, 1500);
  }

  function renderHistory(list) {
    $('#histCount').textContent = list.length ? `${list.length}건` : '';
    $('#sendHistory').innerHTML = list.length ? list.map(h => `<div class="hrow">
      <b>${esc(h.when)}</b><span>${esc(h.kind)} · ${esc(h.message || h.state || '')}</span><span>문구 ${h.sentText} · 사진 ${h.sentImages}</span>
    </div>`).join('') : '<div class="empty small">발송 이력이 없습니다.</div>';
  }

  function setFolder(folder) {
    $('#rpFolder').value = folder || '';
    inspect();
    $('#page-send').scrollIntoView({ behavior: 'smooth', block: 'start' });
  }

  App.register('send', { render, refresh: loadState, setFolder });
})();
