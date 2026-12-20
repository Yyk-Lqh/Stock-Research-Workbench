/* gstack /browse。仅导入五张未连线的卡片，回复、返回字段和连线均从画布配置。 */
(() => {
  if(location.origin!=='http://127.0.0.1:20431')throw Error('仅供本机隔离的回复与输出验收');
  const marker='workflow-returns-reload', saved=JSON.parse(sessionStorage.getItem(marker)||'null');
  const qa=window.workflowNodeReturnsQA={stage:'starting',checks:saved?.checks||[],runs:saved?.runs||[]};
  const title='双回复与结构化返回', defaultNote='尚未备注';
  const labels={start:'研究输入',ack:'接收回执',follow:'核对结果',snapshot:'当前数据',receipt:'汇总凭据'};
  const ack='收到 {{start.message}}', follow='分值 {{start.score}}\n已复核 {{start.reviewed}}';
  const summary='{{ack.value}}\n{{follow.value}}';
  const inputs=[
    {message:'合成记录甲',parameters:{score:0,reviewed:false}},
    {message:'合成记录乙',parameters:{score:7,reviewed:true,memo:'第二轮补记'}}
  ];
  const assert=(value,why)=>{if(!value)throw Error(why);};
  const check=(value,why)=>{assert(value,why);qa.checks.push(why);};
  const eq=(a,b)=>a===b||!!a&&!!b&&typeof a==='object'&&typeof b==='object'&&Array.isArray(a)===Array.isArray(b)&&
    Object.keys(a).length===Object.keys(b).length&&Object.keys(a).every(k=>Object.hasOwn(b,k)&&eq(a[k],b[k]));
  const one=(selector,host=document)=>host.querySelector(selector);
  const all=(selector,host=document)=>[...host.querySelectorAll(selector)];
  const panel=()=>$('desktop-node-config'), runtime=()=>$('desktop-node-runtime'), canvas=()=>$('desktop-workflow-canvas');
  const control=(label,host=panel())=>one('[aria-label="'+label+'"]',host);
  const button=(host,label)=>all('button',host).find(el=>el.textContent.trim()===label&&el.checkVisibility()&&!el.disabled);
  const card=id=>one('[data-workflow-node="'+id+'"]',canvas());
  const port=(id,side,key)=>one('.'+side+'[data-port="'+key+'"]',card(id));
  const snap=()=>DesktopWorkbench.canvasSnapshot(), graph=()=>snap().graph;
  const config=(id,doc=graph())=>doc.nodes.find(item=>item.id===id).data.config;
  const item=()=>all('.wfcat-card').find(row=>one('h3',row)?.textContent===title&&row.checkVisibility());
  const chat=id=>$('workflow-chat-'+id);
  const get=endpoint=>api(endpoint,'GET',undefined,undefined,{...AnalysisMode.capture(),mode:'professional'});
  const path=flow=>'workflows/definitions/'+flow.id+'/runs';
  const history=async flow=>(await get(path(flow))).items;
  const events=async id=>(await get('tasks/'+id+'/events?after=0')).events;
  async function wait(get,why){
    for(let i=0;i<285;i++){
      const value=get();if(value)return value;
      await new Promise(resolve=>setTimeout(resolve,60));
    }
    throw Error(why);
  }
  async function shot(name){
    qa.stage=name;
    await wait(()=>window.workflowNodeReturnsContinue===name,'等待截图超时 '+name);
  }
  function reveal(el){
    assert(el,'缺少控件');
    for(let box=el.parentElement.closest('details');box;box=box.parentElement.closest('details'))
      if(!box.open)one('summary',box).click();
    el.scrollIntoView({block:'nearest',behavior:'instant'});
    assert(el.checkVisibility()&&!el.disabled,'控件不可用 '+(el.ariaLabel||el.textContent));
    return el;
  }
  function press(host,label){
    const el=button(host,label);
    assert(el,'找不到按钮 '+label);reveal(el).click();
  }
  function set(el,value){
    reveal(el);el.value=value;
    assert(el.value===value,'控件拒绝输入 '+value);
    el.dispatchEvent(new Event('input',{bubbles:true}));
    if(el.tagName==='SELECT')el.dispatchEvent(new Event('change',{bubbles:true}));
  }
  function toggle(el,checked){
    if(reveal(el).checked!==checked)el.click();
    assert(el.checked===checked,'复选框未切换 '+el.ariaLabel);
  }
  async function directory(){
    $('workflow-canvas-nav').click();
    await wait(()=>$('wfcat-new')?.checkVisibility(),'无法打开目录');
  }
  async function edit(id){
    const surface=one('[data-workflow-surface=edit]');
    if(surface.ariaPressed!=='true')surface.click();
    card(id).click();$('workflow-node-config-tab').click();
    await wait(()=>$('desktop-workflow-inspector').dataset.node===id&&panel().checkVisibility(),'无法配置 '+labels[id]);
  }
  function fit(){
    if(!$('desktop-workflow-inspector').hidden)$('desktop-node-close').click();
    if(!$('workflow-node-library').hidden)$('workflow-library-toggle').click();
    one('[data-viewport-action=fit]',$('desktop-focus')).click();
  }
  function checkEditor(id,view){
    const pane=$('desktop-workflow-inspector').getBoundingClientRect(), board=canvas().getBoundingClientRect();
    const selected=card(id), rect=selected.getBoundingClientRect();
    check(selected.checkVisibility()&&rect.left>=board.left&&rect.right<pane.left&&
      rect.top>=board.top&&rect.bottom<=board.bottom&&selected.contains(document.elementFromPoint(rect.x+45,rect.y+18))&&
      view.scrollWidth<=view.clientWidth+1,'点击后自动避开侧栏且面板无横向溢出 · '+labels[id]+(view===runtime()?'回放':'编辑'));
  }
  async function seed(){
    await directory();
    $('wfcat-new').click();
    await wait(()=>$('desktop-workflow-save')?.checkVisibility(),'新建流程没有打开');
    const node=(id,type,x,y,config)=>({id,position:{x,y},data:{type,label:labels[id],config}});
    const fixture={version:2,mode:'custom',nodes:[
      node('start','input',25,270,{fields:[{name:'score',type:'number',required:true},
        {name:'reviewed',type:'boolean',required:true},{name:'memo',type:'text',required:false}]}),
      node('ack','answer',320,90,{template:''}),node('follow','answer',615,90,{template:''}),
      node('snapshot','output',910,270,{format:'json',fields:[]}),
      node('receipt','output',1205,270,{format:'json',fields:[]})
    ],edges:[]};
    const transfer=new DataTransfer(), file=$('desktop-workflow-file');
    transfer.items.add(new File([JSON.stringify(fixture)],title+'.json',{type:'application/json'}));
    file.files=transfer.files;file.dispatchEvent(new Event('change',{bubbles:true}));
    await wait(()=>card('receipt')?.checkVisibility(),'空卡片没有导入');
    fit();
    check(graph().edges.length===0&&!port('snapshot','out','value')&&!port('receipt','out','value'),
      '未打开继续开关时两个输出节点都是终点');
  }
  function point(port){
    const rect=port.getBoundingClientRect(), clientX=rect.left+rect.width/2, clientY=rect.top+rect.height/2;
    assert(port.checkVisibility()&&port.contains(document.elementFromPoint(clientX,clientY)),'端口被遮挡 '+port.dataset.port);
    return {clientX,clientY};
  }
  const linked=(doc,from,output,to,input)=>doc.edges.some(e=>e.source===from&&(e.output||'value')===output&&
    e.target===to&&(e.input||'value')===input);
  // 浏览器不会向脚本合成的指针授予捕获权。吸附、校验和落线均由画布的真实事件处理。
  function wire(from,output,to,input='value'){
    const start=port(from,'out',output), end=port(to,'in',input);
    const name=from+'.'+output+' → '+to+'.'+input;
    assert(start&&end,'找不到端口 '+name);
    const board=canvas(), capture=board.setPointerCapture, before=graph().edges.length;
    const move=(target,event,coords)=>target.dispatchEvent(new PointerEvent(event,{pointerId:57,pointerType:'mouse',
      button:0,bubbles:true,cancelable:true,...coords}));
    const a=point(start), b=point(end);
    board.setPointerCapture=()=>{};
    try{
      move(start,'pointerdown',a);move(board,'pointermove',b);
      const snapped=one('.desktop-flow-edge-preview.snapped',board);
      move(board,'pointerup',b);
      check(snapped&&graph().edges.length===before+1&&linked(graph(),from,output,to,input),'画布拖线 '+name);
    }finally{board.setPointerCapture=capture;}
  }
  function insertRefs(text,picker,template){
    assert(text&&picker,'缺少模板或插入上游变量控件');
    set(text,'');
    for(const part of template.split(/({{[\w.]+}})/).filter(Boolean)){
      if(part.startsWith('{{')){
        text.setSelectionRange(text.value.length,text.value.length);
        set(picker,part.slice(2,-2));
      }else set(text,text.value+part);
    }
    assert(text.value===template,'插入变量的光标位置或字段名错误');
  }
  async function answer(id,template){
    await edit(id);
    const text=one('textarea[data-config-key=template]',panel());
    const picker=all('select',panel()).find(select=>all('option',select).some(option=>option.value==='start.message'));
    insertRefs(text,picker,template);
    if(id==='follow')await shot('two-lines');
    press(panel(),'保存节点');
    check(config(id).template===template,labels[id]+'由上游变量菜单构建并应用');
  }
  const outputRows=()=>all('.workflow-review-row',panel()).filter(row=>control('输出变量名',row));
  function addField(name,mode,type,source,required=true){
    reveal(control('添加输出变量')).click();
    const row=outputRows().at(-1);
    set(control('输出变量名',row),name);
    const options=one('details[data-output-options]',row);
    assert(options,'命名输出缺少字段选项');
    if(!options.open)one('summary',options).click();
    const method=control('输出来源方式',row);
    if(method.value!==mode)set(method,mode);
    const kind=control('输出字段类型',row);
    if(mode==='variable'){
      reveal(control('选择输出变量来源',row)).click();
      const choice=one('.workflow-knowledge-popup:popover-open [data-ref="'+source+'"]');
      assert(choice,'找不到上游变量 '+source);reveal(choice).click();
    }else if(mode==='wire')set(kind,type);
    else insertRefs(control('输出模板',row),control('插入上游变量',row),source);
    toggle(control('输出字段必填',row),required);
    assert(kind.value===type&&method.value===mode,'字段类型或来源错误 '+name);
    return row;
  }
  const primary=[
    {name:'score',type:'number',required:true},
    {name:'reviewed',type:'boolean',required:true,source:'start.reviewed'},
    {name:'note',type:'text',required:false,source:'start.memo',default:defaultNote}
  ];
  const final=[
    {name:'summary',type:'text',required:true,template:summary},
    {name:'record',type:'object',required:true,source:'snapshot.value'}
  ];
  function configured(doc){
    const head=config('snapshot',doc), tail=config('receipt',doc);
    return config('ack',doc).template===ack&&config('follow',doc).template===follow&&head.format==='json'&&
      tail.format==='json'&&head.continue_flow===true&&!tail.continue_flow&&eq(head.fields,primary)&&eq(tail.fields,final)&&
      doc.edges.length===5&&linked(doc,'start','message','ack','value')&&linked(doc,'ack','value','follow','value')&&
      linked(doc,'follow','value','snapshot','value')&&linked(doc,'start','score','snapshot','score')&&
      linked(doc,'snapshot','value','receipt','value');
  }
  async function outputs(){
    await edit('snapshot');
    toggle(one('[data-config-key=continue_flow]',panel()),true);
    addField('score','wire','number');
    addField('reviewed','variable','boolean','start.reviewed');
    const row=addField('note','variable','text','start.memo',false);
    const fallback=control('输出默认值',row);
    for(const [raw,issue] of [['{','JSON'],['false','文本']]){
      set(fallback,raw);press(panel(),'保存节点');
      check(document.activeElement===fallback&&fallback.getAttribute('aria-invalid')==='true'&&
        fallback.dataset.fieldPath==='fields.2.default'&&one('.workflow-node-feedback',panel()).textContent.includes(issue)&&
        !config('snapshot').fields.length,issue+' 默认值错误精确定位原字段，保留未应用的配置');
    }
    set(fallback,JSON.stringify(defaultNote));
    checkEditor('snapshot',panel());
    reveal(fallback);await shot('optional-default');
    press(panel(),'保存节点');
    check(eq(config('snapshot').fields,primary)&&config('snapshot').continue_flow===true,
      '首个输出保留变量、必填连线字段和可选 JSON 默认值');
    fit();
    check(port('snapshot','out','value')&&!port('receipt','out','value')&&port('snapshot','in','score')&&
      !port('snapshot','in','reviewed')&&!port('snapshot','in','note'),'继续开关提供对象出口，仅连线字段提供命名入口');
    wire('start','score','snapshot','score');
    wire('snapshot','value','receipt');
    await shot('return-ports');
    await edit('receipt');
    checkEditor('receipt',panel());
    const first=addField('summary','template','text',summary);
    const second=addField('summary','variable','object','snapshot.value');
    const invalid=control('输出变量名',second);
    press(panel(),'保存节点');
    check(document.activeElement===invalid&&invalid.getAttribute('aria-invalid')==='true'&&
      invalid.dataset.fieldPath==='fields.1.name'&&!control('输出变量名',first).hasAttribute('aria-invalid')&&
      /重复|唯一/.test(panel().innerText)&&!config('receipt').fields.length,
      '重名阻止应用并精确定位第二行 fields.1.name，第一行无误报');
    await shot('duplicate-name');
    set(invalid,'record');
    assert(!invalid.hasAttribute('aria-invalid'),'修复后的字段依然报错');
    press(panel(),'保存节点');
    check(configured(graph()),'修复后末端输出同时保留文本模板和首个输出的完整对象');
    await edit('receipt');
    reveal(control('输出模板',outputRows()[0]));
    await shot('nested-return');
    await checkContinuation();
    press($('desktop-focus'),'校验流程');
    const issues=await wait(()=>one('dialog.workflow-issues[open]'),'没有校验结果');
    assert(issues.textContent.includes('校验通过'),'校验失败 '+issues.textContent);
    press(issues,'关闭');
  }
  async function checkContinuation(){
    await edit('snapshot');
    const next=()=>one('[data-config-key=continue_flow]',panel());
    toggle(next(),false);
    const previous=window.confirm, prompts=[];
    try{
      window.confirm=message=>{prompts.push(message);return prompts.length===2;};
      press(panel(),'保存节点');
      check(prompts.length===1&&prompts[0].includes('移除 1 条连线')&&prompts[0].includes(labels.receipt)&&
        configured(graph())&&port('snapshot','out','value'),'取消关闭继续执行时原端口、对象来源和连线不变');
      press(panel(),'保存节点');
      check(prompts.length===2&&prompts[1]===prompts[0]&&!config('snapshot').continue_flow&&
        !port('snapshot','out','value')&&graph().edges.length===4&&
        !linked(graph(),'snapshot','value','receipt','value'),'确认关闭继续执行只断开已提示的末端连线');
    }finally{window.confirm=previous;}
    $('desktop-workflow-undo').click();
    check(configured(graph())&&port('snapshot','out','value'),'撤销恢复对象出口和原有绑定');
    toggle(next(),true);press(panel(),'保存节点');
    assert(configured(graph()),'重新应用已恢复的继续开关后连线发生改变');
  }
  async function save(){
    $('desktop-workflow-save').click();
    const form=await wait(()=>one('dialog.workflow-chat-dialog[open] form'),'保存弹窗没有打开');
    set(form.elements.name,title);press(form,'保存流程版本');
    await wait(()=>item()&&button(item(),'在对话中使用'),'新版本未保存');
    const {id,revision}=snap().definition;
    assert(id&&revision,'缺少流程版本');
    return {id,revision};
  }
  async function reopen(flow){
    await directory();
    (await wait(item,'目录缺少已保存流程')).click();
    await wait(()=>card('receipt')?.checkVisibility()&&snap().definition?.id===flow.id,'目录无法重开流程');
    await edit('snapshot');
    const rows=outputRows();
    check(snap().definition.revision===flow.revision&&configured(graph())&&
      eq(rows.map(row=>control('输出来源方式',row).value),['wire','variable','variable'])&&
      eq(rows.map(row=>control('输出字段类型',row).value),['number','boolean','text'])&&
      eq(rows.map(row=>control('输出字段必填',row).checked),[true,true,false])&&
      control('输出默认值',rows[2]).value===JSON.stringify(defaultNote),'目录重开仍保留开关、端口、数据类型和默认值');
    await edit('receipt');
    const [first,second]=outputRows();
    check(control('输出来源方式',first).value==='template'&&control('输出模板',first).value===summary&&
      control('选择输出变量来源',second).value==='snapshot.value','重开的模板和下游对象来源可再次编辑');
  }
  function expected(input){
    const {score,reviewed,memo}=input.parameters;
    const first='收到 '+input.message, second='分值 '+score+'\n已复核 '+reviewed;
    const record={score,reviewed,note:memo??defaultNote};
    return [first,second,record,{summary:first+'\n'+second,record}];
  }
  async function debug(flow){
    await edit('follow');reveal($('desktop-node-test')).click();
    const form=await wait(()=>one('dialog.workflow-run-dialog[open] form'),'无法打开单节点调试');
    const input={...inputs[0],message:'仅调试'};
    const packet=form.elements.request;
    set(packet,'{');
    press(form,'填写测试输入');
    check(!one('dialog[data-debug-input][open]')&&one('[role=status]',form).textContent.includes('JSON')&&
      packet.value==='{','原始测试任务格式错误时保留原文，不覆盖参数');
    set(packet,JSON.stringify({message:'原消息',parameters:{},model_id:AnalysisMode.read('model')}));
    const fill=()=>{
      press(form,'填写测试输入');
      const fields=one('dialog[data-debug-input][open] form');
      assert(fields,'缺少单步输入表单');
      return fields;
    };
    const fields=fill();
    set(fields.querySelector('[data-debug-message]'),input.message);
    set(fields.elements.reviewed,'false');
    press(fields,'应用输入');
    check(fields.elements.score.getAttribute('aria-invalid')==='true'&&document.activeElement===fields.elements.score&&
      JSON.parse(packet.value).message==='原消息','调试表单定位缺失数值，未应用时不覆盖原始任务');
    set(fields.elements.score,'0');
    check(!one('[role=status]',fields).textContent&&!fields.elements.score.hasAttribute('aria-invalid'),'填写数值后清除旧校验提示');
    await shot('debug-input');
    press(fields,'应用输入');
    const updated=packet.value, saved=JSON.parse(updated);
    check(eq(saved.parameters,input.parameters)&&saved.message===input.message&&saved.model_id===AnalysisMode.read('model'),
      '结构化调试输入保留 0、false 和原模型，省略空选填项');
    const reopen=fill();
    check(reopen.elements.score.value==='0'&&reopen.elements.reviewed.value==='false','测试表单重开后值准确');
    set(reopen.elements.score,'19');press(reopen,'取消');
    check(updated===packet.value,'取消修改保留原始调试输入');
    const original=window.fetch, created=[];
    window.fetch=async(url,options)=>{
      const response=await original(url,options);
      if(url==='/api/tasks'&&options?.method==='POST')created.push((await response.clone().json()).id);
      return response;
    };
    try{
      press(form,'运行节点测试');
      await wait(()=>created.length&&!form.isConnected&&card('follow')?.dataset.status==='completed','单步调试未完成');
    }finally{window.fetch=original;}
    const id=created[0], task=await get('tasks/'+id), logs=await events(id);
    const data=task.artifacts[0].parts[0].data, values=expected(input);
    const results=logs.filter(e=>e.kind==='node_result');
    check(created.length===1&&task.status.state==='completed'&&data.workflow_debug===true&&data.node==='follow'&&
      eq(results.map(e=>e.step),['start','ack','follow'])&&eq(results.slice(1).map(e=>e.summary.value),values.slice(0,2)),
      '单步只执行第二次回复及其上游，可核对两段输出');
    check(!data.workflow_outputs&&!data.workflow_replies&&!logs.some(e=>e.kind.startsWith('workflow_reply'))&&
      !(await history(flow)).length,'单步没有正式回复、增量消息、下游返回或正式流程记录');
    card('follow').click();$('workflow-node-runtime-tab').click();
    await wait(()=>runtime().textContent.includes('单节点调试')&&runtime().textContent.includes('已复核 false'),'调试结果未展示');
    assert(!button(runtime(),'查看流程输出'),'单步不应提供正式的流程输出');
    qa.runs.push({type:'debug',results:results.length,replies:0,outputs:0});
    await shot('debug-preview');
  }
  const order=['ack','follow','snapshot','receipt'];
  const names=order.map(id=>labels[id]);
  const packets=host=>all('section.wfchat-output',host);
  const headings=host=>packets(host).map(box=>one('strong',box).textContent);
  const article=id=>one('.wfchat-run[data-run="'+id+'"]',chat('messages'));
  function displayed(host,values){
    if(!host)return false;
    const boxes=packets(host), bodies=boxes.map(box=>one('pre',box));
    if(!eq(headings(host),names)||bodies.some(body=>!body?.checkVisibility()||body.hasAttribute('data-typing')))return false;
    return bodies.every((body,i)=>body.classList.contains('wfchat-answer')===(i<2)&&
      eq(i<2?body.textContent:JSON.parse(body.textContent),values[i]));
  }
  async function conversation(){
    await directory();
    press(await wait(item,'目录缺少已保存流程'),'在对话中使用');
    await wait(()=>chat('choose').textContent===title&&chat('form').checkVisibility()&&!chat('send').disabled,'流程对话未就绪');
  }
  async function inspect(flow,id,index){
    const expectedInput=inputs[index], values=expected(expectedInput);
    const {task,input,version}=await get(path(flow)+'/'+id), logs=await events(id);
    const data=task.artifacts[0].parts[0].data;
    const results=logs.filter(e=>e.kind==='node_result'), sent=logs.filter(e=>e.kind==='workflow_reply');
    const combined=[...data.workflow_replies,...data.workflow_outputs];
    assert(task.status.state==='completed'&&version===flow.revision&&task.metadata.workflow.flow.revision===version&&
      configured(task.metadata.workflow.graph)&&input.message===expectedInput.message&&eq(input.parameters,expectedInput.parameters),
      '运行版本、图快照或实际入参与预期不符');
    assert(eq(results.map(e=>e.step),['start',...order])&&eq(results.slice(1).map(e=>e.summary.value),values)&&
      eq(sent.map(e=>[e.step,e.node,e.value]),[['ack','ack',values[0]],['follow','follow',values[1]]])&&
      logs.indexOf(sent[0])<logs.indexOf(results[2])&&logs.indexOf(sent[1])<logs.indexOf(results[3]),
      '每张卡片必须执行一次且两条回复按顺序先于下游输出送达');
    assert(data.workflow_replies.length===2&&data.workflow_outputs.length===2&&
      eq(combined.map(p=>[p.node,p.label,p.format,p.value]),order.map((key,i)=>[key,labels[key],i<2?'text':'json',values[i]])),
      '最终接口没有按序返回两段文本和两个命名对象');
    const incoming=logs.find(e=>e.kind==='step'&&e.step==='receipt'&&e.input_summary);
    assert(eq(incoming.active_parents,['snapshot'])&&eq(incoming.input_summary['snapshot.value'],values[2]),
      '末端没有从继续执行的上游取得完整对象');
    return {logs,data};
  }
  async function send(flow,index){
    const input=inputs[index], values=expected(input), prefix='第 '+(index+1)+' 轮';
    const previous=all('.wfchat-run',chat('messages')).map(row=>row.dataset.run);
    assert(previous.length===index&&!chat('messages').textContent.includes('仅调试'),'出现重复记录或单步调试污染对话');
    set(chat('message'),input.message);
    for(const name of ['score','reviewed','memo'])
      set(one('[name="'+name+'"]',chat('parameters')),String(input.parameters[name]??''));
    const latest=()=>all('.wfchat-run',chat('messages')).find(row=>!previous.includes(row.dataset.run));
    // 在 DOM 首次呈现及逐字刷新时均检查次序，避免只看终态而漏过重复消息。
    let ordered=true, frames=0;
    const observer=new MutationObserver(()=>{
      const row=latest();
      if(!row)return;
      const actual=headings(row);
      if(actual.length){frames++;ordered&&=eq(actual,names.slice(0,actual.length));}
    });
    observer.observe(chat('messages'),{childList:true,subtree:true,characterData:true});
    // 第二轮在真实服务端已受理后丢弃一次客户端回执。恢复必须复用提交标识和原任务。
    const original=window.fetch, attempts=[];
    window.fetch=async(url,options)=>{
      const response=await original(url,options);
      if(url==='/api/'+path(flow)&&options?.method==='POST'&&response.ok){
        const {id}=await response.clone().json();
        attempts.push({id,body:options.body});
        if(index===1&&attempts.length===1)throw new TypeError('模拟客户端未收到回执');
      }
      return response;
    };
    let row;
    try{
      chat('form').requestSubmit();chat('form').requestSubmit();
      if(index===1){
        await wait(()=>chat('resume').checkVisibility(),'丢失回执后无法恢复原提交');
        const accepted=await history(flow);
        check(attempts.length===1&&accepted.length===2&&accepted[0].id===attempts[0].id&&chat('send').disabled,
          '重复提交只受理一次，客户端未收到回执时保留恢复操作');
        await shot('recover-submission');
        reveal(chat('resume')).click();
      }
      row=await wait(()=>{
        const candidate=latest();
        return candidate&&button(candidate,'在画布查看本次运行')&&candidate;
      },prefix+'没有生成对话记录');
      await wait(()=>displayed(row,values),prefix+'未完整展示两段回复和两个对象');
    }finally{observer.disconnect();window.fetch=original;}
    const id=row.dataset.run, records=await history(flow);
    check(attempts.length===index+1&&attempts.every(a=>a.id===id&&a.body===attempts[0].body)&&
      !!JSON.parse(attempts[0].body).key&&chat('resume').hidden,
      index?'恢复时用相同提交标识和原始输入取回同一任务，未二次交付':'快速重复提交只发送一次正式请求');
    check(ordered&&frames>0&&records.length===index+1&&records[0].id===id&&
      all('.wfchat-run',chat('messages')).length===records.length,prefix+'对话绘制全程没有乱序、重复或额外记录');
    const {logs}=await inspect(flow,id,index);
    check(!!logs.length,prefix+'执行快照、回复事件、最终接口、命名返回和对话内容逐项一致');
    qa.runs.push({type:'chat',replies:2,outputs:2,events:logs.length,record:values[2],revision:flow.revision.slice(0,10)});
    packets(row)[0].scrollIntoView({block:'start',behavior:'instant'});
    await shot(index?'provided-note':'zero-and-false');
    return id;
  }
  async function replay(flow,id,index,count){
    const values=expected(inputs[index]), prefix='第 '+(index+1)+' 轮';
    const row=await wait(()=>article(id)&&displayed(article(id),values)&&article(id),'缺少历史对话 '+prefix);
    assert(all('.wfchat-run',chat('messages')).length===count,'重开对话时出现新消息');
    const original=await inspect(flow,id,index);
    press(row,'在画布查看本次运行');
    await wait(()=>order.every(key=>card(key)?.dataset.status==='completed'),'回放未还原各卡片状态');
    card('receipt').click();$('workflow-node-runtime-tab').click();
    await wait(()=>runtime().dataset.node==='receipt'&&runtime().textContent.includes(values[2].note)&&
      button(runtime(),'查看流程输出'),'回放未展示原始命名数据');
    checkEditor('receipt',runtime());
    if(!index)await shot('replay-canvas');
    press(runtime(),'查看流程输出');
    const dialog=await wait(()=>one('dialog[aria-label="流程输出"][open]'),'无流程输出弹窗');
    check(displayed(dialog,values),prefix+'回放弹窗按原顺序还原两条直接回复与两个结构化输出');
    await shot(index?'latest-packets':'original-packets');press(dialog,'关闭');
    const after=await inspect(flow,id,index);
    check(eq(after,original)&&(await history(flow)).length===count,prefix+'回放不重跑、不追加事件且原始记录未变');
  }
  (async()=>{
    await DesktopWorkbench.setMode('focus');
    if(!saved){
      await seed();
      wire('start','message','ack');wire('ack','value','follow');wire('follow','value','snapshot');
      await answer('ack',ack);await answer('follow',follow);await outputs();
      const flow=await save();
      await reopen(flow);await debug(flow);await conversation();
      const id=await send(flow,0);
      sessionStorage.setItem(marker,JSON.stringify({flow,id,checks:qa.checks,runs:qa.runs}));
      qa.stage='reload';return;
    }
    const {flow,id}=saved;
    await reopen(flow);await conversation();await replay(flow,id,0,1);
    await conversation();
    const second=await send(flow,1);
    await replay(flow,second,1,2);await conversation();
    const records=await history(flow);
    check(eq(records.map(item=>item.id),[second,id])&&
      await wait(()=>displayed(article(id),expected(inputs[0]))&&displayed(article(second),expected(inputs[1])),
        '两次运行的回复或返回数据串轮'),'第二轮填写备注覆盖默认，旧记录仍保留 0、false 和可选默认值');
    await inspect(flow,id,0);
    sessionStorage.removeItem(marker);qa.stage='passed';
  })().catch(error=>Object.assign(qa,{phase:qa.stage,stage:'failed',error:error.message,stack:error.stack,
    status:$('desktop-workflow-message')?.textContent,feedback:one('.workflow-node-feedback',panel())?.textContent}));
  return '开始核对直接回复和命名返回';
})();
