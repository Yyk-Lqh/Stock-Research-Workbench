/* Look up personal records without invoking market tools or starting analysis. */
window.StockLookup = (() => {
  const dialog = $('lookup-dialog'), form = $('lookup-form'), code = $('lookup-code'), market = $('lookup-market');
  const status = $('lookup-status'), result = $('lookup-result'), watch = $('lookup-watch');
  const exchange = {SH:'上海', SZ:'深圳', BJ:'北京'};
  let session;
  const current = s => s && session === s && dialog.open && AnalysisMode.current(s.scope);
  function clearResult() {
    result.hidden = true;
    for (const id of ['symbol','exchange','summary','detail']) $('lookup-'+id).textContent = '';
    watch.textContent = '加入自选';
    watch.disabled = false;
    if (session) session.data = null;
  }
  function reset() {
    session?.controller.abort();
    session = null;
    dialog.close();
    form.reset();
    form.inert = result.inert = $('lookup-submit').disabled = false;
    $('lookup-market-field').hidden = true;
    status.textContent = '';
    clearResult();
  }
  function open(symbol = '') {
    const scope = AnalysisMode.capture();
    if (dialog.open || scope.mode !== 'standard' || !scope.owner) return;
    session = {scope, controller:new AbortController()};
    status.textContent = '输入带市场的代码，或填写六位数字后选择市场。';
    dialog.showModal();
    code.focus();
    if (symbol) {
      code.value = symbol;
      code.dispatchEvent(new Event('input'));
      form.requestSubmit();
    }
  }
  function edit() {
    const s = session;
    if (!current(s) || s.saving) return;
    s.controller.abort();
    s.controller = new AbortController();
    clearResult();
    $('lookup-submit').disabled = false;
    const bare = /^[0-9]{6}$/.test(code.value.trim());
    $('lookup-market-field').hidden = !bare;
    status.textContent = bare && !market.value ? '请选择代码对应的市场。' : '';
  }
  code.oninput = () => { market.value = ''; edit(); };
  market.onchange = edit;
  function render(data) {
    const {symbol, latest, watched} = data;
    $('lookup-symbol').textContent = symbol;
    $('lookup-exchange').textContent = exchange[symbol.slice(-2)];
    watch.disabled = watched;
    watch.textContent = watched ? '已在自选' : '加入自选';
    $('lookup-summary').textContent = latest ? '本人报告 · ' + latest.count + ' 份' : '还没有这只证券的个人报告';
    $('lookup-detail').textContent = latest ? [
      latest.updated ? fmt(latest.updated) : '时间未知',
      latest.synthetic === true ? '合成数据' : latest.synthetic === false ? '上游声明数据' : '来源未标记',
      latest.analysis_status === 'ok' ? '分析正常' : latest.analysis_status === 'degraded' ? '分析降级' : '状态未知',
      latest.model_version
    ].filter(Boolean).join(' · ') : '可先加入自选，或新建分析填写预测资料。';
    $('lookup-preview').hidden = !latest;
    $('lookup-history').hidden = !latest || (latest.count < 2 && !latest.conversation_id);
    $('lookup-history').textContent = latest?.count === 1 ? '原会话' : '历史报告';
    result.hidden = false;
    status.textContent = symbol + ' · 查询完成';
  }
  form.onsubmit = async event => {
    event.preventDefault();
    const s = session;
    if (!current(s) || s.saving || $('lookup-submit').disabled) return;
    clearResult();
    let symbol = code.value.trim();
    if (/^[0-9]{6}$/.test(symbol)) {
      if (!market.value) {
        status.textContent = '请选择代码对应的市场。';
        market.focus();
        return;
      }
      symbol += '.' + market.value;
    }
    if (!/^(?:(SH|SZ|BJ)[0-9]{6}|[0-9]{6}\.(SH|SZ|BJ))$/i.test(symbol)) {
      status.textContent = '代码格式有误。请填写六位数字及市场，如 000001.SZ。';
      code.focus();
      return;
    }
    const signal = s.controller.signal;
    $('lookup-submit').disabled = true;
    status.textContent = '正在查询个人研究记录…';
    try {
      const data = await api('tasks/stock?' + new URLSearchParams({symbol}), 'GET', undefined,
        AbortSignal.any([signal, AbortSignal.timeout(12000)]), s.scope);
      if (current(s) && !signal.aborted) {
        s.data = data;
        render(data);
      }
    } catch (error) {
      if (current(s) && !signal.aborted) status.textContent = '查询失败，请重试。' + error.message;
    } finally {
      if (current(s) && !signal.aborted) $('lookup-submit').disabled = false;
    }
  };
  async function change(start) {
    const s = session;
    if (!current(s) || s.saving || !s.data) return;
    const {symbol, revision} = s.data;
    s.saving = form.inert = result.inert = true;
    status.textContent = start ? '正在保存原草稿并新建分析…' : '正在加入自选…';
    const signal = AbortSignal.any([s.controller.signal, AbortSignal.timeout(12000)]);
    try {
      if (!start) {
        const updated = await api('memory/watchlist', 'PUT', {symbol, revision, action:'add'}, signal, s.scope);
        if (current(s)) {
          window.ResearchHome?.watchChanged(updated, s.scope);
          s.data.watched = true;
          render(s.data);
          status.textContent = symbol + ' 已加入自选。';
        }
        return;
      }
      s.starting = true;
      const cid = await Workbench.newAnalysis({keepDraft:true, current:() => current(s), signal});
      if (!current(s)) return;
      if (!cid || cid !== $('conversation-id').value) throw Error('会话已切换，未填写标的。');
      reset();
      const subject = $('p-subject');
      subject.value = symbol;
      subject.dispatchEvent(new Event('input', {bubbles:true}));
      AnalysisInput.open('input');
      subject.focus();
      subject.scrollIntoView({block:'nearest'});
      notice('已填写 ' + symbol + '，请核对预测资料。');
    } catch (error) {
      if (!current(s)) return;
      if (!start && error.status === 409) {
        clearResult();
        status.textContent = '自选股已在其他窗口更新，请重新查询后再添加。';
      } else status.textContent = error.message;
    } finally {
      if (current(s)) s.starting = s.saving = form.inert = result.inert = false;
    }
  }
  $('lookup-preview').onclick = () => {
    const s = session;
    if (current(s) && s.data?.latest) WorkflowChat.showTaskReport(s.data.latest.id, s.scope, () => current(s), s.controller.signal);
  };
  $('lookup-history').onclick = () => {
    if (current(session) && session.data) RecentResearch.open(session.data.symbol, reset);
  };
  $('lookup-new').onclick = () => change(true);
  watch.onclick = () => change(false);
  $('lookup-close').onclick = reset;
  dialog.onclose = () => { if (!dialog.open) reset(); };
  function leaveHome() {
    // Selecting a newly created conversation switches views before the code is filled.
    if (session && !session.starting) reset();
  }
  return {open, reset, leaveHome};
})();
