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
  let request, snapshot, cursor;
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
    snapshot = nodes && new Map(Object.entries(nodes));
    box.querySelectorAll('[data-run-node]').forEach(paint);
  }
  function reset() {
    request?.abort();
    request = null;
    cursor = null;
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
    select.hidden = select.options.length===1;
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
