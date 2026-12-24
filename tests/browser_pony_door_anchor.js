/* Screenshot/geometry verification only; deliberately creates no video. */
(async()=>{
  if(location.hostname!=='127.0.0.1'||location.port!=='8768')throw Error('Use the disposable fixture');
  window.__doorAnchorCheck={state:'running'};
  const assert=(valid,message)=>{if(!valid)throw Error(message);};
  const nextFrame=()=>new Promise(resolve=>requestAnimationFrame(resolve));
  if(AnalysisMode.active()!=='standard') DesktopWorkbench.setMode('hall');
  showView('analysis');
  await nextFrame(); await nextFrame();
  DesktopPoll.stop();
  assert(AnalysisMode.active()==='standard','Use the ordinary workspace');
  assert(!matchMedia('(prefers-reduced-motion: reduce)').matches,'Door contact requires motion');
  PonyOffice.reset('door-anchor-check',false);
  PonyOffice.sync({id:'door-anchor-check',status:{state:'working'}},[{seq:1,kind:'step',step:'prediction',status:'running',label:'门口位置验收 · 模拟任务'}]);
  const cycles=new Set(), phases=new Set();
  let completed=false, contacts=0, hiddenContacts=0, maxError=0, maxHiddenError=0, crossings=0;
  const deadline=performance.now()+80000;
  while(performance.now()<deadline){
    const snapshot=PonyOffice.snapshot(),actor=snapshot.actors.find(a=>a.id==='prediction');
    if(actor.pose==='seated'&&!completed){completed=true;PonyOffice.sync({id:'door-anchor-check',status:{state:'completed'}},[]);}
    const character=document.querySelector('[data-pony="prediction"]');
    if(character.dataset.portalState==='threshold'){
      assert(snapshot.door===1&&character.parentNode.getAttribute('clip-path')==='url(#pony-portal-clip)','Unmasked crossing or partially closed door');
      crossings++;
    }
    for(const pony of document.querySelectorAll('[data-pony][data-door-phase]')){
      const {doorSide:side,doorPhase:phase}=pony.dataset;
      if(pony===character)phases.add(phase);
      if(!['grip','swing'].includes(phase))continue;
      if(pony===character&&phase==='swing')cycles.add(side+'-'+actor.pose);
      if(side==='outside'){
        assert(pony.getAttribute('display')==='none'&&pony.getAttribute('tabindex')==='-1'&&pony.getAttribute('aria-hidden')==='true','Outside character is visible or interactive');
        const {origin,right}=JSON.parse(pony.dataset.contacts);
        const target=PonyDoor.geometry(snapshot.door).handle(side);
        const x=origin.x+right.x*WhaleRig.scale,y=origin.y+right.y*WhaleRig.scale;
        maxHiddenError=Math.max(maxHiddenError,Math.hypot(x-target.x,y-target.y));hiddenContacts++;
      }else{
        assert(side==='inside'&&pony.getAttribute('display')!=='none','Indoor grip must be visible');
        const hand=pony.querySelector('.whale-arm-right .whale-hand');
        const handle=document.querySelector('.office-door-handle[data-door-side="inside"]');
        const a=new DOMPoint().matrixTransform(hand.getScreenCTM());
        const b=new DOMPoint().matrixTransform(handle.getScreenCTM());
        maxError=Math.max(maxError,Math.hypot(a.x-b.x,a.y-b.y));contacts++;
      }
    }
    if(completed&&!actor.present&&snapshot.door===0){
      const door=document.querySelector('.office-door-frame').getBoundingClientRect(),composer=document.getElementById('analysis-composer').getBoundingClientRect();
      const valid=contacts>0&&hiddenContacts>0&&crossings>0&&cycles.size===4&&phases.size===6&&maxError<.2&&maxHiddenError<.01&&door.right<composer.left&&Math.abs(door.bottom-composer.bottom)<1;
      window.__doorAnchorCheck={state:valid?'done':'failed',contacts,hiddenContacts,maxError,maxHiddenError,crossings,cycles:[...cycles],phases:[...phases],arrivedAndExited:true,doorLeft:door.left,doorRight:door.right,doorBottom:door.bottom,composerLeft:composer.left,composerBottom:composer.bottom};return;
    }
    await nextFrame();
  }
  window.__doorAnchorCheck={state:'failed',reason:'arrival/exit timeout',contacts,hiddenContacts,maxError,maxHiddenError,snapshot:PonyOffice.snapshot()};
})().catch(error=>{window.__doorAnchorCheck={state:'failed',error:error.stack};});
