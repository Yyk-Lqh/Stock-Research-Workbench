/* A submitted prediction and its receipts remain tied to their original input. */
window.WorkflowPrediction = (() => {
  // Walk only the requested path. Keep the exact UTF-16 offsets from the user's
  // text, including indentation, escaped keys and unsorted arrays.
  function locate(raw,path) {
    const root=JSON.parse(raw), keys=path.split('.');
    if(root?.prediction_id && !root.prediction && keys[0]==='prediction')keys.shift();
    const tokens=raw.matchAll(/"(?:\\.|[^"\\])*"|[{}\[\]:,]|[^\s{}\[\]:,"]+/g);
    const next=()=>tokens.next().value;
    const container=t=>t==='[' || t==='{';
    const skip=first=>{
      let last=first, depth=container(first[0])?1:0;
      while(depth && (last=next())){
        if(container(last[0]))depth++;
        if(last[0]==='}' || last[0]===']')depth--;
      }
      return last;
    };
    let match=next(), exact=true;
    for(const key of keys){
      if(!match || !container(match[0])){exact=false;break;}
      const object=match[0]==='{';
      let token=next(), i=0, hit=false;
      while(token && token[0]!=='}' && token[0]!==']'){
        const name=object?JSON.parse(token[0]):String(i++);
        if(object){next();token=next();}
        if(name===key){match=token;hit=true;break;}
        skip(token);
        token=next();
        if(token?.[0]===',')token=next();
      }
      if(!hit){exact=false;break;}
    }
    const last=exact?skip(match):match;
    return {start:match.index,end:last.index+last[0].length,exact};
  }

  function select(field,path) {
    const range=locate(field.value,path);
    field.focus({preventScroll:true});
    field.setSelectionRange(range.start,range.end);
    // setSelectionRange can leave the selection below the textarea viewport.
    // Measure wrapped lines using the same font, content width and padding.
    const measure=field.cloneNode(false);
    measure.removeAttribute('id');measure.removeAttribute('name');measure.removeAttribute('autofocus');
    measure.disabled=true;
    Object.assign(measure.style,{position:'fixed',visibility:'hidden',pointerEvents:'none',
      height:'1px',minHeight:'0',maxHeight:'1px',boxSizing:'border-box',overflow:'hidden',
      width:field.clientWidth+2*field.clientLeft+'px'});
    measure.value=field.value.slice(0,range.start)+'\u200b';
    field.after(measure);
    const y=measure.scrollHeight;
    measure.remove();
    field.scrollTop=Math.max(0,y-field.clientHeight*0.45);
    field.scrollIntoView({block:'center',behavior:'instant'});
    return range;
  }

  function inputNavigation(form,field) {
    const label=document.createElement('label');
    label.textContent='定位输入字段';
    const list=document.createElement('select');
    list.dataset.predictionFields='';
    label.append(list);
    const problem=document.createElement('p');
    problem.className='warn';problem.id='workflow-prediction-issue';
    problem.setAttribute('role','alert');problem.hidden=true;
    field.closest('label').before(label,problem);
    let invalidate;
    function reset(){
      invalidate?.();
      problem.hidden=true;problem.textContent='';
      delete field.dataset.errorPath;
      field.removeAttribute('aria-invalid');field.removeAttribute('aria-errormessage');
      label.hidden=true;
      let raw;
      try{raw=JSON.parse(field.value);}catch{return;}
      const input=raw?.prediction_id?{prediction:raw}:raw, p=input?.prediction;
      if(!p || typeof p!=='object')return;
      const options=[new Option('跳转到标的、时点、事实或序列','')];
      for(const [key,caption] of Object.entries({subject:'标的',model_version:'模型版本',generated_at:'生成时刻',valid_until:'有效期',
        horizon:'预测周期',direction:'方向',value:'预测值',value_unit:'单位',confidence:'置信度',synthetic:'合成标记'})){
        if(Object.hasOwn(p,key))options.push(new Option('预测 · '+caption,'prediction.'+key));
      }
      const facts=input.context?.facts;
      if(Array.isArray(facts))options.push(new Option('事实与来源 · '+facts.length+' 条','context.facts'));
      for(const [key,caption] of Object.entries({observed:'观测',forecast:'预测',backtest:'回测'})){
        const points=input.chart_data?.series?.[key]?.points;
        if(Array.isArray(points))options.push(new Option('图表 · '+caption+' '+points.length+' 点','chart_data.series.'+key));
      }
      if(input.evaluation_definition)options.push(new Option('归档 · 评价定义','evaluation_definition'));
      list.replaceChildren(...options);label.hidden=options.length<2;
    }
    list.onchange=()=>{if(list.value)select(field,list.value);list.value='';};
    field.addEventListener('input',reset);
    reset();
    return {anchor:label,reset,onReset(handler){invalidate=handler;},show(error){
      const path=error.field, message=error.message.replace(/^INVALID_INPUT · /,'');
      problem.hidden=false;field.dataset.errorPath=path;
      field.setAttribute('aria-invalid','true');
      field.setAttribute('aria-errormessage',problem.id);
      const point=/^chart_data\.series\.(observed|forecast|backtest)\.points\.(\d+)/.exec(path);
      const fact=/^context\.facts\.(\d+)/.exec(path);
      const area=point?({observed:'观测',forecast:'预测',backtest:'回测'}[point[1]]+'序列第 '+(+point[2]+1)+' 个点'):
        fact?'第 '+(+fact[1]+1)+' 条事实':'输入字段';
      problem.textContent=area+' · '+message+'（'+path+'）';
      const range=select(field,path);
      if(!range.exact)problem.textContent+=' 请在所定位的对象内核对缺失字段。';
    }};
  }

  async function validateMaterial({prediction,evaluation_definition,context,chart_data},graph,scope,abort){
    if(!prediction)throw Error('请先载入预测。只读校验不读取会话中的历史输入。');
    const historical=graph.nodes.some(node=>node.data.enabled!==false && node.data.type==='tool' &&
      node.data.config?.tool==='forecast_performance');
    const signal=AbortSignal.any([abort,AbortSignal.timeout(10000)]);
    const result=await api('workflows/predictions/validate','POST',{prediction,evaluation_definition,context,chart_data,historical},signal,scope);
    return {...result,historical};
  }

  function preflight(form, field, navigation, graph, scope, current, onError) {
    const dialog=form.closest('dialog'), check=form.querySelector('[data-preflight]');
    const detail=document.createElement('p');
    detail.dataset.materialStatus='';detail.setAttribute('aria-live','polite');
    detail.className='hint';detail.hidden=true;
    navigation.anchor.before(detail);
    let ticket;
    const clear=()=>{
      ticket?.abort();ticket=null;
      check.disabled=false;detail.hidden=true;detail.textContent='';
    };
    navigation.onReset(clear);
    dialog.addEventListener('close',clear,{once:true});
    check.onclick=async()=>{
      if(!current() || ticket || form.querySelector('[type=submit]').disabled)return;
      const original=field.value;
      navigation.reset();
      const operation=ticket=new AbortController();
      const valid=()=>current() && ticket===operation && dialog.open && field.value===original;
      check.disabled=true;detail.hidden=false;
      detail.textContent='正在校验预测、事实和图表…';
      try{
        const value=JSON.parse(original);
        const result=await validateMaterial(value?.prediction_id?{prediction:value}:value || {},graph,scope,operation.signal);
        if(!valid())return;
        const m=result.material;
        const series=Object.entries(m.series).map(([kind,n])=>({observed:'观测',forecast:'预测',backtest:'回测'}[kind]+' '+n+' 点'));
        detail.textContent=['资料通过校验，未创建任务',m.facts?m.facts+' 条事实，'+m.sources+' 个来源':'未提供事实（可选）',
          series.length?series.join('、'):'未提供图表（可选）',
          m.has_definition || result.historical?'已核对预测时点':'本轮无需归档时点检查'].join(' · ');
        detail.scrollIntoView({block:'nearest'});
      }catch(error){
        if(!valid())return;
        detail.hidden=true;onError(error);
      }finally{
        if(ticket===operation){ticket=null;check.disabled=false;}
      }
    };
    return clear;
  }

  function deliveryState(status){
    return ['sent','submitted','simulated'].includes(status)?'completed':'degraded';
  }

  function withoutDelivery(input){
    const data={...input};
    for(const key of ['notify','recipient','recipients'])delete data[key];
    return data;
  }

  function authorizeDelivery(form,node,transport){
    if(!node)return request=>{
      if(request.notify)throw Error('本流程没有启用的邮件交付节点，请移除 notify 授权。');
    };
    const authorize=PredictionReview.inputs(form);
    const {reviewNotify,reviewTo,request}=form.elements;
    const route=transport==='file'?'本机文件模拟':'提交给邮件服务';
    reviewNotify.parentElement.lastChild.textContent=' '+(node.data.config?.review_seconds?
      '本轮生成报告后，请我复核邮件':'仅本轮按授权直接投递，不再复核')+' · '+route;
    request.addEventListener('input',()=>{
      if(!reviewNotify.checked && !reviewTo.value)return;
      reviewNotify.checked=false;reviewTo.value='';reviewNotify.onchange();
      form.querySelector('[role=status]').textContent='输入已更改，如需投递请重新授权。';
    });
    return authorize;
  }

  // The system plan lists roles in reservation order. Siblings receive independent
  // inputs and join only after all delegates finish. Never alter the frozen graph.
  function runLayout(run,steps,roles){
    const before=['prediction','evidence','forecast','knowledge','context'];
    const after=['main','merge','charts','report','delivery'];
    const nodes=new Map(run.nodes.map(node=>[node.id,node]));
    if(nodes.size!==10 || ![...before,...after].every(id=>nodes.has(id)))return;
    const active=[...new Set(steps.map(step=>step.id).filter(id=>Object.hasOwn(roles,id)))];
    const branches=active.map((step,index)=>({
      id:'child-'+step,position:{x:350,y:440+(index-(active.length-1)/2)*140},
      data:{label:roles[step],type:'review',actualKey:step,enabled:true,config:{},
        detail:'主分析委派的独立复核步骤。各角色完成后统一汇总。'}
    }));
    const edges=[];
    const connect=(source,target,lane)=>edges.push({id:'run-'+edges.length,source,target,condition:'always',lane});
    before.forEach((id,index)=>{
      nodes.get(id).position={x:60+index*274,y:100};
      if(index)connect(before[index-1],id);
    });
    connect('context','main',240);
    run.nodes.splice(run.nodes.indexOf(nodes.get('main'))+1,0,...branches);
    if(branches.length){
      nodes.get('main').position={x:60,y:410};
      for(const child of branches){connect('main',child.id);connect(child.id,'merge');}
      nodes.get('merge').position={x:640,y:440};
      nodes.get('charts').position={x:900,y:440};
      nodes.get('report').position={x:1160,y:440};
      nodes.get('delivery').position={x:1160,y:632};
      connect('merge','charts');connect('charts','report');connect('report','delivery',580);
    }else{
      after.forEach((id,index)=>{
        nodes.get(id).position={x:60+index*274,y:id==='main'?298:328};
        if(index)connect(after[index-1],id);
      });
    }
    run.edges=edges;
  }

  function nextRow(from,to,lane){
    const a=from.x+24,b=to.x-24;
    return `M ${from.x} ${from.y} H ${a-10} q 10 0 10 10 V ${lane-10} q 0 10 -10 10 H ${b+10} q -10 0 -10 10 V ${to.y-10} q 0 10 10 10 H ${to.x}`;
  }

  const seriesNames={observed:'观测',forecast:'预测',backtest:'历史预测'};
  const units={trading_days:'交易日',calendar_days:'自然日',hours:'小时'};
  const transports={file:'本机文件模拟',mcp:'授权 MCP 服务',smtp:'SMTP 邮件服务'};
  const mailStates={sent:'已发送',submitted:'已提交给邮件服务',simulated:'本机模拟成功',uncertain:'结果不确定',
    failed:'投递失败',partial:'各收件人状态不同',canceled:'已取消',not_due:'尚未到重试时间'};
  const reviewers={main:'主分析',prediction:'预测复核',risk:'风险复核',advice:'建议复核',merge:'汇总'};
  const roleName=key=>Object.hasOwn(reviewers,key)?reviewers[key]:'角色复核';
  const codeLabels={MODEL_UP:'上行',MODEL_DOWN:'下行',MODEL_FLAT:'持平',MARKET_RISK:'市场风险',DATA_LIMITED:'资料受限',
    INSUFFICIENT:'资料不足',NO_CONFIDENCE:'未提供置信度',NO_CONTEXT:'缺少可验证的上下文',MODEL_UNVERIFIED:'模型输出未经独立验证',
    VERIFY:'核对模型与资料',WAIT:'等待补充证据'};
  const horizon=value=>value?.value!=null?[value.value,units[value.unit] || value.unit].join(' '):null;
  const origin=synthetic=>synthetic===true?'合成数据':synthetic===false?'上游标记为非合成':'未记录数据标记';
  const simpleSeries=series=>Object.entries(series || {}).map(([kind,n])=>
    seriesNames[kind]+' '+n+' 点').join('、');
  const reference=(ref,unit)=>ref?.value!=null?[ref.value,unit,ref.source].filter(v=>v!=null).join(' · '):null;
  const join=parts=>parts.filter(item=>item!=null && item!=='').join(' · ');

  function panel(kind,host,raw,policy,{terms,text}){
    const data=raw?.prediction_id?{prediction:raw}:raw || {};
    const p=data.prediction, d=data.evaluation_definition;
    const sample=Array.isArray(data.context?.facts)?data.context.facts.length:0;
    const series=Object.fromEntries(Object.entries(data.chart_data?.series || {}).filter(
      ([name,row])=>Object.hasOwn(seriesNames,name) && Array.isArray(row?.points)).map(([name,row])=>[name,row.points.length]));
    const info=(rows,hint)=>{
      host.dataset.predictionSetup=kind;
      if(rows.length)host.append(terms(rows));
      if(hint)text(host,'p',hint,'hint');
    };
    if(['input','validation'].includes(kind))info(p?[
      ['当前标的',join([p.subject,p.model_version])],['数据标记',origin(p.synthetic)],['生成时刻',p.generated_at],
      ['预测周期',horizon(p.horizon)],['补充资料',join([sample+' 条事实',simpleSeries(series)])]]:[],
      kind==='input'?(p?'仅预览当前输入，运行前可替换。':'尚未载入预测，可导入文件或选择已有预测。'):
      '预测必填或从有效会话读取。事实与序列可选，提供后逐项核对。归档及历史表现检查会拒绝预测生成后才可用的事实。');
    if(kind==='forecast')info([['归档设置',d?'已提供评价定义，运行时核验':'未提供评价定义，运行时跳过'],
      ['版本',p?.model_version],['评价指标',join([d?.metric,d?.unit])],['目标时点',d?.target_at],
      ['评价时区',d?.timezone],['比较基准',reference(d?.reference,d?.unit)],['基准可用',d?.reference?.available_at]],
      '相同预测与评价定义复用已有归档。变更口径前请核对预测编号，避免与历史记录冲突。');
    if(kind==='chart')info([['当前输入',simpleSeries(series) || '尚无序列，可由上游补充'],['单位',data.chart_data?.unit]],
      '走势至少需要两个观测或预测点。历史预测与实际观测按同一时点配对，未配对的点不计入误差。');
    if(kind==='merge')info([], '只合并相同资料范围下的判断。方向冲突或缺少原预测引用的意见会被排除，重复引用不增加独立证据。');
    if(kind==='retrieval')info([], '以标的、预测生成时点等契约参数只读补查。保留原有同名序列。可重试的错误在预算内最多补试一次。');
    if(kind==='report')info([], '按渲染器生成 HTML 与文本。运行记录可查看报告原件、引用、风险及图表。调试仅验证渲染，不保存报告。');
    if(kind==='delivery')info([['当前通道',transports[policy?.transport] || '未读取配置'],['合成数据',
      policy?.allow_synthetic==null?'未读取配置':policy.allow_synthetic?'允许投递':'禁止投递']],
      '单步调试不投递。通知与收件地址仅用于当次运行。结果不确定时先核对回执。');
  }

  function zoomChart(image,caption,text){
    if(!image.isConnected)return;
    const dialog=text(document.body,'dialog','','plugin-dialog workflow-run-dialog workflow-figure-view');
    dialog.setAttribute('aria-label',image.alt);
    const header=text(dialog,'header','','plugin-dialog-head');
    text(header,'strong',image.alt);
    const close=text(header,'button','关闭');
    close.type='button';close.onclick=()=>dialog.close();
    const frame=text(dialog,'div','');
    frame.tabIndex=0;frame.setAttribute('role','region');frame.setAttribute('aria-label','图表，可横向滚动');
    frame.append(image.cloneNode());
    if(caption)text(dialog,'p',caption,'hint');
    dialog.onclose=()=>dialog.remove();
    dialog.showModal();
  }

  function receipt(host,{node,workflow,events,tools,input,result,data,state,typed},{text,terms,nodeSection}){
    const kind=node?.data.type;
    if(!kind || (typed && !['delivery','trained_prediction'].includes(kind)))return false;
    const system=workflow?.mode==='system';
    const last=type=>events.findLast(row=>row.kind===type);
    const analysis=data?.analysis, report=last('report'), archive=last('forecast');
    const notes=events.filter(row=>row.kind==='adjustment' && row.label);
    const step=last('step'), skipped=state==='skipped' || step?.status==='skipped';
    const detail=(base,label,rows)=>{
      const block=text(base,'details','','workflow-proof-detail');
      text(block,'summary',label);
      if(rows?.length)block.append(terms(rows));
      return block;
    };
    let section;
    function show(title,rows,hint){
      section=nodeSection(host,title);
      section.dataset.predictionReceipt=kind;
      if(rows.length)section.append(terms(rows));
      if(hint)text(section,'p',hint,'hint');
    }
    if(kind==='trained_prediction'){
      const source=last('trained_prediction') || result?.source;
      const p=result?.prediction;
      if(!source && !p)return false;
      show(workflow?.debug?'临时推理 · 未登记':'训练模型推理',[
        ['标的',p?.subject || source?.subject],['排序分数',result?.score ?? p?.value],
        ['周期',horizon(p?.horizon || source?.horizon)],['数据标记',origin(source?.synthetic ?? p?.synthetic)],
        ['算法',source?.algorithm],['模型版本',source?.model_version ?? p?.model_version],
        ['数据日期',source?.data_date],['截止时点',source?.cutoff],['快照',source?.snapshot],
        ['预测编号',p?.prediction_id]],source?.training_performed===false?'本次使用已有训练版本完成推理，未重新训练。':'');
    }else if(kind==='input' || kind==='validation'){
      const m=result?.material || step?.summary?.material;
      if(!m)return false;
      show(kind==='input'?'已读取的预测资料':'校验通过的资料',[
        ['标的',join([m.subject,origin(m.synthetic)])],['模型版本',m.model_version],
        ['生成时刻',m.generated_at],['有效期至',m.valid_until],['周期',horizon(m.horizon)],
        ['事实',m.facts?m.facts+' 条，来自 '+m.sources+' 个来源':'未提供（可选）'],
        ['最晚可用',m.latest_available_at],['序列',join([simpleSeries(m.series),m.unit]) || '未提供（可选）'],
        ['评价定义',m.has_definition?'已提供':'未提供']]);
    }else if(kind==='forecast'){
      const value=archive || (result?.forecast_id?result:null);
      const frozen=value?.forecast_id && value.forecast_id===analysis?.forecast_evidence?.forecast_id?analysis.forecast_evidence:null;
      const d=frozen?.definition;
      show('预测归档回执',[
        ['本次归档',value?.created===true?'已新建':value?.created===false?'复用已有归档':skipped?'已跳过':'尚无归档回执'],
        ['模型版本',value?.model_version],['生成时刻',value?.generated_at],['归档时刻',value?.registered_at ?? frozen?.registered_at],
        ['评价指标',join([value?.metric ?? d?.metric,value?.unit ?? d?.unit])],
        ['目标时点',value?.target_at ?? d?.target_at],['时区',value?.timezone ?? d?.timezone],
        ['平盘阈值',d?.flat_tolerance],['比较基准',reference(d?.reference,d?.unit)],
        ['基准可用',value?.reference_available_at ?? d?.reference?.available_at]],
        skipped?(step?.reason || '本次运行没有执行预测归档。'):'');
      if(value)detail(section,'核对归档编号',[['预测归档',value.forecast_id],['内容版本',value.forecast_record_id ?? frozen?.integrity_id]]);
    }else if(kind==='retrieval'){
      const finished=tools.filter(tool=>tool.status==='completed' && tool.tool_counts);
      const returned=finished.reduce((sum,item)=>sum+(item.tool_counts?.fact_count ?? 0),0);
      const series=result?.series;
      show('上下文补查',[
        ['工具尝试',tools.length+' 次'],['重试次数',last('node_result')?.retries],
        ['返回事实',finished.length?returned+' 条':null],
        ['下游事实',Number.isInteger(result?.facts)?result.facts+' 条':null],
        ['下游序列',Array.isArray(series)?series.map(row=>seriesNames[row.kind]+' '+row.points+' 点').join('、') || '无':null]],
        skipped?step?.reason || '本轮未调用上下文工具。':state==='degraded'?'补查未完整返回，后续步骤使用已有资料。':'');
      for(const row of tools){
        const count=row.tool_counts;
        const label=join([row.tool || '工具',({completed:'已返回',failed:'失败',running:'运行中'})[row.status] || row.status,row.code]);
        const list=detail(section,label,[['输入参数',row.input_keys?.join('、') || (count?count.argument_count+' 项':null)],
          ['返回事实',count?.fact_count],['返回点数',count?.point_count],['耗时',row.duration_ms!=null?row.duration_ms+' ms':null],
          ...Object.entries(row.series_use || {}).map(([key,item])=>[seriesNames[key],
            item.points+' 点 · '+({added:'已补充',kept_input:'保留已有序列',unit_mismatch:'单位不同，未采用'})[item.status]])]);
        list.open=tools.length===1 || row.status==='failed';
      }
    }else if(kind==='tool' && result?.tool && typeof result.ready==='boolean'){
      const rows={
        prediction_check:[['标的',result.subject],['版本',result.model_version],['周期',horizon(result.horizon)],
          ['生成时刻',result.generated_at],['有效期至',result.valid_until],['置信度',result.confidence ?? '未提供']],
        facts_audit:[['事实条数',result.count],['来源',result.sources?.join('、')],['最近观测',result.latest_observation]],
        series_audit:[['单位',result.unit],...(result.series || []).map(item=>[seriesNames[item.kind],item.points+' 点 · '+item.source])],
        forecast_history:[['匹配记录',result.row_count],['标的',result.subject]],
        forecast_performance:[['评价截止',result.as_of],['归档数量',result.archive_count],['配对样本',result.paired_count],
          ...(result.facts || []).map(item=>[item.name,item.value+' '+item.unit])],
        mail_check:[['本轮通知',result.requested?'已授权':'关闭'],['交付通道',transports[result.transport] || result.transport],
          ['授权地址',result.authorized+' / '+result.recipients],['合成数据',result.synthetic_allowed?'允许':'禁止']],
      };
      show(result.label || '工具检查',[['检查结果',result.ready?'资料齐备':'资料不足'],...(rows[result.tool] || [])],result.reason);
    }else if(kind==='review' && system){
      const key=node.data.actualKey;
      const leaf=data?.children?.find(row=>row.role===key);
      const review=analysis?.agent_review?.entries?.find(row=>row.step===key);
      const codes=review?.conclusions || leaf?.result?.conclusions || step?.summary;
      show('角色复核',[
        ['复核角色',reviewers[key]],['收到的资料',leaf?.data_fields?.map(name=>({prediction:'原预测',facts:'资料事实'})[name] || name).join('、')],
        ['判断',Array.isArray(codes)?codes.map(code=>codeLabels[code] || code).join('、'):null],
        ['引用编号',(review?.evidence_ids || leaf?.result?.evidence_ids)?.join('、')],
        ['限制',review?.uncertainty?.map(code=>codeLabels[code] || code).join('、')],
        ['失败原因',review?.error || leaf?.error],['工具',leaf?.tools?.join('、')]],
        review?.error?'本次复核失败，汇总未采纳此角色的判断。':'该角色独立复核，最终取舍见结果汇总。');
    }else if(kind==='merge'){
      const review=last('workflow_merge') || (system?analysis?.agent_review:null);
      if(!review){
        if(!skipped)return false;
        show('汇总已跳过',[],step?.reason || '本次没有需要复核的多角色结果。');
      }else{
        const name=key=>system?reviewers[key] || key:join([workflow?.graph?.nodes?.find(n=>n.id===key)?.data?.label,key]);
        const codes=items=>items?.map(code=>codeLabels[code] || code).join('、');
        const count=status=>review.checks.filter(row=>row.status===status).length;
        show('证据与取舍',[
          ['来源步骤',review.entries.length],['判断分组','纳入 '+count('included')+' · 受限 '+count('limited')+' · 排除 '+count('excluded')]],
          '意见与事实分别记录。重复引用同一条资料不增加独立证据。');
        for(const row of review.checks){
          const reason={prediction_match:'引用原预测且方向相符',reviewed:'通过规则校验',insufficient_evidence:'资料不足，列入限制',
            direction_conflict:'与上游方向冲突',missing_prediction:'未引用原预测'}[row.reason];
          const label=join([({included:'纳入',excluded:'排除',limited:'受限'})[row.status],codes([row.code])]);
          const list=detail(section,label,[['依据',reason],['步骤',row.steps.map(name).join('、')],
            ['证据编号',row.evidence_ids?.join('、')],['重复引用',row.shared_evidence_ids?.join('、')]]);
          list.open=row.status!=='included' || row===review.checks[0];
        }
        const roles=detail(section,'逐步核对来源',review.entries.map(row=>[name(row.step),
          row.error?'未采纳 · '+row.error:join([codes(row.conclusions),codes(row.uncertainty),row.evidence_ids?.join('、')])]));
        roles.open=review.entries.some(row=>row.error);
      }
    }else if(kind==='chart'){
      const figures=events.filter(row=>row.kind==='chart');
      if(!figures.length && !result && !skipped)return false;
      const count=figures.length || result?.charts || 0;
      show('本次图表',[],count?count+' 张 · '+(workflow?.debug?'调试预览，未保存报告':'来自本次运行记录'):
        skipped?'本次跳过绘图。':'没有可绘制的序列。');
      for(const [index,event] of figures.entries()){
        const figure=event.figure || (system?analysis?.charts?.[index]:null);
        const title=figure?.title || event.label || '图表 '+(index+1);
        const item=text(section,'figure','','workflow-chart-proof');
        if(event.svg){
          const image=new Image();image.alt=title;
          image.src='data:image/svg+xml;charset=utf-8,'+encodeURIComponent(event.svg);
          const enlarge=text(item,'button','');
          enlarge.type='button';enlarge.setAttribute('aria-label','放大查看'+title);
          enlarge.append(image);text(enlarge,'span','放大查看');
          enlarge.onclick=()=>zoomChart(image,event.caption,text);
        }else text(item,'strong',title);
        if(event.caption)text(item,'figcaption',event.caption,'hint');
        if(figure){
          const renderer=figure.renderer || result?.chart_renderer;
          const info=detail(item,join([figure.unit,renderer,'查看时间轴与来源']),
            Object.entries(figure.series || {}).map(([key,row])=>{
              const points=Array.isArray(row.points)?row.points:null;
              const range=[row.first_at ?? points?.[0]?.at,row.last_at ?? points?.at(-1)?.at].filter(Boolean);
              return [seriesNames[key] || key,join([(points?.length ?? row.points)+' 点',row.source,range.join(' 至 ')])];
            }));
          info.open=figures.length===1;
        }
      }
    }else if(kind==='report'){
      const value=report || result;
      const matches=analysis?.analysis_id && value?.analysis_id===analysis.analysis_id;
      if(!value && !skipped)return false;
      const digest=value?.report_sha256 || (matches?data.report_sha256:null);
      const sections=value?.sections;
      show('报告生成记录',[
        ['保存情况',workflow?.debug?'调试渲染 · 未保存':skipped?'已跳过':digest?'已保存 · 可核对原件':'未记录原件摘要'],
        ['渲染器',value?.report_renderer],['HTML 大小',value?.report_bytes!=null?value.report_bytes+' 字节':null],
        ['文本大小',value?.report_text_bytes!=null?value.report_text_bytes+' 字节':null],
        ['资料与判断',sections?'事实 '+sections.facts+' · 推断 '+sections.inferences+' · 图表 '+sections.charts:null],
        ['风险与建议',sections?'风险 '+sections.risks+' · 限制 '+sections.limitations+' · 建议 '+sections.recommendations:null],
        ['分析编号',value?.analysis_id],['原件 SHA-256',digest]],
        workflow?.debug?'正式运行生成的报告可以从运行记录查看。':null);
      if(matches && analysis.knowledge_evidence?.used_ids?.length)
        detail(section,'实际引用的知识资料',analysis.knowledge_evidence.used_ids.map((id,i)=>['引用 '+(i+1),id]));
    }else if(kind==='delivery'){
      const choice=last('delivery_review')?.action || result?.review;
      const mail=last('mail');
      const status=mail?.status || result?.mail_status || result?.receipt?.status;
      const disposition=({send:'确认投递',skip:'仅保留报告',revise:'退回修改',reject:'拒绝投递',timeout:'超时保留报告'})[choice];
      const waiting=state==='needs_input';
      const counts=result?.delivery_counts || {};
      show('邮件交付回执',[
        ['内容',typed?'变量流程回答':'预测分析报告'],['复核',waiting?'等待本人复核':disposition],
        ['投递状态',status?mailStates[status] || status:skipped || waiting?'未投递':'暂无投递回执'],
        ...Object.entries(counts).map(([key,n])=>[mailStates[key] || key,n+' 个收件人']),
        ['错误码',mail?.code || result?.receipt?.error]],
        skipped?step?.reason:status==='simulated'?'本机模拟，没有外发邮件。':
          status==='uncertain' || counts.uncertain?'结果未确定，请先核对原回执，避免重复投递。':
            status==='submitted'?'邮件服务已受理，最终送达状态未知。':null);
    }
    if(!section)return false;
    for(const note of notes)text(section,'p',note.label,'hint');
    if(kind!=='delivery' && (input!=null || result!=null)){
      const info=detail(section,'查看输入与输出摘要',[['输入',input],['输出',result]]);
      info.dataset.predictionRaw='';
    }
    return true;
  }

  return {locate,inputNavigation,validateMaterial,preflight,deliveryState,withoutDelivery,authorizeDelivery,panel,receipt,runLayout,nextRow,roleName};
})();
