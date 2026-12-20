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
    function reset(){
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
    return {anchor:label,reset,show(error){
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

  return {locate,inputNavigation};
})();
