/* Tool routing stays in the graph. Each fallback has its own input mapping and grant. */
window.ToolRecovery=(()=>{
  const names={value:'成功',empty:'空结果',error:'异常'};
  const outputs=cfg=>({value:'object',...(cfg.recovery?.empty?{empty:'object'}:{}),...(cfg.recovery?.error?{error:'object'}:{})});
  const ports=cfg=>Object.keys(outputs(cfg)).map(id=>({id,label:names[id],type:'object',route:true}));
  function add(host,tag,caption,cls=''){
    const el=document.createElement(tag);
    el.textContent=caption;
    el.className=cls;
    host.append(el);
    return el;
  }
  function editor(host,cfg,select,control){
    const rule=cfg.recovery || {};
    const box=add(host,'details','','tr-rule');
    box.open=Boolean(cfg.recovery);
    const heading=add(box,'summary','结果分支与重试');
    const group=add(box,'div','','tr-fields');
    function field(key,label,tag,value,choices){
      const input=control(group,label,tag,value,choices);
      input.dataset.configKey='recovery.'+key;
      return input;
    }
    const empty=field('empty','空结果处理','select',rule.empty?'branch':'normal',{normal:'继续输出原结果',branch:'走空结果分支'});
    const path=field('path','检测字段（留空检查整个对象）','input',rule.path || '');
    path.maxLength=200;
    path.placeholder='例如 facts 或 data.items';
    const failure=field('error','只读工具调用失败时','select',rule.error?'branch':'stop',{stop:'停止流程',branch:'走异常分支'});
    const timeout=field('timeout','单次超时（秒）','input',rule.timeout ?? '');
    timeout.placeholder='沿用服务设置';
    const retries=field('retries','临时故障重试','select',String(rule.retries || 0),{0:'不重试',1:'重试 1 次',2:'重试 2 次'});
    const interval=field('interval_ms','重试间隔（毫秒）','input',rule.interval_ms ?? 500);
    for(const [el,min,max] of [[timeout,1,60],[interval,0,5000]]){
      el.type='number';el.min=min;el.max=max;el.step=1;
    }
    const help=add(group,'p','','hint');
    const market=()=>select.value==='stock:daily_bars';
    function sync(){
      const enabled=empty.value==='branch';
      for(const [el,hidden] of [[path,!enabled],[timeout,market()],[retries,market()],[interval,market() || !Number(retries.value)]]){
        el.parentElement.hidden=hidden;
        el.disabled=hidden;
      }
      const hints=[];
      if(enabled)hints.push('缺失、null、空字符串、空数组或空对象走空结果分支。0 和 false 有效。');
      if(enabled || failure.value==='branch')hints.push('保存节点后，将新增出口连到备用工具、人工处理或输出节点。备用工具请单独选择原始输入。');
      hints.push(market()?'行情沿用数据源策略。行情不可用按空结果处理，代码无效按异常处理。':
        '仅连接故障和超时自动重试，每次消耗调用额度。单次超时可设 1 至 60 秒。');
      hints.push('权限、参数或预算错误直接停止。');
      help.textContent=hints.join('');
      heading.textContent='结果分支与重试'+(enabled || failure.value==='branch'?' · 已分流':'')+
        (!market() && Number(retries.value)?' · '+retries.value+' 次重试':'');
    }
    for(const el of [empty,failure,select,retries])el.addEventListener('input',sync);
    sync();
    return draft=>{
      const value={};
      if(empty.value==='branch'){
        value.empty=true;
        if(path.value.trim()){
          value.path=path.value.trim();
          const issue=ToolPaths.pathError(value.path,'object');
          if(issue && !draft){path.focus();throw Error(issue);}
        }
      }
      if(failure.value==='branch')value.error=true;
      if(!market()){
        if(timeout.value!=='')value.timeout=Number(timeout.value);
        if(Number(retries.value)){
          value.retries=Number(retries.value);
          if(!interval.value && !draft)throw Error('请填写重试间隔，范围为 0 至 5000 毫秒。');
          value.interval_ms=Number(interval.value);
        }
      }
      return Object.keys(value).length?{recovery:value}:{};
    };
  }
  function timeline(events){
    return events.filter(item=>item.kind==='workflow_tool_recovery').map(item=>{
      const result=item.selected==='stop'?'停止流程':item.selected==='retry'?'等待 '+item.interval_ms+' ms 后重试':names[item.selected]+'出口';
      const reason={MCP_UNAVAILABLE:'连接失败',CALL_TIMEOUT:'调用超时',TOOL_FAILED:'工具报错',TOOL_EMPTY:'未取得数据',
        MARKET_UNAVAILABLE:'行情不可用',INVALID_SYMBOL:'证券代码无效'}[item.code] || item.code;
      return ['第 '+item.attempt+' 次',reason,result].filter(Boolean).join(' · ');
    });
  }
  function trace(panel,events,ctx){
    const lines=timeline(events);
    if(!lines.length)return;
    const box=add(panel,'div','','tr-route');
    add(box,'strong','工具执行路径');
    for(const line of lines)add(box,'div',line);
    const port=events.findLast(e=>e.kind==='workflow_tool_recovery').selected;
    if(port==='retry')add(box,'div','未完成恢复，请查看节点错误。');
    const graph=ctx.record.value.metadata.workflow.graph;
    const next=graph?.edges?.filter(e=>e.source===ctx.node.id && (e.output || 'value')===port) || [];
    for(const edge of next){
      const node=graph.nodes.find(item=>item.id===edge.target);
      if(!node)continue;
      const link=add(box,'button','查看下游 · '+node.data.label,'tt-origin');
      link.type='button';
      link.onclick=()=>{if(box.isConnected && ctx.current())ctx.locate(node.id);};
    }
  }
  return {editor,ports,outputs,trace,timeline};
})();
