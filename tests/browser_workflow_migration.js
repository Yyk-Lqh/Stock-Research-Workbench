/* Import, save and replace old cards in a disposable gstack console. */
(() => {
  if(location.hostname!=='127.0.0.1')throw Error('Use the disposable workflow fixture');
  const assert=(valid,message)=>{if(!valid)throw Error(message);};
  const wait=async (test,message)=>{
    for(let i=0;i<200;i++){const found=await test();if(found)return found;await new Promise(resolve=>setTimeout(resolve,80));}
    throw Error(message);
  };
  const card=id=>document.querySelector('[data-workflow-node="'+id+'"]');
  const state=()=>DesktopWorkbench.canvasSnapshot();
  const path='workflows/definitions';
  const marker='legacy-professional-qa';
  const legacyPanel=()=>$('desktop-node-config');
  const shot=async stage=>{
    window.legacyNodesQA={stage};
    await wait(()=>window.legacyNodesContinue===stage,'未保存兼容视图 '+stage);
  };
  function change(el,value){
    assert(el,'缺少旧卡编辑控件');
    el.value=value;assert(el.value===value,'未提供正确的替换选项 '+value);
    el.dispatchEvent(new Event('input',{bubbles:true}));
  }
  const lookup=id=>state().graph.nodes.find(node=>node.id===id);
  const types=['model','trained','review','custom','unknown_step'];
  const key=i=>'prior'+i;
  const checkSides=()=>{
    const left=document.querySelector('.desktop-flow-palette').getBoundingClientRect().right;
    const right=$('desktop-workflow-inspector').getBoundingClientRect().left;
    for(const {id} of state().graph.nodes){
      const r=card(id).getBoundingClientRect();
      assert(r.left>=left&&r.right<=right,id+' 在替换后被节点库或详情遮挡');
    }
    return Math.round(right-card('final').getBoundingClientRect().right);
  };
  const expected=i=>'SYN.A · '+types[i];
  const graphV1=()=>({
    version:1,nodes:[
      {id:'entry',position:{x:40,y:435},data:{type:'input',label:'用户输入',config:{fields:[]}}},
      ...types.map((type,i)=>({id:key(i),position:{x:390,y:60+i*200},data:{
        type,label:'旧记录 '+(i+1),actualKey:'main',condition:'待人工确认 '+i,
        ...(type==='trained'?{modelVersion:'trained-fixture'}:{}),
        config:{type:'analysis',label:'不应覆盖节点名称',lookback:i,source:'entry.message',
          template:'不应自动执行',model:'obsolete-model',enabled:false,api_key:'credential-fixture'}
      }})),
      {id:'final',position:{x:780,y:410},data:{type:'output',label:'五路返回',config:{format:'json',
        fields:types.map((type,i)=>({name:'result'+i,type:'text',required:true,source:key(i)+'.value'}))}}}
    ],edges:types.flatMap((type,i)=>[{source:'entry',target:key(i)},{source:key(i),target:'final'}])
  });
  function readOld(node,type,i){
    const old=node.data;
    assert(old.type===type&&old.config.lookback===i&&old.legacy?.condition==='待人工确认 '+i&&
      old.config.template==='不应自动执行'&&old.config.type==='analysis'&&!JSON.stringify(old).includes('credential-fixture'),
      type+' 原配置丢失或敏感值未过滤');
    if(type==='trained')assert(old.modelVersion==='trained-fixture','旧训练版本丢失');
  }
  async function migrateVariables(scope){
    const get=url=>api(url,'GET',undefined,undefined,scope);
    DesktopWorkbench.useDefinition(null,{empty:true});WorkflowChat.showCanvas();
    const transfer=new DataTransfer();
    transfer.items.add(new File([JSON.stringify(graphV1())],'legacy-variable.json',{type:'application/json'}));
    const input=$('desktop-workflow-file');input.files=transfer.files;input.dispatchEvent(new Event('change',{bubbles:true}));
    await wait(()=>card('final')&&types.every((_,i)=>card(key(i))?.hasAttribute('data-draft')),'五张旧卡导入失败');
    checkSides();
    const title='五类旧卡修复验收';
    $('desktop-workflow-save').click();
    const box=await wait(()=>document.querySelector('dialog[open] form:has([name=name])'),'未提示保存新草稿');
    change(box.elements.name,title);box.requestSubmit();
    await wait(()=>state().definition?.name===title&&state().definition.draft,'未存为独立草稿');
    const target=path+'/'+state().definition.id, saved=await get(target);
    assert(saved.draft&&saved.graph.edges.length===10,'旧卡不可发布且须保留十条边');
    const oldRevision=target+'/revisions/'+saved.revision;
    const original=await get(oldRevision);
    assert(!(await get(target+'/runs')).items.length,'只读重开不应创建运行');
    DesktopWorkbench.useDefinition(saved);WorkflowChat.showCanvas();
    await wait(()=>card('final')?.checkVisibility(),'草稿未重开');
    DesktopWorkbench.fitCanvas();
    for(const [i,type] of types.entries()){
      const id=key(i);
      const originalNode=original.graph.nodes.find(node=>node.id===id);
      readOld(originalNode,type,i);readOld(lookup(id),type,i);
      card(id).click();$('workflow-node-config-tab').click();
      const form=$('workflow-node-editor'), select=form.elements.type;
      assert($('desktop-node-test').hidden&&legacyPanel().innerText.includes('手动选择节点类型')&&
        select.value===type&&form.elements.label.value===originalNode.data.label,
        type+' 存在可执行入口或由旧配置隐式改变了类型和名称');
      assert(![...select.options].some(x=>['input','validation','forecast','report','database'].includes(x.value))&&
        [...select.options].some(x=>x.value==='template')&&[...select.options].some(x=>x.value==='trained_prediction'),
        type+' 不应显示其他流程专用的替换目标');
      const details=legacyPanel().querySelector('[data-legacy-info]');
      assert(details,'缺少旧配置核对入口');details.open=true;
      assert(details.innerText.includes('待人工确认 '+i)&&!details.innerText.includes('credential-fixture'),
        type+' 脱敏或旧条件错误');
      await shot('old-'+type);
      change(select,'template');
      const confirmed=[], normal=window.confirm;
      try{
        window.confirm=value=>{confirmed.push(value);return confirmed.length===2;};
        const before=JSON.stringify(state().graph);
        form.requestSubmit();
        assert(confirmed.length===1&&before===JSON.stringify(state().graph),type+' 取消替换改动了草稿');
        form.requestSubmit();
      }finally{window.confirm=normal;}
      assert(confirmed.length===2&&confirmed[0]===confirmed[1]&&confirmed[0].includes('旧版配置')&&
        confirmed[0].includes(type)&&!confirmed[0].includes('credential-fixture'),type+' 替换前未说明配置处理方式');
      const next=lookup(id);
      checkSides();
      assert(next.data.type==='template'&&next.position.x===originalNode.position.x&&next.position.y===originalNode.position.y&&
        next.data.legacy?.config?.lookback===i&&next.data.legacy.type===type&&!next.data.actualKey&&!next.data.modelVersion&&
        next.data.config.mode==='jinja2'&&!JSON.stringify(next.data.config).includes('不应自动执行'),
        type+' 变更后旧配置越界、位置丢失或未保存原始信息');
      if(type==='trained')assert(next.data.legacy.modelVersion==='trained-fixture','旧训练版本未隔离留存');
      assert(state().graph.edges.length===10,'合法的上下游依赖被移除');
      const picker=legacyPanel().querySelector('[aria-label="选择输入变量来源"]');
      assert(picker,'替换后未打开模板表单');picker.click();
      const choice=document.querySelector('[popover]:popover-open [data-ref="entry.message"]');
      assert(choice,type+' 无法读取原有上游');choice.click();
      change(legacyPanel().querySelector('[data-config-key=template]'),'{{ arg1 }} · '+type);
      $('workflow-node-editor').requestSubmit();
      assert(lookup(id).data.config.bindings[0].source==='entry.message'&&lookup(id).data.legacy?.type===type,
        type+' 配置模板后上游或旧版信息丢失');
    }
    await shot('five-replaced');
    $('desktop-workflow-save').click();
    await wait(()=>state().definition?.revision!==saved.revision&&!state().definition?.draft,
      '五条分支修复后未保存为可运行版本');
    const repaired=await get(target);
    assert(repaired.id===saved.id&&repaired.revision!==saved.revision&&!repaired.draft,'未保留原流程版本链');
    assert(!JSON.stringify(repaired.graph).includes('obsolete-model')&&
      types.every((type,i)=>repaired.legacy_nodes?.[key(i)]?.legacy?.type===type),
      '旧记录没有与可执行版本分开保存');
    $('workflow-canvas-nav').click();
    const tile=await wait(()=>[...document.querySelectorAll('.wfcat-card')].find(el=>
      el.checkVisibility()&&el.querySelector('h3')?.textContent===title),'未回到流程目录');
    tile.click();
    await wait(()=>card('final')?.checkVisibility()&&state().definition?.revision===repaired.revision,'未从目录重开');
    for(const [i,type] of types.entries()){
      const active=lookup(key(i)).data;
      assert(active.type==='template'&&active.config.bindings[0].source==='entry.message'&&
        active.legacy?.type===type&&active.legacy.config.lookback===i,type+' 重开后旧记录或新绑定丢失');
      assert(lookup('final').data.config.fields[i].source===key(i)+'.value',type+' 下游引用被修改');
    }
    card(key(1)).click();
    const record=legacyPanel().querySelector('[data-legacy-info]');
    assert(record,'修复后没有旧记录核对入口');
    record.open=true;record.scrollIntoView({block:'nearest'});
    const margin=checkSides();
    assert(record.innerText.includes('trained-fixture')&&!record.innerText.includes('credential-fixture'),
      '修复后旧记录无法核对或暴露敏感值');
    await shot('reopened');
    document.querySelector('.workflow-run-primary').click();
    const form=await wait(()=>document.querySelector('[data-workflow-run-form][open] form'),'运行表单未打开');
    change(form.elements.message,'SYN.A');form.requestSubmit();
    await wait(()=>card('final')?.dataset.status==='completed','已修复的五类替换未全部运行成功');
    card('final').click();$('workflow-node-runtime-tab').click();
    await wait(()=>$('desktop-node-runtime').innerText.includes(expected(4)),'画布最终输出缺少未知卡的替换结果');
    const history=await wait(async()=>{
      const item=(await get(target+'/runs')).items[0];
      return item?.status?.state==='completed'&&item;
    },'未保存本次运行');
    const result=await get(target+'/runs/'+history.id);
    const values=result.task.artifacts[0].parts[0].data.workflow_outputs[0].value;
    for(const [i,type] of types.entries())assert(values['result'+i]===expected(i),type+' 真实结果未传给下游');
    const {events}=await get('tasks/'+history.id+'/events?after=0');
    assert(!JSON.stringify([result.task,events]).includes('obsolete-model'),'旧配置混入任务或事件');
    assert(!events.some(item=>['model','model_attempt','mail','tool_dispatch'].includes(item.kind))&&
      types.every((type,i)=>events.some(e=>e.step===key(i)&&e.kind==='node_result'&&e.summary.output===expected(i))),
      '应只执行新模板，逐节点结果必须与最终返回一致');
    assert(history.version===repaired.revision&&(await get(target+'/runs')).items.length===1&&
      (await get(oldRevision+'/runs')).items.length===0&&JSON.stringify(await get(oldRevision))===JSON.stringify(original),
      '回查旧稿时版本被修改或产生重复任务');
    await shot('five-results');
    return {replaced:types,revisions:[saved.revision,repaired.revision],task:history.id,outputs:values,events:events.length,margin};
  }
  window.legacyNodesQA={stage:'starting'};
  (async()=>{
    await wait(()=>memoryKey&&window.WorkflowChat&&$('workflow-canvas-nav'),'控制台加载超时');
    const scope={...AnalysisMode.capture(),mode:'professional',knowledgeScope:'local'};
    const prior=sessionStorage.getItem(marker);
    if(prior){
      const saved=(await api(path,'GET',undefined,undefined,scope)).items.find(flow=>flow.id===prior);
      assert(saved.draft,'兼容流程应为草稿');
      const unknown=saved.graph.nodes.find(node=>node.id==='unknown-old');
      const trained=saved.graph.nodes.find(node=>node.id==='trained-old');
      assert(saved.graph.nodes.map(node=>node.data.type).join(',')==='input,unknown_step,model,trained,review,custom',
        '旧卡的事件步骤标识覆盖了原始类型');
      assert(!JSON.stringify(saved).includes('credential-fixture'),'凭据进入保存版本');
      const safe=unknown.data.config;
      assert(safe.lookback===30 && safe.max_tokens===128 && safe.top[0]===false && safe.top[1]===0,
        '旧卡有效配置在导入后丢失');
      assert(unknown.position.x===310 && unknown.data.legacy.config.lookback===30 && trained.data.modelVersion==='trained-fixture','旧配置或位置未保留');
      assert(saved.graph.edges.some(edge=>edge.source==='entry' && edge.target==='unknown-old'),'旧连线未保留');
      DesktopWorkbench.useDefinition(saved);WorkflowChat.showCanvas();
      await wait(()=>card('unknown-old'),'刷新后缺少旧节点');
      card('unknown-old').click();
      const cfg=$('desktop-node-config');
      assert(cfg.textContent.includes('旧条件')&&!cfg.textContent.includes('credential-fixture'),'旧条件或脱敏不正确');
      assert(cfg.textContent.includes('手动选择节点类型'),'旧卡没有明确的迁移指引');
      assert($('desktop-node-test').hidden,'缺执行器的卡片出现调试按钮');
      const form=$('workflow-node-editor');
      assert(![...form.elements.type.options].some(option=>['template','input','review','model','trained','custom'].includes(option.value)),
        '预测的旧卡不能替换成其他旧类型、变量专用卡或第二个入口');
      DesktopWorkbench.fitCanvas();
      const zoom=()=>$('desktop-workflow-zoom').textContent;
      const fitted=zoom();
      document.querySelector('[data-viewport-action=zoom-out]').click();
      const manual=zoom();
      assert(manual!==fitted,'手动缩放未生效');
      change(form.elements.type,'validation');
      const ask=window.confirm;
      try{
        window.confirm=note=>note.includes('旧版配置')&&note.includes('unknown_step');
        form.requestSubmit();
      }finally{window.confirm=ask;}
      const replaced=state().graph.nodes.find(node=>node.id==='unknown-old');
      assert(zoom()===manual,'替换后覆盖手动缩放');
      assert(replaced.data.type==='validation'&&replaced.position.x===310,'替换未保留 ID 与位置');
      assert(replaced.data.legacy.config.lookback===30&&!replaced.data.actualKey,
        '预测卡替换后须保留旧资料且不以旧步骤 ID 指定执行器');
      await shot('prediction-replaced');
      const verified=await migrateVariables(scope);
      sessionStorage.removeItem(marker);
      window.legacyNodesQA={stage:'restored',types:saved.graph.nodes.map(node=>node.data.type),...verified};
      return;
    }
    DesktopWorkbench.setMode('focus');DesktopWorkbench.useDefinition(null,{empty:true});WorkflowChat.showCanvas();
    const original=(id,type,index)=>({id,position:{x:30+index*280,y:190},data:{type,label:id,
      actualKey:type==='input'?'prediction':'main',
      ...(type==='trained'?{modelVersion:'trained-fixture'}:type==='unknown_step'?{condition:'旧条件',
        config:{api_key:'credential-fixture',lookback:30,max_tokens:128,top:[false,0],rows:[{cookie:'credential-fixture'},
          {name:'Authorization',value:'credential-fixture'}],schema:{privateKey:'credential-fixture'}}}:{})}});
    const migrated={version:1,nodes:[original('entry','input',0),original('unknown-old','unknown_step',1),
      original('old-model','model',2),original('trained-old','trained',3),original('risk-old','review',4),
      original('custom-old','custom',5)],edges:[{source:'entry',target:'unknown-old'}]};
    const transfer=new DataTransfer();transfer.items.add(new File([JSON.stringify(migrated)],'legacy.json',{type:'application/json'}));
    const file=$('desktop-workflow-file');file.files=transfer.files;file.dispatchEvent(new Event('change',{bubbles:true}));
    await wait(()=>card('unknown-old')?.hasAttribute('data-draft'),'版本 1 导入未保留未知节点');
    const left=document.querySelector('.desktop-flow-palette').getBoundingClientRect().right;
    const right=$('desktop-workflow-inspector').getBoundingClientRect().left;
    assert(card('entry').getBoundingClientRect().left>left && card('custom-old').getBoundingClientRect().right<right,
      '空白画布导入长图后首尾节点未适配可见区域');
    await shot('imported-wide');
    $('desktop-workflow-save').click();
    const form=await wait(()=>document.querySelector('dialog[open] form:has([name=name])'),'草稿保存表单未打开');
    form.elements.name.value='旧版节点兼容验收';form.requestSubmit();
    const saved=await wait(()=>state().definition?.id,'草稿保存未完成');
    sessionStorage.setItem(marker,saved);
    window.legacyNodesQA={stage:'reload'};
  })().catch(error=>{window.legacyNodesQA={stage:'failed',message:error.message,stack:error.stack};});
})()
