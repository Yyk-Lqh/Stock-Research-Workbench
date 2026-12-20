/* gstack /browse · 本地合成样本，验证列表、迭代与循环的编辑和已保存运行。 */
(() => {
  if(location.origin!=='http://127.0.0.1:20430')throw Error('仅供一次性子流程验收夹具');
  const marker='workflow-node-repeat-reload', prior=JSON.parse(sessionStorage.getItem(marker)||'null');
  const qa=window.workflowNodeRepeatQA={stage:'starting',checks:prior?.checks||[],runs:prior?.runs||[]};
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
      const result=read();if(result)return result;
      await sleep(70);
    }
    throw Error(why);
  }
  async function shot(name){
    qa.stage=name;
    await wait(()=>window.workflowNodeRepeatContinue===name,'截图未完成 '+name);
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
  function cancelDiscard(dialog){
    const ask=window.confirm;
    let prompt='';
    try{
      window.confirm=message=>{prompt=message;return false;};
      click(dialog,'关闭');
    }finally{window.confirm=ask;}
    return dialog.open&&prompt.includes('丢弃');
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
  const eachProgram="def main(item, index):\n    return {'score': 12 / item + index}";
  // 只有取消样本使用负数，让第 2 轮进入可中断的代码重试等待。
  const loopProgram="def main(state, index):\n    step = 1 if state['early'] >= 0 else 1 / (1 - index)\n"+
    "    total = state['count'] + step\n    return {'count': total, 'halt': state['early'] == index + 1}";
  function listGraph(){
    const body=chain(node('entry','input','局部输入',20,{fields:[field('item','number'),field('index','number')]}),
      node('calc','code','计算单项',270,code("def main(item, index):\n    return {'score': item}",
        {item:'entry.item',index:'entry.index'},[field('score','number')])),
      node('result','output','单项输出',530,{format:'json',fields:[field('score','number','calc.score')]}));
    return chain(node('start','input','输入样本',20,{fields:[{...field('items','list'),default:[2,6,4]}]}),
      node('rank','list','样本降序',290,{source:'start.items',pipeline:{item_type:'number',sort:{field:'value',order:'desc'}}}),
      node('each','iteration','逐项评分',560,{source:'rank.result',body,result_field:'score',limit:3,on_error:'stop',parallel:1,flatten:false}),
      node('merge','aggregate','汇总评分',830,{mode:'object',empty:'error',entries:[
        {name:'sorted',source:'rank.result'},{name:'scores',source:'each.value'},
        {name:'processed',source:'each.processed'},{name:'skipped',source:'each.skipped'}]}),
      node('out','output','评分结果',1100,{format:'json',fields:[field('summary','object','merge.value')]}));
  }
  function loopGraph(){
    const body=chain(node('entry','input','局部输入',20,{fields:[field('state','object'),field('round','number')]}),
      node('calc','code','更新计数',270,code("def main(state, index):\n    return {'count': 0, 'halt': False}",
        {state:'entry.state',index:'entry.round'},[field('count','number'),field('halt','boolean')])),
      node('result','output','状态输出',530,{format:'json',fields:[
        field('count','number','calc.count'),field('halt','boolean','calc.halt')]}));
    return chain(node('start','input','循环参数',60,{fields:[
      {...field('target','number'),default:2},{...field('early','number'),default:0}]}),
      node('repeat','loop','递增计数',380,{body,limit:2,logic:'and',conditions:[{source:'local.count',operation:'gte',match:1}],
        variables:[{name:'count',type:'number',value:0},{name:'early',type:'number',source:'start.early'}]}),
      node('out','output','循环结果',720,{format:'json',fields:[
        field('count','number','repeat.count'),field('rounds','number','repeat.rounds'),field('early','number','repeat.early')]}));
  }
  async function directory(){
    $('workflow-canvas-nav').click();await wait(()=>$('wfcat-new')?.checkVisibility(),'流程目录未打开');
  }
  async function create(graph){
    await directory();$('wfcat-new').click();
    await wait(()=>$('desktop-workflow-save')?.checkVisibility(),'新画布未打开');
    const file=$('desktop-workflow-file'),transfer=new DataTransfer();
    transfer.items.add(new File([JSON.stringify(graph)],'repeat-sample.json',{type:'application/json'}));
    file.files=transfer.files;file.dispatchEvent(new Event('change',{bubbles:true}));
    await wait(()=>card('out')&&card(graph.nodes[1].id)&&snap().graph.nodes.length===graph.nodes.length,'父流程未导入');
    if($('workflow-node-library')?.checkVisibility())$('workflow-library-toggle').click();
    DesktopWorkbench.fitCanvas();
  }
  async function select(id){
    const edit=one('[data-workflow-surface=edit]');if(edit.getAttribute('aria-pressed')!=='true')edit.click();
    card(id).click();$('workflow-node-config-tab').click();
    await wait(()=>$('desktop-workflow-inspector').dataset.node===id&&panel().checkVisibility(),'未选中 '+id);
  }
  function inspectConfig(id,stage){
    const cfg=config(id), child=config('calc',cfg.body), each=id==='each';
    const refs=each?['entry.item','entry.index']:['entry.state','entry.round'];
    check(child.program===(each?eachProgram:loopProgram)&&eq(child.bindings.map(binding=>binding.source),refs)&&
      cfg.body.edges.length===2&&cfg.body.nodes.length===3,id+' '+stage+'保留代码、局部引用和子流程连线');
    if(each)check(cfg.parallel===2&&cfg.on_error==='null'&&cfg.source==='rank.result'&&cfg.result_field==='score'&&cfg.limit===3,
      stage+'保留列表来源、并发设置、结果字段和异常策略');
    else check(eq(child.retry,{count:1,delay_ms:5000})&&cfg.limit===3&&cfg.break_field==='halt'&&
      cfg.variables[0].value===0&&cfg.variables[1].source==='start.early'&&
      cfg.conditions[0].source==='local.count'&&cfg.conditions[0].compare_ref==='start.target',
      stage+'保留子节点重试配置、循环上限、退出标记、局部状态和父流程比较值');
  }
  async function save(id,name){
    click(panel(),'保存节点');inspectConfig(id,'保存节点后');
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
  async function verifyLongEdit(dialog,child,editor,program){
    const long=program+'\n'+'# '+ 'line '.repeat(35)+'\n'+'# 验收长代码滚动\n'.repeat(30);
    set(editor(),long);editor().setSelectionRange(4,8,'backward');
    editor().scrollTop=110;editor().scrollLeft=80;
    const {scrollTop,scrollLeft}=editor();
    child('result');child('calc');
    check(scrollTop>0&&scrollLeft>0&&editor().scrollTop===scrollTop&&editor().scrollLeft===scrollLeft&&
      editor().value===long&&editor().selectionDirection==='backward','跨子节点切换保留长代码、反向选区和横纵滚动位置');
    reveal(one('[aria-label="展开编辑代码"]',dialog)).click();
    const modal=await wait(()=>one('.workflow-transform-dialog[open]'),'未打开子节点展开编辑');
    const large=one('textarea',modal);
    check(large.value===long&&large.selectionStart===4&&large.selectionEnd===8,'展开子节点编辑器保留正文及选区');
    set(large,program);large.setSelectionRange(4,8);click(modal,'完成');
    await wait(()=>!modal.isConnected&&document.activeElement===editor(),'展开编辑后焦点未回到当前子节点');
    check(editor().value===program&&editor().selectionStart===4&&editor().selectionEnd===8,'展开编辑应用后恢复选区与修改');
  }
  async function editCode(id,program){
    await select(id);
    click(panel(),'编辑子流程');
    const dialog=await wait(()=>one('.workflow-repeat-dialog[open]'),'子流程未打开');
    const child=key=>reveal(one('[data-child="'+key+'"]',dialog)).click();
    const editor=()=>one('textarea[data-config-key=program]',dialog);
    const binding=()=>one('[aria-label="输入变量名"]',dialog);
    child('calc');
    reveal(one('[aria-label="选择输入变量来源"]',dialog)).click();
    const popup=await wait(()=>one('.workflow-knowledge-popup:popover-open'),'子流程引用面板未打开');
    const refs=all('[data-ref]',popup).map(el=>el.dataset.ref);
    const locals=id==='each'?['entry.item','entry.index']:['entry.state','entry.round'];
    check(locals.every(ref=>refs.includes(ref))&&!refs.some(ref=>/^(start|rank|each|repeat|calc|result)\./.test(ref)),
      id+' 变量面板允许局部输入，排除父流程、当前节点与下游输出');
    popup.hidePopover();
    set(editor(),program);
    if(id==='repeat'){
      reveal(control('失败时重试',dialog)).click();
      set(control('重试次数',dialog),'1');set(control('重试间隔（毫秒）',dialog),'5000');
    }
    editor().focus();editor().setSelectionRange(4,8);
    child('calc');
    check(editor()?.value===program&&editor().selectionStart===4&&editor().selectionEnd===8,id+' 重选子节点保留代码和选区');
    check(cancelDiscard(dialog)&&editor()?.value===program,id+' 关闭未应用的子流程时可取消并继续编辑');
    set(binding(),'');child('result');
    check(one('[data-child=result][aria-pressed=true]',dialog)&&one('[data-child=calc][data-incomplete]',dialog),
      id+' 半填变量切换后标记待完善的子节点');
    click(dialog,'应用子流程');
    check(dialog.open&&binding()?.value===''&&editor()?.value===program&&document.activeElement===binding(),
      id+' 不完整配置阻止应用并定位原输入，代码未丢失');
    if(id==='each')await shot('each-incomplete');
    set(binding(),id==='each'?'item':'state');
    child('result');child('calc');
    check(editor()?.value===program&&eq(all('[aria-label="输入变量名"]',dialog).map(el=>el.value),
      [id==='each'?'item':'state','index'])&&all('.workflow-repeat-wire span',dialog).length===2&&
      editor().selectionStart===4&&editor().selectionEnd===8&&!one('[data-incomplete]',dialog),
      id+' 切换子节点后保留编辑、选区、输入名和进出连线');
    if(id==='each')await verifyLongEdit(dialog,child,editor,program);
    set(control('出口',dialog),'value');set(control('连接到',dialog),'result');set(control('目标参数',dialog),'value');
    click(dialog,'连线');
    check(all('.workflow-repeat-wire span',dialog).length===2&&dialog.textContent.includes('已有相同连线'),
      id+' 拦截重复连线，原有连线保持完整');
    reveal(editor());
    const overlay=one('.workflow-transform-highlight',dialog).getBoundingClientRect(), box=editor().getBoundingClientRect();
    check(overlay.width>0&&overlay.height>0&&['left','top','right','bottom'].every(edge=>Math.abs(overlay[edge]-box[edge])<=2),
      id+' 代码高亮与输入框边界对齐');
    await shot(id+'-code');
    click(dialog,'应用子流程');
    await select('out');await select(id);
    click(panel(),'编辑子流程');
    const restored=await wait(()=>one('.workflow-repeat-dialog[open]'),'无法重新编辑子流程');
    reveal(one('[data-child=calc]',restored)).click();
    check(one('textarea[data-config-key=program]',restored)?.value===program,id+' 应用子流程后切换父节点不丢稿');
    click(restored,'应用子流程');
  }
  async function prepareList(){
    await create(listGraph());await editCode('each',eachProgram);
    reveal(control('并行模式')).click();set(control('并发项数'),'2');set(control('单项失败时'),'null');
    const flow=await save('each','合成样本降序评分');await open(flow);return flow;
  }
  async function prepareLoop(){
    await create(loopGraph());await editCode('repeat',loopProgram);
    const choices=all('option',control('条件变量')).map(option=>option.value);
    check(['local.count','local.round','local.early','start.target'].every(ref=>choices.includes(ref))&&
      !choices.some(ref=>/^(entry|calc|result)\./.test(ref)),'循环条件可选局部状态与可达上游，隔离子节点内部变量');
    set(control('比较值（JSON）'),'{{start.target}}');
    set(control('退出标记'),'halt');set(control('最大循环次数'),'3');
    const flow=await save('repeat','合成状态递增');await open(flow);return flow;
  }
  async function inspect(id,expected){
    card(id).click();$('workflow-node-runtime-tab').click();
    await wait(()=>runtime().dataset.node===id&&runtime().textContent.includes(expected),id+' 缺少运行详情 '+expected);
    const line=all('summary,dt,dd,h4',runtime()).find(el=>el.textContent.includes(expected));
    if(line)reveal(line);
  }
  async function run(flow,parameters,title,cancel=false){
    await select(flow.node);
    const before=await records(flow);
    click($('desktop-focus'),'运行流程');
    const form=await wait(()=>one('[data-workflow-run-form][open] form'),'运行表单未打开');
    for(const [key,value] of Object.entries(parameters))set(form.elements[key],JSON.stringify(value));
    set(form.elements.message,'合成样本 '+title);click(form,'开始运行');
    await wait(()=>one('[data-workflow-surface=run][aria-pressed=true]')&&!form.closest('dialog')?.open,'表单提交失败');
    if(cancel){
      await inspect('repeat','第 1 轮');
      assert(card('repeat').dataset.status==='running','第 1 轮结束后应仍在运行');
      click(runtime(),'取消此运行');
      await wait(()=>card('repeat')?.dataset.status==='canceled','画布未显示已取消');
    }else await wait(()=>card('out')?.dataset.status==='completed'||card(flow.node)?.dataset.status==='failed','未收到运行终态');
    await wait(()=>button(runtime(),'删除此运行记录'),'画布未同步任务终态');
    const rows=await records(flow), id=rows[0]?.id;
    assert(id&&rows.length===before.length+1&&!before.some(row=>row.id===id)&&rows[0].version===flow.revision,
      title+' 未生成唯一的本次运行');
    const details=await get(path(flow)+'/'+id), {task}=details;
    let logs=await events(id);
    // 任务先标记取消，工作线程收到信号后才写入当前轮与节点的终态。
    for(let n=0;cancel&&n<30&&!logs.some(e=>e.kind==='step'&&e.step==='repeat'&&e.status==='canceled');n++){
      await sleep(70);logs=await events(id);
    }
    assert(details.version===flow.revision&&task.metadata.workflow.flow.revision===flow.revision&&eq(details.input.parameters,parameters),
      title+' 实际运行版本或参数不符');
    const result=step=>logs.find(e=>e.kind==='node_result'&&e.step===step);
    const inputs=step=>logs.find(e=>e.kind==='step'&&e.step===step&&e.input_summary!=null)?.input_summary;
    const rounds=logs.filter(e=>e.kind==='workflow_subgraph_round'&&e.step===flow.node).sort((a,b)=>a.index-b.index);
    const stop=logs.find(e=>e.kind==='workflow_subgraph_stop'&&e.step===flow.node);
    const outputs=task.artifacts?.[0]?.parts?.[0]?.data?.workflow_outputs||[];
    assert(!logs.some(e=>['entry','calc','result'].includes(e.step))&&
      !Object.keys(inputs('out')||{}).some(ref=>/^(local|entry|calc|result)\./.test(ref)),title+' 子流程局部变量泄漏到父流程');
    const info={id,title,version:flow.revision.slice(0,8),parameters,status:task.status.state,rounds:rounds.length,
      stop:stop?.reason,output:outputs[0]?.value,error:result(flow.node)?.code,
      exceptions:rounds.filter(row=>row.status!=='completed').map(row=>({index:row.index,status:row.status,code:row.code,node:row.child_node}))};
    qa.runs.push(info);
    return {info,logs,result,inputs,rounds,stop,outputs};
  }
  function output(run,value){
    const {info,outputs,result}=run;
    assert(info.status==='completed'&&outputs.length===1&&outputs[0].node==='out'&&eq(info.output,value)&&
      eq(result('out')?.summary?.value,value),info.title+' 运行结果、输出事件与预期不一致');
  }
  async function evaluateList(flow,title,items,scores,skipped=0){
    const receipt=await run(flow,{items},title), {result,inputs,rounds}=receipt;
    const sorted=[...items].sort((a,b)=>b-a), processed=items.length;
    const summary={sorted,scores,processed,skipped};
    output(receipt,{summary});
    check(eq(result('rank').summary.result,sorted)&&eq(inputs('each')['rank.result'],sorted)&&
      eq(result('each').summary,{value:scores,processed,skipped})&&eq(inputs('merge')['each.value'],scores)&&
      eq(result('merge').summary.value,summary)&&eq(inputs('out')['merge.value'],summary),title+' 排序、迭代、汇总和最终输出一致');
    check(rounds.length===processed&&rounds.every((item,index)=>item.index===index&&item.input_summary.index===index&&
      item.input_summary.item.type==='number'&&item.mode==='iteration'&&(scores[index]===null?
        item.status==='failed'&&item.child_node==='calc'&&item.code==='WORKFLOW_EXPRESSION':
        item.status==='completed'&&item.output===scores[index]&&item.nodes.length===3)),
      title+' 逐项序号、局部输入、子节点状态及输出对应');
    if(skipped){
      await inspect('each','第 3 项');
      const failed=one('details[data-round-index="2"]',runtime());
      check(failed?.open&&['计算单项','失败','calc','第 2 行','除数不能为零'].every(t=>failed.innerText.includes(t)),
        '失败项在运行明细中展开，显示出错子节点、行号和原因');
      await shot('each-error');
    }else if(!items.length){
      await inspect('each','执行摘要');
      check(!runtime().textContent.includes('第 3 项'),'空列表没有沿用旧的逐项记录');
    }else{
      await inspect('out','scores');await shot('each-result');
    }
    return receipt;
  }
  async function evaluateOverflow(flow){
    const {info,rounds,result,outputs}=await run(flow,{items:[2,6,4,8]},'超过最大项数');
    check(info.status==='failed'&&info.error==='WORKFLOW_ITERATION_LIMIT'&&result('each').field==='limit'&&
      !rounds.length&&!result('merge')&&!result('out')&&!outputs.length,'超出迭代上限时定位到上限字段，阻止子流程与下游执行');
    await inspect('each','WORKFLOW_ITERATION_LIMIT');await shot('each-limit');
  }
  const reasons={condition:'已满足停止条件',limit:'已达最大轮数',break:'子流程请求退出'};
  async function cancelLoop(flow){
    const {info,stop,rounds,result,outputs,logs}=await run(flow,{target:9,early:-1},'重试等待时取消',true);
    const [first,interrupted]=rounds;
    check(info.status==='canceled'&&!stop&&rounds.length===2&&first.status==='completed'&&first.output.count===1&&
      interrupted.status==='canceled'&&interrupted.code==='CANCELLED'&&interrupted.index===1&&
      interrupted.nodes.some(node=>node.node==='calc'&&node.status==='canceled'&&node.attempts?.length===1)&&
      !result('out')&&!outputs.length&&!logs.some(e=>e.step==='out'),
      '第 2 轮重试等待时取消，保留首轮记录、标明中止的子节点，不显示正常终止或执行下游');
    await inspect('repeat','第 2 轮');
    const detail=one('details[data-round-index="1"]',runtime());
    check(detail?.innerText.includes('已取消')&&!runtime().textContent.includes('终止原因'),'取消的轮次与条件、上限和退出标记区分显示');
    const outer=logs.find(e=>e.kind==='step'&&e.step==='repeat'&&e.status==='canceled');
    check(['CancelledError','CANCELLED'].includes(outer?.code)&&!/\b(?:CancelledError|CANCELLED)\b/.test(runtime().innerText),
      '原始回执保留取消码，执行摘要与单轮明细不展示内部异常名');
    await shot('loop-canceled');
  }
  async function evaluateLoop(flow,target,early,reason,count){
    const title=count+' 轮 · '+reasons[reason];
    const receipt=await run(flow,{target,early},title), {result,inputs,stop,rounds}=receipt;
    output(receipt,{count,rounds:count,early});
    check(stop?.reason===reason&&stop.rounds===count&&rounds.length===count&&
      rounds.every((round,i)=>round.index===i&&round.input_summary.round===i&&round.input_summary.state.type==='object'&&
        round.mode==='loop'&&round.status==='completed'&&eq(round.output,{count:i+1,early})),title+' 局部状态逐轮更新，退出标记未写入状态');
    check(eq(result('repeat').summary,{value:{count,early},count,early,rounds:count})&&
      inputs('out')['repeat.count']===count&&inputs('out')['repeat.rounds']===count&&inputs('out')['repeat.early']===early,
      title+' 命名循环变量与实际轮次传递至输出节点');
    await inspect('repeat',reasons[reason]);
    const rows=all('details[data-round-index]',runtime());
    assert(rows.length===count&&rows.every((row,i)=>Number(row.dataset.roundIndex)===i),title+' 运行面板轮数或次序不符');
    if(count)reveal(rows.at(-1));
    if(count&&reason!=='condition')await shot('loop-'+reason);
    return receipt;
  }
  async function replay({flow,id,logs}){
    await open(flow);await select(flow.node);$('workflow-node-runtime-tab').click();
    const loop=flow.node==='repeat';
    await wait(()=>runtime().dataset.node===flow.node&&runtime().textContent.includes(loop?reasons.condition:'第 3 项'),
      '刷新后缺少最近一次子流程运行');
    check(runtime().textContent.includes(loop?'第 2 轮':'计算单项'),flow.name+' 刷新重开仍能查看逐项记录');
    click(runtime(),'查看此运行');
    await wait(()=>one('[data-workflow-surface=run][aria-pressed=true]')&&card('out')?.dataset.status==='completed'&&
      button(runtime(),'删除此运行记录'),'未打开只读历史');
    await inspect(flow.node,loop?'第 2 轮':'第 3 项');
    const rows=await records(flow);
    check(rows.length===(loop?5:4)&&rows[0].id===id&&eq(logs,await events(id))&&
      runtime().textContent.includes(flow.revision)&&runtime().textContent.includes(loop?reasons.condition:'第 2 行'),
      flow.name+' 从上次运行进入只读回放，版本与明细一致，未重跑或改写历史');
    await shot(flow.node+'-replay');
  }
  async function verify(){
    await wait(()=>memoryKey&&window.WorkflowChat,'专业流程未初始化');
    applyTheme(prior?'dark':'light',false);await DesktopWorkbench.setMode('focus');
    if(prior){
      await replay(prior.each);await replay(prior.loop);
      sessionStorage.removeItem(marker);qa.stage='completed';return;
    }
    const list=await prepareList();
    await evaluateList(list,'并行计算',[2,6,4],[2,4,8]);
    await evaluateOverflow(list);
    await evaluateList(list,'空列表',[],[]);
    const each=await evaluateList(list,'保留空结果',[2,0,6],[2,7,null],1);
    const loop=await prepareLoop();
    await evaluateLoop(loop,9,0,'limit',3);
    await cancelLoop(loop);
    await evaluateLoop(loop,9,1,'break',1);
    await evaluateLoop(loop,0,0,'condition',0);
    const matched=await evaluateLoop(loop,2,0,'condition',2);
    sessionStorage.setItem(marker,JSON.stringify({checks:qa.checks,runs:qa.runs,
      each:{flow:list,id:each.info.id,logs:each.logs},loop:{flow:loop,id:matched.info.id,logs:matched.logs}}));
    qa.stage='reload';
  }
  verify().catch(error=>Object.assign(qa,{phase:qa.stage,stage:'failed',message:error.message,stack:error.stack,
    status:$('desktop-workflow-message')?.textContent,content:(one('dialog[open]')||
      (runtime()?.checkVisibility()?runtime():panel()))?.innerText.slice(0,1100)}));
  return '验收迭代与循环';
})()
