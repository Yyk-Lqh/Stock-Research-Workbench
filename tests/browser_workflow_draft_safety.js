/* gstack /browse。模拟本机草稿写入失败，无外部服务。 */
(() => {
  if(location.origin!=='http://127.0.0.1:19780')throw Error('只能在隔离草稿夹具内运行');
  const qa=window.workflowDraftSafetyQA={stage:'starting',checks:[],gaps:[]};
  const assert=(ok,message)=>{if(!ok)throw Error(message);};
  const verify=(ok,label)=>(ok?qa.checks:qa.gaps).push(label);
  const wait=async(read,message)=>{
    for(let i=0;i<240;i++){
      const value=read();if(value)return value;
      await new Promise(resolve=>setTimeout(resolve,55));
    }
    throw Error(message);
  };
  async function shot(name){
    qa.stage=name;
    await wait(()=>window.workflowDraftSafetyContinue===name,'截图未完成 '+name);
  }
  const one=(selector,host=document)=>host.querySelector(selector);
  const snap=()=>DesktopWorkbench.canvasSnapshot();
  const panel=()=>$('desktop-node-config');
  const click=(host,label)=>{
    const button=[...host.querySelectorAll('button')].find(b=>b.textContent.trim()===label&&!b.disabled&&b.checkVisibility());
    assert(button,'没有可用的'+label);button.click();
  };
  function set(input,value){
    assert(input&&!input.disabled,'草稿字段不可用');
    input.value=value;input.dispatchEvent(new Event('input',{bubbles:true}));
  }
  const marker='workflow-draft-safety', fieldName='research_note';
  const noStorageWarning=()=>!one('[data-draft-warning]')?.checkVisibility()&&
    !$('desktop-workflow-message').textContent.includes('本机草稿未保存');
  const entry=()=>snap().graph.nodes[0].id;
  const getDraft=()=>snap().edits.find(([id])=>id===entry())?.[1]?.config.fields?.[0];
  const name=()=>one('[data-config-key=fields]',panel());
  const original=()=>one('[data-config-key=default]',panel());
  const draftReady=()=>getDraft()?.name===fieldName&&getDraft().defaultRaw==='"草稿甲"'&&
    name()?.value===fieldName&&original()?.value==='"草稿甲"'&&snap().graph.nodes[0].data.config.fields.length===0;
  function seed(){
    if(!name())click(panel(),'添加字段');
    set(name(),fieldName);set(original(),'"草稿甲"');
    assert(draftReady(),'未形成独立的入口节点表单草稿');
  }
  const detail={environment:'dev',headers:{score:1},token_count:8,score:0,enabled:false};
  const imported={version:2,mode:'system',nodes:[
    {id:'inbox',position:{x:100,y:110},data:{type:'input',label:'导入入口',config:{fields:[
      {name:'metadata',type:'object',required:true,default:detail,prefill:true}
    ]}}},
    {id:'echo',position:{x:440,y:110},data:{type:'output',label:'只回显资料',
      config:{format:'json',fields:[{name:'proof',type:'text',source:'inbox.message',required:true},
        {name:'detail',type:'object',source:'inbox.metadata',required:true}]}}}
  ],edges:[{source:'inbox',target:'echo'}]};
  async function replace(kind){
    const menu=one('.workflow-file-menu'), action=one('[data-workflow-action="'+kind+'"]',menu);
    if(!menu.open)one('summary',menu).click();
    assert(action.checkVisibility()&&!action.disabled,'流程管理没有提供 '+kind);
    const confirm=window.confirm;
    window.confirm=()=>true;
    const prior=snap().source;
    try{
      action.click();
      if(kind==='import'){
        const transfer=new DataTransfer();
        transfer.items.add(new File([JSON.stringify(imported)],'仅自定义图.json',{type:'application/json'}));
        const file=$('desktop-workflow-file');
        file.files=transfer.files;file.dispatchEvent(new Event('change',{bubbles:true}));
      }
      await wait(()=>snap().source!==prior&&snap().graph.nodes.length>1,'画布未切换 '+kind);
    }finally{window.confirm=confirm;}
  }
  async function checkImport(){
    const raw=window.fetch;
    let validated,task,count=0;
    window.fetch=async(url,options)=>{
      if(url==='/api/workflows/validate'&&options.method==='POST')validated=JSON.parse(options.body).workflow;
      if(url==='/api/tasks'&&options.method==='POST'){
        const workflow=JSON.parse(options.body).workflow;
        count++;
        if(workflow.mode!=='custom'||workflow.graph?.nodes.map(n=>n.id).join(',')!=='inbox,echo')
          throw Error('阻止意外运行系统模板');
        const response=await raw(url,options);
        task=await response.clone().json();
        return response;
      }
      return raw(url,options);
    };
    try{
      click($('desktop-focus'),'校验流程');
      const dialog=await wait(()=>one('dialog.workflow-issues[open]'),'未显示导入校验');
      const custom=snap().source.mode==='custom'&&validated?.mode==='custom'&&
        validated.graph.nodes.map(n=>n.id).join(',')==='inbox,echo';
      verify(custom,'导入伪装为系统的图后只校验自定义图');
      verify(JSON.stringify(validated?.graph.nodes[0].data.config.fields[0].default)===JSON.stringify(detail),
        '校验请求保留业务对象中的 environment、headers 和 token_count');
      await shot('import-validation');
      click(dialog,'关闭');
      if(!custom)return;
      click($('desktop-focus'),'运行流程');
      const form=await wait(()=>one('[data-workflow-run-form][open] form'),'没有显示自定义变量运行表单');
      set(form.elements.message,'导入图回显样本');click(form,'开始运行');
      await wait(()=>task?.id&&one('[data-workflow-node=echo]')?.dataset.status==='completed','导入图未完成');
      one('[data-workflow-node=echo]').click();
      const runtime=$('desktop-node-runtime');
      await wait(()=>runtime.dataset.node==='echo'&&runtime.textContent.includes('删除此运行记录')&&
        runtime.textContent.includes('导入图回显样本'),'运行详情未同步导入图结果或任务终态');
      const done=await api('tasks/'+task.id,'GET',undefined,undefined,AnalysisMode.capture());
      const result=done.artifacts[0].parts[0].data;
      assert(count===1&&done.status.state==='completed'&&done.metadata.workflow.mode==='custom'&&
        done.metadata.workflow.graph.nodes.map(n=>n.id).join(',')==='inbox,echo'&&
        result.workflow_outputs.length===1&&result.workflow_outputs[0].value.proof==='导入图回显样本'&&
        !result.mail&&!result.analysis,'导入图执行了其他流程或发生交付');
      qa.checks.push('实际只执行导入的入口和输出，回显原输入且无分析或交付');
      const data=result.workflow_outputs[0].value.detail;
      verify(data.environment==='dev'&&data.headers?.score===1&&data.token_count===8&&data.score===0&&data.enabled===false,
        '实际下游读取业务对象，没有丢掉嵌套字段、零或布尔值');
      await shot('import-result');
      one('[data-workflow-surface=edit]').click();
    }finally{window.fetch=raw;}
  }
  async function roundTrip(kind,label){
    const before=entry();
    await replace(kind);
    if(kind==='import')await checkImport();
    const next=snap().source, ids=next.nodes.map(n=>n.id).join(',');
    assert(next.nodes.length===(kind==='import'?2:10)&&!snap().edits.length,'草稿混入替换后的画布 '+label);
    $('desktop-workflow-undo').click();
    assert(entry()===before&&snap().graph.nodes.length===1,'撤销未还原原画布 '+label);
    verify(draftReady(),label+'撤销恢复未应用字段和默认值');
    $('desktop-workflow-redo').click();
    verify(snap().source.mode===next.mode&&snap().graph.nodes.map(n=>n.id).join(',')===ids&&
      !snap().edits.length,label+'重做恢复新图并隔离旧草稿');
    $('desktop-workflow-undo').click();
    verify(draftReady(),label+'再次撤销后表单完整');
    if(!draftReady())seed(); // 保留失败项，继续复现另外两种替换操作。
  }
  async function checkLiteral(){
    const marker='draft-only-private-qa';
    const read=()=>JSON.stringify(AnalysisMode.read('workflow-draft.blank','professional'));
    const old=read(), raw=window.fetch;
    let requests=0;
    window.fetch=(url,options)=>{
      if(options?.body?.includes?.(marker))requests++;
      return raw(url,options);
    };
    try{
      set(original(),'{"access_token":"'+marker+'"}');
      verify(snap().blocked?.includes('凭据')&&one('[data-draft-warning]')?.checkVisibility()&&read()===old,
        '待应用凭据不写入本机，不覆盖已有草稿');
      $('desktop-workflow-save').click();
      verify(requests===0&&!read().includes(marker)&&!JSON.stringify(snap().edits).includes(marker),
        '保存不传递敏感草稿');
      set(original(),'"草稿甲"');
      verify(!snap().blocked&&draftReady()&&noStorageWarning()&&!read().includes(marker),
        '删除凭据后恢复暂存，旧值未混入历史');
    }finally{window.fetch=raw;}
  }
  async function checkQuota(){
    const realSet=Storage.prototype.setItem, read=()=>AnalysisMode.read('workflow-draft.blank','professional');
    const old=JSON.stringify(read()), warning=()=>one('[data-draft-warning]');
    let failed=0;
    Storage.prototype.setItem=function(key,value){
      if(this===localStorage&&key.includes('.professional.workflow-draft.')){
        failed++;throw new DOMException('合成配额不足','QuotaExceededError');
      }
      return realSet.call(this,key,value);
    };
    try{
      const row=original().closest('details');
      if(!row.open)one('summary',row).click();
      set(original(),'"容量不足时仍在编辑"');
      await wait(()=>failed,'没有尝试写入本机草稿');
      verify(warning()?.checkVisibility()&&warning().getAttribute('role')==='alert'&&
        warning().textContent.includes('本机草稿未保存'),'存储失败时持续显示本机草稿未保存');
      assert(JSON.stringify(read())===old,'写入失败后覆盖了原草稿');
      original().scrollIntoView({block:'center',behavior:'instant'});
      await shot('quota-denied');
      const before=snap().source;
      verify(DesktopWorkbench.useDefinition(null)===false&&snap().source===before&&warning().checkVisibility(),
        '写入失败时阻止切换到其他流程，保留画布');
      one('[data-workflow-node="'+entry()+'"]').click();
      verify(original()?.value==='"容量不足时仍在编辑"'&&getDraft()?.defaultRaw==='"容量不足时仍在编辑"',
        '本机未存成功的表单编辑仍保留在页面');
    }finally{Storage.prototype.setItem=realSet;}
    set(original(),'"恢复写入后"');
    await wait(()=>JSON.stringify(read()).includes('恢复写入后'),'重新编辑后未恢复写入');
    verify(noStorageWarning(),'存储恢复后告警与画布标题均不再误报未保存');
  }
  (async()=>{
    await wait(()=>memoryKey&&window.WorkflowChat&&$('workflow-canvas-nav'),'控制台未初始化');
    await DesktopWorkbench.setMode('focus');
    const saved=JSON.parse(sessionStorage.getItem(marker)||'null');
    if(saved){
      qa.gaps=saved.gaps;qa.checks=saved.checks;
      await wait(()=>name()&&original(),'刷新后没有恢复未应用表单');
      verify(original().value==='"恢复写入后"'&&name().value===fieldName,'刷新后恢复了最近可写的草稿');
      verify(noStorageWarning(),'刷新后不再恢复过期的存储错误');
      const row=original().closest('details');
      if(!row.open)one('summary',row).click();
      original().scrollIntoView({block:'center',behavior:'instant'});
      await shot('draft-restored');
      sessionStorage.removeItem(marker);
      assert(!qa.gaps.length,qa.gaps.join('、'));
      qa.stage='restored';
      return;
    }
    $('workflow-canvas-nav').click();
    await wait(()=>$('wfcat-new')?.checkVisibility(),'目录不可用');
    $('wfcat-new').click();$('workflow-canvas-empty').click();
    (await wait(()=>one('[data-node-type=input]:not(:disabled)',$('workflow-node-library')),'入口不可用')).click();
    seed();
    await roundTrip('copy','复制模板');
    await roundTrip('restore','恢复默认');
    await roundTrip('import','导入');
    await checkLiteral();
    await checkQuota();
    sessionStorage.setItem(marker,JSON.stringify({gaps:qa.gaps,checks:qa.checks}));
    qa.stage='reload';
  })().catch(error=>Object.assign(qa,{stage:'failed',error:error.message,stack:error.stack}));
  return '草稿保护验收中';
})()
