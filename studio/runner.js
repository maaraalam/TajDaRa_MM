let runtime;
async function loadEngine(){
  importScripts('./runtime/pyodide.js');
  const py=await loadPyodide({indexURL:new URL('./runtime/',self.location.href).href});
  await py.loadPackage(['numpy','pandas','sqlite3']);
  for(const name of ['smc','backtest','lessons','trading','engine']){
    const response=await fetch('./'+name+'.py');
    if(!response.ok) throw Error('فایل موتور محاسبه در دسترس نیست.');
    py.FS.writeFile('/home/pyodide/'+name+'.py',await response.text());
  }
  py.runPython('from engine import dispatch');
  return py;
}
self.onmessage=async({data})=>{
 try{
   runtime??=loadEngine();const py=await runtime;
   const fn=py.globals.get('dispatch');
   try{self.postMessage({id:data.id,...JSON.parse(fn(data.task,JSON.stringify(data.payload)))});}
   finally{fn.destroy();}
 }catch(e){runtime=null;self.postMessage({id:data.id,error:String(e.message||e)});}
};
