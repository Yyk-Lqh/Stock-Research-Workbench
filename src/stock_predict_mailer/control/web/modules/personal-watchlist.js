/* Only user actions in the ordinary analysis panel can change this list. */
window.PersonalWatchlist = (() => {
  const dialog = $('watch-dialog'), input = $('watch-symbol'), list = $('watch-list');
  const status = $('watch-status'), refresh = $('watch-refresh'), subject = $('p-subject');
  let session;
  const current = s => s && session === s && dialog.open && AnalysisMode.current(s.scope);
  function reset() {
    session = null;
    dialog.close();
    list.replaceChildren();
    input.value = status.textContent = $('watch-count').textContent = '';
  }
  function choose(s, symbol) {
    if (!current(s) || s.busy || $('task-form').inert) return;
    if (document.body.dataset.view === 'home') {
      reset();
      StockLookup.open(symbol);
      return;
    }
    let payload;
    try { payload = JSON.parse($('task-data').value); } catch (_) { /* keep the raw draft intact */ }
    if (!payload || typeof payload !== 'object' || Array.isArray(payload) ||
        (payload.prediction != null && (typeof payload.prediction !== 'object' || Array.isArray(payload.prediction)))) {
      status.textContent = '请先修正分析资料中的原始 JSON。';
      return;
    }
    const previous = AnalysisInput.currentPrediction();
    const boundDirection = previous?.direction && previous.subject && previous.subject !== symbol &&
      (!payload.prediction || previous.synthetic !== true);
    if (subject.disabled || numericPrediction || Number.isFinite(previous?.value) || boundDirection ||
        payload.context || payload.chart_data || facts.length || payload.evaluation_definition) {
      status.textContent = '已有绑定标的的资料。请新建分析后再从自选股填写。';
      return;
    }
    if (!payload.prediction && previous?.subject === symbol) {
      reset();
      return;
    }
    payload.prediction ??= readPrediction();
    payload.prediction.subject = symbol;
    subject.value = symbol;
    subject.removeAttribute('aria-invalid');
    subject.setCustomValidity('');
    $('task-data').value = JSON.stringify(payload, null, 2);
    $('task-data').dispatchEvent(new Event('input', {bubbles:true}));
    reset();
    $('prediction-editor').open = true;
    subject.focus();
    subject.scrollIntoView({block:'nearest'});
    notice('已填写 ' + symbol + '，请核对预测方向、日期与模型。');
  }
  function button(label, fn) {
    const b = document.createElement('button');
    b.type = 'button';
    b.className = 'btn';
    b.textContent = label;
    b.onclick = fn;
    return b;
  }
  function render(s) {
    list.replaceChildren();
    const {symbols, limit} = s.data;
    $('watch-count').textContent = symbols.length + ' / ' + limit;
    if (!symbols.length) text(list, 'p', '还没有自选股。添加后可在这里选择分析标的。', 'hint');
    for (const symbol of symbols) {
      const row = text(list, 'div', '', 'plugin-dialog-head');
      row.setAttribute('role', 'listitem');
      const select = button(symbol, () => choose(s, symbol));
      select.dataset.watchSymbol = symbol;
      select.setAttribute('aria-label', (document.body.dataset.view === 'home' ? '查询标的 ' : '填写标的 ') + symbol);
      const market = {SH:'上海', SZ:'深圳', BJ:'北京'}[symbol.slice(-2)];
      const remove = button('移除', () => {
        if (!current(s) || s.busy) return;
        const confirm = button('确认移除', () => request(s, 'remove', symbol));
        confirm.setAttribute('aria-label', '确认移除 ' + symbol);
        const cancel = button('取消', () => { render(s); input.focus(); });
        row.replaceChildren(symbol, confirm, cancel);
        cancel.focus();
      });
      remove.setAttribute('aria-label', '移除 ' + symbol);
      row.append(select);
      text(row, 'span', market, 'hint');
      const history = button('历史报告', () => {
        if (current(s) && !s.busy) RecentResearch.open(symbol);
      });
      history.setAttribute('aria-label', '查看历史报告 ' + symbol);
      row.append(history, remove);
    }
  }
  async function request(s, action, symbol) {
    if (!current(s) || s.busy || (action && !s.data)) return;
    s.busy = true;
    list.inert = refresh.disabled = $('watch-add').disabled = true;
    input.readOnly = true;
    status.textContent = action ? '正在保存…' : '正在读取清单…';
    const body = action ? {revision:s.data.revision, action, symbol} : undefined;
    try {
      const next = await api('memory/watchlist', action ? 'PUT' : 'GET', body, AbortSignal.timeout(12000), s.scope);
      if (!current(s)) return;
      const same = next.revision === s.data?.revision;
      s.data = next;
      window.ResearchHome?.watchChanged(next, s.scope);
      render(s);
      if (action === 'add') input.value = '';
      status.textContent = !action ? '支持沪、深、北市场代码。' : action === 'remove' ?
        '已移除 ' + symbol : same ? '该证券已在自选股中。' : '已添加 ' + next.symbols.at(-1);
      if (action) input.focus();
    } catch (error) {
      if (!current(s)) return;
      if (error.status === 400 && action) {
        status.textContent = error.message.replace(/^INVALID_INPUT · /, '');
        input.focus();
        return;
      }
      s.data = null;
      list.replaceChildren();
      $('watch-count').textContent = '';
      status.textContent = error.status === 409 ? '其他窗口已更新自选股，请刷新后重试。' :
        '操作失败，请刷新后重试。' + error.message;
    } finally {
      if (current(s)) {
        s.busy = list.inert = input.readOnly = refresh.disabled = false;
        $('watch-add').disabled = !s.data;
      }
    }
  }
  function open() {
    const scope = AnalysisMode.capture();
    if (scope.mode !== 'standard' || dialog.open || $('task-form').inert) return;
    session = {scope};
    const home = document.body.dataset.view === 'home';
    input.value = home ? '' : subject.value.trim();
    $('watch-help').textContent = home ? '选择代码可查询本人研究记录。行情查询需单独授权。' :
      '选择代码仅填写分析标的。请核对预测资料，行情查询需单独授权。';
    dialog.showModal();
    input.select();
    return request(session);
  }
  dialog.onclose = () => { if (!dialog.open) reset(); };
  $('watch-close').onclick = reset;
  refresh.onclick = () => request(session);
  $('watch-form').onsubmit = event => {
    event.preventDefault();
    request(session, 'add', input.value);
  };
  return {open, reset};
})();
