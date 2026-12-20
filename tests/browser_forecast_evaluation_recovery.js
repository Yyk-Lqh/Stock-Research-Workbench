/* Run with gstack against browser_console_fixture.py --forecast-fixtures. */
(async () => {
  const byId = id => document.getElementById(id);
  const fetchNormally = window.fetch;
  const timeoutNormally = AbortSignal.timeout;
  const observe = {};
  const wait = async (check, label) => {
    for (let attempt = 0; attempt < 120; attempt++) {
      const result = check();
      if (result) return result;
      await new Promise(resolve => setTimeout(resolve, 100));
    }
    throw new Error('等待超时 · ' + label);
  };
  const button = label => [...byId('forecast-detail').querySelectorAll('button')].find(el => el.textContent === label);
  let releaseSave;
  window.forecastEvaluationRecoveryQA = {stage:'starting'};
  try {
    await wait(() => history.state?.analysisMode && window.ForecastUI, '控制台初始化');
    document.querySelector('#rail-modes [data-desktop-mode="hall"]').click();
    document.querySelector('[data-view="records"]').click();
    document.querySelector('[data-record-tab="forecasts"]').click();
    const filter = byId('forecast-state');
    filter.value = 'due';
    filter.dispatchEvent(new Event('change'));
    const row = await wait(() => byId('forecast-list').querySelector('button'), '待观测预测');
    row.focus();
    row.click();
    const editor = await wait(() => byId('observation-content'), '观察录入');
    editor.closest('details').open = true;
    const method = document.getElementById('observation-method');
    method.value = 'import';
    method.dispatchEvent(new Event('change', {bubbles:true}));
    const path = 'tasks/browser-due/forecast';
    const {record} = await api(path);
    const definition = record.definition;
    const observation = JSON.stringify({schema_version:'1',subject:record.prediction.subject,metric:definition.metric,
      unit:definition.unit,value:112,observed_at:definition.target_at,available_at:definition.target_at,
      source:'gstack synthetic receipt recovery',synthetic:true});
    editor.value = observation;
    editor.dispatchEvent(new Event('input', {bubbles:true}));
    byId('observation-preview').click();
    const save = await wait(() => byId('observation-save'), '可保存的预览');
    let committed, replayed, rejectDetail = false;
    const requests = [];
    window.fetch = async (url, options) => {
      if (url === '/api/' + path && rejectDetail) {
        rejectDetail = false;
        return new Response('<p>temporarily unavailable</p>', {status:502, headers:{'Content-Type':'text/html'}});
      }
      const response = await fetchNormally(url, options);
      if (url !== '/api/' + path + '/evaluate') return response;
      requests.push(options.body);
      const body = await response.clone().json();
      if (requests.length === 1) {
        committed = body;
        await new Promise((_, reject) => {
          options.signal.addEventListener('abort', () => reject(options.signal.reason), {once:true});
          releaseSave = () => timeout.abort(new DOMException('fixture receipt timeout', 'TimeoutError'));
        });
      }
      replayed = body;
      rejectDetail = true;
      return response;
    };

    const timeout = new AbortController();
    AbortSignal.timeout = milliseconds => {
      observe.saveTimeoutMs = milliseconds;
      return timeout.signal;
    };
    save.click();
    AbortSignal.timeout = timeoutNormally;
    await wait(() => releaseSave, '服务端写入后延迟回执');
    observe.inputLockedWhileSaving = editor.disabled && byId('observation-preview').disabled;
    releaseSave();
    await wait(() => !save.disabled, '丢失响应后恢复操作');
    observe.firstMessage = byId('observation-status').textContent;
    observe.observationPreserved = editor.value === observation;
    save.click();
    const retry = await wait(() => button('重试详情'), '保存已确认但详情暂不可读');
    observe.acknowledgement = byId('forecast-detail').textContent.includes('评估已保存');
    observe.readFailure = byId('forecast-detail').textContent.includes('HTTP 502');
    observe.viewport = innerWidth;
    observe.noHorizontalOverflow = document.documentElement.scrollWidth <= innerWidth;
    window.forecastEvaluationRecoveryQA = {stage:'saved-detail-unavailable', ...observe};
    await wait(() => window.forecastEvaluationRecoveryContinue === 'saved-detail-unavailable', '保留确认状态截图');
    retry.click();
    await wait(() => byId('forecast-detail').querySelector('.forecast-receipt'), '详情恢复');
    observe.receiptId = committed?.evaluation?.evaluation_id;
    observe.sameRequest = requests.length === 2 && requests[0] === requests[1];
    observe.sameReceipt = Boolean(observe.receiptId && observe.receiptId === replayed?.evaluation?.evaluation_id);
    window.fetch = fetchNormally;
    observe.archivedReceipts = (await api(path)).evaluations.length;
    await wait(() => !row.isConnected && !byId('forecast-refresh').disabled, '重新读取待观测筛选');
    button('返回预测列表').click();
    observe.returnFocus = document.activeElement.id || document.activeElement.tagName;
    const passed = observe.inputLockedWhileSaving && observe.saveTimeoutMs === 20000 &&
      observe.firstMessage.includes('尚未确认') && observe.firstMessage.includes('超时') &&
      observe.observationPreserved && observe.acknowledgement && observe.readFailure &&
      observe.sameRequest && observe.sameReceipt && observe.archivedReceipts === 1 &&
      observe.noHorizontalOverflow && observe.returnFocus === 'forecast-records-title';
    window.forecastEvaluationRecoveryQA = {stage:passed ? 'passed' : 'failed', ...observe};
  } catch (error) {
    window.forecastEvaluationRecoveryQA = {stage:'failed', error:error.stack, ...observe};
  } finally {
    releaseSave?.();
    window.fetch = fetchNormally;
    AbortSignal.timeout = timeoutNormally;
  }
})();
