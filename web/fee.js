/* ─────────────────────────────────────────────────────────────
   fee.js — 수수료 절감 리포트 (계산식은 기존 commission-report 와 동일)
   ───────────────────────────────────────────────────────────── */
(function () {
  'use strict';
  const App = window.App, $ = App.$, $$ = App.$$;
  const esc = App.util.escapeHtml;
  const state = App.state;
  let mode = 'room';
  const STORE = 'sotong:fee:v1';
  const BASIS = {
    app: { name: '현재 숙박앱', short: '숙박앱', note: '※ 숙박앱 예약 수수료는 8~17% 수준입니다. (중소기업중앙회, 2024 온라인 플랫폼 입점 중소기업 거래 실태조사)' },
    naver: { name: '네이버 예약', short: '네이버예약', note: '※ 네이버 예약 수수료는 결제 방식과 계약 조건에 따라 달라질 수 있으며, 입력한 수수료율을 기준으로 계산했습니다.' },
    live: { name: '네이버 실시간 예약', short: '네이버실시간', note: '※ 네이버 실시간 예약 수수료는 연동 방식과 계약 조건에 따라 달라질 수 있으며, 입력한 수수료율을 기준으로 계산했습니다.' },
  };

  const n = v => { const x = Number(String(v == null ? '' : v).replace(/[^\d.]/g, '')); return isFinite(x) ? x : 0; };
  const pct = el => { let v = parseFloat(el.value); if (!isFinite(v) || v < 0) v = 0; if (v > 40) v = 40; return v; };
  const fmtPct = v => String(Math.round(v * 10) / 10);
  const won = v => Math.round(v).toLocaleString('ko-KR') + '원';
  function manNum(v) {
    let x = Math.round(v); const neg = x < 0; x = Math.abs(x);
    let s;
    if (x < 10000) s = x.toLocaleString('ko-KR');
    else {
      const t = Math.round(x / 1000), man = Math.floor(t / 10), cheon = t % 10;
      const eok = Math.floor(man / 10000), rest = man % 10000;
      s = (eok > 0 ? eok + '억' : '') + (rest ? (eok > 0 ? ' ' : '') + rest.toLocaleString('ko-KR') + '만' : '') + (cheon ? ' ' + cheon + '천' : '');
    }
    return (neg ? '-' : '') + s;
  }
  const manWon = v => Math.abs(Math.round(v)) < 10000 ? manNum(v) + '원' : manNum(v) + ' 원';

  function read() {
    const i = {
      name: $('#feeName').value.trim(),
      region: $('#feeRegion').value.trim(),
      rate: n($('#feeRate').value),
      nights: n($('#feeNights').value),
      revenue: n($('#feeRevenue').value),
      cur: pct($('#feeCur')),
      ddn: pct($('#feeDdn')),
      vat: $('#feeVat').checked,
      basis: $('#feeBasis').value,
      staff: $('#feeStaff').value.trim(),
      phone: $('#feePhone').value.trim(),
      curBlank: $('#feeCur').value.trim() === '',
    };
    i.rev = mode === 'room' ? i.rate * i.nights : i.revenue;
    const f = i.vat ? 1.1 : 1;
    i.feeCur = i.rev * i.cur / 100 * f;
    i.feeDdn = i.rev * i.ddn / 100 * f;
    i.sm = i.feeCur - i.feeDdn;
    i.sy = i.sm * 12;
    return i;
  }

  function render() {
    const i = read();
    const B = BASIS[i.basis] || BASIS.app;
    const pension = (i.region ? i.region + ' ' : '') + (i.name || '○○펜션');
    const d = new Date();
    $('#feeDate').textContent = `${d.getFullYear()}.${String(d.getMonth() + 1).padStart(2, '0')}.${String(d.getDate()).padStart(2, '0')} 발행`;
    $('#feeTo').innerHTML = `<b>${esc(pension)}</b> 사장님께 드리는 제휴 수수료 비교 분석`;
    if (i.curBlank) {
      $('#feeHeroK').textContent = B.name + ' 수수료율을 입력해 주세요';
      $('#feeBig').textContent = '0';
      $('#feeHeroSub').textContent = '왼쪽 수수료 칸에 퍼센트를 넣으면 바로 계산됩니다';
    } else if (i.sm > 0) {
      $('#feeHeroK').textContent = '제휴 수수료 적용 시 연간 절감 예상액';
      $('#feeBig').textContent = manNum(i.sy);
      let sub = `매달 <b>${esc(manWon(i.sm))}</b> 더 남습니다`;
      if (mode === 'room' && i.rate > 0) {
        const rooms = Math.round(i.sy / i.rate);
        if (rooms >= 1) sub += ` · 객실 약 ${rooms.toLocaleString('ko-KR')}박 판매 효과`;
      }
      $('#feeHeroSub').innerHTML = sub;
    } else {
      $('#feeHeroK').textContent = i.rev > 0 ? '현재 수수료가 제휴 수수료보다 낮거나 같습니다' : '한 달 예약 규모를 입력해 주세요';
      $('#feeBig').textContent = '0';
      $('#feeHeroSub').textContent = '수수료율을 다시 확인해 주세요';
    }
    $('#feeThCur').textContent = B.name + ' · ' + fmtPct(i.cur) + '%';
    $('#feeThDdn').textContent = '제휴 적용 · ' + fmtPct(i.ddn) + '%';
    $('#feeRev1').textContent = won(i.rev);
    $('#feeRev2').textContent = won(i.rev);
    $('#feeFeeL').textContent = i.vat ? '중개 수수료 (부가세 포함)' : '중개 수수료';
    $('#feeFee1').textContent = '−' + won(i.feeCur);
    $('#feeFee2').textContent = '−' + won(i.feeDdn);
    $('#feeFeeD').textContent = i.sm > 0 ? '▼ ' + won(i.sm) : '—';
    $('#feeNet1').textContent = won(i.rev - i.feeCur);
    $('#feeNet2').textContent = won(i.rev - i.feeDdn);
    $('#feeNetD').textContent = i.sm > 0 ? '+' + won(i.sm) : '—';
    const max = Math.max(i.feeCur, i.feeDdn, 1);
    $('#feeBarL1').textContent = B.short + ' ' + fmtPct(i.cur) + '%';
    $('#feeBarL2').textContent = '제휴 ' + fmtPct(i.ddn) + '%';
    $('#feeBar1').style.width = (i.feeCur / max * 100) + '%';
    $('#feeBar2').style.width = (i.feeDdn / max * 100) + '%';
    $('#feeBar3').style.width = (Math.max(i.sm, 0) / max * 100) + '%';
    $('#feeNote').textContent = B.note;
    $('#feeStaffOut').textContent = `${i.staff || '윤승일'} 팀장`;
    saveSettings();
  }

  function saveSettings() {
    try {
      localStorage.setItem(STORE, JSON.stringify({
        ddn: $('#feeDdn').value, vat: $('#feeVat').checked, staff: $('#feeStaff').value,
        phone: $('#feePhone').value, cur: $('#feeCur').value, basis: $('#feeBasis').value,
      }));
    } catch (e) { }
  }
  function loadSettings() {
    try {
      const s = JSON.parse(localStorage.getItem(STORE) || '{}');
      if (s.ddn != null) $('#feeDdn').value = s.ddn;
      if (s.cur != null) $('#feeCur').value = s.cur;
      if (s.vat) $('#feeVat').checked = true;
      if (s.staff) $('#feeStaff').value = s.staff;
      if (s.phone) $('#feePhone').value = s.phone;
      if (s.basis) $('#feeBasis').value = s.basis;
    } catch (e) { }
  }

  function setMode(m) {
    mode = m;
    $$('#feeMode button').forEach(b => b.classList.toggle('on', b.dataset.mode === m));
    $$('[data-room]').forEach(el => el.classList.toggle('hidden', m !== 'room'));
    $$('[data-rev]').forEach(el => el.classList.toggle('hidden', m !== 'revenue'));
    render();
  }

  /* ── PNG ────────────────────────────────────────────────── */
  function wrap(ctx, text, maxWidth) {
    const words = String(text).split(' ');
    const lines = [];
    let line = '';
    for (const w of words) {
      const t = line ? line + ' ' + w : w;
      if (ctx.measureText(t).width > maxWidth && line) { lines.push(line); line = w; }
      else line = t;
    }
    if (line) lines.push(line);
    return lines;
  }

  async function savePng() {
    const i = read();
    const B = BASIS[i.basis] || BASIS.app;
    const W = 1080, H = 1350;
    const c = document.createElement('canvas');
    c.width = W; c.height = H;
    const ctx = c.getContext('2d');
    if (document.fonts && document.fonts.ready) { try { await document.fonts.ready; } catch (e) { } }
    const F = (size, weight) => `${weight || 400} ${size}px Pretendard, "Malgun Gothic", sans-serif`;
    ctx.fillStyle = '#ffffff'; ctx.fillRect(0, 0, W, H);
    // 상단 네이비 밴드
    const grad = ctx.createLinearGradient(0, 0, W, 300);
    grad.addColorStop(0, '#0f1f36'); grad.addColorStop(1, '#1b3356');
    ctx.fillStyle = grad; ctx.fillRect(0, 0, W, 260);
    ctx.fillStyle = '#e8cf94'; ctx.font = F(26, 700); ctx.textBaseline = 'alphabetic';
    ctx.fillText('본질을 더하다', 64, 78);
    ctx.fillStyle = '#93a9c6'; ctx.font = F(18, 500);
    ctx.textAlign = 'right'; ctx.fillText('BONZIL · FEE REPORT', W - 64, 78); ctx.textAlign = 'left';
    ctx.fillStyle = '#ffffff'; ctx.font = F(44, 700);
    ctx.fillText('제휴 수수료 비교 분석', 64, 146);
    const pension = (i.region ? i.region + ' ' : '') + (i.name || '○○펜션');
    ctx.fillStyle = '#c9d6e8'; ctx.font = F(22, 400);
    ctx.fillText(pension + ' 사장님', 64, 196);
    ctx.fillStyle = '#7f95b3'; ctx.font = F(16, 400);
    const d = new Date();
    ctx.fillText(`발행일 ${d.getFullYear()}.${String(d.getMonth() + 1).padStart(2, '0')}.${String(d.getDate()).padStart(2, '0')}`, 64, 228);

    // 히어로
    ctx.fillStyle = '#f4f7fb'; roundRect(ctx, 48, 296, W - 96, 250, 22); ctx.fill();
    ctx.fillStyle = '#6b7d95'; ctx.font = F(22, 500);
    ctx.fillText(i.curBlank ? B.name + ' 수수료율을 입력해 주세요' : '제휴 수수료 적용 시 연간 절감 예상액', 84, 352);
    ctx.fillStyle = '#0f1f36'; ctx.font = F(92, 700);
    ctx.fillText(i.curBlank ? '0' : manNum(Math.max(i.sy, 0)), 84, 452);
    const bigW = ctx.measureText(i.curBlank ? '0' : manNum(Math.max(i.sy, 0))).width;
    ctx.fillStyle = '#9c7723'; ctx.font = F(34, 600); ctx.fillText('원', 84 + bigW + 12, 452);
    ctx.fillStyle = '#39485c'; ctx.font = F(22, 400);
    let sub = i.sm > 0 ? `매달 ${manWon(i.sm)} 더 남습니다` : (i.rev > 0 ? '수수료율을 다시 확인해 주세요' : '한 달 예약 규모를 입력해 주세요');
    if (i.sm > 0 && mode === 'room' && i.rate > 0) {
      const rooms = Math.round(i.sy / i.rate);
      if (rooms >= 1) sub += ` · 객실 약 ${rooms.toLocaleString('ko-KR')}박 판매 효과`;
    }
    ctx.fillText(sub, 84, 508);

    // 표
    let y = 606;
    ctx.fillStyle = '#0f1f36'; ctx.font = F(20, 600);
    ctx.fillText('구분', 64, y);
    ctx.textAlign = 'right';
    ctx.fillText(B.name + ' ' + fmtPct(i.cur) + '%', 560, y);
    ctx.fillText('제휴 ' + fmtPct(i.ddn) + '%', 790, y);
    ctx.fillText('차이', 1016, y);
    ctx.textAlign = 'left';
    y += 14; ctx.strokeStyle = '#dfe6ef'; ctx.lineWidth = 2;
    ctx.beginPath(); ctx.moveTo(64, y); ctx.lineTo(1016, y); ctx.stroke();
    const rows = [
      ['월 매출', won(i.rev), won(i.rev), '—'],
      [i.vat ? '수수료 (부가세 포함)' : '수수료', '−' + won(i.feeCur), '−' + won(i.feeDdn), i.sm > 0 ? '▼ ' + won(i.sm) : '—'],
      ['실수령', won(i.rev - i.feeCur), won(i.rev - i.feeDdn), i.sm > 0 ? '+' + won(i.sm) : '—'],
    ];
    rows.forEach((r, idx) => {
      y += 54;
      ctx.fillStyle = idx === 2 ? '#0f1f36' : '#39485c'; ctx.font = F(21, idx === 2 ? 700 : 400);
      ctx.fillText(r[0], 64, y);
      ctx.textAlign = 'right';
      ctx.fillText(r[1], 560, y); ctx.fillText(r[2], 790, y);
      ctx.fillStyle = idx === 2 ? '#1a7357' : '#8a97a8'; ctx.font = F(21, idx === 2 ? 700 : 500);
      ctx.fillText(r[3], 1016, y);
      ctx.textAlign = 'left';
      ctx.strokeStyle = '#eef2f7'; ctx.beginPath(); ctx.moveTo(64, y + 20); ctx.lineTo(1016, y + 20); ctx.stroke();
    });

    // 막대
    y += 62;
    const max = Math.max(i.feeCur, i.feeDdn, 1);
    const bars = [
      [B.short + ' ' + fmtPct(i.cur) + '%', i.feeCur / max, '#b45b45'],
      ['제휴 ' + fmtPct(i.ddn) + '%', i.feeDdn / max, '#2f9c76'],
    ];
    bars.forEach(([label, ratio, color]) => {
      ctx.fillStyle = '#7c8a9d'; ctx.font = F(18, 500); ctx.fillText(label, 64, y + 14);
      ctx.fillStyle = '#eef2f7'; roundRect(ctx, 250, y, 640, 18, 9); ctx.fill();
      ctx.fillStyle = color; roundRect(ctx, 250, y, Math.max(640 * ratio, 4), 18, 9); ctx.fill();
      y += 44;
    });

    // 계산 기준 박스
    ctx.fillStyle = '#fbfcfe'; ctx.strokeStyle = '#e2e8f0'; ctx.lineWidth = 2;
    roundRect(ctx, 48, y + 16, W - 96, 168, 16); ctx.fill(); ctx.stroke();
    ctx.fillStyle = '#39485c'; ctx.font = F(18, 700);
    ctx.fillText('계산 기준', 76, y + 56);
    ctx.fillStyle = '#5b6b80'; ctx.font = F(18, 400);
    const basisLines = mode === 'room'
      ? [`객단가 ${won(i.rate)} × ${i.nights.toLocaleString('ko-KR')}박 = 월 매출 ${won(i.rev)}`,
         `현재 ${fmtPct(i.cur)}% · 제휴 ${fmtPct(i.ddn)}% · 부가세 ${i.vat ? '포함' : '별도'}`,
         `월 절감 ${won(Math.max(i.sm, 0))} · 연 절감 ${won(Math.max(i.sy, 0))}`]
      : [`월 매출 ${won(i.rev)}`,
         `현재 ${fmtPct(i.cur)}% · 제휴 ${fmtPct(i.ddn)}% · 부가세 ${i.vat ? '포함' : '별도'}`,
         `월 절감 ${won(Math.max(i.sm, 0))} · 연 절감 ${won(Math.max(i.sy, 0))}`];
    basisLines.forEach((line, idx) => ctx.fillText('· ' + line, 76, y + 92 + idx * 34));

    // 근거
    ctx.fillStyle = '#8896a8'; ctx.font = F(16, 400);
    let ny = 1150;
    wrap(ctx, B.note, 900).forEach(line => { ctx.fillText(line, 64, ny); ny += 24; });
    wrap(ctx, '본 리포트의 금액은 입력한 객단가·박수·수수료율을 기준으로 계산한 예상치입니다.', 900).forEach(line => { ctx.fillText(line, 64, ny); ny += 24; });

    // 푸터
    ctx.strokeStyle = '#e2e8f0'; ctx.beginPath(); ctx.moveTo(64, 1230); ctx.lineTo(1016, 1230); ctx.stroke();
    ctx.fillStyle = '#0f1f36'; ctx.font = F(22, 700);
    ctx.fillText(`${i.staff || '윤승일'} 팀장`, 64, 1276);
    ctx.fillStyle = '#7c8a9d'; ctx.font = F(18, 400);
    ctx.fillText(i.phone || '', 64, 1306);
    ctx.textAlign = 'right'; ctx.fillStyle = '#9c7723'; ctx.font = F(20, 600);
    ctx.fillText('bonzilplus.co.kr', 1016, 1276);
    ctx.textAlign = 'left';

    const name = `수수료리포트_${(i.name || '펜션').replace(/[\\/:*?"<>|]/g, '')}_${d.getFullYear()}${String(d.getMonth() + 1).padStart(2, '0')}${String(d.getDate()).padStart(2, '0')}.png`;
    c.toBlob(blob => {
      const a = document.createElement('a');
      a.href = URL.createObjectURL(blob); a.download = name;
      document.body.appendChild(a); a.click();
      setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 600);
      App.toast('카톡 전송용 PNG를 저장했습니다.');
    }, 'image/png');
  }
  function roundRect(ctx, x, y, w, h, r) {
    ctx.beginPath();
    ctx.moveTo(x + r, y); ctx.arcTo(x + w, y, x + w, y + h, r);
    ctx.arcTo(x + w, y + h, x, y + h, r); ctx.arcTo(x, y + h, x, y, r);
    ctx.arcTo(x, y, x + w, y, r); ctx.closePath();
  }

  /* ── 인쇄 / 문구 ────────────────────────────────────────── */
  function printSheet() {
    const i = read();
    const B = BASIS[i.basis] || BASIS.app;
    const pension = (i.region ? i.region + ' ' : '') + (i.name || '○○펜션');
    const d = new Date();
    const html = `<div class="print-sheet">
      <div style="display:flex;justify-content:space-between;border-bottom:2px solid #0f1f36;padding-bottom:8px">
        <b style="font-size:16px">(주)본질을 더하다</b><span class="muted">제휴 수수료 비교 분석 · ${d.getFullYear()}.${String(d.getMonth() + 1).padStart(2, '0')}.${String(d.getDate()).padStart(2, '0')}</span>
      </div>
      <h1 style="margin-top:14px">${esc(pension)} 사장님께 드리는 제휴 수수료 비교 분석</h1>
      <p class="muted">${esc(B.name)} ${fmtPct(i.cur)}% → 제휴 ${fmtPct(i.ddn)}% 기준</p>
      <div class="big">${i.sm > 0 ? manNum(i.sy) + ' 원' : '0 원'}</div>
      <p class="muted">${i.sm > 0 ? '연간 절감 예상액 · 매달 ' + manWon(i.sm) + ' 더 남습니다' : '수수료율과 예약 규모를 확인해 주세요'}</p>
      <h2>계산 내역</h2>
      <table><thead><tr><th>구분</th><th>${esc(B.name)} ${fmtPct(i.cur)}%</th><th>제휴 ${fmtPct(i.ddn)}%</th><th>차이</th></tr></thead>
      <tbody>
        <tr><td>월 매출</td><td>${won(i.rev)}</td><td>${won(i.rev)}</td><td>—</td></tr>
        <tr><td>${i.vat ? '수수료(부가세 포함)' : '수수료'}</td><td>${won(i.feeCur)}</td><td>${won(i.feeDdn)}</td><td>${i.sm > 0 ? manWon(i.sm) : '—'}</td></tr>
        <tr><td>실수령</td><td>${won(i.rev - i.feeCur)}</td><td>${won(i.rev - i.feeDdn)}</td><td>${i.sm > 0 ? '+' + manWon(i.sm) : '—'}</td></tr>
      </tbody></table>
      <p class="muted" style="margin-top:12px">${esc(B.note)}<br>본 리포트의 금액은 입력한 값 기준 예상치입니다.</p>
      <h2>${esc(i.staff || '윤승일')} 팀장 · ${esc(i.phone || '')}</h2>
    </div>`;
    $('#printArea').innerHTML = html;
    window.print();
  }

  function copyText() {
    const i = read();
    const B = BASIS[i.basis] || BASIS.app;
    const pension = (i.region ? i.region + ' ' : '') + (i.name || '○○펜션');
    const lines = [
      `[수수료 비교] ${pension}`,
      `${B.name} ${fmtPct(i.cur)}% → 제휴 ${fmtPct(i.ddn)}%`,
      `월 매출 ${won(i.rev)} 기준`,
      i.sm > 0 ? `월 ${manWon(i.sm)} · 연 ${manWon(i.sy)} 절감` : '현재 수수료가 더 낮습니다',
    ];
    if (i.sm > 0 && mode === 'room' && i.rate > 0) {
      const rooms = Math.round(i.sy / i.rate);
      if (rooms >= 1) lines.push(`객실 약 ${rooms.toLocaleString('ko-KR')}박 판매 효과`);
    }
    lines.push('', `(주)본질을 더하다 ${i.staff || '윤승일'} 팀장`);
    App.copy(lines.join('\n'), '수수료 비교 문구를 복사했습니다.');
  }

  /* ── 업체 prefill ───────────────────────────────────────── */
  function prefill(client) {
    if (!client) return;
    $('#feeName').value = client.name || '';
    $('#feeRegion').value = App.regionOf(client);
    const nums = [...((client.rateLines || []).join(' ')).matchAll(/(\d[\d,]*(?:\.\d+)?)\s*만/g)].map(m => Number(m[1].replace(/,/g, '')) * 10000);
    if (nums.length) {
      $('#feeRate').value = Math.round(nums.reduce((a, b) => a + b, 0) / nums.length);
      $('#feeNights').value = $('#feeNights').value || 40;
    }
    setMode('room');
    render();
    $('#page-fee').scrollIntoView({ behavior: 'smooth', block: 'start' });
    App.toast(client.name + ' 기준으로 채웠습니다.');
  }

  /* ── 이벤트 ─────────────────────────────────────────────── */
  $$('#feeMode button').forEach(b => b.onclick = () => setMode(b.dataset.mode));
  ['#feeName', '#feeRegion', '#feeRate', '#feeNights', '#feeRevenue', '#feeCur', '#feeDdn', '#feeBasis', '#feeStaff', '#feePhone']
    .forEach(sel => { const el = $(sel); if (el) el.addEventListener('input', render); });
  $('#feeVat').addEventListener('change', render);
  $('#feePng').onclick = savePng;
  $('#feePrint').onclick = printSheet;
  $('#feeCopy').onclick = copyText;
  $('#feeFillFirm').onclick = () => {
    const first = Object.values(state.clients || {})[0];
    if (first) prefill(first); else App.toast('연결된 메모에 업체가 없습니다.', true);
  };
  $('#feeReset').onclick = () => {
    $('#feeName').value = ''; $('#feeRegion').value = ''; $('#feeRate').value = ''; $('#feeNights').value = '40';
    $('#feeRevenue').value = ''; $('#feeCur').value = '12'; $('#feeDdn').value = '3'; $('#feeVat').checked = false;
    setMode('room'); render();
  };

  function syncBackBar() {
    const btn = $('#feeBackBtn'), hint = $('#feeBackHint');
    if (!btn) return;
    const rc = state.returnClient;
    if (rc && rc.key && state.clients[rc.key]) {
      btn.textContent = `← ${rc.name || '보던 업체'} 카드로 돌아가기`;
      btn.className = 'primary';
      if (hint) hint.textContent = '누르면 홈으로 이동해 이 업체 카드를 바로 다시 엽니다';
    } else {
      btn.textContent = '← 홈으로';
      btn.className = 'ghost';
      if (hint) hint.textContent = '';
    }
  }
  if ($('#feeBackBtn')) $('#feeBackBtn').onclick = () => App.backToClient();

  /* ── 드로어 옆 빠른 수수료 팝업 ────────────────────────── */
  function syncPopFromMain() {
    if ($('#feePopRate')) $('#feePopRate').value = $('#feeRate').value;
    if ($('#feePopNights')) $('#feePopNights').value = $('#feePopNights').value || '15';
    if ($('#feePopCur')) $('#feePopCur').value = $('#feePopCur').value || '15';
    if ($('#feePopDdn')) $('#feePopDdn').value = $('#feeDdn').value || '3';
    if ($('#feePopVat')) $('#feePopVat').checked = $('#feeVat').checked;
    syncPopChips();
    renderPop();
  }
  function syncPopChips() {
    const curN = String(n($('#feePopNights') ? $('#feePopNights').value : 15));
    $$('#feePopChips button').forEach(b => b.classList.toggle('on', b.dataset.n === curN));
  }
  function renderPop() {
    const rate = n($('#feePopRate') ? $('#feePopRate').value : $('#feeRate').value);
    const nights = n($('#feePopNights') ? $('#feePopNights').value : 15);
    const cur = pct($('#feePopCur') || $('#feeCur'));
    const ddn = pct($('#feePopDdn') || $('#feeDdn'));
    const f = ($('#feePopVat') ? $('#feePopVat').checked : $('#feeVat').checked) ? 1.1 : 1;
    const gross = rate * nights;
    const feeCur = gross * (cur / 100) * f;
    const feeDdn = gross * (ddn / 100) * f;
    const netCur = gross - feeCur;
    const netDdn = gross - feeDdn;
    const profit = netDdn - netCur;
    const perNight = rate * ((cur - ddn) / 100 * f);

    if ($('#feePopSub')) $('#feePopSub').textContent = `${nights || 0}박 기준 실수령 차이`;
    if ($('#feePopProfit')) $('#feePopProfit').textContent = `${profit > 0 ? '+' : ''}${won(profit)} 차이`;
    if ($('#feePopGrossLbl')) $('#feePopGrossLbl').textContent = `${nights || 0}박 총 매출`;
    if ($('#feePopGross')) $('#feePopGross').textContent = won(gross);
    if ($('#feePopCurLbl')) $('#feePopCurLbl').textContent = `${fmtPct(cur)}% 시 (수수료 ${won(feeCur)} 제외)`;
    if ($('#feePopCurNet')) $('#feePopCurNet').textContent = won(netCur);
    if ($('#feePopDdnLbl')) $('#feePopDdnLbl').textContent = `${fmtPct(ddn)}% 시 (수수료 ${won(feeDdn)} 제외)`;
    if ($('#feePopDdnNet')) $('#feePopDdnNet').textContent = won(netDdn);
    if ($('#feePopPerNight')) $('#feePopPerNight').textContent = (perNight > 0 ? '+' : '') + won(perNight);
    if ($('#feePopScript')) {
      $('#feePopScript').textContent = rate > 0
        ? `"대표님, ${nights}박 기준 총 ${won(gross)} 매출에서 ${fmtPct(cur)}% 수수료 빠지면 ${won(netCur)} 남고, 네이버 ${fmtPct(ddn)}%로 받으시면 ${won(netDdn)} 남아서 딱 ${won(profit)} 차이가 납니다."`
        : '객단가를 입력하면 통화 멘트가 바로 나옵니다.';
    }
  }
  function copyPopText() {
    const script = ($('#feePopScript') && $('#feePopScript').textContent) || '';
    const name = ($('#feeName').value || '').trim() || '대표님 업체';
    const rate = n($('#feePopRate').value);
    const nights = n($('#feePopNights').value) || 15;
    const cur = pct($('#feePopCur'));
    const ddn = pct($('#feePopDdn'));
    const f = $('#feePopVat').checked ? 1.1 : 1;
    const gross = rate * nights;
    const feeCur = gross * (cur / 100) * f;
    const feeDdn = gross * (ddn / 100) * f;
    const netCur = gross - feeCur;
    const netDdn = gross - feeDdn;
    const profit = netDdn - netCur;
    const lines = [
      `[${name}] ${nights}박 기준 수수료 비교 (${fmtPct(cur)}% vs ${fmtPct(ddn)}%)`,
      `• ${nights}박 총 매출: ${won(gross)} (객단가 ${won(rate)})`,
      `• ${fmtPct(cur)}% 시: 수수료 ${won(feeCur)} 제외 → ${won(netCur)} 수령`,
      `• ${fmtPct(ddn)}% 시: 수수료 ${won(feeDdn)} 제외 → ${won(netDdn)} 수령`,
      `• 두 금액 차이: +${won(profit)} (1박당 +${won(rate * ((cur - ddn) / 100 * f))})`,
      '',
      script,
    ];
    App.copy(lines.join('\n'), '전화 멘트와 비교 문구를 복사했습니다.');
  }
  function positionPop() {
    const pop = $('#feePop'), dw = $('#drawer'), inf = $('#informPanel');
    if (!pop || !dw) return;
    const dwRect = dw.getBoundingClientRect();
    const infRight = (inf && !inf.classList.contains('hidden')) ? inf.getBoundingClientRect().right : 0;
    const gap = dwRect.left - infRight;
    if (gap >= 290) {
      pop.style.width = Math.min(350, gap - 20) + 'px';
    } else {
      pop.style.width = Math.min(340, window.innerWidth - 24) + 'px';
    }
    pop.style.right = Math.max(12, window.innerWidth - dwRect.left + 12) + 'px';
  }
  function openPop(client) {
    loadSettings();
    if (client) prefill(client);
    const pop = $('#feePop');
    if (!pop) return;
    if ($('#feePopName')) $('#feePopName').textContent = client && client.name ? `· ${client.name}` : '';
    syncPopFromMain();
    pop.classList.remove('hidden');
    positionPop();
  }
  function closePop() {
    const pop = $('#feePop');
    if (pop) pop.classList.add('hidden');
  }
  if ($('#feePopClose')) $('#feePopClose').onclick = closePop;
  if ($('#feePopCopy')) $('#feePopCopy').onclick = copyPopText;
  if ($('#feePopPng')) $('#feePopPng').onclick = savePng;
  if ($('#feePopFull')) $('#feePopFull').onclick = () => {
    const c = state.clients[state.drawerKey] || null;
    closePop();
    App.go('fee');
    if (c) prefill(c);
  };
  $$('#feePopChips button').forEach(b => b.onclick = () => {
    if ($('#feePopNights')) $('#feePopNights').value = b.dataset.n;
    if ($('#feeNights')) $('#feeNights').value = b.dataset.n;
    syncPopChips();
    render();
    renderPop();
  });
  [
    ['#feePopRate', '#feeRate'],
    ['#feePopNights', '#feeNights'],
    ['#feePopCur', '#feeCur'],
    ['#feePopDdn', '#feeDdn'],
  ].forEach(([pSel, mSel]) => {
    const pEl = $(pSel), mEl = $(mSel);
    if (!pEl || !mEl) return;
    pEl.addEventListener('input', () => { mEl.value = pEl.value; syncPopChips(); render(); renderPop(); });
  });
  if ($('#feePopVat')) $('#feePopVat').addEventListener('change', () => {
    $('#feeVat').checked = $('#feePopVat').checked;
    render();
    renderPop();
  });

  App.register('fee', {
    render() { syncBackBar(); loadSettings(); setMode(mode); },
    refresh() { syncBackBar(); render(); },
    prefill(c) { syncBackBar(); prefill(c); },
    openPop,
    closePop,
  });
})();
