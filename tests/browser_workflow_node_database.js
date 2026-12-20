/* gstack /browse + browser_node_database_fixture.py，数据库和任务均由本轮隔离夹具新建。 */
(() => {
  if(location.origin!=='http://127.0.0.1:20437')throw Error('仅供临时数据库验收');
  const marker='database-roundtrip',saved=JSON.parse(sessionStorage.getItem(marker)||'null');
  const qa=window.workflowNodeDatabaseQA={stage:'starting',checks:saved?.checks||[],issues:saved?.issues||[],runs:saved?.runs||[]};
  const title='只读记录计数', filename='synthetic-bounds.sqlite';
  const privateData=['private-business-row','private-task-body','db-foreign','db-other-mode'];
  const assert=(ok,why)=>{if(!ok)throw Error(why);};
  const check=(ok,why)=>{assert(ok,why);qa.checks.push(why);};
  // 同轮收集展示、诊断和脱敏问题，任意一项不满足都会使本次验收失败。
  const verify=(ok,why)=>(ok?qa.checks:qa.issues).push(why);
  const one=(query,host=document)=>host.querySelector(query),all=(query,host=document)=>[...host.querySelectorAll(query)];
  const panel=()=>$('desktop-node-config'),runtime=()=>$('desktop-node-runtime');
  const card=id=>one('[data-workflow-node="'+id+'"]',$('desktop-workflow-canvas'));
  const field=name=>one('[name="'+name+'"]',panel());
  const action=(host,text)=>all('button',host).find(el=>el.textContent.trim()===text&&!el.disabled&&el.checkVisibility());
  const snap=()=>DesktopWorkbench.canvasSnapshot();
  const config=(graph=snap().graph)=>graph.nodes.find(x=>x.id==='lookup').data.config;
  const item=()=>all('.wfcat-card').find(row=>one('h3',row)?.textContent===title&&row.checkVisibility());
  const get=route=>api(route,'GET',undefined,undefined,{...AnalysisMode.capture(),mode:'professional'});
  const events=async id=>(await get('tasks/'+id+'/events?after=0')).events;
  const missing=(value,tokens)=>tokens.every(key=>!JSON.stringify(value).includes(key));
  const noLocalFile=value=>missing(value,[filename,'retired.sqlite','node-database-data']);
  const same=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
  const sleep=ms=>new Promise(resolve=>setTimeout(resolve,ms));
  async function wait(read,why){
    for(let i=0;i<220;i++){
      const value=await read();if(value)return value;
      await sleep(65);
    }
    throw Error(why);
  }
  async function shot(name){
    qa.stage=name;
    await wait(()=>window.workflowNodeDatabaseContinue===name,'等待截图超时 '+name);
  }
  function show(el){
    assert(el,'缺少控件');
    for(let box=el.parentElement.closest('details');box;box=box.parentElement.closest('details'))
      if(!box.open)one('summary',box).click();
    el.scrollIntoView({block:'center',behavior:'instant'});
    assert(el.checkVisibility()&&!el.disabled,'控件不可用 '+(el.name||el.tagName));
    return el;
  }
  function press(host,text){
    const btn=action(host,text);assert(btn,'无法点击 '+text);show(btn).click();
  }
  function set(el,value){
    show(el);el.value=value;
    assert(el.value===value,'设置字段失败 '+(el.name||el.tagName));
    el.dispatchEvent(new Event('input',{bubbles:true}));
    if(el.tagName==='SELECT')el.dispatchEvent(new Event('change',{bubbles:true}));
  }
  function toggle(value){
    const el=show(field('include_fact'));
    if(el.checked!==value)el.click();
    assert(el.checked===value,'未切换事实传递');
  }
  const apply=()=>press(panel(),'保存节点');
  async function edit(id='lookup'){
    const surface=one('[data-workflow-surface=edit]');
    if(surface.ariaPressed!=='true')surface.click();
    await wait(()=>card(id)?.checkVisibility(),'画布缺少节点 '+id);
    card(id).click();$('workflow-node-config-tab').click();
    await wait(()=>$('desktop-workflow-inspector').dataset.node===id&&panel().checkVisibility(),'未展开配置面板 '+id);
  }
  async function validation(key,word,expected='missing_'+key){
    if(key)await edit('start');
    press($('desktop-focus'),'校验流程');
    const dialog=await wait(()=>one('dialog.workflow-issues[open]'),'校验未返回');
    const errors=all('.desktop-flow-issue[data-severity=error]',dialog);
    if(!key){
      assert(!errors.length&&dialog.textContent.includes('校验通过'),'有效数据库未通过校验');
      press(dialog,'关闭');return;
    }
    const fault=errors.find(row=>row.textContent.includes(word));
    check(fault&&noLocalFile(dialog.innerText),'错误说明指明'+word+'，不回显文件位置');
    show(fault).click();
    await wait(()=>!dialog.open&&$('desktop-workflow-inspector').dataset.node==='lookup'&&field(key),'未定位到查询节点 '+key);
    verify(document.activeElement===field(key)&&field(key).getAttribute('aria-invalid')==='true'&&
      field(key).value===expected,'跳转到未改写的原字段 '+key);
    await shot('invalid-'+key);
  }
  async function seed(){
    const model=await api('models','POST',{name:'临时计数核验',provider:'mock'});
    await api('settings','PUT',{...await get('settings'),default_model_id:model.id});
    $('workflow-canvas-nav').click();
    await wait(()=>$('wfcat-new')?.checkVisibility(),'无法打开目录');
    $('wfcat-new').click();
    await wait(()=>$('desktop-workflow-save')?.checkVisibility(),'未进入新建画布');
    const types=['input','validation','database','analysis','report'];
    const nodes=types.map((type,i)=>({id:['start','guard','lookup','main','report'][i],position:{x:40+290*i,y:210},
      data:{type,label:['本轮预测','校验输入','读取记录','分析计数','报告'][i],config:{}}}));
    const edges=nodes.slice(1).map((n,i)=>({source:nodes[i].id,target:n.id,condition:'always'}));
    const file=$('desktop-workflow-file'),transfer=new DataTransfer();
    transfer.items.add(new File([JSON.stringify({version:2,mode:'custom',nodes,edges})],title+'.json',{type:'application/json'}));
    file.files=transfer.files;file.dispatchEvent(new Event('change',{bubbles:true}));
    await wait(()=>card('lookup')?.checkVisibility(),'导入预测流程失败');
    if(!$('workflow-node-library').hidden)$('workflow-library-toggle').click();
    DesktopWorkbench.fitCanvas();
    await edit();
    check(!WorkflowNodeUI.isVariable(snap().graph)&&field('source').value==='tasks'&&
      !field('path').checkVisibility()&&!one('[name=sql]',panel()),'预测画布默认使用项目任务库，隐藏文件设置且无自由 SQL');
  }
  async function save(previous){
    await validation();
    $('desktop-workflow-save').click();
    if(!previous){
      const dialog=await wait(()=>one('dialog.workflow-chat-dialog[open] form'),'未打开保存对话框');
      set(dialog.elements.name,title);press(dialog,'保存流程版本');
    }
    await wait(()=>item()&&snap().definition?.revision&&snap().definition.revision!==previous?.revision,'未保存新版本');
    const {id,revision}=snap().definition;
    if(previous)check(id===previous.id,'保存到同一工作流的新版本');
    else check(id&&revision,'首版返回可重新打开的流程与修订标识');
    return {id,revision};
  }
  async function open(flow,source,expected){
    if(!item())$('workflow-canvas-nav').click();
    (await wait(item,'未找到保存版本')).click();
    await wait(()=>card('lookup')?.checkVisibility()&&snap().definition?.revision===flow.revision,'错误版本或画布未重开');
    await edit();
    const cfg=config();
    check(field('source').value===source&&(cfg.source||'tasks')===source&&
      Object.entries(expected).every(([key,value])=>cfg[key]===value&&
        (typeof value==='boolean'?field(key).checked===value:field(key).value===String(value))),
    '重开 '+source+' 后来源、范围、条数和事实开关与保存值一致');
    if(source==='sqlite')check(cfg.path===field('path').value&&cfg.path.endsWith(filename)&&!cfg.query&&!cfg.scope,
      'SQLite 配置保留所选合成文件，不携带任务查询范围');
    else check(!cfg.path&&!cfg.table&&!cfg.symbol_column,'任务配置没有本机数据库位置');
  }
  async function tasksPanel(){
    set(field('query'),'archived');set(field('scope'),'subject');toggle(true);
    const limit=field('limit');
    check(limit.min==='1'&&limit.max==='30','返回条数限制为 1 至 30');
    for(const value of ['0','31']){
      set(limit,value);apply();
      check(document.activeElement===limit&&!limit.validity.valid&&config().limit!==Number(value),
        '条数 '+value+' 原位阻止保存，画布不变');
    }
    await shot('invalid-limit');
    set(limit,'1');
    check(!one('.workflow-node-feedback',panel()).textContent&&!limit.hasAttribute('aria-invalid')&&
      !one('.workflow-field-error',limit.closest('label')),'修正合法条数后同步移除旧错误与无效标记');
    const hint=one('.workflow-database-scope',panel());
    verify(hint?.checkVisibility()&&/身份|当前用户/.test(hint.innerText)&&/模式/.test(hint.innerText)&&/只读/.test(hint.innerText),
      '任务库展示只读、身份和模式隔离范围');
    await shot('task-settings');apply();
  }
  async function sqlitePanel(){
    await edit();
    set(field('source'),'sqlite');
    const picker=one('[data-database-files]',panel()),refresh=one('[data-database-refresh]',panel());
    if(!refresh.disabled&&picker.options.length===1)show(refresh).click();
    const file=await wait(()=>[...picker.options].find(opt=>opt.value.endsWith(filename)),'没有发现本轮 SQLite');
    check(picker.options.length===2&&file.value.includes('node-database-data')&&
      !field('query').checkVisibility()&&!field('scope').checkVisibility(),'仅可选本轮隔离文件，任务库字段已隐藏');
    set(picker,file.value);
    await wait(()=>one('[data-database-status]',panel()).textContent.includes('连接成功'),'测试连接未成功');
    check(field('path').value===file.value&&missing(panel().innerText,privateData),'测试连接不展示业务行和任务内容');
    const options=field('table').list?.options;
    verify(options?.length===1&&options[0].value==='prices'&&!all('#workflow-mcp-tools option',panel()).some(el=>el.value==='prices'),
      '仅数据表字段收到实际读取的表名候选');
    const hint=one('.workflow-database-scope',panel());
    verify(hint?.checkVisibility()&&/只读/.test(hint.innerText)&&/计数|条数|记录数/.test(hint.innerText)&&
      /标的列/.test(hint.innerText)&&/全表/.test(hint.innerText),'本机数据源提示只读、仅返回计数和全表条件');
    if(hint)show(hint);
    await shot('sqlite-access');
    const path=file.value,retired=path.slice(0,-filename.length)+'retired.sqlite';
    set(field('table'),'prices');set(field('symbol_column'),'symbol');
    set(field('limit'),'2');toggle(true);
    await shot('sqlite-settings');
    set(field('path'),retired);
    check(!field('table').value&&!field('symbol_column').value&&!field('table').list?.options.length,
      '改动文件后清除原表名、标的列及旧候选');
    set(field('table'),'prices');apply();
    await validation('path','SQLite',retired);
    set(field('path'),path);set(field('table'),'missing_table');set(field('symbol_column'),'symbol');apply();
    await validation('table','数据表');
    set(field('table'),'prices');set(field('symbol_column'),'missing_symbol_column');apply();
    await validation('symbol_column','标的列');
    set(field('symbol_column'),'symbol');apply();
    check(config().table==='prices'&&config().symbol_column==='symbol','修复表名和标的列后提交到画布');
  }
  const own={query:'archived',scope:'subject',limit:1,include_fact:true};
  const accessible={query:'archived',scope:'accessible',limit:30,include_fact:false};
  const local={table:'prices',symbol_column:'symbol',limit:2,include_fact:true};
  const expectations=[
    {label:'same-subject',config:own,subject:'DEMO.SZ',count:1,more:true,rows:['db-own-b']},
    {label:'no-archive',config:own,subject:'VOID.SZ',count:0,more:false,rows:[]},
    {label:'allowed-history',config:accessible,subject:'DEMO.SZ',count:3,more:false,rows:['db-extra','db-own-b','db-own-a']},
    {label:'bounded-count',config:local,subject:'DEMO.SZ',count:2,more:true},
    {label:'empty-file-result',config:local,subject:'VOID.SZ',count:0,more:false}
  ];
  async function submit(test,debug=false){
    await edit();
    if(debug)show($('desktop-node-test')).click();
    else press($('desktop-focus'),'运行流程');
    const form=await wait(()=>one(debug?'dialog.workflow-run-dialog[open] form':'[data-workflow-prediction-input][open] form'),
      '未打开预测输入');
    const prediction={...sample().prediction,subject:test.subject,prediction_id:'sqlite-check-'+test.label};
    assert(prediction.synthetic,'禁止非合成预测');
    set(form.elements.request,JSON.stringify({prediction}));
    const original=window.fetch, calls=[];
    window.fetch=async(url,options)=>{
      const response=await original(url,options);
      if(url==='/api/tasks'&&options?.method==='POST'&&response.ok){
        const created=await response.clone().json();
        calls.push({id:created.id,clean:noLocalFile(created)});
      }
      return response;
    };
    try{
      press(form,debug?'运行节点测试':'开始运行');
      const task=await wait(async()=>{
        if(!calls.length){
          if(form.isConnected&&!one('[type=submit]',form).disabled)throw Error('运行未获允许 '+one('[role=status]',form).textContent);
          return;
        }
        const reply=await get('tasks/'+calls[0].id);
        if(reply.status.state==='failed')throw Error('运行失败 '+reply.metadata?.error?.code);
        return reply.status.state==='completed'&&reply;
      },'未收到已完成预测任务');
      assert(calls.length===1,'发生重复提交');
      if(!test.rows)verify(calls[0].clean,'提交回执隐藏本机业务文件位置 · '+test.label);
      return task;
    }finally{window.fetch=original;}
  }
  function inspect(task,logs,test){
    const {label,config:cfg,count,more,rows}=test;
    const analysis=task.artifacts[0].parts[0].data.analysis;
    const result=logs.find(e=>e.kind==='node_result'&&e.step==='lookup'),summary=result?.summary;
    const frozen=config(task.metadata.workflow.graph);
    check(result?.source===(rows?'项目任务库':'本机 SQLite 文件')&&Object.entries(cfg).every(([k,v])=>frozen[k]===v)&&
      !Object.hasOwn(frozen,'path'),'执行来源正确，公开快照移除路径且保留查询设置 · '+label);
    check(analysis?.prediction?.prediction_id==='sqlite-check-'+label&&summary?.row_count===count&&summary?.has_more===more&&
      Number.isFinite(Date.parse(summary?.queried_at)),'记录数、截断与输入预测对应 · '+label);
    check(same(logs.filter(e=>e.kind==='node_result').map(e=>e.step),['start','guard','lookup','main','report'])&&
      task.metadata.mode==='professional','实际按输入、校验、数据库、分析、报告顺序执行 · '+label);
    if(rows){
      check(summary.query===cfg.query&&summary.scope===cfg.scope&&summary.subject===(cfg.scope==='subject'?test.subject:null)&&
        same(summary.rows.map(x=>x.task_id),rows)&&summary.rows.every(x=>x.forecast_id==='forecast-'+x.task_id&&x.synthetic===true),
      '归档任务严格按授权、模式与范围筛选，排除未归档任务 · '+label);
    }else{
      check(summary.table==='prices'&&summary.symbol_column==='symbol'&&summary.subject===test.subject&&!('rows' in summary),
        '本机文件按标的列只返回计数，不返回记录 · '+label);
      verify(noLocalFile(task),'完成任务快照隐藏本机业务文件位置 · '+label);
    }
    check(missing([task,logs],privateData)&&noLocalFile([analysis,logs])&&missing(analysis,rows||[]),
      '事件与分析没有文件位置、原始记录或其他身份与模式内容 · '+label);
    const facts=analysis.facts||[];
    check(cfg.include_fact?facts.length===1&&facts[0].value===count&&facts[0].unit==='条'&&facts[0].source===summary.source:
      facts.length===0,'下游'+(cfg.include_fact?'仅收到 '+count+' 条这一事实':'没有收到未勾选的查询事实')+' · '+label);
    return summary;
  }
  function verifyReceipt(row,stage){
    const receipt=one('.workflow-database-receipt',runtime());
    const terms={};
    if(receipt)for(const term of all('dt',receipt))terms[term.innerText]=term.nextElementSibling?.innerText;
    const count=terms['返回条数']||'';
    verify(receipt?.checkVisibility()&&terms['来源']===(row.table?'本机 SQLite 文件':'项目任务库')&&
      terms['范围']===(row.table||'已归档预测的分析')&&terms['标的']===(row.subject||'全部可访问标的')&&
      terms['查询时刻']===row.queried_at,'回执来源、范围、标的和查询时刻与实际事件相符 · '+stage);
    verify(count.startsWith(row.row_count+' 条')&&/无匹配记录/.test(count)===(row.row_count===0)&&
      /更多/.test(count)===row.has_more,'回执展示实际数量与空集或截断状态 · '+stage);
    if(receipt)show(receipt);
  }
  async function showReceipt(row,stage){
    await wait(()=>card('lookup')?.dataset.status==='completed'&&card('report')?.dataset.status==='completed','画布未恢复查询与报告状态');
    card('lookup').click();$('workflow-node-runtime-tab').click();
    await wait(()=>runtime().dataset.node==='lookup'&&runtime().innerText.includes('已完成'),'未载入真实查询回执');
    verifyReceipt(row,stage);
    check(noLocalFile(runtime().innerText)&&missing(runtime().innerText,privateData),'本次运行面板不回显路径或其他身份数据 · '+stage);
    await shot(stage);
  }
  async function run(index){
    const test=expectations[index];
    if(index!==4)return runAndInspect(test,index);
    const read=window.fetch;
    let held,release;
    const gate=new Promise(resolve=>{release=resolve;});
    window.fetch=async(url,options)=>{
      const response=await read(url,options);
      if(!held&&String(url).includes('/events?after=')&&String(url).includes('&snapshot=1')){
        const {task}=await response.clone().json();
        if(task?.status?.state==='completed'&&task.metadata?.workflow?.graph?.nodes?.some(n=>n.id==='lookup')){
          held=task;
          await gate;
        }
      }
      return response;
    };
    try{
      const task=await submit(test);
      await wait(()=>held?.id===task.id,'未取得与当前查询对应的最终快照');
      check(held.artifacts[0].parts[0].data.analysis.facts[0].id===task.artifacts[0].parts[0].data.analysis.facts[0].id&&
        noLocalFile(held)&&missing(held,privateData),'迟到的终态快照保留当前查询事实，无其他身份数据或文件位置');
      await sleep(180);
      check(!action(runtime(),'查看分析报告'),'终态到达前不展示旧任务的报告入口');
      release();
      return await runAndInspect(test,index,task);
    }finally{release();window.fetch=read;}
  }
  async function runAndInspect(test,index,completed){
    const task=completed||await submit(test),logs=await events(task.id);
    const row=inspect(task,logs,test);
    qa.runs.push({label:test.label,count:row.row_count,more:row.has_more,events:logs.length,forwarded:test.config.include_fact});
    await showReceipt(row,test.label);
    if(index===3||index===4)await report(test,task);
    return task.id;
  }
  async function report(test,task){
    const fact=task.artifacts[0].parts[0].data.analysis.facts[0];
    if(!action(runtime(),'查看分析报告')){
      check(one('[data-waiting-for-report]',runtime())?.checkVisibility(),'报告步骤已结束，须提示正在等待任务回执');
      await wait(()=>action(runtime(),'查看分析报告'),'任务终态未提供报告入口');
    }
    check(!one('[data-waiting-for-report]',runtime()),'报告可用时清除等待提示 · '+test.label);
    press(runtime(),'查看分析报告');
    const frame=await wait(()=>one('dialog[open] iframe.wfchat-report'),'报告预览未加载');
    check(one('[data-report-source="original"]',frame.closest('dialog'))?.innerText.includes('已核验原件'),
      '原始报告下载使用本轮核验的 HTML · '+test.label);
    const preview=new DOMParser().parseFromString(frame.srcdoc,'text/html');
    check(frame.getAttribute('sandbox')===''&&preview.body.classList.contains('rendered-report-page')&&
      preview.querySelector('link[href="/style.css"]')&&!preview.querySelector('script'),'预览隔离并使用可换行的本地报告样式');
    const body=preview.body.textContent;
    check(body.includes(fact.name)&&body.includes(fact.id)&&body.includes(test.count+' 条')&&
      noLocalFile(frame.srcdoc)&&missing(frame.srcdoc,privateData),'实际报告含对应记录数且无本地位置或原始行 · '+test.label);
    if(test.count===0)await shot('empty-report');
    press(frame.closest('dialog'),'关闭');
  }
  async function debug(){
    const test={label:'debug',subject:'SECOND.SZ'};
    const task=await submit(test,true),logs=await events(task.id),data=task.artifacts[0].parts[0].data;
    const row=logs.find(e=>e.kind==='node_result'&&e.step==='lookup')?.summary;
    check(data.workflow_debug===true&&data.node==='lookup'&&same(data.summary,row)&&
      row?.row_count===1&&row.has_more===false&&row.subject===test.subject&&!('rows' in row)&&
      same(logs.filter(e=>e.kind==='node_result').map(e=>e.step),['start','guard','lookup']),
    '单步按新标的返回一条，未执行分析与报告，摘要与查询事件相符');
    verify(noLocalFile([task,logs])&&missing([task,logs],privateData),'单步回执和事件不回显文件位置或原始记录');
    await wait(()=>!one('dialog.workflow-run-dialog[open]')&&runtime().dataset.node==='lookup'&&
      runtime().innerText.includes('单节点调试'),'单步运行面板未切换');
    verifyReceipt(row,'debug');
    qa.debug={count:row.row_count,more:row.has_more,events:logs.length};
    await shot('debug');
    return task.id;
  }
  async function replay(id){
    const before=await events(id);
    await edit();$('workflow-node-runtime-tab').click();
    await wait(()=>action(runtime(),'查看此运行'),'未找到最后一次运行');
    press(runtime(),'查看此运行');
    await showReceipt(before.find(e=>e.kind==='node_result'&&e.step==='lookup').summary,'replay');
    check(same(await events(id),before),'全页刷新后重放原查询，不改写旧事件');
  }
  (async()=>{
    await wait(()=>window.WorkflowChat&&memoryKey,'控制台未就绪');
    await DesktopWorkbench.setMode('focus');
    if(!saved){
      await seed();await tasksPanel();
      let flow=await save();
      await open(flow,'tasks',own);
      await run(0);await run(1);
      await edit();
      set(field('scope'),'accessible');set(field('limit'),'30');toggle(false);
      show(field('scope'));await shot('accessible-settings');apply();
      flow=await save(flow);
      await open(flow,'tasks',accessible);
      await run(2);
      await sqlitePanel();
      flow=await save(flow);
      await open(flow,'sqlite',local);
      const id=await run(3);
      sessionStorage.setItem(marker,JSON.stringify({...qa,flow,id}));qa.stage='reload';return;
    }
    applyTheme('dark',false);
    await open(saved.flow,'sqlite',local);
    await replay(saved.id);
    const last=await run(4),temporary=await debug();
    const tasks=(await get('tasks?order=desc&limit=30')).items;
    check(tasks.filter(row=>row.metadata?.workflow?.graph?.nodes?.some(node=>node.id==='lookup')).length===expectations.length,
      '任务列表只有五次正式查询，重放没有触发额外任务');
    check(tasks.some(row=>row.id===last)&&tasks.some(row=>row.id===saved.id)&&!tasks.some(row=>row.id===temporary)&&
      missing(tasks,['db-foreign','db-other-mode']),'专业模式任务列表排除调试、其他身份与其他模式记录');
    verify(noLocalFile(tasks),'任务列表不回显本机业务文件位置');
    await edit();
    check(snap().definition.revision===saved.flow.revision&&field('path').value===config().path&&
      config().path.endsWith(filename),'只读回执脱敏不修改有权编辑的原版本路径');
    sessionStorage.removeItem(marker);
    assert(!qa.issues.length,'字段定位、访问范围或运行证据未满足要求');
    qa.stage='passed';
  })().catch(error=>Object.assign(qa,{phase:qa.stage,stage:'failed',message:error.message,stack:error.stack,
    status:$('desktop-workflow-message')?.textContent,selected:$('desktop-workflow-inspector')?.dataset.node}));
  return '开始临时只读数据库验收';
})();
