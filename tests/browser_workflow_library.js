/* Run via gstack /browse only on the local fixture. */
(() => {
  if (location.origin !== 'http://127.0.0.1:19618') throw Error('Use the library fixture');
  const assert = (test, message) => { if (!test) throw Error(message); };
  const wait = async (check, label) => {
    for (let i=0; i<260; i++) {
      const value = check();
      if (value) return value;
      await new Promise(resolve => setTimeout(resolve, 80));
    }
    throw Error('Timeout · ' + label);
  };
  const stage = async name => {
    window.libraryQA = {stage:name};
    await wait(() => window.libraryContinue === name, 'capture ' + name);
  };
  const click = (host, title) => {
    const button = [...host.querySelectorAll('button')].find(b => b.textContent.trim() === title && !b.disabled && b.offsetWidth);
    assert(button, 'Missing ' + title);
    button.click();
    return button;
  };
  const set = (field, value) => {
    field.value = value;
    assert(field.value === value, 'Missing ' + value);
    field.dispatchEvent(new Event('input', {bubbles:true}));
  };
  const picker = () => document.querySelector('.wfcat-template-dialog[open]');
  const option = id => picker()?.querySelector('[data-template="' + id + '"]');
  const open = async () => {
    const button = await wait(() => [...document.querySelectorAll('.wfcat-create [data-choose-template]')]
      .find(b => b.offsetWidth && !b.disabled), 'catalog');
    button.click();
    await wait(() => option('stock-forecast-review'), 'templates');
  };
  window.libraryQA = {stage:'starting'};
  const original = window.fetch;
  (async () => {
    await wait(() => memoryKey && consoleConfigState === 'ready', 'identity');
    applyTheme('light', false);
    await open();
    assert(picker().querySelectorAll('[data-template]').length >= 9 && option('stock-prediction-analysis'), 'Missing built-ins');
    click(picker(), '行情分析');
    assert(option('stock-close-alert')?.textContent.includes('收盘波动风险监测'), '缺少风险监测');
    await stage('close-alert');
    const list = option('stock-watchlist');
    assert(list?.textContent.includes('三只自选股收盘复盘'), '未列出自选股复盘');
    click(list, '检查依赖');
    await wait(() => list.textContent.includes('配置校验通过'), '自选股依赖检查');
    list.scrollIntoView({block:'center'});
    await stage('watchlist');
    const daily = option('stock-daily-review');
    assert(daily?.textContent.includes('每日市场复盘'), 'Missing breadth template');
    click(daily, '检查依赖');
    await wait(()=>daily.textContent.includes('配置校验通过'), 'Daily validation');
    click(daily, '创建并打开');
    const dailyFlow = await wait(()=>!picker() && DesktopWorkbench.canvasSnapshot()?.definition, 'Daily copy');
    assert(dailyFlow.name.includes('每日市场复盘 副本'), 'Wrong market template');
    (await wait(()=>document.querySelector('[data-workflow-node="breadth"]'), 'Breadth node')).click();
    $('workflow-node-config-tab').click();
    await wait(()=>$('desktop-node-config').querySelector('[data-config-key="quotes"]')?.value==='request.quotes', 'Quotes binding');
    click($('desktop-focus'), '运行流程');
    const dailyForm = await wait(()=>document.querySelector('[data-workflow-run-form][open] form'), 'Daily form');
    const quotes = dailyForm.elements.namedItem('quotes');
    assert(quotes.value.includes('合成日线 A') && dailyForm.elements.namedItem('basis').value==='不复权','Missing defaults');
    set(quotes,quotes.value.replace('10.50','10.70').replaceAll(',','\t'));
    await stage('daily-input');
    dailyForm.requestSubmit();
    const dailyPanel = $('desktop-node-runtime');
    await wait(()=>dailyPanel.textContent.includes('有效 3 / 5') && dailyPanel.textContent.includes('未提供行情'), 'Coverage');
    click(dailyPanel, '查看流程输出');
    const dailyReport = await wait(()=>document.querySelector('dialog[aria-label="流程输出"][open]'), 'Daily report');
    const chart = dailyReport.querySelector('.breadth-bar');
    assert(chart?.children.length===3 && dailyReport.querySelectorAll('.breadth-row').length===3 &&
      dailyReport.textContent.includes('上涨 7%') && dailyReport.textContent.includes('复权口径不同或未知'), 'Wrong breadth output');
    await stage('daily-report');
    const rawData=chart.parentElement.querySelector('details');
    rawData.querySelector('summary').click();
    const breadth=JSON.parse(rawData.querySelector('pre').textContent).breadth;
    assert(rawData.open && breadth.valid[0].source==='合成日线 A' && breadth.missing[0]==='000005.SZ' &&
      breadth.excluded[0].rows[0].line===5,'Daily evidence missing');
    click(dailyReport, '关闭');
    $('workflow-canvas-nav').click();
    await open();
    click(picker(), '协同研究');
    assert(option('stock-joint-review')?.textContent.includes('研究与风控联合复核'), '联合复核模板没有归入协同研究');
    const research = option('stock-research');
    assert(research && !option('stock-forecast-review') && research.textContent.includes('知识库'), 'Research filtering');
    click(research, '检查依赖');
    await wait(() => research.textContent.includes('日线插件可用'), 'Local market check');
    const industry = option('stock-industry-review');
    assert(industry?.textContent.includes('同业营收比较'), 'Missing industry template');
    click(industry, '检查依赖');
    await wait(()=>industry.textContent.includes('配置校验通过'), 'Industry validation');
    click(industry, '创建并打开');
    const savedIndustry = await wait(()=>!picker() && DesktopWorkbench.canvasSnapshot()?.definition, 'Industry copy');
    assert(savedIndustry.name.includes('同业营收比较 副本'), 'Wrong template copy');
    const compare = await wait(()=>document.querySelector('[data-workflow-node="compare"]'), 'Compare node');
    compare.click();
    $('workflow-node-config-tab').click();
    await wait(()=>$('desktop-node-config').querySelector('[data-config-key="samples"]')?.value==='request.samples','Sample binding');
    click($('desktop-focus'), '运行流程');
    const peerForm = await wait(()=>document.querySelector('[data-workflow-run-form][open] form'), 'Sample form');
    const samples = peerForm.elements.namedItem('samples');
    assert(samples.value.includes('合成公告 A') && samples.value.includes('营收同比(%)'), 'Sample defaults missing');
    set(samples,samples.value.replace('累计,8,','累计,-6,'));
    await stage('industry-input');
    peerForm.requestSubmit();
    const panel = $('desktop-node-runtime');
    await wait(()=>panel.textContent.includes('13 个百分点') && panel.textContent.includes('行业不同'), 'Industry output');
    click(panel,'查看流程输出');
    const peerReport = await wait(()=>document.querySelector('dialog[aria-label="流程输出"][open]'), 'Industry report');
    const peerText = peerReport.querySelector('.wfchat-answer');
    assert(peerText.textContent.includes('同业中位数 -3%') && peerText.textContent.includes('合成公告 C'), 'Peer comparison or source missing');
    const peerData = JSON.parse(peerReport.querySelector('.wfchat-output:last-child pre').textContent).comparison;
    assert(peerData.peer_count===2 && peerData.difference_pp===13 && peerData.excluded_count===1, 'Peer output mismatch');
    await stage('industry-report');
    click(peerReport,'关闭');
    $('workflow-canvas-nav').click();
    await open();
    click(picker(), '全部');
    click(picker(), '仅看可运行');
    assert(option('stock-market-recovery') && option('stock-market-snapshot'), 'Missing runnable market flows');
    await stage('library-picker');
    click(picker(), '预测报告');
    const forecast = option('stock-forecast-review');
    assert(forecast && option('system') && !option('stock-market-snapshot'), 'Forecast filtering');
    click(forecast, '检查依赖');
    await wait(() => forecast.textContent.includes('配置校验通过'), 'Local preflight');
    await stage('library-check');
    let copies = 0, runs = 0;
    window.fetch = async (url, init) => {
      if (url === '/api/workflows/definitions' && init?.method === 'POST') {
        if (++copies === 1) throw Error('模拟写入失败');
      }
      if ((url === '/api/tasks' || /^\/api\/workflows\/definitions\/[^/]+\/runs$/.test(url)) && init?.method === 'POST') runs++;
      return original(url, init);
    };
    click(forecast, '创建并打开');
    await wait(() => forecast.textContent.includes('模拟写入失败'), 'Error and retry');
    click(forecast, '创建并打开').click();
    const copy = await wait(() => !picker() && DesktopWorkbench.canvasSnapshot()?.definition, 'Created copy');
    assert(copies === 2 && !runs && copy.id !== 'stock-forecast-review' && copy.name === '单次预测复盘报告 副本', 'Copy isolation');
    const items = (await api('workflows/definitions')).items;
    assert(items.filter(item => item.id === copy.id && !item.builtin).length === 1 &&
      items.some(item => item.id === 'stock-forecast-review' && item.builtin), 'Saved copy missing');
    click($('desktop-focus'), '运行流程');
    const form = await wait(() => document.querySelector('[data-workflow-run-form][open] form'), 'Run inputs');
    const values = {symbol:'600519.SH', period:'2026-11-02 至 2026-11-06', forecast:'2.5', observed:'-1.2', evidence:'模拟预测单 A01 与样例收盘记录'};
    for (const [key, value] of Object.entries(values)) set(form.elements[key], value);
    await stage('library-parameters');
    form.requestSubmit();
    const runtime = $('desktop-node-runtime');
    await wait(() => runtime.textContent.includes('-3.7') && runtime.textContent.includes('不一致'), 'Review output');
    assert(runs === 1, 'Unexpected run count ' + runs);
    click(runtime, '查看流程输出');
    const report = await wait(() => document.querySelector('dialog[aria-label="流程输出"][open]'), 'Report dialog');
    const visible = report.querySelector('.wfchat-answer');
    assert(visible.checkVisibility() && visible.textContent.includes('-3.7 个百分点') &&
      visible.textContent.includes('方向不一致') && visible.textContent.includes(values.evidence), 'Report not visible');
    const output = JSON.parse(report.querySelector('.wfchat-output:last-child pre').textContent);
    assert(output.actual_minus_forecast_pp === -3.7 && output.absolute_error_pp === 3.7, 'Receipt mismatch');
    await stage('library-report');
    click(report, '关闭');
    $('workflow-canvas-nav').click();
    await open();
    click(picker(), '人工复核');
    click(option('stock-market-recovery'), '在对话中使用');
    const symbol = await wait(() => $('workflow-chat-input-symbol') && !$('workflow-chat-send').disabled &&
      $('workflow-chat-input-symbol'), 'Ticker input');
    set(symbol, 'INVALID');
    $('workflow-chat-send').click();
    const messages = $('workflow-chat-messages');
    const review = await wait(() => messages.querySelector('.workflow-human-action'), 'Manual review');
    assert(review.textContent.includes('INVALID_SYMBOL'), 'Original error missing');
    set(review.querySelector('textarea'), '代码需更正，暂缓引用该行情。');
    await stage('library-review');
    click(review, '提交复核意见');
    const completed = await wait(() => [...messages.querySelectorAll('[data-run]')].find(run =>
      run.querySelector('.wfchat-run-head strong')?.textContent === '已完成' && run.textContent.includes('人工复核意见')), 'Manual result');
    const receipt = await api('workflows/definitions/stock-market-recovery/runs/' + completed.dataset.run);
    const result = receipt.task.artifacts[0].parts[0].data.workflow_outputs[0].value;
    assert(result.issue.code === 'INVALID_SYMBOL' && result.manual_note.includes('暂缓引用') && !result.quote, 'Incorrect manual receipt');
    await stage('library-resumed');
    window.libraryQA = {stage:'passed', daily:{id:dailyFlow.id,breadth}, industry:{id:savedIndustry.id, comparison:peerData}, savedCopies:copies-1, runs, difference:output.actual_minus_forecast_pp, reason:result.issue.code};
  })().catch(error => { window.libraryQA = {stage:'failed', error:error.stack}; }).finally(() => { window.fetch = original; });
})();
