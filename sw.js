const CACHE='tajdara-mm-invest-4';
const files=['./','./index.html','./manifest.webmanifest','./report.js','./gold.html','./icons/icon-180.png','./icons/icon-192.png','./icons/icon-512.png'];
files.push('./markets.js','./terminal.js','./terminal.css','./studio/style.css','./studio/ui.js');
const assets=new Set(files.map(p=>new URL(p,self.registration.scope).href));
self.addEventListener('install',event=>event.waitUntil(caches.open(CACHE).then(cache=>cache.addAll(files)).then(()=>self.skipWaiting())));
self.addEventListener('activate',event=>event.waitUntil(caches.keys().then(keys=>Promise.all(keys.filter(k=>k.startsWith('tajdara-mm-')&&k!==CACHE).map(k=>caches.delete(k)))).then(()=>self.clients.claim())));
self.addEventListener('fetch',event=>{
 if(event.request.method==='GET' && assets.has(event.request.url))event.respondWith(fetch(event.request).then(response=>{
   if(response.ok){const copy=response.clone();event.waitUntil(caches.open(CACHE).then(cache=>cache.put(event.request,copy)));}
   return response;
 }).catch(()=>caches.match(event.request)));
});
