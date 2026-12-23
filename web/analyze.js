// ─────────────────────────────────────────────────────────────
// 소통달력 메모 파서 (memo-core)
// 출처: Contacts-Calendar-Team-Studio v30 내장 calendar.html (v32 릴리스) 에서
//       로직을 한 글자도 바꾸지 않고 그대로 옮긴 것. 개선은 골든 테스트 통과 후에만.
// 사용: const { analyze } = require('./analyze');  analyze(text)
// 주의: analyze() 는 클라이언트 상태를 갖지 않는다(순수 함수). 아래 done/manual 은
//       dayOf/isDone 등 UI 헬퍼용 자리표시자이며, 서버 이식 시 SQLite 조회로 대체한다.
// ─────────────────────────────────────────────────────────────
'use strict';

const iso=d=>[d.getFullYear(),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-');
function date(y,m,d){let t=new Date(+y,+m-1,+d,12);return t.getMonth()===+m-1&&t.getDate()===+d?t:null}
function plus(d,n){let t=new Date(d);t.setDate(t.getDate()+n);return t}
function appointmentTime(text){
 const m=text.match(/(오전|오후)?\s*(\d{1,2})\s*(?::(\d{2})|시(?:\s*(반|\d{1,2}\s*분))?)(?!\s*(?:간|뒤))/);
 if(!m)return '';let hour=Number(m[2]),minute=Number(m[3]||(m[4]==='반'?30:parseInt(m[4])||0));
 if(minute>59||hour>23||m[1]&&(hour<1||hour>12))return '';
 if(m[1])hour=hour%12+(m[1]==='오후'?12:0);
 return String(hour).padStart(2,'0')+':'+String(minute).padStart(2,'0');
}
function callbackAfterStamp(tail,base){
 if(!base || !/소통\s*예정/.test(tail))return null;
 const m=tail.match(/(?:(20\d{2})\s*(?:년|[./-])\s*)?(\d{1,2})\s*(?:월|[./-])\s*(\d{1,2})(?:\s*일)?(?!\d)/);
 if(!m)return null;
 let year=m[1]?Number(m[1]):base.getFullYear();
 if(!m[1] && (+m[2]<base.getMonth()+1 || (+m[2]===base.getMonth()+1 && +m[3]<base.getDate())))year++;
 const target=date(year,m[2],m[3]);
 const clock=tail.replace(m[0],'').match(/(?:오전|오후)?\s*\d{1,2}(?::\d{2}|시(?:\s*\d{1,2}분)?)/);
 return {day:target?iso(target):'',time:clock?clock[0].trim():''};
}
function placeLink(value){
 const token=String(value||'').match(/(?:https?:\/\/[^\s<>"]+|(?:naver\.me|(?:map|m\.place|pcmap\.place)\.naver\.com)\/[^\s<>"]+)/i);
 if(!token)return '';
 try{let u=new URL(token[0].replace(/[),;]+$/,'').replace(/^(?!https?:\/\/)/i,'https://'));return /^(?:naver\.me|(?:[\w-]+\.)*naver\.com)$/i.test(u.hostname)&&!u.username&&!u.password?u.href:''}catch{return ''}
}
function monthlyCalls(records){
 const clients=new Map(),result={};
 for(const r of records){const phone=(r.manager||'').match(/01[016789][- ]?\d{3,4}[- ]?\d{4}/);const id=r.name.trim()+'|'+(phone?phone[0].replace(/\D/g,''):r.place||'');let c=clients.get(id);
 if(!c){c={name:r.name,id:r.id,manager:r.manager,place:r.place,events:[]};clients.set(id,c)}c.events.push(...r.events)}
 for(const c of clients.values()){let months={};const unique=new Set();for(const e of c.events.sort((a,b)=>a.day.localeCompare(b.day)||a.minutes-b.minutes)){
 let token=e.day+'|'+e.minutes+'|'+e.line;if(unique.has(token))continue;unique.add(token);
 if(e.result==='연결'){months={};continue}let m=e.day.slice(0,7);let g=months[m]||{count:0,absent:0,divert:0};g.count++;if(e.result==='부재')g.absent++;else g.divert++;g.last=e;months[m]=g}
 for(const [month,g] of Object.entries(months)){(result[month]??=[]).push({name:c.name,id:c.id,manager:c.manager,place:c.place,...g})}}
 for(const list of Object.values(result))list.sort((a,b)=>b.count-a.count||b.last.day.localeCompare(a.last.day)||b.last.minutes-a.last.minutes);
 return result;
}
function roomRate(line){
 const matches=[...line.matchAll(/(\d[\d,]*(?:\.\d+)?)\s*만\s*(?:(\d+)\s*천\s*)?원?(?![가-힣])|(\d[\d,]*(?:\.\d+)?)\s*만\s*원/g)];
 if(!matches.length)return originalRoomRate(line);
 const values=new Set();
 for(const m of matches){const prefix=line.slice(0,m.index).replace(/[-−]\s*$/,'');const label=prefix.match(/(평일|주말|비수기|성수기|공휴일)(?:가|요금)?\s*[:：]?\s*$/);
 values.add((label?label[1]+' ':'')+(m[1]||m[3])+'만'+(m[2]?m[2]+'천':'')+'원')}
 const original=originalRoomRate(line);
 if(original&&/\d[\d,]*\s*원/.test(original.replace(/\d[\d,.]*\s*만(?:\s*\d+천)?\s*원?/g,'')))return original.replace(/(\d[\d,.]*)\s*만(?:원)?(?!천)/g,'$1만원');
 return [...values].join(' / ');
}
function originalRoomRate(line){
 const text=line.replace(/^\s*[*▶•]\s*/,'').trim();
 const anchors=/객실\s*(?:가격|요금|단가|가(?=\s*[:：\d]))|숙박\s*(?:요금|가격|비용)|숙박비|1박(?:당|\s*기준)?|평일(?:가|요금)|주말(?:가|요금)/g;
 const money=/(?:\d+(?:\.\d+)?\s*만(?:\s*\d+천)?\s*원?|\d+(?:\.\d+)?\s*천\s*원|\d{1,3}(?:,\d{3})+(?:\s*원)?|\d{3,}\s*원)/;
 const match=text.match(anchors);if(!match)return '';
 const start=text.search(anchors),prefix=text.slice(0,start);
 if(/(?:추가|수수료|광고비|제안가|바비큐|바베큐|인원)\s*$/.test(prefix))return '';
 const part=text.slice(start).split(/추가\s*(?:요금|비용|인원)|바비큐|바베큐|수수료|광고비|예약창|숙박제공권/)[0];
 const first=money.exec(part);if(!first||first.index>32||/[-−]\s*$/.test(part.slice(0,first.index))||/할인|쿠폰|추가|제안/.test(part.slice(0,first.index)))return '';
 const span=new RegExp(money.source+'(?:\\s*(?:~|～|–|-)\\s*'+money.source+')?','g');const found=[...part.matchAll(span)];let end=first.index+first[0].length;for(const m of found){if(m.index>end&&!/^[\s,·/()]*(?:(?:평일|주말|성수기|비수기|공휴일)(?:가|요금)?[\s:：]*)?$/.test(part.slice(end,m.index)))break;end=m.index+m[0].length}
 return part.slice(0,end).trim();
}
function announcementHeader(line) {
 const match=line.match(/^[★☆*\s]*(?:(\d{4}|\d{2})\s*[.\/-]\s*)?(\d{1,2})\s*[.\/-]\s*(\d{1,2})\s*\.?\s*발표/);
 if(!match)return null;
 const [,year,month,day]=match;
 return {year:year ? (year.length===2 ? 2000+Number(year) : Number(year)) : null,month,day};
}

