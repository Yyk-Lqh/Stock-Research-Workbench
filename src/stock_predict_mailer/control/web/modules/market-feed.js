/* Loopback market relay client. Display only: no quote here reaches a task, a
   prediction or a model, and nothing is invented when the relay stays silent. */
globalThis.PonyMarketFeed=(()=>{
  const subscribers=new Set();let latest=null,timer=null,request=null,failures=0,interval=10000,state='idle',enabled=true;
  const emit=(kind,value)=>{for(const handler of [...subscribers]){const fn=handler[kind];if(typeof fn!=='function')continue;try{fn(value);}catch{}};};
  const preference='hall-auto-refresh';
  const autoRefresh=()=>AnalysisMode.read(preference,'standard')!==false;
  let offline=false;
  const visible=()=>!offline&&autoRefresh()&&!document.hidden&&document.body.dataset.view==='analysis'&&AnalysisMode.active()==='standard';
  const schedule=()=>{if(!enabled||!visible())return;clearTimeout(timer);timer=setTimeout(pull,interval);};
  function unavailable(){latest=null;state='unavailable';emit('down');}
  async function pull(){
    if(request||!enabled||!visible())return;
    const control=new AbortController();request=control;
    const expiry=setTimeout(()=>control.abort(),8000);
    try{
      const response=await fetch('/api/market/snapshot',{signal:control.signal,cache:'no-store',credentials:'same-origin',headers:{Accept:'application/json'}});
      if(request!==control||!visible())return;
      if(response.status===404||response.status===403){enabled=false;clearTimeout(timer);unavailable();return;}
      if(!response.ok)throw new Error(String(response.status));
      const body=await response.json();
      if(request!==control||!visible())return;
      if(Number.isFinite(body.refresh_seconds))interval=Math.min(60000,Math.max(5000,body.refresh_seconds*1000));
      failures=0;
      if(body.status==='unavailable'||!body.snapshot){unavailable();return;}
      latest=body.snapshot;
      if(body.status==='stale'){state='stale';emit('stale',latest);return;}
      state=body.status==='live'?'live':'delayed';emit('snapshot',latest);
    }catch{
      if(request===control&&visible()&&++failures>=2){state='down';emit('down');}
    }finally{clearTimeout(expiry);if(request===control){request=null;schedule();}}
  }
  function attach(handler){
    subscribers.add(handler);
    if(latest&&(state==='live'||state==='delayed')){try{handler.snapshot?.(latest);}catch{}}
    else if(state==='stale'){try{handler.stale?.(latest);}catch{}}
    else if(state==='down'||state==='unavailable'){try{handler.down?.();}catch{}}
    return()=>subscribers.delete(handler);
  }
  window.addEventListener('offline',()=>{offline=true;view();state='down';emit('down');});
  window.addEventListener('online',()=>{offline=false;view();});
  window.addEventListener('storage',event=>{
    if(!event.key||event.key.endsWith('.standard.'+preference))view();
  });
  function setAutoRefresh(value,scope){
    if(typeof value!=='boolean'||!AnalysisMode.current(scope)||scope.mode!=='standard'||
        !AnalysisMode.write(preference,value,scope))return false;
    view();
    return true;
  }
  function view(){
    if(visible()) { if(!timer)pull(); return; }
    clearTimeout(timer);timer=null;
    const previous=request;request=null;previous?.abort();
    if(!autoRefresh()&&state!=='paused'){state='paused';emit('down');}
    else if(autoRefresh()&&state==='paused')state=latest?'stale':'idle';
  }
  document.addEventListener('visibilitychange',view);
  view();
  return{attach,pull,view,autoRefresh,setAutoRefresh,current:()=>({snapshot:latest,status:state,interval})};
})();
