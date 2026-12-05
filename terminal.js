'use strict';
const deskItems=[['terminal','نمودار و سیگنال'],['scan','واچ‌لیست و اسکنر خودکار'],['journal','ژورنال معاملات'],['backtest','بک‌تست'],['paper','آمار و دمو'],['risk','ریسک و فیلترها'],['alerts','هشدار قیمت'],['settings','تنظیمات'],['coach','تمرین اسمارت‌مانی']];
const dtTF=['5m','15m','1h','4h','1d'];
const desktop={venue:'BN',symbol:'BTCUSDT',tf:'1h',ema:false,smc:false,rows:[],result:null,revision:0,tool:null};
const dt=id=>document.getElementById('dt-'+id);
const dtNum=n=>Number(n).toLocaleString('en-US',{maximumSignificantDigits:9});
const deskNav=document.getElementById('desk-nav');
const primaryTabs=[['terminal','دیدبان بازار'],['scan','اسکن فرصت‌ها'],['directory','بازارهای من'],['tools','ابزارها']];
for(const [id,label] of primaryTabs){const b=document.createElement('button');b.type='button';b.textContent=label;b.dataset.desk=id;deskNav.append(b);}
function markDeskTab(){
 const target=desktop.tool||tab;const active=primaryTabs.some(([key])=>key===target)?target:'tools';
 for(const b of deskNav.children)b.setAttribute('aria-current',String(b.dataset.desk===active));
}
deskNav.onclick=e=>{const key=e.target.closest('[data-desk]')?.dataset.desk;if(key)deskGo(key);};
function renderToolMenu(){
 const items=[...deskItems.filter(([k])=>!['terminal','scan'].includes(k)),['planner','پلن دستی'],['dashboard','خلاصهٔ حساب'],['news','اخبار بازار']];
 const root=document.getElementById('view');
 root.innerHTML='<section class="invest directory" dir="rtl"><header><h2>ابزارها</h2></header><div class="surface tool-list"></div></section>';
 for(const [key,label] of items){const b=document.createElement('button');b.textContent=label;b.onclick=()=>deskGo(key);root.querySelector('.tool-list').append(b);}
}
function deskGo(key){
 if(['scan','backtest','paper','risk','coach'].includes(key)){
   document.getElementById('st-launch').click();
   const panel=document.getElementById('studio');if(!panel.open)return;
   panel.querySelector('[data-mode="'+(key==='risk'?'paper':key)+'"]').click();desktop.tool=key;
   if(key==='risk'){const details=document.querySelector('#st-content details');if(details){details.open=true;
     const label=document.createElement('label'),box=document.createElement('input');box.type='checkbox';box.style.cssText='width:auto;min-height:auto';box.checked=!!state.desktopSweep;
     box.onchange=()=>{state.desktopSweep=box.checked;save();};label.append(box,' الزام تأیید نقدینگی در سیگنال نمودار');details.append(label);details.scrollIntoView({block:'center'});}}
   markDeskTab();return;
 }
 desktop.tool=null;tab=key;render();
};
document.getElementById('studio').addEventListener('close',()=>{desktop.tool=null;markDeskTab();});
function renderTerminal(){
 const root=document.getElementById('view'),markets=watchMarkets();
 const remembered=state.lastInstrument||desktop;
 const m=markets.find(x=>x.venue===remembered.venue&&x.symbol===remembered.symbol)||markets[0];
 if(!m){++desktop.revision;root.innerHTML='<section class="invest empty" dir="rtl"><h2>واچ‌لیست شما خالی است</h2><p>صرافی و اولین ارز را انتخاب کن تا نمودار و تحلیل آن نمایش داده شود.</p><button id="dt-manage">افزودن بازار</button></section>';dt('manage').onclick=()=>deskGo('directory');return;}
 Object.assign(desktop,{venue:m.venue,symbol:m.symbol});
 root.innerHTML=`<section class="invest" dir="rtl"><header class="invest-heading"><h2>دیدبان بازار</h2><button class="text-btn" id="dt-manage">مدیریت بازارها</button></header>
 <article class="surface quote"><div class="quote-head"><div><label for="dt-market">بازار انتخابی</label><select id="dt-market" dir="ltr"></select></div><div class="quote-price"><small>آخرین قیمت · <bdi>${escapeHtml(m.symbol.match(/(USDT|USDC|IRT|USD|EUR|BTC|ETH)$/)?.[1]||'')}</bdi></small><bdi id="dt-price">—</bdi></div></div>
 <div class="chart-bar"><div id="dt-periods" dir="ltr">${dtTF.map(t=>'<button data-period="'+t+'" aria-pressed="'+(desktop.tf===t)+'">'+t+'</button>').join('')}</div><button id="dt-refresh" class="text-btn" aria-label="تازه‌سازی نمودار">↻</button></div>
 <canvas id="dt-chart" aria-label="نمودار کندل؛ برای خواندن قیمت کندل را لمس کن"></canvas><div id="dt-info">برای خواندن قیمت، کندل را لمس کن.</div>
 <details class="chart-options"><summary>لایه‌های نمودار</summary><label><input type="checkbox" id="dt-smc"> ساختار و نقدینگی</label><label><input type="checkbox" id="dt-ema"> EMA 50/200</label></details></article>
 <article class="surface opportunity"><header><h3>فرصت اسمارت‌مانی</h3><button class="text-btn" id="dt-scan">اسکن واچ‌لیست ←</button></header><div id="dt-signal" aria-live="polite">در حال تحلیل…</div><p id="dt-status" role="status"></p>
 <div class="signal-actions"><button disabled id="dt-journal">ثبت در ژورنال</button><button disabled id="dt-send">ارسال به تلگرام</button></div>
 <details><summary>تحلیل پنج تایم‌فریم</summary><table><thead><tr><th>بازه</th><th>روند</th><th>ساختار</th><th>ناحیه</th><th>EMA</th></tr></thead><tbody id="dt-table"></tbody></table></details></article></section>`;
 markets.forEach((x,i)=>dt('market').add(new Option(marketTitle(x),i,false,x===m)));
 dt('market').onchange=()=>openInstrument(markets[dt('market').selectedIndex]);
 dt('manage').onclick=()=>deskGo('directory');dt('scan').onclick=()=>deskGo('scan');dt('refresh').onclick=()=>loadTerminal();
 dt('periods').onclick=e=>{const t=e.target.dataset.period;if(!dtTF.includes(t))return;desktop.tf=t;for(const b of dt('periods').children)b.setAttribute('aria-pressed',String(b.dataset.period===t));loadTerminal();};
 for(const key of ['smc','ema']){dt(key).checked=desktop[key];dt(key).onchange=()=>{desktop[key]=dt(key).checked;paintTerminal();};}
 dt('journal').onclick=()=>{
 const sig=desktop.result?.signal;if(!sig?.valid)return;
 const key=[desktop.venue,desktop.symbol,desktop.tf,sig.bar_ms,sig.side].join('|');
 if(state.journal.some(t=>t.desktopKey===key)){toast('این سیگنال قبلاً ثبت شده است.');return;}
 state.journal.unshift({id:uid(),created:now(),venue:desktop.venue,symbol:desktop.symbol,side:sig.side,status:'PLANNED',grade:'-',setup:sig.zone_type,entry:sig.entry,stop:sig.sl,tp1:sig.tps[0],tp2:sig.tps[1],notes:'SMC · '+desktop.tf,plannedQty:0,fills:[],desktopKey:key});save();toast('سیگنال در ژورنال ثبت شد.');};
 dt('send').onclick=async()=>{const message=dt('signal').textContent;toast(await sendTelegramRelay(desktop.symbol+' · '+desktop.tf,message)?'پیام به تلگرام رسید.':'ارسال انجام نشد. اتصال Worker را در تنظیمات بررسی کن.');};
 dt('chart').onpointerdown=dt('chart').onpointermove=e=>paintTerminal(e.clientX);
 loadTerminal();
}
async function loadTerminal(quiet=false){
 const rev=++desktop.revision,{symbol,venue,tf}=desktop;
 const active=()=>rev===desktop.revision&&tab==='terminal'&&dt('status');
 desktop.loading=true;
 if(!quiet){desktop.rows=[];desktop.result=null;desktop.tradeLevels=[];dt('journal').disabled=dt('send').disabled=true;
 dt('status').textContent='در حال دریافت کندل‌ها…';dt('price').textContent=dt('signal').textContent='—';dt('table').textContent='';paintTerminal();}
 try{
 const frames={};await Promise.all(dtTF.map(async t=>{
 const raw=await Promise.race([candles(venue,symbol,t,500),new Promise(resolve=>setTimeout(()=>resolve([]),14000))]);
 const bars=Array.from(new Map(raw.filter(b=>[b.t,b.o,b.h,b.l,b.c].every(Number.isFinite)&&b.l>0&&b.h>=Math.max(b.o,b.c)&&b.l<=Math.min(b.o,b.c)).map(b=>[b.t,b])).values()).sort((a,b)=>a.t-b.t);
 frames[t]=settled(bars,t);if(t===tf&&active()&&bars.length){desktop.rows=bars;dt('price').textContent=dtNum(bars.at(-1).c);paintTerminal();}
 }));
 if(!active())return;if(frames[tf].length<40)throw Error('کندل کافی دریافت نشد. نماد، صرافی یا اتصال را بررسی کن.');
 dt('status').textContent='در حال محاسبه با موتور اسمارت‌مانی دسکتاپ…';
 const result=await window.desktopAnalysis({tf,symbol,frames,params:{require_sweep:!!state.desktopSweep}});if(!active())return;
 desktop.result=result;desktop.tradeLevels=[];paintTerminal();dt('table').innerHTML=dtTF.map(t=>{const a=result.table[t];return '<tr><td>'+t+'</td>'+(a?'<td>'+(['نزولی','خنثی','صعودی'][a.trend+1])+'</td><td>'+escapeHtml(a.last_event?.kind||'—')+'</td><td>'+({premium:'پریمیوم',discount:'دیسکانت'}[a.pd_zone]||'—')+'</td><td>'+(a.ema50>=a.ema200?'↑':'↓')+'</td>':'<td colspan="4">داده ناکافی</td>')+'</tr>';}).join('');
 const sig=result.signal,missing=dtTF.slice(dtTF.indexOf(tf)).some(t=>!result.table[t]);
 dt('journal').disabled=dt('send').disabled=missing||!sig.valid;
 const box=dt('signal');box.replaceChildren();
 const fresh=dtTF.slice(dtTF.indexOf(tf)).every(t=>frames[t].length&&Date.now()-frames[t].at(-1).t<2*tfMs(t)+60000);
 const actionable=!missing&&fresh&&sig.valid;
 desktop.tradeLevels=actionable?[['Entry',sig.entry],['Stop',sig.sl],['TP1',sig.tps[0]]]:[];paintTerminal();
 dt('journal').disabled=dt('send').disabled=!actionable;
 const title=document.createElement('strong');title.className=actionable?(sig.side==='LONG'?'long':'short'):'wait';
 title.textContent=missing||!fresh?'دادهٔ کافی برای تصمیم نیست':!sig.valid?'در انتظار موقعیت':sig.side==='LONG'?'موقعیت خرید':'موقعیت فروش';box.append(title);
 if(actionable){const levels=document.createElement('div');levels.className='levels';
 for(const [label,value] of [['ورود',sig.entry],['حد ابطال',sig.sl],...sig.tps.map((x,i)=>['هدف '+(i+1),x])]){
 const cell=document.createElement('div'),caption=document.createElement('small'),amount=document.createElement('bdi');caption.textContent=label;amount.textContent=dtNum(value);cell.append(caption,amount);levels.append(cell);}box.append(levels);
 }else{const reason=document.createElement('p');reason.textContent=missing?'تاریخچهٔ یک یا چند بازه کامل نیست.':!fresh?'آخرین کندل این بازار قدیمی است.':sig.reason;box.append(reason);}
 dt('status').textContent='آخرین کندل بستهٔ تحلیل · '+new Date(frames[tf].at(-1).t+tfMs(tf)).toLocaleString('fa-IR-u-nu-latn');
 }catch(e){if(active()){desktop.result=null;dt('signal').textContent='تحلیل در دسترس نیست';dt('journal').disabled=dt('send').disabled=true;dt('status').textContent=e.message||'دریافت داده انجام نشد.';}}finally{if(rev===desktop.revision)desktop.loading=false;}
}
function paintTerminal(clientX){
 const c=dt('chart');if(!c)return;const rect=c.getBoundingClientRect(),w=rect.width,h=rect.height;if(!w||!h)return;
 const ratio=Math.min(2,devicePixelRatio||1);c.width=w*ratio;c.height=h*ratio;const g=c.getContext('2d');g.scale(ratio,ratio);g.fillStyle='#fcfdfa';g.fillRect(0,0,w,h);
 const all=desktop.rows,rows=all.slice(-Math.min(100,Math.floor(w/5)));if(!rows.length)return;
 const width=w-74,dx=width/rows.length;
 const series=desktop.ema?[emaValues(all.map(b=>b.c),50),emaValues(all.map(b=>b.c),200)].map(a=>a.slice(-rows.length)):[];
 const prices=rows.flatMap(b=>[b.l,b.h]).concat(...series);const lo=Math.min(...prices),hi=Math.max(...prices),span=(hi-lo)||lo*.01;
 const y=p=>12+(hi-p)/span*(h-42);const line=(x,y1,x2,y2,color)=>{g.strokeStyle=color;g.beginPath();g.moveTo(x,y1);g.lineTo(x2,y2);g.stroke();};
 g.direction='ltr';g.font='10px Arial';g.textAlign='left';
 for(let i=0;i<5;i++){const p=lo+span*i/4,yy=y(p);line(0,yy,width,yy,'#e0e8e1');g.fillStyle='#50645f';g.fillText(Number(p.toPrecision(6)).toLocaleString('en-US',{maximumSignificantDigits:6}),width+4,yy+3);}
 if(desktop.smc&&desktop.result){const times=settled(all,desktop.tf).map(b=>b.t);for(const z of desktop.result.zones.slice(-6)){const i=rows.findIndex(b=>b.t>=times[z.i]);if(i<0)continue;g.fillStyle=z.dir>0?'#28b59226':'#f36a7326';g.fillRect(i*dx,y(z.top),width-i*dx,y(z.bot)-y(z.top));}
 for(const e of desktop.result.events.slice(-4)){const i=rows.findIndex(b=>b.t===times[e.i1]);if(i<0)continue;g.fillStyle='#e1be72';g.fillText(e.kind,i*dx,y(e.level)-3);}}
 rows.forEach((b,i)=>{const x=(i+.5)*dx,col=b.c>=b.o?'#147863':'#b65250';line(x,y(b.h),x,y(b.l),col);g.fillStyle=col;g.fillRect(x-dx*.31,Math.min(y(b.o),y(b.c)),dx*.62,Math.max(1,Math.abs(y(b.c)-y(b.o))));});
 series.forEach((a,i)=>{for(let j=1;j<a.length;j++)line((j-.5)*dx,y(a[j-1]),(j+.5)*dx,y(a[j]),['#eabc60','#619eff'][i]);});
 for(const [label,price] of (desktop.result?desktop.tradeLevels||[]:[])){
  if(price<lo||price>hi)continue;
  const color=label==='Stop'?'#9b4844':'#326457',yy=y(price);
  g.setLineDash([3,4]);line(0,yy,width,yy,color);g.setLineDash([]);
  g.fillStyle='#fcfdfa';g.fillRect(3,yy-12,34,12);g.fillStyle=color;g.fillText(label,5,yy-2);
 }
 g.fillStyle='#51675f';g.font='10px Arial';
 for(const i of [0,Math.floor(rows.length/2),rows.length-1]){g.textAlign=i===0?'left':i===rows.length-1?'right':'center';const d=new Date(rows[i].t);
 g.fillText(new Intl.DateTimeFormat('en-GB',{timeZone:'Asia/Tehran',...(desktop.tf==='1d'?{day:'2-digit',month:'2-digit'}:{hour:'2-digit',minute:'2-digit'})}).format(d),(i+.5)*dx,h-5);}g.textAlign='left';
 if(Number.isFinite(clientX)){const i=Math.floor((clientX-rect.left)/dx),b=rows[i];if(b){line((i+.5)*dx,0,(i+.5)*dx,h,'#a6b3c5');dt('info').textContent=new Date(b.t).toLocaleString('fa-IR-u-nu-latn')+' · باز '+dtNum(b.o)+' · بالا '+dtNum(b.h)+' · پایین '+dtNum(b.l)+' · بسته '+dtNum(b.c);}}
}
window.addEventListener('resize',()=>{if(dt('chart'))paintTerminal();});
function mountThresholds(){
 const view=document.getElementById('view');view.insertAdjacentHTML('afterbegin',`<section class="desk" id="dt-alert"><h2>هشدار قیمت</h2><p>پایش آستانه‌ها هنگام باز بودن برنامه انجام می‌شود.</p><form id="dt-alertform" class="desk-controls"><label>بازار<select id="dt-alertmarket"></select></label><label>شرط<select id="dt-dir"><option value="above">بالاتر از</option><option value="below">پایین‌تر از</option></select></label><label>قیمت<input id="dt-level" type="number" step="any" required></label><button>افزودن هشدار</button></form><div id="dt-levels"></div></section>`);
 for(const [i,m] of state.symbols.entries()){if(!enabledVenues().includes(m.venue))continue;dt('alertmarket').add(new Option(m.label+' · '+m.venue,i));}
 dt('alertform').onsubmit=e=>{e.preventDefault();const market=state.symbols[Number(dt('alertmarket').value)],price=dt('level').valueAsNumber;if(!market||!Number.isFinite(price)||price<=0)return;
 state.thresholds??=[];state.thresholds.push({id:uid(),venue:market.venue,symbol:market.symbol,price,cond:dt('dir').value});save();dt('level').value='';showThresholds();};
 showThresholds();
}
function showThresholds(){const list=dt('levels');if(!list)return;list.replaceChildren();
 for(const a of state.thresholds||[]){const p=document.createElement('p');p.textContent=a.symbol+' · '+a.venue+' · '+(a.cond==='above'?'بالاتر از ':'پایین‌تر از ')+dtNum(a.price)+' ';const del=document.createElement('button');del.textContent='حذف';del.onclick=()=>{state.thresholds=state.thresholds.filter(x=>x.id!==a.id);save();showThresholds();};p.append(del);list.append(p);}}
