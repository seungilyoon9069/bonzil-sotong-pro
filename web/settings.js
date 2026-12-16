/* ─────────────────────────────────────────────────────────────
   settings.js — 설정 모달 (메모 연결·백업·키·영업 기준)
   ───────────────────────────────────────────────────────────── */
(function () {
  'use strict';
  const App = window.App, $ = App.$, $$ = App.$$;
  const esc = App.util.escapeHtml;
  const state = App.state;

  function open(focusMemo) {
    $('#settingsModal').classList.remove('hidden');
    fill();
    if (focusMemo) setTimeout(() => $('#setMemoPath').focus(), 80);
  }
  function close() { $('#settingsModal').classList.add('hidden'); }

  function fill() {
    const h = state.health || {};
    const s = h.settings || {};
    $('#setMemoPath').value = (state.memo && state.memo.path) || '';
    $('#setGoal').value = state.goal || s.call_goal || 60;
    $('#setCompany').value = s.company || '(주)본질을 더하다';
    $('#setName').value = s.author_name || '';
    $('#setTitle').value = s.author_title || '';
    $('#setPhone').value = s.author_phone || '';
    $('#setModel').value = s.model_gemini || '';
    $('#setStudioDir').value = (h.settings && h.settings.studio_dir) || '';
    $('#setVer').textContent = versionText(h);
    $('#setVer').title = ((h.update && h.update.message) || '') +
      ((h.update && h.update.detail) ? '\n' + h.update.detail : '');
    renderMemoState();
    renderKeyState();
    renderStudio(h.studio);
    loadBackups();
  }

  // 버전 + 마지막 자동 업데이트 결과 (실행할 때마다 GitHub 를 확인한다)
  function versionText(h) {
    let text = '소통달력 PRO v' + (h.version || '');
    const u = h.update || {};
    if (u.checked_at) {
      const d = new Date(u.checked_at);
      const hh = String(d.getHours()).padStart(2, '0');
      const mm = String(d.getMinutes()).padStart(2, '0');
      const label = u.state === 'updated' ? '업데이트됨'
        : u.state === 'offline' ? '오프라인'
        : u.state === 'error' ? '확인 실패'
        : u.state === 'running' ? '실행 중' : '최신';
      text += ` · 자동 업데이트 ${label} ${hh}:${mm}`;
    }
    return text;
  }

  function renderMemoState() {
    const m = state.memo || {};
    const el = $('#setMemoState');
    if (m.connected) {
      el.className = 'memo-state ok';
      el.textContent = `연결됨 · ${m.name} · ${(m.size / 1024).toFixed(1)}KB · ${m.encoding} · ${new Date((m.mtime || 0) * 1000).toLocaleString('ko-KR')}`;
    } else if (m.lost) {
      el.className = 'memo-state bad';
      el.textContent = m.error || '파일을 찾지 못했습니다.';
    } else {
      el.className = 'memo-state';
      el.textContent = '연결된 메모가 없습니다. 원본 .txt 파일을 고르세요.';
    }
  }

  function renderKeyState() {
    const k = (state.health && state.health.key) || {};
    const el = $('#setKeyState');
    if (k.has_key) { el.className = 'memo-state ok'; el.textContent = `Gemini 연결됨 · ${k.source} · ${k.model}`; }
    else { el.className = 'memo-state'; el.textContent = 'Gemini 키가 없습니다. 기본 엔진과 복붙 모드는 키 없이 동작합니다.'; }
    const s = (state.health && state.health.settings) || {};
    const nAd = $('#setNaverAdState');
    if (nAd) {
      nAd.className = s.has_naver_ad ? 'memo-state ok' : 'memo-state';
      nAd.textContent = s.has_naver_ad ? '연결됨 · 순위 추적 시 월간 검색량 자동 조회' : '미연결 · searchad.naver.com 에서 무료 발급 후 입력';
    }
    const adl = $('#setAdlogState');
    if (adl) {
      adl.className = s.has_adlog ? 'memo-state ok' : 'memo-state';
      adl.textContent = s.has_adlog ? `연결됨 (${s.adlog_user_id || 'bonzilplus1'}) · 애드로그 공식 API로 순위 추적` : '미연결 · adlog.kr 마이페이지 > API 연동에서 키 발급 후 입력';
    }
    if ($('#setAdlogId') && !$('#setAdlogId').value) {
      $('#setAdlogId').value = s.adlog_user_id || 'bonzilplus1';
    }
  }

  function renderStudio(st) {
    const box = $('#setStudio');
    if (!st) { box.innerHTML = '<p class="fine">연결 정보를 읽지 못했습니다.</p>'; return; }
    const lines = [];
    lines.push(`<p class="fine">폴더 · ${esc(st.root || '찾지 못함')} ${st.exists ? '' : '(없음)'}</p>`);
    Object.entries(st.exes || {}).forEach(([name, e]) => {
      lines.push(`<p class="fine">${e.found ? '✓' : '·'} ${esc(e.label)} <span style="color:#a6b2c1">${e.found ? esc(e.when) + ' · ' + Math.round(e.size / 1024) + 'KB' : '없음'}</span></p>`);
    });
    box.innerHTML = lines.join('');
  }

  async function loadBackups() {
    try {
      const d = await App.api('/api/memo/backups');
      const list = d.backups || [];
      $('#backupList').innerHTML = list.length ? list.map(b => `<div class="bk"><b>${esc(b.when)}</b><span>${(b.size / 1024).toFixed(1)}KB</span><button type="button" data-bk="${esc(b.name)}">되돌리기</button></div>`).join('')
        : '<p class="fine">백업이 없습니다. 기록을 저장하면 자동으로 만들어집니다.</p>';
      $$('#backupList [data-bk]').forEach(btn => btn.onclick = () => restore(btn.dataset.bk));
    } catch (e) { $('#backupList').innerHTML = '<p class="fine">백업 목록을 읽지 못했습니다.</p>'; }
  }

  async function restore(name) {
    if (!confirm(`백업 ${name} 으로 되돌릴까요?\n지금 파일은 'before-restore' 백업으로 한 번 더 보관합니다.`)) return;
    try {
      const d = await App.api('/api/memo/restore', { method: 'POST', body: { name } });
      App.applyMemo(d.memo);
      App.toast('백업으로 되돌렸습니다. (직전 상태는 ' + d.safety_backup + ')');
      renderMemoState();
      loadBackups();
    } catch (e) { App.toast(e.message, true); }
  }

  /* ── 이벤트 ─────────────────────────────────────────────── */
  $$('#settingsModal [data-close]').forEach(b => b.onclick = close);
  $('#settingsModal').addEventListener('click', e => { if (e.target.id === 'settingsModal') close(); });

  $('#setMemoPick').onclick = async () => {
    try {
      const d = await App.api('/api/memo/pick', { method: 'POST', body: {} });
      App.applyMemo(d.memo);
      $('#setMemoPath').value = d.memo.path;
      renderMemoState();
      await refreshHealth();
      App.toast(d.memo.name + ' 을 연결했습니다. ' + (App.state.data ? App.state.data.blocks : 0) + '개 업체');
    } catch (e) { App.toast(e.message, true); }
  };
  $('#setMemoConnect').onclick = async () => {
    const path = $('#setMemoPath').value.trim();
    if (!path) return App.toast('메모 파일 경로를 넣어 주세요.', true);
    try {
      const d = await App.api('/api/memo/connect', { method: 'POST', body: { path } });
      App.applyMemo(d.memo);
      renderMemoState();
      await refreshHealth();
      App.toast('메모를 연결했습니다. ' + (App.state.data ? App.state.data.blocks : 0) + '개 업체');
    } catch (e) { App.toast(e.message, true); }
  };
  $('#setMemoReload').onclick = async () => { await App.reloadMemo(); renderMemoState(); };
  $('#setMemoDisconnect').onclick = async () => {
    if (!confirm('메모 연결을 해제할까요? 파일은 지워지지 않습니다.')) return;
    try {
      await App.api('/api/memo/disconnect', { method: 'POST', body: {} });
      state.memo = { connected: false };
      state.data = null; state.clients = {};
      App.renderChrome();
      renderMemoState();
      Object.values(state.pages).forEach(p => { if (p.refresh) p.refresh(); });
      App.toast('메모 연결을 해제했습니다.');
    } catch (e) { App.toast(e.message, true); }
  };

  $('#setKeySave').onclick = async () => {
    const key = $('#setKey').value.trim();
    if (!key) return App.toast('Gemini 키를 넣어 주세요.', true);
    try {
      const d = await App.api('/api/settings', { method: 'POST', body: { GEMINI_API_KEY: key } });
      state.health = Object.assign({}, state.health, { settings: d.settings, key: d.key });
      $('#setKey').value = '';
      renderKeyState();
      App.toast('Gemini 키를 저장했습니다.');
    } catch (e) { App.toast(e.message, true); }
  };

  if ($('#setNaverAdSave')) $('#setNaverAdSave').onclick = async () => {
    const cid = ($('#setNaverAdCid').value || '').trim();
    const key = ($('#setNaverAdKey').value || '').trim();
    const sec = ($('#setNaverAdSec').value || '').trim();
    const body = {};
    if (cid) body.NAVER_AD_CUSTOMER_ID = cid;
    if (key) body.NAVER_AD_API_KEY = key;
    if (sec) body.NAVER_AD_SECRET_KEY = sec;
    if (!Object.keys(body).length) return App.toast('입력된 키가 없습니다.', true);
    try {
      const d = await App.api('/api/settings', { method: 'POST', body });
      state.health = Object.assign({}, state.health, { settings: d.settings });
      renderKeyState();
      App.toast('네이버 검색광고 API 키를 저장했습니다.');
    } catch (e) { App.toast(e.message, true); }
  };

  if ($('#setAdlogSave')) $('#setAdlogSave').onclick = async () => {
    const uid = ($('#setAdlogId').value || '').trim();
    const key = ($('#setAdlogKey').value || '').trim();
    const body = {};
    if (uid) body.ADLOG_USER_ID = uid;
    if (key) body.ADLOG_API_KEY = key;
    if (!Object.keys(body).length) return App.toast('입력된 애드로그 정보가 없습니다.', true);
    try {
      const d = await App.api('/api/settings', { method: 'POST', body });
      state.health = Object.assign({}, state.health, { settings: d.settings });
      $('#setAdlogKey').value = '';
      renderKeyState();
      App.toast('애드로그 OpenAPI 설정을 저장했습니다.');
    } catch (e) { App.toast(e.message, true); }
  };
  $('#setKeyImport').onclick = async () => {
    try {
      const d = await App.api('/api/studio/key/import', { method: 'POST', body: {} });
      if (d.found) {
        await refreshHealth();
        renderKeyState();
        App.toast('기존 소통달력에 저장된 Gemini 키를 찾았습니다. 그대로 사용합니다.');
      } else {
        App.toast('기존 소통달력 키(%LOCALAPPDATA%\\BonjilDailyContactsTeam\\studio-gemini-key.dpapi)를 찾지 못했습니다.', true);
      }
    } catch (e) { App.toast(e.message, true); }
  };

  $('#setSave').onclick = async () => {
    const payload = {
      CALL_GOAL: $('#setGoal').value || '60',
      COMPANY: $('#setCompany').value.trim(),
      AUTHOR_NAME: $('#setName').value.trim(),
      AUTHOR_TITLE: $('#setTitle').value.trim(),
      AUTHOR_PHONE: $('#setPhone').value.trim(),
      MODEL_GEMINI: $('#setModel').value.trim(),
    };
    if ($('#setStudioDir').value.trim()) payload.STUDIO_DIR = $('#setStudioDir').value.trim();
    if ($('#setKey').value.trim()) payload.GEMINI_API_KEY = $('#setKey').value.trim();
    if ($('#setNaverAdCid') && $('#setNaverAdCid').value.trim()) payload.NAVER_AD_CUSTOMER_ID = $('#setNaverAdCid').value.trim();
    if ($('#setNaverAdKey') && $('#setNaverAdKey').value.trim()) payload.NAVER_AD_API_KEY = $('#setNaverAdKey').value.trim();
    if ($('#setNaverAdSec') && $('#setNaverAdSec').value.trim()) payload.NAVER_AD_SECRET_KEY = $('#setNaverAdSec').value.trim();
    try {
      const d = await App.api('/api/settings', { method: 'POST', body: payload });
      state.health = Object.assign({}, state.health, { settings: d.settings, key: d.key, studio: d.studio });
      state.goal = Number(d.settings.call_goal || 60);
      $('#setMsg').textContent = '저장했습니다.';
      renderKeyState();
      renderStudio(d.studio);
      Object.values(state.pages).forEach(p => { if (p.refresh) p.refresh(); });
      App.toast('설정을 저장했습니다.');
    } catch (e) { App.toast(e.message, true); }
  };

  async function refreshHealth() {
    try {
      const h = await App.api('/api/health');
      state.health = h;
      state.goal = h.goal || state.goal;
      renderKeyState();
      renderStudio(h.studio);
    } catch (e) { }
  }

  function applyHealth(h) {
    state.health = h;
    if (h && h.settings) {
      $('#setCompany').value = h.settings.company || '';
      $('#setName').value = h.settings.author_name || '';
      $('#setTitle').value = h.settings.author_title || '';
      $('#setPhone').value = h.settings.author_phone || '';
      $('#setModel').value = h.settings.model_gemini || '';
    }
    if (h && h.studio) renderStudio(h.studio);
  }

  App.register('settings', { open, close, applyHealth });
})();
