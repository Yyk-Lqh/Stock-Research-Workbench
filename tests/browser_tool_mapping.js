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
    const flow=await api('workflows/definitions','POST',{graph,name:'研究资料查询'},undefined,{...AnalysisMode.capture(),mode:'professional'});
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
    window.mappingQA={stage:'passed',mapping:true,preview:true,taskCount:runs,output:true};
  })().catch(error=>{window.mappingQA={stage:'failed',error:error.stack};}).finally(()=>{window.fetch=original;});
})()