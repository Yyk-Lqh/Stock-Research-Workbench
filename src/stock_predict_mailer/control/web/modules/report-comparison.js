/* A comparison belongs to the history dialog and never changes the active analysis. */
window.ReportComparison = (() => {
  const dialog = $('comparison-dialog'), status = $('comparison-status'), data = $('comparison-data');
  const table = $('comparison-table'), retry = $('comparison-retry');
  const supports = subject => /^[0-9]{6}\.(SH|SZ|BJ)$/.test(subject);
  const issues = {
    incomplete:'部分资料不完整或有效期异常', degraded:'存在降级分析', horizon:'预测周期不同',
    source:'合成标记不同', generated_at:'预测起点不同', valid_until:'有效期不同',
    value_unit:'数值单位不同', output:'预测类型不同'
  };
  const units = {hours:'小时', trading_days:'个交易日', calendar_days:'个自然日'};
  const directions = {up:'上涨', flat:'持平', down:'下跌'};
  const clock = new Intl.DateTimeFormat('zh-CN', {timeZone:'Asia/Shanghai', year:'numeric', month:'2-digit',
    day:'2-digit', hour:'2-digit', minute:'2-digit', second:'2-digit', hour12:false});
  const time = value => {
    if (!value) return null;
    const fraction = value.match(/\.(\d+)/)?.[1]?.replace(/0+$/, '');
    return clock.format(new Date(value)) + (fraction ? '.' + fraction : '');
  };
  const fields = [
    ['预测方向', r => directions[r.direction]],
    ['预测数值', r => r.value == null ? null : r.value + ' ' + (r.value_unit || '单位未知')],
    ['预测周期', r => r.horizon && r.horizon.value + ' ' + units[r.horizon.unit]],
    ['上游模型', r => r.model_version],
    ['预测生成', r => time(r.generated_at)],
    ['有效期至', r => time(r.valid_until)],
    ['来源标记', r => r.synthetic == null ? null : r.synthetic ? '合成数据' : '上游声明数据'],
    ['分析模型', r => r.analysis_model],
    ['分析状态', r => ({ok:'正常', degraded:'降级'})[r.analysis_status]],
    ['报告更新', r => time(r.updated)]
  ];
  let session;
  const current = s => s && s === session && dialog.open && s.active() && AnalysisMode.current(s.scope);
  function clear() {
    session?.controller.abort();
    session = null;
    data.hidden = retry.hidden = true;
    table.tHead.replaceChildren();
    table.tBodies[0].replaceChildren();
    status.textContent = '';
    $('comparison-title').textContent = '报告对比';
  }
  function close() {
    clear();
    dialog.close();
  }
  function render(s) {
    const {symbol, items, issues:flags} = s.pair;
    $('comparison-title').textContent = symbol + ' · 报告对比';
    status.classList.toggle('warn', Boolean(flags.length));
    status.textContent = flags.length ? '不宜直接比较 · ' + flags.map(key => issues[key]).join('、') :
      '未发现周期、时间、来源标记或单位差异。';
    const [left, right] = items;
    const head = document.createElement('tr');
    text(head, 'th', '对比项').scope = 'col';
    for (const item of items) {
      const cell = text(head, 'th', '');
      cell.scope = 'col';
      text(cell, 'span', '任务 ' + item.id.slice(0,8)).title = item.id;
      const button = action('查看原报告', () => {
        if (current(s)) return WorkflowChat.showTaskReport(item.id, s.scope, () => current(s), s.controller.signal);
      });
      button.setAttribute('aria-label', '查看原报告 ' + item.id.slice(0,8));
      cell.append(button);
    }
    table.tHead.replaceChildren(head);
    const body = table.tBodies[0];
    body.replaceChildren();
    for (const [label, read] of fields) {
      const a = read(left), b = read(right);
      if (label === '预测数值' && a == null && b == null) continue;
      const row = body.insertRow();
      row.classList.toggle('different', a !== b);
      text(row,'th',label).scope = 'row';
      for (const value of [a,b]) text(row,'td',value ?? '未记录');
    }
    data.hidden = false;
  }
  async function load(s) {
    if (!current(s) || s.loading) return;
    s.loading = true;
    retry.hidden = true;
    status.classList.remove('warn');
    status.textContent = '正在核对两份报告…';
    try {
      const signal = AbortSignal.any([s.controller.signal, AbortSignal.timeout(10000)]);
      const pair = await api('tasks/compare?' + s.query, 'GET', undefined, signal, s.scope);
      if (!current(s)) return;
      s.pair = pair;
      render(s);
    } catch (error) {
      if (!current(s)) return;
      const missing = error.status === 404 || error.status === 403;
      status.textContent = missing ? '报告已删除或不可用。请关闭并刷新历史列表。' : '对比失败。' + error.message;
      retry.hidden = missing || error.status === 400;
    } finally { s.loading = false; }
  }
  function open(scope, left, right, active) {
    if (dialog.open || scope.mode !== 'standard' || !active() || !AnalysisMode.current(scope)) return;
    session = {scope, active, query:new URLSearchParams({left,right}), controller:new AbortController()};
    dialog.showModal();
    dialog.scrollTop = 0;
    return load(session);
  }
  $('comparison-close').onclick = close;
  dialog.onclose = () => { if (!dialog.open) clear(); };
  retry.onclick = () => load(session);
  $('comparison-swap').onclick = () => {
    if (!current(session) || !session.pair) return;
    session.pair.items.reverse();
    render(session);
  };
  return {open, close, supports};
})();
