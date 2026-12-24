/* gstack browse eval on the disposable ordinary console. Run after
 * browser_whale_performance.js and WhaleBench.seat(), for each cold viewport. */
(() => {
  const assert=(ok,message)=>{if(!ok)throw Error(`${innerWidth}×${innerHeight}: ${message}`)};
  assert(['127.0.0.1','localhost'].includes(location.hostname)&&['8768','18948'].includes(location.port),'fixture only');
  assert(AnalysisMode.active()==='standard','not ordinary mode');
  const office=document.querySelector('.pony-office');
  const stage=office.querySelector('.office-stage'), world=stage.querySelector('svg');
  const {top,bottom,left,right}=document.getElementById('analysis-composer').getBoundingClientRect();
  const wall=office.querySelector('.market-wall')?.getBoundingClientRect();
  const door=stage.querySelector('.office-door-frame').getBoundingClientRect();
  const desktop=innerWidth>=761, labels=[], heights=[],actors=[];
  assert(desktop===PonyFloor.hall,'load page after resizing to inspect the native floor');
  assert(document.documentElement.scrollWidth<=innerWidth+1,'page overflows');
  assert(stage.scrollWidth<=stage.clientWidth+1||!desktop,'desktop stage overflow');
  assert(document.getElementById('office-greet').parentElement.hidden===desktop,'unexpected greeting panel state');
  assert(!/小马|围巾|挥蹄|马蹄/.test(office.textContent),'legacy character text');
  const ids=Array.from(world.querySelectorAll('[id]'),n=>n.id);
  assert(new Set(ids).size===ids.length,'duplicated SVG resource id');
  assert(Math.abs(bottom-door.bottom)<1.1,'door alignment');
  assert(door.right<left,'door overlaps composer');
  const edges=(rect,label)=>{
    if(wall)assert(rect.top>=wall.bottom-1,label+' intrudes on market wall');
    assert(rect.bottom<top,label+' intrudes on conversation');
    if(desktop)assert(rect.left>=stage.getBoundingClientRect().left-1 && rect.right<=innerWidth+1,label+' out of frame');
    else {
      const x=rect.left-stage.getBoundingClientRect().left+stage.scrollLeft;
      assert(x>=-1 && x+rect.width<=stage.scrollWidth+1,label+' unreachable by horizontal scroll');
    }
  };
  for(const {id,station} of PonyFloor.roles){
    const node=stage.querySelector(`[data-pony="${id}"]`), rect=node.getBoundingClientRect();
    assert(rect.width>0 && rect.height>0 && node.getAttribute('aria-hidden')==='false',id+' missing');
    edges(rect,id);
    heights.push(Math.round(rect.height));
    actors.push(id);
    if(station){
      const desk=stage.querySelector(`[data-office-desk="${id}"]`);
      const text=desk.querySelector('.office-desk-name');
      assert(text.textContent.includes(WhaleArt.profiles[id].name),id+' missing desk label');
      const t=text.getBoundingClientRect();
      const screen=desk.querySelector('.office-monitor').getBoundingClientRect();
      assert(t.bottom<screen.top,id+' desk label overlaps display');
      assert(rect.top>=screen.bottom-1,id+' hair overlaps display');
      for(const other of labels) assert(t.right<=other.left||t.left>=other.right||t.top>=other.bottom||t.bottom<=other.top,'desk labels collide');
      labels.push(t);
      edges(desk.getBoundingClientRect(),id+' desk');
    }
  }
  assert(actors.length===7 && labels.length===6,'role count');
  assert(world.querySelectorAll('.whale-rig').length===7 && !world.querySelector('.pony-rig,.pony-hoof'),'wrong character set');
  const outcome={viewport:`${innerWidth}x${innerHeight}`,theme:document.documentElement.dataset.theme,
    height:[Math.min(...heights),Math.max(...heights)],labels:labels.length,stageWidth:stage.scrollWidth,
    doorGap:Math.round(left-door.right),inputTop:Math.round(top),inputRight:Math.round(right),
    scale:Number(world.getScreenCTM().a.toFixed(4)),state:'passed'};
  window.__whaleViewport=outcome;
  return outcome;
})();
