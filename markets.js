'use strict';
const supportedVenues={BN:'Binance',TX:'Toobit',NX:'Nobitex',KR:'Kraken'};
function enabledVenues(){return state.marketVenues??[...new Set(['BN','TX','NX',...state.symbols.map(x=>x.venue).filter(v=>v in supportedVenues)])];}
function watchMarkets(){return state.symbols.filter(m=>enabledVenues().includes(m.venue));}
function marketTitle(m){return m.symbol+' · '+supportedVenues[m.venue];}
function normalizePair(input,venue){
 const text=input.trim().toUpperCase(),suffix=venue==='NX'?'IRT':'USDT';
 if(!/^[A-Z0-9]+(?:[ /-][A-Z0-9]+)?$/.test(text)||text.length>25)return '';
 const pair=text.replace(/[ /-]/g,'');
 if(text!==pair)return pair;
 return /^(?:[A-Z0-9]+)(USDT|USDC|USD|EUR|IRT|BTC|ETH)$/.test(pair)?pair:pair+suffix;
}
async function krakenData(path,params){
 const response=await fetch('https://api.kraken.com/0/public/'+path+'?'+new URLSearchParams(params));
 if(!response.ok)throw Error('دریافت داده از Kraken انجام نشد.');
 const d=await response.json();
 if(d.error?.length)throw Error('این بازار در Kraken در دسترس نیست.');
 const key=Object.keys(d.result).find(k=>k!=='last');return d.result[key];
}
const krPair=s=>s.replace(/^BTC/,'XBT').replace(/BTC$/,'XBT');
async function krTicker(s){const q=await krakenData('Ticker',{pair:krPair(s)});return {price:+q.c[0],change:null};}
async function krCandles(s,tf,limit){const rows=await krakenData('OHLC',{pair:krPair(s),interval:tfMs(tf)/60000});return rows.slice(-limit).map(x=>({t:x[0]*1000,o:+x[1],h:+x[2],l:+x[3],c:+x[4],v:+x[6]}));}
function renderDirectory(){
 const root=document.getElementById('view'),enabled=enabledVenues(),available=Object.keys(supportedVenues).filter(v=>!enabled.includes(v));
 root.innerHTML='<section class="invest directory" dir="rtl"><header><h2>بازارهای من</h2></header><section class="surface"><h3>صرافی‌ها</h3><div id="venue-list"></div><form id="venue-add"><label>افزودن صرافی<select name="venue"></select></label><button>افزودن</button></form></section><section class="surface"><h3>ارزهای واچ‌لیست</h3><form id="pair-add"><label>صرافی<select name="venue"></select></label><label>ارز یا جفت‌ارز<input dir="ltr" name="pair" maxlength="25" placeholder="ETH / USDT" required></label><button>افزودن ارز</button></form><p id="directory-status" role="status"></p><div id="pair-list"></div></section></section>';
 const addVenue=root.querySelector('#venue-add'),addPair=root.querySelector('#pair-add');
 function listItem(parent,label,onDelete,onOpen){
  const item=document.createElement('div');item.className='directory-row';
  const name=document.createElement(onOpen?'button':'strong');name.textContent=label;name.dir='ltr';if(onOpen)name.onclick=onOpen;
  const del=document.createElement('button');del.className='delete';del.textContent='حذف';del.setAttribute('aria-label','حذف '+label);del.onclick=onDelete;
  item.append(name,del);parent.append(item);
 }
 function record(){save();desktop.revision++;renderDirectory();}
 for(const v of available)addVenue.venue.add(new Option(supportedVenues[v],v));
 addVenue.hidden=!available.length;
 addVenue.onsubmit=e=>{e.preventDefault();const v=addVenue.venue.value;if(!available.includes(v))return;state.marketVenues=[...enabled,v];record();};
 for(const v of enabled){
  addPair.venue.add(new Option(supportedVenues[v],v));
  listItem(root.querySelector('#venue-list'),supportedVenues[v],()=>{
   if(!confirm('صرافی '+supportedVenues[v]+' و ارزهای آن از واچ‌لیست حذف شوند؟'))return;
   state.marketVenues=enabled.filter(id=>id!==v);state.symbols=state.symbols.filter(m=>m.venue!==v);record();
  });
 }
 addPair.hidden=!enabled.length;if(!enabled.length)root.querySelector('#directory-status').textContent='ابتدا یک صرافی اضافه کن.';
 addPair.onsubmit=async e=>{
  e.preventDefault();const venue=addPair.venue.value,symbol=normalizePair(addPair.pair.value,venue),status=root.querySelector('#directory-status');
  if(!symbol){status.textContent='نمادی مانند ETH یا ETH/USDT وارد کن.';return;}
  if(state.symbols.some(m=>m.symbol===symbol&&m.venue===venue)){status.textContent='این ارز در واچ‌لیست همین صرافی هست.';return;}
  addPair.querySelector('button').disabled=true;status.textContent='در حال بررسی جفت‌ارز…';
  try{const data=await Promise.race([candles(venue,symbol,'1h',5),new Promise(resolve=>setTimeout(()=>resolve([]),12000))]);
   if(!root.contains(addPair))return;
   if(!data?.some(b=>Number.isFinite(b.c)&&b.c>0)){status.textContent='قیمت این جفت‌ارز دریافت نشد. نماد یا دسترسی به صرافی را بررسی کن.';return;}
   state.symbols.push({venue,symbol,label:symbol});record();
  }catch{status.textContent='اتصال به صرافی برقرار نشد.';}finally{addPair.querySelector('button').disabled=false;}
 };
 for(const m of watchMarkets())listItem(root.querySelector('#pair-list'),marketTitle(m),()=>{
  state.symbols=state.symbols.filter(x=>x.venue!==m.venue||x.symbol!==m.symbol);record();
 },()=>openInstrument(m));
}
function openInstrument(m){desktop.venue=m.venue;desktop.symbol=m.symbol;state.lastInstrument={venue:m.venue,symbol:m.symbol};save();tab='terminal';render();}
