/* Run through gstack browse against browser_console_fixture.py --agent-provider-port. */
(() => {
  if(location.hostname!=='127.0.0.1')throw Error('Use the disposable console fixture');
  const wait=async (read,message)=>{
    for(let index=0;index<400;index++) {
      const value=read();
      if(value)return value;
      await new Promise(resolve=>setTimeout(resolve,80));
    }
    throw Error(message);
  };
  const assert=(value,message)=>{if(!value)throw Error(message);};
  const config=()=>$('desktop-node-config');
  const history=()=>$('desktop-node-runtime');
  const graph=()=>DesktopWorkbench.canvasSnapshot().graph;
  const find=type=>graph().nodes.find(node=>node.data.type===type);
  const card=node=>document.querySelector('[data-workflow-node="'+node.id+'"]');
  const field=key=>config().querySelector('[data-config-key="'+key+'"]');
  const button=(root,title)=>[...root.querySelectorAll('button')].find(item=>item.textContent.trim()===title && !item.disabled);
  const click=(root,title)=>{const action=button(root,title);assert(action,'Missing action '+title);action.click();};
  const set=(control,value)=>{
    assert(control,'Expected field for '+value);
    control.value=value;
    control.dispatchEvent(new Event('input',{bubbles:true}));
  };
  const stage=async name=>{
    window.workflowAgentQA={stage:name};
    await wait(()=>window.workflowAgentContinue===name,'Screenshot gate timed out '+name);
  };
  const selectOutput=ref=>{
    const outputPanel=config();
    outputPanel.querySelector('[aria-label="添加输出变量"]').click();
    set(outputPanel.querySelector('[aria-label="输出变量名"]'),'result');
    outputPanel.querySelector('[aria-label="选择输出变量来源"]').click();
    const choice=document.querySelector('.workflow-knowledge-popup:popover-open [data-ref="'+ref+'"]');
    assert(choice,'Output variable unavailable '+ref);choice.click();
  };
  const save=()=>click(config(),'保存节点');
  const pick=type=>{
    const tab=$('workflow-node-library').querySelector('[data-node-type="'+type+'"]');
    assert(tab && !tab.disabled,'Unavailable node '+type);
    tab.click();
    return find(type);
  };
  const add=(node,type,port='value')=>{card(node).querySelector('.out[data-port="'+port+'"]').click();return pick(type);};
  const title='Agent 浏览器验收';
  const flowCard=()=>[...document.querySelectorAll('.wfcat-card')].find(item=>item.textContent.includes(title));
  const edit=()=>document.querySelector('[data-workflow-surface=edit]').click();
  const run=async message=>{
    click($('desktop-focus'),'运行流程');
    const form=await wait(()=>document.querySelector('[data-workflow-run-form][open] form'),'Run dialog not found');
    set(form.elements.message,message);form.requestSubmit();
    await wait(()=>document.querySelector('[data-workflow-surface=run][aria-pressed=true]'),'Run timeline did not open');
  };
  async function verifyFailure(agent){
    const ordinary=graph().edges.find(edge=>edge.source===agent.id && edge.output!=='error').target;
    const handler=graph().edges.find(edge=>edge.source===agent.id && edge.output==='error').target;
    const before=window.fetch;
    let submission,release,partial;
    const gate=new Promise(resolve=>{release=resolve;});
    try {
      window.fetch=async(url,options)=>{
        const path=String(url);
        if(partial && path.startsWith('/api/tasks/'+submission.id+'/events?'))await gate;
        const response=await before(url,options);
        if(options?.method==='POST' && path==='/api/tasks' && response.ok)submission=await response.clone().json();
        if(partial || !submission || !path.startsWith('/api/tasks/'+submission.id+'/events?'))return response;
        const page=await response.clone().json();
        const index=page.events.findIndex(e=>e.kind==='agent_failure' && e.step===agent.id);
        if(index<0)return response;
        // Split a real event page at the failure. Resume with the server cursor,
        // so the selected port, node results and final task are never synthesized.
        partial=page.events[index];
        return Response.json({...page,events:page.events.slice(0,index+1),task:submission});
      };
      await run('测试异常出口');
      card(agent).click();
      await wait(()=>history().textContent.includes('WORKFLOW_AGENT_LIMIT'),'Agent failure record missing');
      assert(partial?.policy==='branch' && card(agent).dataset.status==='running','未截取到出口确定前的中间状态');
      await stage('failure-pending');
      assert(history().querySelector('.workflow-agent-run-banner').dataset.state==='running' &&
        history().textContent.includes('等待节点输出') && !history().textContent.includes('实际出口'),
        '异常处理尚未完成就提前显示了实际出口或空对象');
    } finally {window.fetch=before;release();}
    await wait(()=>card({id:handler})?.dataset.status==='completed' && card({id:ordinary})?.dataset.status==='skipped',
      '异常出口没有完成或普通出口未跳过');
    assert(history().textContent.includes('error') && history().textContent.includes('异常出口') &&
      history().textContent.includes('实际出口') && !history().textContent.includes('等待节点输出'),'Agent failure route missing');
    await stage('failure');
    const get=part=>api('tasks/'+submission.id+part,'GET',undefined,undefined,AnalysisMode.capture());
    const {events,task}=await get('/events?after=0&snapshot=1');
    const outputs=task?.artifacts[0]?.parts[0]?.data.workflow_outputs;
    const exit=events.find(e=>e.step===agent.id && e.kind==='model_exit');
    const result=events.find(e=>e.step===handler && e.kind==='node_result');
    assert(exit?.selected==='error' && partial.seq<exit.seq && exit.seq<result?.seq &&
      events.filter(e=>e.step===agent.id && e.kind==='agent_failure').length===1 &&
      result.summary.value.result.code==='WORKFLOW_AGENT_LIMIT' && task.status.state==='completed' &&
      outputs?.length===1 && outputs[0].node===handler && outputs[0].value.result.code==='WORKFLOW_AGENT_LIMIT',
      '异常原因、实际出口、下游或任务原件不一致');
    card({id:handler}).click();
    assert(history().textContent.includes('WORKFLOW_AGENT_LIMIT'),'异常出口未交付结构化原因');
    await stage('failure-output');
    return {id:task.id,events:events.length,sequence:[partial.seq,exit.seq,result.seq],output:handler,
      skipped:ordinary,code:outputs[0].value.result.code};
  }
  window.workflowAgentQA={stage:'starting'};
  (async()=>{
    await wait(()=>memoryKey && window.WorkflowChat && $('workflow-canvas-nav'),'Console did not initialize');
    if(sessionStorage.getItem('agent-acceptance-saved')) {
      await wait(()=>flowCard()&&!flowCard().closest('.workflow-catalog').hidden,'Saved workflow directory did not restore');
      flowCard().click();
      const agent=await wait(()=>find('analysis'),'Agent was not restored');
      card(agent).click();
      $('workflow-node-config-tab').click();
      assert(field('strategy').value==='function_calling' && field('max_iterations').value==='3','Strategy or rounds not persisted');
      assert(field('parameters.temperature').value==='0','Zero override not persisted');
      assert(field('instruction').value.includes('合成资料'),'Instruction not persisted');
      assert(field('tools').querySelector('input:checked'),'Read-only tool not persisted');
      $('workflow-node-runtime-tab').click();
      await wait(()=>history().textContent.includes('已读取演示资料（完整流程）'),'Previous Agent run did not reopen');
      await stage('replay');
      $('workflow-node-config-tab').click();
      set(field('on_error'),'branch');set(field('max_iterations'),'1');save();
      add(agent,'output','error');
      selectOutput(agent.id+'.error');save();
      const failure=await verifyFailure(agent);
      sessionStorage.removeItem('agent-acceptance-saved');
      window.workflowAgentQA={stage:'completed',failure,checks:['settings','strategy','tool','parameters','debug','workflow','reload','history','error branch','pending failure','named error output']};
      return;
    }
    DesktopWorkbench.setMode('focus');
    $('workflow-canvas-nav').click();$('wfcat-new').click();$('workflow-canvas-empty').click();
    await wait(()=>$('workflow-node-library').querySelector('[data-node-type=input]:not(:disabled)'),'Workflow catalog missing');
    const start=pick('input'), agent=add(start,'analysis');
    set(config().querySelector('[name=label]'),'Agent 2');
    const model=await wait(()=>[...field('model').options].find(option=>option.textContent.includes('deepseek-v4-flash')),'Fixture model missing');
    set(field('model'),model.value);
    assert(field('strategy').value==='fixed' && field('max_iterations').disabled &&
      field('max_iterations').value==='1' && config().querySelector('.workflow-iteration-hint').textContent.includes('一次'),
    'Fixed execution advertised an ineffective round budget');
    config().querySelector('.workflow-agent-strategy-button').click();
    const menu=config().querySelector('.workflow-agent-strategy-picker');
    assert(menu.matches(':popover-open') && button(menu,'FunctionCalling') && button(menu,'ReAct'),'Strategy popup missing');
    await stage('strategy');
    click(menu,'ReAct');
    assert(field('strategy').value==='react','ReAct selection did not update the node draft');
    assert(!field('max_iterations').disabled && field('max_iterations').value==='3','ReAct limit not enabled');
    set(field('max_iterations'),'5');
    config().querySelector('.workflow-agent-strategy-button').click();click(menu,'顺序调用');
    assert(field('max_iterations').disabled && field('max_iterations').value==='1','Fixed rounds must be one');
    config().querySelector('.workflow-agent-strategy-button').click();click(menu,'ReAct');
    assert(field('max_iterations').value==='5','Switching back lost the unsaved iteration limit');
    set(field('max_iterations'),'3');
    config().querySelector('.workflow-agent-strategy-button').click();
    click(menu,'FunctionCalling');
    config().querySelector('[aria-label="添加工具"]').click();
    const picker=config().querySelector('.workflow-agent-tool-picker');
    await wait(()=>button(picker,'演示资料 · get_context') || picker.querySelector('.workflow-agent-tool-choices button'),'Authorized tool missing');
    picker.querySelector('.workflow-agent-tool-choices button').click();
    const toggle=field('tools').querySelector('input');
    toggle.click();assert(!toggle.checked,'Tool was not disabled');
    toggle.click();assert(toggle.checked,'Tool was not enabled');
    set(field('instruction'),'# 角色\n你负责根据合成资料回答问题。\n\n# 输入\n收到的问题是 {{'+start.id+'.message}}。\n\n# 步骤\n1. 使用授权的演示资料工具。\n2. 根据工具返回的数据简要回答。\n3. 标注资料来源。');
    set(field('template'),'请阅读资料，回答 {{'+start.id+'.message}}');
    set(field('parameters.temperature'),'0');
    save();
    add(agent,'output');
    selectOutput(agent.id+'.value');save();
    card(agent).click();
    const inspector=$('desktop-workflow-inspector');
    assert(card(agent).offsetWidth===208 && card(agent).offsetHeight===160,'Card size does not match the reference');
    assert(inspector.offsetWidth===360,'Inspector size does not match the reference');
    assert(card(agent).textContent.includes('FunctionCalling') && card(agent).textContent.includes('工具箱'),'Card content missing');
    const modelName=card(agent).querySelector('.workflow-llm-model-name');
    assert(modelName.textContent==='deepseek-v4-flash' && modelName.scrollWidth<=modelName.clientWidth,'Card clipped the reference model name');
    assert(field('tools').querySelector('input:checked'),'Tool selection lost on node save');
    if(!$('workflow-node-library').hidden)$('workflow-library-toggle').click();
    $('desktop-focus').querySelector('[data-viewport-action=fit]').click();
    const bounds=card(agent).getBoundingClientRect();
    const anchors=card(agent).querySelectorAll('.in[data-port="source"],.workflow-llm-card-outlets .out');
    assert(anchors.length>=4,'智能体的参数或输出端口缺失');
    for(const port of anchors){
      const rect=port.getBoundingClientRect(), x=rect.left+rect.width/2, y=rect.top+rect.height/2;
      assert(x>=bounds.left-8 && x<=bounds.right+8 && y>=bounds.top-8 && y<=bounds.bottom+8,
        port.title+' 端口超出卡片');
      assert(Number(getComputedStyle(port).opacity)>0 && document.elementFromPoint(x,y)===port,port.title+' 选中后端口不可见或无法点击');
    }
    await stage('settings');
    const dependencies=()=>document.querySelector('dialog.workflow-issues[open] [data-dependency="ready"]');
    click($('desktop-focus'),'校验流程');
    const checked=await wait(dependencies,'Agent dependency missing');
    assert(checked.textContent.includes('Agent 2') && checked.textContent.includes('已授权只读'),'Wrong dependency state');
    assert(checked.textContent.includes('演示资料 · get_context'),'Service label missing');
    assert(checked.closest('dialog').querySelector('[data-change="新增"] code')?.textContent.endsWith(':get_context'),
      'Missing new Agent candidate');
    await stage('dependencies');
    const chosen=AnalysisMode.read('tools');
    AnalysisMode.write('tools',[]);
    click(checked.closest('dialog'),'重新检查授权');
    const denied=await wait(()=>document.querySelector('dialog.workflow-issues[open] [data-dependency="blocked"]'),'Unselected tool not blocked');
    assert(denied.textContent.includes('本轮未选择'),'No actionable reason');
    await stage('dependencies-blocked');
    AnalysisMode.write('tools',chosen??null);
    click(denied.closest('dialog'),'重新检查授权');
    const refreshed=await wait(()=>dependencies() && dependencies()!==checked && dependencies(),'Recheck missing');
    refreshed.click();
    assert(config().querySelector('[name=label]').value==='Agent 2','Did not locate the selected dependency');
    const queryToken=field('template').parentElement.querySelector('.workflow-agent-variable-token');
    assert(queryToken?.textContent.includes('message'),'Upstream variable preview missing');
    config().scrollTop=config().scrollHeight;
    await stage('details');
    config().scrollTop=0;
    config().querySelector('[data-llm-parameters]').click();
    assert(config().querySelector('.workflow-llm-parameters').matches(':popover-open'),'Model settings did not open');
    await stage('model');
    config().querySelector('[data-llm-parameters]').click();
    $('desktop-node-test').click();
    const debug=await wait(()=>document.querySelector('dialog.workflow-run-dialog[open] form'),'Debug dialog missing');
    set(debug.elements.request,JSON.stringify({message:'单节点检查',parameters:{}}));debug.requestSubmit();
    await wait(()=>history().textContent.includes('已读取演示资料（单节点）'),'Single Agent debug did not complete');
    await stage('debug');
    edit();
    $('desktop-workflow-save').click();
    const saveDialog=await wait(()=>document.querySelector('dialog.workflow-chat-dialog[open]'),'Save dialog missing');
    set(saveDialog.querySelector('[name=name]'),title);saveDialog.querySelector('form').requestSubmit();
    await wait(flowCard,'Saved Agent workflow unavailable');
    if(!flowCard().closest('.workflow-catalog').hidden)flowCard().click();
    await wait(()=>card(agent)?.getClientRects().length,'Saved Agent canvas unavailable');
    await run('完整流程检查');
    card(agent).click();
    await wait(()=>history().textContent.includes('已读取演示资料（完整流程）'),'Full workflow did not complete');
    assert(history().textContent.includes('SUCCESS') && history().textContent.includes('原生工具调用'),'Run status or actual provider mode missing');
    assert(history().querySelector('.workflow-agent-run-banner').textContent.includes('16'),'Provider usage was not accumulated');
    assert(history().textContent.includes('实际策略') && history().textContent.includes('FunctionCalling') &&
      history().textContent.includes('开始时剩余工具次数'),'Missing execution budget snapshot');
    await stage('runtime');
    edit();
    $('workflow-canvas-nav').click();
    sessionStorage.setItem('agent-acceptance-saved','1');
    window.workflowAgentQA={stage:'reload'};
  })().catch(error=>{window.workflowAgentQA={stage:'failed',message:error.message,stack:error.stack,inspector:config()?.innerText.slice(0,800),runtime:history()?.innerText.slice(0,800)};});
  return 'Agent browser acceptance started';
})()
