/* gstack /browse · 仅使用本次夹具上传的合成文件、本机 MockTransport 和 stdio 演示工具。 */
(() => {
  if(location.origin!=='http://127.0.0.1:20434')throw Error('仅供一次性来源验收夹具');
  const marker='workflow-node-sources-reload', prior=JSON.parse(sessionStorage.getItem(marker)||'null');
  const qa=window.workflowNodeSourcesQA={stage:'starting',checks:prior?.checks||[],runs:prior?.runs||[]};
  const one=(selector,host=document)=>host.querySelector(selector);
  const all=(selector,host=document)=>[...host.querySelectorAll(selector)];
  const panel=()=>$('desktop-node-config'),runtime=()=>$('desktop-node-runtime');
  const snap=()=>DesktopWorkbench.canvasSnapshot();
  const config=(id,graph=snap().graph)=>graph.nodes.find(node=>node.id===id).data.config;
  const card=id=>one('[data-workflow-node="'+id+'"]');
  const button=(host,label)=>all('button',host).find(el=>!el.disabled&&el.textContent.trim()===label);
  const control=(name,host=panel())=>all('label',host).find(label=>[...label.childNodes].some(child=>
    child.nodeType===Node.TEXT_NODE&&child.textContent.trim()===name))?.querySelector('input,select,textarea');
  const catalog=name=>all('.wfcat-card').find(el=>one('h3',el)?.textContent===name&&el.checkVisibility());
  const path=flow=>'workflows/definitions/'+flow.id+'/runs';
  const get=endpoint=>api(endpoint,'GET',undefined,undefined,{...AnalysisMode.capture(),mode:'professional'});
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
    await wait(()=>window.workflowNodeSourcesContinue===name,'截图未完成 '+name);
  }
  function reveal(el){
    assert(el,'找不到控件');
    for(let group=el.closest('details');group;group=group.parentElement.closest('details')){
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
  const field=(name,type,source)=>({name,type,required:true,...(source?{source}:{})});
  const code=(program,bindings,fields)=>({program,bindings:Object.entries(bindings).map(([name,source])=>({name,source})),fields});
  const byKey=(key,host=panel())=>one('[data-config-key="'+key+'"]',host);
  const attr=(name,host=panel())=>one('[aria-label="'+name+'"]',host);
  const scope=()=>({...AnalysisMode.capture(),mode:'professional',knowledgeScope:'local',knowledgeLibrary:'default'});
  const knowledge=(url='',method='GET')=>api('knowledge/documents'+url,method,method==='GET'?undefined:{},undefined,scope());
  const samples=[
    ['source-minus.txt','{"change":-1.25,"verified":false}'],
    ['source-zero.txt','{"change":0,"verified":false}'],
    ['source-type.txt','{"change":false,"verified":true}'],
    ['source-missing.txt','{"verified":true}'],
    ['source-empty.txt','']
  ];
  let docs=[];
  function safe(value){
    const text=typeof value==='string'?value:JSON.stringify(value);
    return !docs.some(item=>text.includes(item.id))&&!text.includes('fixture-credential-marker');
  }
  async function upload(){
    ConsoleNavigation.navigate('knowledge');
    await wait(()=>$('knowledge-open-card')?.checkVisibility(),'未打开默认知识库');
    if($('knowledge-scope').value!=='local')set($('knowledge-scope'),'local');
    $('knowledge-open-card').click();
    await wait(()=>$('knowledge-documents-add')?.checkVisibility(),'知识库文档页未打开');
    $('knowledge-documents-add').click();
    const wizard=one('.knowledge-create-main'), input=await wait(()=>$('knowledge-create-file'),'没有上传入口');
    const transfer=new DataTransfer();
    for(const [filename,body] of samples)transfer.items.add(new File([body],filename,{type:'text/plain'}));
    input.files=transfer.files;input.dispatchEvent(new Event('change',{bubbles:true}));
    await wait(()=>button(wizard,'开始导入'),'未进入分段确认页');click(wizard,'开始导入');
    await wait(()=>all('.knowledge-import-row .tag',wizard).filter(tag=>tag.textContent==='可检索').length===4,'有效文件未处理完成');
    check(wizard.innerText.includes('文件为空'),'空文件在导入时拒绝，其余四个合成文件可检索');
    await shot('uploaded');click(wizard,'查看文档列表');
    await wait(()=>$('knowledge-documents-add').checkVisibility(),'未回到文档页');
    const {items}=await knowledge();
    docs=samples.slice(0,4).map(([filename])=>items.find(row=>row.filename===filename&&row.status==='ready'));
    check(docs.every(Boolean)&&new Set(docs.map(row=>row.id)).size===4&&!items.some(row=>row.filename===samples[4][0]),
      '上传回执属于所选范围，四个独立文件已处理，空文件没有可用引用');
    await DesktopWorkbench.setMode('focus');
  }
  async function directory(){
    $('workflow-canvas-nav').click();await wait(()=>$('wfcat-new')?.checkVisibility(),'流程目录未打开');
  }
  async function create(graph){
    await directory();$('wfcat-new').click();
    await wait(()=>$('desktop-workflow-save')?.checkVisibility(),'新画布未打开');
    const file=$('desktop-workflow-file'),transfer=new DataTransfer();
    transfer.items.add(new File([JSON.stringify(graph)],'source-sample.json',{type:'application/json'}));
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
  function inspectConfig(id,stage){
    const cfg=config('extract');
    check(cfg.strategy==='json'&&cfg.diagnostics===true&&cfg.source===(id==='read'?'read.text':'encode.output')&&
      !['model','parameters','inference','instruction','memory_turns','vision'].some(name=>name in cfg),
      id+' '+stage+'保留文本来源与 JSON 策略，模型专用配置未带入');
    if(id==='read'){
      check(config(id).source==='start.report'&&config('bundle').source==='start.sources'&&config('bundle').mode==='list'&&
        cfg.fields.find(item=>item.name==='unit')?.default==='pct'&&config('convert').bindings[0].source==='extract.change',
        stage+'保留文件、文件列表、提取默认值和下游数值绑定');
    }else{
      const tool=config('lookup');
      check(config(id).target==='demo_QUOTES'&&config(id).source==='start.params'&&tool.binding.endsWith(':get_context')&&
        tool.contracts?.[tool.binding]&&tool.arguments.subject.source==='extract.symbol'&&safe(snap().graph),
        stage+'保留受控目标、对象来源、审核的工具契约和提取字段映射');
    }
  }
  async function save(id,name){
    inspectConfig(id,'保存节点后');
    click($('desktop-focus'),'校验流程');
    const dialog=await wait(()=>one('dialog.workflow-issues[open]'),'校验面板未打开');
    assert(!one('.desktop-flow-issue[data-severity=error]',dialog)&&dialog.textContent.includes('校验通过'),'校验未通过 '+dialog.textContent);
    click(dialog,'关闭');$('desktop-workflow-save').click();
    const form=await wait(()=>one('dialog.workflow-chat-dialog[open] form'),'保存弹窗没有打开');
    set(form.elements.name,name);click(form,'保存流程版本');
    await wait(()=>catalog(name)&&button(catalog(name),'在对话中使用')&&snap().definition?.revision,'未生成可运行版本');
    const {id:definition,revision}=snap().definition;
    return {id:definition,revision,name,node:id};
  }
  async function open(flow){
    if(!catalog(flow.name))await directory();
    (await wait(()=>catalog(flow.name),'目录找不到 '+flow.name)).click();
    await wait(()=>card('start')?.checkVisibility()&&snap().definition?.revision===flow.revision,'未打开保存版本');
    if($('workflow-node-library')?.checkVisibility())$('workflow-library-toggle').click();
    DesktopWorkbench.fitCanvas();
    inspectConfig(flow.node,prior?'刷新后':'目录重开后');
  }
  function pick(label,ref){
    reveal(attr('搜索'+label)).click();
    const popup=one('.workflow-knowledge-popup:popover-open');
    assert(popup,'变量选择器未打开 '+label);
    set(one('input',popup),ref.split('.').at(-1));
    const choice=one('[data-ref="'+ref+'"]',popup);
    assert(choice,'找不到可用的上游字段 '+ref);reveal(choice).click();
    assert(byKey('source').value===ref,'未应用引用 '+ref);
  }
  async function configureExtract(ref){
    await select('extract');
    const strategy=byKey('strategy'),instruction=byKey('instruction');
    set(strategy,'model');set(instruction,'只用于检查切换，不应提交');
    set(strategy,'json');
    check(!instruction.checkVisibility()&&!byKey('vision').checkVisibility(),'切换 JSON 隐藏模型指令与视觉设置');
    pick('来源文本',ref);
    if(ref==='read.text'){
      click(panel(),'＋ 添加参数');
      const editor=await wait(()=>one('dialog.workflow-request-dialog[open]'),'参数编辑未打开');
      set(control('变量名',editor),'unit');set(control('说明',editor),'数值单位');
      set(control('默认值（JSON，可留空）',editor),'"pct"');click(editor,'确认');
      assert(!editor.open,'默认值未接受');
    }
    if(!byKey('diagnostics').checked)reveal(byKey('diagnostics')).click();
    set(byKey('on_invalid'),'');
    await shot(ref==='read.text'?'document-extract':'http-extract');
    click(panel(),'保存节点');assert(config('extract').source===ref,'参数来源未保存 '+ref);
  }
  async function prepareDocuments(){
    const graph=chain(
      node('start','input','资料入口',20,{fields:[field('report','file'),field('sources','file_list')]}),
      node('read','document','读取单个文件',280,{source:'start.report'}),
      node('extract','extract','提取变动和核验状态',535,{source:'start.message',strategy:'json',
        fields:[field('change','number'),field('verified','boolean')]}),
      node('convert','code','计算基点',800,code("def main(change):\n    return {'points': change * 100}",
        {change:'extract.change'},[field('points','number')])),
      node('bundle','document','读取资料列表',1060,{source:'start.sources',mode:'list'}),
      node('names','template','记录文件顺序',1320,{mode:'jinja2',template:'{% for row in rows %}[{{ row.filename }}]{% endfor %}',
        bindings:[{name:'rows',source:'bundle.source'}]}),
      node('out','output','变动与来源',1570,{format:'json',fields:[field('basis_points','number','convert.points'),
        field('verified','boolean','extract.verified'),field('unit','text','extract.unit'),field('parsed','number','extract.__is_success'),
        field('names','text','names.output')]}));
    await create(graph);
    for(const [id,ref] of [['read','start.report'],['bundle','start.sources']]){
      await select(id);
      const options=all('option',byKey('source')).map(item=>item.value);
      check(options.includes(ref)&&!options.includes('start.message'),id+' 可选文件来源，普通文本不可用作新引用');
      pick('上游文件引用',ref);click(panel(),'保存节点');
      assert(config(id).source===ref,'文档来源未保存');
    }
    await configureExtract('read.text');
    const flow=await save('read','合成文档变动核对');await open(flow);return flow;
  }
  async function start(flow,label){
    await select(flow.node);click($('desktop-focus'),'运行流程');
    const form=await wait(()=>one('[data-workflow-run-form][open] form'),'运行表单未打开');
    set(form.elements.message,'合成验收 '+label);return form;
  }
  async function fileForm(flow,label,primary,members){
    const form=await start(flow,label);
    if(form.elements.knowledge.value!=='local')set(form.elements.knowledge,'local');
    const {report,sources}=form.elements;
    await wait(()=>!report.disabled&&all('option',report).some(el=>el.value===docs[primary].id&&!el.disabled),
      '已处理文件未出现在工作流中');
    set(report,docs[primary].id);reveal(sources);
    for(const option of sources.options)option.selected=members.some(i=>option.value===docs[i].id);
    sources.dispatchEvent(new Event('input',{bubbles:true}));sources.dispatchEvent(new Event('change',{bubbles:true}));
    const ids=Array.from(sources.selectedOptions,item=>item.value);
    assert(ids.length===members.length&&sources.multiple&&report.selectedOptions[0].textContent.includes(samples[primary][0]),
      '单文件或文件列表选项不符');
    return {form,parameters:{report:report.value,sources:ids}};
  }
  async function submit(flow,label,{form,parameters},failure){
    const before=await records(flow);
    click(form,'开始运行');
    await wait(()=>one('[data-workflow-surface=run][aria-pressed=true]')&&!form.closest('dialog')?.open,label+' 提交失败');
    await wait(()=>card('out')?.dataset.status==='completed'||one('[data-workflow-node][data-status=failed]'),label+' 未收到运行终态');
    await wait(()=>button(runtime(),'删除此运行记录'),label+' 画布未同步运行终态');
    const rows=await records(flow),id=rows[0]?.id;
    assert(id&&rows.length===before.length+1&&!before.some(row=>row.id===id)&&rows[0].version===flow.revision,
      label+' 未生成唯一的本次运行');
    const details=await get(path(flow)+'/'+id),logs=await events(id),{task}=details;
    const outputs=task.artifacts?.[0]?.parts?.[0]?.data?.workflow_outputs||[],output=outputs[0]?.value;
    const extraction=logs.find(e=>e.kind==='extraction');
    const failed=logs.find(e=>e.kind==='node_result'&&e.status==='failed');
    check(details.version===flow.revision&&task.metadata.workflow.flow.revision===flow.revision&&
      safe(logs)&&safe(outputs)&&!JSON.stringify(logs).includes('quotes.fixture.invalid'),label+' 版本一致，事件与结果不含文件标识或请求凭据');
    qa.runs.push({id,label,state:task.status.state,version:flow.revision.slice(0,8),failed:failed?.step,code:failed?.code,
      extracted:extraction?.extracted,invalid:extraction?.invalid,missing:extraction?.missing,defaulted:extraction?.defaulted,output});
    if(failure){
      check(task.status.state==='failed'&&failed?.step===failure&&!outputs.length&&!logs.some(e=>e.step==='out'),
        label+' 定位到 '+failure+'，未继续生成结果');
    }else assert(task.status.state==='completed'&&outputs.length===1&&outputs[0].node==='out',label+' 正式结果不完整');
    return {id,logs,output,parameters,extraction,failed};
  }
  async function report(output,stage){
    click(runtime(),'查看流程输出');
    const dialog=await wait(()=>one('dialog[aria-label="流程输出"][open]'),'未打开正式输出');
    const raw=one('.wfchat-output pre',dialog);
    check(raw&&safe(dialog.innerText)&&eq(JSON.parse(raw.textContent),output),stage+' 可见流程输出与正式回执一致');
    await shot(stage);click(dialog,'关闭');
  }
  async function inspect(id,labels,stage){
    card(id).click();$('workflow-node-runtime-tab').click();
    await wait(()=>runtime().dataset.node===id&&labels.every(text=>runtime().textContent.includes(text)),'节点明细缺少 '+labels.join('、'));
    const heading=all('h3,h4,summary,dt,dd',runtime()).find(el=>el.textContent.includes(labels[0]));
    if(heading)reveal(heading);
    check(safe(runtime().innerText),stage+' 节点明细不含文件标识或凭据');
    if(stage==='document-files')check(one('.workflow-document-receipt',runtime())?.innerText.includes('完整读取')&&
      runtime().innerText.includes('UTF-8'),'回看标注实际读取量、文本编码和截断结果');
    if(['http-failure','tool-result'].includes(stage)){
      const attempts=one('.workflow-tool-attempts',runtime());
      check(attempts?.innerText.includes(stage==='http-failure'?'失败':'已完成')&&!attempts.innerText.includes('执行中')&&
        all('dd',attempts).length===1,'一次调用对应一条终态，保留耗时和实际错误 · '+stage);
    }
    await shot(stage);
  }
  async function documentSuccess(flow,label,primary,members,points){
    const ready=await fileForm(flow,label,primary,members);
    if(primary===0)await shot('file-form');
    const run=await submit(flow,label,ready),{logs,output,parameters,extraction}=run;
    const info=id=>{
      const [name,body]=samples[docs.findIndex(row=>row.id===id)];return {name,bytes:new TextEncoder().encode(body).length};
    };
    const files=parameters.sources.map(info),names=files.map(file=>'['+file.name+']').join('');
    const doc=step=>logs.find(e=>e.kind==='workflow_document'&&e.step===step);
    check(doc('bundle')?.per_file_limit===Math.floor(12000/files.length)&&
      eq(doc('bundle').extracted_bytes,files.map(item=>item.bytes)),label+' 每份已解析字节数与分摊限额可回查');
    check(eq(doc('read')?.files,[info(parameters.report)])&&eq(doc('bundle')?.files,files)&&
      !logs.some(e=>['model','tool','mail'].includes(e.kind)),label+' 单文件及文件列表按选择顺序读取，名称与字节数一致');
    check(eq(extraction?.extracted,['change','verified'])&&eq(extraction?.defaulted,['unit'])&&
      eq(output,{basis_points:points,verified:false,unit:'pct',parsed:1,names}),label+' JSON 字段、默认值、布尔值、代码计算与模板合并的正式结果一致');
    return run;
  }
  async function verifyFileScope(flow){
    const {form}=await fileForm(flow,'切换资料范围',0,[0,1]);
    const {report,sources,knowledge}=form.elements;
    const ready=()=>!report.disabled&&!sources.disabled;
    const cleared=()=>!report.value&&!sources.selectedOptions.length;
    const includesLocal=field=>all('option',field).some(option=>docs.some(doc=>doc.id===option.value));
    set(knowledge,'private');await wait(ready,'切换私有资料后尚未加载');
    check(cleared()&&![report,sources].some(includesLocal),'切换私有资料，单文件和多选列表都移除本机资料');
    await shot('private-files');
    set(knowledge,'local');set(knowledge,'private');set(knowledge,'local');
    await wait(ready,'切回本机资料后尚未加载');
    check(cleared()&&[report,sources].every(includesLocal),'连续切换资料范围后显示本机可选项，原选择不自动恢复');
    click(form,'关闭');
  }
  async function retire(flow){
    const {form}=await fileForm(flow,'撤回前已选取',0,[0,1]),before=await records(flow);
    const url='/'+docs[0].id,doc=await knowledge(url);
    assert(doc.id===docs[0].id&&doc.filename===samples[0][0]&&doc.status==='ready','仅允许撤回本次夹具合成文件');
    const retired=await knowledge(url+'/retire','POST');
    assert(retired.id===doc.id&&retired.status==='retired','未撤回本次合成文档');
    click(form,'开始运行');
    const status=one('[role=status]',form);
    await wait(()=>button(form,'开始运行')&&status.textContent&&!status.textContent.includes('正在提交'),'未提示文件已失效');
    check(/无权|不可|失效|无法|权限|访问|文件|资料|文档|FORBIDDEN/.test(status.textContent)&&safe(status.textContent)&&
      eq(before.map(row=>row.id),(await records(flow)).map(row=>row.id)),'已选文档在提交前撤回，禁止提交，不新建任务');
    await shot('retired-blocked');
    const selected=form=>{
      const {report,sources}=form.elements;
      return !report.value&&[report,sources].every(field=>{
        const option=all('option',field).find(item=>item.value===doc.id);
        return option?.disabled&&!option.selected&&option.textContent.includes('已撤回')&&
          all('option',field).some(item=>item.value===docs[1].id&&!item.disabled);
      })&&eq(Array.from(sources.selectedOptions,item=>item.value),[docs[1].id]);
    };
    for(const pass of [1,2]){
      click(form,'刷新文件状态');
      await wait(()=>!form.elements.report.disabled&&!form.elements.sources.disabled,'刷新未结束');
      check(selected(form)&&(pass===1)===form.textContent.includes('原文件不可访问'),
        '刷新第 '+pass+' 次，已撤回项禁选，不复活，同时保留有效文件且只首次提示移除');
      if(pass===1)await shot('retired-refreshed');
    }
    click(form,'关闭');
    const reopened=await start(flow,'重新打开');
    await wait(()=>!reopened.elements.sources.disabled&&reopened.elements.sources.options.length,'重新打开未读取文件');
    check(selected(reopened)&&!reopened.textContent.includes('原文件不可访问'),'重新打开运行表单仍只保留有效资料，已撤回项不复活');
    click(reopened,'关闭');
  }
  async function documents(){
    const flow=await prepareDocuments();
    await verifyFileScope(flow);
    const first=await documentSuccess(flow,'负数和假值',0,[0,1],-125);
    await inspect('read',['提取记录','source-minus.txt'],'document-files');
    await inspect('extract',['字段提取','使用默认值','unit'],'extract-default');
    for(const [index,reason,label] of [[2,'invalid','布尔值误作数值'],[3,'missing','缺少数值字段']]){
      const run=await submit(flow,label,await fileForm(flow,label,index,[0,1]),'extract');
      check(run.failed.code==='WORKFLOW_VALUE'&&eq(run.extraction?.[reason],['change'])&&
        !run.logs.some(e=>['convert','bundle','names'].includes(e.step)),label+' 准确定位 change，计算、文件列表和模板均未执行');
      await inspect('extract',['字段提取',index===2?'校验失败':'待补齐','change'],'extract-'+reason);
    }
    await retire(flow);
    const last=await documentSuccess(flow,'修复后零值',1,[1,2],0);
    await inspect('out',['执行摘要','basis_points'],'zero-result');
    await report(last.output,'zero-output');
    check(eq(first.logs,await events(first.id)),'撤回来源和更正输入未篡改先前运行事件');
    return {flow,id:last.id,output:last.output,logs:last.logs,count:4};
  }
  async function configureTool(){
    await select('lookup');
    const binding=byKey('binding');
    const tool=await wait(()=>all('option',binding).find(el=>el.value.endsWith(':get_context')&&el.textContent.includes('备用资料')),
      '未读取备用资料工具');
    check(binding.selectedOptions[0].textContent.includes('授权已失效'),'旧工具授权已失效，仍可辨识原选择');
    set(byKey('timeout'),'12');
    click(panel(),'保存节点');
    check(binding.getAttribute('aria-invalid')==='true'&&document.activeElement===binding,'失效工具不能保存，定位到授权选项');
    await shot('expired-tool');
    set(binding,tool.value);
    const mode=byKey('arguments.subject'),group=one('[data-argument=subject]',panel());
    set(mode,'value');
    const literal=control('固定文本',group);
    set(literal,'Bearer fixture-credential-marker');
    click(panel(),'保存节点');
    const blocked=literal.getAttribute('aria-invalid')==='true'&&document.activeElement===literal&&
      literal.closest('label').textContent.includes('请在服务中配置凭据')&&safe(snap().graph);
    set(literal,'');
    check(blocked,'固定参数中的合成凭据阻止保存，标记具体输入项，未进入图配置');
    set(mode,'source');set(one('[data-reference]',group),'extract.symbol');
    const picker=control('从返回结构添加');
    for(const [index,path,name] of [[0,'subject','subject'],[1,'facts.0.id','evidence']]){
      const opt=all('option',picker).find(item=>item.textContent.startsWith(path+' '));
      assert(opt,'工具输出结构缺少 '+path);set(picker,opt.value);
      const variable=byKey('outputs.'+index);
      if(variable.value!==name)set(variable,name);
    }
    await shot('tool-mapping');click(panel(),'保存节点');
    check(eq(config('lookup').outputs,[{name:'subject',path:['subject'],type:'text'},
      {name:'evidence',path:['facts',0,'id'],type:'text'}]),'按工具返回结构选择主体字段及首项事实编号，数组序号为数值');
  }
  async function prepareServices(){
    const graph=chain(
      node('start','input','请求入口',20,{fields:[field('params','object')]}),
      node('request','http','合成报价请求',300,{target:'withdrawn-sample',timeout:3}),
      node('encode','template','将响应转为 JSON 文本',575,{mode:'jinja2',template:'{{ payload|workflow_json }}',
        bindings:[{name:'payload',source:'request.body'}]}),
      node('extract','extract','读取标识和数值',850,{source:'start.message',strategy:'json',
        fields:[field('symbol','text'),field('quote','number')]}),
      node('lookup','tool','查验合成资料',1125,{binding:'withdrawn:get_context',arguments:{}}),
      node('out','output','合并请求与工具结果',1400,{format:'json',fields:[
        field('symbol','text','extract.symbol'),field('price','number','extract.quote'),
        field('status','number','request.status_code'),field('subject','text','lookup.subject'),
        field('evidence','text','lookup.evidence')]}));
    await create(graph);await select('request');
    const target=await wait(()=>one('option[value=demo_QUOTES]',byKey('target'))?.parentElement,'未读取受控 HTTP 目标');
    check(target.selectedOptions[0].textContent.includes('授权失效'),'旧 HTTP 目标已失效，保留失效提示');
    set(byKey('timeout'),'4');
    click(panel(),'保存节点');
    check(target.getAttribute('aria-invalid')==='true'&&document.activeElement===target,'失效目标不允许保存，焦点停在目标选择器');
    await shot('expired-target');
    set(target,'demo_QUOTES');pick('参数对象（可留空）','start.params');click(panel(),'保存节点');
    assert(config('request').source==='start.params','参数对象未保存');
    await configureExtract('encode.output');await configureTool();
    const flow=await save('request','受控请求和只读工具核对');await open(flow);return flow;
  }
  async function services(){
    const flow=await prepareServices();
    async function run(label,params,failure){
      const form=await start(flow,label);
      set(form.elements.params,JSON.stringify(params));
      const receipt=await submit(flow,label,{form,parameters:{params}},failure);
      assert(!receipt.logs.some(e=>['mail','model'].includes(e.kind)),label+' 出现未配置的外部调用');
      return receipt;
    }
    const outage=await run('模拟服务不可用',{symbol:'FAIL'},'request');
    const calls=(receipt,step)=>receipt.logs.filter(e=>e.kind==='tool'&&e.step===step).map(e=>[e.transport,e.status]);
    const http=[['http','running'],['http','completed']],mcp=[['mcp','running'],['mcp','completed']];
    check(outage.failed.code==='WORKFLOW_HTTP_STATUS'&&eq(calls(outage,'request'),[['http','running'],['http','failed']])&&
      !outage.logs.some(e=>['encode','extract','lookup'].includes(e.step)),
      '受控请求返回 503，编码、提取、工具均未执行');
    await inspect('request',['执行摘要','503'],'http-failure');
    const empty=await run('响应缺少标识',{},'extract');
    check(eq(calls(empty,'request'),http)&&empty.failed.code==='WORKFLOW_VALUE'&&eq(empty.extraction?.missing,['symbol'])&&
      !empty.logs.some(e=>e.step==='lookup'),'响应成功但缺少标识，提取失败且未调用工具');
    const symbol='QA-SAMPLE';
    const last=await run('更正标识',{symbol});
    check(eq(last.output,{price:27,status:200,symbol,subject:symbol,evidence:'mcp-close'})&&
      eq(last.extraction.extracted,['symbol','quote'])&&eq(calls(last,'request'),http)&&eq(calls(last,'lookup'),mcp),
      '更正后 HTTP 响应经模板转成 JSON 文本，提取标识传入只读工具，正式结果含报价、状态码、主体和事实编号');
    await inspect('lookup',['工具调用','get_context'],'tool-result');
    await inspect('out',['执行摘要','mcp-close'],'services-result');
    await report(last.output,'services-output');
    return {flow,id:last.id,logs:last.logs,output:last.output,count:3};
  }
  async function replay({flow,id,logs,output,count}){
    await open(flow);await select(flow.node);$('workflow-node-runtime-tab').click();
    await wait(()=>runtime().dataset.node===flow.node&&button(runtime(),'查看此运行'),'刷新后缺少最近一次记录');
    click(runtime(),'查看此运行');
    await wait(()=>one('[data-workflow-surface=run][aria-pressed=true]')&&card('out')?.dataset.status==='completed'&&
      button(runtime(),'删除此运行记录'),'未打开只读历史');
    const rows=await records(flow),{task}=await get(path(flow)+'/'+id);
    check(rows.length===count&&rows[0].id===id&&eq(logs,await events(id))&&runtime().textContent.includes(flow.revision)&&
      eq(task.artifacts[0].parts[0].data.workflow_outputs[0].value,output),flow.name+' 刷新后回放原版本，明细与正式结果未变，未再次执行');
    await inspect('out',['执行摘要',Object.keys(output)[0]],flow.node+'-replay');
    await report(output,flow.node+'-replay-output');
  }
  async function verify(){
    await wait(()=>memoryKey&&window.WorkflowChat,'专业流程未初始化');
    applyTheme(prior?'dark':'light',false);
    if(prior){
      await DesktopWorkbench.setMode('focus');await replay(prior.files);await replay(prior.services);
      sessionStorage.removeItem(marker);qa.stage='completed';return;
    }
    await upload();
    const serviceRun=await services(),files=await documents();
    sessionStorage.setItem(marker,JSON.stringify({files,services:serviceRun,checks:qa.checks,runs:qa.runs}));
    qa.stage='reload';
  }
  verify().catch(error=>{
    const message=text=>safe(text||'')?text:'含敏感标识，已省略';
    Object.assign(qa,{phase:qa.stage,stage:'failed',message:message(error.message),stack:message(error.stack),
      status:message($('desktop-workflow-message')?.textContent),content:message((one('dialog[open]')||
        one('.knowledge-create-main:not([hidden])')||(runtime()?.checkVisibility()?runtime():panel()))?.innerText.slice(0,1100))});
  });
  return '验收文档与参数提取、受控请求与工具';
})()
