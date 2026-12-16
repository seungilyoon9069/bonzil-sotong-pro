(function () {
  'use strict';
  const API_BASE = 'http://127.0.0.1:3458';
  let latestRecord = null;
  let activeTab = null;

  const $ = (s) => document.querySelector(s);
  const log = (msg) => { $('#logBox').textContent = msg; };

  function detectSectionFromUrl(url) {
    if (!url) return '';
    if (url.includes('menu=basic')) return 'basic';
    if (url.includes('menu=additional')) return 'additional';
    if (url.includes('menu=room')) return 'room';
    if (url.includes('menu=holiday')) return 'holiday';
    if (url.includes('menu=ai')) return 'ai';
    if (url.includes('settings/user')) return 'booking_request';
    if (url.includes('new.smartplace.naver.com')) return 'basic';
    return '';
  }

  async function loadLatest() {
    const badge = $('#statusBadge');
    try {
      const res = await fetch(API_BASE + '/api/setup/latest', { cache: 'no-store' });
      const data = await res.json();
      if (!data.ok || !data.record) {
        badge.textContent = '세팅안 없음';
        badge.classList.add('err');
        $('#placeName').textContent = '생성된 세팅안이 없습니다';
        $('#placeMeta').textContent = '소통달력 PRO > 플레이스 세팅에서 먼저 생성해 주세요.';
        return;
      }
      latestRecord = data.record;
      badge.textContent = '연결됨';
      badge.classList.remove('err');
      $('#placeName').textContent = `${latestRecord.place_name || '업체'} (${latestRecord.place_id || '-'})`;
      $('#placeMeta').textContent = `최근 생성: ${latestRecord.updated_at || '-'}`;

      const plan = latestRecord.plan || {};
      document.querySelectorAll('[data-sec]').forEach((btn) => {
        const sec = btn.dataset.sec;
        const enabled = !plan[sec] || plan[sec].enabled !== false;
        btn.disabled = !enabled;
      });
    } catch (e) {
      badge.textContent = 'PRO 꺼짐';
      badge.classList.add('err');
      $('#placeMeta').textContent = '소통달력 PRO가 실행 중인지 확인하세요.';
    }
  }

  async function initTab() {
    const tabs = await chrome.tabs.query({ active: true, currentWindow: true });
    activeTab = tabs[0] || null;
    const sec = detectSectionFromUrl(activeTab && activeTab.url);
    document.querySelectorAll('[data-sec]').forEach((b) => {
      b.classList.toggle('active-tab', b.dataset.sec === sec);
      if (b.dataset.sec === sec) b.classList.add('primary');
      else b.classList.remove('primary');
    });
  }

  async function runSection(sec) {
    if (!latestRecord || !latestRecord.plan) {
      log('먼저 소통달력 PRO에서 세팅안을 생성해 주세요.');
      return;
    }
    if (!activeTab || !activeTab.id) {
      log('활성 브라우저 탭을 찾지 못했습니다.');
      return;
    }
    if (!/smartplace\.naver\.com|booking\.naver\.com/.test(activeTab.url || '')) {
      log('네이버 스마트플레이스(또는 예약 파트너) 탭을 연 상태에서 실행해 주세요.');
      return;
    }
    log(`[${sec}] 자동 입력 중…`);
    try {
      await chrome.scripting.executeScript({
        target: { tabId: activeTab.id },
        files: ['content.js'],
      });
      const results = await chrome.scripting.executeScript({
        target: { tabId: activeTab.id },
        func: (section, plan) => window.__BONZIL_APPLY_SETUP(section, plan),
        args: [sec, latestRecord.plan],
      });
      const res = (results && results[0] && results[0].result) || {};
      log(res.summary || '입력 완료! 화면 확인 후 [저장하기]를 눌러 주세요.');
    } catch (e) {
      log('입력 오류: ' + (e && e.message ? e.message : e));
    }
  }

  document.querySelectorAll('[data-sec]').forEach((btn) => {
    btn.addEventListener('click', () => runSection(btn.dataset.sec));
  });
  $('#btnRefresh').addEventListener('click', () => { loadLatest(); initTab(); });
  $('#btnOpenPro').addEventListener('click', () => {
    chrome.tabs.create({ url: API_BASE + '/#setup' });
  });

  loadLatest();
  initTab();
})();
