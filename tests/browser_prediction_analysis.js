/* 通过画布运行内置模板，全程使用本地模拟资料。 */
(async()=>{
  if(location.origin!=='http://127.0.0.1:19626')throw Error('需要隔离的预测夹具');
  const state=window.predictionAnalysisQA={stage:'starting'};
  const wait=async(fn,label)=>{
    for(let i=0;i<350;i++){
      const value=await fn();
      if(value)return value;
      await new Promise(r=>setTimeout(r,85));
    }
    throw Error(label);
  };
  window.measureViewport=async()=>{
    await new Promise(resolve=>setTimeout(resolve,220));
    const dialog=document.querySelector(':is([data-prediction-basis],[data-prediction-material])[open]') || document.querySelector('dialog[open]');
    const rect=dialog.getBoundingClientRect();
    if(['inputs','history'].includes(state.stage)){
      const visible=button=>{
        const box=button.getBoundingClientRect();
        return document.elementFromPoint(box.x+box.width/2,box.y+box.height/2)===button;
      };
      const buttons=[...dialog.querySelectorAll('form > .actions button')];
      if(buttons.length!==4 || !buttons.every(visible))throw Error('无法直接操作预测输入按钮 '+innerWidth);
      const prev=dialog.scrollTop, field=dialog.querySelector(state.stage==='inputs'?'[name=reviewTo]':'[name=request]');
      field.scrollIntoView({block:'center',behavior:'instant'});
      const area=field.getBoundingClientRect();
      if(area.bottom>buttons[0].getBoundingClientRect().top || !buttons.every(visible))throw Error('预测输入受遮挡 '+innerWidth);
      dialog.scrollTop=prev;
    }
    if(state.stage==='calendar'){
      const use=dialog.querySelector('[data-use-calendar]'), box=use.getBoundingClientRect();
      if(document.elementFromPoint(box.x+box.width/2,box.y+box.height/2)!==use)
        throw Error('日历确认按钮不可达 '+innerWidth);
    }
    if(['basis-error','material-error'].includes(state.stage)){
      const field=dialog.querySelector('[aria-invalid=true]'), alert=dialog.querySelector('[role=alert]');
      const top=field.getBoundingClientRect().top, bottom=alert.getBoundingClientRect().bottom;
      if(top<rect.top || bottom>dialog.querySelector('form > .actions').getBoundingClientRect().top ||
         !alert.textContent || document.activeElement!==field)throw Error('错误信息不可见 '+innerWidth+' '+top+' '+bottom);
    }
    const buttons=[...dialog.querySelectorAll('button')].filter(b=>b.offsetWidth);
    return JSON.stringify({width:innerWidth,height:innerHeight,rect,
      overflow:Math.max(document.documentElement.scrollWidth-innerWidth,dialog.scrollWidth-dialog.clientWidth),
      visible:rect.width>0 && rect.left>=-1 && rect.right<=innerWidth+1 && rect.top>=-1 && rect.bottom<=innerHeight+1 &&
        buttons.every(b=>b.getBoundingClientRect().left>=-1 && b.getBoundingClientRect().right<=innerWidth+1)});
  };
  const shot=async name=>{state.stage=name;await wait(()=>window.predictionAnalysisContinue===name,name);};
  const click=(host,name)=>{
    const button=[...host.querySelectorAll('button')].find(b=>b.textContent.trim()===name && b.offsetWidth && !b.disabled);
    if(!button)throw Error(name+' 不可用');
    button.click();
  };
  try{
    await wait(()=>memoryKey && consoleConfigState==='ready','初始化');
    if(settings.mail.transport!=='file')throw Error('只能模拟投递');
    (await wait(()=>[...document.querySelectorAll('[data-choose-template]')].find(b=>b.offsetWidth&&!b.disabled),'模板入口')).click();
    const card=await wait(()=>document.querySelector('[data-template="stock-prediction-analysis"]'),'完整预测模板');
    click(card.closest('dialog'),'预测报告');
    const item=document.querySelector('[data-template="stock-prediction-analysis"]');
    await shot('templates');
    click(item,'创建并打开');
    const copy=await wait(()=>!document.querySelector('.wfcat-template-dialog[open]') && DesktopWorkbench.canvasSnapshot().definition,'独立副本');
    if(copy.builtin || copy.graph.nodes.length!==13)throw Error('副本节点丢失');
    state.flow=copy.id;
    await shot('canvas');
    state.geometry=checkWorkflowGeometry('预测模板副本',{fit:true});
    const open=async()=>{
      click($('desktop-focus'),'运行流程');
      return wait(()=>document.querySelector('[data-workflow-prediction-input][open] form'),'预测输入窗口');
    };
    const form=await open();
    click(form,'载入合成示例');
    if(!JSON.parse(form.elements.request.value).prediction.synthetic)throw Error('合成标识丢失');
    const saved=JSON.parse(form.elements.request.value);
    click(form,'设置复盘口径');
    const basis=document.querySelector('[data-prediction-basis] form'), f=basis.elements;
    if(f.period.value!=='5' || f.archive.checked)throw Error('预测口径初始值错误');
    f.archive.click();
    const ref=saved.context.facts[0], target=saved.chart_data.series.forecast.points.at(-1).at;
    const initial={target,timezone:'UTC',metric:'close_unadjusted',tolerance:'0',reference:String(ref.value),source:ref.source,
      observed:ref.observed_at,available:ref.available_at,calendar:'合成工作日',sessions:target.slice(0,10)};
    for(const [key,value] of Object.entries(initial))f[key].value=value;
    basis.requestSubmit();
    if(!basis.querySelector('[role=alert]').textContent.includes('交易日'))throw Error('接受了不完整的交易日清单');
    const days=[];
    for(let dt=new Date(saved.prediction.generated_at);days.length<5;){
      dt.setUTCDate(dt.getUTCDate()+1);
      if(dt.getUTCDay()%6)days.push(dt.toISOString().slice(0,10));
    }
    const calendar=basis.querySelector('[data-calendar-file]');
    const upload=async(name,content,delayed=false)=>{
      const input=calendar.querySelector('input[type=file]');
      const transfer=new DataTransfer();
      transfer.items.add(new File([content],name));
      input.files=transfer.files;
      input.dispatchEvent(new Event('input',{bubbles:true}));
      input.dispatchEvent(new Event('change',{bubbles:true}));
      if(delayed)return;
      return wait(()=>{
        const text=calendar.querySelector('[role=status]').textContent;
        return !text.startsWith('正在读取') && text;
      },'读取日历');
    };
    const priorDate=f.sessions.value;
    const badDays=days.slice();badDays[1]=badDays[0];
    if(!(await upload('dates.csv',badDays.join('\n'))).includes('第 2 项') || f.sessions.value!==priorDate)
      throw Error('无效日历未隔离');
    const oldBytes=File.prototype.arrayBuffer;
    let releaseFile;
    File.prototype.arrayBuffer=function(){
      return new Promise(resolve=>{releaseFile=()=>resolve(oldBytes.call(this));});
    };
    try{
      await upload('late.txt',days.join('\n'),true);
      await wait(()=>releaseFile,'未开始读取日历');
      f.calendar.value='修改后的日历来源';
      f.calendar.dispatchEvent(new Event('input',{bubbles:true}));
      releaseFile();
      await new Promise(resolve=>setTimeout(resolve,100));
      if(!calendar.querySelector('[data-use-calendar]').hidden || f.sessions.value!==priorDate)throw Error('文件覆盖了后续编辑');
    }finally{File.prototype.arrayBuffer=oldBytes;}
    await upload('dates.csv','date\r\n'+days.join('\r\n'));
    click(calendar,'放弃导入');
    if(f.sessions.value!==priorDate)throw Error('放弃导入仍有改动');
    await upload('dates.json',JSON.stringify({source:'合成交易日历 · 本地',sessions:days}));
    if(f.sessions.value!==priorDate)throw Error('未确认日历被直接填入');
    calendar.scrollIntoView({block:'center'});
    await shot('calendar');
    click(calendar,'填入日历');
    if(f.sessions.value!==days.join('\n') || f.calendar.value!=='合成交易日历 · 本地')throw Error('来源与交易日未同步');
    basis.closest('dialog').scrollTop=0;
    await shot('basis');
    const untouched=form.elements.request.value;
    const set=(input,value)=>{
      input.value=value;
      input.dispatchEvent(new Event('input',{bubbles:true}));
    };
    const checkError=async(key,value)=>{
      const input=f[key], old=input.value;
      set(input,value);
      basis.requestSubmit();
      await wait(()=>input.getAttribute('aria-invalid')==='true','未定位 '+key);
      if(document.activeElement!==input || !input.getAttribute('aria-describedby') ||
         !basis.querySelector('[role=alert]').textContent || form.elements.request.value!==untouched)
        throw Error('错误焦点或原始输入异常 '+key);
      if(key==='available')await shot('basis-error');
      set(input,old);
      if(input.hasAttribute('aria-invalid'))throw Error('修改后未清除提示');
    };
    await checkError('timezone','Bad/Market');
    await checkError('target',new Date(Date.parse(target)+86400000).toISOString());
    await checkError('available',target);
    await checkError('unit','USD');
    const rawFetch=window.fetch;
    let release,checks=0;
    window.fetch=async(url,init)=>{
      if(url!=='/api/workflows/predictions/validate')return rawFetch(url,init);
      if(Object.keys(JSON.parse(init.body)).some(k=>!['prediction','evaluation_definition'].includes(k)))throw Error('预检传入无关资料');
      checks++;
      return new Promise(resolve=>{release=()=>resolve(Response.json({valid:true}));});
    };
    try{
      basis.requestSubmit();basis.requestSubmit();
      await wait(()=>release,'等待预检请求');
      if(checks!==1)throw Error('预检重复发送');
      set(f.source,'修改后的合成来源');
      release();
      await new Promise(resolve=>setTimeout(resolve,100));
      if(form.elements.request.value!==untouched || !basis.closest('dialog').open)throw Error('过期响应覆盖编辑');
    }finally{window.fetch=rawFetch;}
    basis.requestSubmit();
    await wait(()=>!basis.closest('dialog')?.open,'预检未通过');
    const edited=JSON.parse(form.elements.request.value);
    const summary=form.querySelector('.basis-summary');
    if(summary.hidden || !['UTC','合成交易日历 · 本地','基准可用',days.at(-1),'修改后的合成来源'].every(v=>summary.textContent.includes(v)))
      throw Error('复盘摘要遗漏时点或来源');
    state.calendar={days:days.length,invalidRejected:true,cancelPreserved:true,source:edited.evaluation_definition.calendar.source};
    if(edited.evaluation_definition?.calendar.sessions.length!==5 || edited.evaluation_definition?.flat_tolerance!==0 ||
       edited.evaluation_definition.reference.source!=='修改后的合成来源' ||
       !edited.evaluation_definition.reference.synthetic || !edited.chart_data)throw Error('评价口径写回异常');
    click(form,'设置复盘口径');
    const reopened=document.querySelector('[data-prediction-basis][open] form');
    if(reopened.elements.sessions.value!==days.join('\n'))throw Error('日历未回填');
    let finish;
    window.fetch=async(url,init)=>url==='/api/workflows/predictions/validate'?
      new Promise(resolve=>{finish=()=>resolve(Response.json({valid:true}));}):rawFetch(url,init);
    try{
      const prior=form.elements.request.value;
      set(reopened.elements.source,'已取消的来源');
      reopened.requestSubmit();
      await wait(()=>finish,'取消前预检未发起');
      click(reopened,'取消');
      finish();
      await new Promise(resolve=>setTimeout(resolve,100));
      if(form.elements.request.value!==prior)throw Error('取消后写回输入');
    }finally{window.fetch=rawFetch;}
    const textField=form.elements.request, jump=form.querySelector('[data-prediction-fields]');
    const checkOnly=form.querySelector('[data-preflight]'), notice=form.querySelector('[data-material-status]');
    const submitted=[];
    let finishPreflight;
    window.fetch=async(url,init)=>{
      if(url==='/api/workflows/predictions/validate'){
        submitted.push(JSON.parse(init.body));
        if(submitted.length===1)return new Promise(resolve=>{finishPreflight=()=>resolve(Response.json({material:{facts:99,series:{}}}));});
      }
      if(['/api/conversations','/api/tasks'].includes(url)&&init?.method==='POST')submitted.push('unexpected task');
      return rawFetch(url,init);
    };
    try{
      checkOnly.click();checkOnly.click();
      await wait(()=>finishPreflight,'校验资料未发起');
      set(textField,JSON.stringify({...edited,context:null,chart_data:null}));
      finishPreflight();
      await new Promise(resolve=>setTimeout(resolve,80));
      if(!notice.hidden || checkOnly.disabled || submitted.length!==1)throw Error('迟到的资料回执错误覆盖了新输入');
      checkOnly.click();
      await wait(()=>notice.textContent.includes('未提供事实')&&notice.textContent.includes('未提供图表'),'可选资料误报为阻断');
      set(textField,JSON.stringify(edited,null,2));checkOnly.click();
      const series=edited.chart_data.series, facts=edited.context.facts;
      const counts=['未创建任务',facts.length+' 条事实','1 个来源','已核对预测时点',
        '观测 '+series.observed.points.length+' 点','预测 '+series.forecast.points.length+' 点',
        '回测 '+series.backtest.points.length+' 点'];
      await wait(()=>counts.every(item=>notice.textContent.includes(item)),'图表、来源回执与当前输入不一致');
      if(submitted.length!==3 || submitted.some(item=>Object.keys(item).some(k=>
          !['prediction','evaluation_definition','context','chart_data','historical'].includes(k))))
        throw Error('预检重复创建任务或提交了无关授权');
      state.preflight=notice.textContent;
      await shot('material');
    }finally{window.fetch=rawFetch;}
    const selection=()=>textField.value.slice(textField.selectionStart,textField.selectionEnd);
    jump.value='context.facts';jump.dispatchEvent(new Event('change',{bubbles:true}));
    if(document.activeElement!==textField || JSON.stringify(JSON.parse(selection()))!==JSON.stringify(edited.context.facts))
      throw Error('未跳到当前事实列表');
    state.locations=[];
    for(const [path,value] of [['context.facts.0.value',false],['chart_data.series.forecast.points.1.at','bad-time'],
      ['prediction.confidence',-1]]){
      const rejected=structuredClone(edited), keys=path.split('.'), leaf=keys.pop();
      keys.reduce((row,key)=>row[key],rejected)[leaf]=value;
      set(textField,JSON.stringify(rejected,null,2));
      if(textField.hasAttribute('aria-invalid'))throw Error('新输入保留上一次诊断');
      const raw=textField.value;
      form.requestSubmit();
      await wait(()=>textField.dataset.errorPath===path,'字段定位不准确 '+path);
      if(textField.value!==raw || document.activeElement!==textField || selection()!==JSON.stringify(value) ||
        !$(textField.getAttribute('aria-errormessage'))?.textContent.includes(path) ||
        document.querySelector('[data-prediction-basis][open]'))throw Error('错误值未选中或输入已改变 '+path);
      if(path.startsWith('chart_data.')){
        const line=parseFloat(getComputedStyle(textField).lineHeight);
        const bottom=raw.slice(0,textField.selectionStart).split('\n').length*line;
        if(!Number.isFinite(bottom) || textField.scrollTop>=bottom || textField.scrollTop+textField.clientHeight<bottom)
          throw Error('选中值不在输入区可视范围');
        await shot('point-error');
      }
      state.locations.push(path);
    }
    const bad=structuredClone(edited);
    bad.evaluation_definition.unit='USD';
    set(form.elements.request,JSON.stringify(bad));
    form.requestSubmit();
    const fixed=await wait(()=>document.querySelector('[data-prediction-basis][open] [name=unit][aria-invalid=true]'),'任务提交错误未回到表单');
    if(document.activeElement!==fixed || fixed.value!=='USD')throw Error('提交失败后输入丢失');
    set(fixed,edited.evaluation_definition.unit);
    fixed.form.requestSubmit();
    await wait(()=>!document.querySelector('[data-prediction-basis][open]'),'修正后重新校验');
    if(JSON.stringify(JSON.parse(form.elements.request.value))!==JSON.stringify(edited))throw Error('修正后其他输入被更改');
    state.basis={fields:['timezone','target','available','unit'],staleResponseIgnored:true,canceled:true,correctedAdmission:true};
    const launch=()=>{
      form.querySelector('[data-material]').click();
      const editor=document.querySelector('[data-prediction-material][open] form');
      if(!editor)throw Error('未打开事实及序列编辑器');
      return editor;
    };
    const choose=(field,key)=>{field.value=key;field.dispatchEvent(new Event('change',{bubbles:true}));};
    const parentValue=textField.value, captured=[];
    let finishMaterial;
    window.fetch=async(url,init)=>{
      if(['/api/tasks','/api/conversations'].includes(url) && init?.method==='POST')throw Error('编辑器创建任务或会话');
      if(url==='/api/workflows/predictions/validate'){
        captured.push(JSON.parse(init.body));
        if(captured.length===1)return new Promise(resolve=>{finishMaterial=()=>resolve(Response.json({valid:true}));});
      }
      return rawFetch(url,init);
    };
    try{
      const canceled=launch();
      set(canceled.elements.source,'禁止写回');
      canceled.requestSubmit();
      await wait(()=>finishMaterial,'未发起校验');
      click(canceled,'取消');
      finishMaterial();
      await new Promise(resolve=>setTimeout(resolve,70));
      if(textField.value!==parentValue)throw Error('取消后覆盖输入');
      const editor=launch(), x=editor.elements;
      click(editor,'新增事实');
      set(x.value_type,'text');set(x.value,'00025');
      choose(x.group,'observed');
      choose(x.group,'facts');choose(x.entry,'2');
      if(x.value_type.value!=='text' || x.value.value!=='00025')throw Error('跨组丢失文本或前导零');
      click(editor,'移除此条');
      await shot('material-editor');
      choose(x.group,'forecast');choose(x.entry,'1');
      const point=edited.chart_data.series.forecast.points[1];
      set(x.lower,Number(point.value)+1);
      if(!x.lower.getAttribute('aria-invalid') || !editor.querySelector('[role=alert]').textContent.includes('预测区间'))
        throw Error('区间异常未在编辑时提示');
      choose(x.group,'backtest');
      if(x.issued_at.value!==edited.chart_data.series.backtest.points[0].issued_at)throw Error('历史预测发布时点丢失');
      editor.requestSubmit();editor.requestSubmit();
      await wait(()=>x.group.value==='forecast' && document.activeElement===x.lower,'区间错误未定位到预测数据点');
      if(x.entry.value!=='1' || textField.value!==parentValue || !x.lower.getAttribute('aria-describedby'))
        throw Error('预检写回错误值或未标注区间');
      await shot('material-error');
      set(x.lower,point.lower);
      editor.requestSubmit();
      await wait(()=>!editor.closest('dialog')?.open,'修正后未写回');
      if(captured.length!==3 || JSON.stringify(JSON.parse(textField.value))!==JSON.stringify(edited) ||
         captured.some(item=>Object.keys(item).some(k=>!['prediction','evaluation_definition','context','chart_data','historical'].includes(k))))
        throw Error('重复校验、预检携带授权或更改其他数据');
      state.materialEditor={requests:captured.length,canceled:true,point:1,corrected:true};
    }finally{window.fetch=rawFetch;}
    form.elements.reviewNotify.click();
    form.elements.reviewTo.value='qa@example.invalid';
    summary.scrollIntoView({block:'center'});
    await shot('inputs');
    const original=window.fetch;
    let calls=0;
    window.fetch=async(url,init)=>{
      const result=await original(url,init);
      if(url==='/api/tasks' && init?.method==='POST'){
        calls++;
        if(result.ok)state.id=(await result.clone().json()).id;
        else state.failure=await result.clone().text();
      }
      return result;
    };
    try{
      form.requestSubmit();form.requestSubmit();
      await wait(()=>state.id,'未创建任务');
      const review=await wait(()=>document.querySelector('dialog.prediction-review[open] [data-action=send]:enabled')?.closest('dialog'),'报告复核');
      if(calls!==1 || !review.querySelector('[data-action=revise]') || !review.querySelector('[data-action=reject]'))throw Error('重复提交或审批项不完整');
      await shot('approval');
      review.querySelector('[data-action=revise]').click();
      const task=await wait(async()=>{
        const t=await api('tasks/'+state.id);
        return t.status.state==='completed' && t;
      },'退回修改');
      const result=task.artifacts[0].parts[0].data;
      if(result.mail || !result.analysis?.synthetic && !result.analysis?.prediction?.synthetic)throw Error('退回未保留原合成报告或产生投递');
      state.analysis=result.analysis.analysis_id;
      const runtime=$('desktop-node-runtime');
      const groups=[['input','input','合成数据'],['validate','validation','校验通过'],['archive','forecast','修改后的合成来源'],
        ['prediction_check','tool','mock-v1'],['facts','tool','Mock 行情快照'],['series','tool','12 点'],
        ['history','tool','6'],['charts','chart','2 张'],['report','report',result.report_sha256],['mail','delivery','退回修改']];
      await wait(()=>document.querySelector('[data-workflow-node="mail"][data-status="skipped"]'),'等待退回状态');
      for(const [key,kind,token] of groups){
        document.querySelector('[data-workflow-node="'+key+'"]').click();$('workflow-node-runtime-tab').click();
        const item=await wait(()=>runtime.dataset.node===key && runtime.querySelector('[data-prediction-receipt="'+kind+'"]'),'节点回执 '+key);
        if(!item.innerText.includes(token))throw Error(key+' 专属记录与原输入不符 '+item.innerText);
        if(['mail','history','report'].includes(key)){
          item.scrollIntoView({block:'start',behavior:'instant'});
          await shot('receipt-'+key);
        }
      }
      state.receipts=groups.map(row=>row[0]);
      await shot('result');
    }finally{window.fetch=original;}
    DesktopWorkbench.useDefinition(copy);
    WorkflowChat.showCanvas();
    const next=await open();
    next.elements.reviewNotify.click();
    next.elements.reviewTo.value='qa@example.invalid';
    click(next,'选择已有预测');
    const select=await wait(()=>next.querySelector('.prediction-sources select:has(option[value="0"])'),'预测历史');
    select.value='0';
    select.dispatchEvent(new Event('change'));
    const value=JSON.parse(next.elements.request.value);
    if(!value.prediction?.synthetic || Object.keys(value).length!==1 || next.elements.reviewNotify.checked || next.elements.reviewTo.value)throw Error('预测复用夹带授权');
    if(next.querySelector('.basis-summary').textContent.includes('合成交易日历'))throw Error('复用预测残留日历');
    await shot('history');
    state.stage='passed';
  }catch(error){Object.assign(state,{stage:'failed',error:error.stack,notice:$('desktop-workflow-message')?.textContent,
    dialog:document.querySelector('dialog[open]')?.innerText.slice(-350)});}
})();
