/* Use `browse eval tests/browser_whale_performance.js` in the ordinary view.
 * WhaleBench.seat() restores a synthetic six-seat snapshot in page memory only.
 * WhaleBench.start(seconds) measures real rAF and render cost. No requests. */
(() => {
  if(!['127.0.0.1','localhost'].includes(location.hostname)||!['8768','18948'].includes(location.port))
    throw Error('Requires the disposable loopback console.');
  if(AnalysisMode.active()!=='standard')throw Error('Switch to ordinary mode first');
  const actors=()=>Array.from(document.querySelectorAll('.office-stage [data-pony]'));
  function seat() {
    const id='whale-acceptance';
    const task={id,status:{state:'working'},metadata:{mode:'standard',request:{subject:'隔离验收',notify:false}}};
    const events=PonyFloor.roles.filter(role=>role.station).map(({id:step,name},index)=>({
      seq:index+1,step,kind:'step',status:'running',label:name+' · 隔离演示'
    }));
    PonyOffice.reset(id,true);
    PonyOffice.sync(task,events);
    return PonyOffice.snapshot().actors.map(a=>[a.id,a.pose,a.screen]);
  }
  const stat=samples=>{
    const sorted=samples.slice().sort((a,b)=>a-b);
    const quantile=p=>Number(sorted[Math.floor(p*(sorted.length-1))]?.toFixed(3));
    return {median:quantile(.5),p95:quantile(.95),p99:quantile(.99),max:quantile(1)};
  };
  function start(seconds=30) {
    if(window.__whaleBench?.state==='running')throw Error('Already sampling');
    if(seconds<1 || seconds>600)throw Error('Sample between 1 s and 10 min');
    const report=window.__whaleBench={state:'running',viewport:[innerWidth,innerHeight],dpr:devicePixelRatio,
      samples:[],errors:[]};
    const draw=WhaleRig.render, roots=actors(), parts=roots.map(a=>a.querySelector('.whale-rig'));
    const origin=performance.now()+600, intervals=[], costs=[];
    let previous=0, cost=0, frames=0, renders=0, next=origin;
    const handleError=e=>report.errors.push(String(e.message||e.reason));
    addEventListener('error',handleError);
    addEventListener('unhandledrejection',handleError);
    WhaleRig.render=function(...args) {
      const begin=performance.now();
      const pose=draw(...args);
      cost+=performance.now()-begin;
      renders++;
      return pose;
    };
    function count(now){
      const all=actors();
      const stable=roots.length===7 && all.length===7 && parts.every((p,i)=>p===roots[i].querySelector('.whale-rig')&&p.isConnected);
      const result={seconds:Math.round((now-origin)/100)/10,stable,
        visible:all.filter(a=>a.getAttribute('display')!=='none').length,
        characterNodes:all.reduce((sum,actor)=>sum+actor.querySelectorAll('*').length,0),
        stageNodes:document.querySelectorAll('.office-stage *').length,
        heapMiB:performance.memory?Math.round(performance.memory.usedJSHeapSize/104857.6)/10:null};
      report.samples.push(result);
      if(!stable)report.errors.push('actor nodes replaced');
    }
    function frame(stamp) {
      if(stamp>=origin) {
        if(previous) {
          intervals.push(stamp-previous);
          costs.push(cost);
          frames+=renders;
        }
        previous=stamp;
        if(stamp>=next){ count(stamp); next+=5000; }
      }
      cost=0;
      renders=0;
      if(stamp<origin+seconds*1000) return requestAnimationFrame(frame);
      WhaleRig.render=draw;
      removeEventListener('error',handleError);
      removeEventListener('unhandledrejection',handleError);
      const elapsed=intervals.reduce((a,b)=>a+b,0);
      Object.assign(report,{state:report.errors.length?'failed':'passed',
        frames:intervals.length,renders:frames,fps:Number((1000*intervals.length/elapsed).toFixed(2)),
        gapsOver25ms:intervals.filter(x=>x>25).length,intervalMs:stat(intervals),rigScriptMs:stat(costs)});
      if(!frames || !elapsed) report.state='failed';
    }
    requestAnimationFrame(frame);
    return 'running';
  }
  window.WhaleBench={seat,start};
})();
