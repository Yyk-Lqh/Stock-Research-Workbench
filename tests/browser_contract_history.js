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
      node('read','tool','读取研究资料',{binding,source:'start.args',
        outputs:[{name:'evidence',path:['facts'],type:'any'}]}),
      node('out','output','资料汇总',{format:'json',fields:[{name:'record',type:'object',required:true,source:'read.value'},
        {name:'sources',type:'any',required:true,source:'read.evidence'}]})],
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
    // Keep an unfinished editor change while comparing two non-current versions across pages.
    DesktopWorkbench.focusReference('read');
    const label=$('desktop-node-config').querySelector('[name="label"]');
    label.value='未提交的本机修改';
    label.dispatchEvent(new Event('input',{bubbles:true}));
    const edits=()=>JSON.stringify(DesktopWorkbench.canvasSnapshot().edits);
    const pending=edits();
    assert(pending.includes(label.value),'missing local edit');
    let latest=updated;
    for (let i=0;i<19;i++) latest=await call(url,'PUT',{
      name:saved.name,description:'后续保存 '+i,graph:updated.graph,base_revision:latest.revision
    });
    WorkflowChat.showDirectory();
    const card=await wait(()=>[...document.querySelectorAll('.wfcat-card')].find(el=>el.querySelector('h3')?.textContent===saved.name),'version card');
    card.querySelector('.wfcat-versions').click();
    const layer=await wait(()=>document.querySelector('dialog.workflow-chat-dialog[open]'),'version history');
    const click=name=>{
      const control=[...layer.querySelectorAll('button')].find(el=>el.textContent===name && !el.disabled);
      assert(control,'missing '+name);
      control.click();
    };
    click('对比两个版本');
    const panel=layer.querySelector('.revision-pair');
    const [from,to]=panel.querySelectorAll('select');
    const choose=(select,value)=>{
      select.value=value;
      assert(select.value===value,'revision not in list');
      select.dispatchEvent(new Event('change'));
    };
    await wait(()=>to.options.length===20,'first page');
    assert(to.value===latest.revision,'wrong default target');
    choose(to,updated.revision);
    click('加载更早的版本');
    await wait(()=>from.options.length===21,'second page');
    assert(to.value===updated.revision,'pagination reset chosen target');
    choose(from,updated.revision);
    assert(panel.querySelector('.primary').disabled,'same revision accepted');
    choose(from,saved.revision);
    const realFetch=window.fetch;
    let release, fail=true;
    window.fetch=async (endpoint,...options)=>{
      if (!String(endpoint).includes('/revisions/compare-tools?')) return realFetch(endpoint,...options);
      if (fail) {fail=false;return Response.json({error:{message:'请重试'}},{status:503});}
      const reply=await realFetch(endpoint,...options);
      const data=await reply.json();
      await new Promise(resolve=>{release=resolve;});
      return Response.json(data);
    };
    try {
      click('开始对比');
      await wait(()=>panel.textContent.includes('重试对比'),'retry');
      click('重试对比');
      await wait(()=>release,'late pair');
      click('交换');
      release();
      await new Promise(resolve=>setTimeout(resolve,80));
      assert(!panel.querySelector('.revision-tool'),'late response replaced selection');
    } finally { window.fetch=realFetch; }
    click('开始对比');
    await wait(()=>panel.querySelector('.revision-tool')?.textContent.includes('新增 market'),'reverse fields');
    click('交换');
    assert(!panel.querySelector('.revision-tool'),'stale details left on screen');
    click('开始对比');
    await wait(()=>panel.querySelector('.revision-tool')?.textContent.includes('移除 market'),'forward fields');
    const impact=panel.querySelector('.revision-impact')?.textContent || '';
    assert(['1 个节点待复核','资料汇总','直接引用 · 读取研究资料','输出字段 facts 已变更','引用整对象'].every(t=>impact.includes(t)),impact);
    assert(panel.textContent.includes('工具契约') && panel.textContent.includes('顶层字段变化 4 项') &&
      !panel.textContent.includes('PRIVATE_VALUE') && !panel.textContent.includes('未提交的本机修改'),'unexpected saved comparison');
    window.contractHistoryQA={stage:'saved-comparison'};
    await wait(()=>window.contractHistoryContinue==='saved-comparison','comparison captures');
    const route=panel.querySelector('.revision-path');
    route.querySelector('summary').click();
    await wait(()=>route.querySelector('[data-node=read]'),'tool path missing');
    route.querySelector('[data-node=read]').click();
    assert(route.querySelector('.revision-node').textContent.includes('节点 read') &&
      !route.textContent.includes('PRIVATE_VALUE') && !route.textContent.includes(binding),'Unexpected node details');
    click('对照历史运行');
    const records=panel.querySelector('.revision-runs select');
    await wait(()=>records.options.length===2,'Wrong task scope');
    records.value=task.id;
    records.dispatchEvent(new Event('change'));
    await wait(()=>route.querySelector('.revision-node').textContent.includes('工具参数已读取 · 标的输入'),'Resolved input missing');
    assert(!route.textContent.includes('FIXTURE.SZ') && !route.textContent.includes('PRIVATE_VALUE'),'Task data leaked');
    click('查看版本');
    assert(!panel.querySelector('.revision-tool'),'old summary retained');
    layer.close();
    assert(edits()===pending && (await call(url)).revision===latest.revision,'comparison changed draft or saved flow');
    ConsoleNavigation.navigate('tools');
    await wait(()=>$('history-toggle').getClientRects().length,'history toggle');
    $('history-toggle').click();
    const historyPanel=$('tool-history');
    const form=historyPanel.querySelector('form');
    form.elements.task.value=task.id;
    form.requestSubmit();
    const locate=await wait(()=>historyPanel.querySelector('[data-call]'),'professional task location');
    const details=locate.closest('details');
    details.open=true;
    const viewer=()=>document.querySelector('dialog.workflow-call-location[open]');
    let failOnce=true;
    let reads=0;
    let resolveLate;
    window.fetch=(url,options)=>{
      if (String(url).includes('/runs/'+task.id+'?call=')) {
        reads++;
        if (failOnce) {
          failOnce=false;
          return Response.json({error:{message:'模拟失败'}},{status:503});
        }
      }
      if (reads===3 && String(url).includes('/runs/'+task.id+'?call='))
        return new Promise(resolve=>{resolveLate=()=>resolve(Response.json({error:{message:'迟到响应'}},{status:503}));});
      return realFetch(url,options);
    };
    try {
      locate.click();
      const retry=await wait(()=>[...viewer()?.querySelectorAll('button') || []].find(el=>el.textContent==='重新定位'),'retry location');
      retry.click();
      const info=await wait(()=>viewer()?.querySelector('.revision-node') && viewer().textContent,'loaded original node');
      assert([updated.revision.slice(0,12),task.id.slice(0,8),'读取研究资料 (read)','节点已完成','调用 #'+locate.dataset.call,
        '标的输入 (start)','工具参数已读取','资料汇总 (out)','无参数读取证据'].every(label=>info.includes(label)),info);
      assert(![latest.revision.slice(0,12),'PRIVATE_VALUE','FIXTURE.SZ','未提交的本机修改'].some(value=>info.includes(value)),
        'Wrong revision or private data exposed');
      const timeline=viewer().querySelector('.call-timeline');
      assert(!timeline.open && timeline.querySelectorAll('button').length===1,'single call should start collapsed');
      window.contractHistoryQA={stage:'call-location'};
      await wait(()=>window.contractHistoryContinue==='call-location','location captures');
      viewer().querySelector('header button').click();
      assert(!viewer() && details.open && form.elements.task.value===task.id,'Lost task filters');
      assert(edits()===pending && (await call(url)).revision===latest.revision && reads===2,'Location changed editor or saved version');
      locate.click();
      await wait(()=>resolveLate,'delayed lookup');
      viewer().querySelector('header button').click();
      resolveLate();
      await new Promise(resolve=>setTimeout(resolve,70));
      assert(!viewer() && details.open && edits()===pending,'Late lookup changed the closed view');
    } finally { window.fetch=realFetch; }
    window.contractHistoryQA={stage:'passed',task:task.id,callEvent:locate.dataset.call,callRevision:updated.revision,readEvidence:true,impact,changes:4,historyPreserved:true,localBeforeSave:true,
      versions:21,paging:true,reverse:true,retry:true,staleIgnored:true,draftPreserved:true};
  })().catch(error=>{window.contractHistoryQA={stage:'failed',error:error.stack,notice:dialog()?.innerText.slice(-450)};});
})();
