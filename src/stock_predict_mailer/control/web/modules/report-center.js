/* Cursor history belongs to one standard-mode owner in this tab. */
window.ReportCenter = (() => {
  const form = $('reports-form'), list = $('reports-list'), status = $('reports-status');
  const prev = $('reports-prev'), next = $('reports-next'), retry = $('reports-retry');
  const clock = new Intl.DateTimeFormat('zh-CN', {
    timeZone:'Asia/Shanghai', year:'numeric', month:'2-digit', day:'2-digit',
    hour:'2-digit', minute:'2-digit', second:'2-digit', hour12:false
  });
  const labels = {ok:'分析正常', degraded:'分析降级', unknown:'状态未知'};
  let session;
  const current = s => s && session === s && document.body.dataset.view === 'reports' && AnalysisMode.current(s.scope);
  function remember() {
    if (!session?.page) return;
    try { sessionStorage.setItem(session.key, JSON.stringify({...session.page, top:scrollY})); }
    catch (_) { /* The page still works with storage disabled. */ }
  }
  window.addEventListener('pagehide', remember);
  function leave() {
    remember();
    if (session) window.RecentResearch?.reset();
    session?.controller.abort();
    session = retry.onclick = null;
    form.reset();
    list.replaceChildren();
    $('reports-page').textContent = status.textContent = '';
    $('reports-results').hidden = retry.hidden = true;
  }
  function busy(s, value) {
    s.busy = form.inert = list.inert = retry.disabled = $('reports-refresh').disabled = value;
    list.setAttribute('aria-busy', String(value));
    prev.disabled = value || !s.page || s.page.trail.length === 1;
    next.disabled = value || !s.next;
  }
  async function resume(s, item) {
    if (!current(s) || s.busy) return;
    busy(s, true);
    status.textContent = '正在核对原会话…';
    try {
      await Workbench.resumeResearch(item, () => current(s), () => {});
    } catch (error) {
      if (current(s)) status.textContent = error.status === 404 ? '原会话已删除，仍可回看报告。请刷新列表。' : error.message;
    } finally {
      if (current(s)) busy(s, false);
    }
  }
  function row(s, item) {
    const entry = text(list, 'div', '', 'report-entry');
    entry.setAttribute('role', 'listitem');
    entry.dataset.reportId = item.id;
    const subject = text(entry, 'div', '');
    if (ReportComparison.supports(item.subject)) {
      const link = text(subject, 'button', item.subject, 'report-history-link');
      link.type = 'button';
      link.title = '历史报告与对比';
      link.setAttribute('aria-label', '历史报告与对比 ' + item.subject);
      link.onclick = () => { if (current(s) && !s.busy) RecentResearch.open(item.subject); };
    } else text(subject, 'strong', item.subject);
    text(subject, 'span', item.synthetic === true ? '合成数据' :
      item.synthetic === false ? '上游声明数据' : '来源未标记', 'hint');
    text(entry, 'span', item.model_version || '未标记', 'report-model');
    if (item.updated) text(entry, 'time', clock.format(new Date(item.updated))).dateTime = item.updated;
    else text(entry, 'time', '时间未知');
    const state = item.analysis_status || 'unknown';
    text(entry, 'span', labels[state], 'report-state').dataset.state = state;
    const controls = text(entry, 'div', '', 'actions');
    controls.append(action('查看报告', () => {
      if (current(s) && !s.busy) return WorkflowChat.showTaskReport(item.id, s.scope, () => current(s), s.controller.signal);
    }));
    if (item.conversation_id) controls.append(action('继续分析', () => resume(s, item)));
  }
  function fill(filters) {
    form.reset();
    for (const field of form.elements) if (field.name && filters[field.name]) field.value = filters[field.name];
  }
  async function load(s, {filters, trail, top = 0}) {
    if (!current(s) || s.busy) return;
    busy(s, true);
    status.textContent = '正在读取报告…';
    retry.hidden = true;
    try {
      const query = new URLSearchParams(filters);
      if (trail.at(-1)) query.set('before', trail.at(-1));
      const signal = AbortSignal.any([s.controller.signal, AbortSignal.timeout(10000)]);
      const page = await api('tasks/reports?' + query, 'GET', undefined, signal, s.scope);
      if (!current(s)) return;
      s.page = {filters, trail};
      s.next = page.next_before;
      fill(filters);
      list.replaceChildren();
      for (const item of page.items) row(s, item);
      $('reports-results').hidden = !page.items.length;
      $('reports-page').textContent = '第 ' + trail.length + ' 页';
      status.textContent = page.items.length ? '本页 ' + page.items.length + ' 份报告' :
        trail.length > 1 ? '本页已无报告，请返回上一页。' :
        filters.q || filters.start || filters.end || filters.status ? '没有符合条件的报告，请调整筛选条件。' :
          '暂无报告。完成一次普通分析后，报告会出现在这里。';
      retry.onclick = null;
      requestAnimationFrame(() => { if (current(s) && s.page.trail === trail) scrollTo({top, behavior:'instant'}); });
    } catch (error) {
      if (!current(s)) return;
      status.textContent = '读取失败。' + (list.childElementCount ? '下方保留上次结果。' : '') + error.message;
      retry.hidden = false;
      retry.onclick = () => load(s, {filters, trail, top});
    } finally {
      if (current(s)) busy(s, false);
    }
  }
  form.onsubmit = event => {
    event.preventDefault();
    const filters = Object.fromEntries([...new FormData(form)].filter(([k,v]) => v.trim() && !(k === 'status' && v === 'all')));
    if (filters.start && filters.end && filters.start > filters.end) {
      retry.hidden = true;
      status.textContent = '开始日期不能晚于结束日期。';
      $('reports-start').focus();
      return;
    }
    load(session, {filters, trail:[null]});
  };
  $('reports-clear').onclick = () => load(session, {filters:{}, trail:[null]});
  $('reports-refresh').onclick = () => load(session, {...(session.page || session.initial), top:scrollY});
  prev.onclick = () => load(session, {filters:session.page.filters, trail:session.page.trail.slice(0,-1)});
  next.onclick = () => load(session, {filters:session.page.filters, trail:[...session.page.trail, session.next]});
  function open() {
    const scope = AnalysisMode.capture();
    if (scope.mode !== 'standard') return;
    const key = 'reports.standard.' + scope.workspace + '.' + scope.owner;
    let initial = {filters:{}, trail:[null]};
    try {
      const saved = JSON.parse(sessionStorage.getItem(key));
      if (saved?.filters && Array.isArray(saved.trail) && saved.trail[0] === null) initial = saved;
    } catch (_) { /* Ignore unreadable session data. */ }
    fill(initial.filters);
    session = {scope, key, initial, controller:new AbortController()};
    return load(session, initial);
  }
  return {open, leave};
})();
