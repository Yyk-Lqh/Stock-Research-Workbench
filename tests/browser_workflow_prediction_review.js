/* Local-only gstack fixture. The mail policy must use the file transport. */
(() => {
  if (location.hostname !== '127.0.0.1' || location.port !== '20198') throw Error('需要专用复核测试夹具');
  const state = window.predictionReviewQA = {stage:'starting', checks:[]};
  const check = (pass, reason) => { if (!pass) throw Error(reason); };
  const wait = async (read, reason) => {
    for (let i=0; i<150; ++i) {
      const result = await read();
      if (result) return result;
      await new Promise(resolve => setTimeout(resolve, 100));
    }
    throw Error(reason);
  };
  const shot = async stage => {
    state.stage=stage;
    await wait(()=>window.predictionReviewContinue===stage, '截图超时 ' + stage);
  };
  const set = (field, value) => {
    field.value=value;
    field.dispatchEvent(new Event('input',{bubbles:true}));
  };
  const context = () => ({...AnalysisMode.capture(),mode:'professional'});
  const req = path => api(path, 'GET', undefined, undefined, context());
  const dialog = () => document.querySelector('dialog.prediction-review[open]');
  const ready = () => dialog()?.querySelector('pre') && dialog().querySelector('[data-action=send]:enabled') && dialog();
  const ui = id => $('workflow-chat-'+id);
  const name = '预测报告投递复核';
  const card = () => document.querySelector('[data-workflow-node=mail]');
  const events = async id => (await req('tasks/'+id+'/events')).events;
  const finish = id => wait(async()=>{
    const task = await req('tasks/'+id);
    if (task.status.state==='failed') throw Error(task.metadata?.error?.message);
    return task.status.state==='completed' && task.artifacts[0].parts[0].data;
  }, '任务未完成');
  (async()=>{
    await wait(()=>memoryKey && window.WorkflowChat && settings.mail, '工作区尚未就绪');
    check(settings.mail.transport==='file','只允许模拟投递');
    const restored = sessionStorage.getItem('prediction-review-test');
    if (restored) {
      Object.assign(state, JSON.parse(restored));
      const chat=await wait(ready,'刷新后没有恢复待复核报告');
      const run=ui('messages').querySelector('.wfchat-run:last-child').dataset.run;
      check(run===state.waiting,'刷新后任务发生变化');
      await shot('review-restored');
      chat.querySelector('[data-action=skip]').click();
      const skipped=await finish(run);
      check(!skipped.mail && skipped.analysis && !(await events(run)).some(e=>e.kind==='mail'),'跳过后报告丢失或发生了投递');
      check(!ui('input-notify').checked,'当轮授权未清除');
      state.chat={id:run,mail:skipped.mail,analysis:skipped.analysis.analysis_id};
      state.checks.push('流程对话重新授权、刷新恢复、跳过保留报告、授权自动清除');
      sessionStorage.removeItem('prediction-review-test');
      state.stage='passed';
      return;
    }
    DesktopWorkbench.setMode('focus');
    const items=[['start','input','预测资料'],['check','validation','校验预测'],['facts','tool','事实盘点',{tool:'facts_audit'}],
      ['agent','analysis','风险分析'],['chart','chart','历史图表',{renderer:'chart_line'}],
      ['report','report','来源核对',{renderer:'report_evidence'}],['mail','delivery','复核邮件交付']];
    const graph={version:2, nodes:items.map(([id,type,label,config={}],i)=>({id,
      position:{x:40+(i%4)*250,y:100+Math.floor(i/4)*240}, data:{type,label,config}})),
      edges:items.slice(1).map(([target],i)=>({source:items[i][0],target,condition:'always'}))};
    const flow = await api('workflows/definitions','POST',{name,graph},undefined,context());
    DesktopWorkbench.useDefinition(flow);
    WorkflowChat.showCanvas();
    await wait(card,'没有交付节点');
    card().click(); $('workflow-node-config-tab').click();
    const editor = $('workflow-node-editor');
    const choice = editor.elements.review_seconds;
    check(choice.getClientRects().length && choice.value==='', '原流程交付默认值变化');
    set(choice, '3600'); editor.requestSubmit();
    check(DesktopWorkbench.canvasSnapshot().graph.nodes.at(-1).data.config.review_seconds===3600,'复核设置未保存到画布');
    await shot('editor');
    $('desktop-workflow-save').click();
    const saved = await wait(()=>[...document.querySelectorAll('.wfcat-card')].find(item=>
      item.textContent.includes(name) && !item.closest('.workflow-catalog').hidden &&
      DesktopWorkbench.canvasSnapshot().definition?.revision!==flow.revision),'未保存流程版本');
    saved.click();
    await wait(()=>card()?.getBoundingClientRect().width,'无法重开流程');
    card().click(); $('workflow-node-config-tab').click();
    check($('workflow-node-editor').elements.review_seconds.value==='3600','重新打开时复核设置丢失');
    state.checks.push('旧版默认值、画布配置、保存与重新打开');
    const launch = [...$('desktop-focus').querySelectorAll('button')].find(b=>b.textContent.trim()==='运行流程' && !b.disabled);
    launch.click();
    const form=await wait(()=>document.querySelector('[data-workflow-prediction-input][open] form'),'没有输入窗口');
    const data=sample();
    set(form.elements.request,JSON.stringify(data));
    check(!form.elements.reviewNotify.checked,'本轮意外授权');
    form.elements.reviewNotify.click();
    set(form.elements.reviewTo,'qa@example.invalid');
    await shot('inputs');
    let id;
    const original=window.fetch;
    window.fetch=async(url,options)=>{
      if(String(url).endsWith('/delivery-review'))
        return new Response(JSON.stringify({error:{message:'预览暂时不可用'}}),{status:503});
      const result=await original(url,options);
      if(url==='/api/tasks' && options?.method==='POST' && result.ok)id=(await result.clone().json()).id;
      return result;
    };
    try {
      form.requestSubmit();
      await wait(()=>id, '画布未提交任务');
      await wait(()=>dialog()?.querySelector('section button'),'缺少预览重试入口');
      check(dialog().querySelector('[data-action=send]').disabled,'读取预览失败仍可投递');
      state.checks.push('预览故障禁止确认、重试读取');
    } finally { window.fetch=original; }
    dialog().querySelector('section button').click();
    const review=await wait(ready, '画布未显示报告复核窗口');
    check(review.textContent.includes('已核验原件'),'复核没有标明已保存并核验过的报告来源');
    check(review.textContent.includes('qa@example.invalid') && review.textContent.includes('本地文件模拟') &&
      review.textContent.includes('DEMO.SZ') && review.textContent.includes('合成数据'),'预览信息不完整');
    const before=await events(id);
    check(before.some(e=>e.status==='needs_input' && e.step==='mail') && !before.some(e=>e.kind==='mail'),'确认前已有投递');
    await shot('review');
    review.querySelector('summary').click();
    await wait(()=>review.querySelector('img')?.naturalWidth,'图表没有正确加载');
    await shot('charts');
    state.checks.push('预览实际图表');
    review.querySelector('summary').click();
    await shot('review-narrow');
    review.querySelector('[data-action=send]').click();
    const result=await finish(id);
    const after=await events(id);
    check(result.mail.status==='simulated' && after.filter(e=>e.kind==='mail').length===1,'投递回执或次数错误');
    check(after.filter(e=>e.kind==='step' && e.step==='report' && e.status==='completed').length===1,'报告重复生成');
    state.canvas={id,mail:result.mail.status,analysis:result.analysis.analysis_id};
    state.checks.push('画布当轮授权、复核前无投递、确认后仅一次模拟投递');
    applyTheme('dark',false);
    await WorkflowChat.openDefinition(flow.id);
    await wait(()=>ui('input-notify') && ui('choose').textContent===name,'流程对话缺少本轮授权');
    set(ui('message'),'复核后仅保存本次报告');
    set(ui('input-prediction'),JSON.stringify(sample().prediction));
    set(ui('input-recipients'),'qa@example.invalid');
    check(!ui('input-notify').checked,'沿用了上次授权');
    ui('input-notify').click();
    await wait(()=>!ui('send').disabled,'对话不可提交');
    ui('form').requestSubmit();
    const chat=await wait(ready,'流程对话没有打开复核窗口');
    const run=ui('messages').querySelector('.wfchat-run:last-child').dataset.run;
    check(run!==id,'没有新建运行');
    await shot('review-dark');
    check(chat.open,'窗口没有保持开启');
    sessionStorage.setItem('prediction-review-test',JSON.stringify({checks:state.checks,canvas:state.canvas,waiting:run}));
    state.stage='reload';
  })().catch(error=>Object.assign(state,{stage:'failed',error:error.stack,
    status:$('desktop-workflow-message')?.innerText,feedback:ui('feedback')?.innerText,
    dialog:document.querySelector('dialog[open]')?.innerText.slice(-350)}));
})();
