window.WorkflowEvidence = {
  states:{submitted:'已提交',working:'执行中',running:'执行中',completed:'已完成',failed:'失败',
    skipped:'已跳过',degraded:'已降级',canceled:'已取消',needs_input:'等待输入',waiting:'等待中',
    simulated:'模拟投递',partial:'部分完成',uncertain:'结果待确认',retry:'等待重试',not_due:'等待到期'},
  inputs:{resolved:'已读取',omitted:'缺失后省略',fallback_null:'缺失后填空值',
    wrong_type:'类型不符',missing:'字段缺失',unavailable:'未能解析'}
};

/* Optional snapshot overlay for one saved revision. Selecting a task only reads evidence. */
window.WorkflowRevisionRuns = ({box,routes,revision,url,context,visible,mk,button}) => {
  const {states,inputs} = WorkflowEvidence;
  const base = url+'/'+encodeURIComponent(revision)+'/runs';
  const host = mk('section','revision-runs');
  const actions = mk('div','revision-heading');
  const open = button('对照历史运行',()=>load(''));
  const more = button('更早运行',()=>load(cursor));
  const refresh = button('刷新记录',()=>select.value ? inspect() : load(''));
  const clear = button('仅看静态路径',reset);
  const select = mk('select');
  select.setAttribute('aria-label','选择目标版本的历史运行');
  const hint = text(host,'div','','hint');
  hint.role = 'status';
  actions.append(open,more,refresh,clear);
  host.prepend(actions,select);
  box.append(host);
  const debug = mk('div','revision-results revision-pair');
  const filter = mk('input');
  filter.type='search';
  filter.placeholder='按任务编号、日期或状态筛选已加载记录';
  filter.setAttribute('aria-label',filter.placeholder);
  filter.style.width='100%';
  filter.oninput=()=>{
    const q=filter.value.trim().toLowerCase();
    for (const option of select.options) option.hidden=!!option.value &&
      !(option.text+' '+option.value).toLowerCase().includes(q);
  };
  host.insertBefore(filter,select);
  host.append(debug);
  let request, snapshot, cursor, baseline;
  function diagnosis(result) {
    debug.replaceChildren();
    const rows=result.trace;
    if (!rows?.length) return;
    const title=text(debug,'h3','运行调试 · '+result.run.id.slice(0,8));
    const total=key=>rows.reduce((sum,row)=>sum+row[key],0);
    const tokens=total('models') && rows.every(row=>!row.models || row.tokens!=null) ? total('tokens') : '未知';
    const failed=rows.filter(row=>row.state==='failed');
    text(debug,'p','终态调用 '+total('calls')+' · 其中重试 '+total('retries')+' · 降级 '+rows.filter(row=>row.state==='degraded').length+
      ' · 节点模型记录 '+total('models')+' · Token '+tokens+' · 费用未知','hint');
    const buttons=mk('div','revision-heading');
    buttons.append(button(baseline?'清除对照':'设为对照',()=>{
      baseline=baseline ? null : result;
      diagnosis(result);
    }),button('导出脱敏诊断',()=>{
      if (!visible() || !host.isConnected) return;
      // Exclude names, node identifiers, timestamps, call pointers and free-form event fields.
      const ids=new Map([...routes.nodes.keys()].map((id,i)=>[id,i+1]));
      const records=rows.map(row=>({
        节点:ids.get(row.id),顺序:row.order,状态:states[row.state] || '未知',
        上游:row.parents?.map(id=>ids.get(id)) ?? null,耗时毫秒:row.duration_ms,
        终态调用:row.calls,重试:row.retries,模型记录:row.models,Token:row.tokens,费用:null,
        输出摘要类型:row.shape,错误码:row.code || null
      }));
      const a=mk('a');
      a.download='运行诊断.json';
      a.href=URL.createObjectURL(new Blob([JSON.stringify(records,null,2)],{type:'application/json'}));
      a.click();
      setTimeout(()=>URL.revokeObjectURL(a.href),1000);
    }));
    debug.append(buttons);
    const against=new Map(baseline?.trace.map(row=>[row.id,row]));
    if (baseline) text(debug,'p','对照任务 '+baseline.run.id.slice(0,8)+
      (baseline.run.id===result.run.id?' · 请在上方切换到另一次运行':' · 下方标出状态、调用数及耗时变化'),'hint');
    const cards=new Map();
    const locate=id=>{
      const el=cards.get(id);
      if (!el) return;
      el.open=true;
      el.querySelector('summary').focus({preventScroll:true});
      el.scrollIntoView({block:'center'});
    };
    if (failed.length) buttons.append(button('定位首个失败节点',()=>locate(failed[0].id)));
    const kinds={string:'文字',number:'数字',array:'数组',object:'对象',boolean:'布尔值',null:'空值'};
    const label=row=>states[row.state] || (row.call?'已执行 · 缺少状态':'历史证据不完整');
    for (const row of rows) {
      const card=mk('details','revision-path');
      card.dataset.diagnostic=row.id;
      cards.set(row.id,card);
      const prev=against.get(row.id);
      const diff=[];
      if (prev && baseline.run.id!==result.run.id) {
        if (prev.state!==row.state) diff.push('原为'+label(prev));
        if (row.calls!==prev.calls) diff.push('原有 '+prev.calls+' 条调用');
        if (row.duration_ms!=null && prev.duration_ms!=null && row.duration_ms!==prev.duration_ms)
          diff.push('耗时变化 '+(row.duration_ms-prev.duration_ms)+' ms');
      }
      const heading=[row.order && '第 '+row.order+' 步',routes.names.get(row.id) || row.id,label(row),
        row.duration_ms!=null && row.duration_ms+' ms',row.code,...diff];
      text(card,'summary',heading.filter(Boolean).join(' · '));
      text(card,'div','终态调用 '+row.calls+' · 重试 '+row.retries+' · 模型记录 '+row.models+' · Token '+(row.tokens ?? '未知'));
      if (row.parents?.length) {
        const parents=mk('div','revision-heading');
        text(parents,'span','命中上游');
        for (const id of row.parents) parents.append(button(routes.names.get(id) || id,()=>locate(id)));
        card.append(parents);
      } else if (routes.incoming.get(row.id)?.length) text(card,'div',row.parents?'未命中入边':'缺少实际入边记录');
      const node=result.nodes[row.id];
      for (const ref of node?.inputs || []) text(card,'div','参数来源 '+routes.names.get(ref.source)+' · '+inputs[ref.state]);
      for (const edge of routes.outgoing.get(row.id) || []) {
        if (node?.selected?.includes(edge.index)) text(card,'div','选择出口 '+edge.output+' → '+routes.names.get(edge.target));
      }
      const types=Object.entries(row.shape || {}).map(([key,n])=>kinds[key]+' × '+n);
      text(card,'p','输出摘要结构 · '+(types.join('、') || '无字段证据'),'hint');
      debug.append(card);
    }
    text(debug,'p','仅统计可关联到节点的事件。无记录时无法确认是否执行。输出类型取自历史摘要，可能经过截断或脱敏。','hint');
    title.tabIndex=-1;
  }
  function paint(el) {
    el.hidden = !snapshot;
    el.textContent = '';
    if (!snapshot) return;
    const key = el.dataset.runNode;
    const node = snapshot.get(key);
    const notes = [states[node?.state] || '无状态证据'];
    if (el.dataset.exit && node?.selected?.length) {
      const chosen = routes.outgoing.get(key).find(edge=>node.selected.includes(edge.index));
      const cases = routes.nodes.get(key).config?.cases;
      const label = Array.isArray(cases) && cases.find(item=>item?.id===chosen?.output)?.label;
      notes.push(node.selected.includes(Number(el.dataset.exit)) ? '本次选中此出口' :
        '本次选择其他出口'+(typeof label==='string' && label ? ' · '+label : ''));
    }
    if (el.dataset.inspector) {
      notes.unshift('任务 '+select.value.slice(0,8));
      for (const row of node?.inputs || [])
        notes.push('工具参数'+inputs[row.state]+' · '+routes.names.get(row.source));
      if (routes.nodes.get(key)?.type==='tool' && !node?.inputs?.length) notes.push('无上游参数读取证据');
    }
    el.textContent = (el.parentElement?.classList.contains('revision-target') ? ' · ' : '')+notes.join(' · ');
  }
  function show(nodes) {
    if (!nodes) debug.replaceChildren();
    snapshot = nodes && new Map(Object.entries(nodes));
    box.querySelectorAll('[data-run-node]').forEach(paint);
  }
  function reset() {
    request?.abort();
    request = null;
    cursor = baseline = null;
    filter.value='';
    filter.hidden=true;
    show(null);
    select.replaceChildren(new Option('选择历史运行',''));
    select.hidden = hint.hidden = more.hidden = refresh.hidden = clear.hidden = true;
    open.hidden = false;
  }
  function start(message) {
    request?.abort();
    const ticket = request = new AbortController();
    hint.textContent = message;
    open.hidden = true;
    clear.hidden = hint.hidden = false;
    refresh.disabled = more.disabled = true;
    const signal = AbortSignal.any([ticket.signal,AbortSignal.timeout(10000)]);
    return {active:()=>request===ticket && visible() && host.isConnected,
      read:suffix=>api(base+suffix,'GET',undefined,signal,context)};
  }
  function finish() {
    request = null;
    refresh.disabled = more.disabled = refresh.hidden = false;
    more.hidden = !cursor;
    filter.hidden = select.hidden = select.options.length===1;
    filter.oninput();
  }
  const caption = row=>fmt(row.timestamp)+' · '+(states[row.state] || '状态未知')+' · '+row.id.slice(0,8);
  async function load(before) {
    if (!before) reset();
    const previous = snapshot ? '任务 '+select.value.slice(0,8)+' · 展开路径核对运行证据。' : '';
    const {active,read} = start('正在读取目标版本的运行记录…');
    try {
      const page = await read(before ? '?before='+encodeURIComponent(before) : '');
      if (!active()) return;
      if (page.revision!==revision) throw Error('版本不符');
      for (const row of page.items) select.add(new Option(caption(row),row.id));
      cursor = page.next_before;
      hint.textContent = snapshot ? previous : select.options.length>1 ? '只列出目标版本的运行。选择记录后可核对节点状态。' :
        '此版本暂无可核对的运行记录。';
      finish();
    } catch {
      if (!active()) return;
      hint.textContent = '读取运行记录失败，请刷新记录重试。';
      finish();
    }
  }
  async function inspect() {
    const id = select.value;
    show(null);
    const {active,read} = start('正在读取节点记录…');
    if (!id) {
      hint.textContent = '请选择要核对的运行。';
      finish();
      return;
    }
    try {
      const result = await read('/'+encodeURIComponent(id));
      if (!active()) return;
      if (result.revision!==revision || result.run.id!==id) throw Error('版本或任务不符');
      select.selectedOptions[0].textContent = caption(result.run);
      show(result.nodes);
      diagnosis(result);
      hint.textContent = '任务 '+id.slice(0,8)+' · '+(states[result.run.state] || '状态未知')+
        '。展开路径核对记录，节点完成不能证明下游读取了其输出。';
    } catch {
      if (!active()) return;
      hint.textContent = '无法核对此次运行，请刷新记录或选择其他任务。';
    }
    if (active()) finish();
  }
  select.onchange = inspect;
  reset();
  return {
    cancel:()=>{ request?.abort(); request=null; },
    mark(parent,key,{edge,inspector}={}) {
      const tag = mk('span','hint');
      tag.dataset.runNode = key;
      if (edge) tag.dataset.exit = String(edge.index);
      if (inspector) tag.dataset.inspector = 'true';
      parent.append(tag);
      paint(tag);
    }
  };
};
