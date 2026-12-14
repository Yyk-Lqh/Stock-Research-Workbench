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
  function render({location,call,run,revision}) {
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
    const parts = ['调用 #'+call.event_id,ToolActivity.title(call.binding)];
    if (call.iteration) parts.push('第 '+call.iteration+' 轮');
    if (call.order) parts.push('节点内第 '+call.order+' 次调用');
    if (call.attempt) parts.push('第 '+call.attempt+' 次尝试');
    parts.push(states[call.status] || '状态未知');
    text(card,'p',parts.join(' · '));
    text(card,'div',[ToolActivity.time(call.timestamp),call.duration_ms==null ? '' : call.duration_ms+' ms',
      call.code].filter(Boolean).join(' · '),'hint');
    body.append(card);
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
