/* gstack /browse · 只在一次性夹具内启用现训的合成 Ridge，不调用分析模型。 */
(() => {
  if(location.origin!=='http://127.0.0.1:20435')throw Error('仅供一次性训练验收夹具');
  const marker='workflow-node-trained-reload', prior=JSON.parse(sessionStorage.getItem(marker)||'null');
  const qa=window.workflowNodeTrainedQA={stage:'starting',checks:prior?.checks||[],runs:prior?.runs||[]};
  const one=(selector,host=document)=>host.querySelector(selector);
  const all=(selector,host=document)=>[...host.querySelectorAll(selector)];
  const panel=()=>$('desktop-node-config'),runtime=()=>$('desktop-node-runtime');
  const snap=()=>DesktopWorkbench.canvasSnapshot();
  const config=(id,graph=snap().graph)=>graph.nodes.find(node=>node.id===id).data.config;
  const card=id=>one('[data-workflow-node="'+id+'"]');
  const button=(host,label)=>all('button',host).find(el=>!el.disabled&&el.textContent.trim()===label);
  const control=(label,host=panel())=>one('[aria-label="'+label+'"]',host);
  const byKey=key=>one('[data-config-key="'+key+'"]',panel());
  const catalog=name=>all('.wfcat-card').find(el=>one('h3',el)?.textContent===name&&el.checkVisibility());
  const path=flow=>'workflows/definitions/'+flow.id+'/runs';
  const request=(endpoint,method='GET',body)=>api(endpoint,method,body,undefined,{...AnalysisMode.capture(),mode:'professional'});
  const get=endpoint=>request(endpoint);
  const records=async flow=>(await get(path(flow))).items;
  const events=async id=>(await get('tasks/'+id+'/events?after=0')).events;
  const sleep=ms=>new Promise(resolve=>setTimeout(resolve,ms));
  const assert=(ok,why)=>{if(!ok)throw Error(why);};
  const check=(ok,why)=>{assert(ok,why);qa.checks.push(why);};
  const ordered=(_,value)=>value&&typeof value==='object'&&!Array.isArray(value)?
    Object.fromEntries(Object.keys(value).sort().map(key=>[key,value[key]])):value;
  const eq=(left,right)=>JSON.stringify(left,ordered)===JSON.stringify(right,ordered);
  async function wait(read,why){
    for(let n=0;n<300;n++){
      const result=await read();if(result)return result;
      await sleep(70);
    }
    throw Error(why);
  }
  async function shot(name){
    qa.stage=name;
    await wait(()=>window.workflowNodeTrainedContinue===name,'截图未完成 '+name);
  }
  function reveal(el){
    assert(el,'找不到控件');
    for(let group=el.parentElement.closest('details');group;group=group.parentElement.closest('details')){
      if(!group.open)one('summary',group).click();
    }
    el.scrollIntoView({block:'center',behavior:'instant'});
    assert(el.checkVisibility()&&!el.disabled,'无法操作 '+(el.ariaLabel||el.textContent));return el;
  }
  function click(host,label){
    const el=button(host,label);assert(el,'缺少按钮 '+label);reveal(el).click();
  }
  function set(el,value){
    reveal(el);el.value=value;assert(el.value===value,'无法设置 '+value);
    el.dispatchEvent(new Event('input',{bubbles:true}));
    if(el.tagName==='SELECT')el.dispatchEvent(new Event('change',{bubbles:true}));
  }
  const node=(id,type,label,x,config)=>({id,position:{x,y:140},data:{type,label,config}});
  const edge=(source,target)=>({source,target,output:'value'});
  const chain=(...nodes)=>({version:2,nodes,edges:nodes.slice(1).map((node,i)=>edge(nodes[i].id,node.id))});
  async function directory(){
    $('workflow-canvas-nav').click();await wait(()=>$('wfcat-new')?.checkVisibility(),'流程目录未打开');
  }
  async function create(graph){
    await directory();$('wfcat-new').click();
    await wait(()=>$('desktop-workflow-save')?.checkVisibility(),'新画布未打开');
    const file=$('desktop-workflow-file'),transfer=new DataTransfer();
    transfer.items.add(new File([JSON.stringify(graph)],'trained-sample.json',{type:'application/json'}));
    file.files=transfer.files;file.dispatchEvent(new Event('change',{bubbles:true}));
    await wait(()=>card('out')&&card(graph.nodes[1].id)&&snap().graph.nodes.length===graph.nodes.length,'合成流程未导入');
    if($('workflow-node-library')?.checkVisibility())$('workflow-library-toggle').click();
    DesktopWorkbench.fitCanvas();
  }
  async function select(id){
    const edit=one('[data-workflow-surface=edit]');if(edit.getAttribute('aria-pressed')!=='true')edit.click();
    card(id).click();$('workflow-node-config-tab').click();
    await wait(()=>$('desktop-workflow-inspector').dataset.node===id&&panel().checkVisibility(),'未选中 '+id);
  }
  async function save(){
    inspectConfig('保存节点后');
    click($('desktop-focus'),'校验流程');
    const dialog=await wait(()=>one('dialog.workflow-issues[open]'),'校验面板未打开');
    assert(!one('.desktop-flow-issue[data-severity=error]',dialog)&&dialog.textContent.includes('校验通过'),'校验未通过 '+dialog.textContent);
    click(dialog,'关闭');$('desktop-workflow-save').click();
    const form=await wait(()=>one('dialog.workflow-chat-dialog[open] form'),'保存弹窗没有打开');
    set(form.elements.name,name);click(form,'保存流程版本');
    await wait(()=>catalog(name)&&button(catalog(name),'在对话中使用')&&snap().definition?.revision,'未生成可运行版本');
    const {id:definition,revision}=snap().definition;
    return {id:definition,revision,name};
  }
  async function open(flow){
    if(!catalog(flow.name))await directory();
    (await wait(()=>catalog(flow.name),'目录找不到 '+flow.name)).click();
    await wait(()=>card('start')?.checkVisibility()&&snap().definition?.revision===flow.revision,'未打开保存版本');
    if($('workflow-node-library')?.checkVisibility())$('workflow-library-toggle').click();
    DesktopWorkbench.fitCanvas();
    inspectConfig(prior?'刷新后':'目录重开后');
  }
  const name='合成训练评分验收';
  const outputs=[
    {name:'ranking',type:'number',source:'registry.score',required:true},
    {name:'forecast',type:'object',source:'registry.prediction',required:true},
    {name:'basis',type:'object',source:'registry.source',required:true}
  ];
  let profile,bars,expected;
  const models=()=>ModelDirectory.predictionItems();
  async function fixture(){
    await wait(()=>models().length&&one('.model-trained-list .model-card'),'目录没有训练版本');
    [profile]=models();
    const {items}=await get('model-directory/predictions/snapshots');
    [bars]=items;
    assert(models().length===1&&profile.synthetic===true&&profile.channel==='demo'&&profile.status==='published'&&
      profile.algorithm==='ridge'&&profile.horizon===5&&profile.universe.includes('SYN001')&&profile.benchmark==='SYN000'&&
      items.length===1&&bars.synthetic===true&&bars.row_count===1200&&bars.end>profile.train_label_end,
      '只允许单次夹具本轮现训的合成 Ridge 及 200 天、6 标的快照');
    const day=new Date(bars.end+'T00:00:00Z');
    day.setUTCDate(day.getUTCDate()+1);
    expected={version:profile.version,snapshot:bars.snapshot_id,subject:'SYN001',cutoff:day.toISOString().slice(0,10),horizon:profile.horizon};
    if(prior){
      check(eq(expected,prior.expected)&&profile.available,'刷新后原训练版本和快照仍归本轮测试身份所有');
      return;
    }
    check(!profile.enabled&&!profile.available,'夹具版本已发布但默认未启用');
    set($('model-source'),'trained');
    const trained=one('.model-trained-list .model-card');
    assert(trained.textContent.includes(profile.version),'目录卡片与合成版本不一致');
    reveal(one('details summary',trained));
    check(profile.features.length===5&&profile.features.every(key=>trained.innerText.includes(key))&&trained.innerText.includes('合成'),
      '目录展示演示渠道、合成训练版本及五项契约特征');
    await shot('registry');
    click(trained,'启用预测');
    await wait(()=>models().some(item=>item.version===profile.version&&item.enabled&&item.available),'训练版本未启用');
    qa.fixture={version:expected.version,snapshot:expected.snapshot,subject:expected.subject,cutoff:bars.end,
      horizon:expected.horizon,algorithm:profile.algorithm,synthetic:profile.synthetic,features:profile.features};
  }
  function inspectConfig(stage){
    check(eq(config('registry'),expected)&&eq(config('out').fields,outputs)&&config('out').format==='json',
      stage+'保留版本、快照、标的、截止日、周期及三个具名下游字段');
  }
  async function settings(){
    await select('registry');
    await wait(()=>all('option',byKey('snapshot')).some(item=>item.value===expected.snapshot&&item.textContent.includes(bars.end)),
      '快照没有加载日期范围');
    assert(all('option',byKey('version')).some(item=>item.value===profile.version&&!item.disabled),'未找到可用的本轮训练版本');
  }
  function checkSelected(stage,cutoff=expected.cutoff){
    check(['version','snapshot','subject'].every(key=>byKey(key).value===expected[key])&&byKey('cutoff').value===cutoff,
      stage+'版本联动的标的与快照日期保留');
    const contract=one('.workflow-trained-contract',panel()).innerText,source=one('.workflow-trained-snapshot',panel()).innerText;
    check(byKey('horizon').readOnly&&Number(byKey('horizon').value)===profile.horizon&&
      [...profile.features,profile.benchmark,profile.train_label_end,'合成'].every(key=>contract.includes(key))&&
      [bars.start,bars.end,String(bars.row_count),'合成'].every(key=>source.includes(key)),
      stage+'周期只读，与训练特征、标签截止、基准及授权快照行数一致');
  }
  function reject(key,message){
    const field=byKey(key),before=config('registry');
    click(panel(),'保存节点');
    check(document.activeElement===field&&field.getAttribute('aria-invalid')==='true'&&
      field.closest('label').textContent.includes(message)&&eq(config('registry'),before),
      key+' 无效时阻止应用并聚焦具体字段，提示包含“'+message+'”');
  }
  async function configure(){
    await create(chain(node('start','input','评分入口',40,{fields:[]}),
      node('registry','trained_prediction','训练版本评分',365,{...expected,horizon:6}),
      node('out','output','评分与来源',700,{format:'json',fields:[]})));
    await settings();
    check(byKey('horizon').value==='6'&&panel().innerText.includes('重新选择训练版本'),
      '历史绑定的错误周期保持可见，需重新选择版本才能修正');
    set(byKey('subject'),profile.universe[1]);reject('horizon','周期与训练契约不符');
    await shot('wrong-horizon');
    set(byKey('version'),'');reject('version','训练版本');
    set(byKey('version'),profile.version);
    check(!byKey('horizon').hasAttribute('aria-invalid')&&!one('.workflow-field-error',byKey('horizon').closest('label')),
      '重选训练版本同步清除只读周期错误');
    check(eq(all('option',byKey('subject')).map(item=>item.value).filter(Boolean),profile.universe),
      '训练版本限定可选标的范围，基准不混入评分标的');
    reject('subject','标的');
    set(byKey('subject'),profile.universe[1]);set(byKey('version'),'');
    check(!byKey('subject').value&&!all('option',byKey('subject')).some(item=>item.value),
      '清除版本同步清除标的与旧适用范围');
    set(byKey('version'),profile.version);set(byKey('subject'),expected.subject);
    set(byKey('snapshot'),'');reject('snapshot','授权快照');
    check(!byKey('cutoff').value,'清除快照同步清除原截止日');
    set(byKey('snapshot'),expected.snapshot);
    checkSelected('选择快照后',bars.end);
    set(byKey('cutoff'),'');reject('cutoff','数据截止日');
    set(byKey('cutoff'),profile.train_label_end);reject('cutoff','训练标签结束日');
    await shot('cutoff-denied');
    set(byKey('cutoff'),'2099-12-31');reject('cutoff','当前日期');
    set(byKey('snapshot'),'');set(byKey('snapshot'),expected.snapshot);
    check(byKey('cutoff').value===bars.end&&!byKey('cutoff').hasAttribute('aria-invalid')&&
      !one('.workflow-field-error',byKey('cutoff').closest('label')),'重选快照同步填入新截止日并解除旧错误');
    set(byKey('cutoff'),expected.cutoff);
    check(panel().innerText.includes('快照早于截止日'),'晚于快照时提醒核对实际特征数据日');
    click(panel(),'刷新快照');
    await wait(()=>!byKey('snapshot').disabled,'重新读取快照未完成');
    check(byKey('cutoff').value===expected.cutoff&&byKey('snapshot').value===expected.snapshot,
      '手动刷新不会重置已选择的快照和手动截止日');
    await select('out');await settings();
    checkSelected('暂存后切回');
    click(panel(),'保存节点');
    check(eq(config('registry'),expected),'保存配置只写入训练契约所需字段');
    await select('out');
    for(const field of outputs){
      reveal(control('添加输出变量')).click();
      const row=all('.workflow-review-row',panel()).filter(item=>control('输出变量名',item)).at(-1);
      set(control('输出变量名',row),field.name);
      const method=control('输出来源方式',row);
      if(method.value!=='variable')set(method,'variable');
      reveal(control('选择输出变量来源',row)).click();
      reveal(one('.workflow-knowledge-popup:popover-open [data-ref="'+field.source+'"]')).click();
      const required=control('输出字段必填',row);
      if(!required.checked)reveal(required).click();
      check(control('输出字段类型',row).value===field.type,field.source+' 自动传递输出类型 '+field.type);
    }
    await shot('downstream');click(panel(),'保存节点');
    const flow=await save();await open(flow);await settings();
    checkSelected('保存重开后');
    reveal(one('.workflow-trained-contract',panel()));
    await shot('configured');
    return flow;
  }
  function forecastOutput(output,event,label){
    const {ranking,forecast,basis}=output;
    check(Number.isFinite(ranking)&&forecast.value===ranking&&forecast.subject===expected.subject&&
      forecast.model_version===expected.version&&forecast.synthetic===true&&forecast.value_unit==='模型排序分数'&&
      eq(forecast.horizon,{value:expected.horizon,unit:'trading_days'}),label+' 排序分数与预测对象、标的及交易日周期一致');
    check(basis.model_version===expected.version&&basis.snapshot===expected.snapshot&&basis.data_date===bars.end&&
      basis.cutoff.startsWith(expected.cutoff)&&basis.data_date<expected.cutoff&&
      basis.contract_id===profile.contract_id&&basis.training_performed===false&&basis.synthetic===true&&
      Object.keys(basis).every(key=>eq(basis[key],event[key])),label+' 下游来源与推理事件逐项一致，本次未重新训练');
  }
  function trainedEvent(logs,label){
    const events=logs.filter(e=>e.kind==='trained_prediction');
    check(events.length===1&&events[0].step==='registry'&&events[0].algorithm===profile.algorithm&&events[0].synthetic&&
      events[0].training_performed===false&&events[0].model_version===profile.version&&events[0].snapshot===bars.snapshot_id&&
      !logs.some(e=>['model','tool','mail'].includes(e.kind)),label+' 仅执行一次本地推理，无语言模型、工具或邮件事件');
    const detail=logs.find(e=>e.kind==='node_result'&&e.step==='registry')?.summary;
    check(detail?.score===detail?.prediction?.value&&detail?.source?.snapshot===bars.snapshot_id&&
      detail.source.data_date===bars.end&&!Object.hasOwn(detail,'value'),label+' 训练节点回执消除重复字段，保留完整评分、预测及推理来源');
    return events[0];
  }
  async function validate(prediction,debug){
    assert(prediction.prediction_id.startsWith('registry-run:'),'缺少训练结果标识');
    let valid,denied;
    try{valid=(await request('workflows/predictions/validate','POST',{prediction})).valid;}catch(error){denied=error;}
    check(debug?denied?.status===403&&denied.code==='FORBIDDEN':valid===true,
      debug?'调试评分无法作为已登记的预测输入复用':'正式输出可通过只读预测输入校验');
  }
  async function debug(flow,nodeId){
    await select(nodeId);
    if(nodeId==='out')click($('desktop-workflow-inspector'),'运行此步骤');
    else reveal($('desktop-node-test')).click();
    const form=await wait(()=>one('dialog.workflow-run-dialog[open] form'),'没有调试输入');
    set(form.elements.request,JSON.stringify({message:'临时训练评分',parameters:{}}));
    const original=window.fetch,ids=[];
    window.fetch=async(url,options)=>{
      const response=await original(url,options);
      if(url==='/api/tasks'&&options?.method==='POST'&&response.ok)ids.push((await response.clone().json()).id);
      return response;
    };
    try{
      click(form,'运行节点测试');
      await wait(()=>ids.length&&!form.isConnected&&card(nodeId)?.dataset.status==='completed','单步调试失败 '+nodeId);
    }finally{window.fetch=original;}
    const id=ids[0],task=await get('tasks/'+id),logs=await events(id),data=task.artifacts[0].parts[0].data;
    const event=trainedEvent(logs,nodeId+' 单步');
    const steps=logs.filter(e=>e.kind==='node_result').map(e=>e.step);
    check(ids.length===1&&task.status.state==='completed'&&data.workflow_debug===true&&data.node===nodeId&&
      !data.workflow_outputs&&!(await records(flow)).length&&eq(steps,nodeId==='registry'?['start','registry']:['start','registry','out']),
      nodeId+' 单步只运行目标和依赖，未创建流程记录或正式输出');
    const out=nodeId==='out'?data.summary['out.value']:{
      ranking:data.summary['registry.score'],forecast:data.summary['registry.prediction'],basis:data.summary['registry.source']
    };
    const prediction=out?.forecast;
    qa.runs.push({id,debug:nodeId,steps,summary:typeof data.summary,score:prediction?.value});
    assert(prediction,nodeId+' 单步摘要未保留结构化训练预测');
    forecastOutput(out,event,nodeId+' 单步');
    await validate(prediction,true);
    card(nodeId).click();$('workflow-node-runtime-tab').click();
    await wait(()=>runtime().dataset.node===nodeId&&runtime().textContent.includes('单节点调试'),'未显示调试结果');
    check(!button(runtime(),'查看流程输出'),nodeId+' 单步未显示可复用的正式流程输出');
    const summary=all('h3,h4,summary',runtime()).find(item=>item.textContent.includes('输出'));
    if(summary)reveal(summary);
    await shot('debug-'+nodeId);
    return prediction;
  }
  async function report(output,stage){
    await wait(()=>button(runtime(),'查看流程输出'),'没有正式流程输出');
    click(runtime(),'查看流程输出');
    const dialog=await wait(()=>one('dialog[aria-label="流程输出"][open]'),'正式输出未打开');
    const raw=one('.wfchat-output pre',dialog);
    check(raw&&eq(JSON.parse(raw.textContent),output),stage+' 正式输出弹窗逐项还原评分、预测和依据');
    await shot(stage);
    if(raw.scrollHeight>raw.clientHeight){
      raw.scrollTop=raw.scrollHeight;
      check(raw.scrollTop>0,stage+' 长结果可滚动查看快照、数据日和推理标识');
      await shot(stage+'-source');
    }
    click(dialog,'关闭');
  }
  async function inspectInference(output,stage){
    card('registry').click();$('workflow-node-runtime-tab').click();
    const record=await wait(()=>one('[data-prediction-receipt=trained_prediction]',runtime()),'缺少模型推理回执');
    check([expected.version,expected.subject,expected.snapshot,'未重新训练',String(output.ranking)].every(value=>record.innerText.includes(value)),
      stage+' 专属推理回执按实际运行展示评分、版本、标的和快照');
    record.scrollIntoView({block:'start',behavior:'instant'});
    await shot(stage+'-receipt');
    const more=one('[data-prediction-raw]',record);
    check(!more.open,stage+' 原始推理记录默认折叠');
    one('summary',more).click();
    const detail=await wait(()=>runtime().dataset.node==='registry'&&
      all('dd',runtime()).find(item=>item.textContent.includes('"training_performed"')),'未显示训练节点的完整推理记录');
    const result=JSON.parse(detail.textContent);
    check(eq(result.prediction,output.forecast)&&eq(result.source,output.basis)&&result.score===output.ranking,
      stage+' 训练节点输出摘要完整显示与正式结果对应的分数、预测和特征来源');
    detail.scrollIntoView({block:'end',behavior:'instant'});
    await shot(stage);
  }
  async function run(flow,temporary){
    await select('registry');click($('desktop-focus'),'运行流程');
    const form=await wait(()=>one('[data-workflow-run-form][open] form'),'运行表单未打开');
    set(form.elements.message,'合成训练评分');click(form,'开始运行');
    await wait(()=>!form.isConnected&&card('out')?.dataset.status==='completed'&&button(runtime(),'查看流程输出'),
      '正式流程没有生成输出');
    const rows=await records(flow),id=rows[0]?.id;
    assert(id&&rows.length===1&&rows[0].version===flow.revision,'正式流程未产生唯一的已保存版本记录');
    const logs=await events(id),{task}=await get(path(flow)+'/'+id),event=trainedEvent(logs,'正式运行');
    const output=task.artifacts[0].parts[0].data.workflow_outputs[0].value;
    forecastOutput(output,event,'正式运行');
    check(temporary.every(p=>output.ranking===p.value)&&new Set([...temporary,output.forecast].map(p=>p.prediction_id)).size===3,
      '两次调试和正式推理评分相同，分别生成独立预测标识');
    await validate(output.forecast,false);
    for(const item of temporary)await validate(item,true);
    qa.runs.push({id,version:flow.revision,score:output.ranking,rank:output.forecast.metrics.registry_rank,
      cutoff:expected.cutoff,data_date:event.data_date});
    await inspectInference(output,'inference');await report(output,'output');
    return {flow,id,logs,output};
  }
  async function replay({flow,id,logs,output}){
    await open(flow);await settings();checkSelected('页面刷新后');
    $('workflow-node-runtime-tab').click();
    await wait(()=>runtime().dataset.node==='registry'&&button(runtime(),'查看此运行'),'未找到上次运行');
    click(runtime(),'查看此运行');
    await wait(()=>one('[data-workflow-surface=run][aria-pressed=true]')&&card('out')?.dataset.status==='completed'&&
      button(runtime(),'查看流程输出'),'未打开历史记录');
    const rows=await records(flow),{task}=await get(path(flow)+'/'+id);
    check(rows.length===1&&rows[0].id===id&&eq(logs,await events(id))&&
      eq(task.artifacts[0].parts[0].data.workflow_outputs[0].value,output),'刷新回放原版本，事件及预测标识未改变，未再次执行');
    await inspectInference(output,'replay-inference');await report(output,'replay');
  }
  async function disable({flow,id,logs,output}){
    await settings();click(panel(),'管理模型');
    const trained=await wait(()=>one('.model-trained-list .model-card[data-enabled=true]')?.checkVisibility()&&
      one('.model-trained-list .model-card[data-enabled=true]'),'未进入模型目录');
    assert(trained.textContent.includes(expected.version)&&models().some(item=>item.version===expected.version&&item.synthetic),
      '仅可停用本次夹具已启用的合成模型');
    click(trained,'停用');
    await wait(()=>models().some(item=>item.version===expected.version&&!item.enabled&&!item.available),'版本未停用');
    ConsoleNavigation.navigate('analysis');await DesktopWorkbench.setMode('focus');await open(flow);
    await select('registry');click($('desktop-focus'),'运行流程');
    const issues=await wait(()=>one('dialog.workflow-issues[open]'),'版本停用后未拦截运行');
    const issue=one('.desktop-flow-issue[data-severity=error]',issues);
    check(issue?.textContent.includes('启用')&&!one('[data-workflow-run-form][open]'),'已停用训练版本阻止创建新任务');
    await shot('disabled');reveal(issue).click();
    await wait(()=>document.activeElement===byKey('version'),'错误未定位到训练版本');
    check(byKey('version').value===expected.version&&byKey('version').getAttribute('aria-invalid')==='true',
      '停用后原版本仍可见，校验定位版本选择器');
    const {task}=await get(path(flow)+'/'+id);
    check((await records(flow)).length===1&&eq(logs,await events(id))&&
      eq(task.artifacts[0].parts[0].data.workflow_outputs[0].value,output),'停用不新增推理任务，不改写历史评分与来源');
    await shot('disabled-location');
  }
  async function verify(){
    await wait(()=>window.ModelDirectory&&memoryKey&&window.WorkflowChat&&consoleConfigState==='ready','工作台未初始化');
    applyTheme(prior?'dark':'light',false);
    await fixture();
    ConsoleNavigation.navigate('analysis');await DesktopWorkbench.setMode('focus');
    if(prior){
      qa.fixture=prior.fixture;await replay(prior.result);await disable(prior.result);
      sessionStorage.removeItem(marker);qa.stage='completed';return;
    }
    const flow=await configure();
    const temporary=[await debug(flow,'registry'),await debug(flow,'out')];
    const result=await run(flow,temporary);
    sessionStorage.setItem(marker,JSON.stringify({checks:qa.checks,runs:qa.runs,fixture:qa.fixture,expected,result}));
    qa.stage='reload';
  }
  verify().catch(error=>Object.assign(qa,{phase:qa.stage,stage:'failed',message:error.message,stack:error.stack,
    status:$('desktop-workflow-message')?.textContent,content:(one('dialog[open]')||
      (runtime()?.checkVisibility()?runtime():panel()))?.innerText.slice(0,1200)}));
  return '验收本地合成训练预测';
})()
