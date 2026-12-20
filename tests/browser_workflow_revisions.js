/* gstack browse acceptance using a disposable console at 127.0.0.1:18851. */
(() => {
  if (location.origin !== 'http://127.0.0.1:18851') throw Error('Use the workflow revisions fixture');
  const stateKey = 'workflow-revisions-refresh';
  const assert = (value, message) => { if (!value) throw Error(message); };
  const wait = async (check, message, attempts=180) => {
    for (let index = 0; index < attempts; index++) {
      const result = check();
      if (result) return result;
      await new Promise(resolve => setTimeout(resolve, 60));
    }
    throw Error(message);
  };
  const dialog = () => document.querySelector('dialog.workflow-chat-dialog[open]');
  const card = name => [...document.querySelectorAll('.wfcat-card')].find(row => row.querySelector('h3')?.textContent === name);
  const press = (host, label) => {
    const control = [...host.querySelectorAll('button')].find(row => row.textContent.startsWith(label) && !row.disabled);
    assert(control, 'Missing action: ' + label);
    control.click();
  };
  const req = (url, method = 'GET', body) => api('workflows/definitions' + url, method, body, undefined,
    {...AnalysisMode.capture(), mode:'professional'});
  function graph(marker, edited = false) {
    const middle = edited ? 'audit' : 'archive';
    const nodes = [
      ['start', 'input', '用户输入', {fields:[]}],
      ['template', 'template', marker, {template:marker + ' {{start.message}}'}],
      [middle, 'template', edited ? '新版核查' : '原版归档', {template:'{{template.value}}'}],
      ['reply', 'output', '输出', {source:middle + '.value', format:'text'}],
    ];
    return WorkflowNodeUpgrade.graph({
      version:2,
      nodes:nodes.map(([id, type, label, config], index) => ({
        id, position:{x:50+230*index, y:edited && id === 'template' ? 120 : 80}, data:{type, label, config},
      })),
      edges:[{source:'start', target:'template'}, {source:'template', target:middle}, {source:middle, target:'reply'}],
      ...(!edited ? {canvas:{notes:[{id:'note', x:20, y:20, width:260, height:150, font:16, color:'green', body:'原版说明'}]}} : {}),
    });
  }
  function forkGraph(count) {
    const node = (id,type,label,config)=>({id,data:{type,label,config}});
    const edge = (source,target,output='value')=>({source,target,output});
    return {version:2,nodes:[
      node('start','input','研究范围',{fields:[{name:'count',type:'number',required:true,default:count}]}),
      node('route','classifier','资料分类',{source:'start.message',fallback:false,cases:[
        {id:'a',label:'行情',description:'读取价格',match:'行情'},
        {id:'b',label:'财报',description:'阅读报表',match:'财报'}]}),
      node('quote','template','资料整理',{template:'行情 {{start.count}}'}),
      node('filing','template','资料整理',{template:'财报 {{start.message}}'}),
      node('report','aggregate','合并资料',{sources:['quote.value','filing.value'],empty:'omit'}),
      node('reply','output','研究报告',{source:'report.value',format:'json'})],
      edges:[edge('start','route'),edge('route','quote','a'),edge('route','filing','b'),
        edge('quote','report'),edge('filing','report'),edge('report','reply')]};
  }
  async function checkPaths(first,second,tasks) {
    press(await wait(()=>card(first.name),'Missing path flow'),'版本记录');
    const layer = dialog();
    press(layer,'对比两个版本');
    const panel = layer.querySelector('.revision-pair');
    await wait(()=>panel.querySelector('[data-revision=to]').options.length===2,'Missing path versions');
    const expand = async revision=>{
      press(panel,'开始对比');
      const result = await wait(()=>[...panel.querySelectorAll('.revision-target')].find(row=>
        row.querySelector('strong')?.textContent.startsWith('研究报告')), 'Missing output impact '+panel.textContent);
      assert(result.textContent.includes('含条件路径'),'Conditional route lost');
      result.querySelector('summary').click();
      const path = result.querySelector('.revision-path');
      await wait(()=>path.querySelector('.revision-node')?.textContent.includes(revision.slice(0,8)),'Wrong node version');
      return path;
    };
    const path = await expand(second.revision);
    const ids = ()=>[...path.querySelectorAll('[data-node]')].map(el=>el.dataset.node).join(',');
    assert(ids()==='start,route,quote,report,reply','Unexpected default route '+ids());
    const fork = path.querySelector('select');
    assert(fork.options.length===2 && fork.options[0].text.includes('行情') && fork.options[1].text.includes('财报'),
      'Missing conditional exit labels');
    fork.selectedIndex=1;
    fork.dispatchEvent(new Event('change'));
    assert(ids()==='start,route,filing,report,reply','Second branch did not merge');
    assert(path.querySelector('select')===document.activeElement,'Fork lost keyboard focus');
    path.querySelector('[data-node=report]').click();
    const focus = path.querySelector('.revision-node');
    assert(['节点 report','入线 2','资料整理 (quote)','资料整理 (filing)','出线 1'].every(t=>focus.textContent.includes(t)),
      'Ambiguous adjacent nodes '+focus.textContent);
    press(focus,'资料整理 (quote)');
    assert(focus.textContent.includes('节点 quote') && focus.textContent.includes('分类 · 行情'),'Wrong off-path neighbor');
    assert(ids()==='start,route,filing,report,reply','Inspection changed selected exit');
    path.querySelector('[data-node=report]').click();
    window.workflowRevisionsQA = {phase:'paths'};
    await wait(()=>window.workflowRevisionsContinue==='paths','Path screenshots did not finish');
    const runs = panel.querySelector('.revision-runs');
    press(runs,'对照历史运行');
    const picker = runs.querySelector('select');
    await wait(()=>picker.options.length===3,'Missing version-specific tasks '+runs.textContent);
    const choose = value=>{
      picker.value=value;
      picker.dispatchEvent(new Event('change'));
    };
    const staleFetch=window.fetch;
    let release, fail=true;
    window.fetch=async (url,...args)=>{
      if (!String(url).includes('/runs/'+tasks.quote)) return staleFetch(url,...args);
      if (fail) {fail=false;return Response.json({error:{message:'模拟失败'}},{status:503});}
      const response=await staleFetch(url,...args);
      const body=await response.json();
      await new Promise(resolve=>{release=resolve;});
      return Response.json(body);
    };
    try {
      choose(tasks.quote);
      await wait(()=>runs.textContent.includes('无法核对'),'Missing error recovery');
      press(runs,'刷新记录');
      await wait(()=>release,'Missing delayed run');
      choose(tasks.filing);
      await wait(()=>path.textContent.includes('本次选中此出口'),'Filing exit missing');
      release();
      await new Promise(resolve=>setTimeout(resolve,100));
      assert(path.textContent.includes('本次选中此出口') && runs.textContent.includes(tasks.filing.slice(0,8)),
        'Late quote receipt overwrote filing');
    } finally { release?.(); window.fetch=staleFetch; }
    choose(tasks.quote);
    assert(!path.textContent.includes('本次选中此出口'),'Old evidence displayed while loading');
    await wait(()=>path.textContent.includes('本次选择其他出口 · 行情'),'Expected quote branch');
    assert(path.querySelector('[data-run-node=filing]').textContent.includes('已跳过'),'Skipped branch inferred as run');
    assert(!runs.textContent.includes('PRIVATE'),'Task input leaked');
    window.workflowRevisionsQA={phase:'run-paths'};
    await wait(()=>window.workflowRevisionsContinue==='run-paths','Run screenshot timeout',600);
    const exit=path.querySelector('select');
    exit.selectedIndex=0;
    exit.dispatchEvent(new Event('change'));
    assert(path.textContent.includes('本次选中此出口') && path.querySelector('[data-run-node=quote]').textContent==='已完成',
      'Rebuilt path did not retain task evidence');
    press(runs,'设为对照');
    choose(tasks.filing);
    await wait(()=>runs.querySelector('[data-diagnostic=quote]')?.textContent.includes('原为已完成'),'运行差异');
    const diff=runs.querySelector('select[aria-label="筛选运行节点"]');
    diff.value='changed';diff.dispatchEvent(new Event('change'));
    assert(!runs.querySelector('[data-diagnostic=quote]').hidden && !runs.querySelector('[data-diagnostic=report]').hidden &&
      runs.querySelector('[data-diagnostic=start]').hidden, '差异筛选应识别上游变化并忽略纯耗时波动');
    diff.value='all';diff.dispatchEvent(new Event('change'));
    const search=runs.querySelector('input[type=search]');
    search.value=tasks.filing;
    search.dispatchEvent(new Event('input'));
    assert([...picker.options].filter(o=>o.value&&!o.hidden).length===1,'任务搜索错误');
    const report=runs.querySelector('[data-diagnostic=report]');
    report.open=true;
    assert(report.textContent.includes('命中上游') && report.textContent.includes('filing') &&
      !report.textContent.includes('quote') && runs.textContent.includes('Token 未知'),'汇合来源错误');
    const save=HTMLAnchorElement.prototype.click;
    const create=URL.createObjectURL;
    let exported,download;
    URL.createObjectURL=blob=>{exported=blob.text();return create.call(URL,blob);};
    HTMLAnchorElement.prototype.click=function(){download=this.download;};
    try {
      press(runs,'导出脱敏诊断');
      const json=await exported;
      assert(download==="运行诊断.json" && JSON.parse(json).length===6 && !/PRIVATE|quote|filing|资料整理/.test(json),'诊断导出未脱敏');
    } finally { HTMLAnchorElement.prototype.click=save; URL.createObjectURL=create; }
    report.scrollIntoView({block:'center'});
    window.workflowRevisionsQA={phase:'debug-run'};
    await wait(()=>window.workflowRevisionsContinue==='debug-run','诊断截图',600);
    press(runs,'仅看静态路径');
    assert(!path.textContent.includes('已完成') && !path.textContent.includes('本次选中此出口'),'Reset left evidence');
    press(runs,'对照历史运行');
    await wait(()=>picker.options.length===3,'Run list did not reopen');
    choose(tasks.quote);
    await wait(()=>path.textContent.includes('本次选中此出口'),'Task not reselected');
    press(panel,'交换');
    assert(!panel.querySelector('.revision-path'),'Stale path after swap');
    const reverse = await expand(first.revision);
    assert(reverse.querySelector('[data-node=quote]'),'Stale exit after swap');
    assert(!reverse.textContent.includes('已完成'),'Task survived a revision swap');
    press(panel.querySelector('.revision-runs'),'对照历史运行');
    await wait(()=>panel.textContent.includes('此版本暂无可核对的运行记录'),'Cross-revision receipt');
    layer.close();
    const saved = await req('/'+first.id);
    assert(saved.revision===second.revision,'Path inspection modified the saved version');
    const rewired=forkGraph(3);
    rewired.edges[1].output='b';
    rewired.edges[2].output='a';
    await req('/'+first.id,'PUT',{name:first.name,graph:rewired,base_revision:second.revision});
    press(card(first.name),'版本记录');
    const last=dialog();
    press(last,'对比两个版本');
    await wait(()=>last.querySelector('[data-revision=to]').options.length===3,'Rewired version missing');
    press(last,'开始对比');
    const entry=await wait(()=>[...last.querySelectorAll('.revision-target')].find(row=>
      row.textContent.includes('资料整理 (quote) · 入线变化')), 'Unmatched incoming change');
    assert(entry.querySelector('summary')?.textContent==='查看目标节点','Unexpected upstream cause');
    entry.querySelector('summary').click();
    const info=await wait(()=>entry.querySelector('.revision-node'),'No rewired node locator');
    assert(info.textContent.includes('资料分类 · 分类 · 财报') && entry.querySelectorAll('[data-node]').length===1,
      'Rewire-only target did not show its new entry');
    last.close();
  }
  const seeRevision = async (revision, label) => {
    const layer = dialog();
    const prefix = '版本 · ' + revision.slice(0,8);
    await wait(() => [...layer.querySelectorAll('button')].find(row => row.textContent.startsWith(prefix)), 'Missing prior revision');
    press(layer, prefix);
    await wait(() => layer.querySelector('.wfchat-graph-list')?.textContent.includes(label), 'Version preview missing');
    return layer;
  };
  async function compare(layer, message) {
    const details = layer.querySelector('.wfcat-revision-diff');
    assert(details, 'Historical version comparison missing');
    details.querySelector('summary').click();
    await wait(() => details.textContent.includes(message), 'Comparison result missing: ' + message);
    return details;
  }

  window.workflowRevisionsQA = {phase:'starting'};
  async function run() {
    await wait(() => memoryKey && window.WorkflowChat && $('workflow-canvas-nav'), 'Console did not initialize');
    const previous = JSON.parse(sessionStorage.getItem(stateKey) || 'null');
    const name = previous?.name || '风险核对流程 ' + crypto.randomUUID().slice(0, 4);
    const laterName = name + ' · 第二版';
    if (previous) {
      const entry = await wait(() => !document.querySelector('.workflow-catalog').hidden && card(name), 'Restored card did not survive refresh');
      press(entry, '版本记录');
      const layer = await seeRevision(previous.source, '原版摘要');
      const bounds = layer.getBoundingClientRect();
      assert(bounds.left >= 0 && bounds.right <= innerWidth, 'Revision dialog overflowed the viewport');
      assert(layer.textContent.includes('恢复自 ' + previous.source.slice(0,8)), 'Current revision attribution missing');
      await compare(layer, '流程内容一致');
      sessionStorage.removeItem(stateKey);
      window.workflowRevisionsQA = {phase:'passed-refresh', viewport:innerWidth, paths:previous.paths};
      return;
    }

    DesktopWorkbench.setMode('focus');
    const first = await req('', 'POST', {name:'研究报告分支复核',graph:forkGraph(2)});
    const second = await req('/'+first.id, 'PUT', {name:first.name,graph:forkGraph(3),base_revision:first.revision});
    const tasks={};
    for (const [kind,message] of [['quote','行情'],['filing','财报']]) {
      const task=await req('/'+first.id+'/runs','POST',{revision:second.revision,key:crypto.randomUUID(),
        message:message+' PRIVATE',parameters:{},conversation:false});
      await wait(async()=> (await api('tasks/'+task.id,'GET',undefined,undefined,
        {...AnalysisMode.capture(),mode:'professional'})).status.state==='completed','Branch task incomplete');
      tasks[kind]=task.id;
    }
    const source = await req('', 'POST', {name, graph:graph('原版摘要'), description:'保留原始报告口径'});
    const submitted = await req('/' + source.id + '/runs', 'POST', {
      revision:source.revision, key:crypto.randomUUID(), message:'核对测试样本', parameters:{},
    });
    const update = (base, label) => req('/' + source.id, 'PUT', {
      name:laterName, graph:graph(label, true), base_revision:base.revision, description:'更新报告口径',
    });
    const current = await update(source, '第二版摘要');
    $('workflow-canvas-nav').click();
    await checkPaths(first,second,tasks);
    let entry = await wait(() => card(laterName), 'Updated flow missing from directory');
    press(entry, '版本记录');
    let layer = dialog();
    const oldLabel = '版本 · ' + source.revision.slice(0, 8);
    await wait(() => layer.textContent.includes(oldLabel), 'Version listing missing');
    const fetchVersion = window.fetch;
    let release, delayed = false;
    const gate = new Promise(resolve => { release = resolve; });
    window.fetch = async (url, ...options) => {
      const response = await fetchVersion(url, ...options);
      if (String(url).endsWith('/revisions/' + source.revision)) { delayed = true; await gate; }
      return response;
    };
    try {
      press(layer, oldLabel);
      await wait(() => delayed, 'Old selection was not delayed');
      press(layer, '当前 · ');
      const preview = () => layer.querySelector('.wfchat-graph-list')?.textContent;
      await wait(() => preview()?.includes('第二版摘要'), 'Current version did not render');
      release();
      await new Promise(resolve => setTimeout(resolve, 100));
      assert(preview()?.includes('第二版摘要'), 'Late response replaced the current selection');
    } finally {
      release();
      window.fetch = fetchVersion;
    }
    layer = await seeRevision(source.revision, '原版摘要');
    const original = await compare(layer, '已保存内容的差异');
    for (const phrase of [
      '更新节点 · 第二版摘要 → 原版摘要 · 名称、配置、画布位置',
      '新增节点 · 原版归档', '移除节点 · 新版核查',
      '新增连线 · 原版归档.value → 输出.value', '移除连线 · 新版核查.value → 输出.value',
      '更新流程名称', '更新流程描述', '更新画布注释',
    ]) assert(original.textContent.includes(phrase), 'Missing revision change: ' + phrase);
    press(layer, '恢复此版本');
    await update(current, '并发更新摘要');
    press(layer, '确认恢复');
    await wait(() => layer.textContent.includes('流程已有更新'), 'Concurrent edit did not block restore');
    layer.close();
    press(entry, '版本记录');
    layer = dialog();
    press(layer, '对比两个版本');
    const panel = layer.querySelector('.revision-pair');
    const [from, to] = panel.querySelectorAll('select');
    await wait(() => from.options.length === 3, 'Three saved versions missing');
    from.value = source.revision;
    to.value = current.revision;
    to.dispatchEvent(new Event('change'));
    press(panel, '开始对比');
    const view = await wait(() => panel.querySelector('.revision-graph'), 'Saved graph comparison missing');
    for (const expected of ['原版摘要 → 第二版摘要','移除节点 · 原版归档','新增节点 · 新版核查',
      '新增连线 · 新版核查.value → 输出.value','移除连线 · 原版归档.value → 输出.value','更新画布注释'])
      assert(view.textContent.includes(expected), 'Saved pair omitted ' + expected);
    const impact = panel.querySelector('.revision-impact')?.textContent || '';
    for (const item of ['2 个节点待复核','直接引用 · 第二版摘要','输出 · 入线变化','间接可达 · 第二版摘要','直接引用 · 新版核查'])
      assert(impact.includes(item), 'Unexpected downstream impact ' + impact);
    assert(!impact.includes('原版归档'), 'Removed path still reachable');
    const merged = panel.querySelectorAll('.revision-path')[1];
    merged.querySelector('summary').click();
    const change = await wait(()=>merged.querySelector('select'),'Multiple sources not available');
    assert(change.options.length===2,'Wrong number of change sources');
    change.value = 'template';
    change.dispatchEvent(new Event('change'));
    assert(merged.querySelectorAll('[data-node]').length===3,'Intermediate audit missing');
    change.value = 'audit';
    change.dispatchEvent(new Event('change'));
    assert(merged.querySelectorAll('[data-node]').length===2,'Wrong direct path');
    assert(!view.textContent.includes('并发更新摘要') && !panel.querySelector('.revision-tool'), 'Unexpected current graph or tool');
    press(layer, '查看版本');
    layer = await seeRevision(source.revision, '原版摘要');
    const currentLabel = '当前 · ';
    const restoredComparison = await compare(layer, '并发更新摘要 → 原版摘要');
    assert(!restoredComparison.textContent.includes('第二版摘要'), 'Reopening reused an outdated comparison baseline');
    press(layer, currentLabel);
    await wait(() => layer.querySelector('.wfchat-graph-list')?.textContent.includes('并发更新摘要'), 'Current preview missing');
    assert(!layer.querySelector('.wfcat-revision-diff'), 'Current version should not compare with itself');
    layer = await seeRevision(source.revision, '原版摘要');
    await compare(layer, '并发更新摘要 → 原版摘要');
    window.finishWorkflowRevisionQA = async () => {
      press(layer, '恢复此版本');
      press(layer, '确认恢复');
      entry = await wait(() => !dialog() && card(name), 'Restored card did not appear');
      assert(!card(laterName), 'Restore duplicated the workflow card');
      entry.click();
      await wait(() => DesktopWorkbench.canvasSnapshot().graph.nodes.some(node => node.data.label === '原版摘要'), 'Restored canvas not loaded');
      $('workflow-canvas-nav').click();
      press(card(name), '在对话中使用');
      const history = await wait(() => $('workflow-chat-history').querySelector('[data-run="' + submitted.id + '"]'), 'Original run missing');
      history.click();
      await wait(() => $('workflow-chat-messages').querySelector('.wfchat-output')?.textContent.includes('原版摘要 核对测试样本'),
        'Original output missing after restore');
      assert($('workflow-chat-messages').textContent.includes(source.revision.slice(0,8)), 'Original run version missing');
      $('workflow-canvas-nav').click();
      sessionStorage.setItem(stateKey, JSON.stringify({name, source:source.revision, paths:{tasks,staleIgnored:true,reverseEmpty:true,fork:true,merged:true,swap:true,duplicateLabels:true,multipleSources:true,rewired:true}}));
      return {phase:'passed', originalRun:submitted.id};
    };
    window.workflowRevisionsQA = {phase:'preview', source:source.revision};
  }
  run().catch(error => { window.workflowRevisionsQA = {phase:'failed', error:error.stack}; });
})();
