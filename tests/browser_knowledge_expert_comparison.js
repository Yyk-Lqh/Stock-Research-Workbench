/* gstack /browse, isolated local expert fixture and a disposable knowledge library. */
(() => {
  if (location.origin !== 'http://127.0.0.1:19696') throw Error('Use the temporary expert comparison fixture');
  const state = window.comparisonQA = {stage:'running', checks:[], posts:0};
  const wait = async (condition, label) => {
    const end = Date.now() + 60000;
    do {
      const value = await condition();
      if (value) return value;
      await new Promise(resolve => setTimeout(resolve, 80));
    } while (Date.now() < end);
    throw Error(label + ' / ' + $('comparison-status').textContent);
  };
  const assert = (pass, message) => { if (!pass) throw Error(message); };
  const shot = async stage => {
    state.stage = stage;
    await wait(() => window.comparisonContinue === stage, stage);
  };
  const original = window.fetch;
  window.fetch = (path, options) => {
    if (path === '/api/tasks' && options?.method === 'POST') state.posts++;
    return original(path, options);
  };
  const table = $('comparison-table'), history = $('recent-dialog'), dialog = $('comparison-dialog');
  const row = label => [...table.rows].find(r => r.cells[0].textContent === label);
  const pick = id => [...$('recent-list').querySelectorAll('[data-compare]')].find(el => el.dataset.compare === id);
  (async () => {
    await wait(() => memoryKey && consoleConfigState === 'ready' && AnalysisMode.active() === 'standard' &&
      document.body.dataset.view === 'reports' && !$('reports-list').inert, 'reports');
    const scope = {...AnalysisMode.capture(), knowledgeScope:'local', knowledgeLibrary:'default'};
    const request = (path, method='GET', data) => api(path, method, data, undefined, scope);
    for (const expert of ['research-notes','risk-scenarios']) await request('memory/experts/' + expert,'PUT',{});
    const sampleInput = sample(), prediction = {...sampleInput.prediction, subject:'600519.SH'};
    const context = {...sampleInput.context, subject:prediction.subject};
    let doc;
    async function seed(expert_id, message, includeFacts=true) {
      const {id} = await request('tasks', 'POST', {
        conversation_id:(await request('conversations','POST',{})).id, prediction, message, expert_id,
        ...(includeFacts ? {context} : {}),
        tools:[], tool_selection:'installed', knowledge_query:'receivables', knowledge_to_model:true
      });
      await wait(async () => {
        const task = await request('tasks/' + id);
        assert(!['failed','canceled'].includes(task.status.state), 'Task failed ' + task.metadata?.error?.code);
        if (task.status.state !== 'completed') return false;
        const analysis = task.artifacts[0].parts[0].data.analysis;
        const hit = analysis.knowledge_evidence?.results[0];
        assert(analysis.status === (includeFacts ? 'ok' : 'degraded'), 'Unexpected status for synthetic facts');
        assert(hit && analysis.expert?.id === expert_id && analysis.expert_review?.findings.length === 3,
          'Missing synthetic evidence or findings for ' + expert_id + ' / ' + analysis.status);
        assert(!doc || doc === hit.document_id, 'Different source version');
        doc = hit.document_id;
        return true;
      }, 'task');
      return id;
    }
    const question = '验证合成应收账款变化';
    const left = await seed('research-notes', question);
    const right = await seed('risk-scenarios', question);
    const other = await seed('risk-scenarios', '如何验证经营现金流', false);
    $('reports-refresh').click();
    (await wait(() => document.querySelector('.report-history-link'), 'history link')).click();
    await wait(() => history.open && pick(left) && pick(right) && pick(other) && !$('recent-list').inert, 'history');
    pick(left).click();
    async function compare(id) {
      pick(id).click();
      await wait(() => dialog.open && !$('comparison-data').hidden && row('预测方向'), 'comparison');
      for (const secret of [doc, 'synthetic-cash-flow.txt', question, 'receivables']) {
        assert(!dialog.textContent.includes(secret), 'Unnecessary source data in comparison');
      }
    }
    await compare(right);
    assert(row('分析专家').cells[1].textContent.includes('投研底稿助手') &&
      row('分析专家').cells[2].textContent.includes('风险与情景专家'), 'Expert order');
    assert(row('研判专题').cells[1].textContent.includes('主张与原文证据') &&
      row('研判专题').cells[2].textContent.includes('压力触发与领先指标'), 'Reviewed expert topics');
    assert(dialog.textContent.includes('提问、目标和约束一致') && dialog.textContent.includes('共同引用 1 个分段') &&
      /风险\s1/.test(row('研判构成').cells[1].textContent) && row('专家引用').cells[1].textContent.includes('引用 1 段'),
      'Expert totals and question match');
    await shot('comparison-light');
    applyTheme('dark',{animate:false});
    await shot('comparison-dark');
    applyTheme('light',{animate:false});
    $('comparison-swap').click();
    assert(row('分析专家').cells[1].textContent.includes('风险与情景专家') &&
      table.tHead.textContent.includes(right.slice(0,8)), 'Swap must move both expert and task columns');
    $('comparison-close').click();
    assert(!dialog.open && !table.rows.length && history.open, 'Close must clear details');
    state.checks.push('two expert reports, verified overlap, swap, original metadata withheld');
    await compare(other);
    assert(dialog.querySelector('.expert-comparison .warn')?.textContent.includes('提问、目标或约束不同'),
      'Different questions were treated as equal');
    assert($('comparison-status').textContent.includes('存在降级分析'), 'Missing analysis warning');
    await shot('expert-different-questions');
    $('comparison-close').click();
    await request('knowledge/documents/' + doc + '/retire','POST',{});
    await compare(right);
    assert(!row('分析专家') && !dialog.textContent.includes('共同引用') && !dialog.textContent.includes('专家研判'),
      'Withdrawn evidence still visible');
    await shot('expert-after-withdrawal');
    assert(state.posts === 3, 'Comparing triggered a new task');
    $('comparison-close').click();
    state.checks.push('different question warning, retired evidence withheld, no extra tasks');
    state.stage = 'passed';
  })().catch(error => { state.stage='failed'; state.error=String(error); state.stack=error.stack; });
})();
