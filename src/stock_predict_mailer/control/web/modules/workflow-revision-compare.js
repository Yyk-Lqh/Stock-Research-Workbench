/* Compare only explicitly selected, saved revisions. The editor is never opened. */
window.WorkflowRevisionCompare = ({layer, body, list, more, preview, url, context, visible, mk, button, reset}) => {
  const toolbar = mk('div','revision-modes');
  const single = button('查看版本',()=>switchMode(false));
  const pair = button('对比两个版本',()=>switchMode(true));
  toolbar.append(single,pair);
  const panel = mk('section','revision-pair');
  panel.setAttribute('aria-label','保存版本对比');
  body.insertBefore(toolbar,list);
  body.insertBefore(panel,list);
  const controls = mk('div','revision-selectors');
  panel.append(controls);
  function picker(label, key) {
    const field = mk('label');
    text(field,'span',label);
    const select = mk('select');
    select.dataset.revision = key;
    select.onchange = invalidate;
    field.append(select);
    controls.append(field);
    return select;
  }
  const from = picker('基准版本','from');
  const swap = button('交换',()=>{
    const value = from.value;
    from.value = to.value;
    to.value = value;
    invalidate();
  });
  swap.setAttribute('aria-label','交换基准版本和目标版本');
  controls.append(swap);
  const to = picker('目标版本','to');
  const actions = mk('div','revision-actions');
  const run = button('开始对比',compare,'btn primary');
  actions.append(run);
  panel.append(actions);
  const status = text(panel,'p','','hint');
  status.role = 'status';
  const result = mk('div','revision-results');
  panel.append(result);
  const versions = new Set();
  let request, evidence;
  function invalidate() {
    request?.abort();
    request = null;
    evidence?.cancel();
    evidence = null;
    result.replaceChildren();
    const valid = !!from.value && !!to.value && from.value !== to.value;
    swap.disabled = run.disabled = !valid;
    run.textContent = '开始对比';
    status.textContent = versions.size < 2 ? '至少保存两个版本后可对比。' :
      valid ? '只读查看已保存内容，不会运行工具或改动画布。' : '请选择两个不同的版本。';
  }
  function switchMode(comparing) {
    if (comparing) reset();
    invalidate();
    single.setAttribute('aria-pressed',String(!comparing));
    pair.setAttribute('aria-pressed',String(comparing));
    panel.hidden = !comparing;
    list.hidden = preview.hidden = comparing;
    if (comparing) actions.prepend(more);
    else body.insertBefore(more,preview);
  }
  switchMode(false);
  layer.addEventListener('close',invalidate,{once:true});

  const labels = {added:'新增绑定',removed:'解除绑定',changed:'契约变化',retained:'保留绑定'};
  const notices = {
    builtin:'内置行情工具，没有 MCP 字段摘要。',
    denied:'当前无只读权限或服务不可用，已隐藏历史字段。',
    unreviewed:'当前工具尚未完成发现和复核，已隐藏历史字段。',
    missing:'至少一个版本没有可用的字段记录。',
    single:'仅一个版本启用了该绑定。'
  };
  const relations = {reference:'直接引用',route:'仅连线',state:'状态传递',indirect:'间接可达'};
  function renderImpact(impact, names, right) {
    if (!impact) return;
    const box = mk('section','revision-impact');
    const count = impact.targets.length;
    const routes = count && impact.links?.length===right.graph.edges.length
      ? WorkflowRevisionRoutes(right.graph,impact.links) : null;
    if (routes) names = routes.names;
    text(box,'h3','下游影响 · '+(count ? count+' 个节点待复核' : '未发现下游变化'));
    if (count) text(box,'p','按目标版本静态推断。实际执行取决于分支和运行输入，动态参数需另行核对。','hint');
    if (impact.incomplete) text(box,'p','部分连线或引用无法解析，结果可能不完整。请先检查目标版本。','hint');
    if (routes) evidence = WorkflowRevisionRuns({box,routes,revision:right.revision,url,context,visible,mk,button});
    for (const target of impact.targets) {
      const row = mk('div','revision-target');
      text(row,'strong',[names.get(target.node) || target.node,target.rewired && '入线变化',
        target.conditional && '含条件路径'].filter(Boolean).join(' · '));
      evidence?.mark(row,target.node);
      for (const cause of target.causes) {
        const parts = [relations[cause.relation],names.get(cause.source) || cause.source];
        for (const field of cause.fields || [])
          parts.push('输出字段 '+field.name+(field.change==='removed'?' 已移除':' 已变更'));
        if (cause.whole) parts.push('引用整对象，请核对输出字段变化');
        text(row,'div',parts.join(' · '));
      }
      if (routes) row.append(WorkflowRevisionPaths({routes,target,evidence,revision:right.revision,mk,button}));
      box.append(row);
    }
    result.append(box);
  }
  function render(left,right,{tools,impact}) {
    const changes = WorkflowDiagnostics.revisionChanges(left,right);
    const labelsById = new Map([...left.graph.nodes,...right.graph.nodes].map(node=>[node.id,node.data.label || node.id]));
    const count = tools.reduce((n,row)=>n+row.nodes.length,0);
    status.textContent = left.revision.slice(0,8)+' → '+right.revision.slice(0,8)+'　·　'+changes.length+' 项流程变化，'+count+' 处工具引用';
    const graph = mk('section','revision-graph');
    text(graph,'h3','流程变化');
    if (changes.length) {
      const rows = mk('ul');
      for (const change of changes) text(rows,'li',change);
      graph.append(rows);
    } else text(graph,'p','流程内容一致。','hint');
    result.append(graph);
    renderImpact(impact,labelsById,right);
    if (!tools.length) return;
    text(result,'h3','工具与字段');
    for (const row of tools) {
      const card = mk('section','revision-tool');
      const head = mk('div','revision-heading');
      text(head,'strong',labels[row.change]);
      text(head,'span',row.nodes.map(id=>labelsById.get(id) || id).join('、'));
      card.append(head);
      text(card,'code',row.binding);
      if (row.field_diff) {
        const box = mk('div','wl-check');
        WorkflowBindingPreview.fields(box,{field_diff:row.field_diff,inputs:[],outputs:[]},'基准版 → 目标版');
        card.append(box);
      } else text(card,'p',notices[row.status] || '字段对照不可用。','hint');
      result.append(card);
    }
  }
  async function compare() {
    const a = from.value, b = to.value;
    if (!a || !b || a===b || panel.hidden) return;
    invalidate();
    const ticket = request = new AbortController();
    const active = ()=>request===ticket && visible() && !panel.hidden && from.value===a && to.value===b;
    const signal = AbortSignal.any([ticket.signal,AbortSignal.timeout(10000)]);
    const read = suffix=>api(url+'/'+suffix,'GET',undefined,signal,context);
    run.disabled = true;
    status.textContent = '正在读取保存版本…';
    try {
      const [left,right,report] = await Promise.all([
        read(encodeURIComponent(a)),read(encodeURIComponent(b)),read('compare-tools?'+new URLSearchParams({from:a,to:b}))
      ]);
      if (!active()) return;
      if (left.revision!==a || right.revision!==b || report.from!==a || report.to!==b)
        throw Error('返回的版本与选择不一致，请重试。');
      render(left,right,report);
      run.textContent = '重新对比';
    } catch (error) {
      if (!active()) return;
      ticket.abort();
      result.replaceChildren();
      status.textContent = error.name==='TimeoutError' ? '读取超时，请重试。' : error.message;
      run.textContent = '重试对比';
    } finally {
      if (active()) { request = null; run.disabled = false; }
    }
  }
  return rows=>{
    const initial = !versions.size;
    for (const row of rows) {
      if (row.invalid || !row.revision || versions.has(row.revision)) continue;
      const prefix = versions.size===0 ? '最新可用 · ' : '';
      versions.add(row.revision);
      const label = prefix+row.revision.slice(0,8)+' · '+fmt(row.updated_at)+' · '+row.name+(row.draft?' · 草稿':'');
      for (const select of [from,to]) select.add(new Option(label,row.revision));
    }
    if (initial && versions.size>1) from.selectedIndex = 1;
    if (initial || run.disabled && !request) invalidate();
  };
};
