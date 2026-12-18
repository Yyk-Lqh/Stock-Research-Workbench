/* Personal report summaries. Opening a saved report never selects its conversation. */
window.RecentResearch = (() => {
  const dialog = $('recent-dialog'), list = $('recent-list'), status = $('recent-status');
  const back = $('recent-back'), refresh = $('recent-refresh'), more = $('recent-more');
  let session;
  const current = s => s && session === s && dialog.open && AnalysisMode.current(s.scope);
  function reset() {
    window.ReportComparison?.close();
    session?.controller.abort();
    session = null;
    dialog.close();
    list.replaceChildren();
    status.textContent = '';
    $('recent-title').textContent = '最近研究';
    more.hidden = back.hidden = true;
  }
  function busy(s, value) {
    s.busy = value;
    list.inert = back.disabled = refresh.disabled = more.disabled = value;
    list.setAttribute('aria-busy', String(value));
  }
  function command(label, callback) {
    const el = document.createElement('button');
    el.type = 'button';
    el.className = 'btn tiny';
    el.textContent = label;
    el.onclick = callback;
    return el;
  }
  async function resume(s, item) {
    if (!current(s) || s.busy) return;
    busy(s, true);
    status.textContent = '正在核对原会话…';
    try {
      await Workbench.resumeResearch(item, () => current(s), () => {
        reset();
        if (s.fromWatchlist) PersonalWatchlist.reset();
        s.onResume?.();
      });
    } catch (error) {
      if (!current(s)) return;
      status.textContent = error.status === 404 ? '原会话已删除，仍可回看报告。请刷新列表。' : error.message;
    } finally {
      if (current(s)) busy(s, false);
    }
  }
  function updateSelection(s) {
    for (const button of list.querySelectorAll('[data-compare]')) {
      const selected = s.base === button.dataset.compare;
      button.setAttribute('aria-pressed', String(selected));
      button.setAttribute('aria-description', '任务 ' + button.dataset.compare.slice(0,8));
      button.textContent = selected ? '取消对比' : s.base ? '与此对比' : '选作对比';
    }
    if (s.base) status.textContent = '已选任务 ' + s.base.slice(0,8) + '，请再选一份报告。';
  }
  function choose(s, id) {
    if (!current(s) || s.busy) return;
    if (s.base && s.base !== id) {
      ReportComparison.open(s.scope, s.base, id, () => current(s));
      return;
    }
    s.base = s.base ? null : id;
    if (!s.base) status.textContent = '已取消选择。';
    updateSelection(s);
  }
  function append(s, item) {
    const card = text(list, 'article', '', 'execution-panel memory-entry');
    card.dataset.researchId = item.id;
    card.dataset.subject = item.subject;
    const line = text(card, 'div', '', 'plugin-dialog-head');
    text(line, 'strong', item.subject);
    const label = item.synthetic === true ? '合成数据' : item.synthetic === false ? '上游声明数据' : '来源未标记';
    const degraded = item.analysis_status === 'degraded';
    const summary = degraded ? '分析降级' : item.analysis_status === 'ok' ? '分析正常' : '状态未知';
    text(line, 'span', label + ' · ' + summary, degraded ? 'hint warn' : 'hint');
    if (item.model_version) text(card, 'div', '上游模型 ' + item.model_version, 'hint');
    const updated = item.updated ? fmt(item.updated) : '时间未知';
    text(card, 'p', s.subject ? updated + ' · 任务 ' + item.id.slice(0, 8) :
      '最近更新 ' + updated + ' · ' + item.count + ' 份报告', 'hint');
    const controls = text(card, 'div', '', 'actions');
    const preview = command('查看报告', () => {
      if (current(s) && !s.busy) WorkflowChat.showTaskReport(item.id, s.scope, () => current(s), s.controller.signal);
    });
    preview.className = 'btn primary';
    controls.append(preview);
    if (s.subject && item.count > 1 && ReportComparison.supports(item.subject)) {
      const pick = command('选作对比', () => choose(s, item.id));
      pick.dataset.compare = item.id;
      controls.append(pick);
    }
    if (!s.subject && item.count > 1) controls.append(command('全部报告', event => {
      if (!current(s) || s.busy) return;
      s.saved = {nodes:[...list.children], cursor:s.cursor, message:status.textContent, top:dialog.scrollTop,
        focus:event.currentTarget};
      s.subject = item.subject;
      load(s);
    }));
    if (item.conversation_id) controls.append(command('继续分析', () => resume(s, item)));
    else text(controls, 'span', '仅回看', 'hint');
  }
  async function load(s, appendPage = false) {
    if (!current(s) || s.busy) return;
    const query = new URLSearchParams({limit:6});
    if (s.subject) query.set('subject', s.subject);
    if (appendPage) query.set('before', s.cursor);
    else {
      s.base = null;
      s.cursor = null;
      list.replaceChildren();
      more.hidden = true;
      dialog.scrollTop = 0;
    }
    $('recent-title').textContent = s.subject ? '历史报告' : '最近研究';
    back.hidden = !s.saved;
    busy(s, true);
    status.textContent = '正在读取报告列表…';
    try {
      const page = await api('tasks/research?' + query, 'GET', undefined, AbortSignal.timeout(10000), s.scope);
      if (!current(s)) return;
      const seen = new Set([...list.children].map(row => s.subject ? row.dataset.researchId : row.dataset.subject));
      for (const item of page.items) if (!seen.has(s.subject ? item.id : item.subject)) append(s, item);
      s.cursor = page.next_before;
      more.hidden = !s.cursor;
      status.textContent = s.subject ? s.subject + (list.childElementCount ?
        ' · 已显示 ' + list.childElementCount + ' 份报告' : ' · 暂无已完成的个人研究，关闭后可返回自选股或列表。') :
        list.childElementCount ? '按标的显示最近一次已完成的分析。查看报告会保留当前草稿。' :
          '还没有已完成的个人研究。完成一次普通分析后，报告会出现在这里。';
      updateSelection(s);
    } catch (error) {
      if (current(s)) status.textContent = '读取失败，请' + (appendPage ? '再次加载更多。' : '刷新重试。') + error.message;
    } finally {
      if (current(s)) busy(s, false);
    }
  }
  back.onclick = () => {
    const s = session;
    if (!s?.saved || !current(s) || s.busy) return;
    const saved = s.saved;
    s.subject = s.saved = s.base = null;
    s.cursor = saved.cursor;
    list.replaceChildren(...saved.nodes);
    back.hidden = true;
    more.hidden = !s.cursor;
    $('recent-title').textContent = '最近研究';
    status.textContent = saved.message;
    dialog.scrollTop = saved.top;
    saved.focus?.focus({preventScroll:true});
  };
  more.onclick = () => load(session, true);
  refresh.onclick = () => load(session);
  $('recent-close').onclick = reset;
  dialog.onclose = () => { if (!dialog.open) reset(); };
  function open(subject = null, onResume) {
    const scope = AnalysisMode.capture();
    if (scope.mode !== 'standard' || dialog.open) return;
    session = {scope, subject, onResume, fromWatchlist:$('watch-dialog').open, controller:new AbortController()};
    dialog.showModal();
    return load(session);
  }
  return {open, reset};
})();
