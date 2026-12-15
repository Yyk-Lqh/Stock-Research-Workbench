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

  function neighbors(title,rows) {
    if (!rows.length) return;
    text(body,'h3',title+' · '+rows.length);
    for (const row of rows) {
      const group = mk('div','revision-target');
      text(group,'strong',row.label+' ('+row.id+')');
      text(group,'div',[states[row.state] || '无状态证据',row.linked ? '直接连线' : '跨节点引用',
        row.inputs.length ? '工具参数'+row.inputs.map(state=>inputs[state]).join('、') : '无参数读取证据'].join(' · '));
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
    list.open = rows.length>1;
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
      if (row.event_id===call.event_id) text(line,'strong','原记录');
      list.append(line);
    }
    if (timeline.more_after) text(list,'p','还有更晚的调用未显示','hint');
    body.append(list);
    select(call);
  }
  function render({location,call,run,revision,timeline}) {
    const node = location.node;
    if (revision!==item.revision || run.id!==item.task || call.task!==run.id || call.workflow!==item.workflow ||
        call.revision!==revision || call.event_id!==item.event_id || call.step!==item.step || node.id!==item.step ||
        call.binding!==item.binding || call.attempt!==item.attempt || call.status!==item.status)
      throw Error('调用与历史记录不符');
    body.replaceChildren();
    text(body,'h3',location.name);
    text(body,'p','保存版本 '+revision.slice(0,12)+' · 任务 '+run.id.slice(0,8)+' · '+(states[run.state] || '状态未知'),'hint');
    const card = mk('section','revision-node');
    const head = mk('div','revision-heading');
    text(head,'strong',node.label+' ('+node.id+')');
    text(head,'span','节点'+(states[node.state] || '无状态证据'));
    card.append(head);
    body.append(card);
    attempts(card,call,timeline);
    neighbors('上游节点',location.upstream);
    neighbors('下游节点',location.downstream);
    text(body,'p','节点状态和参数读取记录覆盖本次任务。多次尝试时，无法据此确认某一次尝试读取了哪些参数。','hint');
  }

  async function load() {
    if (!visible()) return;
    body.replaceChildren();
    const message = text(body,'p','正在核对原始版本与调用记录…','hint');
    message.role = 'status';
    try {
      const path = ['workflows','definitions',item.workflow,'revisions',item.revision,'runs',item.task]
        .map(encodeURIComponent).join('/')+'?'+new URLSearchParams({call:item.event_id});
      const signal = AbortSignal.any([controller.signal,AbortSignal.timeout(10000)]);
      const result = await api(path,'GET',undefined,signal,scope);
      if (visible()) render(result);
    } catch {
      if (!visible()) return;
      body.replaceChildren(message);
      message.textContent = '无法定位这次调用。请检查历史版本是否可见，或稍后重试。';
      body.append(button('重新定位',load));
    }
  }
  load();
};
