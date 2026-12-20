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

  function preflight(form, field, navigation, graph, scope, current, onError) {
    const historical=graph.nodes.some(node=>node.data.enabled!==false && node.data.type==='tool' &&
      node.data.config?.tool==='forecast_performance');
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
        const {prediction,evaluation_definition,context,chart_data}=value?.prediction_id?{prediction:value}:value || {};
        if(!prediction)throw Error('请先载入预测。只读校验不读取会话中的历史输入。');
        const signal=AbortSignal.any([operation.signal,AbortSignal.timeout(10000)]);
        const result=await api('workflows/predictions/validate','POST',{prediction,evaluation_definition,context,chart_data,historical},signal,scope);
        if(!valid())return;
        const m=result.material;
        const series=Object.entries(m.series).map(([kind,n])=>({observed:'观测',forecast:'预测',backtest:'回测'}[kind]+' '+n+' 点'));
        detail.textContent=['资料通过校验，未创建任务',m.facts?m.facts+' 条事实，'+m.sources+' 个来源':'未提供事实（可选）',
          series.length?series.join('、'):'未提供图表（可选）',
          m.has_definition || historical?'已核对预测时点':'本轮无需归档时点检查'].join(' · ');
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

  return {locate,inputNavigation,preflight,deliveryState,withoutDelivery,authorizeDelivery};
})();
