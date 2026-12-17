/* Disposable ordinary-mode console. Run with the gstack /browse fixture. */
(() => {
  if (location.origin !== 'http://127.0.0.1:19574') throw Error('Use the disposable watchlist fixture');
  const state = window.personalWatchQA = {stage:'running', checks:[], writes:0, tasks:0};
  const assert = (value, message) => { if (!value) throw Error(message); };
  const original = window.fetch;
  window.fetch = (path, options) => {
    if (path === '/api/tasks' && options?.method === 'POST') state.tasks++;
    if (path === '/api/memory/watchlist' && options?.method === 'PUT') state.writes++;
    return original(path, options);
  };
  const wait = async (fn, label) => {
    const end = Date.now()+30000;
    do {
      if (fn()) return;
      await new Promise(resolve => setTimeout(resolve, 55));
    } while (Date.now()<end);
    throw Error(label + ' / ' + $('watch-status').textContent);
  };
  const shot = async stage => {
    state.stage = stage;
    await wait(() => window.personalWatchContinue === stage, stage);
  };
  const listHistory = symbol => document.querySelector('[aria-label="查看历史报告 '+symbol+'"]').click();
  const items = () => [...document.querySelectorAll('[data-watch-symbol]')];
  const symbols = () => items().map(el=>el.dataset.watchSymbol).join(',');
  const dialog = $('watch-dialog'), code = $('watch-symbol');
  async function open() {
    $('prediction-editor').open = true;
    AnalysisInput.open('input');
    await wait(() => $('watch-open').checkVisibility() && !$('watch-open').disabled, 'watchlist shortcut');
    $('watch-open').click();
    await wait(() => dialog.open && !$('watch-add').disabled, 'load');
  }
  async function add(value) {
    code.value = value;
    $('watch-form').requestSubmit();
    await wait(() => !$('watch-refresh').disabled, 'save');
  }
  (async () => {
    await wait(() => memoryKey && consoleConfigState === 'ready', 'initialize');
    ConsoleNavigation.navigate('analysis',{analysisMode:'standard'});
    await wait(() => AnalysisMode.active()==='standard' && !$('task-form').inert, 'standard mode');
    const saved = sessionStorage.getItem('watch-reload');
    if (!saved) {
      await Workbench.newAnalysis();
      await open();
      assert(!items().length, 'initial list was not empty');
      await add('bad');
      assert($('watch-status').textContent.includes('六位') && !$('watch-add').disabled, 'invalid symbol recovery');
      await add('sh600519');
      await add('600519.SH');
      await add('000001.SZ');
      assert(symbols()==='600519.SH,000001.SZ', 'duplicate or alias');
      const scope = AnalysisMode.capture();
      await api('memory/watchlist','PUT',{revision:2,action:'add',symbol:'830001.BJ'},undefined,scope);
      await add('600000.SH');
      assert($('watch-status').textContent.includes('其他窗口') && !items().length, 'stale write accepted');
      $('watch-refresh').click();
      await wait(() => items().length===3, 'recover conflict');
      assert(code.value==='600000.SH', 'lost input after conflict');
      code.value='';
      await shot('personal-list');
      listHistory('000001.SZ');
      await wait(() => $('recent-dialog').open && $('recent-status').textContent.includes('暂无已完成'), 'empty history');
      assert($('recent-status').textContent.includes('000001.SZ') && $('recent-back').hidden, 'empty subject mismatch');
      $('recent-close').click();
      assert(dialog.open && items().length===3, 'watchlist lost after empty history');
      assert(state.tasks===0, 'saving a watchlist started a task');
      sessionStorage.setItem('watch-reload', JSON.stringify({writes:state.writes}));
      state.stage='reload';
      return;
    }
    state.writes += JSON.parse(saved).writes;
    sessionStorage.removeItem('watch-reload');
    await open();
    assert(symbols()==='600519.SH,000001.SZ,830001.BJ','persisted list');
    state.checks.push('invalid, alias, duplicate, stale revision, refresh and reload');
    const remove = () => document.querySelector('[aria-label="移除 830001.BJ"]').click();
    remove();
    document.activeElement.click();
    assert(items().length===3,'cancel removal');
    remove();
    document.querySelector('[aria-label="确认移除 830001.BJ"]').click();
    await wait(() => $('watch-status').textContent.includes('已移除'), 'remove');
    $('watch-close').click();
    await Workbench.newAnalysis();
    $('conversation-message').value='核对我的预测';
    $('p-model-version').value='synthetic-23';
    $('p-model-version').dispatchEvent(new Event('input',{bubbles:true}));
    const before=JSON.parse($('task-data').value);
    await open();
    assert(symbols()==='600519.SH,000001.SZ', 'removal did not persist');
    items()[0].click();
    before.prediction.subject='600519.SH';
    assert(!dialog.open && $('p-subject').value==='600519.SH' && $('conversation-message').value==='核对我的预测' &&
      JSON.stringify(before)===JSON.stringify(JSON.parse($('task-data').value)), 'prefill overwrote draft');
    await wait(() => $('notice').hidden, 'notice');
    await shot('personal-filled');
    state.checks.push('cancel, confirm, draft preservation and prefill');
    before.prediction.direction='up';
    before.prediction.synthetic=false;
    $('task-data').value=JSON.stringify(before);
    await open();
    items()[1].click();
    assert(dialog.open && $('watch-status').textContent.includes('新建分析') &&
      $('task-data').value===JSON.stringify(before),'directional prediction was relabeled');
    $('watch-close').click();
    delete before.prediction.direction;
    before.chart_data={series:[]};
    $('task-data').value=JSON.stringify(before);
    await open();
    items()[1].click();
    assert(dialog.open && $('watch-status').textContent.includes('新建分析') &&
      $('task-data').value===JSON.stringify(before),'chart was relabeled');
    const second=await api('memory/access','POST',{});
    await useMemoryKey(second.key,{owner:second.owner});
    assert(!dialog.open && !items().length && !code.value,'old identity visible');
    ConsoleNavigation.navigate('analysis',{analysisMode:'standard'});
    await wait(() => AnalysisMode.active()==='standard' && !$('task-form').inert, 'new owner standard mode');
    await open();
    assert(!items().length,'wrong owner');
    $('watch-close').click();
    assert(!state.tasks,'watchlist started a task');
    state.checks.push('directional prediction and chart guards, identity isolation and no automatic execution');
    state.stage='passed';
  })().catch(error=>{state.stage='failed';state.error=String(error);state.stack=error.stack;});
})();
