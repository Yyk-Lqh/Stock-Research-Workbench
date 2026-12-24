/* Disposable browser test. Evaluate browser_whale_performance.js first.
 * Override only local visibility and media getters, restore them even on failure. */
(async () => {
  const result=window.__whaleVisibility={state:'running'};
  if(!window.WhaleBench)throw Error('Load browser_whale_performance.js in a local fixture first');
  const wait=ms=>new Promise(resolve=>setTimeout(resolve,ms));
  const assert=(ok,message)=>{if(!ok)throw Error(message);};
  const roots=Array.from(document.querySelectorAll('.office-stage .whale-rig'));
  const assistant=document.querySelector('.office-stage [data-pony=assistant]');
  assert(roots.length===7 && assistant,'missing mounted actors');
  const proto=MediaQueryList.prototype;
  const query=Object.getOwnPropertyDescriptor(proto,'matches');
  const original=Object.getOwnPropertyDescriptor(document,'hidden');
  const draw=WhaleRig.render;
  let writes=0, renders=0, quiet=false, hidden=false;
  const observer=new MutationObserver(ms=>writes+=ms.length);
  const pause=async (label,leave,resume)=>{
    leave();
    await wait(90);
    writes=renders=0;
    await wait(320);
    result[label]={renders,writes};
    assert(!writes && !renders,label+' still drew characters');
    resume();
    await wait(270);
    assert(writes && renders,label+' did not resume');
  };
  try {
    Object.defineProperty(proto,'matches',{...query,get(){
      return this.media.includes('prefers-reduced-motion') ? quiet : query.get.call(this);
    }});
    Object.defineProperty(document,'hidden',{configurable:true,get:()=>hidden});
    WhaleRig.render=(...args)=>{renders++;return draw(...args);};
    for(const root of roots)observer.observe(root,{attributes:true,childList:true,subtree:true});
    PonyOffice.reset();
    const visibility=value=>{hidden=value;document.dispatchEvent(new Event('visibilitychange'));};
    await pause('background',()=>visibility(true),()=>visibility(false));
    await pause('pageCache',()=>dispatchEvent(new PageTransitionEvent('pagehide',{persisted:true})),
      ()=>dispatchEvent(new PageTransitionEvent('pageshow',{persisted:true})));
    await pause('inactive',()=>PonyOffice.view('history'),()=>PonyOffice.view('analysis'));
    quiet=true;
    PonyOffice.reset();
    PonyOffice.view('analysis');
    await wait(150);
    writes=renders=0;
    assistant.dispatchEvent(new PointerEvent('pointerenter',{pointerType:'mouse'}));
    await wait(825);
    result.reducedIdle={writes,renders,gesture:assistant.dataset.gesture};
    assert(!writes&&!renders&&!assistant.dataset.gesture,'reduced idle or greeting moved');
    WhaleBench.seat();
    await wait(220);
    writes=renders=0;
    await wait(850);
    const current=PonyOffice.snapshot();
    const working=current.actors.filter(a=>a.state==='running'&&a.screen==='task'&&a.pose==='seated').length;
    result.reducedWorking={writes,renders,working};
    assert(working===6&&!writes&&!renders,'reduced task not stable or status missing');
    PonyOffice.disconnected();
    const main=document.querySelector('.office-stage [data-pony=main]');
    assert(main.dataset.expression==='frown','reduced pose was stale after disconnect');
    WhaleBench.seat();
    assert(main.dataset.expression==='focus','reduced pose was stale after reconnect');
    quiet=false;
    for(let n=0;n<12;n++){PonyOffice.view('history');PonyOffice.view('analysis');}
    await wait(180);
    writes=renders=0;
    let frames=0;
    while(frames<32){await new Promise(requestAnimationFrame);frames++;}
    result.resumed={frames,renders,writes};
    assert(renders>=7*(frames-2)&&renders<=7*(frames+2)&&writes,'missing or duplicate frames');
    assert(roots.every(root=>root.isConnected),'actor nodes replaced');
    result.state='passed';
  } finally {
    observer.disconnect();
    WhaleRig.render=draw;
    Object.defineProperty(proto,'matches',query);
    if(original)Object.defineProperty(document,'hidden',original);
    else delete document.hidden;
    if(hidden)document.dispatchEvent(new Event('visibilitychange'));
    dispatchEvent(new PageTransitionEvent('pageshow',{persisted:true}));
    PonyOffice.reset();
    PonyOffice.view('analysis');
  }
})().catch(error=>Object.assign(window.__whaleVisibility,{state:'failed',error:error.message}));
