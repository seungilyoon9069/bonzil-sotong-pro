/* ─────────────────────────────────────────────────────────────
   contract.js — 계약서 작성
   · 내 회사 계약서 양식(.hwp) 등록 → 서버가 그 양식의 빈칸만 채워 저장
   · 등록된 양식이 없으면 초안(.docx / PNG / 인쇄)
   ───────────────────────────────────────────────────────────── */
(function () {
  'use strict';
  const App = window.App, $ = App.$, $$ = App.$$, esc = App.util.escapeHtml, state = App.state;

  /* 기간별 기본값 — 사장님 실제 계약서(1·3·6·12·재계약 3개월) 기준 */
  const SLOTS = [
    {
      slot: '1', label: '1개월', months: 1, amount: 264000,
      product: '본질 입문형 패키지 (N사 플레이스)',
      services: [
        '① 블로그 체험단 마케팅 (1팀) — 모집·선정 관리, 매장 방문 후기 등록',
        '② 인스타그램 체험단 마케팅 (1팀) — 모집·선정 관리, SNS 홍보 콘텐츠 등록',
        '③ 네이버 클립 영상 마케팅 (10건) — 매장 맞춤 숏폼 제작·등록',
      ],
    },
    {
      slot: '3', label: '3개월', months: 3, amount: 792000,
      product: '본질 최적화 패키지 (N사 플레이스)',
      services: [
        '① 플레이스 SEO 최적화 세팅 — 스마트플레이스 본문, 예약·공식 서비스 관리',
        '② 블로그 or 인스타그램 체험단 — 인원수 협의 후 모집',
        '③ 블로그 기자단 — 최대 50건 (300자 이상, 이미지 5장 이상)',
        '④ 네이버 클립 — 최대 30건 숏폼 영상 제작',
      ],
    },
    {
      slot: '6', label: '6개월', months: 6, amount: 1584000,
      product: '본질 최적화 패키지 (N사 플레이스)',
      services: [
        '① 플레이스 SEO 최적화 세팅 — 스마트플레이스 본문, 예약·공식 서비스 관리',
        '② 블로그 or 인스타그램 체험단 — 인원수 협의 후 모집',
        '③ 블로그 기자단 — 최대 130건 (300자 이상, 이미지 5장 이상)',
        '④ 네이버 클립 — 최대 60건 숏폼 영상 제작',
      ],
    },
    {
      slot: '12', label: '12개월', months: 12, amount: 2376000,
      product: '본질 최적화 패키지 (N사 플레이스)',
      services: [
        '① 플레이스 SEO 최적화 세팅 — 스마트플레이스 본문, 예약·공식 서비스 관리',
        '② 블로그 or 인스타그램 체험단 — 인원수 협의 후 모집',
        '③ 블로그 기자단 — 최대 180건 (300자 이상, 이미지 5장 이상)',
        '④ 네이버 클립 — 최대 120건 숏폼 영상 제작',
      ],
    },
    {
      slot: 'renew3', label: '재계약 3개월', months: 3, amount: 792000,
      product: '본질 최적화 패키지 (N사 플레이스) · 재계약',
      services: [
        '① 플레이스 SEO 최적화 세팅 — 스마트플레이스 본문, 예약·공식 서비스 관리',
        '② 블로그 or 인스타그램 체험단 — 인원수 협의 후 모집',
        '③ 블로그 기자단 — 최대 80건 (300자 이상, 이미지 5장 이상)',
        '④ 네이버 클립 — 최대 30건 숏폼 영상 제작',
      ],
    },
  ];
  const SLOT_BY_ID = {};
  SLOTS.forEach(s => { SLOT_BY_ID[s.slot] = s; });

  let tplState = null;     // 서버가 알려 준 양식 등록 상태
  let busy = false;

  function today() { return state.today || App.util.isoToday(); }
  function fmtDot(iso) { return String(iso || '').replace(/-/g, '.'); }
  function addMonths(iso, months) {
    const d = new Date((iso || today()) + 'T12:00:00');
    const y = d.getFullYear() + Math.floor((d.getMonth() + months) / 12);
    const m = (d.getMonth() + months) % 12;
    const day = Math.min(d.getDate(), new Date(y, m + 1, 0).getDate());
    const end = new Date(y, m, day); // 시작일과 같은 날짜로 종료
    return App.util.isoToday(end);
  }

  function slot() { return $('#ctMonths').value || '6'; }
  function meta() { return SLOT_BY_ID[slot()] || SLOT_BY_ID['6']; }

  /* 대표자 칸 — 업체 카드의 담당자 정보에는 '대표 010-2520-4447 (카톡)'처럼
     연락처·메모가 섞여 있다. 그대로 넣으면 대표자 이름 자리에 전화번호가 찍히므로
     전화번호·괄호 메모·단순 직함을 걷어내고, 성함이 안 남으면 '{업체명} 대표'. */
  const REP_MEMO = /[(\[（【][^)\]）】]*[)\]）】]/g;
  const REP_PHONE = /(?<!\d)0\d{1,3}[\s.\-)]*\d{3,4}[\s.\-]*\d{4}(?!\d)/g;
  const REP_TITLE = /(대표이사|대표자|대표님|대표|사장님|사장|실장님|실장|담당자|담당|팀장|매니저|점장|원장|부장|과장|차장|이사|소장|점주|주인장|사모님)/g;

  function cleanRep(text) {
    return String(text || '')
      .replace(REP_MEMO, ' ')
      .replace(REP_PHONE, ' ')
      .replace(REP_TITLE, ' ')
      .replace(/[\s,.·・|:;~\-–—_+☎✆]/g, '');
  }

  function repFor(company, rep) {
    const raw = String(rep || '').trim();
    if (cleanRep(raw)) return raw;              // 성함이 있으면 직접 적은 값 그대로
    const c = String(company || '').trim();
    return c ? `${c} 대표` : '';
  }

  function values() {
    const name = ($('#ctName').value || '').trim();
    const m = meta();
    const start = $('#ctStart').value || today();
    const sign = $('#ctSign').value || today();
    const pay = $('#ctPayDate').value || start;
    const amount = Number($('#ctAmount').value || m.amount);
    return {
      name,
      rep: repFor(name, $('#ctRep').value),
      address: ($('#ctAddress').value || '').trim(),
      phone: ($('#ctPhone').value || '').trim(),
      signName: name,
      slot: m.slot, slotLabel: m.label, months: m.months,
      start,
      end: $('#ctEnd').value || addMonths(start, m.months),
      signDate: sign, payDate: pay, amount,
    };
  }

  function fileName(v) {
    const safe = (v.name || '업체').replace(/[\\/:*?"<>|]/g, '_').slice(0, 60);
    return `${safe}_${v.slotLabel}_광고계약서`;
  }

  /* ── 미리보기 ─────────────────────────────────────────────── */
  function tplFor(s) {
    if (!tplState) return null;
    return (tplState.slots || []).find(x => x.slot === s) || null;
  }

  function renderPreview() {
    const v = values();
    const m = meta();
    const el = (id, text) => { const e = $('#' + id); if (e) e.textContent = text; };
    el('ctvName', v.name || '—');
    el('ctvRep', v.rep || '—');
    el('ctvAddress', v.address || '—');
    el('ctvPhone', v.phone || '—');
    el('ctvProduct', m.product);
    el('ctvPeriod', `${fmtDot(v.start)} ~ ${fmtDot(v.end)} (${v.slotLabel})`);
    el('ctvAmount', v.amount.toLocaleString('ko-KR') + '원 (VAT 포함)');
    el('ctvPay', fmtDot(v.payDate));
    el('ctvSignName', v.name || '—');
    const [y, mo, d] = (v.signDate || today()).split('-');
    el('ctvSignDate', `${y}년   ${Number(mo)}월   ${Number(d)}일`);
    if (tplState && tplState.company) el('ctvOwn', tplState.company.replace(/\s+/g, ''));

    const svc = $('#ctvServices');
    if (svc) svc.innerHTML = m.services.map(x => `<div>${esc(x)}</div>`).join('');

    const t = tplFor(v.slot);
    const badge = $('#ctBadge');
    const note = $('#ctPreviewNote');
    const mode = $('#ctMode');
    if (t && t.template && t.template.registered) {
      if (badge) {
        badge.className = 'ct-badge ok';
        badge.textContent = `등록된 회사 양식(.hwp)으로 저장됩니다 · ${t.template.saved || ''}`;
      }
      if (note) note.textContent = '내 양식에 값만 채워 저장';
      if (mode) mode.textContent = `${v.slotLabel} · 내 회사 양식(.hwp)`;
    } else {
      if (badge) {
        badge.className = 'ct-badge warn';
        badge.textContent = `${v.slotLabel} 회사 양식(.hwp)이 아직 등록되지 않았습니다 — 초안으로만 저장됩니다`;
      }
      if (note) note.textContent = '양식을 등록하면 실제 계약서로 저장됩니다';
      if (mode) mode.textContent = `${v.slotLabel} · 양식 미등록`;
    }
  }

  function toastMsg(msg, isErr) {
    const el = $('#ctMsg'); if (el) el.textContent = msg;
    App.toast(msg, isErr);
  }

  /* ── 내 회사 양식 등록 ────────────────────────────────────── */
  async function loadTemplates(quiet) {
    try {
      tplState = await App.api('/api/contract/state');
    } catch (e) {
      if (!quiet) toastMsg('양식 상태를 불러오지 못했습니다: ' + e.message, true);
      return;
    }
    renderTemplates();
    renderPreview();
  }

  function renderTemplates() {
    const box = $('#ctTplRows');
    if (!box) return;
    const rows = (tplState && tplState.slots) || SLOTS.map(s => ({ slot: s.slot, label: s.label, template: {} }));
    box.innerHTML = rows.map(r => {
      const t = r.template || {};
      const ok = !!t.registered;
      const good = ok && t.fillable;
      const badge = !ok
        ? '<span class="ct-tpl-state none">미등록</span>'
        : (good ? '<span class="ct-tpl-state ok">등록됨</span>' : '<span class="ct-tpl-state warn">확인 필요</span>');
      const mid = !ok
        ? '<span class="ct-tpl-hint">한글 계약서(.hwp)를 올려 주세요</span>'
        : `<span class="ct-tpl-file">${esc(t.name || '')} · ${esc(t.saved || '')}</span>`
          + (good ? '' : `<div class="ct-tpl-note">${esc(t.note || '')}</div>`);
      return `<div class="ct-tpl-row">
        <div class="ct-tpl-label">${esc(r.label)} ${badge}</div>
        <div class="ct-tpl-mid">${mid}</div>
        <div class="ct-tpl-acts">
          <button type="button" class="ghost small" data-tpl-pick="${esc(r.slot)}">${ok ? '다시 등록' : '.hwp 등록'}</button>
          <button type="button" class="ghost small" data-tpl-upload="${esc(r.slot)}" title="파일 선택 창이 안 열릴 때">파일 찾기</button>
          ${ok ? `<button type="button" class="danger small" data-tpl-del="${esc(r.slot)}">삭제</button>` : ''}
        </div>
      </div>`;
    }).join('');

    box.querySelectorAll('[data-tpl-pick]').forEach(btn => {
      btn.onclick = () => pickTemplate(btn.dataset.tplPick);
    });
    box.querySelectorAll('[data-tpl-upload]').forEach(btn => {
      btn.onclick = () => openFileInput(btn.dataset.tplUpload);
    });
    box.querySelectorAll('[data-tpl-del]').forEach(btn => {
      btn.onclick = () => deleteTemplate(btn.dataset.tplDel);
    });
  }

  async function pickTemplate(slotId) {
    if (busy) return;
    const m = SLOT_BY_ID[slotId] || {};
    busy = true;
    try {
      const d = await App.api('/api/contract/template/pick', {
        method: 'POST', body: { slot: slotId, label: m.label || slotId },
      });
      tplState = d;
      renderTemplates(); renderPreview();
      const t = (d.slots || []).find(x => x.slot === slotId);
      if (t && t.template && t.template.registered && t.template.fillable) {
        toastMsg(`${m.label} 회사 양식을 등록했습니다. 이제 이 양식으로 계약서가 저장됩니다.`);
      } else if (t && t.template) {
        toastMsg(`등록은 했지만 일부 칸을 찾지 못했습니다: ${(t.template.missing || []).join(', ') || t.template.note || ''}`, true);
      }
    } catch (e) {
      if (/취소/.test(e.message)) { /* 사용자가 취소 */ }
      else { toastMsg('파일 선택 창을 열지 못했습니다. [파일 찾기]로 등록해 주세요.', true); }
    } finally { busy = false; }
  }

  let fileInput = null;
  function openFileInput(slotId) {
    if (!fileInput) {
      fileInput = document.createElement('input');
      fileInput.type = 'file';
      fileInput.accept = '.hwp,.hwpx,application/x-hwp';
      fileInput.style.display = 'none';
      document.body.appendChild(fileInput);
    }
    fileInput.onchange = () => {
      const f = fileInput.files && fileInput.files[0];
      fileInput.value = '';
      if (f) uploadTemplate(slotId, f);
    };
    fileInput.click();
  }

  async function uploadTemplate(slotId, file) {
    if (file.size > 20 * 1024 * 1024) return toastMsg('20MB가 넘는 파일은 등록할 수 없습니다.', true);
    const m = SLOT_BY_ID[slotId] || {};
    toastMsg(`${file.name} 을(를) 확인하는 중…`);
    try {
      const b64 = await fileToBase64(file);
      const d = await App.api('/api/contract/template/upload', {
        method: 'POST', body: { slot: slotId, name: file.name, data: b64 },
      });
      tplState = d;
      renderTemplates(); renderPreview();
      const t = (d.slots || []).find(x => x.slot === slotId);
      if (t && t.template && t.template.fillable) toastMsg(`${m.label} 회사 양식으로 등록했습니다.`);
      else toastMsg(`등록했지만 칸 확인이 필요합니다: ${((t && t.template && t.template.missing) || []).join(', ') || (t && t.template && t.template.note) || ''}`, true);
    } catch (e) { toastMsg(e.message, true); }
  }

  function fileToBase64(file) {
    return new Promise((resolve, reject) => {
      const r = new FileReader();
      r.onload = () => {
        const s = String(r.result || '');
        resolve(s.slice(s.indexOf(',') + 1));
      };
      r.onerror = () => reject(new Error('파일을 읽지 못했습니다.'));
      r.readAsDataURL(file);
    });
  }

  async function deleteTemplate(slotId) {
    const m = SLOT_BY_ID[slotId] || {};
    if (!confirm(`${m.label} 회사 양식 등록을 지울까요?\n(등록한 .hwp 파일만 지우고, 이 PC의 원본 파일은 그대로입니다)`)) return;
    try {
      tplState = await App.api('/api/contract/template/delete', { method: 'POST', body: { slot: slotId } });
      renderTemplates(); renderPreview();
      toastMsg(`${m.label} 양식 등록을 지웠습니다.`);
    } catch (e) { toastMsg(e.message, true); }
  }

  /* ── 계약서 만들기 ───────────────────────────────────────── */
  async function fillHwp(openAfter) {
    const v = values();
    if (!v.name) return toastMsg('업체명을 먼저 넣어 주세요.', true);
    const t = tplFor(v.slot);
    if (!t || !t.template || !t.template.registered) {
      return toastMsg(`${v.slotLabel} 회사 양식(.hwp)이 아직 등록되지 않았습니다. 아래 '내 회사 계약서 양식 등록'에서 먼저 올려 주세요.`, true);
    }
    toastMsg('계약서를 만드는 중…');
    try {
      const d = await App.api('/api/contract/fill', {
        method: 'POST',
        body: {
          slot: v.slot, open: !!openAfter,
          values: {
            company: v.name, rep: v.rep, address: v.address, phone: v.phone,
            start: v.start, end: v.end, amount: v.amount,
            pay_date: v.payDate, sign_date: v.signDate,
          },
        },
      });
      if (openAfter) {
        toastMsg(d.opened ? `한글로 열었습니다: ${d.name}` : `저장했습니다: ${d.path} (한글 연결이 없어 폴더만 열었습니다)`);
      } else {
        downloadFromServer(d.path, d.name);
        toastMsg(`저장했습니다: ${d.name} — 내려받은 파일을 한글에서 확인하세요.`);
      }
    } catch (e) { toastMsg(e.message, true); }
  }

  function downloadFromServer(path, name) {
    const a = document.createElement('a');
    a.href = '/file?path=' + encodeURIComponent(path);
    if (name) a.download = name;
    document.body.appendChild(a); a.click();
    setTimeout(() => a.remove(), 3000);
  }

  async function buildDocx() {
    const v = values();
    if (!v.name) return toastMsg('업체명을 먼저 넣어 주세요.', true);
    try {
      const res = await fetch('/api/contract/docx', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          company: v.name, rep: v.rep, address: v.address, phone: v.phone,
          months: v.months, start: v.start, amount: v.amount,
        }),
      });
      if (!res.ok) throw new Error('초안을 만들지 못했습니다.');
      const blob = await res.blob();
      download(blob, fileName(v) + '_초안.docx', 'application/vnd.openxmlformats-officedocument.wordprocessingml.document');
      toastMsg('초안(.docx)을 내려받았습니다. 실제 계약서는 회사 양식(.hwp)을 등록해 주세요.');
    } catch (e) { toastMsg(e.message, true); }
  }

  function download(bytes, name, ctype) {
    const blob = bytes instanceof Blob ? bytes : new Blob([bytes], { type: ctype || 'application/octet-stream' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url; a.download = name;
    document.body.appendChild(a); a.click();
    setTimeout(() => { URL.revokeObjectURL(url); a.remove(); }, 3000);
  }

  /* ── 요약 이미지(카톡용) ─────────────────────────────────── */
  async function buildPng() {
    const v = values();
    if (!v.name) return toastMsg('업체명을 먼저 넣어 주세요.', true);
    const m = meta();
    try { if (document.fonts && document.fonts.ready) await document.fonts.ready; } catch (e) { }
    const W = 1080;
    const draft = document.createElement('canvas');
    draft.width = W; draft.height = 400;
    const endY = paintSummary(draft.getContext('2d'), W, v, m, 0);
    const H = Math.max(760, Math.ceil(endY + 88));
    const c = document.createElement('canvas');
    c.width = W; c.height = H;
    paintSummary(c.getContext('2d'), W, v, m, H);
    c.toBlob(blob => {
      download(blob, fileName(v) + '_요약.png');
      toastMsg('계약 요약 이미지를 내려받았습니다. 카톡으로 바로 보낼 수 있습니다.');
    }, 'image/png');
  }

  function paintSummary(g, W, v, m, H) {
    if (H) { g.fillStyle = '#ffffff'; g.fillRect(0, 0, W, H); g.fillStyle = '#7cc63f'; g.fillRect(0, 0, W, 14); }
    g.textAlign = 'center';
    g.fillStyle = '#0e1b2c';
    g.font = '700 44px Pretendard, "Malgun Gothic", sans-serif';
    g.fillText('광 고 계 약 서', W / 2, 96);
    g.font = '500 20px Pretendard, "Malgun Gothic", sans-serif';
    g.fillStyle = '#7c8a9d';
    g.fillText(`${m.label} · ${m.product}`, W / 2, 134);

    const margin = 64;
    let y = 184;
    g.textAlign = 'left';
    const rows = [
      ['상호', v.name, '대표자', v.rep],
      ['전화번호(매장)', v.phone, '총 광고 대금', v.amount.toLocaleString('ko-KR') + '원'],
      ['주소', v.address, '', ''],
      ['계약 기간', `${fmtDot(v.start)} ~ ${fmtDot(v.end)}`, ''],
      ['대금 결제일', fmtDot(v.payDate), ''],
    ];
    rows.forEach(([k1, v1, k2, v2]) => {
      g.fillStyle = '#f6f8fb'; g.fillRect(margin, y, 150, 54);
      g.strokeStyle = '#dfe6ef'; g.lineWidth = 1;
      g.strokeRect(margin, y, W - margin * 2, 54);
      g.fillStyle = '#64748b'; g.font = '600 19px Pretendard, sans-serif';
      g.fillText(k1, margin + 14, y + 34);
      g.fillStyle = '#0e1b2c'; g.font = '600 21px Pretendard, sans-serif';
      g.fillText(String(v1 || '—'), margin + 166, y + 34);
      if (k2) {
        g.fillStyle = '#64748b'; g.font = '600 19px Pretendard, sans-serif';
        g.fillText(k2, margin + 580, y + 34);
        g.fillStyle = '#0e1b2c'; g.font = '600 21px Pretendard, sans-serif';
        g.fillText(String(v2 || '—'), margin + 720, y + 34);
      }
      y += 54;
    });

    y += 38;
    g.fillStyle = '#0e1b2c'; g.font = '700 21px Pretendard, sans-serif';
    g.fillText('서비스 범위', margin, y);
    y += 32;
    g.font = '400 18px Pretendard, sans-serif';
    g.fillStyle = '#39485c';
    m.services.forEach(s => { y = wrap(g, s, margin, y, W - margin * 2, 27) + 6; });

    y += 44;
    g.strokeStyle = '#e6ebf2'; g.beginPath(); g.moveTo(margin, y - 24); g.lineTo(W - margin, y - 24); g.stroke();
    g.fillStyle = '#0e1b2c'; g.font = '600 19px Pretendard, sans-serif';
    const [yy, mm, dd] = (v.signDate || today()).split('-');
    g.fillText(`${yy}년   ${Number(mm)}월   ${Number(dd)}일`, margin, y + 6);
    y += 46;
    g.fillText(`“갑” ${v.name}   ________________   (서명 또는 인)`, margin, y);
    y += 36;
    g.fillText('“을” ㈜본질을더하다   ________________   (서명 또는 인)', margin, y);
    y += 44;
    g.fillStyle = '#9aa6b6'; g.font = '400 15px Pretendard, sans-serif';
    g.fillText('※ 실제 계약서는 회사 양식(.hwp)으로 만듭니다. 이 이미지는 계약 조건 요약입니다.', margin, y);
    return y;
  }

  function wrap(g, text, x, y, maxWidth, lineHeight) {
    const words = String(text).split(/\s+/);
    let line = '';
    for (const w of words) {
      const test = line ? line + ' ' + w : w;
      if (g.measureText(test).width > maxWidth && line) {
        g.fillText(line, x, y); y += lineHeight; line = w;
      } else line = test;
    }
    if (line) { g.fillText(line, x, y); y += lineHeight; }
    return y;
  }

  /* ── 요약 인쇄 ───────────────────────────────────────────── */
  function printSheet() {
    const v = values();
    if (!v.name) return toastMsg('업체명을 먼저 넣어 주세요.', true);
    const m = meta();
    const w = window.open('', '_blank', 'width=900,height=1100');
    if (!w) return toastMsg('팝업이 막혔습니다. 브라우저 주소창 옆 팝업 허용을 켜 주세요.', true);
    const [yy, mm, dd] = (v.signDate || today()).split('-');
    const html = `<!doctype html><html lang="ko"><head><meta charset="utf-8"><title>${esc(fileName(v))}</title>
<style>
@page{size:A4;margin:18mm}
body{font-family:"Malgun Gothic","Apple SD Gothic Neo",sans-serif;color:#111;font-size:11.5pt;line-height:1.7;margin:0}
h1{font-size:23pt;text-align:center;letter-spacing:6px;margin:0 0 4mm}
.note{text-align:center;color:#777;font-size:9.5pt;margin-bottom:8mm}
table{width:100%;border-collapse:collapse;margin-bottom:6mm}
th,td{border:1px solid #bbb;padding:2.4mm 3mm;text-align:left;font-size:10.5pt}
th{background:#f4f6f9;width:30mm;color:#555;font-weight:600}
.svc{margin:0 0 6mm;font-size:10.5pt}
.svc div{margin-bottom:1.2mm}
.sign{margin-top:12mm}.sign div{margin-bottom:6mm}
</style></head><body>
<h1>광 고 계 약 서</h1>
<div class="note">${esc(m.label)} · ${esc(m.product)} — 서명 전에 내용을 확인해 주세요.</div>
<table>
<tr><th>상호</th><td>${esc(v.name)}</td><th>대표자</th><td>${esc(v.rep)}</td></tr>
<tr><th>주소</th><td colspan="3">${esc(v.address)}</td></tr>
<tr><th>전화번호(매장)</th><td colspan="3">${esc(v.phone)}</td></tr>
<tr><th>계약 기간</th><td colspan="3">${fmtDot(v.start)} ~ ${fmtDot(v.end)} (${esc(v.slotLabel)})</td></tr>
<tr><th>총 광고 대금</th><td colspan="3">${v.amount.toLocaleString('ko-KR')}원 (VAT 포함)</td></tr>
<tr><th>대금 결제일</th><td colspan="3">${fmtDot(v.payDate)}</td></tr>
</table>
<div class="svc"><b>서비스 범위</b>${m.services.map(x => `<div>${esc(x)}</div>`).join('')}</div>
<div class="sign">
<div>${yy}년   ${Number(mm)}월   ${Number(dd)}일</div>
<div>“갑” ${esc(v.name)}  ____________________  (서명 또는 인)</div>
<div>“을” ㈜본질을더하다  ____________________  (서명 또는 인)</div>
</div>
<p style="font-size:9.5pt;color:#777">※ 실제 계약서는 '계약서' 화면에서 회사 양식(.hwp)으로 만들어 주세요. 이 출력물은 계약 조건 요약입니다.</p>
<script>window.onload=()=>{setTimeout(()=>window.print(),300)}<\/script>
</body></html>`;
    w.document.open(); w.document.write(html); w.document.close();
  }

  /* ── 계약 원장 ───────────────────────────────────────────── */
  function addLedger() {
    const v = values();
    if (!v.name) return toastMsg('업체명을 먼저 넣어 주세요.', true);
    if (!App.zz || !App.zz.ledger) return toastMsg('계약 원장을 불러오지 못했습니다.', true);
    const client = Object.values(state.clients || {}).find(c => c.name === v.name);
    const res = App.zz.ledger.add({
      name: v.name, months: v.months, day: v.signDate,
      id: client ? client.id : v.name, manager: client ? client.manager : v.rep,
      amount: v.amount,
    });
    if (res.duplicate) return toastMsg('이번 달에 이미 등록된 업체입니다.', true);
    if (!res.ok) return toastMsg('계약 원장에 저장하지 못했습니다.', true);
    toastMsg(`${v.name} · ${v.slotLabel} 계약을 원장에 등록했습니다. 짱구가 자랍니다.`);
  }

  /* ── 화면 ───────────────────────────────────────────────── */
  function prefill(client) {
    if (!client) return;
    $('#ctName').value = client.name || '';
    $('#ctRep').value = cleanRep(client.manager) || repFor(client.name, '');
    $('#ctPhone').value = App.mobile(client) || client.phone || '';
    $('#ctAddress').value = client.address || '';
    if (!$('#ctStart').value) $('#ctStart').value = today();
    if (!$('#ctSign').value) $('#ctSign').value = today();
    if (!$('#ctPayDate').value) $('#ctPayDate').value = $('#ctStart').value || today();
    syncEnd();
    renderPreview();
  }

  function syncEnd() {
    const m = meta();
    const start = $('#ctStart').value || today();
    const el = $('#ctEnd');
    if (el) el.value = addMonths(start, m.months);
  }

  function onSlotChange() {
    const m = meta();
    const el = $('#ctAmount');
    if (el) el.value = m.amount;
    syncEnd();
    renderPreview();
  }

  function init() {
    ['ctName', 'ctRep', 'ctPhone', 'ctAddress', 'ctAmount', 'ctStart', 'ctEnd', 'ctSign', 'ctPayDate']
      .forEach(id => {
        const el = $('#' + id);
        if (!el) return;
        el.addEventListener('input', () => {
          if (id === 'ctStart') syncEnd();
          if (id === 'ctStart' && $('#ctPayDate') && !$('#ctPayDate').dataset.touched) $('#ctPayDate').value = $('#ctStart').value;
          renderPreview();
        });
      });
    const pay = $('#ctPayDate');
    if (pay) pay.addEventListener('change', () => { pay.dataset.touched = '1'; renderPreview(); });
    const sel = $('#ctMonths');
    if (sel) sel.addEventListener('change', onSlotChange);

    if (!$('#ctStart').value) {
      $('#ctStart').value = today();
      $('#ctSign').value = today();
      $('#ctPayDate').value = today();
      syncEnd();
    }
    if ($('#ctFill')) $('#ctFill').onclick = () => fillHwp(false);
    if ($('#ctFillOpen')) $('#ctFillOpen').onclick = () => fillHwp(true);
    if ($('#ctDocx')) $('#ctDocx').onclick = buildDocx;
    if ($('#ctPng')) $('#ctPng').onclick = buildPng;
    if ($('#ctPrint')) $('#ctPrint').onclick = printSheet;
    if ($('#ctLedger')) $('#ctLedger').onclick = addLedger;
    loadTemplates(true);
    renderPreview();
  }

  document.addEventListener('DOMContentLoaded', init);
  App.register('contract', {
    render: () => { loadTemplates(true); renderPreview(); },
    prefill,
  });
})();
