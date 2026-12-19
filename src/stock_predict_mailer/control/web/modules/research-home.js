/* Standard-mode landing page. Independent owner-scoped requests share the page lifetime. */
window.ResearchHome = (() => {
  const reports = $('home-reports'), watch = $('home-watch'), error = $('home-error');
  const clock = new Intl.DateTimeFormat('zh-CN', {timeZone:'Asia/Shanghai', month:'2-digit', day:'2-digit',
    year:'numeric', hour:'2-digit', minute:'2-digit', hour12:false});
  const markets = {SH:'上海', SZ:'深圳', BJ:'北京'};
  let session;
  const current = s => s && session === s && document.body.dataset.view === 'home' && AnalysisMode.current(s.scope);
  function hasWork() {
    const position = AnalysisMode.read('position');
    if (position?.conversation || position?.task || AnalysisMode.read('pending-run') ||
        $('conversation-id').value || Workbench.result() || ConsoleGuide.draftReady()) return true;
    // An untouched editor also persists a generated prediction on pagehide.
    const draft = AnalysisMode.read(draftKey(''));
    if (!draft) return false;
    if (draft.recipient || draft.remember || draft.remember_format || draft.synthetic) return true;
    try {
      const data = JSON.parse(draft.data);
      return Boolean(data.context || data.chart_data || data.prediction?.subject || data.prediction?.direction ||
        Object.keys(data).some(key => !['prediction','context'].includes(key)));
    } catch (_) { return true; } // Keep unfinished raw edits accessible.
  }
  function settingsSummary() {
    const id = AnalysisMode.model() || settings?.agents?.main?.model_id || settings?.default_model_id;
    const model = profiles.find(p => p.id === id);
    const reason = model && window.ModelDirectory?.readiness(model, 'analysis');
    $('home-model-name').textContent = consoleConfigState !== 'ready' ? '配置未就绪' :
      !model ? '选择模型' : reason ? model.name + ' · ' + reason :
        model.provider === 'mock' ? model.name + ' · 离线示例' : model.name;
    MarketSettings.summary();
    $('home-return').textContent = hasWork() ? '返回分析工作台' : '分析工作台';
  }
  function link(parent, label, handler) {
    const button = text(parent, 'button', label, 'home-link');
    button.type = 'button';
    button.onclick = handler;
    return button;
  }
  function showReports(s, page) {
    reports.replaceChildren();
    $('home-reports-status').textContent = page.items.length ? '按更新时间排列 · 上海时间' :
      '还没有报告。新建分析，或先用离线示例熟悉流程。';
    $('home-guide').hidden = Boolean(page.items.length);
    for (const item of page.items) {
      const row = text(reports, 'div', '', 'home-report');
      row.setAttribute('role', 'listitem');
      const info = text(row, 'div', '');
      text(info, 'strong', item.subject);
      const source = item.synthetic === true ? '合成数据' : item.synthetic === false ? '上游声明数据' : '来源未标记';
      text(info, 'span', [source,item.model_version].filter(Boolean).join(' · '), 'hint');
      const updated = item.updated ? clock.format(new Date(item.updated)) : '时间未知';
      text(row,'time',updated).dateTime = item.updated;
      const status = {ok:'分析正常',degraded:'分析降级'}[item.analysis_status] || '状态未知';
      text(row,'span',status,'report-state').dataset.state = item.analysis_status || 'unknown';
      const preview = link(row, '查看报告', () => {
        if (current(s)) WorkflowChat.showTaskReport(item.id, s.scope, () => current(s), s.controller.signal);
      });
      preview.setAttribute('aria-label', '查看报告 ' + item.subject + ' ' + updated);
    }
  }
  function watchChanged(saved, scope) {
    const s = session;
    if (!current(s) || !AnalysisMode.current(scope) || saved.revision < s.revision) return;
    s.revision = saved.revision;
    watch.replaceChildren();
    $('home-watch-retry').hidden = true;
    $('home-total').textContent = saved.symbols.length;
    $('home-add').hidden = Boolean(saved.symbols.length);
    $('home-watch-status').textContent = !saved.symbols.length ? '添加常看的证券，随时查询历史报告。' :
      saved.symbols.length > 6 ? '显示最近添加的 6 只，管理自选可查看全部。' : '选择代码查询个人研究记录';
    for (const symbol of saved.symbols.slice(-6).reverse()) {
      const row = text(watch,'div','','home-symbol');
      row.setAttribute('role','listitem');
      const button = link(row, symbol, () => { if (current(s)) StockLookup.open(symbol); });
      button.setAttribute('aria-label', '查询 ' + symbol);
      text(button,'span',markets[symbol.slice(-2)],'hint');
      text(button,'span','›').setAttribute('aria-hidden','true');
    }
  }
  function showSummary(s, page) {
    const host = $('home-summary');
    host.replaceChildren();
    $('home-summary-status').textContent = page.needs_sync ? '打开个人预测，同步历史归档后即可查看统计。' : '';
    if (page.needs_sync) return;
    const enter = (state,tid) => { if (current(s)) ForecastReview.open(state,tid); };
    for (const [key,label] of [['pending','尚未到期'],['due','到期待观测'],['evaluated','已完成评价']]) {
      const button = link(host,label,() => enter(key));
      button.dataset.reviewState = key;
      text(button,'strong',page.counts[key]);
    }
    if (page.recent.length) {
      const latest = text(host,'div','','review-recent');
      text(latest,'span','最近评价 · 上海时间','hint');
      for (const item of page.recent.slice(0,3)) {
        const when = clock.format(new Date(item.evaluated_at));
        const target = clock.format(new Date(item.target_at));
        const row = link(latest,item.subject+' · '+when,() => enter('evaluated',item.task_id));
        text(row,'span','目标 '+target+' · '+(item.synthetic?'合成':'声明真实'),'hint');
      }
    }
  }
  async function load(s, kind) {
    if (!current(s) || s.loading.has(kind)) return;
    s.loading.add(kind);
    const isWatch = kind === 'watch', list = $('home-'+kind);
    const status = $('home-'+kind+'-status'), retry = $('home-'+kind+'-retry');
    const revision = s.revision;
    retry.hidden = true;
    list.setAttribute('aria-busy','true');
    status.textContent = '加载中…';
    try {
      const signal = AbortSignal.any([s.controller.signal, AbortSignal.timeout(10000)]);
      const result = await api(isWatch ? 'memory/watchlist' : kind==='summary' ? 'forecasts?review=summary' : 'tasks/reports?limit=5', 'GET', undefined, signal, s.scope);
      if (!current(s)) return;
      if (isWatch) watchChanged(result, s.scope);
      else if (kind==='summary') showSummary(s,result);
      else showReports(s,result);
    } catch (_) {
      if (!current(s) || (isWatch && s.revision !== revision)) return;
      status.textContent = '读取失败。' + (list.childElementCount ? '仍显示上次结果。' : '请重试。');
      retry.hidden = false;
    } finally {
      s.loading.delete(kind);
      if (current(s)) list.setAttribute('aria-busy','false');
    }
  }
  function refresh() {
    if (!current(session)) return;
    settingsSummary();
    load(session,'reports');
    load(session,'watch');
    load(session,'summary');
  }
  function leave() {
    if (!session) return;
    session.controller.abort();
    session = null;
    CommonTools.reset();
    MarketSettings.reset();
    StockLookup.leaveHome();
    RecentResearch.reset();
    PersonalWatchlist.reset();
    reports.replaceChildren();
    watch.replaceChildren();
    $('home-summary').replaceChildren();
    $('home-summary-retry').hidden = true;
    $('home-summary-status').textContent = '';
    $('home-code').value = '';
    for (const id of ['reports-status','watch-status','total','model-name','consent','feed','error']) $('home-'+id).textContent = '';
    for (const id of ['reports-retry','watch-retry','add','guide','error']) $('home-'+id).hidden = true;
    $('home-new').disabled = false;
  }
  function open() {
    const scope = AnalysisMode.capture();
    if (scope.mode !== 'standard' || !scope.owner) {
      error.textContent = '个人身份尚未就绪，请恢复记忆空间后重试。';
      error.hidden = false;
      return;
    }
    error.hidden = true;
    session = {scope, controller:new AbortController(), revision:-1, loading:new Set()};
    refresh();
  }
  const go = (value,panel) => ConsoleNavigation.navigate(value, {analysisMode:'standard', panel, focus:true});
  $('home-search').onsubmit = event => {
    event.preventDefault();
    if (current(session)) StockLookup.open($('home-code').value.trim());
  };
  $('home-new').onclick = async () => {
    const s = session;
    if (!current(s) || s.creating) return;
    s.creating = $('home-new').disabled = true;
    error.hidden = true;
    try {
      await Workbench.newAnalysis({keepDraft:true, current:() => current(s),
        signal:AbortSignal.any([s.controller.signal,AbortSignal.timeout(12000)])});
    } catch (e) {
      if (current(s)) { error.textContent = e.message; error.hidden = false; }
      else if (AnalysisMode.current(s.scope) && !s.controller.signal.aborted) notice(e.message,true);
    } finally { if (current(s)) s.creating = $('home-new').disabled = false; }
  };
  $('home-refresh').onclick = refresh;
  $('home-review').onclick = () => { if (current(session)) ForecastReview.open('all'); };
  $('home-summary-retry').onclick = () => load(session,'summary');
  $('home-reports-retry').onclick = () => load(session,'reports');
  $('home-watch-retry').onclick = () => load(session,'watch');
  $('home-manage').onclick = $('home-add').onclick = () => PersonalWatchlist.open();
  $('home-recent').onclick = () => RecentResearch.open();
  $('home-all').onclick = () => go('reports');
  $('home-guide').onclick = () => go('overview','start');
  $('home-model').onclick = () => go('settings','models');
  $('home-return').onclick = () => go('analysis');
  $('home-market').onclick = () => {
    go('analysis');
    if ($('composer-popover').hidden) $('composer-tools').click();
  };
  return {open,leave,hasWork,watchChanged};
})();
