/* 先验证编辑副本，任务入口仍独立核对时间、契约和训练版本。 */
window.PredictionBasis = (field, replace, current, scope, initialError) => {
  const original=field.value;
  const raw=JSON.parse(original);
  const data=raw?.prediction_id?{prediction:raw}:raw;
  const p=data?.prediction, d=data?.evaluation_definition;
  if(!p?.horizon || !p.prediction_id || typeof p.synthetic!=='boolean')throw Error('请先载入带周期和合成标记的预测。');
  if(d && (d.schema_version!=='1' || d.reference?.synthetic!==p.synthetic))throw Error('请先检查评价版本及基准的合成标记。');
  const locked=String(p.prediction_id).startsWith('registry-run:');
  const dialog=document.createElement('dialog');
  dialog.className='plugin-dialog workflow-run-dialog';
  dialog.dataset.predictionBasis='';
  dialog.setAttribute('aria-labelledby','basis-title');
  dialog.innerHTML=`<form>
    <h3 id="basis-title">观察区间与复盘口径</h3><p class="hint"></p>
    <div data-workflow-run-fields>
      <label>预测周期<input name="period" type="number" min="1" max="365" step="1" required></label>
      <label>周期单位<select name="periodUnit" required>
        <option value="trading_days">交易日</option><option value="calendar_days">自然日</option><option value="hours">小时</option>
      </select></label>
      <label><span><input name="archive" type="checkbox"> 按下列定义归档预测</span></label>
    </div>
    <section hidden><div data-workflow-run-fields>
      <p class="hint">时间须带时区偏移。目标晚于当前时间，基准须在预测生成时已可用。</p>
      <label>目标时点<input name="target" placeholder="YYYY-MM-DDTHH:mm:ss+08:00"></label>
      <label>时区<input name="timezone" placeholder="Asia/Shanghai"></label>
      <label>评价指标<input name="metric" placeholder="如 close_unadjusted"></label>
      <label>单位<input name="unit"></label>
      <label>平盘阈值<input name="tolerance" type="number" min="0" step="any"></label>
      <label>基准值<input name="reference" type="number" step="any"></label>
      <label>基准来源<input name="source"></label>
      <label>基准观测时间<input name="observed"></label>
      <label>基准可用时间<input name="available"></label>
      <div data-calendar><label>交易日历来源<input name="calendar"></label>
      <label>后续交易日（YYYY-MM-DD，每行一个）<textarea name="sessions" rows="3"></textarea></label>
        <div data-calendar-file>
          <label class="btn tiny">导入日历<input type="file" accept=".json,.csv,.txt" aria-label="导入本地交易日历"></label>
          <small>UTF-8，最多 64 KiB。JSON 含 source、sessions。单列 CSV 或 TXT 请先填来源。</small>
          <div role="status"></div>
          <button type="button" class="btn tiny" data-use-calendar hidden>填入日历</button>
          <button type="button" class="btn tiny" data-dismiss-calendar hidden>放弃导入</button>
        </div>
      </div>
    </div></section>
    <p role="alert" id="basis-problem"></p>
    <div class="actions"><button class="btn primary" type="submit">应用到输入</button>
    <button class="btn" type="button">取消</button></div>
  </form>`;
  const form=dialog.querySelector('form'), f=form.elements;
  form.querySelector('.hint').textContent=[p.subject,p.generated_at,p.synthetic?'合成数据':'上游预测',
    locked?'训练版本的周期只读':'更改周期前请核对上游预测和图表。'].join(' · ');
  const ref=d?.reference;
  const initial={period:p.horizon.value,periodUnit:p.horizon.unit,target:d?.target_at,timezone:d?.timezone??'Asia/Shanghai',
    metric:d?.metric,unit:d?.unit??p.value_unit,tolerance:d?.flat_tolerance,reference:ref?.value,source:ref?.source,
    observed:ref?.observed_at,available:ref?.available_at,calendar:d?.calendar?.source,sessions:Array.isArray(d?.calendar?.sessions)?d.calendar.sessions.join('\n'):''};
  for(const [key,val] of Object.entries(initial))f[key].value=val??'';
  f.period.disabled=f.periodUnit.disabled=locked;
  f.archive.checked=!!d;
  const trading=()=>f.periodUnit.value==='trading_days';
  const submit=form.querySelector('[type=submit]'), alert=form.querySelector('[role=alert]');
  const paths=new Map([
    ['prediction.horizon.value','period'],['prediction.horizon.unit','periodUnit'],
    ...Object.entries({target_at:'target',timezone:'timezone',metric:'metric',unit:'unit',flat_tolerance:'tolerance',
      'reference.value':'reference','reference.source':'source','reference.observed_at':'observed',
      'reference.available_at':'available','calendar.source':'calendar','calendar.sessions':'sessions'})
      .map(([path,name])=>['evaluation_definition.'+path,name])
  ]);
  let pending, marked;
  function clear(){
    pending?.abort();
    pending=null;
    submit.disabled=false;
    submit.textContent='应用到输入';
    marked?.removeAttribute('aria-invalid');
    marked?.removeAttribute('aria-describedby');
    marked=null;
    alert.textContent='';
    submit.closest('.actions').before(alert);
  }
  function invalid(key,message){
    clear();
    const input=key && f.namedItem(key);
    if(input && !input.disabled){
      marked=input;
      input.setAttribute('aria-invalid','true');
      input.setAttribute('aria-describedby',alert.id);
      input.after(alert);
      input.focus({preventScroll:true});
    }
    alert.textContent=message;
    (marked?.closest('label') || alert).scrollIntoView({block:'center'});
  }
  function reveal(){
    if(dialog.open && document.activeElement?.closest('[data-calendar-file]'))
      form.querySelector('[data-calendar-file]').scrollIntoView({block:'center'});
    if(marked && document.activeElement===marked && dialog.open)
      marked.closest('label').scrollIntoView({block:'center'});
  }
  function report(error){
    const message=error.name==='TimeoutError'?'校验超时，输入已保留，请重试。':error.message.replace(/^INVALID_INPUT · /,'');
    invalid(paths.get(error.field),message);
  }
  form.oninput=clear;
  function sync(){
    const section=form.querySelector('section');
    section.hidden=!f.archive.checked;
    section.querySelector('[data-calendar]').hidden=!trading();
    for(const el of section.querySelectorAll('input,textarea')){
      el.disabled=section.hidden || !!el.closest('[hidden]');
      el.required=!el.disabled && el.type!=='file';
    }
  }
  f.archive.onchange=f.periodUnit.onchange=sync;
  sync();
  const close=()=>dialog.close();
  const parent=field.closest('dialog');
  form.querySelector('.actions [type=button]').onclick=close;
  window.addEventListener('resize',reveal);
  dialog.onclose=()=>{
    pending?.abort();
    parent.removeEventListener('close',close);
    window.removeEventListener('resize',reveal);
    dialog.remove();
  };
  parent.addEventListener('close',close,{once:true});
  const active=()=>current() && parent.open && dialog.open && field.value===original;
  const hasCandidate=PredictionCalendar.attach(form,p,active);
  form.onsubmit=async event=>{
    event.preventDefault();
    if(pending)return;
    if(!active()){close();return;}
    clear();
    if(hasCandidate())return invalid(null,'请先填入日历或放弃导入。');
    const val=key=>f[key].value.trim();
    const period=Number(val('period'));
    if(!Number.isInteger(period) || period<1 || period>365 || !val('periodUnit'))return invalid('period','请核对预测周期。');
    if(!locked)p.horizon={value:period,unit:val('periodUnit')};
    if(f.archive.checked){
      for(const key of ['target','observed','available']){
        if(!/(Z|[+-]\d\d:\d\d)$/.test(val(key)) || !Number.isFinite(Date.parse(val(key))))return invalid(key,'请填写带时区的完整时间。');
      }
      for(const key of ['timezone','metric','unit','source'])if(!val(key))return invalid(key,'请填写有效内容。');
      const next={schema_version:'1',target_at:val('target'),timezone:val('timezone'),metric:val('metric'),
        unit:val('unit'),flat_tolerance:Number(val('tolerance')),reference:{value:Number(val('reference')),
          source:val('source'),observed_at:val('observed'),available_at:val('available'),synthetic:p.synthetic}};
      if(trading()){
        const sessions=val('sessions').split(/\s+/);
        if(!val('calendar'))return invalid('calendar','请填写交易日历来源。');
        if(sessions.length!==period || sessions.some((s,i)=>!/^\d{4}-\d{2}-\d{2}$/.test(s) || i && s<=sessions[i-1]))
          return invalid('sessions','请按日期递增填写与预测周期等长的交易日清单。');
        next.calendar={source:val('calendar'),sessions};
      }
      data.evaluation_definition=next;
    }else delete data.evaluation_definition;
    const ticket=pending=new AbortController();
    submit.disabled=true;
    submit.textContent='正在校验…';
    try{
      const signal=AbortSignal.any([ticket.signal,AbortSignal.timeout(10000)]);
      const payload={prediction:p,evaluation_definition:data.evaluation_definition};
      const result=await api('workflows/predictions/validate','POST',payload,signal,scope);
      if(pending!==ticket || !active())return;
      if(result?.valid!==true)throw Error('未能确认复盘口径，请重试。');
      close();
      replace(data);
    }catch(error){
      if(pending===ticket && active())report(error);
    }finally{
      if(pending===ticket)clear();
    }
  };
  document.body.append(dialog);
  dialog.showModal();
  if(initialError)report(initialError);
};
