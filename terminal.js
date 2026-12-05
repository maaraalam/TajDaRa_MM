'use strict';
const deskItems=[['terminal','نمودار و سیگنال'],['scan','واچ‌لیست و اسکنر خودکار'],['journal','ژورنال معاملات'],['backtest','بک‌تست'],['paper','آمار و دمو'],['risk','ریسک و فیلترها'],['alerts','هشدار قیمت'],['settings','تنظیمات'],['coach','تمرین اسمارت‌مانی']];
const dtTF=['5m','15m','1h','4h','1d'];
const desktop={venue:'BN',symbol:'BTCUSDT',tf:'1h',ema:true,smc:true,rows:[],result:null,revision:0,tool:null};
const dt=id=>document.getElementById('dt-'+id);
const dtNum=n=>Number(n).toLocaleString('en-US',{maximumSignificantDigits:9});
const deskNav=document.getElementById('desk-nav');
for(const [id,label] of deskItems){const b=document.createElement('button');b.type='button';b.textContent=label;b.dataset.desk=id;deskNav.append(b);}
function markDeskTab(){for(const b of deskNav.children)b.setAttribute('aria-current',String(b.dataset.desk===(desktop.tool||tab)));}
deskNav.onclick=e=>{
 const key=e.target.closest('[data-desk]')?.dataset.desk;if(!key)return;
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
 document.getElementById('view').innerHTML=`<section class="desk"><div class="desk-head"><h2>نمودار و سیگنال</h2><bdi id="dt-price">—</bdi></div><form class="desk-controls" id="dt-form"><label>صرافی<select id="dt-venue"><option value="BN">Binance</option><option value="TX">Toobit</option><option value="NX">Nobitex</option></select></label><label>نماد<input id="dt-symbol" dir="ltr" maxlength="32" autocomplete="off" required></label><label>تایم‌فریم<select id="dt-tf">${dtTF.map(t=>'<option>'+t+'</option>').join('')}</select></label><button type="submit">اتصال / به‌روزرسانی</button></form>
 <div class="desk-checks"><label><input type="checkbox" id="dt-smc">SMC</label><label><input type="checkbox" id="dt-ema">EMA 50/200</label></div>
 <div class="desk-body"><div class="desk-chart"><p id="dt-info">برای دیدن قیمت، کندل را لمس کن.</p><canvas id="dt-chart" aria-label="نمودار کندل قیمت"></canvas><p id="dt-status" role="status"></p></div>
 <aside class="desk-side"><section><h3>روند و اسمارت‌مانی در تایم‌فریم‌ها</h3><table><thead><tr><th>TF</th><th>روند</th><th>ساختار</th><th>ناحیه</th><th>EMA</th></tr></thead><tbody id="dt-table"></tbody></table></section><section><h3>سیگنال</h3><div id="dt-signal">—</div></section><div class="desk-actions"><button disabled id="dt-journal">ثبت سیگنال در ژورنال</button><button disabled id="dt-send">ارسال سیگنال به تلگرام</button><button id="dt-plan">پلن دستی</button><button id="dt-gold">گزارش طلا و سکه</button><button id="dt-home">خلاصهٔ حساب</button></div></aside></div></section>`;
 dt('venue').value=desktop.venue;dt('symbol').value=desktop.symbol;dt('tf').value=desktop.tf;
 for(const key of ['smc','ema']){dt(key).checked=desktop[key];dt(key).onchange=()=>{desktop[key]=dt(key).checked;paintTerminal();};}
 dt('form').onsubmit=e=>{e.preventDefault();const v=dt('venue').value;let s=dt('symbol').value.trim().toUpperCase().replace(/[\s/-]/g,'');if(!/^[A-Z0-9]{2,24}$/.test(s)){dt('status').textContent='نماد معتبر وارد کن، مانند BTC/USDT.';return;}
 if(s==='GOLD'||s==='XAU')s='PAXGUSDT';if(!/(USDT|IRT|USDC|BTC|ETH)$/.test(s)||['BTC','ETH','USDT'].includes(s))s+=v==='NX'?'IRT':'USDT';
 Object.assign(desktop,{symbol:s,venue:v,tf:dt('tf').value});dt('symbol').value=s;loadTerminal();};
 dt('tf').onchange=()=>dt('form').requestSubmit();
 dt('journal').onclick=()=>{
 const sig=desktop.result?.signal;if(!sig?.valid)return;
 const key=[desktop.venue,desktop.symbol,desktop.tf,sig.bar_ms,sig.side].join('|');
 if(state.journal.some(t=>t.desktopKey===key)){toast('این سیگنال قبلاً ثبت شده است.');return;}
 state.journal.unshift({id:uid(),created:now(),venue:desktop.venue,symbol:desktop.symbol,side:sig.side,status:'PLANNED',grade:'-',setup:sig.zone_type,entry:sig.entry,stop:sig.sl,tp1:sig.tps[0],tp2:sig.tps[1],notes:'SMC · '+desktop.tf,plannedQty:0,fills:[],desktopKey:key});save();toast('سیگنال در ژورنال ثبت شد.');};
 dt('send').onclick=async()=>{const message=dt('signal').textContent;toast(await sendTelegramRelay(desktop.symbol+' · '+desktop.tf,message)?'پیام به تلگرام رسید.':'ارسال انجام نشد. اتصال Worker را در تنظیمات بررسی کن.');};
 dt('plan').onclick=()=>{tab='planner';render();};dt('home').onclick=()=>{tab='dashboard';render();};dt('gold').onclick=()=>location.assign('./gold.html');
 dt('chart').onpointerdown=dt('chart').onpointermove=e=>paintTerminal(e.clientX);
 loadTerminal();
}
async function loadTerminal(quiet=false){
 const rev=++desktop.revision,{symbol,venue,tf}=desktop;
 const active=()=>rev===desktop.revision&&tab==='terminal'&&dt('status');
 desktop.loading=true;
 if(!quiet){desktop.rows=[];desktop.result=null;dt('journal').disabled=dt('send').disabled=true;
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
 desktop.result=result;paintTerminal();dt('table').innerHTML=dtTF.map(t=>{const a=result.table[t];return '<tr><td>'+t+'</td>'+(a?'<td>'+(['نزولی','خنثی','صعودی'][a.trend+1])+'</td><td>'+escapeHtml(a.last_event?.kind||'—')+'</td><td>'+({premium:'پریمیوم',discount:'دیسکانت'}[a.pd_zone]||'—')+'</td><td>'+(a.ema50>=a.ema200?'↑':'↓')+'</td>':'<td colspan="4">داده ناکافی</td>')+'</tr>';}).join('');
 const sig=result.signal,missing=dtTF.slice(dtTF.indexOf(tf)).some(t=>!result.table[t]);
 dt('journal').disabled=dt('send').disabled=missing||!sig.valid;
 dt('signal').textContent=missing?'تاریخچهٔ تایم‌فریم‌های لازم کامل نیست.':sig.valid?[sig.side,'امتیاز '+sig.confidence,'ورود '+dtNum(sig.entry),'ابطال '+dtNum(sig.sl),'اهداف '+sig.tps.map(dtNum).join(' / ')].join(' · '):sig.reason;
 dt('status').textContent='آخرین کندل بستهٔ تحلیل · '+new Date(frames[tf].at(-1).t+tfMs(tf)).toLocaleString('fa-IR-u-nu-latn');
 }catch(e){if(active())dt('status').textContent=e.message||'دریافت داده انجام نشد.';}finally{if(rev===desktop.revision)desktop.loading=false;}
}
function paintTerminal(clientX){
 const c=dt('chart');if(!c)return;const rect=c.getBoundingClientRect(),w=rect.width,h=rect.height;if(!w||!h)return;
 const ratio=Math.min(2,devicePixelRatio||1);c.width=w*ratio;c.height=h*ratio;const g=c.getContext('2d');g.scale(ratio,ratio);g.fillStyle='#131722';g.fillRect(0,0,w,h);
 const all=desktop.rows,rows=all.slice(-Math.min(100,Math.floor(w/5)));if(!rows.length)return;
 const width=w-62,dx=width/rows.length;
 const series=desktop.ema?[emaValues(all.map(b=>b.c),50),emaValues(all.map(b=>b.c),200)].map(a=>a.slice(-rows.length)):[];
 const prices=rows.flatMap(b=>[b.l,b.h]).concat(...series);const lo=Math.min(...prices),hi=Math.max(...prices),span=(hi-lo)||lo*.01;
 const y=p=>12+(hi-p)/span*(h-28);const line=(x,y1,x2,y2,color)=>{g.strokeStyle=color;g.beginPath();g.moveTo(x,y1);g.lineTo(x2,y2);g.stroke();};
 g.direction='ltr';g.font='10px Arial';g.textAlign='left';
 for(let i=0;i<5;i++){const p=lo+span*i/4,yy=y(p);line(0,yy,width,yy,'#293140');g.fillStyle='#acb7c9';g.fillText(dtNum(p),width+3,yy+3);}
 if(desktop.smc&&desktop.result){const times=settled(all,desktop.tf).map(b=>b.t);for(const z of desktop.result.zones.slice(-6)){const i=rows.findIndex(b=>b.t>=times[z.i]);if(i<0)continue;g.fillStyle=z.dir>0?'#28b59226':'#f36a7326';g.fillRect(i*dx,y(z.top),width-i*dx,y(z.bot)-y(z.top));}
 for(const e of desktop.result.events.slice(-4)){const i=rows.findIndex(b=>b.t===times[e.i1]);if(i<0)continue;g.fillStyle='#e1be72';g.fillText(e.kind,i*dx,y(e.level)-3);}}
 rows.forEach((b,i)=>{const x=(i+.5)*dx,col=b.c>=b.o?'#25aa9c':'#ef6869';line(x,y(b.h),x,y(b.l),col);g.fillStyle=col;g.fillRect(x-dx*.31,Math.min(y(b.o),y(b.c)),dx*.62,Math.max(1,Math.abs(y(b.c)-y(b.o))));});
 series.forEach((a,i)=>{for(let j=1;j<a.length;j++)line((j-.5)*dx,y(a[j-1]),(j+.5)*dx,y(a[j]),['#eabc60','#619eff'][i]);});
 if(Number.isFinite(clientX)){const i=Math.floor((clientX-rect.left)/dx),b=rows[i];if(b){line((i+.5)*dx,0,(i+.5)*dx,h,'#a6b3c5');dt('info').textContent=new Date(b.t).toLocaleString('fa-IR-u-nu-latn')+' · باز '+dtNum(b.o)+' · بالا '+dtNum(b.h)+' · پایین '+dtNum(b.l)+' · بسته '+dtNum(b.c);}}
}
window.addEventListener('resize',()=>{if(dt('chart'))paintTerminal();});
function mountThresholds(){
 const view=document.getElementById('view');view.insertAdjacentHTML('afterbegin',`<section class="desk" id="dt-alert"><h2>هشدار قیمت</h2><p>پایش آستانه‌ها هنگام باز بودن برنامه انجام می‌شود.</p><form id="dt-alertform" class="desk-controls"><label>بازار<select id="dt-alertmarket"></select></label><label>شرط<select id="dt-dir"><option value="above">بالاتر از</option><option value="below">پایین‌تر از</option></select></label><label>قیمت<input id="dt-level" type="number" step="any" required></label><button>افزودن هشدار</button></form><div id="dt-levels"></div></section>`);
 for(const [i,m] of state.symbols.entries()){if(m.venue==='DX')continue;dt('alertmarket').add(new Option(m.label+' · '+m.venue,i));}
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
 if(!quotes.has(key)){const ticker={BN:bnTicker,TX:txTicker,NX:nxTicker}[a.venue];if(!ticker)continue;quotes.set(key,(await ticker(a.symbol)).price);}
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
