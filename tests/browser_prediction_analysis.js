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
    const dialog=document.querySelector('[data-prediction-basis][open]') || document.querySelector('dialog[open]');
    const rect=dialog.getBoundingClientRect();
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
    f.sessions.value=days.join('\n');
    f.sessions.dispatchEvent(new Event('input',{bubbles:true}));
    basis.closest('dialog').scrollTop=0;
    await shot('basis');
    basis.requestSubmit();
    const edited=JSON.parse(form.elements.request.value);
    if(edited.evaluation_definition?.calendar.sessions.length!==5 || edited.evaluation_definition?.flat_tolerance!==0 ||
       !edited.evaluation_definition.reference.synthetic || !edited.chart_data)throw Error('评价口径写回异常');
    click(form,'设置复盘口径');
    const reopened=document.querySelector('[data-prediction-basis][open] form');
    if(reopened.elements.sessions.value!==days.join('\n'))throw Error('日历未回填');
    click(reopened,'取消');
    form.elements.reviewNotify.click();
    form.elements.reviewTo.value='qa@example.invalid';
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
    await shot('history');
    state.stage='passed';
  }catch(error){Object.assign(state,{stage:'failed',error:error.stack,notice:$('desktop-workflow-message')?.textContent,
    dialog:document.querySelector('dialog[open]')?.innerText.slice(-350)});}
})();
