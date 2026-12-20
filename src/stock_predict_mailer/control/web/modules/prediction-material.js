/* 只编辑本轮输入的副本。预测、训练身份与复盘口径沿用来源，不在这里推断数值或采集时点。 */
window.PredictionMaterial=(()=>{
  const titles={facts:'客观事实',observed:'历史观测',forecast:'本轮预测',backtest:'历史预测'};
  const record=value=>value && typeof value==='object' && !Array.isArray(value);
  function number(value,field){
    if(typeof value==='number' && Number.isFinite(value))return value;
    if(typeof value==='string' && /^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?$/i.test(value.trim())
      && Number.isFinite(Number(value)))return Number(value);
    throw Object.assign(Error('请输入有限数字。空值和布尔值不能代替数字。'),{field});
  }
  function draft(raw){
    const data=structuredClone(raw?.prediction_id?{prediction:raw}:raw);
    const p=data?.prediction, types=new WeakMap();
    if(!p?.prediction_id || !p.subject)throw Error('请先载入含标的的预测，再编辑本轮资料。');
    if(data.context!=null && (!record(data.context) || !Array.isArray(data.context.facts)))
      throw Error('请先在预测输入里将 context.facts 修正为事实列表。');
    if(data.chart_data!=null && !record(data.chart_data.series))throw Error('请先修正 chart_data.series 格式。');
    const series=kind=>data.chart_data?.series[kind];
    const rows=kind=>kind==='facts'?data.context?.facts ?? []:series(kind)?.points ?? [];
    for(const [kind,title] of Object.entries(titles)){
      if((kind!=='facts' && series(kind)!==undefined && !Array.isArray(series(kind)?.points)) || rows(kind).some(item=>!record(item)))
        throw Error('请先在预测输入里修正'+title+'的列表格式。');
    }
    for(const row of rows('facts'))types.set(row,typeof row.value==='string'?'text':'number');
    function type(row,choice){
      if(choice)types.set(row,choice);
      return types.get(row) || 'number';
    }
    function add(kind){
      if(kind==='facts'){
        data.context??={schema_version:'1',context_id:'manual-'+crypto.randomUUID(),subject:p.subject,facts:[]};
        data.context.facts.push({id:'fact-'+crypto.randomUUID()});
      }else{
        if(rows(kind).length>=120)throw Error('每组最多 120 个点。');
        data.chart_data??={unit:p.value_unit||'',series:{}};
        data.chart_data.series[kind]??={source:'',points:[]};
        series(kind).points.push({});
      }
    }
    function remove(kind,index){
      const entries=rows(kind);
      if(!entries.length)return;
      entries.splice(index,1);
      if(entries.length)return;
      if(kind==='facts')delete data.context;
      else{
        delete data.chart_data.series[kind];
        if(!Object.keys(data.chart_data.series).length)delete data.chart_data;
      }
    }
    function output(){
      const result=structuredClone(data);
      for(const kind of Object.keys(titles)){
        const facts=kind==='facts';
        rows(kind).forEach((row,i)=>{
          const path=facts?'context.facts.'+i:'chart_data.series.'+kind+'.points.'+i;
          const entry=facts?result.context.facts[i]:result.chart_data.series[kind].points[i];
          if(facts && type(row)==='text')entry.value=String(row.value??'');
          else entry.value=number(row.value,path+'.value');
          if(kind==='forecast')for(const key of ['lower','upper']){
            if(entry[key]==='')delete entry[key];
            if(Object.hasOwn(entry,key))entry[key]=number(entry[key],path+'.'+key);
          }
        });
      }
      return result;
    }
    return {data,rows,series,type,add,remove,output};
  }
  function open(field,{current,replace,validate,initial}){
    const original=field.value, model=draft(JSON.parse(original));
    const {data,rows}=model, p=data.prediction, parent=field.closest('dialog');
    let kind=initial||'facts', index=0, pending;
    const dialog=document.createElement('dialog');
    dialog.className='plugin-dialog workflow-run-dialog';
    dialog.dataset.predictionMaterial='';
    dialog.setAttribute('aria-labelledby','material-title');
    dialog.innerHTML=`<form novalidate>
      <h3 id="material-title">编辑事实与序列</h3>
      <div class="basis-summary"><strong></strong><span></span><span></span></div>
      <div data-workflow-run-fields>
        <label>资料分组<select name="group"></select></label>
        <label>当前记录<select name="entry"></select></label>
        <div class="actions"><button class="btn tiny" type="button" data-add>新增</button>
          <button class="btn tiny" type="button" data-remove>移除此条</button></div>
      </div>
      <p class="hint" data-tips></p>
      <div data-workflow-run-fields data-fields></div>
      <p class="hint">时间须带时区，例如 2026-01-05T15:00:00+08:00。校验只检查本轮输入，应用后请重新确认邮件授权。</p>
      <p id="material-issue" role="alert"></p>
      <div class="actions"><button type="submit" class="btn primary">校验并应用</button>
        <button type="button" class="btn" data-cancel>取消</button></div></form>`;
    const get=selector=>dialog.querySelector(selector), form=get('form'), group=form.elements.group, entry=form.elements.entry;
    const add=get('[data-add]'), remove=get('[data-remove]'), submit=get('[type=submit]'), issue=get('[role=alert]');
    const fields=get('[data-fields]'), hints=get('[data-tips]'), nav=get('.basis-summary');
    nav.firstChild.textContent=[p.subject,p.synthetic?'合成数据':'上游预测',p.model_version].filter(Boolean).join(' · ');
    nav.children[1].textContent='生成时点 '+p.generated_at;
    nav.children[2].textContent=p.value==null?'未提供目标值':'目标值 '+p.value+' '+(p.value_unit||'');
    const active=()=>current() && parent.open && dialog.open && field.value===original;
    function clear(){
      pending?.abort();pending=null;
      submit.disabled=false;submit.textContent='校验并应用';
      const invalid=get('[aria-invalid]');
      invalid?.removeAttribute('aria-invalid');invalid?.removeAttribute('aria-describedby');
      issue.textContent='';submit.parentElement.before(issue);
    }
    function render(){
      clear();
      fields.replaceChildren();
      group.replaceChildren();
      for(const [key,title] of Object.entries(titles))group.add(new Option(title+' · '+rows(key).length,key));
      group.value=kind;
      const facts=kind==='facts', list=rows(kind), item=list[index];
      const full=!facts && list.length>=120;
      add.textContent=full?'已达 120 点':facts?'新增事实':'新增数据点';
      add.disabled=full;
      remove.disabled=entry.disabled=!item;
      entry.replaceChildren();
      if(!item)entry.add(new Option('暂无记录',''));
      const desc=(row,i)=>(i+1)+' · '+String(row.name||row.at||'待填写').slice(0,60)+(row.value==null?'':' · '+String(row.value).slice(0,24));
      const first=Math.max(0,Math.min(index-60,list.length-120)), end=Math.min(first+120,list.length);
      for(let i=first;i<end;i++)entry.add(new Option(desc(list[i],i),i));
      if(item)entry.value=String(index);
      hints.textContent={
        facts:'记录观测时间和真正可获取的时间。可用时间不得早于观测时间。数字代码可选文本以保留前导零。',
        observed:'记录预测生成时已观察到的值。图表单位由三组序列共用，每组最多 120 个不重复时点。',
        forecast:'预测点须晚于生成时点。末值和单位须匹配原预测。可选上下界须成对填写，且包含预测值。',
        backtest:'历史预测的发布时间必须早于对应观测时点。只对同一时点的历史预测和观测进行比较。'
      }[kind]+(item?'':' 本组可选，未提供时不补造记录。');
      if(!item)return;
      function input(key,label,target=item,property=key,options){
        const wrap=document.createElement('label');
        wrap.textContent=label;
        const control=document.createElement(options?'select':key==='value' && facts?'textarea':'input');
        if(options)for(const [value,name] of Object.entries(options))control.add(new Option(name,value));
        if(control.tagName==='TEXTAREA')control.rows=2;
        control.name=key;
        control.required=!['lower','upper'].includes(key);
        control.value=options?model.type(item):target[property]??'';
        control.oninput=()=>{
          clear();
          if(options)model.type(item,control.value);
          else target[property]=control.value;
          entry.selectedOptions[0].textContent=desc(item,index);
          const value=control.value.trim();
          let problem='';
          if(control.required && !value)problem='此项必填。';
          else if(key==='at' || key.endsWith('_at')){
            if(!/(Z|[+-]\d\d:\d\d)$/.test(value) || !Number.isFinite(Date.parse(value)))
              problem='请填写包含时区的完整时间。';
          }else if(value && (['lower','upper'].includes(key) || key==='value' && model.type(item)==='number')){
            try{
              const parsed=number(value,key);
              if(kind==='forecast' && item.value!=null &&
                 (key==='lower' && parsed>Number(item.value) || key==='upper' && parsed<Number(item.value)))
                problem='预测区间须包含预测值。';
            }catch(error){problem=error.message;}
          }
          if(problem)mark(control,problem);
        };
        wrap.append(control);fields.append(wrap);
        return control;
      }
      if(facts){
        input('name','事实名');input('id','事实编号');input('source','资料来源');
        input('value_type','值类型',item,'',{number:'数字',text:'文本'});
        input('value','事实值');input('unit','事实单位');
        input('observed_at','观测时点');input('available_at','可用时点');
      }else{
        input('source','本组来源',model.series(kind));input('unit','所有序列共用单位',data.chart_data);
        input('at',kind==='forecast'?'预测时点':'观测时点');
        input('value',kind==='observed'?'观测值':'预测值');
        if(kind==='backtest')input('issued_at','历史预测发布时间');
        if(kind==='forecast'){input('lower','下界（可选）');input('upper','上界（可选）');}
      }
    }
    function mark(control,message){
      issue.textContent=message;
      if(!control)return;
      control.setAttribute('aria-invalid','true');control.setAttribute('aria-describedby',issue.id);
      control.after(issue);
    }
    function report(error){
      const path=error.field||'';
      const fact=/^context\.facts\.(\d+)(?:\.(\w+))?/.exec(path);
      const series=/^chart_data\.series\.(observed|forecast|backtest)(?:\.points\.(\d+))?(?:\.(\w+))?/.exec(path);
      let key;
      if(fact){kind='facts';index=+fact[1];key=fact[2];}
      if(series){kind=series[1];index=+(series[2]||0);key=series[3];}
      if(path==='chart_data.unit'){
        kind=Object.keys(titles).find(k=>k!=='facts' && rows(k).length)||'observed';
        index=0;key='unit';
      }
      render();
      const control=key && form.elements.namedItem(key);
      const label=control?.closest('label');
      mark(control,(label?titles[kind]+'第 '+(index+1)+' 条 · ':'')+
        (error.name==='TimeoutError'?'校验超时，请重试。':error.message.replace(/^INVALID_INPUT · /,''))+
        (path && !label?' 请取消后核对 '+path+'。':''));
      if(control)control.focus({preventScroll:true});
      (label||issue).scrollIntoView({block:'center'});
    }
    group.onchange=()=>{kind=group.value;index=0;render();};
    entry.onchange=()=>{index=+entry.value;render();};
    add.onclick=()=>{
      model.add(kind);index=rows(kind).length-1;render();
      fields.querySelector('input').focus();
    };
    remove.onclick=()=>{
      model.remove(kind,index);index=Math.max(0,Math.min(index,rows(kind).length-1));render();
      (entry.disabled?add:entry).focus();
    };
    const close=()=>dialog.close();
    get('[data-cancel]').onclick=close;
    dialog.onclose=()=>{
      pending?.abort();
      parent.removeEventListener('close',close);
      dialog.remove();
    };
    parent.addEventListener('close',close,{once:true});
    form.onsubmit=async event=>{
      event.preventDefault();
      if(pending)return;
      if(!active()){close();return;}
      clear();
      const operation=pending=new AbortController();
      submit.disabled=true;submit.textContent='正在校验…';
      try{
        const next=model.output();
        const result=await validate(next,operation.signal);
        if(pending!==operation || !active())return;
        if(result?.valid!==true)throw Error('未能确认资料，请重试。');
        close();replace(next);
      }catch(error){
        if(pending===operation && active())report(error);
      }finally{
        if(pending===operation)clear();
      }
    };
    render();
    document.body.append(dialog);
    dialog.showModal();
  }
  return {draft,open};
})();
