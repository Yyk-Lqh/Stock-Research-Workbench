/* gstack /browse。只载入未连完的本机测试图，其余操作通过真实画布完成。 */
(() => {
  if(location.origin!=='http://127.0.0.1:19780')throw Error('仅供本机画布验收');
  const qa=window.workflowPortsQA={stage:'starting',checks:[],gaps:[],runs:0};
  const assert=(ok,label)=>{if(!ok)throw Error(label);};
  const check=(ok,label)=>(ok?qa.checks:qa.gaps).push(label);
  const wait=async(read,label)=>{
    for(let i=0;i<250;i++){
      const value=read();if(value)return value;
      await new Promise(resolve=>setTimeout(resolve,55));
    }
    throw Error(label);
  };
  async function stage(name){
    qa.stage=name;
    await wait(()=>window.workflowPortsContinue===name,'等待截图或键盘操作超时 '+name);
  }
  const one=(selector,host=document)=>host.querySelector(selector);
  const all=(selector,host=document)=>[...host.querySelectorAll(selector)];
  const graph=()=>DesktopWorkbench.canvasSnapshot().graph;
  const state=()=>JSON.stringify(graph());
  const canvas=()=>$('desktop-workflow-canvas');
  const panel=()=>$('desktop-node-config');
  const library=()=>$('workflow-node-library');
  const card=id=>one('[data-workflow-node="'+id+'"]',canvas());
  const port=(id,side,key)=>one('.'+side+'[data-port="'+key+'"]',card(id));
  const byType=kind=>one('[data-node-type="'+kind+'"]',library());
  const edge=id=>graph().edges.find(link=>link.id===id);
  const undo=()=>$('desktop-workflow-undo').click(), redo=()=>$('desktop-workflow-redo').click();
  const required=(name,type='text')=>({name,type,required:true});
  const savedKey='node-ports-saved', title='命名端口与模板验收';
  const savedCard=()=>all('.wfcat-card').find(item=>one('h3',item)?.textContent===title&&item.checkVisibility());
  const separate=(a,b,gap=0)=>a.right+gap<=b.left||a.left>=b.right+gap||a.bottom+gap<=b.top||a.top>=b.bottom+gap;
  function click(node){
    assert(node&&!node.disabled&&node.checkVisibility(),'没有可用的控件 '+(node?.textContent||''));
    node.scrollIntoView({block:'nearest',behavior:'instant'});node.click();
  }
  const press=(host,label)=>click(all('button',host).find(item=>item.textContent.trim()===label&&item.checkVisibility()));
  function set(node,value){
    assert(node?.checkVisibility()&&!node.disabled,'缺少可编辑字段 '+value);
    node.value=value;node.dispatchEvent(new Event('input',{bubbles:true}));
  }
  const center=el=>{
    const box=el.getBoundingClientRect();return {x:box.left+box.width/2,y:box.top+box.height/2};
  };
  function reachable(node){
    if(!node?.checkVisibility()||node.disabled)return false;
    const {x,y}=center(node);return node.contains(document.elementFromPoint(x,y));
  }
  const point=(el,type,{x,y},shiftKey=false)=>el.dispatchEvent(new PointerEvent(type,
    {clientX:x,clientY:y,pointerId:51,button:0,pointerType:'mouse',bubbles:true,cancelable:true,shiftKey}));
  // 脚本生成的指针不拥有原生捕获权。移动与释放事件仍由画布的正式监听器处理。
  function drag(from,start,end,box=false){
    const board=canvas(), capture=board.setPointerCapture;
    board.setPointerCapture=()=>{};
    try{
      point(from,'pointerdown',start,box);point(board,'pointermove',end,box);
      const snapped=one('.desktop-flow-edge-preview.snapped',board);
      point(board,'pointerup',end,box);
      assert(box||snapped,'拖动未吸附至有效端口');
    }finally{board.setPointerCapture=capture;}
  }
  function fit(){
    if(!$('desktop-workflow-inspector').hidden)$('desktop-node-close').click();
    if(!library().hidden)$('workflow-library-toggle').click();
    one('[data-viewport-action=fit]',$('desktop-focus')).click();
  }
  async function seed(){
    await DesktopWorkbench.setMode('focus');$('workflow-canvas-nav').click();
    await wait(()=>$('wfcat-new')?.checkVisibility(),'目录未打开');
    $('wfcat-new').click();$('workflow-canvas-empty').click();
    await wait(()=>byType('branch')?.checkVisibility(),'节点库未打开');
    const search=one('input',library());
    for(const [query,kind] of [['if','branch'],['行业','industry'],['market_breadth','market_breadth']]){
      set(search,query);
      check(byType(kind).checkVisibility()&&!byType(kind).disabled,'搜索 '+query+' 可用且指向 '+kind);
      if(kind==='industry')await stage('library-alias');
    }
    set(search,'');
    const fixture={version:2,mode:'custom',nodes:[
      {id:'entry',position:{x:40,y:100},data:{type:'input',label:'入口',
        config:{fields:[required('ticker'),required('value','number')]}}},
      {id:'report',position:{x:815,y:125},data:{type:'output',label:'核对结果',config:{format:'json',
        fields:[required('ticker'),required('score','number'),required('note'),required('legacy')]}}}
    ],edges:[{id:'original',source:'entry',target:'report',output:'value',input:'legacy',condition:'always'}]};
    const transfer=new DataTransfer();
    transfer.items.add(new File([JSON.stringify(fixture)],'端口验证.json',{type:'application/json'}));
    const file=$('desktop-workflow-file');
    file.files=transfer.files;file.dispatchEvent(new Event('change',{bubbles:true}));
    await wait(()=>card('report')?.checkVisibility(),'端口图未导入');
    fit();
    const before=state(), origin=port('entry','out','ticker');
    click(origin);
    const choices=()=>all('button[data-node-type]:not([hidden]):not(:disabled)',library());
    const first=choices()[0];
    check(first===byType('llm')&&first.hasAttribute('data-recommended')&&byType('knowledge').hasAttribute('data-recommended')&&
      !byType('iteration').hasAttribute('data-recommended')&&!byType('document').hasAttribute('data-recommended')&&
      first.getAttribute('aria-description').includes('文本'),'从文本字段优先推荐兼容节点并说明匹配类型');
    const keyboard=(el,key)=>el.dispatchEvent(new KeyboardEvent('keydown',{key,bubbles:true,cancelable:true}));
    keyboard(search,'ArrowDown');
    check(document.activeElement===first&&reachable(first),'键盘优先命中推荐节点');
    await stage('recommendations');
    keyboard(first,'Escape');
    check(document.activeElement===origin&&state()===before,'取消推荐后焦点回到端口且连线和配置未变');
    if(library().hidden)$('workflow-library-toggle').click();
    check(!byType('knowledge').hasAttribute('data-recommended')&&byType('knowledge').closest('section').querySelector('h4').textContent==='基础节点'&&
      all('[data-node-type]',library()).length===32,'退出推荐后恢复原始分组且无重复节点');
    fit();
  }
  function matchesFields(edges){
    const legacy=edges.find(item=>item.input==='legacy');
    const score=edges.find(item=>item.input==='score');
    const note=edges.find(item=>item.input==='note');
    return legacy?.output==='value'&&!legacy.field&&score?.output==='value'&&score.field==='value'&&
      note?.output==='message'&&!note.field;
  }
  async function connect(){
    const named=['ticker','score','note','legacy'].map(name=>port('report','in',name));
    check(named.every(reachable),'四个命名输入端口均能独立命中');
    check(['ticker','value','message'].every(key=>reachable(port('entry','out',key))),'入口三个输出端口无遮挡');
    await stage('named-ports');
    for(const [output,input] of [['value','score'],['message','note'],['ticker','ticker']]){
      const from=port('entry','out',output),to=port('report','in',input);
      assert(reachable(from)&&reachable(to),'连线端口不可命中 '+output+' → '+input);
      const prior=graph().edges.length;
      if(output==='message')drag(to,center(to),center(from));
      else drag(from,center(from),center(to));
      assert(graph().edges.length===prior+1&&graph().edges.some(item=>item.output===output&&item.input===input),
        '拖线后端口错位 '+output+' → '+input);
    }
    check(matchesFields(graph().edges),'旧版默认 value 读正文，新 value 取显式数字，message 单独映射');
    await stage('typed-edges');
    return graph().edges.find(item=>item.input==='ticker').id;
  }
  async function pressInsert(id,name){
    const insert=one('[data-edge-insert="'+id+'"]',canvas());
    assert(insert?.isConnected,'没有可用的连线中点');
    insert.focus({preventScroll:true});
    assert(document.activeElement===insert,'插入按钮无法聚焦');
    await stage(name);
    await wait(()=>library().hasAttribute('data-context')&&library().getAttribute('aria-label')==='插入节点','插入面板未打开');
  }
  async function insertTemplate(id){
    fit();
    const original=state();
    await pressInsert(id,'insert-template');
    check(byType('template').checkVisibility()&&!byType('template').disabled&&
      (byType('output').hidden||byType('output').disabled),'具名连线允许模板插入，排除没有下游出口的终点');
    click(byType('template'));
    const middle=graph().nodes.find(item=>item.data.type==='template');
    assert(middle&&middle.data.config.bindings[0].source==='entry.ticker','模板未绑定原 ticker');
    assert(edge(id).target===middle.id&&edge(id).output==='ticker'&&!edge(id).input&&
      graph().edges.some(e=>e.source===middle.id&&e.target==='report'&&e.input==='ticker')&&
      matchesFields(graph().edges),'插入操作改坏原字段或其他连线');
    const inserted=state();
    undo();check(state()===original,'撤销插入还原整张图');
    redo();check(state()===inserted,'重做插入使用同一标识和端口');
    card('report').click();
    click(one('[aria-label="添加输出变量"]',panel()));
    set(all('[aria-label="输出变量名"]',panel()).at(-1),'proof');
    click(all('button[aria-label="选择输出变量来源"]',panel()).at(-1));
    click(one('.workflow-knowledge-popup:popover-open [data-ref="'+middle.id+'.value"]'));
    press(panel(),'保存节点');
    assert(graph().nodes.find(n=>n.id==='report').data.config.fields.at(-1).source===middle.id+'.value',
      '没有应用插入节点的变量引用');
    await stage('template-binding');
    return middle.id;
  }
  async function run(middle){
    press($('desktop-focus'),'校验流程');
    const validation=await wait(()=>one('dialog.workflow-issues[open]'),'图校验没有返回');
    assert(validation.textContent.includes('校验通过'),'端口图不合法 '+validation.textContent);
    press(validation,'关闭');
    press($('desktop-focus'),'运行流程');
    const form=await wait(()=>one('[data-workflow-run-form][open] form'),'端口图缺少运行表单');
    const text=middle?'插入后正文':'插入前正文', ticker=middle?'SYN02.SZ':'SYN01.SZ', score=middle?0:17;
    set(form.elements.namedItem('message'),text);set(form.elements.namedItem('ticker'),ticker);
    set(form.elements.namedItem('value'),String(score));
    let id;
    const raw=window.fetch;
    window.fetch=async(url,options)=>{
      const response=await raw(url,options);
      if(url==='/api/tasks'&&options?.method==='POST')id=(await response.clone().json()).id;
      return response;
    };
    try{
      press(form,'开始运行');
      await wait(()=>id&&card('report')?.dataset.status==='completed','端口图运行失败');
    }finally{window.fetch=raw;}
    card('report').click();
    const detail=$('desktop-node-runtime');
    await wait(()=>detail.dataset.node==='report'&&detail.textContent.includes('删除此运行记录'),'结果没有进入完成态');
    const get=path=>api('tasks/'+id+path,'GET',undefined,undefined,AnalysisMode.capture());
    const task=await get(''), {events}=await get('/events?after=0');
    const output=task.artifacts[0].parts[0].data.workflow_outputs[0];
    const valid=value=>value?.legacy===text&&value.note===text&&value.score===score&&value.ticker===ticker&&
      (middle?value.proof===ticker:!Object.hasOwn(value,'proof'));
    const event=id=>events.find(item=>item.step===id&&item.kind==='node_result');
    const incoming=events.find(item=>item.step==='report'&&item.kind==='step'&&item.input_summary)?.input_summary;
    assert(task.status.state==='completed'&&matchesFields(task.metadata.workflow.graph.edges),'回执中端口映射错误');
    assert(event('entry').summary.value===score&&event('entry').summary.ticker===ticker&&
      incoming['entry.message']===text&&incoming['entry.value']===score,'入口实际输入输出不一致');
    if(middle)assert(event(middle).summary.value===ticker&&incoming[middle+'.value']===ticker,'插入模板未透传 ticker');
    check(output.node==='report'&&valid(output.value)&&valid(event('report').summary.value)&&
      detail.textContent.includes(text)&&detail.textContent.includes(ticker),
      (middle?'模板插入后':'直连时')+'正文、ticker 和显式数值逐一对应');
    qa.runs++;
    await stage(middle?'through-template':'direct-output');
    click(one('[data-workflow-surface=edit]'));
  }
  async function branch(id,middle){
    fit();
    const original=state(), dialog=()=>one('dialog.workflow-insert-options[open]');
    await pressInsert(id,'insert-branch');
    click(byType('branch'));
    const choice=await wait(dialog,'条件分支插入未要求确认出口');
    const options=all('[data-insert-port]',choice);
    check(options.length>1&&options.every(reachable)&&state()===original,'选择出口前没有修改图且出口均可点击');
    const actions=all('button',choice), active=document.activeElement;
    const focus=getComputedStyle(active), outline=Math.max(0,parseFloat(focus.outlineWidth)+parseFloat(focus.outlineOffset));
    check(document.documentElement.dataset.theme==='dark'&&actions.includes(active)&&active.matches(':focus-visible')&&
      outline>0&&all('button,h3,p',choice).filter(item=>item!==active).every(item=>
        separate(active.getBoundingClientRect(),item.getBoundingClientRect(),outline)),
      '暗色出口弹窗的键盘焦点完整，未碰到说明或其他按钮');
    check(choice.scrollWidth<=choice.clientWidth+1&&actions.every((item,i)=>
      actions.slice(i+1).every(other=>separate(item.getBoundingClientRect(),other.getBoundingClientRect(),1))),
      '出口弹窗按钮有间距且没有横向溢出');
    await stage('branch-options');
    press(choice,'取消');
    check(!dialog()&&state()===original,'取消多分支插入不改变图');
    if(!library().hasAttribute('data-context'))await pressInsert(id,'insert-again');
    click(byType('branch'));
    const resumed=await wait(dialog,'再次插入时缺少出口选择');
    click(one('[data-insert-port=default]',resumed));
    const added=graph().nodes.find(item=>item.data.type==='branch');
    assert(added&&edge(id).target===added.id&&edge(id).output==='ticker'&&
      graph().edges.some(item=>item.source===added.id&&item.output==='default'&&item.target===middle),
      '已选出口没有正确接入原目标');
    const updated=state();
    await stage('branch-inserted');
    undo();check(state()===original,'撤销出口选择恢复模板的上游');
    redo();check(state()===updated,'重做出口选择保留原出口');
    undo();assert(state()===original,'第二次撤销分支未恢复');
  }
  async function duplicate(middle){
    fit();
    const before=graph(), original=state();
    const bounds=[card(middle),card('report')].map(item=>item.getBoundingClientRect());
    const from={x:Math.min(...bounds.map(b=>b.left))-12,y:Math.min(...bounds.map(b=>b.top))-12};
    const to={x:Math.max(...bounds.map(b=>b.right))+12,y:Math.max(...bounds.map(b=>b.bottom))+12};
    assert(canvas().contains(document.elementFromPoint(from.x,from.y)),'框选起点被遮挡');
    drag(canvas(),from,to,true);
    const selected=all('.box-selected',canvas()).map(item=>item.dataset.workflowNode);
    assert(selected.length===2&&selected.includes(middle)&&selected.includes('report'),'没有只框选模板和输出');
    canvas().focus({preventScroll:true});
    await stage('copy-group');
    const after=graph(), copies=after.nodes.filter(n=>!before.nodes.some(old=>old.id===n.id));
    const template=copies.find(item=>item.data.type==='template'), output=copies.find(item=>item.data.type==='output');
    assert(copies.length===2&&template&&output&&after.nodes.filter(n=>n.data.type==='input').length===1,
      'Ctrl+D 未复制选区或复制了入口');
    const internal=after.edges.filter(item=>!before.edges.some(old=>old.id===item.id));
    check(internal.length===1&&internal[0].source===template.id&&internal[0].target===output.id&&internal[0].input==='ticker',
      '副本仅复制选中节点之间的 ticker 连线');
    check(output.data.config.fields.at(-1).source===template.id+'.value'&&
      template.data.config.bindings[0].source==='entry.ticker'&&
      after.nodes.find(n=>n.id==='report').data.config.fields.at(-1).source===middle+'.value',
      '副本引用新的模板标识，外部来源和原输出不变');
    check($('desktop-workflow-message').textContent.includes('重新连接外部输入'),'复制完成明确提示外部输入需要重连');
    const boxes=after.nodes.map(item=>card(item.id).getBoundingClientRect());
    check(boxes.every((box,i)=>boxes.slice(i+1).every(other=>separate(box,other))),
      '复制高卡片后副本不遮挡原有节点');
    fit();
    check(['report',output.id].every(id=>['ticker','score','note','legacy'].every(key=>reachable(port(id,'in',key)))),
      '适配后原图和副本的八个命名输入端口均可命中');
    const copied=state();
    await stage('copies');
    undo();check(state()===original,'整组复制可以一次撤销');
    redo();check(state()===copied,'整组复制可重做且保留新标识');
    undo();assert(state()===original,'复制操作破坏原图');
  }
  // 服务端按端点、端口、字段和条件保存连线，画布临时边 ID 会在重开时重新生成。
  const links=edges=>edges.map(e=>JSON.stringify([e.source,e.target,e.output||'value',e.input||'value',
    e.field||null,e.condition||'always'])).sort();
  async function save(middle){
    const connections=links(graph().edges);
    click($('desktop-workflow-save'));
    const form=await wait(()=>one('dialog.workflow-chat-dialog[open] form'),'保存端口图缺少表单');
    set(form.elements.name,title);
    press(form,'保存流程版本');
    await wait(()=>savedCard()&&DesktopWorkbench.canvasSnapshot().definition?.revision,'模板端口图未保存');
    const {id:flow,revision}=DesktopWorkbench.canvasSnapshot().definition;
    sessionStorage.setItem(savedKey,JSON.stringify({qa,connections,middle,flow,revision}));
    qa.stage='reload';
  }
  async function restored({qa:prior,connections,middle,flow,revision}){
    Object.assign(qa,{checks:prior.checks,gaps:prior.gaps,runs:prior.runs});
    click(await wait(savedCard,'刷新后目录未恢复'));
    await wait(()=>card('report')?.checkVisibility()&&card(middle)?.checkVisibility(),'保存的端口图没有重开');
    const snapshot=DesktopWorkbench.canvasSnapshot(), {nodes,edges}=snapshot.graph;
    assert(snapshot.definition.id===flow&&snapshot.definition.revision===revision,'重开时版本变化');
    check(JSON.stringify(links(edges))===JSON.stringify(connections)&&matchesFields(edges)&&
      edges.some(item=>item.source==='entry'&&item.target===middle&&item.output==='ticker')&&
      edges.some(item=>item.source===middle&&item.input==='ticker'&&item.target==='report')&&
      nodes.find(n=>n.id===middle).data.config.bindings[0].source==='entry.ticker'&&
      nodes.find(n=>n.id==='report').data.config.fields.at(-1).source===middle+'.value',
      '完整刷新并从目录重开后保留命名连线、显式 value 和模板引用');
    fit();
    await stage('reopened');
    sessionStorage.removeItem(savedKey);
    assert(qa.runs===2&&!qa.gaps.length,qa.gaps.join('、'));
    qa.stage='restored';
  }
  (async()=>{
    await wait(()=>memoryKey&&window.WorkflowChat&&$('workflow-canvas-nav'),'控制台未完成初始化');
    const saved=sessionStorage.getItem(savedKey);
    if(saved)return restored(JSON.parse(saved));
    await seed();
    const id=await connect();
    await run();
    const middle=await insertTemplate(id);
    await run(middle);
    applyTheme('dark',{animate:false});
    await branch(id,middle);
    await duplicate(middle);
    await save(middle);
  })().catch(error=>Object.assign(qa,{phase:qa.stage,stage:'failed',error:error.message,stack:error.stack}));
  return '节点端口验收中';
})()
