/* Only keep the visible page. Responses from previous scopes must never repaint it. */
window.ToolHistory = (() => {
  const panel = document.getElementById('tool-history');
  const form = panel.querySelector('form'), fields = form.elements;
  const rows = panel.querySelector('ol'), note = panel.querySelector('[role=status]');
  const more = panel.querySelector('[data-older]'), back = panel.querySelector('[data-newer]');
  const sources = {mcp:'MCP',local:'本地金融工具',market:'行情',http:'HTTP 请求',check:'预测检查',
    chart:'图表渲染',report:'报告渲染',mail:'邮件交付'};
  const states = {completed:'已完成',failed:'失败',canceled:'已取消',simulated:'模拟投递',submitted:'已提交',
    partial:'部分完成',uncertain:'结果待确认',retry:'等待重试',not_due:'等待到期'};
  const names = {mail:'邮件交付结果',http:'已授权请求',prediction_check:'预测有效性',facts_audit:'事实来源',
    forecast_history:'历史归档',series_audit:'时间序列',mail_check:'交付预检',chart_line:'折线图',
    report_evidence:'来源核对报告',report_html:'网页报告'};
  let generation = 0, next = null, pages = [null];
  for (const [key, label] of Object.entries(sources)) fields.source.add(new Option(label,key));
  for (const [key, label] of Object.entries(states)) fields.status.add(new Option(label,key));

  function reset() {
    ++generation;
    panel.open = false;
    rows.replaceChildren();
    note.textContent = '';
    pages = [null];
    next = null;
    form.reset();
    more.disabled = back.disabled = true;
  }

  function entry(item, scope) {
    const row = document.createElement('li');
    const name = document.createElement('strong'), detail = document.createElement('span');
    const jump = document.createElement('button');
    const binding = item.binding;
    const title = Object.hasOwn(names,binding) ? names[binding] : binding.split(':').pop();
    const provider = item.source === 'mcp' ? ' · ' + binding.split(':')[0].slice(0,8) : '';
    name.textContent = sources[item.source] + provider + ' · ' + title;
    name.title = binding;
    const parts = [new Date(item.timestamp).toLocaleString(), states[item.status], item.code,
      item.duration_ms != null && item.duration_ms + ' ms',item.attempt && '第 ' + item.attempt + ' 次',
      item.step && '步骤 ' + item.step];
    detail.textContent = parts.filter(Boolean).join(' · ');
    jump.type = 'button';
    jump.textContent = '查看任务';
    jump.setAttribute('aria-label', '查看任务 ' + item.task.slice(0,8) + ' · ' + title);
    jump.onclick = () => { if (AnalysisMode.current(scope)) ConsoleNavigation.recordChanged(item.task); };
    row.append(name,detail,jump);
    return row;
  }

  async function read(target = [null]) {
    const ticket = ++generation;
    rows.replaceChildren();
    more.disabled = back.disabled = true;
    note.textContent = '正在读取调用记录…';
    let scope;
    try {
      if (!AnalysisMode.capture().owner) await ensureBrowserMemory();
      if (ticket !== generation || !panel.open) return;
      scope = AnalysisMode.capture();
      const params = new URLSearchParams({limit:10});
      for (const [key,value] of new FormData(form)) if (value.trim()) params.set(key,value.trim());
      if (target.at(-1)) params.set('before',target.at(-1));
      const data = await api('memory/tools/history?' + params,'GET',undefined,AbortSignal.timeout(10000),scope);
      if (ticket !== generation || !panel.open || !AnalysisMode.current(scope)) return;
      pages = target;
      next = data.next_before;
      const mode = scope.mode === 'professional' ? '专业模式' : '普通模式';
      note.textContent = mode + (data.items.length ? ' · 第 ' + pages.length + ' 页 · 本页 ' + data.items.length +
        ' 条，重试分别记录' : ' · 当前条件下没有已结束的调用。');
      rows.replaceChildren(...data.items.map(item => entry(item,scope)));
      more.disabled = !next;
      back.disabled = pages.length === 1;
    } catch (error) {
      if (ticket !== generation || !panel.open || scope && !AnalysisMode.current(scope)) return;
      note.textContent = '读取失败，请重新查询。' + error.message;
    }
  }

  panel.ontoggle = () => { if (panel.open) read(); else reset(); };
  form.onsubmit = event => { event.preventDefault(); read(); };
  fields.source.onchange = fields.status.onchange = () => read();
  fields.q.oninput = () => {
    ++generation;
    rows.replaceChildren();
    note.textContent = '按回车或点击查询。';
    more.disabled = back.disabled = true;
  };
  back.onclick = () => read(pages.slice(0,-1));
  more.onclick = () => read([...pages,next]);
  return {reset};
})();
