/* ─────────────────────────────────────────────────────────────
   contract.js — 계약서 작성 (HWP 3·6·12개월 양식 · PNG · 인쇄 · 원장 등록)
   HWP 엔진: contract-hwp.js (기존 소통달력에서 그대로 옮김)
   ───────────────────────────────────────────────────────────── */
(function () {
  'use strict';
  const App = window.App, $ = App.$, $$ = App.$$, esc = App.util.escapeHtml, state = App.state;
  const AMOUNT = 600000;

  const CLAUSES = [
    ['제1조 (목적)', '본 계약은 “갑”이 운영하는 숙박업체의 온라인 마케팅 업무를 “을”에게 위탁하고, 그 범위와 대금을 정하는 것을 목적으로 한다.'],
    ['제2조 (업무 범위)', '“을”은 네이버 플레이스 정보·사진·상세설명 세팅, 검색(SEO)·AI 검색(GEO) 점검과 개선안 제시, 블로그·기자단·체험단 등 콘텐츠 운영 지원, 예약 문의 동선 점검과 월 1회 결과 보고를 수행한다. 리뷰 답글 작성은 “갑”의 업무로 한다.'],
    ['제3조 (계약 기간)', '계약 기간은 {start}부터 {months}개월({end}까지)로 한다. 기간 만료 30일 전까지 서로 서면으로 이의가 없으면 같은 조건으로 갱신한다.'],
    ['제4조 (대금 및 지급)', '계약금은 {amount}원(부가세 별도)으로 하며, “갑”은 계약 체결일로부터 7일 이내에 지급한다. 추가 작업은 사전에 견적을 합의한 뒤 진행한다.'],
    ['제5조 (자료 제공과 협조)', '“갑”은 플레이스·홈페이지 접근 권한과 사진·소개 자료를 제공하고, 사실과 다른 정보가 없도록 확인한다.'],
    ['제6조 (비밀 유지)', '“을”은 업무 중 알게 된 “갑”의 매출·고객 정보를 제3자에게 제공하지 않는다. 이 의무는 계약 종료 후에도 유지된다.'],
    ['제7조 (성과의 한계)', '“을”은 검색 노출과 문의 환경을 개선하기 위해 노력하되, 순위·매출 등 특정 결과를 보장하지 않는다.'],
    ['제8조 (해지)', '당사자 일방이 계약을 위반하거나 신뢰 관계가 훼손된 경우, 상대방은 서면 통지로 계약을 해지할 수 있다. 해지 시 이미 수행한 업무에 대한 대금은 정산한다.'],
    ['제9조 (분쟁 해결)', '본 계약과 관련한 분쟁은 상호 협의로 해결하고, 협의가 어려운 경우 “갑”의 사업장 소재지 관할 법원에 제기한다.'],
  ];

  function today() { return state.today || App.util.isoToday(); }
  function fmtDot(iso) { return (iso || '').replace(/-/g, '.'); }
  function addMonths(iso, months) {
    const d = new Date((iso || today()) + 'T12:00:00');
    const y = d.getFullYear() + Math.floor((d.getMonth() + months) / 12);
    const m = (d.getMonth() + months) % 12;
    const day = Math.min(d.getDate(), new Date(y, m + 1, 0).getDate());
    const end = new Date(y, m, day - 1); // 마지막 날(전날까지)
    return App.util.isoToday(end);
  }

  function values() {
    const name = ($('#ctName').value || '').trim();
    const months = Number($('#ctMonths').value || 6);
    const start = $('#ctStart').value || today();
    const sign = $('#ctSign').value || today();
    const amount = Number($('#ctAmount').value || AMOUNT);
    return {
      name,
      rep: ($('#ctRep').value || '').trim(),
      address: ($('#ctAddress').value || '').trim(),
      phone: ($('#ctPhone').value || '').trim(),
      signName: ($('#ctSignName').value || '').trim() || name,
      months, start,
      end: $('#ctEnd').value || addMonths(start, months),
      signDate: sign, amount,
    };
  }

  function hwpValues(v) {
    const [y, m, d] = (v.signDate || today()).split('-');
    return {
      name: v.name, rep: v.rep, address: v.address, phone: v.phone, signName: v.signName,
      period: fmtDot(v.start) + ' ~ ' + fmtDot(v.end),
      pay: fmtDot(v.signDate),
      sign: `${y}년   ${Number(m)}월   ${Number(d)}일`,
    };
  }

  function fileName(v) {
    const safe = (v.name || '업체').replace(/[\\/:*?"<>|]/g, '_').slice(0, 60);
    return `${safe}_${v.months}개월_광고계약서`;
  }

  function renderPreview() {
    const v = values();
    const el = (id, text) => { const e = $('#' + id); if (e) e.textContent = text; };
    el('ctvName', v.name || '—');
    el('ctvRep', v.rep || '—');
    el('ctvPhone', v.phone || '—');
    el('ctvAmount', v.amount.toLocaleString('ko-KR') + '원');
    el('ctvAddress', v.address || '—');
    el('ctvPeriod', `${fmtDot(v.start)} ~ ${fmtDot(v.end)} (${v.months}개월)`);
    el('ctvSignName', v.signName || '—');
    const list = $('#ctClauses');
    if (list) {
      list.innerHTML = CLAUSES.map(([title, body]) => `<li><b>${esc(title)}</b> ${esc(fill(body, v))}</li>`).join('');
    }
  }

  function fill(text, v) {
    return text.replace('{start}', fmtDot(v.start)).replace('{end}', fmtDot(v.end))
      .replace('{months}', String(v.months)).replace('{amount}', v.amount.toLocaleString('ko-KR'));
  }

  function toastMsg(msg, isErr) { const el = $('#ctMsg'); if (el) el.textContent = msg; if (isErr) App.toast(msg, true); else App.toast(msg); }

  function download(bytes, name, ctype) {
    const blob = new Blob([bytes], { type: ctype || 'application/octet-stream' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url; a.download = name;
    document.body.appendChild(a); a.click();
    setTimeout(() => { URL.revokeObjectURL(url); a.remove(); }, 3000);
  }

  function buildBytes(v) {
    if (!v.name) { toastMsg('업체명을 먼저 넣어 주세요.', true); return null; }
    const tpl = (window.CONTRACT_TEMPLATES || {})[String(v.months)];
    if (!tpl) { toastMsg('이 기간의 계약서 양식을 찾지 못했습니다.', true); return null; }
    try {
      return window.studioContractHwp.build(tpl, hwpValues(v));
    } catch (e) {
      toastMsg('계약서를 만들지 못했습니다: ' + e.message, true);
      return null;
    }
  }

  function toBase64(bytes) {
    let s = '';
    const chunk = 0x8000;
    for (let i = 0; i < bytes.length; i += chunk) {
      s += String.fromCharCode.apply(null, bytes.subarray(i, i + chunk));
    }
    return btoa(s);
  }

  async function buildHwp(save) {
    const v = values();
    const bytes = buildBytes(v);
    if (!bytes) return;
    if (!save) {
      download(bytes, fileName(v) + '.hwp', 'application/x-hwp');
      toastMsg(`${fileName(v)}.hwp 를 내려받았습니다. 한글에서 열어 확인하세요.`);
      return;
    }
    try {
      const d = await App.api('/api/contract/save', {
        method: 'POST',
        body: { name: fileName(v) + '.hwp', data: toBase64(bytes), open: false },
      });
      toastMsg(`저장했습니다: ${d.path}`);
    } catch (e) { toastMsg(e.message, true); }
  }

  /* ── PNG(카톡용) ─────────────────────────────────────────── */
  async function buildPng() {
    const v = values();
    if (!v.name) return toastMsg('업체명을 먼저 넣어 주세요.', true);
    try { if (document.fonts && document.fonts.ready) await document.fonts.ready; } catch (e) { }
    const W = 1240, H = 1754;
    const c = document.createElement('canvas');
    c.width = W; c.height = H;
    const g = c.getContext('2d');
    g.fillStyle = '#ffffff'; g.fillRect(0, 0, W, H);
    g.fillStyle = '#0e1b2c';
    g.textAlign = 'center';
    g.font = '700 46px Pretendard, "Malgun Gothic", sans-serif';
    g.fillText('광 고 대 행 계 약 서', W / 2, 130);
    g.font = '400 20px Pretendard, "Malgun Gothic", sans-serif';
    g.fillStyle = '#7c8a9d';
    g.fillText('※ 서명 전에 내용을 확인해 주세요.', W / 2, 172);

    const margin = 96;
    let y = 250;
    g.textAlign = 'left';
    const rows = [
      ['업체명', v.name, '대표자', v.rep],
      ['연락처', v.phone, '계약금', v.amount.toLocaleString('ko-KR') + '원'],
      ['주소', v.address, '', ''],
      ['기간', `${fmtDot(v.start)} ~ ${fmtDot(v.end)} (${v.months}개월)`, '', ''],
    ];
    g.strokeStyle = '#d7dfe9'; g.lineWidth = 2;
    rows.forEach(([k1, v1, k2, v2]) => {
      g.strokeRect(margin, y, W - margin * 2, 62);
      if (k2) g.strokeRect(margin + 620, y, 2, 62);
      g.fillStyle = '#7c8a9d'; g.font = '600 20px Pretendard, sans-serif';
      g.fillText(k1, margin + 18, y + 38);
      g.fillStyle = '#0e1b2c'; g.font = '500 21px Pretendard, sans-serif';
      g.fillText(v1 || '—', margin + 120, y + 38);
      if (k2) {
        g.fillStyle = '#7c8a9d'; g.font = '600 20px Pretendard, sans-serif';
        g.fillText(k2, margin + 640, y + 38);
        g.fillStyle = '#0e1b2c'; g.font = '500 21px Pretendard, sans-serif';
        g.fillText(v2 || '—', margin + 740, y + 38);
      }
      y += 62;
    });

    y += 54;
    g.fillStyle = '#39485c';
    g.font = '400 18px Pretendard, sans-serif';
    y = wrap(g, '위 업체(이하 “갑”)와 (주)본질을 더하다(이하 “을”)는 온라인 마케팅 업무 위탁에 관하여 다음과 같이 계약한다.', margin, y, W - margin * 2, 30);
    y += 24;
    CLAUSES.forEach(([title, body]) => {
      g.fillStyle = '#0e1b2c'; g.font = '700 19px Pretendard, sans-serif';
      y = wrap(g, title, margin, y, W - margin * 2, 28);
      g.fillStyle = '#39485c'; g.font = '400 18px Pretendard, sans-serif';
      y = wrap(g, fill(body, v), margin, y + 4, W - margin * 2, 28) + 18;
    });

    y = Math.max(y + 40, H - 300);
    g.fillStyle = '#0e1b2c'; g.font = '600 19px Pretendard, sans-serif';
    g.fillText(`계약일: ${fmtDot(v.signDate)}`, margin, y);
    y += 46;
    g.fillText(`“갑” ${v.signName}   ____________________   (서명 또는 인)`, margin, y);
    y += 40;
    g.fillText('“을” (주)본질을 더하다  윤승일 팀장   ____________________   (서명 또는 인)', margin, y);

    c.toBlob(blob => {
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url; a.download = fileName(v) + '.png';
      document.body.appendChild(a); a.click();
      setTimeout(() => { URL.revokeObjectURL(url); a.remove(); }, 3000);
      toastMsg('계약서 PNG를 내려받았습니다. 카톡으로 바로 보낼 수 있습니다.');
    }, 'image/png');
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

  /* ── 인쇄 ────────────────────────────────────────────────── */
  function printSheet() {
    const v = values();
    if (!v.name) return toastMsg('업체명을 먼저 넣어 주세요.', true);
    const w = window.open('', '_blank', 'width=900,height=1100');
    if (!w) return toastMsg('팝업이 막혔습니다. 브라우저 주소창 옆 팝업 허용을 켜 주세요.', true);
    const html = `<!doctype html><html lang="ko"><head><meta charset="utf-8"><title>${esc(fileName(v))}</title>
<style>
@page{size:A4;margin:18mm}
body{font-family:"Malgun Gothic","Apple SD Gothic Neo",sans-serif;color:#111;font-size:12pt;line-height:1.7;margin:0}
h1{font-size:24pt;text-align:center;letter-spacing:6px;margin:0 0 6mm}
.note{text-align:center;color:#777;font-size:9pt;margin-bottom:10mm}
table{width:100%;border-collapse:collapse;margin-bottom:8mm}
th,td{border:1px solid #bbb;padding:2.4mm 3mm;text-align:left;font-size:10.5pt}
th{background:#f4f6f9;width:22mm;color:#555;font-weight:600}
.cl{margin:0 0 4mm}.cl b{display:block;margin-bottom:1mm}
.sign{margin-top:14mm}.sign div{margin-bottom:6mm}
</style></head><body>
<h1>광 고 대 행 계 약 서</h1>
<div class="note">※ 서명 전에 내용을 확인해 주세요.</div>
<table>
<tr><th>업체명</th><td>${esc(v.name)}</td><th>대표자</th><td>${esc(v.rep)}</td></tr>
<tr><th>연락처</th><td>${esc(v.phone)}</td><th>계약금</th><td>${v.amount.toLocaleString('ko-KR')}원</td></tr>
<tr><th>주소</th><td colspan="3">${esc(v.address)}</td></tr>
<tr><th>기간</th><td colspan="3">${fmtDot(v.start)} ~ ${fmtDot(v.end)} (${v.months}개월)</td></tr>
</table>
<p>위 업체(이하 “갑”)와 (주)본질을 더하다(이하 “을”)는 온라인 마케팅 업무 위탁에 관하여 다음과 같이 계약한다.</p>
${CLAUSES.map(([t, b]) => `<div class="cl"><b>${esc(t)}</b>${esc(fill(b, v))}</div>`).join('')}
<div class="sign">
<div>계약일: ${fmtDot(v.signDate)}</div>
<div>“갑” ${esc(v.signName)}  ____________________  (서명 또는 인)</div>
<div>“을” (주)본질을 더하다  윤승일 팀장  ____________________  (서명 또는 인)</div>
</div>
<script>window.onload=()=>{setTimeout(()=>window.print(),300)}<\/script>
</body></html>`;
    w.document.open(); w.document.write(html); w.document.close();
  }

  /* ── 원장 ───────────────────────────────────────────────── */
  function addLedger() {
    const v = values();
    if (!v.name) return toastMsg('업체명을 먼저 넣어 주세요.', true);
    if (!App.zz || !App.zz.ledger) return toastMsg('계약 원장을 불러오지 못했습니다.', true);
    const client = Object.values(state.clients || {}).find(c => c.name === v.name);
    const res = App.zz.ledger.add({
      name: v.name, months: v.months, day: v.signDate,
      id: client ? client.id : v.name, manager: client ? client.manager : v.rep,
      amount: AMOUNT,
    });
    if (res.duplicate) return toastMsg('이번 달에 이미 등록된 업체입니다.', true);
    if (!res.ok) return toastMsg('계약 원장에 저장하지 못했습니다.', true);
    toastMsg(`${v.name} · ${v.months}개월 계약을 원장에 등록했습니다. 짱구가 자랍니다.`);
  }

  /* ── 화면 ───────────────────────────────────────────────── */
  function prefill(client) {
    if (!client) return;
    $('#ctName').value = client.name || '';
    $('#ctRep').value = client.manager || '';
    $('#ctPhone').value = App.mobile(client) || client.phone || '';
    $('#ctAddress').value = client.address || '';
    $('#ctSignName').value = client.name || '';
    if (!$('#ctStart').value) $('#ctStart').value = today();
    if (!$('#ctSign').value) $('#ctSign').value = today();
    syncEnd();
    renderPreview();
  }

  function syncEnd() {
    const months = Number($('#ctMonths').value || 6);
    const start = $('#ctStart').value || today();
    const end = addMonths(start, months);
    const el = $('#ctEnd');
    if (el) el.value = end;
  }

  function init() {
    ['ctName', 'ctRep', 'ctPhone', 'ctAddress', 'ctAmount', 'ctSignName', 'ctStart', 'ctSign', 'ctMonths']
      .forEach(id => { const el = $('#' + id); if (el) el.addEventListener('input', () => { if (id === 'ctMonths' || id === 'ctStart') syncEnd(); renderPreview(); }); });
    if ($('#ctStart') && !$('#ctStart').value) {
      $('#ctStart').value = today();
      $('#ctSign').value = today();
      syncEnd();
    }
    if ($('#ctBuild')) $('#ctBuild').onclick = () => buildHwp(false);
    if ($('#ctSaveServer')) $('#ctSaveServer').onclick = () => buildHwp(true);
    if ($('#ctPng')) $('#ctPng').onclick = buildPng;
    if ($('#ctPrint')) $('#ctPrint').onclick = printSheet;
    if ($('#ctLedger')) $('#ctLedger').onclick = addLedger;
    renderPreview();
  }

  document.addEventListener('DOMContentLoaded', init);
  App.register('contract', { render: () => { renderPreview(); }, prefill });
})();