let checking=false;
setInterval(async()=>{if(checking||document.hidden||!appStarted||!document.getElementById('lockScreen').classList.contains('hidden'))return;
 checking=true;try{const quotes=new Map();
 for(const a of [...(state.thresholds||[])]){try{
 const key=a.venue+'|'+a.symbol;
 if(!quotes.has(key)){const ticker={BN:bnTicker,TX:txTicker,NX:nxTicker,KR:krTicker}[a.venue];if(!ticker)continue;quotes.set(key,(await ticker(a.symbol)).price);}
 const px=quotes.get(key);if(!Number.isFinite(px)||px<=0||!(a.cond==='above'?px>=a.price:px<=a.price))continue;
 if(!state.thresholds.some(x=>x.id===a.id))continue;
 state.thresholds=state.thresholds.filter(x=>x.id!==a.id);save();showThresholds();const body=a.symbol+' · '+dtNum(px)+' · آستانه '+dtNum(a.price);toast(body);
 if(state.settings.telegramWorkerUrl&&!(await sendTelegramRelay('هشدار قیمت',body)))toast('ارسال هشدار به تلگرام انجام نشد.');
 }catch{}}
 }finally{checking=false;}
},30000);

setInterval(()=>{
 if(tab==='terminal'&&appStarted&&!desktop.loading&&!document.hidden&&
 document.getElementById('lockScreen').classList.contains('hidden')&&!document.getElementById('studio').open&&dt('chart'))loadTerminal(true);
},60000);
