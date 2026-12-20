/* Exercise draft editing, revision restoration and both execution entry points. */
(() => {
  if(location.hostname!=='127.0.0.1' || location.port!=='18799')throw Error('Use the workflow validation fixture');
  const assert=(condition,message)=>{if(!condition)throw Error(message);};
  const wait=async (get,message)=>{
    for(let attempt=0;attempt<240;attempt++) {
      const value=await get();if(value)return value;
      await new Promise(resolve=>setTimeout(resolve,65));
    }
    throw Error(message);
  };
  const stage=async name=>{
    window.validationQA={stage:name};
    await wait(()=>window.validationContinue===name,'Screenshot gate timed out: '+name);
  };
  const click=(host,name)=>{
    const button=[...host.querySelectorAll('button')].find(item=>item.textContent.trim()===name);
    assert(button,'Missing action: '+name);button.click();
  };
  const set=(node,value,event='input')=>{
    node.value=value;node.dispatchEvent(new Event(event,{bubbles:true}));
  };
  const board=()=>$('desktop-focus');
  const card=id=>document.querySelector('[data-workflow-node="'+id+'"]');
  const graph=()=>DesktopWorkbench.canvasSnapshot().graph;
  const check=()=>click(board(),'校验流程');
  const problems=()=>document.querySelector('dialog.workflow-issues[open]');
  const fixture='并行摘要与明细';
  const savedCard=()=>[...document.querySelectorAll('.wfcat-card')].find(item=>item.querySelector('h3')?.textContent===fixture);
  const node=(id,type,label,x,y,config)=>({id,position:{x,y},data:{type,label,config}});
  const fields=(...names)=>names.map(name=>({name,type:'text',required:true}));
  const key='workflow-validation-refresh';
  async function leaveDuringValidation(action,{returnEarly=false,fail=false}={}){
    const original=window.fetch;
    let release,review=false,requested=0;
    try{
      window.fetch=async(url,...args)=>{
        const endpoint=String(url);
        if(args[0]?.method==='POST' && /\/(?:tasks|runs)$/.test(endpoint))requested++;
        const response=await original(url,...args);
        const preview=action==='校验计划' && endpoint==='/api/workflows/preview';
        if(!review && (preview || endpoint==='/api/workflows/validate' && JSON.parse(args[0].body).include_dependencies)){
          review=true;
          await new Promise(resolve=>{release=resolve;});
          if(fail)throw Error('上次访问的校验失败');
        }
        return response;
      };
      click(board(),action);
      await wait(()=>release,'没有捕获校验回执 '+action);
      WorkflowChat.showDirectory();
      await wait(()=>savedCard()?.checkVisibility(),'目录未显示');
      if(returnEarly){
        WorkflowChat.showCanvas();
        await wait(()=>card('reply')?.checkVisibility(),'同一画布未及时重开');
      }
      release();
      await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
      assert(!document.querySelector('dialog.workflow-run-dialog[open]') && requested===0,
        '离开画布后旧校验仍打开弹窗或提交任务 '+action);
      assert((returnEarly?card('reply'):savedCard()).checkVisibility(),'校验回执跳走了当前页面');
    }finally{window.fetch=original;release?.();}
    if(!returnEarly && action==='运行流程')await stage('left-before-validation');
    if(!returnEarly)WorkflowChat.showCanvas();
    await wait(()=>card('reply')?.checkVisibility(),'返回画布失败');
  }
  async function leaveDuringImport(){
    const original=DesktopWorkbench.canvasSnapshot().source;
    const file=$('desktop-workflow-file'), transfer=new DataTransfer();
    const pending=JSON.stringify({...graph(),nodes:graph().nodes.map(n=>({...n,data:{...n.data,label:'迟到文件'}}))});
    transfer.items.add(new File([pending],'pending.json',{type:'application/json'}));
    file.files=transfer.files;
    let release;
    file.files[0].text=()=>new Promise(resolve=>{release=()=>resolve(pending);});
    file.dispatchEvent(new Event('change',{bubbles:true}));
    assert(release,'没有开始读入文件');
    WorkflowChat.showDirectory();
    await wait(()=>savedCard()?.checkVisibility(),'导入期间没有回到目录');
    WorkflowChat.showCanvas();
    await wait(()=>card('reply')?.checkVisibility(),'导入期间没有重开原图');
    release();
    await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
    assert(DesktopWorkbench.canvasSnapshot().source===original && !card('reply').textContent.includes('迟到文件'),
      '已离开的导入操作仍覆盖当前画布');
  }
  async function verifyRunToolbar(){
    const run=board().querySelector('.workflow-run-primary'), indicator=$('desktop-workflow-validation');
    const buttons=[...board().querySelectorAll('.desktop-flow-toolbar-actions button')];
    const editor=['运行流程','校验计划','校验流程','自定义流程','保存为可选流程'].map(label=>buttons.find(b=>b.textContent===label));
    const menu=board().querySelector('.workflow-file-menu');
    menu.open=true;
    const back=buttons.find(b=>b.textContent==='返回流程列表');
    assert(board().dataset.workflowSurface==='run' && back?.checkVisibility(),'回放未保留返回目录入口');
    assert(editor.every(b=>b && !b.checkVisibility()) && !indicator.checkVisibility(),'只读回放仍展示当前草稿操作');
    menu.open=false;
    let reads=0;
    const original=window.fetch;
    try{
      window.fetch=(url,...args)=>{
        if(/^\/api\/workflows\/(validate|preview)$/.test(String(url)))reads++;
        return original(url,...args);
      };
      run.click();click(board(),'校验流程');click(board(),'校验计划');indicator.click();
      await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
      assert(reads===0 && !document.querySelector('dialog.workflow-run-dialog[open]'),'回放仍能请求当前草稿');
    }finally{window.fetch=original;}
    board().querySelector('[data-workflow-surface=edit]').click();
    menu.open=true;
    assert(editor.every(b=>b.checkVisibility()) && indicator.checkVisibility(),'回到编辑后没有恢复原操作');
    menu.open=false;
    click(board(),'校验计划');
    const plan=await wait(()=>[...document.querySelectorAll('dialog[open]')].find(d=>d.textContent.includes('运行前计划')),
      '重新编辑后无法核对计划');
    assert(plan.textContent.includes('整理明细'),'编辑视图未校验已修复的图');
    click(plan,'关闭');
  }
  const edgeIds=()=>graph().edges.map(edge=>[edge.source,edge.output||'value',edge.target,edge.input||'value'].join('.'));
  function connect(source,target,output='value',input='value') {
    card(source).click();
    const form=$('desktop-node-config').querySelector('.desktop-flow-connect');
    form.closest('details').open=true;
    set(form.elements.target,target,'change');
    set(form.elements.output,output);
    set(form.elements.input,input);
    assert(form.elements.output.value===output && form.elements.input.value===input,'Port selection missing');
    form.requestSubmit();
  }
  async function save(creating) {
    $('desktop-workflow-save').click();
    if(creating) {
      const layer=await wait(()=>document.querySelector('dialog.workflow-chat-dialog[open]'),'Workflow save did not open');
      set(layer.querySelector('[name=name]'),fixture);
      layer.querySelector('form').requestSubmit();
    }
    return wait(()=>savedCard() && !savedCard().closest('.workflow-catalog').hidden,'Workflow card was not saved');
  }
  const fit=()=>board().querySelector('[data-viewport-action=fit]').click();
  window.validationQA={stage:'starting'};
  (async()=>{
    await wait(()=>memoryKey && $('workflow-canvas-nav'),'Console did not initialize');
    const restored=JSON.parse(sessionStorage.getItem(key)||'null');
    if(!restored) {
      applyTheme('light',false);
      DesktopWorkbench.setMode('hall');set($('conversation-message'),'普通模式独立的验收草稿');
      await DesktopWorkbench.setMode('focus');
      const mock=await api('models','POST',{name:'并行验收 Mock',provider:'mock'});
      const config=await api('settings');
      await api('settings','PUT',{...config,default_model_id:mock.id});
      $('workflow-canvas-nav').click();
      const fresh=await wait(()=>$('wfcat-new')&&!$('wfcat-new').closest('.workflow-catalog').hidden&&$('wfcat-new'),
        'Workflow directory unavailable');
      fresh.click();
      await wait(()=>document.body.classList.contains('workflow-mobile-canvas'),'New canvas unavailable');
      const nodes=[
        node('start','input','用户输入',55,105,{fields:[{name:'count',type:'number',required:true,default:2}]}),
        node('model','llm','生成摘要',345,70,{template:'摘要 {{start.message}}',format:'text'}),
        node('detail','template','整理明细',345,310,{template:'数量 {{start.count}}'}),
        node('reply','output','汇合结果',740,65,{format:'json',fields:fields('summary','detail')}),
        node('audit','output','复核结果',740,325,{format:'json',fields:fields('summary','detail')}),
      ];
      const file=$('desktop-workflow-file'), transfer=new DataTransfer();
      transfer.items.add(new File([JSON.stringify({version:2,nodes,edges:[]})],'validation.json',{type:'application/json'}));
      file.files=transfer.files;file.dispatchEvent(new Event('change',{bubbles:true}));
      await wait(()=>card('audit'),'Graph import failed');
      connect('start','model');connect('start','detail');
      for(const target of ['reply','audit']) {
        connect('model',target,'value','summary');connect('detail',target,'value','detail');
      }
      assert(graph().edges.length===6,'Fan-out or distinct field connections missing');
      assert(await DesktopWorkbench.checkWorkflow(),'Valid many-to-many graph failed validation');
      connect('detail','model');connect('model','detail');
      assert(graph().edges.length===8 && document.querySelector('path[data-edge-id][data-invalid]'),'Cycle was discarded or not marked');
      $('desktop-workflow-undo').click();$('desktop-workflow-undo').click();
      assert(graph().edges.length===6 && await DesktopWorkbench.checkWorkflow(),'Undo did not restore the acyclic flow');
      $('desktop-node-close').click();
      if(!$('workflow-node-library').hidden)$('workflow-library-toggle').click();
      fit();await stage('many');
      connect('detail','reply','value','summary');
      assert(!await DesktopWorkbench.checkWorkflow(),'A second parallel writer to the same single-value port was accepted');
      check();
      const conflict=await wait(()=>[...problems()?.querySelectorAll('.desktop-flow-issue') || []]
        .find(item=>item.textContent.includes('单值端口')),'Missing parallel single-value port conflict');
      conflict.click();
      assert($('desktop-workflow-inspector').dataset.node==='reply','Single-value conflict did not locate the target');
      $('desktop-workflow-undo').click();
      connect('start','reply','count','summary');
      assert(edgeIds().includes('start.count.reply.summary'),'Incompatible edge was discarded');
      check();
      const problem=await wait(problems,'Issue list did not open');
      const issue=await wait(()=>[...problem.querySelectorAll('.desktop-flow-issue')].find(item=>item.textContent.includes('summary')),
        'Typed port issue is missing');
      issue.click();
      assert($('desktop-workflow-inspector').dataset.node==='reply','Issue did not locate the target');
      assert(card('reply').hasAttribute('data-invalid') && document.querySelector('path[data-edge-id][data-invalid]'),'Graph did not mark the error');
      await stage('issue');
      click(board(),'运行流程');
      await wait(problems,'Trying to run an invalid draft did not open issues');
      click(problems(),'关闭');
      await save(true);
      assert(savedCard().textContent.includes('草稿'),'Invalid graph was not stored as a draft');
      sessionStorage.setItem(key,JSON.stringify({edges:edgeIds()}));
      window.validationQA={stage:'reload'};
      return;
    }
    DesktopWorkbench.setMode('focus');WorkflowChat.showDirectory();
    await wait(savedCard,'Saved draft did not load after refresh');
    // A directory request already in flight when a direct save finishes
    // must never turn the repaired version back into a draft.
    const originalFetch=window.fetch;
    let release, captured=false;
    window.fetch=async (url,...args)=>{
      if(captured || !/^\/api\/workflows\/definitions\?/.test(String(url)))return originalFetch(url,...args);
      captured=true;
      const response=await originalFetch(url,...args);
      const data=await response.clone().json();
      assert(data.items.some(item=>item.name===fixture && item.draft),'Delayed response did not contain the draft');
      await new Promise(resolve=>{release=resolve;});
      return response;
    };
    await wait(()=>{if(!captured)WorkflowChat.showDirectory();return release;},'Missing delayed directory response');
    window.fetch=originalFetch;
    savedCard().click();
    await wait(()=>card('reply'),'Draft canvas did not open');
    assert(JSON.stringify(edgeIds())===JSON.stringify(restored.edges),'Port bindings did not survive refresh');
    card('reply').click();
    const invalid=graph().edges.find(edge=>edge.source==='start'&&edge.target==='reply');
    const row=$('desktop-node-config').querySelector('[data-connection-id="'+invalid.id+'"]');
    assert(row,'Target inspector did not show the incoming link');click(row,'×');
    assert(await DesktopWorkbench.checkWorkflow(),'Repaired graph did not pass');
    $('desktop-workflow-undo').click();assert(graph().edges.length===7,'Undo did not restore the removed wire');
    $('desktop-workflow-redo').click();assert(graph().edges.length===6,'Redo did not remove the wire');
    await save(false);
    assert(savedCard().textContent.includes('可运行'),'Repaired version did not become runnable');
    release();
    await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
    assert(savedCard().textContent.includes('可运行'),'Late directory response replaced the repaired version with a draft');
    savedCard().click();
    await wait(()=>card('reply'),'Repaired canvas did not open');
    const definition=DesktopWorkbench.canvasSnapshot().definition;
    await leaveDuringValidation('运行流程');
    await leaveDuringValidation('校验流程');
    await leaveDuringValidation('运行流程',{returnEarly:true});
    await leaveDuringValidation('校验流程',{returnEarly:true,fail:true});
    await leaveDuringValidation('校验计划');
    await leaveDuringValidation('校验计划',{returnEarly:true});
    await leaveDuringImport();
    assert(DesktopWorkbench.canvasSnapshot().definition.revision===definition.revision,'迟到校验改变了打开的版本');
    click(board(),'运行流程');
    const form=await wait(()=>document.querySelector('[data-workflow-run-form][open] form'),'Run inputs did not open');
    set(form.elements.message,'画布验收');form.requestSubmit();
    await wait(()=>$('desktop-node-runtime').textContent.includes('摘要 画布验收'),'Canvas run did not display the result');
    card('reply').click();
    await stage('run');
    await verifyRunToolbar();
    WorkflowChat.showDirectory();
    click(await wait(savedCard,'Flow card disappeared'),'在对话中使用');
    await wait(()=>$('workflow-chat-choose').textContent===fixture&&!$('workflow-chat-send').disabled,'Repaired flow cannot run from chat');
    set($('workflow-chat-message'),'对话验收');$('workflow-chat-form').requestSubmit();
    await wait(()=>$('workflow-chat-messages').textContent.includes('摘要 对话验收'),'Chat run did not return the named fields');
    const history=await api('workflows/definitions/'+definition.id+'/runs','GET',undefined,undefined,AnalysisMode.capture());
    assert(history.items.length===2 && history.items.every(item=>item.version===definition.revision),
      'Canvas and chat did not use the same saved revision');
    DesktopWorkbench.setMode('hall');
    await wait(()=>$('conversation-message').value==='普通模式独立的验收草稿','Standard mode draft changed');
    sessionStorage.removeItem(key);
    window.validationQA={stage:'passed',draft:true,lateCatalog:true,lateRun:true,lateValidation:true,
      staleRejections:true,delayedChecks:6,lateImport:true,readOnlyToolbar:true,extraTasks:0,run:true,chat:true,edges:edgeIds().length};
  })().catch(error=>{window.validationQA={stage:'failed',message:error.message,stack:error.stack,
    status:$('desktop-workflow-message')?.textContent,issues:problems()?.textContent};});
  return 'Workflow validation started';
})()
