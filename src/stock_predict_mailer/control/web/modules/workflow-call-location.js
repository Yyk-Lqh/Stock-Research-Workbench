/* Inspect one historical attempt without opening or changing the editor. */
window.WorkflowCallLocation = ({item,scope,dialog,mk,button}) => {
  if (scope.mode!=='professional' || !AnalysisMode.current(scope)) return;
  const {layer,body} = dialog('历史调用节点');
  layer.classList.add('workflow-call-location');
  body.classList.add('revision-pair','revision-results');
  const {states,inputs} = WorkflowEvidence;
  const controller = new AbortController();
  const visible = ()=>layer.open && AnalysisMode.current(scope);
  const close = ()=>layer.close();
  window.addEventListener('hashchange',close);
  layer.addEventListener('close',()=>{
    controller.abort();
    window.removeEventListener('hashchange',close);
  },{once:true});

  let current, request;
  const stack = [];
  const original = {step:item.step,id:item.event_id};
  function navigate(next) {
    current.scroll = layer.scrollTop;
    current.expand = body.querySelector('.call-timeline')?.open;
    stack.push(current);
    if (stack.length>40) stack.shift();
    load(next);
  }
  function back() {
    if (stack.length) load(stack.pop());
  }
  function controls() {
    const bar = mk('div','revision-heading');
    text(bar,'span','原始调用 #'+item.event_id+' · '+item.step);
    if (stack.length) {
      const prev = button('返回上一节点',back);
      prev.dataset.chainBack = 'true';
      bar.append(prev);
    }
    const reset=button('恢复原调用',()=>{
      stack.length=0;
      load({...original});
    });
    reset.dataset.chainReset='true';
    reset.hidden=!stack.length && current.id===item.event_id;
    bar.append(reset);
    body.append(bar);
  }
  function neighbors(title,rows,trace,upstream) {
    if (!rows.length) return;
    text(body,'h3',title+' · '+rows.length);
    for (const row of rows) {
      const group = mk('div','revision-target');
      text(group,'strong',row.label+' ('+row.id+')');
      text(group,'div',[states[row.state] || '无状态证据',row.linked ? '直接连线' : '跨节点引用',
        row.inputs.length ? '工具参数'+row.inputs.map(state=>inputs[state]).join('、') : '无参数读取证据'].join(' · '));
      const step = trace.get(row.id);
      const target = upstream ? trace.get(current.step) : step;
      const source = upstream ? row.id : current.step;
      const evidence = !row.linked ? '' : !target?.parents ? '仅有静态连接' :
        target.parents.includes(source) ? '已命中上游分支' : '未命中此连线';
      text(group,'div',[evidence,step?.call ? '有 '+step.calls+' 条调用记录' : '未取得调用证据'].filter(Boolean).join(' · '));
      if (step?.call) {
        const go = button('查看调用 #'+step.call,()=>navigate({step:row.id,id:step.call}));
        go.dataset.chainNode = row.id;
        group.append(go);
      }
      body.append(group);
    }
  }
  function attempts(card,call,timeline) {
    const info = mk('div');
    info.setAttribute('aria-live','polite');
    card.append(info);
    const choices = new Map();
    const routes = {value:'正常出口',retry:'安排重试',empty:'空结果出口',error:'异常出口',stop:'停止执行'};
    function ordinal(row) {
      const parts = [];
      if (row.iteration) parts.push('第 '+row.iteration+' 轮');
      if (row.order) parts.push('节点内第 '+row.order+' 次调用');
      if (row.attempt) parts.push('第 '+row.attempt+' 次尝试');
      return parts.join(' · ');
    }
    function select(row) {
      current.selected=row.event_id;
      body.querySelector('[data-chain-reset]').hidden=!stack.length && row.event_id===item.event_id;
      info.replaceChildren();
      const parts = ['调用 #'+row.event_id,ToolActivity.title(row.binding),ordinal(row),states[row.status] || '状态未知'];
      text(info,'p',parts.filter(Boolean).join(' · '));
      text(info,'div',[ToolActivity.time(row.timestamp),row.duration_ms==null ? '' : row.duration_ms+' ms',
        row.code,row.retry_of && '重试自 #'+row.retry_of].filter(Boolean).join(' · '),'hint');
      for (const [id,btn] of choices) {
        btn.classList.toggle('primary',id===row.event_id);
        btn.setAttribute('aria-pressed',String(id===row.event_id));
      }
    }
    if (!timeline) return select(call);
    const list = mk('details','revision-path call-timeline');
    const rows = timeline.items;
    list.open = current.expand ?? (rows.length>1);
    text(list,'summary','节点调用时间线 · '+rows.length+' 条');
    if (timeline.more_before) text(list,'p','还有更早的调用未显示','hint');
    for (const [index,row] of rows.entries()) {
      const line = mk('div','revision-heading');
      const btn = button(ordinal(row) || '调用 #'+row.event_id,()=>select(row));
      btn.setAttribute('aria-label',btn.textContent+' · 调用编号 '+row.event_id);
      choices.set(row.event_id,btn);
      line.append(btn);
      const recovered = row.retry_of && rows[index-1]?.status==='failed' && row.status==='completed' &&
        (!row.decision || row.decision==='value');
      const decision = row.interval_ms==null ? routes[row.decision] : '重试间隔 '+row.interval_ms+' ms';
      const labels = [recovered ? '重试调用成功' : states[row.status],decision];
      if (row.gap) labels.push('缺少相邻的上次尝试记录');
      text(line,'span',labels.filter(Boolean).join(' · '));
      if (row.event_id===item.event_id) text(line,'strong','原记录');
      list.append(line);
    }
    if (timeline.more_after) text(list,'p','还有更晚的调用未显示','hint');
    body.append(list);
    select(rows.find(row=>row.event_id===current.selected) || call);
  }
  function render({location,call,run,revision,timeline,trace=[]}) {
    const node = location.node;
    if (revision!==item.revision || run.id!==item.task || call.task!==run.id || call.workflow!==item.workflow ||
        call.revision!==revision || call.event_id!==current.id || call.step!==current.step || node.id!==current.step ||
        (current.id===item.event_id && (call.binding!==item.binding || call.attempt!==item.attempt || call.status!==item.status)))
      throw Error('调用与历史记录不符');
    body.replaceChildren();
    controls();
    text(body,'h3',location.name);
    text(body,'p','保存版本 '+revision.slice(0,12)+' · 任务 '+run.id.slice(0,8)+' · '+(states[run.state] || '状态未知'),'hint');
    const card = mk('section','revision-node');
    const head = mk('div','revision-heading');
    text(head,'strong',node.label+' ('+node.id+')');
    text(head,'span','节点'+(states[node.state] || '无状态证据'));
    card.append(head);
    body.append(card);
    attempts(card,call,timeline);
    const byId=new Map(trace.map(row=>[row.id,row]));
    neighbors('下游节点',location.downstream,byId,false);
    neighbors('上游节点',location.upstream,byId,true);
    const chain=mk('details','revision-path');
    text(chain,'summary','全流程执行记录 · '+trace.length+' 个节点');
    text(chain,'p','按首次步骤事件排序。先后顺序不代表触发关系，跳过和无步骤记录的节点列在末尾。','hint');
    for (const row of trace) {
      const line=mk('div','revision-heading');
      text(line,'strong',(row.order ? row.order+' · ' : '')+row.id+(row.id===node.id?'（当前）':''));
      text(line,'span',states[row.state] || (row.call?'已执行 · 缺少节点终态':'历史证据不完整'));
      if (row.call && row.id!==node.id)
        line.append(button('查看 #'+row.call,()=>navigate({step:row.id,id:row.call})));
      chain.append(line);
    }
    chain.open=!!current.chain;
    chain.ontoggle=()=>{ if (chain.isConnected) current.chain=chain.open; };
    body.append(chain);
    text(body,'p','节点状态和参数读取记录覆盖本次任务。多次尝试时，无法据此确认某一次尝试读取了哪些参数。','hint');
  }

  async function load(target) {
    request?.abort();
    const ticket=request=new AbortController();
    current=target;
    const active=()=>ticket===request && visible();
    if (!visible()) return;
    body.replaceChildren();
    controls();
    const message = text(body,'p','正在核对原始版本与调用记录…','hint');
    message.role = 'status';
    try {
      const path = ['workflows','definitions',item.workflow,'revisions',item.revision,'runs',item.task]
        .map(encodeURIComponent).join('/')+'?'+new URLSearchParams({call:target.id});
      const signal = AbortSignal.any([controller.signal,ticket.signal,AbortSignal.timeout(10000)]);
      const result = await api(path,'GET',undefined,signal,scope);
      if (!active()) return;
      render(result);
      const focus=body.querySelector('[data-chain-back]') || body.querySelector('h3');
      if (focus.tagName==='H3') focus.tabIndex=-1;
      focus.focus({preventScroll:true});
      layer.scrollTop=target.scroll || 0;
    } catch {
      if (!active()) return;
      body.replaceChildren();
      controls();
      body.append(message);
      message.textContent = '无法定位这次调用。请检查历史版本是否可见，或稍后重试。';
      body.append(button('重新定位',()=>load(target)));
    }
  }
  load({...original});
};
