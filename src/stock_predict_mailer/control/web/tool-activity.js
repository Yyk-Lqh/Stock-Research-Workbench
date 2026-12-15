/* Record projections are discarded on workspace, identity or mode changes. */
window.ToolActivity = (() => {
  const names = {mail:'邮件交付结果',http:'已授权请求',prediction_check:'预测有效性',facts_audit:'事实来源',
    forecast_history:'历史归档',forecast_performance:'历史表现与配对误差',series_audit:'时间序列',mail_check:'交付预检',chart_line:'折线图',
    report_evidence:'来源核对报告',report_html:'网页报告',chart_bar:'柱状图',report_dashboard:'仪表盘报告'};
  const title = key => Object.hasOwn(names,key) ? names[key] : key.split(':').pop();
  const format = new Intl.DateTimeFormat('zh-CN', {dateStyle:'short',timeStyle:'medium',timeZone:'Asia/Shanghai'});
  const time = stamp => Number.isFinite(Date.parse(stamp)) ? format.format(new Date(stamp)) : '时间未知';
  function locate(host,item,scope) {
    if (scope?.mode!=='professional' || !item.event_id) return;
    const node = document.createElement('button');
    node.type = 'button';
    node.className = 'btn tiny';
    node.dataset.call = item.event_id;
    node.textContent = '定位历史节点';
    node.setAttribute('aria-label','定位历史节点 '+item.step+' · 调用 '+item.event_id);
    node.onclick = ()=>WorkflowChat.showToolCall(item,scope);
    host.append(node);
  }
  function details(item,scope) {
    const box = document.createElement('details'), summary = document.createElement('summary');
    summary.textContent = '调用详情';
    box.append(summary);
    const line = (label, value) => {
      if (value == null || value === '') return;
      const text = document.createElement('p');
      text.textContent = label + ' · ' + value;
      box.append(text);
    };
    locate(box,item,scope);
    if (scope?.mode==='professional' && !item.event_id)
      line('历史节点','缺少可定位的版本或节点记录，可查看原任务。');
    line('工具',item.binding);
    line('任务',item.task);
    line('流程',item.workflow);
    line('流程版本',item.revision);
    line('节点',item.step);
    line('契约版本',item.contract);
    line('尝试序号',item.attempt);
    line('错误码',item.code);
    line('输入参数',item.argument_count == null ? null : item.argument_count + ' 项');
    line('有效事实数',item.fact_count);
    line('序列数据点数',item.point_count);
    const reasons={fixed:'按节点指定顺序调用',function_calling:'模型在本轮请求函数调用',react:'模型在本轮选择只读工具'};
    line('调用依据',reasons[item.strategy]);
    line('Agent 轮次',item.iteration);
    line('节点内调用序号',item.order);
    line('回执输入字段数',item.input_count);
    line('回执输出字段数',item.output_count);
    line('下游连线（不代表已执行）',item.downstream?.join('、'));
    return box;
  }

  const select = document.querySelector('[data-tools-sort]');
  const note = document.createElement('small');
  note.className = 'hint';
  note.role = 'status';
  note.hidden = true;
  select.parentNode.after(note);
  let scope, usage, repaint;
  function message(value) {
    note.textContent = value;
    note.hidden = !value;
  }
  function reset() {
    scope = usage = null;
    message('');
    select.value = '';
  }
  function checkScope() {
    if (scope && !AnalysisMode.current(scope)) {
      reset();
      repaint();
    }
  }
  async function reload() {
    usage = scope = null;
    message('');
    if (!['recent', 'count'].includes(select.value)) return;
    const ticket = scope = AnalysisMode.capture();
    message('正在读取当前模式的调用统计…');
    try {
      const result = await api('memory/tools/history?view=usage','GET',undefined,AbortSignal.timeout(10000),ticket);
      if (scope !== ticket || !AnalysisMode.current(ticket)) return;
      usage = new Map(result.items.map(item => [item.binding,item]));
      message((ticket.mode === 'professional' ? '专业' : '普通') + '模式 · 已结束的调用，含重试和失败。' +
        (result.truncated ? '仅统计最近调用的 2000 个工具。' : ''));
    } catch {
      if (scope !== ticket || !AnalysisMode.current(ticket)) return;
      message('统计读取失败，暂用默认排序。点击刷新可重试。');
    }
    repaint();
  }
  function sort(items) {
    if (select.value === 'name') items.sort((a,b) => a.label.localeCompare(b.label,'zh-CN'));
    if (!usage || !AnalysisMode.current(scope)) return;
    for (const item of items) {
      const key = item.type === 'workflow' ? item.data.id : item.id;
      const stat = ['builtin','mcp-tool','plugin','workflow'].includes(item.type) && usage.get(key);
      if (stat) item.usage = stat.count + ' 次 · 最近 ' + time(stat.recent);
      item.rank = select.value === 'count' ? stat?.count || 0 : Date.parse(stat?.recent) || 0;
    }
    items.sort((a,b) => b.rank - a.rank);
  }
  function bind(render) {
    repaint = render;
    select.onchange = () => { reload(); render(); };
  }
  return {title,time,details,locate,bind,reload,sort,reset,checkScope};
})();
