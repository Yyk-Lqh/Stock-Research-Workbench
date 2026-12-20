/* 对浏览器实际绘制结果采样，检查卡片、端口、线身和命中范围。 */
window.checkWorkflowGeometry=(label,{fit=false,overlap=true}={})=>{
  const fail=reason=>{throw Error(label+' · '+reason);};
  const cards=[...document.querySelectorAll('#desktop-workflow-nodes > [data-workflow-node]')];
  const paths=[...document.querySelectorAll('#desktop-workflow-edge-paths path[data-edge-id]')];
  const boxes=new Map(cards.map(el=>[el.dataset.workflowNode,el.getBoundingClientRect()]));
  if(!cards.length || !paths.length)fail('节点或连线缺失');
  const canvas=document.querySelector('#desktop-workflow-canvas').getBoundingClientRect();
  const inspector=document.querySelector('#desktop-workflow-inspector').getBoundingClientRect();
  const palette=document.querySelector('.desktop-flow-palette').getBoundingClientRect();
  const left=fit && palette.width?Math.max(canvas.left,palette.right):canvas.left;
  const right=fit && inspector.width && inspector.left>canvas.left+120?inspector.left:canvas.right;
  const inside=(r,p,gap)=>p.x>r.left+gap && p.x<r.right-gap && p.y>r.top+gap && p.y<r.bottom-gap;
  for(const [id,box] of boxes){
    if(!box.width || !box.height)fail(id+' 卡片无尺寸');
    if(fit && (box.left<left-1 || box.right>right+1 || box.top<canvas.top-1 || box.bottom>canvas.bottom+1))
      fail(id+' 卡片被侧栏或画布边缘遮挡');
    if(overlap)for(const [key,other] of boxes){
      if(key!==id && other.left<box.right-1 && other.right>box.left+1 &&
         other.top<box.bottom-1 && other.bottom>box.top+1)fail(id+' 与 '+key+' 卡片重叠');
    }
  }
  let samples=0;
  for(const line of paths){
    const {source,target,edgeId}=line.dataset, length=line.getTotalLength(), map=line.getScreenCTM();
    const point=d=>line.getPointAtLength(d).matrixTransform(map);
    const name=source+' → '+target;
    if(!length || !boxes.has(source) || !boxes.has(target))fail(name+' 缺少端点');
    if(!inside(boxes.get(source),point(0),-8) || !inside(boxes.get(target),point(length),-8))fail(name+' 端点偏移');
    const hit=line.parentElement.querySelector('[data-edge-hit]');
    if(hit && (hit.dataset.edgeHit!==edgeId || hit.getAttribute('d')!==line.getAttribute('d')))fail(name+' 线身与点击区域不同步');
    for(let d=7;d<length-6;d+=3){
      const p=point(d);samples++;
      for(const [id,box] of boxes)if(inside(box,p,2.5))fail(name+' 穿过 '+id+' 卡片');
      if(fit && (p.x<left || p.x>right || p.y<canvas.top || p.y>canvas.bottom))fail(name+' 线身落到可视区域之外');
    }
  }
  return {nodes:cards.length,edges:paths.length,samples};
};
'连线几何验收已加载';
