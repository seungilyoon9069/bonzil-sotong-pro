/* ══════════════════════════════════════════════════════════════
   scratchpad.js — 자유 낙서장 → 업체별 결정업체·재통·상태·메모 자동 정리
   ══════════════════════════════════════════════════════════════ */
(function () {
  'use strict';

  const KEY = 'bonzil_scratchpad_v1';
  const $ = s => document.querySelector(s);
  const esc = s => String(s || '').replace(/[&<>"']/g, m => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[m]));

  let parsedItems = [];

  function allClients() {
    return Object.values((App.state && App.state.clients) || {})
      .sort((a, b) => String(a.name || '').localeCompare(String(b.name || ''), 'ko'));
  }

  function findClientByName(name) {
    const q = String(name || '').replace(/\s+/g, '').toLowerCase();
    if (!q) return null;
    const list = allClients();
    return list.find(c => String(c.name || '').replace(/\s+/g, '').toLowerCase() === q)
      || list.find(c => String(c.name || '').replace(/\s+/g, '').toLowerCase().includes(q))
      || null;
  }

  function open() {
    const modal = $('#scratchpadModal');
    if (!modal) return;
    const ta = $('#spText');
    if (ta && !ta.value) {
      try { ta.value = localStorage.getItem(KEY) || ''; } catch (e) { }
    }
    const dl = $('#spClientList');
    if (dl) {
      dl.innerHTML = allClients().map(c => `<option value="${esc(c.name)}"></option>`).join('');
    }
    modal.classList.remove('hidden');
    if (ta) ta.focus();
  }

  function close() {
    const modal = $('#scratchpadModal');
    if (modal) modal.classList.add('hidden');
  }

  function renderPreview() {
    const box = $('#spPreview');
    const applyBtn = $('#spApply');
    if (!box) return;
    if (!parsedItems.length) {
      box.innerHTML = '<div class="empty small">정리할 항목이 없습니다. 한 줄에 한 업체씩 적어 보세요.</div>';
      if (applyBtn) applyBtn.disabled = true;
      return;
    }
    box.innerHTML = parsedItems.map((it, idx) => {
      const c = it.client || findClientByName(it.clientName);
      if (c && !it.client) { it.client = c; it.matched = true; }
      const alreadyDec = it.status === '결정업체 등록' && c && c.decision === true;
      const checked = it.matched && !alreadyDec && (it.status || it.memo);
      const badgeCls = it.status === '결정업체 등록' ? 'dec'
        : (it.status && it.status.includes('재통')) ? 'cb'
        : it.status ? 'st' : 'memo';
      const badgeText = alreadyDec ? '이미 ★ 결정업체' : (it.status || '메모만 추가');
      return `<div class="sp-row${it.matched ? '' : ' unmatched'}" data-idx="${idx}">
        <label class="sp-chk"><input type="checkbox" class="sp-check" ${checked ? 'checked' : ''} ${alreadyDec ? 'disabled' : ''}></label>
        <div class="sp-main">
          <div class="sp-top">
            <input class="sp-cname" list="spClientList" value="${esc(c ? c.name : it.clientName)}" placeholder="업체명 선택">
            <span class="sp-badge ${badgeCls}">${esc(badgeText)}</span>
            ${it.matched ? '' : '<span class="sp-warn">미등록·확인 필요</span>'}
          </div>
          <input class="sp-memo" value="${esc(it.memo || '')}" placeholder="추가 메모 (비워 두면 상태만 기록)">
        </div>
      </div>`;
    }).join('');
    if (applyBtn) applyBtn.disabled = false;
  }

  async function parse() {
    const ta = $('#spText');
    const text = (ta ? ta.value : '').trim();
    if (!text) return App.toast('낙서장에 내용을 먼저 적어 주세요.', true);
    const btn = $('#spParse');
    const msg = $('#spMsg');
    if (btn) btn.disabled = true;
    if (msg) msg.textContent = '정리하는 중…';
    try {
      const clients = allClients().map(c => ({
        id: c.id || '', name: c.name || '', manager: c.manager || '', place: c.place || ''
      }));
      const d = await App.api('/api/scratchpad/parse', {
        method: 'POST',
        body: { text, clients, today: (App.state && App.state.today) || '' },
      });
      parsedItems = d.items || [];
      renderPreview();
      if (msg) msg.textContent = `${parsedItems.length}건 정리됨 (${d.mode === 'ai' ? 'AI 정리' : '빠른 규칙 정리'})`;
    } catch (e) {
      if (msg) msg.textContent = '';
      App.toast(e.message || '정리하지 못했습니다.', true);
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  async function apply() {
    if (!App.state || !App.state.memo || !App.state.memo.connected) {
      return App.toast('먼저 오른쪽 위에서 원본 메모를 연결해 주세요.', true);
    }
    const rows = Array.from(document.querySelectorAll('#spPreview .sp-row'));
    const targets = [];
    rows.forEach(row => {
      const idx = Number(row.dataset.idx);
      const chk = row.querySelector('.sp-check');
      if (!chk || !chk.checked) return;
      const it = parsedItems[idx];
      if (!it) return;
      const cname = (row.querySelector('.sp-cname').value || '').trim();
      const memo = (row.querySelector('.sp-memo').value || '').trim();
      const client = (it.client && it.client.name === cname) ? it.client : findClientByName(cname);
      if (!client) return;
      targets.push({ it, client, memo });
    });
    if (!targets.length) return App.toast('반영할 수 있는 선택 항목이 없습니다. 업체명을 확인해 주세요.', true);

    const btn = $('#spApply');
    const msg = $('#spMsg');
    if (btn) btn.disabled = true;
    let okCount = 0;
    const doneRaws = new Set();
    try {
      for (const t of targets) {
        if (t.it.status === '결정업체 등록' && t.client.decision === true && !t.memo) continue;
        await App.writeLog(t.client, {
          status: t.it.status || '',
          memo: t.memo,
          calendarDay: t.it.calendarDay || '',
        });
        okCount++;
        if (t.it.raw) doneRaws.add(t.it.raw.trim());
      }
      if (okCount > 0) {
        const ta = $('#spText');
        if (ta && doneRaws.size) {
          const left = ta.value.split(/\r?\n/).filter(ln => !doneRaws.has(ln.trim())).join('\n').trim();
          ta.value = left;
          try { localStorage.setItem(KEY, left); } catch (e) { }
        }
        parsedItems = [];
        $('#spPreview').innerHTML = '<div class="empty small">반영 완료! 남은 내용이 있으면 다시 적어 주세요.</div>';
        if (btn) btn.disabled = true;
        if (msg) msg.textContent = `${okCount}건 반영 완료`;
        App.toast(`낙서장 ${okCount}건을 원본 메모에 반영했습니다.`);
      } else {
        App.toast('이미 반영된 결정업체이거나 변경할 내용이 없습니다.');
      }
    } catch (e) {
      App.toast(e.message || '반영 중 오류가 났습니다.', true);
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  document.addEventListener('DOMContentLoaded', () => {
    const openBtn = $('#btnScratchpad');
    if (openBtn) openBtn.addEventListener('click', open);
    const modal = $('#scratchpadModal');
    if (modal) {
      modal.querySelectorAll('[data-close]').forEach(el => el.addEventListener('click', close));
      const box = modal.querySelector('.sp-box');
      const head = modal.querySelector('.sp-drag');
      if (box && head) {
        let sx = 0, sy = 0, bx = 0, by = 0, dragging = false;
        head.addEventListener('mousedown', e => {
          if (e.target.closest('button')) return;
          const r = box.getBoundingClientRect();
          sx = e.clientX; sy = e.clientY; bx = r.left; by = r.top;
          box.style.left = bx + 'px'; box.style.top = by + 'px';
          box.style.right = 'auto'; box.style.bottom = 'auto';
          dragging = true;
          e.preventDefault();
        });
        window.addEventListener('mousemove', e => {
          if (!dragging) return;
          const x = Math.max(8, Math.min(window.innerWidth - 120, bx + e.clientX - sx));
          const y = Math.max(8, Math.min(window.innerHeight - 60, by + e.clientY - sy));
          box.style.left = x + 'px'; box.style.top = y + 'px';
        });
        window.addEventListener('mouseup', () => { dragging = false; });
      }
    }
    const ta = $('#spText');
    if (ta) {
      ta.addEventListener('input', () => {
        try { localStorage.setItem(KEY, ta.value); } catch (e) { }
      });
    }
    const parseBtn = $('#spParse');
    if (parseBtn) parseBtn.addEventListener('click', parse);
    const applyBtn = $('#spApply');
    if (applyBtn) applyBtn.addEventListener('click', apply);
    const clearBtn = $('#spClear');
    if (clearBtn) clearBtn.addEventListener('click', () => {
      if (ta) ta.value = '';
      try { localStorage.removeItem(KEY); } catch (e) { }
      parsedItems = [];
      $('#spPreview').innerHTML = '';
      if ($('#spMsg')) $('#spMsg').textContent = '';
    });
  });
})();
