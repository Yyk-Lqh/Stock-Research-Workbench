/* Professional tool inspector. Only read the selected task and matching earlier receipts. */
window.ToolTrace=(()=>{
  const labels={resolved:'已解析',wrong_type:'容器类型不符',missing:'字段缺失或数组越界',unavailable:'来源不可用',
    omitted:'缺失，已省略',fallback_null:'缺失，传入 null',completed:'已完成',failed:'失败',canceled:'已取消',
    running:'执行中',skipped:'已跳过',degraded:'降级',string:'文本',number:'数值',integer:'整数',array:'数组',object:'对象',boolean:'布尔',null:'null'};
  const name=value=>labels[value] || value || '未记录';
  const wf=record=>record.value.metadata.workflow;
  const started=record=>wf(record).started_at || record.value.status.timestamp;
  const snapshot=(record,id)=>wf(record).graph?.nodes?.find(item=>item.id===id);
  function add(host,tag,value,cls=''){
    const el=document.createElement(tag);
    el.className=cls;
    el.textContent=value;
    host.append(el);
    return el;
  }
  function action(host,label,fn){
    const el=add(host,'button',label,'btn tiny');
    el.type='button';el.onclick=fn;
    return el;
  }
  function stats(events){
    const calls=events.filter(e=>e.kind==='tool' && ['completed','failed','canceled'].includes(e.status));
    const result=events.findLast(e=>e.kind==='node_result');
    const step=events.findLast(e=>e.kind==='step');
    const duration=calls.length && calls.every(e=>Number.isFinite(e.duration_ms))
      ?calls.reduce((sum,e)=>sum+e.duration_ms,0)+' ms':'—';
    const state=result?.status || step?.status;
    return {result,state,count:calls.length,duration,elapsed:Number.isFinite(step?.duration_ms)?step.duration_ms+' ms':'—'};
  }
  function origin(row){
    if(row.mapping==='value')return '固定值';
    if(row.mapping==='template')return '模板表达式';
    if(row.mapping==='source')return row.source+(row.depth?' · 取值路径 '+row.depth+' 层':'');
    return (row.source || '空对象')+(row.path?(row.path.startsWith('[')?'':'.')+row.path:'');
  }
  function outcome(row){
    return [name(row.state),row.type && name(row.type),row.count!=null?row.count+' 个字段':''].filter(Boolean).join(' · ');
  }
  // Never rebuild a tool request from the current draft. Show only complete, already visible scalar summaries.
  function visibleValue(record,row){
    if(row.mapping || !row.source || row.state!=='resolved' || !['number','boolean','string'].includes(row.type))return;
    const [id,field]=row.source.split('.');
    if([field,row.name].some(key=>/^(apikey|authorization|cookie|setcookie|password|secret|clientsecret|token|accesstoken|refreshtoken|privatekey)$/.test(
      String(key).toLowerCase().replace(/[^a-z]/g,''))))return;
    const result=record.events.findLast(e=>e.kind==='node_result' && e.step===id);
    let value=result?.summary;
    const parts=[field,...(row.path?.replace(/\[(\d+)\]/g,'.$1').split('.').filter(Boolean) || [])];
    for(const part of parts){
      if(!value || typeof value!=='object' || !Object.hasOwn(value,part))return;
      value=value[part];
    }
    if(typeof value!==row.type || typeof value==='string' &&
        (value.length>100 || value.includes('…') || ['[已隐藏]','（会话变量）'].includes(value)))return;
    return JSON.stringify(value);
  }
  function brief(record,id){
    const events=record.events.filter(e=>e.step===id);
    const {result,state,count,duration,elapsed}=stats(events);
    const inputs=result?.tool_trace?.map(row=>{
      const sample=visibleValue(record,row);
      return (row.name || '整对象')+' ← '+origin(row)+' · '+outcome(row)+(sample===undefined?'':' · '+sample);
    });
    return {时间:new Date(started(record)).toLocaleString('zh-CN',{hour12:false}),任务:record.value.id.slice(0,10),
      绑定:snapshot(record,id)?.data.config?.binding || '未记录',状态:name(state),节点耗时:elapsed,
      执行路径:ToolRecovery.timeline(events).join('\n') || '—',工具调用:count+' 次 · '+duration,输入:inputs?.join('\n') || '无解析记录',
      错误:[result?.code,result?.reason].filter(Boolean).join(' · ') || '—',
      输出摘要:result?.summary==null?'—':JSON.stringify(result.summary,null,2)};
  }
  async function earlier(ctx,valid){
    const {node,record,flow,ids,scope,loadRun}=ctx;
    const saved=wf(record).flow?.id;
    const local=Array.isArray(ids) && (saved?saved===flow:ids.includes(record.value.id))?ids:[];
    const candidates=new Set();
    const before=Date.parse(started(record));
    const source=saved || (local.length && flow);
    if(source){
      const query=new URLSearchParams({node:node.id,kind:'tool'});
      try {
        const page=await api('workflows/definitions/'+encodeURIComponent(source)+'/runs?'+query,'GET',undefined,undefined,scope);
        for(const item of page.items)if(Date.parse(item.started_at)<before)candidates.add(item.id);
      }catch(error){if(!/NOT_FOUND/.test(error.message))throw error;}
    }
    let best;
    const visited=new Set();
    // Local ids and server receipts are each newest first. Inspect a bounded number per group.
    for(const group of [local,[...candidates]]){
      for(const id of group.filter(id=>id!==record.value.id && !visited.has(id)).slice(0,8)){
        visited.add(id);
        if(!valid())return;
        try {
          const item=await loadRun(id,scope);
          if(!valid())return;
          if(item.value.id!==id || taskMode(item.value)!=='professional' || !item.value.metadata?.workflow)continue;
          const owner=wf(item).flow?.id;
          if(owner?owner!==source:!local.includes(id))continue;
          if(!source && !sameCanvas(wf(item).graph,wf(record).graph))continue;
          const stamp=Date.parse(started(item));
          if(!(stamp<before) || snapshot(item,node.id)?.data.type!=='tool' ||
             !item.events.some(e=>e.step===node.id && e.kind==='node_result'))continue;
          if(!best || stamp>Date.parse(started(best)))best=item;
          break;
        }catch(error){if(!/NOT_FOUND|FORBIDDEN/.test(error.message))throw error;}
      }
    }
    return best;
  }
  function sameCanvas(a,b){
    const shape=graph=>graph?.nodes?.map(n=>[n.id,n.data.type,n.data.config?.binding]);
    return Boolean(a && b && JSON.stringify(shape(a))===JSON.stringify(shape(b)));
  }
  function compare(host,ctx,valid){
    const dialog=add(host,'dialog','','tt-dialog');
    dialog.setAttribute('aria-label','节点运行对比');
    const header=add(dialog,'div','','tt-bar');
    add(header,'strong','节点运行对比 · '+ctx.node.data.label);
    action(header,'关闭',()=>dialog.close());
    const note=add(dialog,'p','正在查找同一节点的较早运行…','hint');
    const visible=()=>valid() && dialog.open && dialog.isConnected;
    const timer=setInterval(()=>{if(!visible()){clearInterval(timer);dialog.close();dialog.remove();}},300);
    dialog.onclose=()=>{clearInterval(timer);dialog.remove();};
    dialog.showModal();
    earlier(ctx,visible).then(previous=>{
      if(!visible())return;
      if(!previous){note.textContent='近期记录中没有更早的同节点结果。';return;}
      const a=brief(previous,ctx.node.id), b=brief(ctx.record,ctx.node.id);
      const keys=Object.keys(a);
      const changed=keys.slice(2).filter(key=>a[key]!==b[key]);
      note.textContent=(changed.length?'变化项 · '+changed.join('、'):'两次记录的可见摘要一致')+'。仅比较已记录的摘要。';
      const grid=add(dialog,'div','','tt-grid');
      for(const title of ['项目','较早运行','本次运行'])add(grid,'strong',title);
      for(const key of keys){
        for(const value of [key,a[key],b[key]]){
          const cell=add(grid,'div',value,changed.includes(key)?'tt-changed':'');
          if(key==='输出摘要' && value.length>220){
            cell.textContent='';
            const details=add(cell,'details','');
            add(details,'summary','查看输出摘要');
            add(details,'div',value);
          }
        }
      }
    }).catch(()=>{if(visible())note.textContent='无法读取历史记录，请检查当前工作区权限后重试。';});
  }
  function render(host,ctx){
    const {record,node,events,current,ids,flow,graph}=ctx;
    const {state,count,duration,result}=stats(events);
    if(!result)return;
    const panel=add(host,'section','','tt-panel');
    const valid=()=>panel.isConnected && current();
    const bar=add(panel,'div','','tt-bar');
    add(bar,'strong','参数追踪');
    const stopped=result.tool_trace?.some(row=>['missing','unavailable','wrong_type'].includes(row.state));
    add(bar,'span',count?count+' 次调用 · '+duration:stopped?'未调用工具':'无完整调用记录','hint');
    ToolRecovery.trace(panel,events,ctx);
    if(!result.tool_trace?.length)add(panel,'p','此记录没有参数解析明细。','hint');
    for(const row of result.tool_trace || []){
      const block=add(panel,'div','','tt-field');
      const title=add(block,'div','','tt-bar');
      add(title,'strong',row.name || '整对象');
      add(title,'span',outcome(row),['wrong_type','missing','unavailable'].includes(row.state)?'tt-error':'hint');
      const source=row.source?.split('.')[0];
      const ref=origin(row);
      if(source && snapshot(record,source)){
        const link=action(block,ref,()=>{if(valid())ctx.locate(source);});
        link.className='tt-origin';
        link.setAttribute('aria-label','查看来源节点 '+ref);
      }else add(block,'code',ref);
      const value=visibleValue(record,row);
      if(value!==undefined)add(block,'div','来源摘要 · '+value,'tt-sample');
    }
    if(state==='failed')add(panel,'p',[result.code,result.reason].filter(Boolean).join(' · '),'tt-error');
    const actions=add(panel,'div','','tt-actions');
    action(actions,'对比上次运行',()=>{if(valid())compare(panel,ctx,valid);});
    const same=wf(record).flow?.id?wf(record).flow.id===flow:Array.isArray(ids) && ids.includes(record.value.id) &&
      (flow || sameCanvas(graph,wf(record).graph));
    const draft=graph.nodes.find(item=>item.id===node.id)?.data;
    if(same && draft?.type==='tool' && draft.enabled!==false &&
       WorkflowNodeUI.entryKind(WorkflowNodeUI.startConfig(graph))==='manual' &&
       ['completed','failed','canceled'].includes(record.value.status.state)){
      if(state==='failed')action(actions,'检查参数',()=>{if(valid())ctx.edit(false);});
      action(actions,'重新调试',()=>{if(valid())ctx.edit(true);});
      add(panel,'small','重新调试使用当前画布，确认后才会调用工具。','hint');
    }
  }
  return {render};
})();
