/* Run with gstack against browser_console_fixture.py --forecast-fixtures. */
(async () => {
  const $ = id => document.getElementById(id);
  const realFetch = window.fetch;
  const check = (value, message) => { if (!value) throw new Error(message); };
  async function wait(read, label) {
    for (let attempt = 0; attempt < 120; attempt++) {
      if (read()) return;
      await new Promise(resolve => setTimeout(resolve, 100));
    }
    throw new Error('等待超时 · ' + label);
  }
  window.forecastDetailRefreshQA = {stage:'starting'};
  try {
    await wait(() => history.state?.analysisMode && window.ForecastUI, '控制台初始化');
    document.querySelector('#rail-modes [data-desktop-mode="hall"]').click();
    document.querySelector('[data-view="records"]').click();
    document.querySelector('[data-record-tab="forecasts"]').click();
    const filter = $('forecast-state');
    filter.value = 'due';
    filter.dispatchEvent(new Event('change'));
    await wait(() => $('forecast-list').querySelector('button'), '待观测列表');
    $('forecast-list').querySelector('button').click();
    await wait(() => $('observation-content'), '预测详情');
    const editor = $('observation-content');
    editor.closest('details').open = true;
    const method = document.getElementById('observation-method');
    method.value = 'import';
    method.dispatchEvent(new Event('change', {bubbles:true}));
    editor.value = '尚在整理的观测原文';
    editor.dispatchEvent(new Event('input', {bubbles:true}));
    const path = 'tasks/browser-due/forecast';
    const {record} = await api(path);
    const definition = record.definition;
    const observation = {schema_version:'1',subject:record.prediction.subject,metric:definition.metric,
      unit:definition.unit,value:112,observed_at:definition.target_at,available_at:definition.target_at,
      source:'independently submitted synthetic observation',synthetic:true};
    const result = await api(path + '/preview', 'POST', {observation});
    const saved = await api(path + '/evaluate', 'POST', {preview:{observation,as_of:result.as_of},
      forecast_record_id:result.forecast_record_id, observation_id:result.observation_id, preview_id:result.preview_id});
    check(saved.persisted && !$('forecast-detail').querySelector('.forecast-receipt'), '外部评估未创建或详情已经改变');

    let detailReads = 0;
    window.fetch = (url, options) => {
      if (url === '/api/' + path && ++detailReads === 1) {
        return Promise.resolve(new Response('<p>unavailable</p>', {status:502}));
      }
      return realFetch(url, options);
    };
    $('record-refresh').click();
    await wait(() => $('forecast-detail').textContent.includes('HTTP 502') && !$('record-refresh').disabled,
      '显示详情刷新失败');
    check($('observation-content') === editor && editor.value === '尚在整理的观测原文', '刷新失败覆盖了草稿');
    $('record-refresh').click();
    await wait(() => $('forecast-detail').querySelector('.forecast-receipt'), '显示新回执');
    check($('observation-content') === editor && editor.value === '尚在整理的观测原文' && editor.closest('details').open,
      '刷新成功覆盖了草稿或收起了录入区');
    check(!$('forecast-detail').textContent.includes('HTTP 502') && detailReads === 2, '刷新未恢复或重复读详情');
    window.fetch = (url, options) => url === '/api/' + path
      ? Promise.resolve(new Response(JSON.stringify({error:{code:'FORBIDDEN',message:'任务权限已撤销'}}), {status:403}))
      : realFetch(url, options);
    $('record-refresh').click();
    await wait(() => $('forecast-detail').textContent.includes('FORBIDDEN'), '权限读取失败');
    check(!$('observation-content') && !$('forecast-detail').querySelector('.forecast-receipt'), '权限失效后仍显示原详情');
    window.forecastDetailRefreshQA = {stage:'passed', detailReads, cachedDetailClearedAfterDenial:true,
      receiptId:saved.evaluation.evaluation_id};
  } catch (error) {
    window.forecastDetailRefreshQA = {stage:'failed', error:error.stack};
  } finally {
    window.fetch = realFetch;
  }
})();
