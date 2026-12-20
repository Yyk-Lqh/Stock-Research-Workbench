/* gstack /browse，本机两库与真实回环模型。只允许在一次性夹具中撤回合成来源。 */
(() => {
  if(location.origin!=='http://127.0.0.1:19784')throw Error('仅供本机合成检索夹具');
  const marker='workflow-knowledge-pair', state=JSON.parse(sessionStorage.getItem(marker)||'null');
  const qa=window.workflowNodeKnowledgeQA={stage:'starting',checks:state?.checks||[],rounds:state?.rounds||[],gaps:[]};
  const A='runtime-guide.txt', B='research-notes.txt', question='market inventory', empty='ZZQNONMATCH7349';
  const one=(query,root=document)=>root.querySelector(query);
  const all=(query,root=document)=>[...root.querySelectorAll(query)];
  const ui=id=>$('workflow-chat-'+id);
  const latest=()=>one('.wfchat-run:last-child',ui('messages'));
  const snap=()=>DesktopWorkbench.canvasSnapshot();
  const card=id=>one('[data-workflow-node="'+id+'"]');
  const runtime=()=>$('desktop-node-runtime');
  const assert=(ok,message)=>{if(!ok)throw Error(message);};
  const check=(ok,message)=>{assert(ok,message);qa.checks.push(message);};
  const eq=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
  const button=(host,label)=>all('button',host).find(el=>el.textContent.trim()===label&&!el.disabled&&el.checkVisibility());
  function click(host,label){
    const item=button(host,label);assert(item,'缺少按钮 '+label);item.click();
  }
  function set(el,value){
    assert(el&&!el.disabled,'控件不可用');el.value=value;
    assert(el.value===value,'无法设置表单值');
    el.dispatchEvent(new Event('input',{bubbles:true}));
    if(el.tagName==='SELECT')el.dispatchEvent(new Event('change',{bubbles:true}));
  }
  async function wait(get,message){
    for(let i=0;i<310;i++){
      const value=get();if(value)return value;
      await new Promise(resolve=>setTimeout(resolve,60));
    }
    throw Error(message);
  }
  async function shot(name){
    qa.stage=name;
    await wait(()=>window.workflowNodeKnowledgeContinue===name,'截图未完成 '+name);
  }
  const scope=(knowledgeScope='local',knowledgeLibrary)=>({...AnalysisMode.capture(),mode:'professional',knowledgeScope,knowledgeLibrary});
  const get=path=>api(path,'GET',undefined,undefined,scope());
  const path=flow=>'workflows/definitions/'+flow.id+'/runs';
  const rows=async flow=>(await get(path(flow))).items;
  const item=name=>all('.wfcat-card').find(row=>one('h3',row)?.textContent===name&&row.checkVisibility());
  const context=flow=>flow.multi?'lookup.hits':'lookup.result';
  async function directory(){
    $('workflow-canvas-nav').click();
    await wait(()=>$('wfcat-new')?.checkVisibility(),'未打开工作流目录');
  }
  async function chat(flow){
    if(!ui('form').checkVisibility()||ui('choose').textContent!==flow.name){
      await directory();
      click(await wait(()=>item(flow.name),'缺少 '+flow.name),'在对话中使用');
    }
    await wait(()=>ui('choose').textContent===flow.name&&ui('form').checkVisibility()&&!ui('send').disabled,'对话未就绪');
    assert(ui('knowledge').value==='local','本轮应使用合成本机资料');
  }
  async function save(multi,libraries,model){
    const label=multi?'多库':'经典', name=label+'检索同题核对';
    const flow={multi,libraries,name};
    await directory();
    $('wfcat-new').click();
    await wait(()=>$('desktop-workflow-save')?.checkVisibility(),'空白画布没有打开');
    const node=(id,type,title,x,config)=>({id,position:{x,y:165},data:{type,label:title,config}});
    const graph={version:2,mode:'custom',nodes:[
      node('start','input','提问',20,{fields:[]}),
      node('lookup',multi?'knowledge-retrieval-v2':'knowledge',label+'检索',290,{
        source:'start.message',limit:3,retrieval:'lexical',...(multi?{libraries}:{library:libraries[0]})}),
      node('writer','llm','证据核对',565,{model,context:context(flow),format:'text',memory_turns:3,
        messages:[{role:'user',mode:'plain',content:label+'核验 {{start.message}}'}]}),
      node('direct','answer','即时答复',845,{template:'资料分析 {{writer.value}}'}),
      node('out','output','后续输出',1120,{format:'json',fields:[
        {name:'summary',source:'writer.value',type:'text',required:true},
        {name:'question',source:'start.message',type:'text',required:true}]})
    ],edges:[{source:'start',target:'lookup'},{source:'lookup',target:'writer'},
      {source:'writer',target:'direct'},{source:'direct',target:'out'}]};
    const input=$('desktop-workflow-file'),transfer=new DataTransfer();
    transfer.items.add(new File([JSON.stringify(graph)],name+'.json',{type:'application/json'}));
    input.files=transfer.files;input.dispatchEvent(new Event('change',{bubbles:true}));
    await wait(()=>card('out')&&snap().graph.nodes.some(node=>node.data.label===label+'检索'),'图未导入');
    DesktopWorkbench.fitCanvas();
    click($('desktop-focus'),'校验流程');
    const dialog=await wait(()=>one('dialog.workflow-issues[open]'),'未收到校验结果');
    assert(dialog.textContent.includes('校验通过'),'检索链不通过 '+dialog.textContent);
    click(dialog,'关闭');
    $('desktop-workflow-save').click();
    const form=await wait(()=>one('dialog.workflow-chat-dialog[open] form'),'保存弹窗未出现');
    set(form.elements.name,name);click(form,'保存流程版本');
    await wait(()=>item(name)&&button(item(name),'在对话中使用'),'保存后没有可运行版本');
    const {id,revision}=snap().definition;
    check(id&&revision,label+'检索 → 模型 → 直接回复 → 命名输出校验并保存');
    return {...flow,id,revision};
  }
  const projection=hits=>hits.map(hit=>[hit.library_id,hit.citation_id,hit.filename,hit.source_version,hit.source_hash]);
  async function sign(hits){
    const bytes=new TextEncoder().encode(JSON.stringify(projection(hits)));
    const hash=await crypto.subtle.digest('SHA-256',bytes);
    return [...new Uint8Array(hash).slice(0,6)].map(n=>n.toString(16).padStart(2,'0')).join('');
  }
  function displayed(article,reply,message){
    const bodies=all('.wfchat-output pre',article).map(item=>item.textContent);
    return bodies.length===2&&bodies[0]==='资料分析 '+reply&&bodies[1].includes(reply)&&bodies[1].includes(message);
  }
  async function read(flow,id){
    const receipt=await get(path(flow)+'/'+id);
    const {events}=await get('tasks/'+id+'/events?after=0');
    return {...receipt,events};
  }
  async function run(flow,message,files,turns,discarded){
    await chat(flow);
    const round=qa.rounds.length+1, before=latest(), count=(await rows(flow)).length;
    set(ui('message'),message);ui('form').requestSubmit();
    const article=await wait(()=>{
      const row=latest();
      return row&&row!==before&&button(row,'在画布查看本次运行')&&row;
    },'第 '+round+' 轮没有产生运行记录');
    const history=await rows(flow), id=history[0].id;
    assert(history.length===count+1&&history[0].version===flow.revision,'实际执行版本或次数不符');
    const {task,input,version,events}=await read(flow,id);
    const find=(kind,step)=>events.find(e=>e.kind===kind&&e.step===step);
    const result=step=>find('node_result',step)?.summary;
    assert(version===flow.revision&&task.status.state==='completed'&&input.message===message,
      '第 '+round+' 轮未完成 '+(task.metadata.error?.code||task.status.state));
    const searched=find('knowledge_search','lookup'), contextEvent=find('model_context','writer');
    const memory=find('model_memory','writer'), hits=searched.citations;
    assert(searched.status===(files.length?'matched':'no_hits')&&searched.limit===3&&
      eq(searched.libraries.map(row=>row.id),flow.libraries)&&eq(hits.map(row=>row.filename),files),'检索范围或引用文件不符');
    assert(hits.every((hit,i)=>hit.library_id===flow.libraries[i]&&hit.citation_id&&hit.source_hash&&hit.source_version)&&
      contextEvent.source===context(flow)&&contextEvent.discarded===0&&
      eq(projection(hits),projection(contextEvent.citations)),'模型上下文与检索凭证不符');
    assert(memory.turns===turns&&(memory.discarded||0)===discarded,'会话未按来源过滤');
    const proof=await sign(hits), reply='合成回执 '+round+' · '+proof;
    check(result('writer').value===reply,'第 '+round+' 轮模型实际收到的问题、历史及引用与执行记录一致');
    const data=task.artifacts[0].parts[0].data, outputs=data.workflow_outputs, replies=data.workflow_replies;
    const direct='资料分析 '+reply, valid=value=>value.question===message&&value.summary===reply;
    const sent=events.filter(e=>e.kind==='workflow_reply');
    check(result('direct').value===direct&&replies.length===1&&replies[0].value===direct&&replies[0].node==='direct'&&
      sent.length===1&&sent[0].step==='direct'&&sent[0].value===direct&&
      events.indexOf(sent[0])<events.indexOf(find('node_result','out'))&&outputs.length===1&&
      outputs[0].node==='out'&&valid(outputs[0].value)&&valid(result('out').value),'第 '+round+' 轮只回复一次并继续执行命名输出');
    await wait(()=>displayed(article,reply,message),'对话未按顺序展示回复和后续输出');
    qa.rounds.push({kind:flow.multi?'多库':'经典',status:searched.status,citations:hits.length,proof,turns,discarded});
    return {id,reply,hits};
  }
  async function playback(flow,run,message){
    await chat(flow);
    const article=await wait(()=>all('.wfchat-run',ui('messages')).find(el=>displayed(el,run.reply,message)),'找不到原对话记录');
    click(article,'在画布查看本次运行');
    await wait(()=>card('lookup')?.dataset.status==='completed'&&card('out')?.dataset.status==='completed','回放没有完整执行状态');
    assert(snap().definition.revision===flow.revision,'回放更换了执行版本');
    card('lookup').click();
    $('workflow-node-runtime-tab').click();
    one('[data-viewport-action=fit]',$('desktop-focus')).click();
    await wait(()=>runtime().textContent.includes('知识库来源'),'回放缺少来源面板');
    assert(card('out').getBoundingClientRect().right<=$('desktop-workflow-inspector').getBoundingClientRect().left,
      '适配后输出卡仍被面板遮挡');
  }
  async function reopen(flow,run,filename,stage){
    await playback(flow,run,question);
    const source=await wait(()=>one('[aria-label="查看来源定位 '+filename+'"]',runtime()),'引用入口缺失');
    const hit=run.hits.find(row=>row.filename===filename), box=source.parentElement;
    source.click();
    await wait(()=>box.textContent.includes('版本 '+hit.source_version)&&
      box.textContent.includes('Retriever sample market inventory'),'引用未指向精确的来源版本');
    check(box.textContent.includes(filename===A?'000001.SZ':'600000.SH'),flow.name+'历史引用与文档正文匹配');
    source.scrollIntoView({block:'center',behavior:'instant'});
    await shot(stage);
    card('writer').click();$('workflow-node-runtime-tab').click();
    const sources=await wait(()=>runtime().textContent.includes('知识上下文')&&runtime().textContent.includes(context(flow))&&
      all('[data-knowledge-citation]',runtime()),'模型历史缺少检索变量');
    check(eq(sources.map(el=>el.dataset.knowledgeCitation),run.hits.map(row=>row.citation_id)),
      flow.name+'模型历史和检索节点展示的引用一致');
    if(stage==='multi-replay'){
      sources[0].scrollIntoView({block:'center',behavior:'instant'});
      await shot('model-sources');
    }
  }
  async function noHits(flow,turn,stage){
    await playback(flow,turn,empty);
    check(runtime().textContent.includes('本轮未命中知识资料')&&!one('[data-knowledge-citation]',runtime()),
      flow.name+'空集回放明确提示未命中且不带旧引用');
    await shot(stage);
  }
  async function rejectAccess(flow){
    await chat(flow);
    const before=(await rows(flow)).map(row=>row.id);
    if(!ui('inputs').open)ui('parameter-toggle').click();
    await wait(()=>ui('knowledge').checkVisibility(),'检索范围不可见');
    set(ui('knowledge'),'private');
    if(ui('inputs').open)ui('parameter-toggle').click();
    set(ui('message'),question);
    ui('form').requestSubmit();
    const notice=await wait(()=>one('dialog.workflow-issues[open]')||
      (ui('feedback').classList.contains('warn')&&ui('feedback')),'无权访问时没有拒绝提示');
    check(/FORBIDDEN|无权|知识库不存在|无法访问/.test(notice.textContent)&&eq((await rows(flow)).map(row=>row.id),before),
      flow.name+'私有范围无法运行绑定本机库的流程，不新增任务');
    const prefix=flow.multi?'multi':'classic';
    await shot(prefix+'-private-blocked');
    const issue=one('.desktop-flow-issue[data-severity="error"]',notice);
    assert(issue&&issue.textContent.includes('检索'),'权限错误缺少检索定位');
    issue.click();
    await wait(()=>$('desktop-workflow-inspector').dataset.node==='lookup','未定位检索节点');
    const panel=$('desktop-node-config'), add=one('[data-config-key=libraries]',panel);
    await wait(()=>panel.textContent.includes('技术知识问答与文档解读'),'未加载当前画布的知识库');
    await shot(prefix+'-private-location');
    check(['旧版私有资料','画布','本轮资料库'].every(word=>panel.textContent.includes(word)),flow.name+'权限诊断注明对话范围和返回操作');
    check(document.activeElement===add,flow.name+'权限诊断聚焦知识库选择');
    (add.getAttribute('aria-invalid')==='true'?qa.checks:qa.gaps).push(flow.name+'异步加载后保留权限诊断状态');
    await directory();click(item(flow.name),'在对话中使用');
    await wait(()=>ui('form').checkVisibility(),'被拒后无法重新打开流程');
    if(!ui('inputs').open)ui('parameter-toggle').click();
    set(ui('knowledge'),'local');
    if(ui('inputs').open)ui('parameter-toggle').click();
  }
  async function withdraw(flow,prior){
    const hit=prior.hits.find(row=>row.filename===B);
    assert(hit&&hit.library_id===flow.libraries[1],'只允许撤回夹具的合成研究资料');
    const context=scope('local',hit.library_id), url='knowledge/documents/'+hit.source_version;
    const doc=await api(url,'GET',undefined,undefined,context);
    assert(doc.filename===B&&doc.id===hit.source_version,'来源与夹具不匹配，停止撤回');
    assert(/^[a-f0-9]{32}:\d+$/.test(hit.citation_id),'夹具引用格式不符');
    const citation='knowledge/citations/'+hit.citation_id;
    const original=await api(citation,'GET',undefined,undefined,context);
    assert(original.document.id===doc.id&&original.document.active,'合成引用应在撤回前有效');
    const retired=await api(url+'/retire','POST',{},undefined,context);
    assert(retired.id===doc.id&&retired.status==='retired','合成来源撤回失败');
    let error;
    try{await api(citation,'GET',undefined,undefined,context);}
    catch(e){error=e;}
    check(error?.code==='NOT_FOUND'&&error.status===404,'已撤回版本无法读取旧引用');
    const {task,events}=await read(flow,prior.id);
    check(task.status.state==='completed'&&eq(projection(events.find(e=>e.kind==='knowledge_search').citations),projection(prior.hits)),
      '撤回不篡改历史检索来源和版本记录');
    await playback(flow,prior,question);
    const source=one('[aria-label="查看来源定位 '+B+'"]',runtime()), box=source.parentElement;
    source.click();
    await wait(()=>box.textContent.includes('来源已删除或当前无权访问'),'未告知历史引用已不可访问');
    check(!box.textContent.includes('600000.SH')&&!button(box,'查看文档与版本'),'旧引用无法通过回放重开撤回的合成文档');
    const excerpt='Retriever sample market inventory receipt for 600000.SH';
    const exposed=events.filter(event=>JSON.stringify(event).includes(excerpt));
    qa.retired={event:exposed.length>0,panel:runtime().textContent.includes(excerpt),
      trace:exposed.map(event=>[event.kind,event.step])};
    source.scrollIntoView({block:'center',behavior:'instant'});
    await shot('citation-withdrawn');
    one('[aria-label="展开输出"]',runtime()).click();
    const expanded=await wait(()=>one('dialog.workflow-agent-run-dialog[open]'),'缺少可核对的历史输出');
    const body=one('pre',expanded);
    qa.retired.expanded=body.textContent.includes(excerpt);
    body.scrollTop=body.scrollHeight;
    await shot('withdrawn-output');
    click(expanded,'关闭');
  }
  async function isolate(flow,oldRun){
    const owner=AnalysisMode.capture(), newcomer=await api('memory/access','POST',{});
    try{
      await useMemoryKey(newcomer.key,{owner:newcomer.owner});
      await DesktopWorkbench.setMode('focus');await directory();
      let error;
      try{await get(path(flow)+'/'+oldRun.id);}catch(e){error=e;}
      check(!AnalysisMode.sameOwner(owner)&&[403,404].includes(error?.status)&&!item(flow.name)&&
        !ui('messages').textContent.includes('合成回执'),'切换身份后看不到旧流程、消息或历史接口数据');
      await shot('identity-isolated');
    }finally{
      await useMemoryKey(owner.key);
      await DesktopWorkbench.setMode('focus');
    }
    await chat(flow);
    await wait(()=>latest()&&displayed(latest(),oldRun.reply,question),'切回原身份后对话记录丢失');
  }
  (async()=>{
    await wait(()=>memoryKey&&window.WorkflowChat&&$('workflow-canvas-nav'),'工作台未初始化');
    await DesktopWorkbench.setMode('focus');
    applyTheme('light',false);
    if(!state){
      const {items}=await get('knowledge/libraries');
      const libraries=['技术知识问答与文档解读','研究资料'].map(name=>items.find(row=>row.name===name)?.id);
      assert(libraries.every(Boolean)&&libraries[0]!==libraries[1],'未找到两座独立的合成库');
      const supplier=await api('models','POST',{name:'回环核对引用',model:'knowledge-loopback',provider:'openai_compatible',
        api_key:'test-only',base_url:'http://127.0.0.1:19785/v1',input_usd_per_million:0,output_usd_per_million:0});
      await refreshConsole();
      const classic=await save(false,libraries.slice(0,1),supplier.id);
      const first=await run(classic,question,[A],0,0);
      await shot('classic-reply');
      await reopen(classic,first,A,'classic-source');
      const multi=await save(true,libraries,supplier.id);
      const second=await run(multi,question,[A,B],0,0);
      check(eq(projection(first.hits),projection(second.hits.slice(0,1))),'同题两库检索保留经典检索中的同一份来源');
      sessionStorage.setItem(marker,JSON.stringify({classic,first,multi,second,checks:qa.checks,rounds:qa.rounds}));
      qa.stage='reload';return;
    }
    const {classic,first,multi,second}=state;
    await reopen(multi,second,B,'multi-replay');
    await run(multi,question,[A,B],1,0);
    await noHits(multi,await run(multi,empty,[],0,2),'multi-no-hits');
    await rejectAccess(multi);
    await withdraw(multi,second);
    applyTheme('dark',false);
    const next=await run(multi,question,[A],1,2);
    check(eq(projection(next.hits),projection(first.hits)),'撤回来源及依赖它的历史回复不进入新一轮模型请求');
    await reopen(multi,next,A,'after-retirement');
    await isolate(classic,first);
    await run(classic,question,[A],1,0);
    await noHits(classic,await run(classic,empty,[],0,2),'classic-no-hits');
    await rejectAccess(classic);
    check((await rows(classic)).length===3&&(await rows(multi)).length===4,'两类对话保持独立，刷新回放与无权尝试不新增执行');
    (!qa.retired.panel&&!qa.retired.event&&!qa.retired.expanded?qa.checks:qa.gaps).push('撤回文档正文不通过历史节点输出、展开视图或事件回显');
    assert(!qa.gaps.length,qa.gaps.join('；'));
    sessionStorage.removeItem(marker);
    qa.stage='passed';
  })().catch(error=>Object.assign(qa,{phase:qa.stage,stage:'failed',error:error.message,stack:error.stack}));
  return '同题检索验收中';
})()
