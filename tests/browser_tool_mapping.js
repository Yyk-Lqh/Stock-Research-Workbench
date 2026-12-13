/* gstack /browse. Only the throwaway local stdio fixture is allowed here. */
(() => {
  if (location.origin!=='http://127.0.0.1:19598') throw Error('Use the mapping fixture');
  const wait=async (read,label)=>{
    for(let i=0;i<350;i++){
      const value=read();
      if(value)return value;
      await new Promise(resolve=>setTimeout(resolve,65));
    }
    throw Error('Timed out: '+label);
  };
  const assert=(condition,message)=>{if(!condition)throw Error(message);};
  const click=(host,label)=>{
    const action=[...host.querySelectorAll('button')].find(el=>el.textContent.trim()===label && !el.disabled);
    assert(action,'Missing '+label);
    action.click();
  };
  const set=(el,value)=>{
    el.value=value;
    assert(el.value===value,'Missing option '+value);
    el.dispatchEvent(new Event('input',{bubbles:true}));
  };
  const stage=async name=>{
    window.mappingQA={stage:name};
    await wait(()=>window.mappingContinue===name,'capture '+name);
  };
  const original=window.fetch;
  let runs=0;
  window.mappingQA={stage:'starting'};
  (async()=>{
    await wait(()=>memoryKey && consoleConfigState==='ready','identity');
    applyTheme('light',false);
    const profile=(await api('mcp')).find(item=>item.name==='演示资料');
    const binding=profile.id+':get_context';
    const node=(id,type,label,config)=>({id,data:{type,label,config}});
    const graph={version:2,nodes:[
      node('start','input','标的输入',{fields:[{name:'ticker',label:'证券代码',type:'text',required:true}]}),
      node('fetch','tool','读取研究资料',{binding}),
      node('report','output','汇总资料',{source:'fetch.value',format:'json'})],
      edges:[{source:'start',target:'fetch'},{source:'fetch',target:'report'}]};
    const flow=await api('workflows/definitions','POST',{graph,draft:true,name:'研究资料查询'},undefined,{...AnalysisMode.capture(),mode:'professional'});
    ConsoleNavigation.navigate('workflow-canvas');
    assert(DesktopWorkbench.useDefinition(flow) && DesktopWorkbench.focusReference('fetch'),'open graph');
    const form=()=>$('desktop-node-config');
    const mapper=()=>form().querySelector('.tm-map');
    await wait(()=>form().querySelector('.tm-schema')?.textContent.includes('subject'),'discover local inputs');
    set(form().querySelector('[data-config-key=argumentMode]'),'mapped');
    click(mapper(),'填入必填项');
    const row=mapper().querySelector('.tm-row');
    assert(row.querySelector('input').value==='subject','required field missing');
    set(row.querySelector('select'),'start.ticker');
    assert(mapper().scrollWidth<=mapper().clientWidth,'mapping rows overflow');

    click(form(),'保存节点');
    const config=()=>DesktopWorkbench.canvasSnapshot().graph.nodes.find(el=>el.id==='fetch').data.config;
    await wait(()=>config().bindings?.[0]?.source==='start.ticker','save mapping');
    assert(!config().source,'shadowed object input');
    const valid=await DesktopWorkbench.checkWorkflow({requireClean:true});
    assert(valid,'validation');
    await wait(()=>form().querySelector('.tm-schema')?.textContent.includes('subject'),'saved mapping fields');
    await stage('mapping-editor');
    window.fetch=(url,options)=>{
      if(String(url).endsWith('/api/tasks') && options?.method==='POST')runs++;
      return original(url,options);
    };
    $('desktop-node-test').click();
    const debug=await wait(()=>document.querySelector('dialog.workflow-run-dialog[open] form:has(.tm-preview)'),'debug dialog');
    const preview=()=>debug.querySelector('.tm-preview');
    set(debug.querySelector('#tm-test-ticker'),'FIXTURE.SZ');
    click(debug,'编辑 JSON');
    assert(JSON.parse(debug.elements.request.value).parameters.ticker==='FIXTURE.SZ','switch to JSON');
    set(debug.elements.request,'{');
    click(preview(),'预览请求');
    await wait(()=>preview().textContent.includes('有效的 JSON'),'malformed input');
    const sample=JSON.stringify({message:'单节点核对',parameters:{ticker:'FIXTURE.SZ'}},null,2);
    set(debug.elements.request,sample);
    click(debug,'按字段填写');
    assert(debug.querySelector('#tm-test-ticker').value==='FIXTURE.SZ','restore visual field');
    click(preview(),'预览请求');
    await wait(()=>preview().querySelector('pre')?.textContent.includes('FIXTURE.SZ'),'preview');
    assert(JSON.parse(preview().querySelector('pre').textContent).subject==='FIXTURE.SZ','incorrect request');
    assert(runs===0,'preview started a task');
    await stage('mapping-preview');
    set(debug.querySelector('#tm-test-ticker'),'TEST.SZ');
    assert(!preview().querySelector('pre'),'stale preview');
    set(debug.querySelector('#tm-test-ticker'),'FIXTURE.SZ');
    debug.requestSubmit();
    const result=await wait(()=>$('desktop-node-runtime').querySelector('.tm-json'),'tool output');
    assert(result.textContent.includes('FIXTURE.SZ') && runs===1,'real tool output differs from preview');
    assert(JSON.parse(result.textContent).value.subject==='FIXTURE.SZ','large output lost structure');
    click($('desktop-node-runtime'),'展开摘要');
    assert(result.classList.contains('tm-expanded'),'expand output');
    click($('desktop-node-runtime'),'收起摘要');
    result.scrollIntoView({block:'center'});
    await stage('mapping-result');
    const backup=(await api('mcp')).find(item=>item.name==='备用资料');
    const chain=structuredClone(graph);
    chain.nodes[1].data.config.bindings=[{name:'subject',source:'start.ticker'}];
    chain.nodes.splice(2,0,node('detail','tool','查询事实详情',{binding:backup.id+':get_context'}));
    chain.nodes[3].data.config.source='detail.value';
    chain.edges.splice(1,1,{source:'fetch',target:'detail'},{source:'detail',target:'report'});
    const next=await api('workflows/definitions','POST',{graph:chain,draft:true,name:'工具串联测试'},undefined,{...AnalysisMode.capture(),mode:'professional'});
    assert(DesktopWorkbench.useDefinition(next) && DesktopWorkbench.focusReference('detail'),'open second tool');
    await wait(()=>form().querySelector('.tm-schema')?.textContent.includes('subject'),'second input');
    set(form().querySelector('[data-config-key=argumentMode]'),'mapped');
    click(mapper(),'填入必填项');
    const ref=mapper().querySelector('[data-reference]');
    set(ref,'fetch.value');
    const picker=()=>mapper().querySelector('.tm-path select');
    const input=()=>mapper().querySelector('.tm-path input');
    await wait(()=>picker()?.textContent.includes('facts[0].id'),'nested fields');
    set(picker(),'facts[0].value');
    assert(mapper().textContent.includes('声明类型 · 数值'),'wrong type');
    set(input(),'facts[-1].id');
    assert(input().getAttribute('aria-invalid')==='true' && mapper().textContent.includes('路径格式无效'),'index validation');
    click(form(),'保存节点');
    await wait(()=>form().querySelector('.workflow-node-feedback')?.textContent.includes('路径格式无效'),'invalid path save rejected');
    set(input(),'facts[2].id');
    assert(input().getAttribute('aria-invalid')==='false','stale index error');
    assert(mapper().textContent.includes('声明类型 · 文本'),'changed index lost type');
    set(ref,'start.ticker');
    assert(!input().value && !input().offsetWidth,'stale path');
    set(ref,'fetch.value');
    await wait(()=>picker().offsetWidth,'reloaded paths');
    set(picker(),'facts[0].id');
    set(mapper().querySelector('.tm-path label:last-child select'),'omit');
    click(form(),'保存节点');
    const stored=()=>DesktopWorkbench.canvasSnapshot().graph.nodes.find(el=>el.id==='detail').data.config.bindings?.[0];
    await wait(()=>stored()?.path==='facts[0].id' && stored().missing==='omit','save path');
    assert(await DesktopWorkbench.checkWorkflow({requireClean:true}),'chain validation');
    await wait(()=>picker()?.value==='facts[0].id','restore field');
    assert(mapper().scrollWidth<=mapper().clientWidth,'path editor overflow');
    input().scrollIntoView({block:'center'});
    await stage('mapping-paths');
    $('desktop-node-test').click();
    const dialog=await wait(()=>document.querySelector('dialog[open] form:has(.tm-chain)'),'chain dialog');
    assert(dialog.querySelector('.tm-chain').textContent.includes('2 个工具节点'),'chain count');
    set(dialog.querySelector('#tm-test-ticker'),'FIXTURE.SZ');
    click(dialog,'预览请求');
    await wait(()=>dialog.textContent.includes('fetch.value.facts[0].id'),'pending path');
    assert(dialog.textContent.includes('未取得变量值') && !dialog.querySelector('.tm-json') && runs===1,'fabricated preview');
    await stage('mapping-chain');
    dialog.requestSubmit();
    const final=await wait(()=>{
      const pre=$('desktop-node-runtime').querySelector('.tm-json');
      return pre && JSON.parse(pre.textContent).value?.subject==='mcp-close' && pre;
    },'downstream tool subject');
    assert(runs===2,'expected one task per explicit debug');
    final.scrollIntoView({block:'center'});
    await stage('mapping-chain-result');
    const trace=()=>$('desktop-node-runtime').querySelector('.tt-panel');
    assert(trace()?.textContent.includes('1 次调用') && trace().textContent.includes('mcp-close'),'missing trace for second tool');
    assert(trace().querySelector('.tt-origin').textContent==='fetch.value.facts[0].id','wrong source');
    trace().scrollIntoView({block:'center'});
    await stage('mapping-trace');
    click(trace(),'对比上次运行');
    const empty=await wait(()=>document.querySelector('.tt-dialog[open]')?.textContent.includes('没有更早') &&
      document.querySelector('.tt-dialog[open]'),'no earlier run');
    click(empty,'关闭');
    click(trace(),'重新调试');
    const retry=await wait(()=>document.querySelector('dialog[open] form:has(.tm-chain)'),'explicit retry');
    assert(runs===2 && retry.querySelector('#tm-test-ticker').value==='','retry automatically submitted or leaked inputs');
    click(retry,'关闭');
    await wait(()=>input()?.value==='facts[0].id','editable path after retry');
    set(input(),'facts[999].id');
    set(mapper().querySelector('.tm-path label:last-child select'),'error');
    click(form(),'保存节点');
    await wait(()=>stored()?.path==='facts[999].id' && !stored().missing,'save missing path');
    $('desktop-node-test').click();
    const missing=await wait(()=>document.querySelector('dialog[open] form:has(.tm-chain)'),'failure dialog');
    set(missing.querySelector('#tm-test-ticker'),'FIXTURE.SZ');
    missing.requestSubmit();
    await wait(()=>trace()?.textContent.includes('WORKFLOW_VARIABLE_MISSING'),'failed node trace');
    assert(trace().textContent.includes('未调用工具') && trace().textContent.includes('facts[999].id'),'incorrect failure location');
    trace().scrollIntoView({block:'center'});
    await stage('mapping-failure');
    click(trace(),'对比上次运行');
    const compare=await wait(()=>document.querySelector('.tt-dialog[open]:has(.tt-grid)'),'previous node result');
    assert(compare.textContent.includes('facts[0].id') && compare.textContent.includes('facts[999].id') &&
      compare.textContent.includes('mcp-close') && compare.textContent.includes('变化项'),'historical differences');
    const details=compare.querySelector('details');
    details.querySelector('summary').click();
    assert(details.open && details.innerText.includes('mcp-close'),'expand previous output');
    details.querySelector('summary').click();
    await stage('mapping-compare');
    click(compare,'关闭');
    assert(runs===3,'viewing history submitted a task');
    trace().querySelector('.tt-origin').click();
    await wait(()=>trace()?.querySelector('.tt-origin')?.textContent==='start.ticker','locate source');
    assert(trace().textContent.includes('FIXTURE.SZ'),'wrong source input');
    document.querySelector('[data-workflow-node="detail"]').dispatchEvent(new PointerEvent('pointerdown',{bubbles:true,button:0}));
    await wait(()=>trace()?.textContent.includes('WORKFLOW_VARIABLE_MISSING'),'return to error');
    click(trace(),'检查参数');
    await wait(()=>input()?.value==='facts[999].id','open failed mapping');
    assert(runs===3,'edit action submitted a task');
    set(input(),'facts[0].id');
    click(form(),'保存节点');
    await wait(()=>stored()?.path==='facts[0].id','save correction');
    $('desktop-node-test').click();
    const fixed=await wait(()=>document.querySelector('dialog[open] form:has(.tm-chain)'),'corrected dialog');
    set(fixed.querySelector('#tm-test-ticker'),'FIXTURE.SZ');
    fixed.requestSubmit();
    await wait(()=>trace()?.textContent.includes('mcp-close') && trace().textContent.includes('1 次调用'),'corrected result');
    assert(runs===4,'unexpected repeated calls');
    trace().scrollIntoView({block:'start'});
    await stage('mapping-recovered');
    const old=document.createElement('div');
    ToolTrace.render(old,{node:chain.nodes[2],record:{value:{metadata:{workflow:{graph:chain}}}},
      graph:chain,events:[{kind:'node_result',status:'completed'}]});
    assert(old.textContent.includes('没有参数解析明细') && !old.querySelector('.tt-origin'),'invented old metadata');
    window.mappingQA={stage:'passed',mapping:true,preview:true,taskCount:runs,output:true,chainSubject:'mcp-close',recovered:true,legacy:true,
      failure:'WORKFLOW_VARIABLE_MISSING',comparison:true,locate:true,retry:true};
  })().catch(error=>{window.mappingQA={stage:'failed',error:error.stack};}).finally(()=>{window.fetch=original;});
})()