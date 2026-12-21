/* Run with gstack /browse on the disposable console. All models are local mocks. */
(async () => {
  const state = window.roleCollaborationQA = {stage:'starting', rounds:[]};
  function check(condition, message) { if (!condition) throw Error(message); }
  async function wait(read, name) {
    for (let n = 0; n < 200; n++) {
      const value = read();
      if (value) return value;
      await new Promise(resolve => setTimeout(resolve, 75));
    }
    throw Error('Timeout: ' + name + ' ' + $('notice').textContent);
  }
  function edit(id, value) {
    const el = $(id);
    el.value = value;
    el.dispatchEvent(new Event(el.tagName === 'SELECT' ? 'change' : 'input', {bubbles:true}));
  }
  async function run(complexity, effort, delegated) {
    await Workbench.newAnalysis();
    await wait(() => !$('task-form').inert && !Workbench.result(), 'new analysis');
    $('load-mock').click();
    edit('task-complexity', complexity);
    edit('task-effort', effort);
    edit('conversation-message', '复核演示预测依据，指出风险和需要验证的条件。');
    check(AnalysisMode.active() === 'standard' && !ComposerControls.toolSnapshot().length, 'Wrong mode or tools');
    $('analysis-send').click();
    const task = await wait(() => {
      const active = Workbench.result();
      return active && ['completed','failed','canceled'].includes(active.status.state) && active;
    }, 'analysis');
    check(task.status.state === 'completed', 'Task failed: ' + JSON.stringify(task.metadata));
    const {analysis, children, usage, execution, mail} = task.artifacts[0].parts[0].data;
    check(execution.effort === effort && analysis.expert.id === 'general' && !analysis.expert_review &&
      !analysis.tool_receipts.length && !task.metadata.request.role_tools && !mail, 'Non-general request or unexpected side effect');
    check(analysis.status === 'ok' && usage.calls === (delegated ? 5 : 1), 'Wrong call count or degraded result: ' +
      JSON.stringify({usage, limitations:analysis.limitations}));
    check(delegated ? children.map(row => row.role).join() === 'prediction,risk,advice' &&
      children.every(row => row.status === 'completed' && !row.tools.length && row.usage.calls === 1) :
      !children.length && !analysis.agent_review, 'Unexpected child activity');
    state.rounds.push({complexity, effort, calls:usage.calls, roles:children.map(row => row.role)});
    await wait(() => !pendingSubmissions.has('standard'), 'idle');
    return task;
  }
  try {
    check(location.origin === 'http://127.0.0.1:19938', 'Use the temporary role fixture');
    await wait(() => memoryKey && $('role-risk-model_id')?.checkVisibility(), 'role settings');
    const main = await api('models', 'POST', {name:'主分析模拟', provider:'mock'});
    const risk = await api('models', 'POST', {name:'风险复核模拟', provider:'mock'});
    const draft = await api('settings');
    await api('settings', 'PUT', {...draft, default_model_id:main.id});
    await refresh();
    edit('role-risk-model_id', risk.id);
    edit('role-risk-temperature', '0.3');
    edit('role-risk-max_calls', '2');
    edit('role-risk-timeout_seconds', '7');
    edit('role-risk-budget_usd', '0');
    $('settings-form').requestSubmit();
    await wait(() => !settingsDirty && !$('settings-form').querySelector('[type=submit]').disabled, 'saved roles');
    ConsoleNavigation.navigate('analysis', {analysisMode:'standard'});
    const task = await run('complex', 'extreme', true);
    const {events} = await api('tasks/' + task.id + '/events', 'GET', undefined, undefined, AnalysisMode.capture());
    check(events.filter(row => row.kind === 'model_binding' && row.model_id === risk.id).length === 1 &&
      events.some(row => row.kind === 'model' && row.role === 'risk' && row.temperature === 0.3),
      'Role model or temperature override did not reach execution');
    const data = task.artifacts[0].parts[0].data;
    const limits = data.children.find(row => row.role === 'risk').usage;
    check(limits.max_calls === 2 && limits.timeout_seconds === 7 && limits.budget_usd === 0, 'Role limits not applied');
    $('report-open').click();
    AnalysisInput.open('report');
    await wait(() => $('sec-agent-review')?.querySelectorAll('[data-review-step]').length === 5, 'main, roles and merge');
    check($('sec-usage').textContent.includes('已调用 1 / 2 次 · 时限 7 秒'), 'Role usage missing from report');
    await run('auto', 'ultra', true);
    await run('simple', 'extreme', false);
    await run('complex', 'high', false);
    const saved = await api('tasks/' + task.id, 'GET', undefined, undefined, AnalysisMode.capture());
    check(saved.artifacts[0].parts[0].data.analysis.agent_review.entries.length === 5, 'Stored role review lost');
    await Workbench.newAnalysis();
    $('composer-tools').click();
    const configure = [...$('composer-popover').querySelectorAll('button')].find(el => el.textContent.includes('配置角色授权'));
    check(configure && !configure.disabled, 'No route to configure role grants without installed tools');
    configure.click();
    await wait(() => $('role-main-tools')?.checkVisibility() && location.hash === '#settings/roles', 'configure roles');
    check(!$('role-main-tools').value && $('role-risk-model_id').value === risk.id, 'Navigation modified saved grants or model');
    state.stage = 'passed';
  } catch (error) {
    state.error = error.stack || String(error);
    state.stage = 'failed';
  }
})();
