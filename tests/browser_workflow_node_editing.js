/* gstack /browse。只延后已完成任务的响应，模型回环和服务端执行均为真实请求。 */
(() => {
  if(location.origin!=='http://127.0.0.1:19780')throw Error('仅供本机节点编辑夹具');
  const qa=window.workflowEditingQA={stage:'starting',checks:[],gaps:[],drafts:0};
  const assert=(ok,label)=>{if(!ok)throw Error(label);};
  const check=(ok,label)=>(ok?qa.checks:qa.gaps).push(label);
  const one=(selector,host=document)=>host.querySelector(selector);
  const all=(selector,host=document)=>[...host.querySelectorAll(selector)];
  const wait=async(get,label)=>{
    for(let i=0;i<250;i++){
      const value=get();if(value)return value;
      await new Promise(resolve=>setTimeout(resolve,60));
    }
    throw Error(label);
  };
  async function stage(name){
    qa.stage=name;
    await wait(()=>window.workflowEditingContinue===name,'截图或键盘事件未完成 '+name);
  }
  const panel=()=>$('desktop-node-config');
  const field=key=>one('[data-config-key="'+key+'"]',panel());
  const at=path=>one('[data-field-path="'+path+'"]',panel());
  const card=id=>one('[data-workflow-node="'+id+'"]');
  const snap=()=>DesktopWorkbench.canvasSnapshot();
  const saved=id=>snap().graph.nodes.find(node=>node.id===id).data.config;
  const draft=id=>snap().edits.find(([key])=>key===id)?.[1]?.config;
  const message=()=>field('messages');
  const schema=()=>field('schema');
  function reveal(item){
    assert(item,'缺少可交互控件');
    for(let group=item.closest('details');group;group=group.parentElement.closest('details')){
      if(!group.open)one('summary',group).click();
    }
    item.scrollIntoView({block:'center',behavior:'instant'});
    assert(item.checkVisibility()&&!item.disabled,'控件不可用 '+(item.ariaLabel||item.textContent.slice(0,30)));
    return item;
  }
  const button=(host,label)=>all('button',host).find(el=>el.textContent.trim()===label&&!el.hidden);
  const click=(host,label)=>reveal(button(host,label)).click();
  function set(item,value){
    reveal(item);item.value=value;
    assert(item.value===value,'表单拒绝输入');
    item.dispatchEvent(new Event('input',{bubbles:true}));
  }
  function select(id){
    card(id).click();
    assert($('desktop-workflow-inspector').dataset.node===id&&panel().checkVisibility(),'节点切换失败 '+id);
  }
  async function validate(){
    click($('desktop-focus'),'校验流程');
    return wait(()=>one('dialog.workflow-issues[open]'),'校验没有返回');
  }
  async function valid(){
    const dialog=await validate();
    assert(dialog.textContent.includes('校验通过'),'样本图未通过校验 '+dialog.textContent);
    click(dialog,'关闭');
  }
  const twin='同名研究';
  let supplier, other;
  async function importGraph(){
    await DesktopWorkbench.setMode('focus');
    supplier=await api('models','POST',{name:'回环审阅',model:'editor-model',provider:'openai_compatible',
      api_key:'test-only',base_url:'http://127.0.0.1:19781/v1',input_usd_per_million:0,output_usd_per_million:0,
      supported_parameters:['temperature','top_p','max_tokens','response_format']});
    other=await api('models','POST',{name:'另一模型',model:'editor-alternate',provider:'mock'});
    await refreshConsole();
    $('workflow-canvas-nav').click();
    await wait(()=>$('wfcat-new')?.checkVisibility(),'目录未打开');
    $('wfcat-new').click();
    const node=(id,type,label,x,y,config)=>({id,position:{x,y},data:{type,label,config}});
    const model=(id,segment,y)=>node(id,'llm',twin,300,y,{format:'json',model:supplier.id,
      messages:[{role:'user',mode:'plain',content:segment+'段核对 {{entry.message}}'}],
      fields:[{name:'rating',type:'text',required:true}]});
    const graph={version:2,mode:'custom',nodes:[
      node('entry','input','资料',30,180,{fields:[{name:'ticker',type:'text',label:'证券代码',required:true}]}),
      model('alpha','甲',85),model('beta','乙',300),
      node('target','output','比较',610,200,{format:'json',fields:[
        {name:'first',source:'alpha.rating',type:'text',required:true},
        {name:'second',source:'alpha.rating',type:'text',required:true},
        {name:'stock',source:'entry.ticker',type:'text',required:true}]})
    ],edges:[{source:'entry',target:'alpha'},{source:'alpha',target:'beta'},{source:'beta',target:'target'}]};
    const transfer=new DataTransfer();
    transfer.items.add(new File([JSON.stringify(graph)],'同名核验.json',{type:'application/json'}));
    const input=$('desktop-workflow-file');
    input.files=transfer.files;input.dispatchEvent(new Event('change',{bubbles:true}));
    await wait(()=>card('target'),'同名图无法导入');
    one('[data-viewport-action=fit]',$('desktop-focus')).click();
  }
  async function references(){
    select('target');
    const from=at('fields.1.source');
    reveal(from).click();
    const popup=one('.workflow-knowledge-popup:popover-open');
    const search=one('[aria-label="搜索变量"]',popup);
    set(search,'rating');
    for(const id of ['alpha','beta']){
      assert(one('[data-ref="'+id+'.rating"]',popup),'缺少同名来源 '+id);
      check(popup.textContent.includes(twin+'（'+id+'）'),'选择器区分同名节点 '+id);
    }
    await stage('twin-picker');
    set(search,'beta.rating');
    check(all('[data-ref]',popup).length===1&&one('[data-ref="beta.rating"]',popup),'按完整路径精确搜索同名字段');
    reveal(one('[data-ref="beta.rating"]',popup)).click();
    click(panel(),'保存节点');
    const bindings=()=>saved('target').fields.map(item=>item.source).join(',');
    assert(bindings()==='alpha.rating,beta.rating,entry.ticker','同名字段绑定混淆');
    await valid();
    select('entry');
    set(at('fields.0.name'),'stock_code');
    const confirm=window.confirm, warnings=[];
    window.confirm=message=>{warnings.push(message);return true;};
    try{click(panel(),'保存节点');}finally{window.confirm=confirm;}
    check(warnings.length===1&&warnings[0].includes('entry.ticker')&&warnings[0].includes('比较'),
      '入口改名仅提示受影响的输出来源');
    const issues=await validate();
    const issue=all('.desktop-flow-issue',issues).find(el=>el.textContent.includes('entry.ticker'));
    assert(issue,'没有定位失效的入口字段');
    issue.click();
    await wait(()=>at('fields.2.source'),'未切换到输出来源');
    const broken=at('fields.2.source');
    check(document.activeElement===broken&&broken.getAttribute('aria-invalid')==='true'&&
      !at('fields.1.source').hasAttribute('aria-invalid'),'校验定位到第三行来源且同名字段仍有效');
    await stage('source-location');
    reveal(broken).click();
    reveal(one('.workflow-knowledge-popup:popover-open [data-ref="entry.stock_code"]')).click();
    click(panel(),'保存节点');await valid();
    check(bindings()==='alpha.rating,beta.rating,entry.stock_code','修复不改动两条同名来源');
  }
  async function runTwins(){
    click($('desktop-focus'),'运行流程');
    const form=await wait(()=>one('[data-workflow-run-form][open] form'),'未打开同名图运行表单');
    set(form.elements.message,'同名来源核验');set(form.elements.stock_code,'SYN.A');
    let id;
    const raw=window.fetch;
    window.fetch=async(url,options)=>{
      const response=await raw(url,options);
      if(url==='/api/tasks'&&options?.method==='POST')id=(await response.clone().json()).id;
      return response;
    };
    try{
      click(form,'开始运行');
      await wait(()=>id&&card('target')?.dataset.status==='completed','同名图执行失败');
    }finally{window.fetch=raw;}
    card('target').click();
    const detail=$('desktop-node-runtime');
    await wait(()=>detail.dataset.node==='target'&&detail.textContent.includes('删除此运行记录'),'运行未结束');
    const get=path=>api('tasks/'+id+path,'GET',undefined,undefined,AnalysisMode.capture());
    const result=await get(''),{events}=await get('/events?after=0');
    const input=events.find(e=>e.kind==='step'&&e.step==='target'&&e.input_summary)?.input_summary;
    const out=result.artifacts[0].parts[0].data.workflow_outputs[0].value;
    check(result.status.state==='completed'&&input['alpha.rating']==='结论甲'&&input['beta.rating']==='结论乙'&&
      out.first==='结论甲'&&out.second==='结论乙'&&out.stock==='SYN.A'&&
      ['结论甲','结论乙','SYN.A'].every(text=>detail.textContent.includes(text)),
      '同名节点返回不同值，输出节点实收值、运行详情和最终结果对应');
    await stage('twin-output');
    one('[data-workflow-surface=edit]').click();
  }
  async function disabled(){
    select('beta');
    set(field('model'),other.id);
    set(message(),'乙段模型停用前的未提交内容');
    const enabled=profiles.find(item=>item.id===other.id);
    try{
      await api('models/'+other.id,'PUT',{...enabled,enabled:false});await refreshConsole();
      check(field('model').value===other.id&&field('model').getAttribute('aria-invalid')==='true'&&
        panel().textContent.includes('模型已停用')&&message().value==='乙段模型停用前的未提交内容',
        '编辑期间停用模型保留绑定、错误和未应用消息');
      await stage('disabled-draft');
    }finally{
      await api('models/'+other.id,'PUT',enabled);await refreshConsole();
    }
    check(field('model').value===other.id&&!field('model').hasAttribute('aria-invalid')&&
      message().value==='乙段模型停用前的未提交内容','模型恢复后提示清除且编辑保留');
    select('alpha');
    check(field('model').value===supplier.id&&message().value.startsWith('甲段'),'同名节点模型与消息隔离');
  }
  const selected=(item,left,right,direction)=>document.activeElement===item&&item.selectionStart===left&&
    item.selectionEnd===right&&item.selectionDirection===direction;
  async function editor(kind,item,open,label){
    const original=item.value;
    reveal(item).focus();item.setSelectionRange(1,4,'backward');
    const expand=()=>{
      open();
      const dialog=one('dialog[aria-label="'+label+'"][open]');
      assert(dialog,'没有打开 '+label);
      return [dialog,one('textarea',dialog)];
    };
    const [cancel,copy]=expand();
    check(selected(copy,1,4,'backward'),label+'保留原选区和方向');
    set(copy,'取消的临时文字');
    await stage('escape-'+kind);
    await wait(()=>!cancel.isConnected,'Escape 未关闭 '+label);
    check(item.value===original&&selected(item,1,4,'backward'),label+'按 Escape 放弃改动并恢复焦点、选区');
    const [confirm,large]=expand();
    const edited=kind==='message'?'甲段待审 {{entry.message}}':'{"type":"object","description":"甲段结构"}';
    set(large,edited);large.focus();large.setSelectionRange(2,5,'forward');
    click(confirm,'应用');
    await wait(()=>!confirm.isConnected,'未应用 '+label);
    check(item.value===edited&&selected(item,2,5,'forward'),label+'应用改动并恢复新选区');
  }
  // 在客户端扣住来自真实任务的完成回执。所有后续断言都等到调用方结束处理。
  async function hold(run,kind,during){
    const raw=window.fetch;
    let id,finished,release;
    const gate=new Promise(resolve=>{release=resolve;});
    window.fetch=async(url,options={})=>{
      const create=url==='/api/tasks'&&options.method==='POST';
      if(create){
        const payload=JSON.parse(options.body), graph=payload.workflow.graph;
        assert(payload.workflow.mode==='custom'&&graph.nodes.length===3&&graph.nodes[1].data.config.model===supplier.id&&
          graph.nodes[1].data.config.format===kind,'生成任务混入其他节点或使用错误模型');
      }
      const response=await raw(url,options);
      if(create||id&&url==='/api/tasks/'+id){
        const task=await response.clone().json();
        if(create)id=task.id;
        if(!finished&&task.status?.state==='completed'){
          finished=task;await gate;
        }
      }
      return response;
    };
    try{
      reveal(run).click();
      await wait(()=>finished||!run.disabled,'生成任务超时');
      const value=finished?.artifacts?.[0]?.parts?.[0]?.data?.workflow_outputs?.[0]?.value;
      assert(kind==='json'?value?.properties?.market_state:value==='来自回环服务的旧版提示词','没有取得回环模型实际生成内容');
      qa.drafts++;
      await during(value);
    }finally{
      window.fetch=raw;release();
      await wait(()=>!run.disabled,'生成按钮未恢复');
    }
  }
  const openPrompt=()=>{
    reveal(one('[aria-label="优化提示词"]',message().closest('.workflow-llm-message-field'))).click();
    const dialog=one('dialog.workflow-llm-prompt-preview[open]');
    assert(dialog,'未打开提示词对比');
    const [source,result]=all('textarea',dialog);
    return {dialog,source,result,run:button(dialog,'生成')};
  };
  async function generation(){
    await editor('message',message(),()=>reveal(one('[aria-label="展开编辑"]',panel())).click(),'展开编辑消息内容');
    set(schema(),'{"type":"object"}');
    await editor('schema',schema(),()=>click(panel(),'展开 Schema'),'展开编辑 JSON Schema');
    const fresh='{"type":"object","description":"保留手工新结构"}';
    set(one('[data-schema-prompt]',panel()),'要求最新市场状态');
    const confirm=window.confirm,warnings=[];
    window.confirm=value=>{warnings.push(value);return false;};
    try{
      await hold(button(panel(),'由模型生成草稿'),'json',()=>set(schema(),fresh));
      check(!warnings.length&&schema().value===fresh&&draft('alpha').schemaRaw===fresh,
        '模型生成期间手改 Schema 不会被旧回执替换或打断');
      await stage('edited-schema');
    }finally{window.confirm=confirm;}
    const prompt=openPrompt();
    await hold(prompt.run,'text',()=>{
      set(prompt.source,'已替换的研究问题');set(prompt.result,'我正在手动修改预览');
    });
    check(prompt.result.value==='我正在手动修改预览'&&!button(prompt.dialog,'应用').disabled,
      '手动编辑提示词预览优先于晚到的模型结果');
    await stage('edited-prompt');
    click(prompt.dialog,'应用');
    await wait(()=>!prompt.dialog.isConnected,'未应用手工提示词');
    check(message().value==='我正在手动修改预览','仅手动预览写入当前消息');
    const replaced=openPrompt();
    await hold(replaced.run,'text',()=>set(replaced.source,'变化后的目标'));
    check(!replaced.result.value&&button(replaced.dialog,'应用').disabled,
      '修改提示词需求会作废正在生成的旧结果');
    click(replaced.dialog,'取消');await wait(()=>!replaced.dialog.isConnected,'旧预览未关闭');
    const pending=openPrompt();
    await hold(pending.run,'text',async()=>{
      await stage('escape-prompt');
      await wait(()=>!pending.dialog.isConnected,'Esc 未关闭生成预览');
      for(let i=0;i<4;i++){
        select('beta');set(message(),'乙段独立编辑 '+i);
        select('alpha');set(message(),'甲段独立编辑 '+i);
      }
      select('beta');
    });
    check(message().value==='乙段独立编辑 3'&&!one('.workflow-llm-prompt-preview[open]')&&
      draft('alpha').messages[0].content==='甲段独立编辑 3'&&draft('beta').messages[0].content==='乙段独立编辑 3',
      '生成响应晚于 Esc 与快速切换时不影响同名节点');
    select('alpha');
    check(schema().value===fresh&&message().value==='甲段独立编辑 3','快速切换后保留当前节点的 Schema 和消息');
  }
  async function switchScope(){
    const hasDialog=()=>one('dialog.workflow-llm-prompt-preview[open],dialog.workflow-run-dialog[open]');
    const restore=async()=>{
      await DesktopWorkbench.setMode('focus');WorkflowChat.showCanvas();
      await wait(()=>card('alpha')?.checkVisibility(),'切回专业画布丢失节点');
      select('alpha');
      check(message().value==='甲段独立编辑 3'&&draft('beta').messages[0].content==='乙段独立编辑 3',
        '切回原画布保留两份独立表单');
    };
    const mode=openPrompt();
    await hold(mode.run,'text',async()=>{
      await DesktopWorkbench.setMode('hall');
      await wait(()=>AnalysisMode.active()==='standard','无法切回普通模式');
      check(!hasDialog()&&!JSON.stringify(AnalysisMode.read('workflow-draft.blank','standard')||'').includes('独立编辑'),
        '普通模式没有专业弹窗或表单');
    });
    check(!mode.result.value&&!hasDialog(),'普通模式忽略旧提示词回执');
    await restore();
    const owner=AnalysisMode.capture(), newcomer=await api('memory/access','POST',{});
    const identity=openPrompt();
    try{
      await hold(identity.run,'text',async()=>{
        await useMemoryKey(newcomer.key,{owner:newcomer.owner});
        await DesktopWorkbench.setMode('focus');WorkflowChat.showCanvas();
        assert(!AnalysisMode.sameOwner(owner),'身份未切换');
        check(!hasDialog()&&!card('alpha')&&!JSON.stringify(snap().edits).includes('独立编辑'),
          '新身份没有旧节点或弹窗');
      });
      check(!identity.result.value&&!hasDialog()&&!card('beta'),'新身份忽略旧提示词回执');
    }finally{
      await useMemoryKey(owner.key);
    }
    await restore();
    await stage('owner-restored');
  }
  async function revisionRace(){
    const base='workflows/definitions', scope=AnalysisMode.capture();
    const request=(path,method='GET',body)=>api(base+path,method,body,undefined,scope);
    const initial=structuredClone(snap().graph);
    // 同版本的未命名草稿运行也会进入唯一匹配的流程历史。让本样本有独立的输出契约。
    initial.nodes.find(row=>row.id==='target').data.config.fields.push({
      name:'question',source:'entry.message',type:'text',required:true});
    const name='同名节点版本验收';
    const first=await request('','POST',{name,graph:initial});
    const path='/'+first.id;
    const use=async item=>{
      assert(DesktopWorkbench.useDefinition(item),'未切换到指定版本');
      WorkflowChat.showCanvas();$('workflow-node-config-tab').click();select('alpha');
      await wait(()=>snap().definition?.revision===item.revision&&message()?.isConnected,'未打开指定版本');
    };
    async function run(item,symbol){
      const receipt=await request(path+'/runs','POST',{revision:item.revision,message:'同名来源核验',key:crypto.randomUUID(),
        conversation:false,parameters:{stock_code:symbol}});
      for(let i=0;i<120;i++){
        const {task}=await request(path+'/runs/'+receipt.id);
        if(task.status.state==='completed'){
          const result=task.artifacts[0].parts[0].data.workflow_outputs[0].value;
          assert(task.metadata.workflow.flow.revision===item.revision&&result.stock===symbol&&result.question==='同名来源核验'&&
            result.first===(symbol==='OLD.SYN'?'结论甲':'第二版结论甲')&&result.second==='结论乙','版本或标的与提交不符');
          return task.id;
        }
        assert(task.status.state!=='failed','版本任务执行失败 '+(task.metadata?.error?.message||task.status.state));
        await new Promise(resolve=>setTimeout(resolve,65));
      }
      throw Error('版本任务超时');
    }
    await use(first);
    assert((await request(path+'/runs')).items.length===0,'版本测试误用了先前草稿的历史');
    const prior=await run(first,'OLD.SYN');
    const next=structuredClone(initial);
    next.nodes.find(row=>row.id==='alpha').data.config.messages[0].content+=' · 第二版本';
    const second=await request(path,'PUT',{name,graph:next,base_revision:first.revision});
    assert(second.id===first.id&&second.revision!==first.revision,'没有产生两个独立版本');
    const prompt=openPrompt();
    await hold(prompt.run,'text',async()=>{
      await use(second);
      check(!prompt.dialog.open&&message().value.endsWith('第二版本'),'换版本后关闭旧提示词窗口，显示同名节点的新配置');
      qa.versionGeometry=checkWorkflowGeometry('切换到新版本立即选中节点',{fit:true});
    });
    check(!prompt.result.value&&!draft('alpha')&&message().value.endsWith('第二版本'),'迟到的旧版本生成结果未写入新配置');
    if(prompt.dialog.open)prompt.dialog.close();
    const runtime=()=>$('desktop-node-runtime');
    $('workflow-node-runtime-tab').click();
    await wait(()=>runtime().textContent.includes(first.revision),'没有读到同流程上个版本的结果');
    check(one('[data-previous-revision]',runtime())?.textContent.includes(first.revision.slice(0,8)),
      '同名节点上次运行明确标识来自旧版本');
    await stage('previous-version');
    await use(first);
    const raw=window.fetch;
    let ready,release,returned=false;
    const gate=new Promise(resolve=>{release=resolve;});
    window.fetch=async(url,options)=>{
      const resp=await raw(url,options);
      if(!ready&&String(url).includes(base+path+'/runs?node=alpha')){
        ready=await resp.clone().json();
        await gate;returned=true;
      }
      return resp;
    };
    let current;
    try{
      $('workflow-node-runtime-tab').click();
      await wait(()=>ready?.items[0]?.id===prior,'未扣住旧版本回执');
      current=await run(second,'NEW.SYN');
      await use(second);
      $('workflow-node-runtime-tab').click();
      await wait(()=>runtime().textContent.includes(second.revision),'新版本最近运行未更新');
    }finally{window.fetch=raw;release();}
    await wait(()=>returned,'旧版查询没有返回');
    await new Promise(requestAnimationFrame);
    check(!runtime().textContent.includes(first.revision)&&runtime().textContent.includes(second.revision)&&
      !one('[data-previous-revision]',runtime()),'先返回新版本后再返回旧查询，结果没有倒退');
    const receipts=await request(path+'/runs');
    check(receipts.items.length===2&&receipts.items.some(r=>r.id===prior)&&receipts.items.some(r=>r.id===current),
      '两个版本各一次整图运行，切换和回看没有重复提交');
    qa.revisions=[{id:prior,revision:first.revision},{id:current,revision:second.revision}];
    await stage('current-version');
  }
  (async()=>{
    await wait(()=>memoryKey&&window.WorkflowChat&&$('workflow-canvas-nav'),'控制台未初始化');
    await importGraph();await references();await runTwins();await disabled();
    await generation();await switchScope();
    assert(qa.drafts===6,'未完整观察六次生成回执');
    await revisionRace();
    assert(qa.drafts===7,'缺少换版本时的生成回执');
    assert(!qa.gaps.length,qa.gaps.join('、'));
    qa.stage='passed';
  })().catch(error=>Object.assign(qa,{phase:qa.stage,stage:'failed',error:error.message,stack:error.stack}));
  return '节点编辑验收中';
})()
