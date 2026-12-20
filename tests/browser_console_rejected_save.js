/* Run with gstack against the disposable browser_console_fixture.py service. */
(async () => {
  const $ = id => document.getElementById(id);
  const realFetch = window.fetch;
  const name = '本机会话恢复 · Mock';
  const requests = [];
  const check = (ok, label) => { if (!ok) throw Error(label); };
  const wait = async (read, label) => {
    for (let attempt = 0; attempt < 120; attempt++) {
      const value = read();
      if (value) return value;
      await new Promise(resolve => setTimeout(resolve, 100));
    }
    throw Error('等待超时 · ' + label);
  };
  window.consoleRejectedSaveQA = {stage:'starting'};
  try {
    await wait(() => consoleConfigState === 'ready' && history.state?.analysisMode, '初始化');
    $('account-toggle').click();
    $('account-settings').click();
    await wait(() => $('model-new').checkVisibility(), '模型设置');
    $('model-new').click();
    $('model-provider').value = 'mock';
    $('model-provider').dispatchEvent(new Event('change', {bubbles:true}));
    $('model-name').value = name;
    $('model-name').dispatchEvent(new Event('input', {bubbles:true}));
    const initial = (await api('models')).length;
    window.fetch = async (url, options) => {
      if (url !== '/api/models' || options?.method !== 'POST') return realFetch(url, options);
      const first = requests.length === 0;
      const headers = new Headers(options.headers);
      if (first) headers.delete('X-CSRF-Token');
      const response = await realFetch(url, {...options, headers});
      requests.push({status:response.status, body:await response.clone().json()});
      return response;
    };
    const submit = $('model-form').querySelector('[type="submit"]');
    submit.click();
    await wait(() => !$('model-form').inert && $('desktop-model-feedback').textContent.includes('CSRF'), '拒绝提示');
    check(requests[0]?.status === 403 && requests[0].body.error?.code === 'FORBIDDEN', '控制台未收到结构化 403');
    check($('model-name').value === name && !$('model-id').value, '拒绝后模型草稿丢失');
    check((await api('models')).length === initial, '被拒绝的请求保存了模型');
    window.consoleRejectedSaveQA = {stage:'show-rejection'};
    await wait(() => window.consoleRejectedSaveContinue === 'show-rejection', '截图');
    submit.click();
    const saved = await wait(() => profiles.find(profile => profile.id === $('model-id').value), '重试成功');
    check(requests.length === 2 && requests[1].status === 201 && saved.name === name &&
      profiles.filter(profile => profile.name === name).length === 1, '重试未保存或产生了重复项');
    window.consoleRejectedSaveQA = {stage:'passed', firstStatus:403, firstCode:'FORBIDDEN',
      draftPreserved:true, rejectedWrites:0, retryStatus:201, savedId:saved.id};
  } catch (error) {
    window.consoleRejectedSaveQA = {stage:'failed', requests:requests.map(request => request.status), error:error.stack};
  } finally {
    window.fetch = realFetch;
  }
})();
