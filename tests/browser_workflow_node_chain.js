/* gstack /browse，隔离空画布。节点和连线全部通过界面创建。 */
(() => {
  if(location.origin!=='http://127.0.0.1:19780')throw Error('首链只允许一次性本机夹具');
  const marker='workflow-chain-saved', title='证券研究问题核对', modelName='首链本地模型';
  const qa=window.workflowChainQA={stage:'starting',gaps:[],checks:[],confirmations:[]};
  const outputDescription='输出第一行显示模型结果。\n第二行保留零值和布尔值。';
  const assert=(ok,message)=>{if(!ok)throw Error(message);};
  const check=(ok,message)=>{if(!ok)qa.gaps.push(message);};
  const wait=async(read,message)=>{
    for(let i=0;i<250;i++){
      const value=read();if(value)return value;
      await new Promise(resolve=>setTimeout(resolve,55));
    }
    throw Error(message);
  };
  async function shot(name){
    qa.stage=name;
    await wait(()=>window.workflowChainContinue===name,'截图超时 '+name);
  }
  const one=(selector,host=document)=>host.querySelector(selector);
  const many=(selector,host=document)=>[...host.querySelectorAll(selector)];
  const panel=()=>$('desktop-node-config'), runtime=()=>$('desktop-node-runtime');
  const snap=()=>DesktopWorkbench.canvasSnapshot();
  const node=kind=>snap().graph.nodes.find(item=>item.data.type===kind);
  const card=kind=>one('[data-workflow-node="'+node(kind).id+'"]');
  const config=kind=>node(kind).data.config;
  const selected=kind=>$('desktop-workflow-inspector').dataset.node===node(kind).id;
  const flow=()=>many('.wfcat-card').find(row=>one('h3',row)?.textContent===title && row.checkVisibility());
  const control=(label,host=panel())=>many('label',host).find(row=>[...row.childNodes].some(part=>
    part.nodeType===Node.TEXT_NODE && part.textContent.trim()===label))?.querySelector('input,select,textarea');
  const key=name=>one('[data-config-key="'+name+'"]',panel());
  const button=(host,label)=>many('button',host).find(b=>b.textContent.trim()===label&&!b.disabled&&!b.hidden);
  function show(item){
    assert(item,'缺少控件');
    for(let group=item.closest('details');group;group=group.parentElement.closest('details')){
      if(!group.open && !group.querySelector('summary').contains(item))group.querySelector('summary').click();
    }
    item.scrollIntoView({block:'center',inline:'nearest',behavior:'instant'});
  }
  function click(item,label){
    assert(item&&!item.disabled,'控件不可用 '+label);
    show(item);
    assert(item.checkVisibility(),'控件未显示 '+label);
    item.click();
  }
  const press=(host,label)=>click(button(host,label),label);
  function set(item,value){
    assert(item&&!item.disabled,'缺失或禁用的字段 '+value);
    show(item);
    assert(item.checkVisibility(),'字段未显示 '+value);
    item.value=value;
    assert(item.value===value,'字段未接受输入 '+value);
    item.dispatchEvent(new Event('input',{bubbles:true}));
    if(item.tagName==='SELECT')item.dispatchEvent(new Event('change',{bubbles:true}));
  }
  function inspectDescription(readOnly){
    const field=$('desktop-node-description'), surface=readOnly?'回放':'编辑';
    assert(field.checkVisibility()&&field.readOnly===readOnly&&field.value===outputDescription,surface+'输出说明未保留');
    const fits=field.scrollHeight<=field.clientHeight+1 && field.scrollWidth<=field.clientWidth+1;
    check(fits,surface+'第二行说明被截断 '+field.clientHeight+'/'+field.scrollHeight);
    if(fits)qa.checks.push(surface+'完整显示两行节点说明 '+field.clientHeight+'/'+field.scrollHeight);
  }
  function apply(){
    click(one('.workflow-node-save [type=submit]',panel()),'保存节点');
    const feedback=one('.workflow-node-feedback',panel())?.textContent;
    assert(!feedback,'节点未保存 '+feedback);
  }
  function add(kind,source){
    if(source){
      const port=one('.out[data-port=value]',card(source));
      assert(port,'上游没有输出端口 '+source);
      const box=port.getBoundingClientRect(), hit=document.elementFromPoint(box.x+box.width/2,box.y+box.height/2);
      check(box.width>0&&box.height>0&&port.contains(hit),'端口中心无法命中 '+source);
      port.click();
    }
    click(one('[data-node-type="'+kind+'"]',$('workflow-node-library')),'添加 '+kind);
    assert(node(kind)&&selected(kind),'新节点未被选中 '+kind);
  }
  function field(name,label,kind){
    press(panel(),'添加字段');
    const row=many('[data-config-key=fields]',panel()).at(-1).closest('details');
    set(control('变量名',row),name);
    set(control('显示标签',row),label);
    set(control('值类型',row),kind);
    assert(control('必填',row).checked,'字段未标为必填 '+name);
  }
  function message(index){return many('[data-config-key=messages]',panel())[index];}
  async function protectBinding(){
    await edit('llm');
    const row=many('[data-config-key=fields]',panel()).find(item=>item.value==='reviewed').closest('details');
    show(one('[data-config-key=fields]',row));
    const warnings=confirmAction(()=>press(row,'删除'),true);
    check(warnings.length===1&&warnings[0].includes('reviewed')&&warnings[0].includes(node('output').data.label),
      '删除模型命名字段未提示下游');
    click(one('.workflow-node-save [type=submit]',panel()),'尝试应用有依赖的删改');
    const feedback=one('.workflow-node-feedback',panel());
    assert(feedback.textContent.includes(node('llm').id+'.reviewed')&&
      config('llm').fields.some(f=>f.name==='reviewed')&&config('output').fields.at(-1).source===node('llm').id+'.reviewed',
      '删除被引用的模型字段破坏了连线或下游绑定');
    show(feedback);
    await shot('protected-output');
    field(...fields.at(-1));
    apply();
    qa.checks.push('被输出使用的模型字段不能直接移除');
  }
  function prompt(question){
    const text=message(1);
    const select=one('[aria-label="插入上游变量"]',text.closest('.workflow-llm-message-field'));
    const insert=name=>{
      text.setSelectionRange(text.value.length,text.value.length);
      set(select,node('input').id+'.'+name);
      assert(text.value.endsWith('{{'+node('input').id+'.'+name+'}}'),'未插入上游变量 '+name);
    };
    set(text,'证券代码 ');insert('symbol');
    set(text,text.value+'\n研究问题 ');insert(question);
  }
  const fields=[['finding','研究摘要','text'],['score','样本分值','number'],['reviewed','已核对','boolean']];
  function inspectGraph(question,model){
    const {graph}=snap(), input=node('input').id, llm=node('llm').id;
    assert(graph.version===2&&graph.nodes.length===3&&graph.edges.length===2&&
      graph.edges.some(link=>link.source===input&&link.target===llm)&&graph.edges.some(link=>
      link.source===llm&&link.target===node('output').id),'三节点图不完整');
    assert(config('input').fields.map(item=>item.name).join(',')==='symbol,'+question,'入口变量丢失');
    const cfg=config('llm');
    assert(cfg.model===model&&cfg.format==='json'&&cfg.messages.length===2&&cfg.messages[0].role==='system'&&
      cfg.messages[1].content==='证券代码 {{'+input+'.symbol}}\n研究问题 {{'+input+'.'+question+'}}','模型绑定或消息有误');
    for(const [name,,kind] of fields){
      assert(cfg.fields.some(item=>item.name===name&&item.type===kind&&item.required)&&
        cfg.schema.required.includes(name),'模型字段未保留 '+name);
      assert(config('output').fields.some(item=>item.name===(name==='finding'?'summary':name)&&
        item.source===llm+'.'+name&&item.type===kind),'输出绑定有误 '+name);
    }
  }
  const issues=()=>one('dialog.workflow-issues[open]');
  async function validate(){
    press($('desktop-focus'),'校验流程');
    return wait(issues,'没有显示校验结果');
  }
  async function healthy(){
    const dialog=await validate();
    assert(dialog.textContent.includes('校验通过')&&!one('[data-severity=error]',dialog),'有效图未通过校验 '+dialog.innerText);
    press(dialog,'关闭');
  }
  async function edit(kind){
    const tab=one('[data-workflow-surface=edit]');
    if(tab.getAttribute('aria-pressed')!=='true')tab.click();
    card(kind).click();
    one('[data-node-view=config]').click();
    await wait(()=>selected(kind)&&panel().checkVisibility(),'未打开配置 '+kind);
  }
  async function create(){
    click(await wait(()=>$('wfcat-new')?.checkVisibility()&&$('wfcat-new'),'目录不可用'),'新建流程');
    click($('workflow-canvas-empty'),'新建空白画布');
    await wait(()=>one('[data-node-type=input]:not(:disabled)',$('workflow-node-library')),'节点库不可用');
    assert(snap().graph.nodes.length===0,'起点必须为空画布');
    add('input');
    field('symbol','证券代码','short');field('question','研究问题','long');
    const preview=one('[data-input-preview]',panel());
    if(preview){
      if(!preview.open)click(one('summary',preview),'运行表单预览');
      await wait(()=>one('[data-preview-field="question"]',preview),'运行预览没有显示研究问题');
      for(const [name,label,tag] of [['symbol','证券代码','INPUT'],['question','研究问题','TEXTAREA']]){
        const row=one('[data-preview-field="'+name+'"]',preview);
        check(row?.checkVisibility()&&row.disabled&&row.tagName===tag&&preview.textContent.includes(label),
          '预览未按字段类型展示只读控件和标签 '+name);
      }
      show(preview);
    }else check(false,'入口没有运行表单预览');
    await shot('input-fields');
    apply();
    add('llm','input');
    const model=await wait(()=>[...key('model').options].find(o=>o.textContent.includes(modelName))?.value,'回环模型不可用');
    set(key('model'),model);
    set(one('[aria-label="消息角色"]',panel()),'system');
    set(message(0),'只根据合成样本核对问题。');
    press(panel(),'添加消息');
    prompt('question');
    await shot('messages');
    click(control('校验 JSON 字段'),'校验 JSON 字段');
    for(const args of fields)field(...args);
    press(panel(),'从字段生成 Schema');
    assert(JSON.parse(key('schema').value).properties.score.type==='number','Schema 与字段不一致');
    await shot('model-schema');
    apply();
    add('output','llm');
    for(const [name] of fields){
      click(one('[aria-label="添加输出变量"]',panel()),'添加输出变量');
      set(many('[aria-label="输出变量名"]',panel()).at(-1),name==='finding'?'summary':name);
      click(many('button[aria-label="选择输出变量来源"]',panel()).at(-1),'选择输出变量来源');
      click(one('.workflow-knowledge-popup:popover-open [data-ref="'+node('llm').id+'.'+name+'"]'),'绑定 '+name);
    }
    set($('desktop-node-description'),outputDescription);
    apply();
    await protectBinding();
    inspectGraph('question',model);
    await healthy();
    if(!$('workflow-node-library').hidden)$('workflow-library-toggle').click();
    one('[data-viewport-action=fit]',$('desktop-focus')).click();
    await edit('output');
    fields.forEach(([name],index)=>{
      const source=one('[data-field-path="fields.'+index+'.source"]',panel());
      assert(source?.textContent.includes(name)&&source.checkVisibility(),'输出字段未标识来源 '+name);
    });
    show(one('[data-field-path="fields.1.source"]',panel()));
    inspectDescription(false);
    await shot('output-bindings');
    $('desktop-workflow-save').click();
    const form=await wait(()=>one('dialog.workflow-chat-dialog[open] form'),'保存弹窗未打开');
    set(form.elements.name,title);
    press(form,'保存流程版本');
    await wait(()=>flow()&&button(flow(),'在对话中使用'),'保存后未找到可运行版本');
    const {id,revision}=snap().definition;
    assert(id&&revision,'保存缺少版本');
    qa.checks.push('空画布创建入口、模型和输出，校验后保存');
    sessionStorage.setItem(marker,JSON.stringify({id,revision,model,gaps:qa.gaps,checks:qa.checks,confirmations:qa.confirmations}));
    qa.stage='reload';
  }

  function path(){return 'workflows/definitions/'+snap().definition.id+'/runs';}
  const get=endpoint=>api(endpoint,'GET',undefined,undefined,AnalysisMode.capture());
  async function inspectRuntime(kind,needles,stage){
    card(kind).click();
    await wait(()=>runtime().dataset.node===node(kind).id&&runtime().textContent.includes('执行摘要'),'运行详情未打开 '+kind);
    const text=runtime().textContent;
    for(const part of needles)check(text.includes(part),kind+' 详情缺少 '+part);
    check(!text.includes('fixture-node-placeholder'),'密钥泄漏到运行面板');
    if(kind==='output')inspectDescription(true);
    if(stage)await shot(stage);
  }
  async function run(symbol,question,fieldName,index){
    const {revision}=snap().definition;
    const [entry,llm,out]=['input','llm','output'].map(kind=>node(kind).id);
    const finding=symbol+' · '+question, invalid=index===1;
    press($('desktop-focus'),'运行流程');
    const form=await wait(()=>one('[data-workflow-run-form][open] form'),'未打开运行表单');
    set(form.elements.symbol,symbol);
    set(form.elements[fieldName],question);
    set(form.elements.message,'本地合成样本');
    if(index===0)await shot('run-input');
    const raw=window.fetch, endpoint='/api/'+path(), sent=[];
    window.fetch=(url,options)=>{
      if(url===endpoint&&options.method==='POST')sent.push(JSON.parse(options.body));
      return raw(url,options);
    };
    try{
      press(form,'开始运行');
      await wait(()=>one('[data-workflow-surface=run][aria-pressed=true]'),'提交后未打开运行记录');
    }finally{window.fetch=raw;}
    assert(sent.length===1&&sent[0].revision===revision&&sent[0].conversation===false&&
      Object.keys(sent[0].parameters).length===2&&sent[0].parameters.symbol===symbol&&
      sent[0].parameters[fieldName]===question,'发出的运行参数与表单不符或提交次数不正确');
    await wait(()=>card('output')?.dataset.status==='completed'||card('llm')?.dataset.status==='failed','三节点未结束');
    await wait(()=>button(runtime(),'删除此运行记录'),'画布未同步任务终态');
    const records=(await get(path())).items;
    assert(records.length===index+1&&records[0].version===revision,'重复提交或运行版本不符');
    const id=records[0].id, receipt=await get(path()+'/'+id), {task}=receipt;
    const events=(await get('tasks/'+id+'/events?after=0')).events;
    const result=step=>events.find(e=>e.kind==='node_result'&&e.step===step);
    const inputs=step=>events.find(e=>e.kind==='step'&&e.step===step&&e.input_summary!=null);
    assert(receipt.version===revision&&task.metadata.workflow.flow.revision===revision&&
      receipt.input.parameters.symbol===symbol&&receipt.input.parameters[fieldName]===question,'回执输入或快照版本不符');
    assert(result(entry).summary.symbol===symbol&&result(entry).summary[fieldName]===question&&
      inputs(llm).input_summary.variables.includes(entry+'.symbol')&&inputs(llm).input_summary.variables.includes(entry+'.'+fieldName),
      '入口实际输出未进入模型');
    const calls=events.filter(e=>e.kind==='model'&&e.step===llm);
    assert(calls.length===1&&calls[0].model==='fixture-node-chain'&&calls[0].model_source==='node'&&
      calls[0].response_mode==='native_schema'&&calls[0].parameters.temperature===0.2&&calls[0].parameters.max_tokens===384,
      '模型调用次数、参数或 Schema 模式不符');
    assert(!JSON.stringify(events).includes('fixture-node-placeholder'),'事件泄漏凭据');
    if(invalid){
      assert(task.status.state==='failed'&&result(llm).code==='WORKFLOW_MODEL_SCHEMA'&&!result(out)&&
        !task.artifacts?.[0]?.parts?.[0]?.data?.workflow_outputs?.length,'模型错误类型被接收');
      await inspectRuntime('llm',['$.score','WORKFLOW_MODEL_SCHEMA'],'type-error');
      qa.checks.push('错误类型被拦截，没有输出或下游执行');
      return;
    }
    assert(task.status.state==='completed'&&card('output').dataset.status==='completed','整图失败 '+task.metadata.error?.code);
    const answer=result(llm).summary, received=inputs(out).input_summary;
    const valid=value=>value.summary===finding&&value.score===0&&value.reviewed===false;
    const outputs=task.artifacts[0].parts[0].data.workflow_outputs;
    assert(answer.finding===finding&&answer.score===0&&answer.reviewed===false&&received[llm+'.finding']===finding&&
      received[llm+'.score']===0&&received[llm+'.reviewed']===false,'输出节点未收到真实的 0、false 或摘要');
    assert(valid(result(out).summary.value)&&outputs.length===1&&outputs[0].node===out&&valid(outputs[0].value),
      '下游结果、事件和最终输出不一致');
    await inspectRuntime('input',['输入',symbol,question,'输出'],index===0?'input-runtime':null);
    await inspectRuntime('llm',[entry+'.'+fieldName,'输出',finding,modelName,'模型调用记录'],index===0?'llm-runtime':null);
    await inspectRuntime('output',['输入','输出','summary',finding,'false'],index===0?'output-runtime':'repaired-runtime');
    qa.checks.push((index===0?'首次':'修复后')+'请求、输入、模型事件与命名输出一致');
    return {id,revision,finding,events};
  }
  async function replay(saved,expected){
    await edit('output');
    click(one('[data-workflow-surface=run]'),'运行记录');
    const list=await wait(()=>many('dialog[open] .workflow-run-list button').length===expected&&
      many('dialog[open] .workflow-run-list button'),'记录数量错误');
    const row=list.find(b=>b.textContent.includes(saved.revision.slice(0,8))&&b.textContent.includes('completed'));
    if(expected===1)await shot('history');
    click(row,'查看已保存的运行记录');
    await wait(()=>one('[data-workflow-surface=run][aria-pressed=true]')&&card('output')?.dataset.status==='completed','回放未进入完成状态');
    await inspectRuntime('output',[saved.finding,saved.revision],expected===3?'frozen-run':null);
    const old=await get(path()+'/'+saved.id);
    assert(old.version===saved.revision&&old.task.artifacts[0].parts[0].data.workflow_outputs[0].value.summary===saved.finding&&
      JSON.stringify((await get('tasks/'+saved.id+'/events?after=0')).events)===JSON.stringify(saved.events),'回放改写了旧记录');
  }
  function confirmAction(action,decision){
    const prior=window.confirm, prompts=[];
    window.confirm=message=>{
      prompts.push(String(message));
      qa.confirmations.push({message:String(message),accepted:decision});
      return decision;
    };
    try{action();}finally{window.confirm=prior;}
    return prompts;
  }
  async function repair(saved){
    applyTheme('dark',false);
    await edit('input');
    const row=many('[data-config-key=fields]',panel()).find(el=>el.value==='question').closest('details');
    const ref=node('input').id+'.question';
    show(one('[data-config-key=fields]',row));
    const usage=one('[data-field-usage]',row);
    check(usage?.textContent.includes(node('llm').data.label)&&usage.textContent.includes('messages.1'),
      '删除前没有显示使用此字段的模型和消息位置');
    await shot('reference-impact');
    const remove=()=>press(row,'删除');
    const cancelled=confirmAction(remove,false);
    check(cancelled.length===1&&cancelled[0].includes('question')&&cancelled[0].includes(node('llm').data.label)&&
      cancelled[0].includes('messages.1')&&cancelled[0].includes('当前表单')&&row.isConnected,
      '取消删除未保留字段或未显示引用方');
    if(row.isConnected){
      const deletion=confirmAction(remove,true);
      check(deletion.length===1&&deletion[0]===cancelled[0]&&!row.isConnected,'确认删除没有只应用到表单');
    }
    assert(config('input').fields.some(f=>f.name==='question'),'表单删除直接改写了图');
    field('inquiry','研究问题','long');
    const prompts=confirmAction(apply,true);
    check(prompts.length===1&&prompts[0].includes(ref)&&prompts[0].includes(node('llm').data.label)&&
      prompts[0].includes('撤销'),'应用修改未提示受影响引用或撤销方式');
    const dialog=await validate();
    const broken=many('.desktop-flow-issue',dialog).find(item=>item.textContent.includes(ref));
    assert(broken,'流程没有诊断失效引用 '+ref);
    await shot('broken-reference');
    click(broken,'定位失效引用');
    await wait(()=>selected('llm')&&message(1),'诊断没有定位到模型');
    check(document.activeElement===message(1)&&message(1).getAttribute('aria-invalid')==='true'&&
      !message(0).hasAttribute('aria-invalid'),'引用未精确定位到第二条消息');
    check(message(1).dataset.fieldPath==='messages.1','第二条消息未标记 messages.1 路径');
    await shot('located-message');
    prompt('inquiry');apply();
    inspectGraph('inquiry',saved.model);
    await healthy();
    $('desktop-workflow-save').click();
    await wait(()=>flow()&&snap().definition.revision!==saved.revision&&button(flow(),'在对话中使用'),'修正未生成可用新版本');
    flow().click();
    await wait(()=>card('output')?.checkVisibility(),'新版本未重开');
    assert(snap().definition.id===saved.id&&snap().definition.revision!==saved.revision,'修复未保留原流程身份');
    inspectGraph('inquiry',saved.model);
    qa.checks.push('失效引用修复后作为原流程新版本重开');
  }
  async function verify(saved){
    qa.gaps=saved.gaps;qa.checks=saved.checks;qa.confirmations=saved.confirmations;
    click(await wait(flow,'刷新后目录缺失工作流'),'打开工作流');
    await wait(()=>node('llm')&&card('llm')?.checkVisibility(),'重开后缺少模型卡片');
    inspectGraph('question',saved.model);
    assert(snap().definition.id===saved.id&&snap().definition.revision===saved.revision,'刷新更改了版本');
    qa.checks.push('全页刷新重开，逐项核对字段、消息、模型、连线和版本');
    const first=await run('SYN001.SZ','核对合成样本的收入来源','question',0);
    await replay(first,1);
    await edit('llm');
    const model=profiles.find(p=>p.id===saved.model);
    await api('models/'+model.id,'PUT',{...model,enabled:false});await refreshConsole();
    const blocked=await validate();
    assert(blocked.textContent.includes('停用')&&one('[data-severity=error]',blocked),'停用模型仍可通过校验');
    await shot('disabled-model');
    qa.checks.push('停用模型不能通过校验');
    press(blocked,'关闭');
    await api('models/'+model.id,'PUT',{...model,enabled:true});await refreshConsole();
    await healthy();
    await run('SYN002.SZ','校验错误类型','question',1);
    await repair(saved);
    await run('SYN003.SZ','复核修正后的样本','inquiry',2);
    await replay(first,3);
    assert((await get(path())).items.length===3,'查看旧记录产生重复运行');
    qa.checks.push('回看旧记录没有改写冻结版本、结果、事件或新增运行');
    assert(!qa.gaps.length,qa.gaps.join('、'));
    sessionStorage.removeItem(marker);
    Object.assign(qa,{stage:'passed',successfulRuns:2,rejectedResponses:1,immutableHistory:true,types:['text','number','boolean']});
  }
  (async()=>{
    await wait(()=>memoryKey&&window.WorkflowChat&&$('workflow-canvas-nav'),'控制台未初始化');
    applyTheme('light',false);
    await DesktopWorkbench.setMode('focus');
    $('workflow-canvas-nav').click();
    const saved=JSON.parse(sessionStorage.getItem(marker)||'null');
    if(saved)await verify(saved);
    else await create();
  })().catch(error=>{
    Object.assign(qa,{phase:qa.stage,stage:'failed',error:error.message,stack:error.stack});
  });
  return '空画布首链验收中';
})()
