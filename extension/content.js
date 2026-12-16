(function () {
  if (window.__BONZIL_APPLY_SETUP) return;

  function sleep(ms) { return new Promise((r) => setTimeout(r, ms)); }

  function setNativeValue(el, value) {
    if (!el) return false;
    const proto = el.tagName === 'TEXTAREA'
      ? window.HTMLTextAreaElement.prototype
      : window.HTMLInputElement.prototype;
    const setter = Object.getOwnPropertyDescriptor(proto, 'value')?.set;
    el.focus();
    if (setter) setter.call(el, value);
    else el.value = value;
    el.dispatchEvent(new Event('input', { bubbles: true }));
    el.dispatchEvent(new Event('change', { bubbles: true }));
    el.dispatchEvent(new Event('blur', { bubbles: true }));
    return true;
  }

  function findSectionContainer(labelText) {
    const all = Array.from(document.querySelectorAll('label, h2, h3, h4, strong, p, div, span'));
    for (const el of all) {
      if (el.children.length > 3) continue;
      const t = (el.textContent || '').replace(/\s+/g, ' ').trim();
      if (t.includes(labelText) && t.length < 60) {
        let p = el.parentElement;
        for (let i = 0; i < 4 && p; i++) {
          if (p.querySelector('textarea, input, button')) return p;
          p = p.parentElement;
        }
      }
    }
    return null;
  }

  function clickButtonByText(text, root) {
    const btns = Array.from((root || document).querySelectorAll('button, a, label'));
    const target = btns.find((b) => (b.textContent || '').replace(/\s+/g, ' ').trim() === text);
    if (target) { target.click(); return true; }
    return false;
  }

  async function applyBasic(b) {
    const done = [];
    // 1. 상세설명
    if (b.description) {
      const box = findSectionContainer('상세설명');
      const ta = (box && box.querySelector('textarea')) || document.querySelectorAll('textarea')[0];
      if (ta && setNativeValue(ta, b.description)) done.push(`상세설명(${b.description.length}자)`);
    }
    // 2. 찾아오는 길
    if (b.directions) {
      const box = findSectionContainer('찾아오는 길');
      const tas = Array.from(document.querySelectorAll('textarea'));
      const ta = (box && box.querySelector('textarea')) || tas[1];
      if (ta && setNativeValue(ta, b.directions)) done.push(`찾아오는길(${b.directions.length}자)`);
    }
    // 3. 대표키워드 (최대 5개)
    if (Array.isArray(b.keywords) && b.keywords.length) {
      const box = findSectionContainer('대표키워드');
      const kwInput = (box && box.querySelector('input[type="text"], input:not([type])'))
        || document.querySelector('input[placeholder*="짜장면"], input[placeholder*="키워드"]');
      const addBtn = box && Array.from(box.querySelectorAll('button')).find((x) => (x.textContent || '').trim() === '추가');
      if (kwInput) {
        let added = 0;
        const existing = (box ? box.textContent : '') || '';
        for (const kw of b.keywords.slice(0, 5)) {
          const clean = String(kw).replace(/\s+/g, '').trim();
          if (!clean || existing.includes(clean)) continue;
          setNativeValue(kwInput, clean);
          await sleep(120);
          if (addBtn && !addBtn.disabled) {
            addBtn.click();
          } else {
            kwInput.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', code: 'Enter', keyCode: 13, bubbles: true }));
          }
          added++;
          await sleep(180);
        }
        done.push(`대표키워드 ${added}건 추가 시도`);
      }
    }
    return { summary: done.length ? '기본정보 입력 완료:\n- ' + done.join('\n- ') : '입력 가능한 기본정보 칸을 찾지 못했습니다.' };
  }

  async function applyAdditional(a) {
    const done = [];
    // 1. 부가서비스 선택
    if (Array.isArray(a.facilities) && a.facilities.length) {
      const openBtn = Array.from(document.querySelectorAll('button')).find((b) => (b.textContent || '').includes('부가서비스 선택'));
      if (openBtn) {
        openBtn.click();
        await sleep(350);
      }
      let picked = 0;
      const allBtns = Array.from(document.querySelectorAll('button, label, span'));
      for (const fac of a.facilities) {
        const hit = allBtns.find((el) => (el.textContent || '').trim() === fac && el.offsetParent !== null);
        if (hit) {
          hit.click();
          picked++;
          await sleep(40);
        }
      }
      if (picked) done.push(`부가서비스 ${picked}개 선택`);
    }
    // 2. 주차 가능/무료 등
    if (a.parking_available) {
      const box = findSectionContainer('주차가 가능한가요');
      if (box && clickButtonByText(a.parking_available, box)) done.push(`주차: ${a.parking_available}`);
    }
    if (a.parking_fee) {
      const box = findSectionContainer('주차가 가능한가요');
      if (box && clickButtonByText(a.parking_fee, box)) done.push(`주차요금: ${a.parking_fee}`);
    }
    if (a.valet) {
      const box = findSectionContainer('발렛파킹');
      if (box && clickButtonByText(a.valet, box)) done.push(`발렛: ${a.valet}`);
    }
    if (a.nearby_parking) {
      const box = findSectionContainer('인근 대체 주차장');
      if (box && clickButtonByText(a.nearby_parking, box)) done.push(`대체주차: ${a.nearby_parking}`);
    }
    // 3. 주차 상세 안내
    if (a.parking_detail) {
      const box = findSectionContainer('주차 위치 등 상세 안내');
      const ta = (box && box.querySelector('textarea')) || document.querySelector('textarea');
      if (ta && setNativeValue(ta, a.parking_detail)) done.push(`주차안내(${a.parking_detail.length}자)`);
    }
    return { summary: done.length ? '부가정보 입력 완료:\n- ' + done.join('\n- ') : '부가정보 입력 칸을 찾지 못했습니다.' };
  }

  async function applyRoom(r) {
    const done = [];
    const tas = Array.from(document.querySelectorAll('textarea'));
    if (r.peak_season_note) {
      const box = findSectionContainer('준성수기');
      const ta = (box && box.querySelector('textarea')) || tas[0];
      if (ta && setNativeValue(ta, r.peak_season_note)) done.push(`성수기 요금(${r.peak_season_note.length}자)`);
    }
    if (r.extra_fee_note) {
      const box = findSectionContainer('추가요금');
      const ta = (box && box.querySelector('textarea')) || tas[1];
      if (ta && setNativeValue(ta, r.extra_fee_note)) done.push(`추가요금(${r.extra_fee_note.length}자)`);
    }
    return { summary: done.length ? '객실정보 입력 완료:\n- ' + done.join('\n- ') + '\n(입·퇴실 시간과 개별 객실은 확인 후 저장해 주세요)' : '객실정보 입력 칸을 찾지 못했습니다.' };
  }

  async function applyHoliday(h) {
    const txt = h.has_holiday ? '휴무일이 있어요' : '휴무일이 없어요';
    const ok = clickButtonByText(txt);
    return { summary: ok ? `휴무일 [${txt}] 선택 완료` : '휴무일 버튼을 찾지 못했습니다.' };
  }

  async function applyAi(ai) {
    const done = [];
    if (ai.micro_review_pick) {
      const editBtn = Array.from(document.querySelectorAll('button')).find((b) => (b.textContent || '').trim() === '수정하기');
      if (editBtn) {
        editBtn.click();
        await sleep(300);
        const inp = document.querySelector('input[type="text"], textarea');
        if (inp && setNativeValue(inp, ai.micro_review_pick)) done.push(`사장님 pick: ${ai.micro_review_pick}`);
      }
    }
    return { summary: done.length ? 'AI 정보 입력 완료:\n- ' + done.join('\n- ') : '노출 토글 상태 확인 후 저장해 주세요.' };
  }

  async function applyBookingReq(br) {
    const done = [];
    if (br.etc_request_on) {
      const box = findSectionContainer('기타 요청사항');
      const lbl = box && Array.from(box.querySelectorAll('label, span')).find((e) => (e.textContent || '').includes('요청사항 입력란을 노출'));
      if (lbl) { lbl.click(); done.push('기타 요청사항 노출 ON'); }
    }
    if (br.visitor_info_on) {
      const box = findSectionContainer('방문자 정보');
      const lbl = box && Array.from(box.querySelectorAll('label, span')).find((e) => (e.textContent || '').includes('방문자 정보 입력란을 노출'));
      if (lbl) { lbl.click(); done.push('방문자 정보 노출 ON'); }
    }
    return { summary: done.length ? '예약자 정보 요청 설정 완료:\n- ' + done.join('\n- ') + '\n(질문 항목은 [+ 질문 추가]로 붙여넣기 하세요)' : '예약자 정보 설정 칸을 찾지 못했습니다.' };
  }

  window.__BONZIL_APPLY_SETUP = async function (section, plan) {
    if (!plan) return { summary: '세팅안 데이터가 없습니다.' };
    if (section === 'basic') return applyBasic(plan.basic || {});
    if (section === 'additional') return applyAdditional(plan.additional || {});
    if (section === 'room') return applyRoom(plan.room || {});
    if (section === 'holiday') return applyHoliday(plan.holiday || {});
    if (section === 'ai') return applyAi(plan.ai || {});
    if (section === 'booking_request') return applyBookingReq(plan.booking_request || {});
    return { summary: '지원하지 않는 섹션입니다: ' + section };
  };
})();
