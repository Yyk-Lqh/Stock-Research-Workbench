/* gstack /browse only. This local service starts with a reviewed historical declaration. */
(() => {
  if (location.origin!=='http://127.0.0.1:19647') throw Error('Use the contract history fixture');
  const wait = async (read,label) => {
    for (let i=0;i<360;i++) {
      const value=await read();
      if (value) return value;
      await new Promise(resolve=>setTimeout(resolve,65));
    }
    throw Error('Timeout '+label);
  };
  const assert = (value,label)=>{ if(!value) throw Error(label); };
  const dialog=()=>document.querySelector('dialog.workflow-issues[open]');
  const press=label=>{
    const button=[...dialog().querySelectorAll('button')].find(b=>b.textContent===label && !b.disabled);
    assert(button,'Missing '+label);
    button.click();
  };
  const pin=flow=>flow.graph.nodes.find(n=>n.id==='read').data.config.contracts[binding];
  let binding;
  window.contractHistoryQA={stage:'starting'};
  (async()=>{
    await wait(()=>memoryKey && consoleConfigState==='ready','identity');
    applyTheme('light',false);
    const service=(await api('mcp')).find(item=>item.name==='演示资料');
    binding=service.id+':get_context';
    const call=(path,method='GET',body)=>api(path,method,body,undefined,{...AnalysisMode.capture(),mode:'professional'});
    const node=(id,type,label,config)=>({id,data:{type,label,config}});
    const graph={version:2,nodes:[
      node('start','input','标的输入',{fields:[{name:'args',type:'object',required:true}]}),
      node('read','tool','读取研究资料',{binding,source:'start.args'}),
      node('out','output','资料汇总',{source:'read.value',format:'json'})],
      edges:[{source:'start',target:'read'},{source:'read',target:'out'}]};
    const base='workflows/definitions';
    const saved=await call(base,'POST',{name:'行情资料字段复核',graph});
    const url=base+'/'+saved.id;
    const old=pin(saved);
    assert(!JSON.stringify(saved).includes('PRIVATE_VALUE'),'leaked default');
    const discovery=await call('mcp/'+service.id+'/test','POST',{});
    await call('mcp/'+service.id+'/tool-review','POST',{tools:['get_context'],discovery_token:discovery.discovery_token});
    ConsoleNavigation.navigate('workflow-canvas');
    assert(DesktopWorkbench.useDefinition(saved) && DesktopWorkbench.focusReference('read'),'open saved flow');
    await DesktopWorkbench.checkWorkflow({show:true});
    press('重新绑定');
    const diff=await wait(()=>dialog()?.querySelector('.wl-check details'),'field diff');
    const message=diff.innerText.replace(/\s+/g,' ');
    assert(['输入 · 移除 market','输入 · 变更 subject','可选 → string · 必填','输出 · 新增 subject',
      '输出 · 变更 facts','object · 可选 → array · 必填'].every(token=>message.includes(token)),message);
    assert(!dialog().textContent.includes('PRIVATE_VALUE') && !dialog().textContent.includes('仅保留旧版指纹'),'false fallback');
    assert(pin(DesktopWorkbench.canvasSnapshot())===old,'automatic rebind');
    window.contractHistoryQA={stage:'field-diff'};
    await wait(()=>window.contractHistoryContinue==='field-diff','captures');
    press('应用并重新校验');
    await wait(()=>dialog()?.querySelector('[data-dependency="ready"]'),'fresh validation');
    press('关闭');
    const current=pin(DesktopWorkbench.canvasSnapshot());
    assert(current!==old && pin(await call(url))===old,'local only');
    $('desktop-workflow-save').click();
    const updated=await wait(async()=>{const item=await call(url);return item.revision!==saved.revision && item;},'new revision');
    assert(pin(updated)===current && pin(await call(url+'/revisions/'+saved.revision))===old,'revision history');
    const task=await call(url+'/runs','POST',{key:crypto.randomUUID(),revision:updated.revision,message:'查询演示资料',
      parameters:{args:{subject:'FIXTURE.SZ'}}});
    await wait(async()=> (await call('tasks/'+task.id)).status.state==='completed','updated tool');
    window.contractHistoryQA={stage:'passed',task:task.id,changes:4,historyPreserved:true,localBeforeSave:true};
  })().catch(error=>{window.contractHistoryQA={stage:'failed',error:error.stack,notice:dialog()?.innerText.slice(-450)};});
})();
