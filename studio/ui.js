(()=>{
'use strict';
const el=id=>document.getElementById('st-'+id), panel=document.getElementById('studio');
const esc=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const n=x=>Number(x).toLocaleString('en-US',{maximumSignificantDigits:8});
const num=x=>'<bdi class="st-n">'+n(x)+'</bdi>';
const field=(id,label,value,min=0,max='any')=>'<label>'+label+'<input type="number" step="any" id="st-'+id+'" min="'+min+'" '+(max==='any'?'':'max="'+max+'"')+' value="'+value+'"></label>';
function val(id){const input=el(id);if(input.value===''||!Number.isFinite(input.valueAsNumber)||input.valueAsNumber<Number(input.min)||(input.max&&input.valueAsNumber>Number(input.max)))throw Error('مقدار «'+input.parentElement.textContent+'» معتبر نیست.');return input.valueAsNumber;}
const btn=(cmd,label)=>'<button data-cmd="'+cmd+'">'+label+'</button>';
const row=(title,body)=>'<div class="st-row"><strong>'+title+'</strong>'+body+'</div>';
const storeKey='tajdara.studio.v1';
const defaults={balance:1000,risk_pct:1,fee_pct:.1,slip_pct:.05,max_total_risk:3,max_same_dir:3,max_daily_loss:3,max_consec_losses:3,pause_hours:6,be_after_tp1:true};
function read(){return JSON.parse(localStorage.getItem(storeKey)||'{}');}
function patch(delta){localStorage.setItem(storeKey,JSON.stringify({...read(),...delta}));}
let worker,seq=0,mode='scan',busy=false;
setInterval(()=>{if(panel.open&&!document.hidden&&!busy&&mode==='scan'&&el('auto')?.checked)panel.querySelector('[data-cmd=scan]')?.click();},120000);
const pending=new Map();
function stopEngine(){worker?.terminate();worker=null;for(const p of pending.values())p.reject(Error('محاسبه متوقف شد.'));pending.clear();}
function compute(task,payload){
 if(task!=='terminal'&&!panel.open)throw Error('میز معامله بسته شد.');
 if(!worker){worker=new Worker('./studio/runner.js');worker.onmessage=({data})=>{const p=pending.get(data.id);if(!p)return;pending.delete(data.id);data.error?p.reject(Error(data.error)):p.resolve(data.value);};worker.onerror=stopEngine;}
 return new Promise((resolve,reject)=>{const id=++seq;pending.set(id,{resolve,reject});worker.postMessage({id,task,payload});});
}
function markets(){return watchMarkets();}
function selection(){const x=markets()[Number(el('market').value)];if(!x)throw Error('یک بازار دارای کندل به فهرست Markets اضافه کن.');return x;}
function marketName(x){return esc(x.symbol)+' · '+esc(x.venue);}
async function history(x,tf,count,min=55){
 let timer;
 try{
 const raw=await Promise.race([candles(x.venue,x.symbol,tf,count),new Promise((_,reject)=>{timer=setTimeout(()=>reject(Error('دریافت کندل طول کشید.')),18000);})]);
 const unique=new Map();
 for(const b of settled(raw||[],tf))if([b.o,b.h,b.l,b.c].every(v=>Number.isFinite(v)&&v>0)&&b.h>=Math.max(b.c,b.o)&&b.l<=Math.min(b.c,b.o))unique.set(b.t,b);
 const bars=[...unique.values()].sort((a,b)=>a.t-b.t);
 if(bars.length<min)throw Error('کندل بستهٔ کافی برای '+x.symbol+' در '+x.venue+' دریافت نشد.');
 return bars;
 }finally{clearTimeout(timer);}
}
async function frames(x,tf,count){const higher={'15m':'1h','1h':'4h','4h':'1d'}[tf];
 const [low,high]=await Promise.all([history(x,tf,count,count>300?260:60),history(x,higher,300,60)]);return {[tf]:low,[higher]:high};}
function options(){const params={min_conf:val('conf'),require_sweep:el('sweep').checked};if(mode==='backtest')Object.assign(params,{risk_pct:val('risk'),fee_pct:val('fee'),slip_pct:val('slip')});return params;}
function risk(){return {...defaults,...read().risk};}
function render(){
 el('status').textContent='';el('result').innerHTML='';
 panel.querySelectorAll('[data-mode]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.mode===mode)));
 const r=risk();
 if(mode==='backtest'||mode==='scan'){
 el('content').innerHTML='<h3>'+(mode==='scan'?'اسکن چندتایم‌فریمی واچ‌لیست':'بک‌تست روی کندل‌های بسته')+'</h3><div class="st-grid">'+field('conf','حداقل امتیاز سیگنال',60,0,95)+(mode==='backtest'?field('risk','ریسک هر معامله (%)',r.risk_pct,.01,100)+field('fee','کارمزد هر سمت (%)',r.fee_pct,0,10)+field('slip','لغزش خروج (%)',r.slip_pct,0,10):'')+'</div><label><input id="st-sweep" style="width:auto;min-height:0" type="checkbox"> الزام تأیید نقدینگی</label><div class="st-actions">'+(mode==='scan'?btn('single','تحلیل بازار انتخابی')+btn('scan','اسکن واچ‌لیست'):btn('backtest','اجرای بک‌تست'))+'</div>'+(mode==='scan'?'<label><input id="st-auto" style="width:auto;min-height:0" type="checkbox"> تکرار اسکن هر 2 دقیقه تا وقتی این صفحه باز است</label>':'');return;}
 if(mode==='coach'){const s=read().session;
 el('content').innerHTML='<h3>تمرین کندل‌به‌کندل</h3><select id="st-lesson"><option>ساختار و شکست</option><option>سایه و نقدینگی</option><option>ورود و ابطال</option></select>'+btn('coachStart','تمرین جدید');if(s)drawLesson(s);return;}
 el('content').innerHTML='<h3>حساب آزمایشی</h3><p>واحد حساب USDT است. ورود دمو با کلوز آخرین کندل بسته ثبت می‌شود. برای اعمال حد ضرر و اهداف، «به‌روزرسانی معاملات» را بزن.</p><details><summary>تنظیمات ریسک</summary><div class="st-grid">'+field('balance','سرمایهٔ اولیه (USDT)',r.balance,1)+field('risk_pct','ریسک معامله (%)',r.risk_pct,.01,100)+field('max_total_risk','سقف ریسک هم‌زمان (%)',r.max_total_risk,.01,100)+field('max_same_dir','سقف معاملات هم‌جهت',r.max_same_dir,1,100)+field('max_daily_loss','سقف زیان روزانه (%)',r.max_daily_loss,.01,100)+field('fee_pct','کارمزد (%)',r.fee_pct,0,10)+field('slip_pct','لغزش (%)',r.slip_pct,0,10)+'</div>'+btn('riskSave','ذخیرهٔ تنظیمات')+'</details><div class="st-grid"><label>جهت<select id="st-dir"><option>LONG</option><option>SHORT</option></select></label>'+field('stop','حد ضرر','',.000000000001)+field('target','هدف سود','',.000000000001)+'</div><div class="st-actions">'+btn('paperOpen','ثبت معاملهٔ دمو')+btn('paperUpdate','به‌روزرسانی معاملات')+'</div>';drawBook(read().book);
}
function stats(s){return 'تعداد '+num(s.n)+' · نرخ برد '+num(s.win_rate)+'% · جمع '+num(s.total_r)+' R · افت بیشینه '+num(s.max_dd_r)+' R';}
function drawBook(book){el('result').innerHTML=book?row('عملکرد بسته‌شده',stats(book.stats))+
 book.rows.slice(-30).reverse().map(r=>row(esc(r.symbol)+' · '+esc(r.side), 'ورود '+num(r.entry)+' · '+(r.status==='closed'?'بسته · '+num(r.r)+' R':'باز · حد ضرر '+num(r.sl)+' · هدف '+num(JSON.parse(r.tps)[0])))).join(''):'هنوز معاملهٔ دمو ثبت نشده است.';}
function drawLesson(s){
 const bar=s.bars[s.cursor];
 const lessonText=['بسته‌شدن قیمت آن‌سوی سقف یا کف 20 کندل قبل را بررسی کن.','سایه را با محل بسته‌شدن مقایسه کن. کدام سطح دوباره پس گرفته شده؟','برای خرید، ابطال زیر کف کندل تصمیم و برای فروش بالای سقف آن را بررسی کن.'][s.lesson];
 el('result').innerHTML=row(esc(s.symbol)+' · '+esc(s.tf),lessonText)+'<canvas id="st-chart" width="800" height="290"></canvas><output id="st-ohlc"></output>'+
 (s.phase==='choose'?'<div class="st-grid">'+field('level','سطح مرجع','',.000000000001)+'<label>رفتار قیمت<select id="st-answer"><option>شکست با کلوز</option><option>عبور سایه و بازگشت</option><option>بدون عبور</option></select></label><label>تصمیم<select id="st-side"><option>صبر</option><option>خرید</option><option>فروش</option></select></label>'+field('entry','ورود',bar.close)+field('stop','ابطال',0)+field('target','هدف',0)+'</div><label>دلیل تصمیم<input id="st-note" maxlength="300"></label>'+btn('coachCommit','ثبت تصمیم'):
 row(esc(s.why),'امتیاز '+num(s.score)+'/2 · نتیجه '+num(s.result)+' R · '+esc(s.last))+(s.phase==='done'?'پایان تمرین':btn('coachNext','کندل بعدی')+(s.phase==='open'?btn('half','ذخیرهٔ نصف سود / زیان')+btn('exit','خروج کامل'):'')))+
 '<details><summary>سابقهٔ تمرین‌ها</summary>'+((read().log||[]).slice().reverse().map(x=>row(esc(x.symbol),num(x.score)+'/2 · '+num(x.result)+' R')).join('')||'تمرین پایان‌یافته‌ای ثبت نشده است.')+'</details>';
 const chart=el('chart'),g=chart.getContext('2d'),bars=s.bars.slice(0,s.cursor+1),lo=Math.min(...bars.map(b=>b.low)),hi=Math.max(...bars.map(b=>b.high)),dx=chart.width/bars.length;
 const y=p=>12+(hi-p)/Math.max(hi-lo,1e-12)*260;
 bars.forEach((b,i)=>{const x=(i+.5)*dx;g.strokeStyle=g.fillStyle=b.close>=b.open?'#82d6ab':'#fa988c';g.beginPath();g.moveTo(x,y(b.high));g.lineTo(x,y(b.low));g.stroke();g.fillRect(x-dx*.3,Math.min(y(b.close),y(b.open)),dx*.6,Math.max(2,Math.abs(y(b.close)-y(b.open))));});
 function quote(b){el('ohlc').textContent='باز '+n(b.open)+' · بالا '+n(b.high)+' · پایین '+n(b.low)+' · بسته '+n(b.close);}quote(bar);
 chart.onpointerdown=chart.onpointermove=e=>{const rect=chart.getBoundingClientRect();const i=Math.floor((e.clientX-rect.left)/rect.width*bars.length);if(bars[i])quote(bars[i]);};
}
async function action(cmd){
 const tf=el('tf').value;
 if(['single','scan','backtest'].includes(cmd)){
  const params=options();el('result').innerHTML='';
  for(const x of (cmd==='scan'?markets():[selection()])){
   if(!panel.open)break;
   el('status').textContent='در حال بررسی '+x.symbol+' · '+x.venue;
   try{
    const data=await frames(x,tf,cmd==='backtest'?800:220);
    const out=await compute(cmd==='backtest'?'backtest':'signal',{frames:data,tf,symbol:x.symbol,params});
    if(cmd==='backtest'){
     el('result').innerHTML=row(marketName(x)+' · '+esc(tf),num(out.bars)+' کندل · دورهٔ گرم‌کردن 250 کندل')+row('کل دوره',stats(out.all))+row('بخش نخست (70%)',stats(out.is_))+row('خارج از نمونه (30%)',stats(out.oos))+
       '<details><summary>معاملات بک‌تست</summary>'+out.trades.map(t=>row(esc(t.side)+' · '+esc(new Date(t.t_signal).toLocaleString('fa-IR-u-nu-latn')), 'ورود '+num(t.entry)+' · ابطال '+num(t.sl)+' · نتیجه '+num(t.r)+' R')).join('')+'</details>';
    }else{
     const fresh=Object.entries(data).every(([t,rows])=>Date.now()-rows.at(-1).t<=2*tfMs(t)+60000);
     const valid=fresh&&out.valid&&out.confidence>=params.min_conf;
     el('result').insertAdjacentHTML(valid?'afterbegin':'beforeend',row(marketName(x),valid?(out.side==='LONG'?'موقعیت خرید':'موقعیت فروش')+' · '+esc(out.zone_type)+' · امتیاز '+num(out.confidence)+'<br>ورود '+num(out.entry)+' · ابطال '+num(out.sl)+'<br>اهداف '+out.tps.map(num).join(' / '):esc(!fresh?'دادهٔ تازه در دسترس نیست.':out.reason||'امتیاز کمتر از حد انتخابی است.')));
     const card=valid?el('result').firstElementChild:el('result').lastElementChild;const chartButton=document.createElement('button');chartButton.textContent='مشاهدهٔ نمودار';chartButton.onclick=()=>{panel.close();desktop.tf=tf;openInstrument(x);};card.append(chartButton);
    }
   }catch(e){if(cmd!=='scan')throw e;el('result').insertAdjacentHTML('beforeend',row(marketName(x),esc(e.message)));}
  }
  return;
 }
 if(cmd==='riskSave'){const cfg=risk();for(const key of ['balance','risk_pct','max_total_risk','max_same_dir','max_daily_loss','fee_pct','slip_pct'])cfg[key]=val(key);if(!Number.isInteger(cfg.max_same_dir))throw Error('سقف تعداد معاملات باید صحیح باشد.');patch({risk:cfg});return;}
 if(cmd.startsWith('paper')){
   const cfg=risk(),book=read().book||{};
   const payload={book,risk:cfg};
   if(cmd==='paperOpen'){
    const x=selection();if(!/USDT$/.test(x.symbol)||x.venue==='NX')throw Error('برای حساب USDT، یک جفت‌ارز تتری از صرافی رمزارزی انتخاب کن.');
    const bars=await history(x,tf,60),last=bars.at(-1);
    if(Date.now()-last.t>tfMs(tf)*2+60000)throw Error('آخرین کندل قدیمی است. ثبت معامله متوقف شد.');
    Object.assign(payload,{bar:last.t,exchange:x.venue,sig:{tf,symbol:x.symbol,entry:last.c,sl:val('stop'),side:el('dir').value,tps:[val('target')]}});
   }else{
    payload.histories={};
    for(const r of (book.rows||[]).filter(r=>r.status==='open')){
     payload.histories[r.id]=await history({venue:r.exchange,symbol:r.symbol},r.tf,800,1);
    }
   }
   const next=await compute(cmd,payload);patch({book:next});drawBook(next);return;
 }
 if(cmd==='coachStart'){
   const x=selection(),prior=read().session;
   if(prior&&prior.phase!=='done'&&!confirm('تمرین نیمه‌تمام را کنار می‌گذاری؟'))return;
   const next=await compute(cmd,{rows:await history(x,tf,220),symbol:x.symbol,exchange:x.venue,tf,lesson:el('lesson').selectedIndex});
   patch({session:next});drawLesson(next);return;
 }
 const session=read().session;if(!session)return;
 const q={session};
 if(cmd==='coachCommit')q.plan={side:el('side').selectedIndex,answer:el('answer').selectedIndex,note:el('note').value,marked:val('level'),entry:val('entry'),stop:val('stop'),target:val('target')};
 if(cmd==='half'||cmd==='exit'){q.fraction=cmd==='half'?.5:1;cmd='coachExit';}
 const next=await compute(cmd,q);
 const log=read().log||[];
 if(next.phase==='done'&&session.phase!=='done')log.push({symbol:next.symbol,score:next.score,result:next.result});
 patch({session:next,log});drawLesson(next);
}
window.desktopAnalysis=q=>compute('terminal',q);
el('launch').onclick=()=>{
 if(!document.querySelector('#lockScreen').classList.contains('hidden'))return;
 el('market').innerHTML=markets().map((x,i)=>'<option value="'+i+'">'+marketName(x)+'</option>').join('');
 const preferred=markets().findIndex(x=>x.venue==='BN'&&x.symbol==='BTCUSDT');if(preferred>=0)el('market').selectedIndex=preferred;
 render();panel.showModal();document.body.style.overflow="hidden";
};
el('close').onclick=()=>panel.close();
panel.addEventListener('close',()=>{document.body.style.overflow="";if(busy)stopEngine();});
panel.onclick=async e=>{
 const btn=e.target.closest('button');if(!btn||busy)return;
 if(btn.dataset.mode){mode=btn.dataset.mode;render();return;}
 const cmd=btn.dataset.cmd;if(!cmd)return;
 busy=true;const inputs=[...panel.querySelectorAll('button:not(#st-close),select,input')];inputs.forEach(x=>x.disabled=true);
 el('status').textContent='در حال پردازش… بار اول موتور محاسبه روی گوشی بارگیری می‌شود.';
 try{
   const write=cmd.startsWith('paper')||cmd.startsWith('coach')||['half','exit','riskSave'].includes(cmd);
   if(write&&navigator.locks)await navigator.locks.request('tajdara-studio-write',()=>action(cmd));else await action(cmd);
   el('status').textContent=cmd==='riskSave'?'تنظیمات ذخیره شد.':'';
 }catch(e){el('status').textContent=e.message||String(e);}
 finally{inputs.forEach(x=>x.disabled=false);busy=false;}
};
})();
