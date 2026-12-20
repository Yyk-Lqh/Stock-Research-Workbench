/* Keep source forecasts immutable while editing their supporting facts. */
window.ResearchDraft = (() => {
  const raw = $('task-data'), select = $('evaluation-fact');
  const field = name => $('evaluation-' + name);
  const finite = value => typeof value === 'number' && Number.isFinite(value);
  const timestamp = value => typeof value === 'string' && /(Z|[+-]\d\d:\d\d)$/i.test(value) ? Date.parse(value) : NaN;
  const local = value => {
    const d = new Date(timestamp(value));
    return finite(d.getTime()) ? new Date(+d - d.getTimezoneOffset()*60000).toISOString().slice(0,-1) : '';
  };
  function read() {
    try {
      const data = JSON.parse(raw.value || '{}');
      if (data && typeof data === 'object' && !Array.isArray(data)) return data;
    } catch (_) { /* Preserve incomplete edits in the raw editor. */ }
    notice('请先修正原始 JSON，再回填表单。原文已保留。', true);
  }
  function put(data) {
    raw.value = JSON.stringify(data, null, 2);
    draftSchedule();
    window.AnalysisInput?.update();
  }
  function context(data, subject, demo) {
    if (!facts.length) return null;
    const prior = data.context;
    return {schema_version:'1',context_id:'console-ctx',...prior,
      subject:demo ? subject : prior?.subject || subject, facts};
  }
  function sync(target) {
    const prior = read();
    if (!prior) return;
    const prediction = numericPrediction || readPrediction();
    const p = prior.prediction;
    if (p && p.synthetic !== prediction.synthetic && (facts.length || prior.chart_data)) {
      $('p-synthetic').checked = Boolean(p.synthetic);
      notice('已有事实或图表与原数据标记绑定。请新建研究或导入同一来源的资料。',true);
      return;
    }
    const demo = prior.context?.context_id === 'console-demo' && p?.synthetic && prediction.synthetic;
    const changed = target === $('p-subject') && p?.subject && p.subject !== prediction.subject;
    if (changed) {
      // Never relabel a numeric target or confidence as a forecast for another security.
      $('p-value').value = $('p-unit').value = $('p-confidence').value = '';
      delete prediction.value;
      delete prediction.value_unit;
      prediction.confidence = null;
      if (!p.synthetic) { setDirection(''); delete prediction.direction; }
      if (p.value !== undefined || p.confidence != null || (!p.synthetic && p.direction))
        notice('标的已改变。请按新标的重新填写预测结果，并核对来源。');
    }
    const payload = {prediction,context:context(prior,prediction.subject,demo)};
    if (prior.chart_data) {
      if (demo || (p?.subject === prediction.subject && p?.model_version === prediction.model_version &&
          p?.value === prediction.value && p?.value_unit === prediction.value_unit &&
          p?.direction === prediction.direction && p?.horizon?.unit === prediction.horizon.unit &&
          p?.horizon?.value === prediction.horizon.value)) payload.chart_data = prior.chart_data;
      else notice('预测已改变，原图表不再适用。请重新核对数据来源。');
    }
    if (!changed && prior.evaluation_definition) notice('预测已更新。本轮如需归档，请重新核对评价定义。');
    put(payload);
    window.ForecastUI?.restore(payload);
    return true;
  }
  function changeFacts(edit, refresh = false) {
    const data = read();
    if (!data) return false;
    const p = data.prediction || window.AnalysisInput?.currentPrediction();
    edit();
    data.context = context(data, p?.subject || $('p-subject').value.trim());
    if (refresh) renderFacts();
    put(data);
    return true;
  }
  function factRow(fact, index) {
    const row = document.createElement('div');
    row.className = 'fact-row';
    row.dataset.index = index;
    text(row,'span',fact.id,'fid').title = '事实编号，报告里用它引用';
    const make = (key,label,date = false) => {
      const host = text(row,'label','','field');
      text(host,'span',label);
      const input = document.createElement('input');
      input.dataset.factField = key;
      if (date) { input.type = 'datetime-local'; input.step = 'any'; }
      input.value = date ? local(fact[key]) : fact[key] ?? '';
      input.oninput = () => changeFacts(() => {
        const v = input.value;
        if (date) fact[key] = isoFromLocal(v) || '';
        else if (key === 'value' && /^[+-]?(?:\d+\.?\d*|\.\d+)(?:e[+-]?\d+)?$/i.test(v.trim()) && finite(Number(v))) fact[key] = Number(v);
        else fact[key] = v;
      });
      if (date) input.onchange = input.oninput;
      host.append(input);
    };
    make('name','名称'); make('value','数值'); make('unit','单位'); make('source','来源');
    make('observed_at','观测时间',true); make('available_at','数据可用时间',true);
    const drop = text(row,'button','×','drop');
    drop.type = 'button';
    drop.title = '删除这条事实';
    drop.setAttribute('aria-label','删除事实 ' + fact.id);
    drop.onclick = () => {
      if (changeFacts(() => facts.splice(index,1),true))
        ($('facts').children[index]?.querySelector('.drop') || $('fact-add')).focus();
    };
    return row;
  }
  function renderFacts() {
    const host = $('facts');
    host.replaceChildren();
    if (!facts.length) text(host,'p','还没有客观事实。分析会明确写出「缺少客观事实」。','facts-empty');
    else for (const [i,fact] of facts.entries()) host.append(factRow(fact,i));
    $('fact-count').textContent = facts.length+' 条';
  }
  $('fact-add').onclick = () => {
    const ids = new Set(facts.map(f => f.id));
    let n = 1, id;
    do { id = 'F-' + String(n++).padStart(2,'0'); } while (ids.has(id));
    if (changeFacts(() => facts.push({id,name:'',value:'',unit:'',source:'',observed_at:'',available_at:''}),true))
      $('facts').lastElementChild.querySelector('input').focus();
  };
  $('p-clear-direction').onclick = () => { setDirection(''); sync(); };
  function eligible(data) {
    const p = data?.prediction, ctx = data?.context;
    if (!p || p.subject !== ctx?.subject || !Array.isArray(ctx?.facts)) return [];
    const unit = field('unit').value.trim() || p.value_unit;
    const valid = s => typeof s === 'string' && s.trim();
    return ctx.facts.filter(f => valid(f?.id) && valid(f.name) && valid(f.source) && finite(f.value) &&
      valid(f.unit) && (!unit || f.unit === unit) &&
      timestamp(f.observed_at) <= timestamp(f.available_at) && timestamp(f.available_at) <= timestamp(p.generated_at));
  }
  function choices(data) {
    const rows = eligible(data), prior = select.value;
    const items = rows.map(f => [f.id, f.id+' · '+f.name+' · '+f.value+' '+f.unit+' · '+f.source]);
    items.unshift(['',rows.length ? '选择一条事前事实' : '没有时点与单位均符合的数值事实']);
    if (items.some(([id,label],i) => select.options[i]?.value !== id || select.options[i]?.text !== label) ||
        select.options.length !== items.length) {
      select.replaceChildren(...items.map(([id,label]) => new Option(label,id)));
      select.value = rows.some(f => f.id === prior) ? prior : '';
    }
    field('use-fact').disabled = select.disabled = !rows.length;
  }
  function written(message) {
    field('target').dispatchEvent(new Event('input',{bubbles:true}));
    field('status').textContent = message;
  }
  field('use-fact').onclick = () => {
    const matches = eligible(read()).filter(f => f.id === select.value);
    if (matches.length !== 1) {
      field('status').textContent = '请选择一条编号唯一、单位和时点一致的数值事实。';
      select.focus(); return;
    }
    const f = matches[0], entries = {reference:f.value,observed:f.observed_at,available:f.available_at,source:f.source,unit:f.unit};
    if (Object.entries(entries).some(([k,v]) => field(k).value && field(k).value !== String(v)) &&
        !confirm('用所选事实替换已填的基准值、时点和来源？')) return;
    for (const [k,v] of Object.entries(entries)) field(k).value = v;
    written('已从 '+f.id+' 复制基准及来源。请核对指标口径，后续修改事实不会自动改写基准。');
  };
  function closeTarget(p) {
    const {value:n,unit} = p.horizon || {}, t = timestamp(p.generated_at);
    if (!Number.isInteger(n) || n < 1 || n > 365 || !finite(t)) return '';
    if (unit === 'hours') {
      const subms = p.generated_at.match(/\.\d{3}(\d+)/)?.[1] || '';
      return new Date(t+n*3600000).toISOString().replace('Z',subms+'Z');
    }
    const sessions = lines(field('sessions').value);
    const day = unit === 'calendar_days' ? new Date(t+8*3600000+n*86400000).toISOString().slice(0,10) :
      unit === 'trading_days' && sessions.length === n ? sessions.at(-1) : '';
    return /^\d{4}-\d\d-\d\d$/.test(day) ? day+'T15:00:00+08:00' : '';
  }
  field('close').onclick = () => {
    const p = read()?.prediction;
    if (!p) { field('status').textContent = '请先填写本轮预测。'; return; }
    const preset = {unit:'CNY',timezone:'Asia/Shanghai',metric:'close_unadjusted'};
    if ((p.value_unit && p.value_unit !== 'CNY') || Object.entries(preset).some(([k,v]) => field(k).value && field(k).value !== v)) {
      field('status').textContent = '本轮指标、单位或时区与不复权收盘价不符。请核对后手动填写。'; return;
    }
    for (const [k,v] of Object.entries({...preset,target:closeTarget(p)})) if (!field(k).value) field(k).value = v;
    written(field('target').value ? '请核对目标时间和交易日，补充平盘阈值及事前基准。' :
      '请先填写与周期等长的后续交易日，再补全目标。不会猜测交易日。');
  };
  function update(result) {
    const {input,prediction:p,issues} = result;
    choices(input);
    $('p-clear-direction').disabled = Boolean(numericPrediction) || !currentDirection();
    $('prediction-issued').textContent = input?.prediction?.generated_at ?
      '生成时间 '+fmt(p.generated_at)+'。修改预测会生成新编号，编辑事实保留原预测。' : '';
    const issue = issues[0], def = input && window.ForecastUI?.definitionIssue(input);
    $('research-title').textContent = p?.subject ? p.subject+' · '+(input?.evaluation_definition ? '预测归档' : '研究分析') : '准备本轮研究';
    $('research-help').textContent = issue?.message || def?.message ||
      (input?.evaluation_definition ? '请核对资料和授权，发送后生成报告并保留本轮预测。' :
        '如需到期复盘，请先启用事前评价。检查资料不会发起任务。');
    $('research-next').textContent = issue ? '补充资料' : def ? '核对定义' : '分析前检查';
    $('research-next').onclick = () => {
      if (issue || def) AnalysisInput.locate(issue?.field || field(def.id));
      else AnalysisCheck.open();
    };
  }
  return {renderFacts,sync,update};
})();
