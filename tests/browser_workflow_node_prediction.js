/* 仅隔离夹具。核对真实的系统流程、运行回执与只读回放。 */
(async()=>{
  if(location.origin!=='http://127.0.0.1:20438')throw Error('需要本机预测节点验收环境');
  const marker='workflow-system-qa', saved=JSON.parse(sessionStorage.getItem(marker)||'null');
  const qa=window.workflowNodePredictionQA={stage:'starting',checks:saved?.checks||[]};
  const check=(value,message)=>{if(!value)throw Error(message);qa.checks.push(message);};
  const wait=async(read,reason)=>{
    for(let i=0;i<400;i++){
      const item=await read();if(item)return item;
      await new Promise(resolve=>setTimeout(resolve,75));
    }
    throw Error(reason);
  };
  const one=(selector,root=document)=>root.querySelector(selector);
  const card=id=>one('[data-workflow-node="'+id+'"]');
  const button=(title,root=document)=>[...root.querySelectorAll('button')].find(item=>
    item.textContent.trim()===title && !item.disabled && item.offsetWidth);
  const shot=async name=>{
    qa.stage=name;await wait(()=>window.workflowNodePredictionContinue===name,'截图未完成 '+name);
  };
  const set=(field,value)=>{field.value=value;field.dispatchEvent(new Event('input',{bubbles:true}));};
  const running=()=>one('[data-workflow-surface="run"][aria-pressed="true"]');
  const panel=()=>$('desktop-node-runtime');
  const trigger=async()=>{
    (await wait(()=>button('运行流程',$('desktop-focus')),'流程运行入口')).click();
    return wait(()=>one('[data-workflow-prediction-input][open] form'),'未打开预测输入');
  };
  const events=async id=>(await api('tasks/'+id+'/events')).events;
  async function verify(id,expected){
    const task=await wait(async()=>{
      const row=await api('tasks/'+id);
      if(['failed','canceled'].includes(row.status.state))throw Error(JSON.stringify(row.metadata.error));
      return row.status.state==='completed' && row;
    },'等待报告与交付');
    const data=task.artifacts[0].parts[0].data, report=data.analysis, logs=await events(id);
    const proof=report.forecast_evidence;
    check(task.metadata.workflow.mode==='system' && report.prediction.synthetic && proof.definition.reference.value===10,
      '系统预测使用合成任务并冻结评价口径');
    const finished=logs.filter(e=>e.kind==='step' && e.status==='completed').map(e=>e.step);
    check(['input','validate','forecast','tools','main','merge','charts','report','mail'].every(step=>finished.includes(step)),
      '按系统节点执行输入、校验、归档、上下文、主分析、汇总、图表、报告和投递');
    const receipts=logs.filter(e=>e.kind==='tool'&&e.step==='tools'&&e.status==='completed');
    check(receipts.length===1 && receipts[0].tool_counts.fact_count===1 && receipts[0].tool_counts.point_count===17 &&
      Object.values(receipts[0].series_use).every(item=>item.status==='kept_input'),'一次只读工具调用，保留本轮已有时间序列');
    check(report.facts.length===3 && report.facts.some(row=>row.id==='mcp-close') &&
      report.facts.every(row=>Date.parse(row.available_at)<=Date.parse(report.prediction.generated_at)),
      '报告采用两条输入事实和一条补查事实，均未越过预测时点');
    check(report.facts.some(row=>row.id==='F-02' && row.value===0) &&
      report.charts[0].series.observed.points[0].value===9.441,'报告与图表采用逐行修正的事实和观测值，保留数值零');
    check(logs.filter(e=>e.kind==='forecast'&&e.created).length===1 && proof.integrity_id===logs.find(e=>e.kind==='forecast').forecast_record_id,
      '只生成一份预测归档，报告与回执的完整性编号一致');
    check(report.agent_review.entries.length===5 && report.agent_review.checks.some(row=>row.shared_evidence_ids.length),
      '主分析、三名角色与汇总共享原预测证据');
    const pages=await fetch('/api/tasks/'+id+'/report',{headers:{'X-Memory-Key':AnalysisMode.capture().key,'X-Analysis-Mode':'professional'}});
    const html=await pages.text();
    const images=logs.filter(e=>e.kind==='chart');
    check(pages.ok && pages.headers.get('X-Report-Source')==='original' && images.length===2 && images.every(e=>html.includes(e.svg)) &&
      report.charts[0].series.observed.points.length===12,'历史下载返回原件，观测点及两张图与运行回执相符');
    check(data.mail.status==='simulated' && logs.filter(e=>e.kind==='mail').length===1 &&
      logs.find(e=>e.kind==='node_result'&&e.step==='mail')?.summary.delivery_counts.simulated===1,'一次本机文件模拟交付');
    qa.run={id,version:task.metadata.workflow.version,forecast:proof.forecast_id,report:data.report_sha256,
      calls:receipts.length,charts:images.length,status:data.mail.status,events:logs.length};
    if(expected)check(JSON.stringify(qa.run)===JSON.stringify(expected),'刷新后原任务、回执和事件数未改变');
    return {task,logs,data};
  }
  function inspectConnections(task,logs){
    const roles=task.artifacts[0].parts[0].data.children.map(row=>'child-'+row.role);
    const paths=[...document.querySelectorAll('#desktop-workflow-edge-paths path[data-edge-id]')];
    const nodes=[...$('desktop-workflow-nodes').children];
    const has=(from,to)=>paths.some(path=>path.dataset.source===from && path.dataset.target===to);
    check(roles.length===3 && roles.every(key=>has('main',key) && has(key,'merge')) &&
      !paths.some(path=>roles.includes(path.dataset.source) && roles.includes(path.dataset.target)),
      '真实委派的三路角色分别接收主分析资料并汇合，角色间无串行依赖');
    check(roles.every(key=>logs.some(e=>e.kind==='step' && e.status==='completed' && 'child-'+e.step===key)),
      '并行步骤均有独立事件');
    for(const [role,name] of Object.entries({prediction:'预测复核',risk:'风险复核',advice:'建议复核'})){
      check(one('header small',card('child-'+role)).textContent===name &&
        one('.workflow-card-summary',card('child-'+role)).textContent.includes(name),'角色副标题与复核身份一致 '+name);
    }
    check(card('main').textContent.includes('系统编排') && card('main').textContent.includes('建议复核'),
      '主分析卡片展示本轮委派，不套用自定义策略');
    const merge=logs.findLast(e=>e.step==='merge' && e.kind==='model');
    check(merge?.model_name && one('.workflow-card-summary',card('merge')).textContent.includes(merge.model_name),
      '结果汇总卡片展示本轮实际模型名称');
    const contains=(rect,p,gap)=>p.x>rect.left+gap && p.x<rect.right-gap && p.y>rect.top+gap && p.y<rect.bottom-gap;
    const boxes=nodes.map(el=>[el.dataset.workflowNode,el.getBoundingClientRect()]);
    for(const line of paths){
      const {source,target}=line.dataset, length=line.getTotalLength(), map=line.getScreenCTM();
      const sample=value=>line.getPointAtLength(value).matrixTransform(map);
      check(contains(card(source).getBoundingClientRect(),sample(0),-8) &&
        contains(card(target).getBoundingClientRect(),sample(length),-8),source+' 至 '+target+' 端点贴合卡片');
      for(let i=10;i<length-10;i+=4){
        const hit=boxes.find(([,box])=>contains(box,sample(i),3));
        if(hit)throw Error(source+' 至 '+target+' 连线穿过 '+hit[0]);
      }
    }
    check(paths.length===14,'13 张卡片使用 14 条业务连接');
  }

  async function inspectReceipts(data,logs){
    const a=data.analysis,proof=a.forecast_evidence;
    const groups=[
      ['prediction','input',['DEMO.SZ','mock-v1','合成数据','2 条','观测 12 点']],
      ['evidence','validation',['校验通过','1 个来源','预测 3 点']],
      ['forecast','forecast',['已新建',proof.definition.target_at,proof.definition.timezone,'本机合成基准',proof.forecast_id,proof.integrity_id]],
      ['context','retrieval',['1 次','3 条','17','保留已有序列']],
      ['child-prediction','review',['预测复核','原预测','资料事实','prediction:'+a.prediction.prediction_id]],
      ['child-risk','review',['风险复核','市场风险']],
      ['child-advice','review',['建议复核','等待补充证据']],
      ['merge','merge',['纳入','主分析','风险复核','建议复核','重复引用','prediction:'+a.prediction.prediction_id]],
      ['charts','chart',['2 张','同时间点配对 6 组','Mock 历史数据','12 点','CNY']],
      ['report','report',[data.report_sha256,a.analysis_id,data.report_bytes+' 字节','事实 3','图表 2']],
      ['delivery','delivery',['本机模拟','1 个收件人','没有外发邮件']],
    ];
    for(const [key,kind,terms] of groups){
      card(key).click();$('workflow-node-runtime-tab').click();
      const receipt=()=>panel().dataset.node===key && one('[data-prediction-receipt="'+kind+'"]',panel());
      let section=await wait(receipt,'缺少专属回执 '+key);
      if(kind==='review'){
        check($('desktop-node-type').textContent===terms[0],key+' 详情副标题对应本次角色');
        const help=$('desktop-node-help'), manual=key.replace('child-','review-');
        check(help.checkVisibility() && help.hash==='#overview/node-prediction/'+manual && !help.target,key+' 对应站内复核说明');
        help.click();
        const title=await wait(()=>$('guide-node-'+manual+'-title')?.checkVisibility() && $('guide-node-'+manual+'-title'),
          '复核指引不可见 '+key);
        check(title.textContent===terms[0],key+' 打开正确角色');
        title.closest('article').querySelector('[data-guide-canvas]').click();
        // The inspector rebuilds its receipt when the canvas becomes visible again.
        section=await wait(()=>running() && document.activeElement===help && receipt()?.checkVisibility() && receipt(),
          '未返回复核快照 '+key);
        check($('desktop-node-test').hidden && $('workflow-node-config-tab').disabled,key+' 保持只读');
      }
      const visible=section.cloneNode(true);one('[data-prediction-raw]',visible)?.remove();
      for(const term of terms)check(visible.textContent.includes(term),key+' 展示 '+term);
      check(!section.textContent.includes('@example.invalid')&&!section.textContent.includes('report_path'),key+' 不泄露地址或报告路径');
      if(kind==='chart'){
        const figures=logs.filter(event=>event.kind==='chart'),images=[...section.querySelectorAll('img')];
        check(images.length===2 && images.every((img,i)=>decodeURIComponent(img.src.split(',')[1])===figures[i].svg),'按事件中成图逐一预览');
        await wait(()=>images.every(img=>img.naturalWidth>0),'图表无法解码');
        const open=images[0].closest('button');
        open.focus();open.click();
        const zoom=await wait(()=>one('dialog.workflow-figure-view[open]'),'无法放大原图');
        check(one('img',zoom).src===images[0].src && zoom.innerText.includes(figures[0].caption) &&
          one('img',zoom).clientWidth>images[0].clientWidth,'放大图使用当次 SVG 与说明');
        if(!saved)await shot('chart-detail');
        button('关闭',zoom).click();
        await wait(()=>!zoom.isConnected,'未清理本轮图片对话框');
        check(document.activeElement===open,'关闭后焦点回到原图');
        one('details',section).open=true;
      }
      if(kind==='forecast')one('details',section).open=true;
      const raw=one('[data-prediction-raw]',section);
      if(raw)check(!raw.open,key+' 原始摘要默认折叠');
      section.scrollIntoView({block:'start',behavior:'instant'});
      check(section.scrollWidth<=section.clientWidth+1 && panel().scrollWidth<=panel().clientWidth+1,key+' 长编号和时间轴可换行');
      if(!saved || kind==='merge' || kind==='chart')await shot((saved?'replay-':'receipt-')+(kind==='review'?key:kind));
    }
  }
  const original=window.fetch, posted=[];
  try{
    await wait(()=>memoryKey&&window.WorkflowChat&&consoleConfigState==='ready','初始化');
    check(settings.mail.transport==='file' && settings.mail.recipient_allowlist.includes('qa@example.invalid'),
      '只允许本机模拟投递到合成地址');
    DesktopWorkbench.setMode('focus');
    $('workflow-canvas-nav').click();
    (await wait(()=>[...document.querySelectorAll('.wfcat-card')].find(el=>el.offsetWidth&&el.querySelector('h3')?.textContent==='系统分析流程'),
      '系统流程入口')).click();
    await wait(()=>card('delivery')?.offsetWidth,'未显示交付卡片');
    window.fetch=async(url,init)=>{
      const response=await original(url,init);
      if(url==='/api/tasks' && init?.method==='POST'){
        const value=await response.clone().json();posted.push({id:value.id||null,body:JSON.parse(init.body)});
        if(!response.ok)qa.rejected=value.error;
      }
      return response;
    };
    const binding=settings.agents.main.tools[0];
    check(binding?.endsWith(':get_context'),'隔离夹具只启用本机上下文工具');
    let id;
    if(saved){
      id=saved.run.id;
      const form=await trigger();
      const restored=JSON.parse(form.elements.request.value);
      check(!form.elements.reviewNotify.checked && !form.elements.reviewTo.value &&
        !['notify','recipient','recipients'].some(key=>Object.hasOwn(restored,key)) && restored.prediction.prediction_id===saved.prediction,
        '刷新预测输入不沿用邮件授权或地址');
      form.querySelector('[data-close]').click();
      card('report').click();$('workflow-node-runtime-tab').click();
      (await wait(()=>button('查看此运行',panel()),'报告上次运行')).click();
    }else{
      const data=sample(),p=data.prediction;
      p.prediction_id='system-'+crypto.randomUUID();
      p.horizon={value:24,unit:'hours'};p.value=10.74;
      data.chart_data.series.forecast.points.at(-1).value=p.value;
      data.evaluation_definition={schema_version:'1',target_at:new Date(Date.parse(p.generated_at)+86400000).toISOString(),
        timezone:'UTC',metric:'close_unadjusted',unit:'CNY',flat_tolerance:0,
        reference:{value:10,observed_at:p.generated_at,available_at:p.generated_at,source:'本机合成基准',synthetic:true}};
      Object.assign(data,{tools:[binding],complexity:'complex',reasoning_effort:'extreme'});
      const form=await trigger(),{request,reviewNotify,reviewTo}=form.elements;
      check(!reviewNotify.checked && reviewNotify.parentElement.innerText.includes('不再复核') &&
        reviewNotify.parentElement.innerText.includes('本机文件模拟'),'直接投递提示当前通道，默认关闭');
      set(request,JSON.stringify({...data,notify:true,recipients:['other@example.invalid']}));
      form.requestSubmit();
      await wait(()=>form.querySelector('[role=status]').textContent.includes('本轮勾选'),'拒绝复用粘贴的授权');
      check(posted.length===0,'粘贴授权不创建任务');
      reviewNotify.click();set(reviewTo,'qa@example.invalid');
      set(request,JSON.stringify(data,null,2));
      check(!reviewNotify.checked && !reviewTo.value,'编辑资料清空上一份授权');
      reviewNotify.click();set(reviewTo,'qa@example.invalid');
      form.querySelector('[data-material]').click();
      const editor=one('[data-prediction-material][open] form'), fields=editor.elements;
      const choose=(field,value)=>{field.value=value;field.dispatchEvent(new Event('change',{bubbles:true}));};
      choose(fields.entry,'1');
      set(fields.value,'0');
      choose(fields.group,'observed');
      set(fields.value,'9.441');
      editor.requestSubmit();
      await wait(()=>!one('[data-prediction-material][open]'),'事实与观测未通过预检');
      const edited=JSON.parse(request.value);
      check(!reviewNotify.checked && !reviewTo.value && posted.length===0 && edited.tools[0]===binding &&
        edited.context.facts[1].value===0 && edited.chart_data.series.observed.points[0].value===9.441 &&
        edited.prediction.prediction_id===p.prediction_id,'预检不创建任务，保留本轮工具与预测编号，修改后重新确认投递');
      reviewNotify.click();set(reviewTo,'qa@example.invalid');
      await shot('authorization');
      form.requestSubmit();form.requestSubmit();
      await wait(()=>posted.length,'提交失败');
      id=posted[0].id;
      check(id && posted.length===1 && posted[0].body.recipients.join('')==='qa@example.invalid' &&
        posted[0].body.notify && posted[0].body.workflow.mode==='system','重复确认只提交已授权的系统任务一次');
    }
    const {task,logs,data}=await verify(id,saved?.run);
    await wait(()=>running()&&card('delivery')?.dataset.status==='completed','交付完成后画布状态');
    await shot(saved?'replay':'result');
    inspectConnections(task,logs);
    await inspectReceipts(data,logs);
    check(JSON.stringify(logs)===JSON.stringify(await events(id)) && posted.length===(saved?0:1),
      '查看原件和节点未提交新任务或改变事件');
    if(!saved){
      sessionStorage.setItem(marker,JSON.stringify({checks:qa.checks,run:qa.run,prediction:data.analysis.prediction.prediction_id}));
      qa.stage='reload';
    }else{
      sessionStorage.removeItem(marker);qa.stage='passed';
    }
  }catch(error){
    Object.assign(qa,{stage:'failed',error:error.stack,notice:$('desktop-workflow-message')?.textContent,
      dialog:one('dialog[open]')?.innerText.slice(-390),node:panel()?.innerText.slice(0,560)});
  }finally{window.fetch=original;}
})();