function resolveAnnouncement(header,reference) {
 if(!header)return null;
 const {year,month,day}=header;
 if(year)return date(year,month,day);
 if(!reference)return date(new Date().getFullYear(),month,day);
 const y=reference.getFullYear();
 return [y,y-1,y+1].map(candidate=>date(candidate,month,day)).filter(Boolean)
  .sort((a,b)=>Math.abs(a-reference)-Math.abs(b-reference))[0]||null;
}

function announcementGroups(rows) {
 const groups=new Map();
 const seen=new Set();
 for(const row of rows){
  if(row.kind!=='announcement')continue;
  const day=row.announcedOn||row.line.match(/^(\d{4}-\d{2}-\d{2}) 발표 → /)?.[1];
  if(!day)continue;
  const identity=JSON.stringify([day,clientKey(row)]);
  if(seen.has(identity))continue;
  seen.add(identity);
  if(!groups.has(day))groups.set(day,[]);
  groups.get(day).push(row);
 }
 return groups;
}

function analyze(text){
 const full=/(20\d\d)[./-](\d{1,2})[./-](\d{1,2})/;
 const clock=/(오전|오후)?\s*(\d{1,2})(?::(\d{2})|시(?:\s*(\d{1,2})분)?)/;
 const stamp=/^\s*(?:(?:오전|오후)\s*\d{1,2}:\d{2}\s+20\d\d[./-]\d{1,2}[./-]\d{1,2}|20\d\d[./-]\d{1,2}[./-]\d{1,2}\s+(?:(?:오전|오후)\s*)?\d{1,2}:\d{2})/;
 let rows=[],name='',base=null,last=null,id='',blocks=0;
 let pending=null,activeHeader=null,announcementReference=null,announced=null,announcementDone=false,previous=null,finished=[];
 function announcementDay(){let d=announced;for(let n=3;n;){d=plus(d,1);if(d.getDay()!==0&&d.getDay()!==6)n--}return iso(d)}
 function complete(on,calendarDay){
  const ann=announced&&!announcementDone?announcementDay():null;
  if(calendarDay){
   const booked=last?.day===calendarDay?last:previous?.day===calendarDay?previous:null;
   if(booked){
    finished.push({...booked,memoDone:true});
    if(booked===last)last=null;
    if(booked===previous)previous=null;
   }else if(ann===calendarDay)announcementDone=true;
   return;
  }
  const callback=last||previous;
  if(callback && (!ann || !callback.day || callback.day<=on || ann>on)){
   finished.push({...callback,memoDone:true});if(callback===last)last=null;previous=null;
  }else if(ann){announcementDone=true}
 }
 let manager="",place="",awaitUrl=false,rateLines=[],address='',demographic='';
 let events=[], records=[], recent=null,initial='',initialDay='',initialTime='',notes={},clients={},history=[],phone='',decision=null,excluded=null,kStart='',registeredOn='',kSent={};
 function finish(){
 if(name){
 const key=JSON.stringify([name,id||name,manager]);
 const client=clients[key]||(clients[key]={name,id:id||name,manager,place,phone,history:[]});
 if(demographic)client.demographic=demographic;if(address)client.address=address;client.rateLines=[...new Set([...(client.rateLines||[]),...rateLines])];if(registeredOn)client.registeredOn=registeredOn;
 if(registeredOn||(!client.registeredOn&&kStart))client.kStart=registeredOn||kStart;client.kSent=Object.assign(client.kSent||{},kSent);if(decision!==null)client.decision=decision;if(excluded!==null)client.excluded=excluded;
 if(initial){const order=initialTime?`${initialDay} ${initialTime}`:initialDay;history.push({order,day:initialDay,time:initialTime,text:initial,sourceLine:initialLine,initial:true});}
 client.history.push(...history);client.history.sort((a,b)=>b.order.localeCompare(a.order));
 }
 rateLines=[];address='';demographic='';history=[];phone='';decision=null;excluded=null;kStart='';registeredOn='';kSent={};
 const note=recent|| (initial?{day:initialDay,time:initialTime,text:initial}:null);
 if(name&&note)notes[JSON.stringify([name,id||name,manager])]=note;
 recent=null;initial='';initialDay='';initialTime='';
 if(name&&events.length)records.push({name,id:id||name,manager,place,events});events=[];

  if(name&&announced){
   let due=announced;
   for(let remaining=3;remaining>0;){due=plus(due,1);if(due.getDay()!==0&&due.getDay()!==6)remaining--}
   rows.push({name,manager,place,id:id||name,day:iso(due),time:'',line:iso(announced)+' 발표 → '+iso(due)+' 전화 · 주말 제외 3일',kind:'announcement',announcedOn:iso(announced),memoDone:announcementDone});
  }
  for(const row of finished)rows.push({...row,name,manager,place,id:id||name});finished=[];announcementDone=false;previous=null;activeHeader=null;announcementReference=null;announced=null;if(last&&name)rows.push({...last,name,manager,place,id:id||name});last=null;base=null;id='';name='';manager='';place='';awaitUrl=false}
 var sourceLine=-1,initialLine=-1;for(const original of text.split(/\r?\n/)){sourceLine++;
  let line=original.trim(),match=line.match(/^\*?\s*업체명(?:\s*\(상호\))?\s*[:：]\s*(.+)/);
  if(match){finish();activeHeader=pending;announced=resolveAnnouncement(activeHeader,null);pending=null;name=(match[1].match(/^\(([^)]+)\)/)||match)[1].trim();const meta=match[1].match(/[,(，]\s*(20\d{2})[./-](\d{1,2})[./-](\d{1,2})\s*[)）]\s*$/);
 if(meta){const registered=date(meta[1],meta[2],meta[3]);if(registered){kStart=iso(registered);announcementReference=registered;announced=resolveAnnouncement(activeHeader,registered)}}blocks++;continue}
  const header=announcementHeader(line);
  if(header || (line.includes('★')&&line.includes('발표'))){finish();pending=header;continue}
  if(!name||!line)continue;
 const profile=line.match(/^[*▶▷•·\-\s]*(?:연령(?:대)?|나이)\s*(?:(?:및|과|[&/·,])\s*)?성별\s*[:：]\s*(.*)$/);
 if(profile){demographic=profile[1].trim();continue}
 if(/^\d{1,2}(?:\s*[~～-]\s*\d{1,2})?대\s*[,/·]?\s*(?:남|여)(?:성|자)?$/.test(line)){demographic=line;continue}
 const location=line.match(/^[*▶▷•·\-\s]*(?:(?:업체|매장)\s*)?주소\s*[:：]\s*(.*)$/);
 if(location){address=location[1].trim();continue}
 const rate=roomRate(line);if(rate)rateLines.push(rate);
 const preference=line.replace(stamp,'').replace(calendarCallDateMarker,'').trim();const startMatch=preference.match(/^\*?\s*신규\s*등록일\s*[:：]\s*(\d{4})[./-](\d{1,2})[./-](\d{1,2})$/);
 if(startMatch){const d=date(...startMatch.slice(1));if(d){registeredOn=iso(d);announcementReference=d;announced=resolveAnnouncement(activeHeader,d)}continue}
 const delivery=preference.match(/^카톡 발송 (완료|취소) (\d{4}-\d{2}-\d{2})$/);
 if(delivery){kSent[delivery[2]]=delivery[1]==='완료';continue}
 if(preference==='추천에서 제외'||preference==='추천 복원'){excluded=preference==='추천에서 제외';continue}
 const flag=preference.match(/^[*★☆•·\-\s]*결정\s*업체(?:\s*[:：]?\s*(등록|해제))?$/);
 if(flag){decision=flag[1]!=='해제';continue}
 if(/^\*?\s*매장\s*연락처\s*[:：]/.test(line))phone=line.split(/[:：]/).pop().trim();
  if(awaitUrl&&line){awaitUrl=false;let link=placeLink(line);if(link){place=link;continue}}
  const person=line.match(/^\*?\s*담당자\s*(?:\(\s*대표\s*\))?\s*(?:정보)?\s*[:：]\s*(.*)$/);
  if(person){manager=person[1].trim();continue}
  if(/^\*?\s*플레이스\s*URL/i.test(line)){id=(line.match(/https?:\/\/\S+/)||[])[0]||'';place=placeLink(line);awaitUrl=!place;continue}
  let dm=line.match(full),dt=dm&&date(dm[1],dm[2],dm[3]);
  if(activeHeader&&!activeHeader.year&&dt&&!announcementReference&&(/^\*.*통화시간/.test(line)||stamp.test(line))){
   announcementReference=dt;
   announced=resolveAnnouncement(activeHeader,dt);
  }
  const firstNote=line.match(/^\*?\s*통화내용\s*[:：]\s*(.+)/);
 if(firstNote){initialLine=sourceLine;initial=firstNote[1];continue}
 if(/^\*.*통화시간/.test(line)){if(dt){base=dt;initialDay=iso(dt);const t=line.match(clock);if(t){let h=Number(t[2]);if(t[1])h=(h%12)+(t[1]==='오후'?12:0);initialTime=String(h).padStart(2,'0')+':'+String(t[3]||t[4]||0).padStart(2,'0');}else initialTime='';}continue}
  const logged=line.match(stamp);
  const calendarDay=logged?line.match(calendarCallDateMarker)?.[1]:undefined;
  if(calendarDay)line=line.replace(calendarCallDateMarker,'');
  const outcome=logged?line.slice(logged[0].length).trim():line;
  const outcomeDate=logged?dt:base;
  if(logged&&dt&&outcome){const t=logged[0].match(clock);let h=Number(t[2]);if(t[1])h=h%12+(t[1]==='오후'?12:0);
   const hhmm=String(h).padStart(2,'0')+':'+String(t[3]||0).padStart(2,'0');
   const order=iso(dt)+' '+hhmm;
   history.push({sourceLine,order,day:iso(dt),time:hhmm,text:outcome,...(calendarDay?{calendarDay}:{})});if(!recent||order>=recent.order)recent={order,day:iso(dt),time:hhmm,text:outcome};
  }
  if(outcomeDate && (logged || /^(?:소통\s*완료|통화\s*완료|부재(?:중)?|전화\s*돌림)$/.test(outcome))){
   const markers=[...outcome.matchAll(/부재(?:중)?|전화(?:를)?\s*돌림|전화\s*안\s*받음|전화를\s*안\s*받음|소통\s*완료|통화\s*(?:완료|성공)|인폼\s*(?:풀\s*)?진행|상담\s*완료/g)].filter(m=>!/^\s*(?:시(?:\s|$)|예정|아님|아니|여부|하면|일\s*경우)/.test(outcome.slice(m.index+m[0].length)));
   const lastMark=markers.at(-1);
   if(lastMark){const tag=lastMark[0],result=/부재|돌림|안\s*받음/.test(tag)?(/돌림/.test(tag)?'전화돌림':'부재'):'연결';
    const t=logged?logged[0].match(clock):null;let minutes=t?Number(t[2])*60+Number(t[3]||0):1439;
    if(t&&t[1])minutes=(Number(t[2])%12+(t[1]==='오후'?12:0))*60+Number(t[3]||0);
    events.push({day:iso(outcomeDate),minutes,result,line});
   }
  }
  if(outcome==='다시 전화 필요 해제')continue;
  let explicit=/소통\s*예정/.test(line),prefix=line.match(stamp);
  const marker=/(?:^|[\s/,:;()\-])소통\s*완료(?=$|[\s/,.!;()\-])/.test(line)&&!/(미\s*완료|소통\s*완료\s*(?:예정|아님|여부|취소))/.test(line);
  if(marker){complete(iso((prefix&&dt)||new Date()),calendarDay);if(!explicit)continue}
  if(prefix&&dt){base=dt;if(!explicit&&!calendarDay&&!calendarCallIsAbsent(outcome)){if(last)previous=last;last=null}}
  const tail=prefix?line.slice(prefix[0].length).trim():line;
  const weekdayRe=/(?:^|[\s,(\[])([월화수목금토일])(?:요일|(?=\s*(?:오전|오후|아침|점심|저녁|밤|\d{1,2}\s*[:시]|이후|쯤)|에(?:\s|$)))/;
  const hasWeekday=weekdayRe.test(tail);
  const at=appointmentTime(tail);
  if(at&&/(?:재통|통화|전화|연락|소통)/.test(tail)&&!/(취소|거절|하지|안\s*함|미정|완료|했음|했어요|받음)/.test(tail)){
   const when=callbackAfterStamp(tail+' 소통예정',base);
   if(when?.day){last={day:when.day,time:at,line};continue}
   if(base&&!hasWeekday&&!/(?:요일|다음\s*주|나중|추후|\d+\s*일|전날|어제)/.test(tail)){
    last={day:iso(plus(base,/모레/.test(tail)?2:/내일/.test(tail)?1:0)),time:at,line};continue}
  }
  const scheduled=(prefix || /월/.test(tail))?callbackAfterStamp(tail,base):null;
  if(scheduled){last={...scheduled,line};continue}
  let body=tail;
  const weekdayIntent=hasWeekday&&(/(재통|연락|통화|미팅|전화|상담|다시|가능|예정)/.test(body)||/(오전|오후|아침|점심|저녁|\d{1,2}\s*[:시])/.test(body))&&!/(휴무|쉬는|바쁨|불가|안\s*됨|안\s*함|완료|했음|했어요|거절|취소)/.test(body);
  if(!explicit && !weekdayIntent && (!/(재통|연락|통화|미팅|전화)/.test(body)||!/(내일|모레|요일|다음\s*주|\d+\s*(?:일|시|분\s*뒤)|예정|나중에|추후)/.test(body)))continue;
  let target=null,tm=body.match(clock),weekday=body.match(weekdayRe);
  if(explicit&&dt)target=dt;
  else if(base){
   if(/다다음\s*주/.test(body))target=null;
   else if(/모레|내일/.test(body))target=plus(base,body.includes('모레')?2:1);
   else if(weekday){let w="일월화수목금토".indexOf(weekday[1]);let shift=/다음\s*주/.test(body)?7-(base.getDay()+6)%7+(w+6)%7:(w-base.getDay()+7)%7||7;target=plus(base,shift)}
   else if(body.match(/(\d{1,2})일/)){let day=+RegExp.$1;let m=new Date(base.getFullYear(),base.getMonth()+(day<base.getDate()?1:0),1);target=date(m.getFullYear(),m.getMonth()+1,day)}
   else if(tm&&prefix&&!/다음\s*주/.test(body))target=base;
  }
  if(/필요하면|연락하겠다|연락주겠다|연락드리겠다|쯤에|거절|연락하지/.test(body))target=null;
  let time=tm?tm[0].trim():'';
  last={day:target?iso(target):'',time,line};
 }
 finish();return {rows,blocks,notes,clients,version:2,unreached:monthlyCalls(records)}
}
function clientKey(r){return JSON.stringify([r.name,r.id||r.name,r.manager||''])}
function key(r){return JSON.stringify([r.id,r.name,r.line,r.day])}
function manualCallChecked(r,day=iso(new Date())){
 const id=key(r);
 return !!done[id]&&done['work-date:'+id]===day;
}
function setManualCallChecked(r,value,day=iso(new Date())){
 const id=key(r);
 done[id]=value;
 done['work-date:'+id]=value?day:'';
}
function isDone(r){return !!r.memoDone||manualCallChecked(r)}
function dayOf(r){return manual[key(r)]||r.day}
function signal(c){
 if(c.decision===true||c.decision===false)return null;
 for(const h of c.history||[]){
  const t=h.text.replace(/\s+/g,'');
  if(/거절|관심없|진행안|진행불가|진행어렵|보류|연락금지|연락하지|계약완료|결제완료|의향없|생각없|의사없|안하겠|안할|계약안/.test(t))return null;
  if(/(?:대표|사장|고객).{0,5}(?:에게|께).{0,8}(?:제안|안내)|문의유도|요청유도|요청예정/.test(t))continue;
  const rules=[['계약·결제 의사 표현',/계약서.{0,5}(?:요청|달라|보내달)|(?:결제|입금)(?:하겠|예정|하기로)|진행(?:하기로|하겠|의사있|희망)/],['구체적인 조건 문의',/(?:견적서?|계약기간|결제방법|금액|가격|비용).{0,3}(?:문의|질문|요청|물어|궁금)/],['상의 후 회신 약속',/(?:상의|논의).{0,14}(?:회신|연락주|연락하기로|답변주|결정하기로)/]];
  for(const [reason,pattern] of rules)if(pattern.test(t))return {reason,h};
 }
 return null
}
function mobile(c){for(const v of [c.manager,c.phone]){const m=String(v||'').match(/(?:^|[^\d])(01[016789])[-.\s]?(\d{3,4})[-.\s]?(\d{4})(?!\d)/);if(m)return m.slice(1).join('-')}return ''}
const calendarCallDateMarker = / \[통화 대상일 (\d{4}-\d{2}-\d{2})\]$/;
function calendarCallIsAbsent(text){
 const match=String(text||'').trim().match(/^(?:부재(?:\s*중)?|(?:전화(?:를)?\s*)?안\s*받음)(?=$|[\s·,./!?()–—-])/);
 return !!match&&!/^\s*(?:시(?:\s|$)|예정|아님|아니|여부|하면|일\s*경우)/.test(text.trim().slice(match[0].length));
}

function calendarCallHidden(row,day){
 const client=(typeof data!=='undefined'&&data&&data.clients?data.clients[clientKey(row)]:null)||row;
 let count=0;
 return (client.history||[]).some(note=>(note.calendarDay||note.day)===day&&calendarCallIsAbsent(note.text)&&++count===2);
}

function countCallRecords(clients,day){
 let count=0;
 for(const client of Object.values(clients||{})){
  for(const item of client.history||[]){
   if(item.initial||item.day!==day)continue;
   const text=String(item.text||'').trim();
   if(!text||text==='다시 전화 필요 해제')continue;
   if(/^(?:\d{4}년 \d{1,2}월 \d{1,2}일|\d{4}-\d{2}-\d{2}) 소통\s*예정$/.test(text))continue;
   if(/^(?:오늘|내일|\d{4}-\d{2}-\d{2}) \d{1,2}:\d{2} 재통 예정$/.test(text))continue;
   count++;
  }
 }
 return count;
}
const defaultCallGoal=60,callGoalKey=day=>'bonjil:call-goal:'+day;
let lastCallGoal=null;

// ── UI 상태 자리표시자(파서 자체는 사용하지 않음)
const manual = {};
const done = {};


const MemoCoreAPI = { analyze, announcementHeader, resolveAnnouncement, appointmentTime, callbackAfterStamp,
  placeLink, roomRate, originalRoomRate, monthlyCalls, announcementGroups, countCallRecords,
  clientKey, key, dayOf, isDone, signal, mobile, calendarCallIsAbsent, calendarCallHidden, iso };
// 원본(Node)과 브라우저(SPA) 모두에서 같은 파서를 쓴다. 로직은 위와 동일하다.
if (typeof module !== 'undefined' && module.exports) module.exports = MemoCoreAPI;
if (typeof window !== 'undefined') window.MemoCore = MemoCoreAPI;
