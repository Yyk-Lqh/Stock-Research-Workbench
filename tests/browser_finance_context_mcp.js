/* gstack /browse through run_workflow_browser.py --case finance-context-mcp. */
(() => {
  if (location.origin !== 'http://127.0.0.1:19580') throw Error('Use the disposable financial MCP fixture');
  const state = window.financeContextQA = {stage:'running', checks:[], tasks:[], expected_calls:[]};
  const subjects = ['quote_snapshot','filing_snapshot'];
  const assert = (condition, message) => { if (!condition) throw Error(message); };
  const button = (host, label) => [...host.querySelectorAll('button')].find(node => node.textContent.trim() === label);
  const cards = () => [...$('tools-resource-grid').children];
  const card = id => cards().find(node => node.dataset.binding === id);
  const field = id => [...$('composer-popover').querySelectorAll('[data-analysis-tool]')].find(node => node.dataset.analysisTool === id);
  async function wait(read, label) {
    const deadline = Date.now() + (label.startsWith('screenshot ') ? 90000 : 16000);
    do {
      const result = await read();
      if (result) return result;
      await new Promise(resolve => setTimeout(resolve, 65));
    } while (Date.now() < deadline);
    throw Error('Timed out: ' + label);
  }
  async function screenshot(stage) {
    state.stage = stage;
    await wait(() => window.financeContextContinue === stage, 'screenshot ' + stage);
  }

  async function seedResearch() {
    const call=(library,route,body)=>api('knowledge/'+route,body?'POST':'GET',body,undefined,
      {...AnalysisMode.capture(),knowledgeScope:'local',knowledgeLibrary:library});
    const risk=(await call('default','libraries',{name:'风险审阅 · 合成资料'})).id;
    const upload=async(lib,filename,source,available_date)=>{
      const data=btoa(String.fromCharCode(...new TextEncoder().encode(source)));
      const queued=await call(lib,'documents',{filename,data,metadata:{available_date,companies:['合成甲股份有限公司']}});
      await wait(async()=>{
        const receipt=await call(lib,'documents/'+queued.id);
        if(receipt.status==='failed')throw Error(receipt.error_message);
        return receipt.enabled;
      },'published '+filename);
      return queued.id;
    };
    const primary=await upload('default','年度现金流.txt','LedgerScope 核对经营现金流，金额单位为万元。','2025-01-01');
    const secondary=await upload(risk,'应收风险.txt','LedgerScope 风险提示，回款天数延长。','2025-01-02');
    await upload(risk,'未到披露日.txt','LedgerScope FutureEvidenceExcluded','2099-01-01');
    return {risk,primary,secondary};
  }
  async function chooseResearch(materials) {
    AnalysisInput.open('input');
    $('task-knowledge').open=$('task-knowledge-advanced').open=true;
    function input(id,value) {
      $(id).value=value;
      for(const name of ['input','change'])$(id).dispatchEvent(new Event(name,{bubbles:true}));
    }
    input('task-knowledge-scope','local');
    input('task-knowledge-query','LedgerScope');
    input('task-knowledge-retrieval','lexical');
    input('task-knowledge-limit','2');
    const additional=await wait(()=>document.querySelector(`#task-knowledge-libraries input[value="${materials.risk}"]`),'risk library');
    additional.click();
    $('task-knowledge-preview').click();
    await wait(()=>$('task-knowledge-hits').textContent.includes('回款天数延长'),'two-source preview');
    assert(!$('task-knowledge-hits').textContent.includes('FutureEvidenceExcluded'),'future evidence in preview');
    $('task-knowledge-consent').click();
    $('task-knowledge-roles').open=true;
    for(const [role,library] of [['prediction','default'],['risk',materials.risk]]) {
      const choice=await wait(()=>document.querySelector(`#task-knowledge-grants input[data-role="${role}"][value="${library}"]`),'grant '+role);
      assert(choice.checkVisibility()&&!choice.checked,'missing or stale role grant');
      choice.click();
    }
    $('task-knowledge-roles').scrollIntoView({block:'center',behavior:'instant'});
    await screenshot('knowledge-role-grants');
  }

  async function run(ids, {split=false, subject='DEMO.SZ', expert='general', question='只检查本轮标的可用的行情和财报资料', materials=null} = {}) {
    await Workbench.newAnalysis();
    assert(ComposerControls.selectExpert(expert), 'Cannot select ' + expert);
    $('load-mock').click();
    const draft = JSON.parse($('task-data').value);
    const slow = subject === 'SLOW.SZ';
    const mixed = split === 'mixed';
    const assigned = mixed ? ['prediction'] : ['prediction','risk'];
    const age = materials ? 47 : slow ? 30 : mixed ? 24 : split && expert !== 'general' ? 26 : split ? 20 : 10;
    const cutoff = new Date(Date.now() - age * 60000).toISOString().slice(0,19) + '+00:00';
    draft.prediction = {...draft.prediction, subject, generated_at:cutoff};
    delete draft.context;
    delete draft.chart_data;
    $('task-data').value = JSON.stringify(draft);
    $('task-data').dispatchEvent(new Event('input', {bubbles:true}));
    if (expert === 'general') $('composer-tools').click();
    else {
      $('composer-expert').click();
      const preparation = $('composer-popover').querySelector('.expert-preparation');
      preparation.open = true;
      button(preparation, '选择本轮工具').click();
      assert(document.activeElement.matches('input[type=search]'), 'The tool picker must focus its search when opened from the expert');
    }
    for (const id of ids) {
      const option = await wait(() => field(id) && !field(id).disabled && field(id), 'select ' + id);
      assert(!option.checked, 'Fresh conversation inherited a tool');
      option.click();
    }
    if (split) {
      $('task-effort').value = 'extreme';
      $('task-complexity').value = 'complex';
      for (const [index, key] of assigned.entries()) {
        const select = [...$('composer-popover').querySelectorAll('[data-assign-tool]')].find(node => node.dataset.assignTool === ids[index]);
        assert(select && !select.value && select.options.length === 2 && select.options[1].value === key, 'Wrong eligible roles ' + expert + ' / ' + key);
        if (expert !== 'general') assert(select.options[0].text.includes('专家按需'), 'Unassigned expert tool is mislabeled');
        select.value = key;
        select.dispatchEvent(new Event('change',{bubbles:true}));
      }
      await wait(() => $('notice').hidden, 'sample notice cleared');
      if (!slow && expert === 'general') await screenshot('role-assignment');
      if (mixed) await screenshot('role-expert-assignment');
      if (expert !== 'general') {
        ComposerControls.close();
        if (mixed) {
          assert(ComposerControls.selectExpert('general') && ComposerControls.selectExpert(expert), 'Cannot switch experts');
          $('task-complexity').value = 'simple';
          assert(ComposerControls.assignmentIssue()?.includes('自动或复杂'), 'Invalid assignment will be submitted');
          $('task-complexity').value = 'complex';
          assert(!ComposerControls.assignmentIssue(), 'Complex task incorrectly blocked');
        }
        $('composer-expert').click();
        const preparation = $('composer-popover').querySelector('.expert-preparation');
        preparation.open = true;
        const summary = preparation.querySelector('[data-expert-runtime]').textContent;
        assert(summary.includes(mixed ? '1 项只读上下文工具' : '本轮无可用只读上下文工具') &&
          summary.includes(assigned.length + ' 项已分给角色'), 'Incorrect expert access scope: ' + summary);
      }
    }
    ComposerControls.close();
    $('conversation-message').value = question;
    $('conversation-message').dispatchEvent(new Event('input', {bubbles:true}));
    if(materials)await chooseResearch(materials);
    if (mixed) {
      $('analysis-check-open').click();
      await wait(() => $('check-dialog').open && !$('check-again').disabled, 'role preflight');
      const preflight = $('check-list').textContent;
      assert(preflight.includes('预测分析补查') && preflight.includes('专家按需查询') &&
        $('check-summary').dataset.state !== 'blocked', 'Preflight lost roles: ' + preflight);
      const profile = profiles.find(item => item.id === AnalysisMode.model());
      const capabilities = profile.workflow_capabilities;
      try {
        profile.workflow_capabilities = [];
        $('check-again').click();
        await wait(() => !$('check-again').disabled, 'preflight without native tools');
        const unavailable = $('check-list').textContent;
        assert(unavailable.includes('预测分析补查') && unavailable.includes('专家无法按需补查') &&
          !unavailable.includes('专家按需查询'), 'Unavailable tools appeared usable: ' + unavailable);
      } finally {
        profile.workflow_capabilities = capabilities;
      }
      $('check-close').click();
    }
    let submitted, accepted;
    const original = window.fetch;
    window.fetch = async (path, options) => {
      const response = await original(path, options);
      if (path === '/api/tasks' && options.method === 'POST') {
        submitted = JSON.parse(options.body);
        accepted = await response.clone().json();
      }
      return response;
    };
    try {
      $('task-form').requestSubmit();
      const receipt = await wait(() => accepted, 'series task submission');
      assert(receipt.id && submitted.tools.join() === ids.join() && submitted.tool_selection === 'installed' &&
        Date.parse(submitted.prediction.generated_at) === Date.parse(cutoff), 'Unexpected submitted task: ' + JSON.stringify(receipt));
      const mode = AnalysisMode.capture();
      const task = await wait(async () => {
        const current = await api('tasks/' + receipt.id, 'GET', undefined, undefined, mode);
        return ['completed','failed','canceled'].includes(current.status.state) && current;
      }, 'series task result');
      assert(task.status.state === 'completed', JSON.stringify(task.metadata));
      const {analysis:result, children} = task.artifacts[0].parts[0].data;
      if (slow) {
        const [late, fast] = children;
        assert(late.role === 'prediction' && late.error === 'CHILD_TIMEOUT' && late.usage.timeout_seconds === 2 &&
          late.usage.calls === 1 && fast.role === 'risk' && fast.status === 'completed' && fast.usage.calls === 2,
          'Role timeout did not isolate the slow tool: ' + JSON.stringify(children));
        assert(result.status === 'degraded' && result.tool_receipts[0].code === 'CHILD_TIMEOUT' &&
          result.tool_receipts[1].status === 'returned' && result.facts.length === 2 &&
          result.facts.every(f => f.id.includes('.filing.')), 'Late observations entered the report');
      } else if (split) {
        assert(task.metadata.tool_activity.length === 2 && task.metadata.tool_activity.every(item =>
          item.status === 'returned' && item.attempts === 1), 'Role dispatch was repeated or missing');
        assert(result.facts.length === 2 * assigned.length && new Set(result.facts.map(f => f.id)).size === result.facts.length, 'Merged evidence missing or repeated');
        assert(children.length === assigned.length && Object.keys(submitted.role_tools).length === assigned.length, 'Wrong delegation scope');
        for (const [index, key] of assigned.entries()) {
          const child = children.find(row => row.role === key);
          assert(child.usage.calls === 2 && child.usage.max_calls === 2 + index &&
            child.usage.timeout_seconds === 8 + index, 'Incorrect role usage ' + key);
          const own = result.tool_receipts.find(item => item.binding === ids[index]);
          const other = result.tool_receipts.find(item => item.binding !== ids[index]);
          assert(submitted.role_tools[key] === ids[index] && task.metadata.request.role_tools[key] === ids[index] &&
            child.tools.join() === ids[index] && own.status === 'returned' &&
            own.evidence_ids.some(id => child.result.evidence_ids.includes(id)) &&
            (other.evidence_ids || [other.id]).every(id => !child.result.evidence_ids.includes(id)), 'Incorrect role evidence for ' + key);
        }
        if (expert !== 'general') {
          const refs = result.expert_review?.findings.flatMap(row => row.evidence_ids);
          // The fixture returns INSUFFICIENT only when the initial decision had no facts.
          assert(result.status === (mixed ? 'ok' : 'degraded') &&
            result.limitations.some(item => item.startsWith('AGENT_INSUFFICIENT')) === !mixed &&
            result.agent_review.entries.every(row => row.status === 'completed') &&
            result.expert.id === expert && refs?.includes(result.facts[0].id),
            'Expert did not review the role evidence: ' + JSON.stringify(result.limitations));
          assert(mixed ? result.expert_tools?.length === 1 && result.expert_tools[0].binding === ids[1] && refs.includes('expert-tool:1')
            : !result.expert_tools, 'Expert used an assigned tool or omitted its own evidence');
        }
      } else assert(!submitted.role_tools, 'Assignments leaked into another task');
      if(materials) {
        const {risk,primary,secondary}=materials, evidence=result.knowledge_evidence;
        const targets=submitted.knowledge_model_targets;
        assert(Object.keys(targets).sort().join()==='main,prediction,risk' && Object.values(targets).every(t=>
          t?.config_revision && profiles.some(p=>p.id===t.id&&p.config_revision===t.config_revision)),
          'missing or stale model configuration at the knowledge grant');
        assert(submitted.knowledge_libraries.join()===['default',risk].join() && submitted.knowledge_to_model &&
          submitted.role_knowledge.prediction.join()==='default' && submitted.role_knowledge.risk.join()===risk,
          'ordinary form did not submit the role-specific library grants');
        assert(evidence.results.length===2 && !JSON.stringify(task).includes('FutureEvidenceExcluded') &&
          evidence.role_libraries.prediction.join()==='default'&&evidence.role_libraries.risk.join()===risk,
          'mismatched role grants or future evidence');
        const refs=[primary,secondary].map(version=>evidence.results.find(hit=>hit.source_version===version)?.citation_id);
        for(const [index,role] of ['prediction','risk'].entries()) {
          const used=children.find(child=>child.role===role).result.evidence_ids;
          assert(refs[index] && used.includes(refs[index]) && !used.includes(refs[1-index]),'cross-role citation: '+role);
        }
        assert(refs.every(ref=>evidence.used_ids.includes(ref))&&!$('task-knowledge-consent').checked,
          'knowledge receipt or end-of-round reset failed');
      }
      state.tasks.push({id:task.id, subject, cutoff, expert, chosen:submitted.tools, role_tools:submitted.role_tools, children:split ? children : undefined, receipts:result.tool_receipts,
        knowledge_scopes:materials?{main:['default',materials.risk],merge:['default',materials.risk],prediction:['default'],risk:[materials.risk]}:undefined,
        activity:task.metadata.tool_activity, facts:result.facts, model_references:result.expert_review?.findings.map(finding => finding.evidence_ids)});
      state.expected_calls.push(...ids.map(id => ({tool:id.split(':')[1], arguments:{subject, as_of:cutoff}})));
      await wait(() => !pendingSubmissions.has('standard'), 'finished submission');
      return result;
    } finally {
      window.fetch = original;
    }
  }

  (async () => {
    await wait(() => memoryKey && consoleConfigState === 'ready', 'configuration');
    ConsoleNavigation.navigate('tools');
    document.querySelector('[data-tools-action="mcp"]').click();
    const setup = await wait(() => document.querySelector('.tools-dialog-mcp[open]'), 'add service');
    setup.querySelector('input[placeholder="例如：股票数据服务"]').value = '本地金融资料 MCP';
    setup.querySelector('input[type=url]').value = 'http://127.0.0.1:19581/mcp';
    setup.querySelector('form').requestSubmit();
    await wait(() => !setup.open, 'saved source configuration');
    const service = await wait(() => cards().find(node => node.dataset.service && node.textContent.includes('本地金融资料 MCP')), 'service card');
    button(service,'测试与发现').click();
    const discovery = await wait(() => {
      const status = $('tools-status').textContent;
      if (status.includes('MCP 测试失败')) throw Error(status);
      return document.querySelector('.tools-dialog-mcp-discovery[open]');
    }, 'tool discovery');
    const rows = [...discovery.querySelectorAll('.tools-discovery-row')];
    for (const name of subjects) {
      const row = rows.find(node => node.querySelector('code')?.textContent === name);
      assert(row?.textContent.includes('未授权') && row.textContent.includes('as_of'), 'Discovery omitted the explicit cutoff or default denial');
      button(row,'安装').click();
      await wait(() => row.textContent.includes('已安装'), 'installed ' + name);
    }
    await screenshot('finance-discovery');
    button(discovery,'编辑授权').click();
    const grants = await wait(() => document.querySelector('.tools-dialog-mcp[open]'), 'read permission form');
    for (const name of subjects) grants.querySelector(`[data-mcp-tool="${name}"]`).value = 'read';
    grants.querySelector('form').requestSubmit();
    await wait(() => !grants.open, 'saved read permission');
    const ids = subjects.map(name => service.dataset.service + ':' + name);
    const pending = await wait(() => card(ids[0])?.textContent.includes('主 Agent') && card(ids[0]), 'Agent permission pending');
    button(pending,'主 Agent 授权').click();
    const role = await wait(() => $('role-main-tools').checkVisibility() && $('role-main-tools'), 'role settings');
    role.value = ids.join(',');
    role.dispatchEvent(new Event('input', {bubbles:true}));
    for (const [index, key] of ['prediction','risk'].entries()) {
      const group = $('role-' + key + '-tools').closest('.role-row');
      const option = [...group.querySelectorAll('[data-role-binding]')].find(node => node.dataset.roleBinding === ids[index]);
      assert(option && !option.checked && !option.disabled, 'Missing explicit role grant ' + key);
      option.click();
    }
    const limit = (role, name, value) => {
      const input = $('role-' + role + '-' + name);
      input.value = String(value);
      input.dispatchEvent(new Event('input',{bubbles:true}));
      return input;
    };
    assert(!$('role-main-max_calls') && !$('role-main-timeout_seconds'), 'Main should use the global budget');
    assert(!$('role-main-budget_usd') && !limit('prediction','budget_usd',-0.01).checkValidity() &&
      !limit('risk','budget_usd',101).checkValidity(),'Incorrect budget scope or bounds');
    assert(limit('prediction','budget_usd',0).checkValidity() && limit('risk','budget_usd',0.0125).checkValidity(),
      'Zero and fractional dollar caps must be accepted');
    assert(!limit('prediction','max_calls',0).checkValidity() && !limit('risk','timeout_seconds',121).checkValidity(),
      'Out-of-range limits should be invalid');
    for (const [index, key] of ['prediction','risk'].entries()) {
      limit(key,'max_calls',2 + index);
      limit(key,'timeout_seconds',8 + index);
    }
    renderSettings();
    assert($('role-prediction-max_calls').value === '2' && $('role-risk-timeout_seconds').value === '9' &&
      $('role-prediction-tools').value === ids[0], 'Settings refresh lost role limits or grants');
    await wait(() => $('notice').hidden, 'clear settings notice');
    await screenshot('role-limits');
    $('role-prediction-tools').closest('.role-row').scrollIntoView({block:'center',behavior:'instant'});
    await screenshot('role-grants');
    $('settings-form').requestSubmit();
    await wait(() => settings.agents.main.tools.join() === ids.join() &&
      settings.agents.prediction.tools.join() === ids[0] && settings.agents.risk.tools.join() === ids[1], 'saved Agent settings');
    await wait(() => !settingsDirty && !$('settings-form').querySelector('[type=submit]').disabled, 'role save complete');
    const saved = await api('settings');
    assert(saved.agents.prediction.budget_usd===0 && saved.agents.risk.budget_usd===0.0125,
      'Role cost limits did not survive form refresh and save');
    assert(saved.agents.prediction.max_calls === 2 && saved.agents.risk.timeout_seconds === 9,'Limits not persisted');
    limit('risk','max_calls','');
    limit('risk','budget_usd','');
    limit('risk','timeout_seconds','');
    $('settings-form').requestSubmit();
    await wait(() => !settingsDirty && !$('settings-form').querySelector('[type=submit]').disabled &&
      settings.agents.risk.max_calls === null && settings.agents.risk.timeout_seconds === null, 'inherit limits again');
    assert(settings.agents.prediction.max_calls === 2 && settings.agents.risk.tools[0] === ids[1], 'Clear changed another field');
    assert(settings.agents.prediction.budget_usd===0 && settings.agents.risk.budget_usd===null,'Zero cap confused with inherited budget');
    limit('risk','max_calls',3);
    limit('risk','timeout_seconds',9);
    $('settings-form').requestSubmit();
    await wait(() => !settingsDirty && settings.agents.risk.timeout_seconds === 9, 'restore risk limits');
    state.checks.push('Role limits survived form refresh, server save and selective reset');
    ConsoleNavigation.navigate('tools');
    await wait(() => ids.every(id => card(id)?.textContent.includes('可用于普通分析')), 'available catalog entries');
    await screenshot('finance-installed');

    ConsoleNavigation.navigate('analysis',{analysisMode:'standard'});
    const ordinary = await run(ids);
    assert(ordinary.tool_receipts.length === 2 && ordinary.tool_receipts.every(item => item.status === 'returned' && item.synthetic),
      'Both installed MCP tools should return marked synthetic evidence');
    assert(ordinary.facts.map(item => item.value).join() === '103.25,250000,1200000,150000', 'Late or unrelated evidence was accepted');
    $('report-open').click();
    AnalysisInput.open('report');
    const receipts = await wait(() => [...$('report').querySelectorAll('summary')].find(node => node.textContent.includes('本轮选择的工具')), 'report receipts');
    receipts.parentElement.open = true;
    receipts.scrollIntoView({block:'center', behavior:'instant'});
    await screenshot('finance-mcp-report');
    state.checks.push('Both independently installed tools received the prediction cutoff and returned only earlier facts');

    const splitReport = await run(ids, {split:true});
    $('report-open').click();
    AnalysisInput.open('report');
    const assigned = await wait(() => [...$('report').querySelectorAll('summary')].find(node =>
      node.textContent.includes('本轮选择的工具') && node.parentElement.textContent.includes('预测分析补查') &&
      node.parentElement.textContent.includes('风险分析补查')), 'role report');
    assigned.parentElement.open = true;
    assigned.scrollIntoView({block:'center', behavior:'instant'});
    await screenshot('role-report');
    const usage = $('sec-usage');
    assert(usage.textContent.includes('已调用 2 / 2 次 · 时限 8 秒') &&
      usage.textContent.includes('已调用 2 / 3 次 · 时限 9 秒'), 'Report omitted role usage');
    await screenshot('role-usage');
    assert(usage.textContent.includes('费用预留 $0 / $0'),'Zero budget missing from the receipt');
    const review = $('sec-agent-review');
    assert(review && splitReport.agent_review.entries.length>=4 && splitReport.agent_review.checks.length,
      '缺少主分析、角色和汇总记录');
    for(const entry of splitReport.agent_review.entries) {
      const node=review.querySelector('[data-review-step="'+entry.step+'"]');
      assert(node && entry.evidence_ids.every(id=>node.textContent.includes(id)),'报告丢失角色证据 '+entry.step);
    }
    const verdicts=review.querySelectorAll('[data-review-conclusion]');
    assert(verdicts.length===splitReport.agent_review.checks.length && [...verdicts].every((el,i)=>
      splitReport.agent_review.checks[i].code===el.dataset.reviewConclusion),'结论核对未绑定实际回执');
    const risk=review.querySelector('[data-review-step="risk"]');
    risk.querySelector('summary').click();
    assert(risk.open && review.textContent.includes('共享引用') && risk.textContent.includes(ids[1]),'引用来源与归属缺失');
    await screenshot('role-evidence');
    state.checks.push('Local roles cited only their assigned supplemental facts and the report preserved both assignments');

    const config = await api('settings');
    config.agents.prediction.timeout_seconds = 2;
    await api('settings','PUT', config);
    await refresh();
    await run(ids, {split:true, subject:'SLOW.SZ'});
    $('report-open').click();
    AnalysisInput.open('report');
    await wait(() => $('sec-usage')?.textContent.includes('已调用 1 / 2 次 · 时限 2 秒 · 角色超时') &&
      $('sec-usage').textContent.includes('已调用 2 / 3 次 · 时限 9 秒'), 'degraded report usage');
    await screenshot('role-timeout');
    const timedOut=$('sec-agent-review').querySelector('[data-review-step="prediction"]');
    assert($('report').querySelector('.note.warn[data-degraded]')?.textContent.includes('预测分析未完成（角色超时）'),
      '降级提示没有指出超时的步骤');
    assert(timedOut.textContent.includes('角色超时') && !timedOut.textContent.includes('已完成'),'超时角色被当作已完成');
    state.checks.push('The slow quote timed out. Only the filing reached the successful role and final report.');

    await api('memory/experts/research-notes','PUT');
    await ExpertSettings.refresh();
    config.agents.prediction.timeout_seconds = 8;
    await api('settings','PUT', config);
    await refresh();
    await run(ids, {expert:'research-notes', split:true});
    const mixed = await run(ids, {expert:'research-notes', split:'mixed', question:'同时补查行情和财务数据'});
    $('report-open').click();
    AnalysisInput.open('report');
    const combined = await wait(() => [...$('report').querySelectorAll('summary')].find(node => node.textContent.includes('本轮选择的工具') &&
      node.parentElement.textContent.split('已被专家研判引用').length === 3), 'citations for expert and role tools');
    assert(mixed.status==='ok' && !$('report').querySelector('[data-degraded]'),'正常分析残留上次的降级提示');
    combined.parentElement.open = true;
    assert(combined.parentElement.textContent.includes('预测分析补查') && combined.parentElement.textContent.includes('专家补查'),
      'Tool receipts do not identify both callers');
    await screenshot('role-expert-report');
    for (const ref of [mixed.facts[0].id,'expert-tool:1']) {
      const link = [...$('report').querySelectorAll('[data-expert-evidence]')].find(el => el.dataset.expertEvidence === ref);
      assert(link, 'Missing source link for ' + ref);
      link.click();
      const source = document.activeElement;
      assert(ref === 'expert-tool:1' ? source.closest('details')?.open && source.textContent.includes('合成数据') :
        source.dataset.id === ref, 'Did not navigate to the correct source for ' + ref);
      button(source,'返回专家研判').click();
      assert(document.activeElement === link, 'Failed to return to finding for ' + ref);
    }
    state.checks.push('Expert merged role-only evidence and mixed expert and assigned evidence without duplicate reads');
    const expert = await run([ids[1]], {expert:'research-notes'});
    assert(expert.tool_receipts.length === 1 && expert.tool_receipts[0].binding === ids[1] && expert.tool_receipts[0].status === 'returned' &&
      expert.expert_review?.findings.some(finding => finding.evidence_ids.includes('expert-tool:1')), 'The expert did not cite its selected filing evidence');
    state.checks.push('The expert requested only the selected filing tool and cited its returned evidence');

    const paired = await run(ids, {expert:'research-notes', question:'同时补查行情和财务数据'});
    assert(paired.tool_receipts.every(item => item.status === 'returned') &&
      paired.expert_review.findings[0].evidence_ids.includes('expert-tool:2'), 'The expert did not execute and cite the two requested tools');
    $('report-open').click();
    AnalysisInput.open('report');
    const pairedReceipts = await wait(() => [...$('report').querySelectorAll('summary')].find(node => node.textContent.includes('本轮选择的工具') &&
      node.parentElement.textContent.includes('已被专家研判引用')), 'paired report citations');
    pairedReceipts.parentElement.open = true;
    pairedReceipts.scrollIntoView({block:'center', behavior:'instant'});
    await screenshot('expert-paired-report');
    state.checks.push('One model response requested both selected tools, and the report marked both cited');

    const sequential = await run(ids, {subject:'000001.SZ', expert:'research-notes', question:'逐项补查行情，再检查财务披露'});
    const expertRefs = sequential.expert_review.findings.flatMap(item => item.evidence_ids);
    assert(sequential.tool_receipts.map(item => item.status).join() === 'empty,returned' &&
      !expertRefs.includes('expert-tool:1') && expertRefs.includes('expert-tool:2'), 'Empty results should leave the next selected tool available without citing empty evidence');
    const zero = await run([], {expert:'research-notes', question:'使用已有资料'});
    assert(!zero.tool_receipts.length && !zero.expert_tools, 'An explicit empty selection must expose no expert tools');
    state.checks.push('Empty first lookup was followed by successful evidence and an explicit zero selection made no call');

    const empty = await run([ids[0]], {subject:'AAPL'});
    assert(!empty.facts.length && empty.tool_receipts[0].status === 'empty', 'An unrelated symbol should produce an empty receipt');
    state.checks.push('An unlisted symbol returned no observations and produced an empty receipt');
    const materials=await seedResearch();
    const scopedReport=await run(ids,{expert:'research-notes',split:true,materials,question:'核查现金流、回款风险和两份只读工具回执'});
    $('report-open').click();
    AnalysisInput.open('report');
    const evidence=await wait(()=>$('sec-agent-review')?.querySelector('[data-review-step=risk]'),'research role receipt');
    evidence.open=true;
    assert(evidence.textContent.includes(ids[1]) && evidence.textContent.includes(materials.secondary) &&
      !evidence.textContent.includes(materials.primary),'risk review did not isolate the assigned tool and citation');
    evidence.scrollIntoView({block:'center',behavior:'instant'});
    await screenshot('knowledge-role-review');
    const warning=[...$('report').querySelectorAll('.note.warn')].find(item=>item.textContent.includes('降级结果'));
    assert(scopedReport.agent_review.entries.every(item=>item.status==='completed') &&
      scopedReport.agent_review.checks.some(item=>item.status==='limited'),'测试未覆盖完整执行但证据不足的回执');
    assert(warning?.textContent.includes('证据不足') && !warning.textContent.includes('未正常完成') &&
      !warning.textContent.includes('没有正常完成') && !warning.textContent.includes('补写'),
      '证据不足被误报为协作角色执行失败');
    state.checks.push('Expert, two libraries, prediction and risk reviewers and two read-only tools used the requested independent scopes.');
    const prediction=$('sec-agent-review').querySelector('[data-review-step=prediction]');
    const citation='[data-knowledge-citation]';
    const local={...AnalysisMode.capture(),knowledgeScope:'local',knowledgeLibrary:materials.risk};
    const read=window.fetch, requests=[];
    window.fetch=async (...args)=>{
      const response=await read(...args);
      if(response.url.includes('/knowledge/citations/')) {
        const headers=new Headers(args[1]?.headers);
        requests.push({library:headers.get('X-Knowledge-Library'),scope:headers.get('X-Knowledge-Scope'),status:response.status});
      }
      return response;
    };
    try {
      const locate=async (row,version,name)=>{
        row.open=true;
        const link=await wait(()=>row.querySelector(citation),'citation control '+name);
        assert(row.querySelectorAll(citation).length===1 && link.dataset.knowledgeCitation.startsWith(version+':') &&
          link.getAttribute('aria-label').includes(name) && !row.textContent.includes('LedgerScope'),'wrong role or cached source '+name);
        link.click();
      };
      const collapse=async row=>{
        row.open=false;
        await wait(()=>!row.querySelector(citation) && !row.textContent.includes('LedgerScope'),'clear role citation');
      };
      await locate(evidence,materials.secondary,'应收风险.txt');
      const source=await wait(()=>evidence.textContent.includes('回款天数延长') && button(evidence,'查看文档与版本'),'risk library original');
      assert(!evidence.textContent.includes('经营现金流') && !evidence.textContent.includes('FutureEvidenceExcluded'),'risk role source crossed grants');
      source.scrollIntoView({block:'center',behavior:'instant'});
      await screenshot('knowledge-role-source');
      await collapse(evidence);
      await locate(prediction,materials.primary,'年度现金流.txt');
      await wait(()=>prediction.textContent.includes('经营现金流') && button(prediction,'查看文档与版本'),'prediction library original');
      assert(!prediction.textContent.includes('回款天数延长'),'risk role source leaked into prediction review');
      await collapse(prediction);
      const toggle=action=>api('knowledge/documents/batch','POST',{ids:[materials.secondary],action},undefined,local);
      await toggle('disable');
      await locate(evidence,materials.secondary,'应收风险.txt');
      await wait(()=>evidence.textContent.includes('资料已停用，仅供核对历史引用') && evidence.textContent.includes('回款天数延长'),'historical risk citation');
      await collapse(evidence);
      await toggle('enable');
      const libraryAction=action=>api('knowledge/libraries/'+materials.risk+'/'+action,'POST',{},undefined,
        {...local,knowledgeLibrary:'default'});
      const denied=async label=>{
        await locate(evidence,materials.secondary,'应收风险.txt');
        await wait(()=>evidence.textContent.includes('来源已删除或当前无权访问'),label+' risk citation denied');
        assert(!evidence.textContent.includes('回款天数延长') && !button(evidence,'查看文档与版本'),label+' source retained in reopened role');
        await collapse(evidence);
      };
      await libraryAction('archive');
      await denied('archived');
      await libraryAction('restore');
      await locate(evidence,materials.secondary,'应收风险.txt');
      await wait(()=>evidence.textContent.includes('回款天数延长'),'access after library restore');
      assert(!evidence.textContent.includes('资料已停用'),'disabled notice retained after reactivation');
      await collapse(evidence);
      await api('knowledge/documents/'+materials.secondary+'/retire','POST',{},undefined,local);
      await denied('retired');
      const sequence=[materials.risk,'default',materials.risk,materials.risk,materials.risk,materials.risk];
      assert(requests.length===sequence.length && requests.every((call,i)=>call.scope==='local' && call.library===sequence[i] &&
        ([3,5].includes(i)?[403,404].includes(call.status):call.status===200)),'wrong role citation request scope or response '+JSON.stringify(requests));
      state.checks.push('Both role links read only the assigned version, showed a historical notice on disable and denied access after retirement and archive.');
    } finally {
      window.fetch=read;
    }
    state.stage = 'passed';
  })().catch(error => Object.assign(state, {stage:'failed', error:error.stack}));
})();
