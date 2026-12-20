/* gstack /browse，分支与人工流程均使用一次性本机任务库和真实提交接口。 */
(() => {
  const human=new URLSearchParams(location.search).get('review')==='1';
  if(location.origin!=='http://127.0.0.1:'+(human?'20429':'20428'))throw Error('仅供隔离工作流夹具');
  const marker='workflow-routes-reload', prior=JSON.parse(sessionStorage.getItem(marker)||'null');
  const qa=window.workflowNodeRoutesQA={stage:'starting',checks:prior?.checks||[],runs:prior?.runs||[],warnings:prior?.warnings||[]};
  const sleep=ms=>new Promise(resolve=>setTimeout(resolve,ms));
  const assert=(ok,why)=>{if(!ok)throw Error(why);};
  const check=(ok,why)=>{assert(ok,why);qa.checks.push(why);};
  qa.gaps=prior?.gaps||[];
  const expect=(ok,why)=>(ok?qa.checks:qa.gaps).push(why);
  const eq=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
  const one=(selector,host=document)=>host.querySelector(selector);
  const all=(selector,host=document)=>[...host.querySelectorAll(selector)];
  const panel=()=>$('desktop-node-config'), runtime=()=>$('desktop-node-runtime');
  const snap=()=>DesktopWorkbench.canvasSnapshot(), graph=()=>snap().graph;
  const card=id=>one('[data-workflow-node="'+id+'"]');
  const control=(label,host=panel())=>one('[aria-label="'+label+'"]',host);
  const config=(id,doc=graph())=>doc.nodes.find(item=>item.id===id).data.config;
  const outlet=(id,port)=>one('[data-case="'+port+'"]',card(id));
  const button=(host,label)=>all('button',host).find(el=>el.textContent.trim()===label&&!el.hidden&&!el.disabled);
  const item=name=>all('.wfcat-card').find(row=>one('h3',row)?.textContent===name&&row.checkVisibility());
  const node=(id,type,label,x,y,config)=>({id,position:{x,y},data:{type,label,config}});
  const edge=(source,target,output='value')=>({source,target,output});
  const entry=()=>node('start','input','输入问题',30,235,{fields:[]});
  const path=flow=>'workflows/definitions/'+flow.id+'/runs';
  const context=()=>({...AnalysisMode.capture(),mode:'professional'});
  const get=endpoint=>api(endpoint,'GET',undefined,undefined,context());
  const rows=async flow=>(await get(path(flow))).items;
  const events=async id=>(await get('tasks/'+id+'/events?after=0')).events;
  async function receipt(flow,id){
    const details=await get(path(flow)+'/'+id), logs=await events(id);
    const {task,version}=details;
    assert(version===flow.revision&&task.metadata.workflow.flow.revision===version,'回放的任务版本不符');
    return {...details,logs,doc:task.metadata.workflow.graph,
      result:step=>logs.find(e=>e.kind==='node_result'&&e.step===step)?.summary,
      outputs:task.artifacts?.[0]?.parts?.[0]?.data?.workflow_outputs};
  }
  async function wait(get,label){
    for(let i=0;i<340;i++){
      const value=get();if(value)return value;
      await sleep(60);
    }
    throw Error(label);
  }
  async function shot(name){
    qa.stage=name;
    await wait(()=>window.workflowNodeRoutesContinue===name,'截图未完成 '+name);
  }
  function reveal(el){
    assert(el,'缺少页面控件');
    for(let group=el.closest('details');group;group=group.parentElement.closest('details')){
      if(!group.open)one('summary',group).click();
    }
    el.scrollIntoView({block:'center',behavior:'instant'});
    assert(el.checkVisibility()&&!el.disabled,'控件不可操作 '+(el.ariaLabel||el.textContent));
    return el;
  }
  function click(host,label){
    const action=button(host,label);
    assert(action,'缺少按钮 '+label);reveal(action).click();
  }
  function set(el,value){
    reveal(el);el.value=value;
    assert(el.value===value,'控件拒绝输入 '+value);
    el.dispatchEvent(new Event('input',{bubbles:true}));
    if(el.tagName==='SELECT')el.dispatchEvent(new Event('change',{bubbles:true}));
  }
  function confirmAction(action,decision){
    const original=window.confirm, messages=[];
    window.confirm=message=>{messages.push(message);qa.warnings.push({message,decision});return decision;};
    try{action();}finally{window.confirm=original;}
    return messages;
  }
  async function directory(){
    $('workflow-canvas-nav').click();
    await wait(()=>$('wfcat-new')?.checkVisibility(),'流程目录未加载');
  }
  async function select(id){
    const editing=one('[data-workflow-surface=edit]');
    if(editing.getAttribute('aria-pressed')!=='true')editing.click();
    card(id).click();$('workflow-node-config-tab').click();
    await wait(()=>$('desktop-workflow-inspector').dataset.node===id&&panel().checkVisibility(),'无法编辑 '+id);
  }
  async function validate(valid=true){
    click($('desktop-focus'),'校验流程');
    const dialog=await wait(()=>one('dialog.workflow-issues[open]'),'校验面板未打开');
    const failed=one('.desktop-flow-issue[data-severity=error]',dialog);
    if(!valid){assert(failed,'失效图应阻止运行');return failed;}
    assert(!failed&&dialog.textContent.includes('校验通过'),'有效图校验失败 '+dialog.textContent);
    click(dialog,'关闭');
  }
  async function startGraph(name,doc){
    await directory();
    $('wfcat-new').click();
    await wait(()=>$('desktop-workflow-save')?.checkVisibility(),'新建画布未打开');
    const input=$('desktop-workflow-file'), transfer=new DataTransfer();
    transfer.items.add(new File([JSON.stringify(doc)],name+'.json',{type:'application/json'}));
    input.files=transfer.files;input.dispatchEvent(new Event('change',{bubbles:true}));
    await wait(()=>card(doc.nodes.at(-1).id)&&graph().nodes.length===doc.nodes.length,'流程导入失败');
    DesktopWorkbench.fitCanvas();
  }
  async function save(name,existing){
    await validate();
    $('desktop-workflow-save').click();
    if(!existing){
      const form=await wait(()=>one('dialog.workflow-chat-dialog[open] form'),'保存弹窗没有打开');
      set(form.elements.name,name);click(form,'保存流程版本');
    }
    await wait(()=>item(name)&&button(item(name),'在对话中使用')&&snap().definition?.revision!==existing?.revision,'新版本未保存');
    const {id,revision}=snap().definition;
    assert(id&&revision&&(!existing||existing.id===id),'保存生成了错误流程');
    return {id,revision,name};
  }
  async function open(flow){
    if(!item(flow.name))await directory();
    (await wait(()=>item(flow.name),'目录没有找到 '+flow.name)).click();
    await wait(()=>card('start')&&card('start').checkVisibility()&&snap().definition?.revision===flow.revision,'目录未重开保存版本');
    if($('workflow-node-library')?.checkVisibility())$('workflow-library-toggle').click();
    DesktopWorkbench.fitCanvas();
  }
  const view=async id=>{
    card(id).click();$('workflow-node-runtime-tab').click();
    await wait(()=>runtime().dataset.node===id&&runtime().textContent.includes('执行摘要'),'运行详情未打开 '+id);
    DesktopWorkbench.fitCanvas();
  };
  const reviewName='人工审核三个出口';
  const actions={approve:'审核通过',revise:'退回补正',timeout:'TIMEOUT'};
  const destinations={approve:'published',revise:'returned',timeout:'expired'};
  function reviewDoc(){
    const outputs=Object.entries(destinations).map(([port,id],index)=>node(id,'output',actions[port]+'结果',890,45+index*200,
      {format:'json',fields:[
        {name:'action',type:'text',source:'review.__action_id',required:true},
        {name:'caption',type:'text',source:'review.__action_value',required:true},
        {name:'subject',type:'text',source:'prepared.value',required:true},
        ...(port==='timeout'?[]:[{name:'note',type:'text',source:'review.note',required:true},
          {name:'supplement',type:'boolean',source:'review.extra',required:true}])
      ]}));
    return {version:2,mode:'custom',nodes:[entry(),
      node('prepared','template','编制摘要',295,235,{template:'待复核 {{start.message}}'}),
      node('review','human','复核申请',565,190,{channel:'webapp',prompt:'**请核对** {{prepared.value}}',wait_seconds:120,
        actions:[{id:'approve',label:'通过',style:'primary'},{id:'revise',label:'退回',style:'default'}],
        fields:[{name:'note',label:'审核意见',type:'text',required:true},
          {name:'extra',label:'需要补充资料',type:'boolean',required:false,default:false}]}),...outputs],
      edges:[edge('start','prepared'),edge('prepared','review'),
        ...Object.entries(destinations).map(([port,id])=>edge('review',id,port))]};
  }
  function targets(id,doc=graph()){
    return Object.fromEntries(doc.edges.filter(e=>e.source===id).map(e=>[e.output,e.target]));
  }
  function wiring(id,dest,doc=graph()){
    const bound=targets(id,doc);
    return Object.keys(dest).length===doc.edges.filter(e=>e.source===id).length&&
      Object.keys(dest).every(key=>bound[key]===dest[key]);
  }
  async function editReview(){
    await select('review');
    const inputs=()=>all('[aria-label="操作 ID"]',panel());
    const remove=()=>reveal(control('删除用户操作',inputs()[1].closest('.workflow-review-row'))).click();
    const canceled=confirmAction(remove,false);
    check(canceled.length===1&&canceled[0].includes('1 条连线')&&canceled[0].includes('撤销')&&
      wiring('review',destinations)&&inputs()[1].value==='revise','删除已连接动作前可取消且保留原边');
    const removed=confirmAction(remove,true);
    check(eq(removed,canceled)&&!outlet('review','revise')&&
      wiring('review',{approve:'published',timeout:'expired'}),'确认删除仅移除对应动作边');
    reveal(control('添加用户操作')).click();
    const replacement=inputs()[1].value;
    remove();
    reveal(control('添加用户操作')).click();
    const renewed=inputs()[1].value;
    expect(replacement!==renewed,'删除自动编号的动作再添加不会复用刚失效的出口 ID');
    set(all('[aria-label="按钮文本"]',panel())[1],'退回');
    click(panel(),'保存节点');
    check(replacement!=='revise'&&renewed!=='revise'&&outlet('review',renewed)&&!targets('review')[renewed]&&
      config('review').actions[1].label==='退回','同名新动作未继承旧出口或旧连线');
    const issue=await validate(false);
    assert(/退回|returned|上游|孤立|无法到达|连线|连接/.test(issue.closest('dialog').textContent),'缺失连线没有可定位错误');
    await shot('review-detached');
    issue.click();
    check($('desktop-workflow-inspector').dataset.node==='returned','断开动作定位到失去上游的具体结果节点');
    for(let i=0;i<7&&!wiring('review',destinations);i++)$('desktop-workflow-undo').click();
    await select('review');
    check(wiring('review',destinations)&&eq(config('review').actions.map(a=>a.id),['approve','revise'])&&
      inputs()[1].value==='revise','撤销恢复原动作 ID、连线和编辑表单');
    $('desktop-workflow-redo').click();
    assert(!targets('review').revise,'重做未断开对应动作');
    $('desktop-workflow-undo').click();
    await select('review');
    for(const [i,id] of ['approve','revise'].entries())set(all('[aria-label="按钮文本"]',panel())[i],actions[id]);
    click(panel(),'保存节点');
    check(wiring('review',destinations)&&config('review').actions.every(a=>actions[a.id]===a.label&&
      outlet('review',a.id)),'按钮改名后动作 ID 与对应下游不变');
    expect(config('review').actions.every(a=>outlet('review',a.id).textContent.includes(a.label)),'改名后画布动作出口显示新按钮名称');
    if($('workflow-node-library')?.checkVisibility())$('workflow-library-toggle').click();
    DesktopWorkbench.fitCanvas();
    await shot('review-restored');
  }
  const ui=id=>$('workflow-chat-'+id);
  const latest=()=>one('.wfchat-run:last-child',ui('messages'));
  const pending=()=>latest()&&one('.workflow-human-action',latest());
  async function chat(flow){
    if(!ui('form').checkVisibility()||ui('choose').textContent!==flow.name){
      if(!item(flow.name))await directory();
      click(await wait(()=>item(flow.name),'审批流程不存在'),'在对话中使用');
    }
    await wait(()=>ui('form').checkVisibility()&&ui('choose').textContent===flow.name,'审批对话未打开');
  }
  async function request(flow,subject){
    await chat(flow);
    const old=latest();
    await wait(()=>!ui('send').disabled,'上一任务尚未结束');
    set(ui('message'),subject);ui('form').requestSubmit();
    await wait(()=>latest()!==old&&pending(),'审批没有进入待处理');
    const row=(await rows(flow))[0], id=row.id;
    const steps=await events(id);
    assert(row.version===flow.revision&&row.status.state==='working'&&
      steps.some(e=>e.step==='review'&&e.status==='needs_input'),'待处理记录版本或步骤错误');
    return {flow,id,subject};
  }
  async function reject(endpoint,packet,scope,code,status){
    let error;
    try{await api(endpoint,'POST',packet,undefined,scope);}catch(e){error=e;}
    assert(error?.code===code&&error.status===status,'错误请求没有被正确拒绝 '+(error?.code||'已提交'));
  }
  async function decision(run,action){
    const {flow,id,subject}=run;
    await chat(flow);
    const form=await wait(pending,'待处理表单未恢复');
    const log=await events(id), request=log.find(event=>event.step==='review'&&event.status==='needs_input');
    const note=one('textarea',form),extra=one('select',form);
    assert(request&&request.prompt.includes('待复核 '+subject)&&form.textContent.includes('待复核 '+subject)&&
      form.textContent.includes('提交截止')&&request.actions.length===2&&extra.value==='false','申请上下文或默认 false 丢失');
    const buttons=all('[data-action]',form);
    assert(eq(buttons.map(btn=>btn.dataset.action),['approve','revise'])&&buttons.every(btn=>actions[btn.dataset.action]===btn.textContent),
      '用户动作显示错误或出现手工超时提交入口');
    const noteText='合成意见 '+subject, endpoint='tasks/'+id+'/continue';
    const packet={node:'review',request_id:request.request_id,action:action==='timeout'?'approve':action,
      values:{note:noteText,extra:action==='revise'}};
    if(action==='approve'){
      check((await rows(flow)).length===1&&(await rows(flow))[0].id===id&&note.required&&!note.validity.valid,
        '整页刷新恢复原任务、必填意见和默认值');
      const foreign=await api('memory/access','POST',{});
      await reject(endpoint,packet,{...context(),key:foreign.key,owner:foreign.owner},'FORBIDDEN',403);
      await reject(endpoint,{...packet,action:'timeout'},context(),'INVALID_INPUT',400);
      check(eq(log,await events(id)),'非所有者和手工伪造超时均被拒绝，不新增步骤');
    }
    if(action==='timeout'){
      assert(request.wait_seconds===5,'必须真实等待 5 秒超时');
      set(note,noteText);
      await shot('deadline-pending');
    }else{
      const submit=one('[data-action="'+action+'"]',form);
      const original=window.fetch,sent=[];
      window.fetch=(url,options)=>{
        if(url==='/api/'+endpoint&&options.method==='POST')sent.push(JSON.parse(options.body));
        return original(url,options);
      };
      try{
        submit.click();
        assert(!sent.length&&!note.validity.valid,'未填写意见时错误提交');
        set(note,noteText);if(action==='revise')set(extra,'true');
        await shot(action+'-pending');
        submit.click();
        assert(buttons.every(btn=>btn.disabled),'请求未完成时仍可切换审批操作');
        submit.click();buttons.find(btn=>btn!==submit).click();
        check(sent.length===1&&sent[0].request_id===packet.request_id&&sent[0].action===action&&
          sent[0].node==='review'&&sent[0].values.note===noteText&&sent[0].values.extra===packet.values.extra,
          actions[action]+'连点和切换按钮仅发出一次对应提交');
      }finally{window.fetch=original;}
    }
    await wait(()=>!pending()&&one('.wfchat-output',latest())?.textContent.includes(actions[action])&&
      button(latest(),'在画布查看本次运行'),'未送达预期人工结果 '+action);
    const {task,outputs,logs,doc,result}=await receipt(flow,id);
    const verdict=outputs[0],data=verdict.value;
    const skipped=Object.entries(destinations).filter(([key])=>key!==action).map(([,target])=>target);
    const only=kind=>logs.filter(event=>event.kind===kind&&event.step==='review');
    check(task.status.state==='completed'&&outputs.length===1&&verdict.node===destinations[action]&&
      data.action===action&&data.caption===actions[action]&&data.subject==='待复核 '+subject&&
      (action==='timeout'?!('note'in data)&&!JSON.stringify(task.artifacts).includes(noteText)&&!JSON.stringify(logs).includes(noteText):
        data.note===noteText&&data.supplement===packet.values.extra)&&result('review').__action_id===action&&
      wiring('review',destinations,doc),actions[action]+'只到目标出口，动作、表单和最终结果一致');
    const routes=only('branch');
    if(action==='timeout'){
      const waited=Date.parse(routes[0].timestamp)-Date.parse(request.timestamp);
      check(waited>=5000&&Date.parse(routes[0].timestamp)>=Math.floor(request.expires_at*1000),
        '服务端等待到期后才触发超时出口');
      qa.waitedMs=waited;
    }
    check(routes.length===1&&routes[0].strategy==='human'&&eq(routes[0].selected,[action])&&
      logs.filter(e=>e.status==='needs_input').length===1&&
      ['start','prepared','review',destinations[action]].every(step=>logs.filter(e=>e.kind==='node_result'&&e.step===step).length===1)&&
      skipped.every(step=>logs.some(e=>e.status==='skipped'&&e.step===step)&&!result(step)),
      actions[action]+'恢复只执行一次，另外两个出口均跳过');
    await reject(endpoint,packet,context(),'WORKFLOW_CONFLICT',400);
    check(eq(logs,await events(id)),actions[action]+'过期表单禁止再次提交且不改旧记录');
    qa.runs.push({kind:'human',port:action,revision:flow.revision.slice(0,8),
      upstreamExecutions:logs.filter(event=>event.kind==='node_result'&&event.step==='prepared').length});
    click(latest(),'在画布查看本次运行');
    await wait(()=>card(destinations[action])?.dataset.status==='completed','审批结果未重开');
    await view('review');
    assertTrace(['start','prepared','review',destinations[action]],actions[action]);
    check(outlet('review',action)?.classList.contains('matched')&&all('[data-case].matched',card('review')).length===1&&
      !one('form.workflow-human-action',runtime()),actions[action]+'回放只标实际出口且没有可提交的旧审批表单');
    check(runtime().textContent.includes('处理用时（不含等待）'),actions[action]+'处理用时明确排除人工等待');
    await shot(action+'-replay');
    return logs;
  }
  async function review(){
    if(!prior){
      await startGraph(reviewName,reviewDoc());
      await editReview();
      const flow=await save(reviewName);
      const run=await request(flow,'样本甲');
      sessionStorage.setItem(marker,JSON.stringify({run,checks:qa.checks,warnings:qa.warnings,gaps:qa.gaps}));
      qa.stage='reload';return;
    }
    const {run}=prior,{flow}=run;
    const before=await decision(run,'approve');
    applyTheme('dark',false);
    await decision(await request(flow,'样本乙'),'revise');
    await select('review');
    set(control('等待时长'),'5');click(panel(),'保存节点');
    assert(config('review').wait_seconds===5&&wiring('review',destinations),'修改时限导致连线变化');
    const timed=await save(reviewName,flow);
    await decision(await request(timed,'样本丙'),'timeout');
    check((await rows(timed)).length===3&&eq(before,await events(run.id)),'三个审批结果独立，新版时限不改变旧审批记录');
    assert(!qa.gaps.length,qa.gaps.join('、'));
    sessionStorage.removeItem(marker);qa.stage='passed';
  }
  const pathPorts={market:'prices',filing:'financial',default:'general'};
  const ids=['market','filing'], revised=['filing','market'], overlap='行情和财报';
  const captions=[{market:'行情速览',filing:'财报摘要',default:'默认出口'},
    {market:'行情核查',filing:'财报复核',default:'默认出口'}];
  const labels={classifier:'关键词分类',branch:'条件判断'};
  const firstPaths=[[overlap,'market'],['财报','filing'],['其他','default']];
  const laterPaths=[[overlap,'filing'],['行情','market'],['其他','default']];
  const combos={market:'行情,价格',filing:'财报,年报'};
  const sequence=changed=>changed?revised:ids;
  function routedDoc(kind){
    const classifier=kind==='classifier';
    const rules={
      market:{logic:'or',conditions:[{operation:'contains',match:'行情'},{operation:'contains',match:'价格'}]},
      filing:{logic:'and',conditions:[{operation:'contains',match:'财报'},{operation:'not_contains',match:'撤回'}]}
    };
    const cases=ids.map(id=>({id,label:captions[0][id],...(classifier?{match:combos[id],description:captions[0][id]+'说明'}:rules[id])}));
    const targets=Object.values(pathPorts);
    return {version:2,mode:'custom',nodes:[entry(),
      node('route',kind,labels[kind],305,200,{source:'start.message',cases,fallback:true,...(classifier?{strategy:'keyword'}:{})}),
      ...targets.map((id,i)=>node(id,'template',['行情处理','报表处理','常规处理'][i],590,40+i*190,{
        template:id+' / {{route.label}} / {{start.message}}'})),
      node('merge','aggregate','互斥汇合',875,235,{mode:'exclusive',value_type:'text',empty:'omit',sources:targets.map(id=>id+'.value')}),
      node('out','output','唯一结果',1160,235,{format:'json',
        fields:[{name:'result',type:'text',source:'merge.value',required:true}]})],
      edges:[edge('start','route'),...Object.entries(pathPorts).map(([port,id])=>edge('route',id,port)),
        ...targets.map(id=>edge(id,'merge')),edge('merge','out')]};
  }
  function inspectRoutes(kind,changed,doc=graph()){
    const cases=config('route',doc).cases, order=sequence(changed), text=captions[Number(changed)];
    assert(eq(cases.map(row=>row.id),order)&&cases.every(row=>row.label===text[row.id])&&
      config('route',doc).fallback&&wiring('route',pathPorts,doc),'出口顺序、名字或目标连线错误');
    if(kind==='classifier'){
      assert(config('route',doc).strategy==='keyword'&&cases.every(row=>row.match===combos[row.id]),'关键词被升级、重置或交换');
    }else{
      assert(cases.every(row=>row.logic===(row.id==='market'?'or':'and')&&row.conditions.length===2&&
        row.conditions[0].match===(row.id==='market'?'行情':'财报')),'重排改变了组合条件或逻辑');
    }
    assert(config('merge',doc).mode==='exclusive'&&eq(config('merge',doc).sources,Object.values(pathPorts).map(id=>id+'.value')),
      '互斥聚合的来源发生变化');
  }
  function canvasRoutes(changed){
    const ports=[...sequence(changed),'default'];
    const outlets=all('[data-case]',card('route'));
    assert(eq(outlets.map(row=>row.dataset.case),ports),'画布和条件组顺序不同');
    for(const [index,el] of outlets.entries()){
      const id=ports[index],name=captions[Number(changed)][id], port=one('.out[data-port="'+id+'"]',el);
      assert(port&&el.checkVisibility()&&(id==='default'?/ELSE|默认/i.test(el.textContent):el.textContent.includes(name)),
        '画布出口缺少名称或端口 '+id);
    }
  }
  async function switchStrategy(){
    const mode=control('分类方式'), change=next=>()=>set(mode,next);
    const words=()=>all('[aria-label="匹配关键词"]',panel());
    const picker=()=>one('[data-config-key=model]',panel());
    const canceled=confirmAction(change('model'),false);
    check(canceled.length===1&&canceled[0].includes('关键词')&&canceled[0].includes('保留出口')&&
      mode.value==='keyword'&&words().every(el=>el.checkVisibility())&&!picker().checkVisibility(),
      '取消切换时保留关键词和原连线');
    const changed=confirmAction(change('model'),true);
    check(eq(changed,canceled)&&mode.value==='model'&&picker().checkVisibility()&&words().every(el=>!el.checkVisibility())&&
      config('route').strategy==='keyword'&&wiring('route',pathPorts),'切换分类方式前提示移除项且未应用时没有修改画布');
    await shot('classifier-mode');
    const restored=confirmAction(change('keyword'),true);
    check(restored.length===1&&restored[0].includes('模型')&&restored[0].includes('视觉')&&mode.value==='keyword'&&
      eq(words().map(el=>el.value),ids.map(id=>combos[id]))&&ids.every(id=>
        one('[data-config-key="cases.'+id+'"]',panel()).value===captions[0][id]+'说明'),
      '未保存切回关键词保留两个分类的关键词及原说明');
    const word=words()[1];
    set(word,' , , ');click(panel(),'保存节点');
    check(document.activeElement===word&&word.getAttribute('aria-invalid')==='true'&&
      config('route').cases[1].match===combos.filing,'全空关键词不可保存且定位到具体分类');
    await shot('classifier-keyword-error');
    set(word,combos.filing);
  }
  async function rename(flow,kind){
    const classifier=kind==='classifier',label=labels[kind],title=classifier?'分类标题':'分支名称';
    const names=()=>all('[aria-label="'+title+'"]',panel());
    await select('route');
    DesktopWorkbench.fitCanvas();
    inspectRoutes(kind,false);canvasRoutes(false);
    assert(eq(names().map(field=>field.value),ids.map(id=>captions[0][id])),label+'编辑器顺序不一致');
    if(classifier){
      check(control('分类方式')?.value==='keyword'&&
        eq(all('[aria-label="匹配关键词"]',panel()).map(el=>el.value),ids.map(id=>combos[id])),
        '显式关键词策略可编辑且顺序和端口一致');
      await switchStrategy();
    }
    const move=(id,dir)=>one('[data-route-move="'+dir+'"][data-route-id="'+id+'"]',panel());
    for(const [i,id] of ids.entries())set(names()[i],captions[1][id]);
    const order=()=>names().map(el=>el.value);
    reveal(move('filing','up')).click();
    assert(eq(order(),revised.map(id=>captions[1][id])),'上移丢失草稿名称');
    reveal(move('filing','down')).click();
    assert(eq(order(),ids.map(id=>captions[1][id])),'下移改变顺序或名称');
    reveal(move('market','down')).click();
    check(eq(order(),revised.map(id=>captions[1][id]))&&eq(config('route').cases.map(row=>row.id),ids)&&
      wiring('route',pathPorts),label+'上下移动和改名先留在草稿');
    DesktopWorkbench.fitCanvas();
    if(!classifier){
      const controls=all('.workflow-branch-add-condition',panel());
      expect(controls.length===2&&controls.every(button=>{
        const range=document.createRange();range.selectNodeContents(button);
        return range.getClientRects().length===1&&button.scrollWidth<=button.clientWidth+1;
      }),'两个分支的添加条件按钮均单行显示');
    }
    await shot(kind+'-move');
    click(panel(),'保存节点');
    inspectRoutes(kind,true);canvasRoutes(true);
    $('desktop-workflow-undo').click();
    inspectRoutes(kind,false);canvasRoutes(false);
    $('desktop-workflow-redo').click();
    inspectRoutes(kind,true);canvasRoutes(true);
    const next=all('.workflow-next-port',panel());
    check(next.length===3&&revised.every((id,index)=>next[index].textContent.includes(captions[1][id])&&
      next[index].textContent.includes(id==='filing'?'报表处理':'行情处理'))&&next[2].textContent.includes('常规处理'),
      label+'下一步列表保持新的名称、顺序和出口目标');
    check(wiring('route',pathPorts),label+'重排后撤销重做不改出口 ID 和目标连线');
    DesktopWorkbench.fitCanvas();
    await shot(kind+'-applied');
    return save(flow.name,flow);
  }
  function routeChecks(kind,changed,port,message,logs){
    const label=labels[kind], cases=sequence(changed),names=captions[Number(changed)];
    const matched=all('[data-case].matched',card('route'));
    assert(matched.length===1&&matched[0].dataset.case===port,label+'画布命中标记不符 '+port);
    const expected=port==='default'?cases:cases.slice(0,cases.indexOf(port)+1);
    const visited=port==='default'?[...expected,port]:expected;
    const skipped=cases.slice(expected.length);
    const checks=all('[data-route-check]',runtime());
    const ignored=all('[data-route-skipped]',runtime());
    assert(eq(checks.map(el=>el.dataset.routeCheck),visited)&&checks.every((el,i)=>
      el.dataset.matched===String(port===visited[i])&&el.textContent.includes(names[visited[i]])),
      label+'实际出口和已判定分组不符 '+port);
    assert(eq(ignored.map(el=>el.dataset.routeSkipped),skipped)&&ignored.every((el,i)=>
      el.textContent.includes('未检查')&&el.textContent.includes(names[skipped[i]])),label+'未执行分组没有解释原因');
    const chosen=logs.filter(e=>e.kind==='branch'&&e.step==='route');
    assert(chosen.length===1&&eq(chosen[0].selected,[port]),'实际路线不唯一或出口不符');
    if(kind==='classifier'){
      assert(chosen[0].strategy==='keyword'&&!logs.some(e=>e.kind==='model'),'纯关键词策略错误请求了模型');
      return;
    }
    const evaluation=logs.find(e=>e.kind==='branch_evaluation'&&e.step==='route');
    assert(evaluation?.selected===port&&eq(evaluation.skipped_cases||[],skipped)&&
      eq(evaluation.checks.map(row=>row.case),expected)&&!/"(?:value|input|match|actual|compare_ref)":/.test(JSON.stringify(evaluation)),
      '条件判定事件顺序不符');
    for(const [i,row] of evaluation.checks.entries()){
      const id=row.case,market=id==='market',logic=market?'or':'and';
      const first=message.includes(market?'行情':'财报'), short=market?first:!first;
      const actual=short?[first]:[first,market?message.includes('价格'):!message.includes('撤回')];
      assert(row.logic===logic&&row.matched===(id===port)&&row.label===names[id]&&
        eq(row.conditions.map(test=>test.matched),actual)&&eq(row.conditions.map(test=>test.condition),actual.map((_,n)=>n+1))&&
        (row.skipped_conditions||0)===(short?1:0),'条件实际判断和短路条数不符 '+id);
      assert(checks[i].textContent.includes(logic.toUpperCase())&&checks[i].textContent.includes('未检查 1 项')===short&&
        checks[i].textContent.includes('条件 2')===!short,'短路条件被错误显示为已执行 '+id);
    }
  }
  function assertTrace(path,description){
    const links=all('path[data-edge-id]', $('desktop-workflow-edge-paths'));
    const pairs=links.filter(el=>!el.classList.contains('skipped')).map(el=>el.dataset.source+'→'+el.dataset.target);
    const route=path.slice(1).map((id,i)=>path[i]+'→'+id);
    check(links.length===graph().edges.length && eq(pairs.slice().sort(),route.slice().sort()),
      description+' 实线只经过实际输入路径，未命中的汇合连线也标为跳过');
    if(path.includes('merge')){
      const rows=all('.workflow-data-card-row',card('merge')).map(el=>el.textContent);
      check(eq(rows,['互斥 · 文本 · 3 个来源','命中 · '+path[2]+'.value']),
        description+' 汇合卡显示真实命中字段，未混入其他候选或输入原文');
    }
    qa.paths??=[];
    qa.paths.push({description,active:pairs,skipped:links.length-pairs.length});
  }
  async function evaluateRoute(flow,kind,changed,message,port,index){
    await select('route');
    click($('desktop-focus'),'运行流程');
    const form=await wait(()=>one('[data-workflow-run-form][open] form'),'未打开运行表单');
    set(form.elements.message,message);
    click(form,'开始运行');
    await wait(()=>one('[data-workflow-surface=run][aria-pressed=true]'),'未切换运行状态');
    await wait(()=>card('out')?.dataset.status==='completed'&&outlet('route',port)?.classList.contains('matched'),
      '分支未到达预期出口 '+port);
    await view('route');
    const history=await rows(flow);
    assert(history.length===index+1&&history[0].version===flow.revision,'未按预期保存一次运行 '+index);
    const id=history[0].id, {task,input,outputs,logs,doc,result}=await receipt(flow,id);
    const caption=captions[Number(changed)][port], chosen=pathPorts[port];
    const value=chosen+' / '+caption+' / '+message;
    const bypass=Object.values(pathPorts).filter(target=>target!==chosen);
    inspectRoutes(kind,changed,doc);canvasRoutes(changed);
    const join=logs.find(event=>event.step==='merge'&&event.kind==='step'&&event.input_summary);
    const mergeInput=join?.input_summary;
    assert(task.status.state==='completed'&&input.message===message&&result('route')?.selected===port&&
      result('route').label===caption&&result(chosen)?.value===value,'目标步骤结果不符 '+JSON.stringify(result(chosen)));
    assert(eq(join?.active_parents,[chosen])&&mergeInput?.[chosen+'.value']===value&&
      bypass.every(target=>logs.some(e=>e.status==='skipped'&&e.step===target)&&!result(target)&&!(target+'.value'in mergeInput))&&
      result('merge')?.value===value,'互斥汇合范围不符 '+JSON.stringify(join?.active_parents));
    check(result('out')?.value?.result===value&&outputs.length===1&&outputs[0].node==='out'&&
      outputs[0].value.result===value,labels[kind]+(changed?'重排后':'原顺序')+'走 '+port+'，汇合只收到当前激活路径');
    routeChecks(kind,changed,port,message,logs);
    assertTrace(['start','route',chosen,'merge','out'],labels[kind]+(changed?'重排后':'原顺序')+port);
    const trace=one('[data-route-check]',runtime());
    trace.scrollIntoView({block:'center',behavior:'instant'});
    await shot(kind+'-'+(changed?'new':'old')+'-'+port);
    qa.runs.push({kind,revision:flow.revision.slice(0,8),port,source:chosen,skipped:bypass,
      checks:all('[data-route-check]',runtime()).map(el=>({id:el.dataset.routeCheck,matched:el.dataset.matched==='true'})),
      shortCircuit:all('[data-route-skipped]',runtime()).map(el=>el.dataset.routeSkipped)});
    const merge=logs.find(event=>event.kind==='workflow_aggregate'&&event.step==='merge');
    assert(merge?.mode==='exclusive'&&merge.binding==='config'&&
      eq(merge.sources.map(({source,status})=>[source,status]),Object.values(pathPorts).map(id=>[id+'.value',id===chosen?'hit':'omitted'])),
      '聚合来源状态和实际入口不一致');
    await view('merge');
    const sources=one('.workflow-aggregate-receipt',runtime());
    assert(card('merge').textContent.includes('互斥 · 文本 · 3 个来源')&&
      !one('.workflow-card-inlet',card('merge')).textContent.includes('*'),'聚合配置完整时不能要求额外输入');
    check(sources?.textContent.includes(chosen+'.value · 已命中')&&bypass.every(key=>sources.textContent.includes(key+'.value · 未命中'))&&
      !sources.textContent.includes(message),'互斥汇合面板显示本轮来源及未选路径，无重复的输入原文');
    if(index===0){
      sources.scrollIntoView({block:'center',behavior:'instant'});
      await shot(kind+'-aggregate');
    }
    return {id,logs,value};
  }
  async function oldRecord(flow,kind,original){
    const [first]=original;
    await select('route');
    one('[data-workflow-surface=run]').click();
    const list=await wait(()=>{
      const buttons=all('dialog[open] .workflow-run-list button');
      return buttons.length===6&&buttons;
    },'运行记录缺少某条出口');
    const row=list.find(el=>el.textContent.includes(flow.revision.slice(0,8))&&el.textContent.includes(overlap));
    assert(row,'无法按版本与同一提问找到旧运行');
    reveal(row).click();
    await wait(()=>card('out')?.dataset.status==='completed'&&outlet('route','market')?.classList.contains('matched'),
      '历史运行未恢复旧出口');
    await view('route');
    canvasRoutes(false);
    routeChecks(kind,false,'market',overlap,first.logs);
    assertTrace(['start','route',pathPorts.market,'merge','out'],labels[kind]+'旧版回放');
    const saved=await Promise.all(original.map(row=>receipt(flow,row.id)));
    for(const row of saved)inspectRoutes(kind,false,row.doc);
    check(saved.length===3&&saved.every((row,index)=>row.outputs[0].value.result===original[index].value&&
      eq(row.logs,original[index].logs))&&(await rows(flow)).length===6&&
      runtime().textContent.includes(flow.revision),labels[kind]+'旧版本、判定记录和输出保持不变，没有再次执行');
    one('[data-route-check]',runtime()).scrollIntoView({block:'center',behavior:'instant'});
    await shot(kind+'-history');
  }
  async function inspectReferenceScope(kind){
    const zoom=()=>$('desktop-workflow-zoom').textContent;
    const before=zoom();
    checkWorkflowGeometry(kind+' 初次适配',{fit:true});
    await select('out');
    const sample=checkWorkflowGeometry(kind+' 适配状态下打开较宽详情',{fit:true});
    const fitted=zoom();
    await select('start');
    $('desktop-workflow-canvas').dispatchEvent(new WheelEvent('wheel',{bubbles:true,cancelable:true,
      clientX:800,clientY:450,deltaY:-100}));
    const manual=zoom();
    await select('out');
    check(manual!==fitted && zoom()===manual,'手动缩放后换节点不重设倍率');
    DesktopWorkbench.fitCanvas();
    checkWorkflowGeometry(kind+' 再次整图适配',{fit:true});
    (qa.geometry ||= []).push({kind,before,fitted,manual,...sample});
    const snapshot=structuredClone(graph());
    const {version,nodes,edges}=snapshot;
    const field=config('out',snapshot).fields[0];
    const validate=async()=>api('workflows/validate','POST',
      {workflow:{mode:'custom',key:crypto.randomUUID(),graph:{version,nodes,edges}}},undefined,context());
    field.source='prices.value';
    check((await validate()).issues.some(issue=>issue.node==='out'&&issue.code==='VARIABLE_PATH'&&issue.field==='fields.0.source'),
      '后端拒绝把行情专属值当成所有路径必填的输出');
    field.required=false;
    check(!(await validate()).issues.some(issue=>issue.severity==='error'),'可选输出可以引用只在一条路径产生的值');
    const anchor=control('选择输出变量来源'), required=control('输出字段必填');
    const popup=()=>one('[popover]:popover-open');
    const options=()=>all('button[data-ref]',popup());
    const find=ref=>options().find(el=>el.dataset.ref===ref);
    const key=(target,key)=>target.dispatchEvent(new KeyboardEvent('keydown',{key,bubbles:true,cancelable:true}));
    reveal(anchor).click();
    const first=popup();
    check(first&&find('merge.value')&&find('start.message')&&!find('prices.value')&&!find('general.value')&&
      first.textContent.includes('部分路径'),'必填输出只允许使用能覆盖所有进入路径的来源');
    await shot(kind+'-required-refs');
    key(document.activeElement,'Escape');
    check(!popup()&&document.activeElement===anchor,'关闭变量弹窗回到原字段');
    reveal(required).click();reveal(anchor).click();
    const search=control('搜索变量',popup());
    check(find('prices.value')?.textContent.includes('部分路径')&&find('prices.value').textContent.includes('行情速览'),
      '可选输出显示分支值、稳定来源和命中条件');
    set(search,'行情处理 value');
    check(options().length===1&&find('prices.value')&&popup().scrollWidth<=popup().clientWidth+1,
      '变量搜索按节点和字段交叉过滤且没有横向溢出');
    await shot(kind+'-partial-ref');
    key(search,'ArrowDown');check(document.activeElement===find('prices.value'),'方向键进入筛选结果');
    key(document.activeElement,'Enter');
    check(!popup()&&anchor.value==='prices.value'&&document.activeElement===anchor,'回车选中分支变量，不提交节点');
    reveal(required).click();
    check(anchor.getAttribute('aria-invalid')==='true'&&anchor.textContent.includes('部分路径'),
      '切换为必填后保留原引用并提示作用域');
    const fallback=control('输出默认值');
    set(fallback,'""');
    check(!anchor.hasAttribute('aria-invalid'),'显式空字符串默认值可以补齐未执行的路径');
    set(fallback,'');
    check(anchor.hasAttribute('aria-invalid'),'清空默认值重新检查作用域');
    reveal(anchor).click();reveal(find('merge.value')).click();
    click(panel(),'保存节点');
    check(config('out').fields[0].source==='merge.value'&&!control('选择输出变量来源').hasAttribute('aria-invalid'),
      '重新选择互斥汇合值后可保存，无同名自动替换');
  }
  async function routes(){
    for(const kind of ['classifier','branch']){
      applyTheme('light',false);
      const name=labels[kind]+'合流验收';
      const diagram=routedDoc(kind);
      if(kind==='classifier')delete config('route',diagram).strategy;
      await startGraph(name,diagram);
      if(kind==='classifier'){
        inspectRoutes(kind,false);
        check(!Object.hasOwn(config('route',diagram),'strategy')&&config('route').strategy==='keyword',
          '旧版导入缺省策略只按关键词执行，无模型调用');
      }
      await inspectReferenceScope(kind);
      const flow=await save(name);
      await open(flow);inspectRoutes(kind,false);canvasRoutes(false);
      const original=[];
      for(const [i,[message,port]] of firstPaths.entries()){
        original.push(await evaluateRoute(flow,kind,false,message,port,i));
      }
      const updated=await rename(flow,kind);
      applyTheme('dark',false);
      await open(updated);inspectRoutes(kind,true);canvasRoutes(true);
      for(const [i,[message,port]] of laterPaths.entries())await evaluateRoute(updated,kind,true,message,port,i+3);
      await oldRecord(flow,kind,original);
    }
    assert(!qa.gaps.length,qa.gaps.join('、'));
    qa.stage='passed';
  }
  (async()=>{
    await wait(()=>memoryKey&&window.WorkflowChat&&$('workflow-canvas-nav'),'专业工作台未加载');
    await DesktopWorkbench.setMode('focus');
    applyTheme('light',false);
    if(human)await review();else await routes();
  })().catch(error=>Object.assign(qa,{phase:qa.stage,stage:'failed',error:error.message,stack:error.stack,
    status:$('desktop-workflow-message')?.textContent}));
  return '工作流出口验收中';
})()
