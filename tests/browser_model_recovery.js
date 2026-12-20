/* Use gstack against the disposable console fixture. All configured models are Mock. */
(async () => {
  const realFetch = window.fetch;
  const $ = id => document.getElementById(id);
  const assert = (condition, message) => { if (!condition) throw Error(message); };
  const wait = async (read, label) => {
    for (let attempt = 0; attempt < 120; attempt++) {
      const value = read();
      if (value) return value;
      await new Promise(resolve => setTimeout(resolve, 100));
    }
    throw Error('等待超时 · ' + label);
  };
  const choice = label => [...document.querySelectorAll('#composer-popover button')].find(button => button.textContent === label);
  const choose = label => {
    ComposerControls.openModels();
    const row = choice(label);
    assert(row, '缺少模型选项 · ' + label);
    row.click();
  };
  const clickRail = selector => {
    const drawer = $('sidebar-toggle');
    if (drawer.checkVisibility() && drawer.getAttribute('aria-expanded') === 'false') drawer.click();
    const entry = $('sidebar').querySelector(selector);
    assert(entry?.checkVisibility() && !entry.closest('[inert]'), '导航入口不可访问');
    entry.click();
  };
  const observation = {viewport:innerWidth};
  window.modelRecoveryQA = {stage:'starting'};
  try {
    await wait(() => consoleConfigState === 'ready' && history.state?.analysisMode && memoryKey, '初始化');
    clickRail('#rail-modes [data-desktop-mode="hall"]');
    const prior = $('conversation-id').value;
    clickRail('#new-analysis');
    await wait(() => $('conversation-id').value && $('conversation-id').value !== prior, '新会话');
    const fallback = await api('models', 'POST', {name:'工作区默认 Mock',provider:'mock'});
    const temporary = await api('models', 'POST', {name:'本轮临时 Mock',provider:'mock'});
    await api('settings', 'PUT', {...settings, default_model_id:fallback.id});
    await refresh();
    $('load-mock').click();
    const question = '保留这条问题，恢复后才运行。';
    $('conversation-message').value = question;
    $('conversation-message').dispatchEvent(new Event('input', {bubbles:true}));
    const draft = $('task-data').value;
    choose(temporary.name);

    const modelPath = 'models/' + temporary.id;
    await api(modelPath, 'PUT', {...temporary,enabled:false});
    await refresh();
    const label = () => $('composer-effort').querySelector('.composer-model-name').textContent;
    observation.disabledLabel = label();
    const taskRequests = [];
    window.fetch = (url, options) => {
      if (url === '/api/tasks' && options?.method === 'POST') taskRequests.push(JSON.parse(options.body));
      return realFetch(url, options);
    };
    $('analysis-send').click();
    await wait(() => !$('analysis-send').disabled && !$('notice').hidden, '停用后的提交结果');
    observation.blockedRequests = taskRequests.length;
    observation.draftPreserved = $('task-data').value === draft && $('conversation-message').value === question;
    ComposerControls.close();

    await api(modelPath, 'PUT', {...temporary,enabled:true});
    await refresh();
    await api(modelPath, 'PUT', {...temporary,enabled:false});
    assert(label() === temporary.name, '服务端变更被过早同步，无法覆盖旧配置情况');
    $('analysis-send').click();
    await wait(() => label().includes('已停用') && !$('analysis-send').disabled, '拒绝后更新模型目录');
    observation.serverRejectionRefreshed = taskRequests.length === observation.blockedRequests + 1 &&
      !AnalysisMode.read('submission.' + $('conversation-id').value) && $('conversation-message').value === question;
    ComposerControls.close();
    await api(modelPath, 'DELETE');
    await refresh();
    observation.deletedLabel = label();

    ComposerControls.openModels();
    const inherit = choice('使用工作区配置');
    assert(inherit, '缺少恢复继承配置的入口');
    inherit.click();
    assert(!AnalysisMode.read('model') && label() === fallback.name, '恢复时没有明确显示工作区模型');
    $('analysis-send').click();
    const task = await wait(() => {
      const value = Workbench.result();
      return value?.status.state === 'completed' && value;
    }, '核对实际完成的任务');
    observation.taskId = task.id;
    observation.actualModel = task.artifacts[0].parts[0].data.execution?.model_id;
    observation.defaultPreserved = (await api('settings')).default_model_id === fallback.id;
    observation.recoveredWithoutOverride = taskRequests.at(-1)?.model_id == null;

    const replayModel = await api('models', 'POST', {name:'回执重试 Mock',provider:'mock'});
    await refresh();
    const oldConversation = $('conversation-id').value;
    clickRail('#new-analysis');
    await wait(() => $('conversation-id').value !== oldConversation && !$('new-analysis').disabled, '重试用的新会话');
    $('load-mock').click();
    choose(replayModel.name);
    $('conversation-message').value = '核对模型停用之前已经接收的任务。';
    $('conversation-message').dispatchEvent(new Event('input', {bubbles:true}));
    const accepted = [];
    const submissionIds = [];
    window.fetch = async (url, options) => {
      const response = await realFetch(url, options);
      if (url === '/api/tasks' && options?.method === 'POST' && response.ok) {
        accepted.push((await response.clone().json()).id);
        submissionIds.push(JSON.parse(options.body).submission_id);
        if (accepted.length === 1) throw new TypeError('fixture dropped an accepted receipt');
      }
      return response;
    };
    $('analysis-send').click();
    await wait(() => accepted.length === 1 && !pendingSubmissions.has('standard'), '服务端接收后丢失回执');
    await api('models/' + replayModel.id, 'PUT', {...replayModel,enabled:false});
    await refresh();
    assert(label().includes('已停用'), '重试前未看到模型停用');
    $('analysis-send').click();
    await wait(() => accepted.length === 2 && !pendingSubmissions.has('standard'), '用原提交标识恢复回执');
    observation.replayedAcceptedTask = accepted[0] === accepted[1] && Workbench.result()?.id === accepted[0] &&
      Boolean(submissionIds[0]) && submissionIds[0] === submissionIds[1];

    const passed = observation.disabledLabel.includes('已停用') && observation.deletedLabel.includes('已删除') &&
      observation.blockedRequests === 0 && observation.draftPreserved && observation.serverRejectionRefreshed && observation.actualModel === fallback.id &&
      observation.defaultPreserved && observation.recoveredWithoutOverride && observation.replayedAcceptedTask;
    window.modelRecoveryQA = {stage:passed ? 'passed' : 'failed', ...observation};
  } catch (error) {
    window.modelRecoveryQA = {stage:'failed', error:error.stack, ...observation};
  } finally {
    window.fetch = realFetch;
  }
})();
