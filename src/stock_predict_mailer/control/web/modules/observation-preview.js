/* Explicit local imports; preview responses never become archive receipts. */
window.ObservationPreview = (() => {
  let active = null;
  const MAX = 256 * 1024;
  function clear() { if (active) { ++active.version; active.root.remove(); active = null; } }
  // Receipts and previews share the same archived score. The unchanged
  // reference is the only baseline assumed for a single observation.
  function metrics(container, m, actual, record) {
    const host = text(container,'div','','review-score');
    const values = text(host,'dl','','review-values');
    values.setAttribute('aria-label','预测与到期观测对照');
    const p = record.prediction, directions = {up:'上涨', down:'下跌', flat:'持平'};
    const cell = (label, value, numeric=true) => {
      const group = text(values,'div','');
      text(group,'dt',label);
      const dd = text(group,'dd',String(value));
      if (numeric) text(dd,'small',' '+m.unit);
    };
    if (p.value != null) cell('预测值',p.value);
    else cell('预测方向',directions[p.direction],false);
    cell('实际观测',actual.value);
    cell('事前基准',record.definition.reference.value);
    const direction = p.direction ? '预测方向：'+directions[p.direction]+' · ' : '';
    text(host, 'p', `${direction}实际方向：${directions[m.realized_direction]} · 方向匹配：${m.direction_correct == null ? '未提供方向预测' : m.direction_correct ? '是' : '否'}`);
    text(host, 'p', `相对事前基准的变动：${m.change_from_reference} ${m.unit}`);
    if (m.absolute_error == null) {
      text(host, 'p', '未提供数值预测，无法比较数值误差。', 'hint');
      return;
    }
    text(host, 'p', `绝对误差：${m.absolute_error} ${m.unit} · 有符号误差（实际值减预测值）：${m.signed_error} ${m.unit}`);
    const percent = m.absolute_error / Math.abs(actual.value) * 100;
    const relative = actual.value === 0 ? '实际值为零，无法计算' : Number.isFinite(percent) ? `${Number(percent.toPrecision(5))}%` : '超出数值范围';
    text(host, 'p', `绝对相对误差：${relative} · 假设基准值不变时的绝对误差：${Math.abs(m.change_from_reference)} ${m.unit}`);
  }
  function marketEvidence(host, details, trace, saved) {
    if (!trace) return;
    const source = trace.fallback ? '备用来源' : '首选来源';
    text(host, 'p', `${saved ? '首次保存的日线查询' : '本次日线查询'} · ${source} · ${trace.provider}`, 'hint');
    text(host, 'p', '采集时间 '+ForecastReview.stamp(trace.collected_at), 'hint');
    text(details, 'p', `来源编号 ${trace.source_id} · 发起查询 ${trace.queried_at} · 采集 ${trace.collected_at}`, 'hint');
  }
  function mount(host, tid, view, current, saved) {
    clear();
    const r = view.record, d = r.definition, p = r.prediction;
    const root = document.createElement('details'); root.className = 'observation-preview';
    text(root, 'summary', '填写或导入观测并预览');
    text(root, 'p', '仅填写来源已公布的实际数据。预览不会保存回执，刷新同一预测时保留输入，离开详情时清空。', 'hint mt-14');
    const form = document.createElement('div'); form.className = 'stack mt-14'; root.append(form);
    const field = (label, tag, id, parent = form) => {
      const box = text(parent, 'label', '', 'field'); text(box, 'span', label);
      const node = document.createElement(tag); node.id = id; node.autocomplete = 'off'; box.append(node); return node;
    };
    const method = field('录入方式', 'select', 'observation-method');
    method.add(new Option('填写观测表单', 'form')); method.add(new Option('导入或粘贴 JSON / CSV', 'import'));
    if (view.market_observation) method.add(new Option('从授权行情核对收盘价', 'market'));
    const market = text(form, 'div', '', 'stack'); market.id='observation-market';
    const manual = text(form, 'div', '', 'stack');
    text(manual, 'strong', `${p.subject} · ${ForecastReview.metric(d.metric)}（${d.unit}） · ${p.synthetic ? '仅限合成数据' : '仅限真实数据'}`);
    text(manual, 'p', `观测时点已锁定为目标时间 ${ForecastReview.stamp(d.target_at)}。参考值 ${d.reference.value} ${d.unit}（${d.reference.source}）。`, 'hint');
    const value = field(`实际观测值（${d.unit}）`, 'input', 'observation-value', manual);
    value.type = 'number'; value.step = 'any'; value.required = true;
    const available = field('数据可用时间（含时区）', 'input', 'observation-available', manual);
    available.placeholder = 'YYYY-MM-DDTHH:mm:ss+08:00'; available.required = true;
    const atTarget = action('确认数据在目标时点已可用', () => {
      available.value = d.target_at; invalidate(); available.focus();
    });
    atTarget.id = 'observation-at-target'; manual.append(atTarget);
    const source = field('数据来源与口径说明', 'input', 'observation-source', manual);
    source.required = true; source.maxLength = 1000; source.placeholder = '填写来源、记录编号或查询依据';
    const imports = text(form, 'div', '', 'stack');
    const file = field('选择观测文件（UTF-8，最大 256 KiB）', 'input', 'observation-file', imports); file.type = 'file'; file.accept = '.json,.csv,application/json,text/csv';
    const format = field('观测格式', 'select', 'observation-format', imports);
    for (const [value, label] of [['json','完整观测 JSON'],['csv','单条观测 CSV']]) format.add(new Option(label, value));
    const raw = field('观测原文', 'textarea', 'observation-content', imports); raw.rows = 8; raw.spellcheck = false; raw.className = 'mono'; raw.maxLength = MAX;
    const contract = document.createElement('details'); contract.className = 'advanced'; imports.append(contract);
    text(contract, 'summary', '查看观测字段与匹配要求');
    text(contract, 'p', 'schema_version,subject,metric,unit,value,observed_at,available_at,source,synthetic', 'mono');
    text(contract, 'p', `需要匹配：${r.prediction.subject}；${d.metric}；${d.unit}；观测时点 ${d.target_at}；${r.prediction.synthetic ? '合成数据' : '真实数据'}。`, 'hint');
    text(contract, 'p', 'JSON 使用布尔值；CSV 第一行使用上述字段名，只提供一条数据，synthetic 为小写 true 或 false。来源与可用时间须由提供方明确声明。', 'hint');
    const cutoff = field('评价截止时点（可留空，填写时须含时区）', 'input', 'observation-as-of'); cutoff.placeholder = '留空使用现在；或填写带 Z / +08:00 的时间';
    const button = document.createElement('button'); button.type = 'button'; button.className = 'btn'; button.id = 'observation-preview'; button.textContent = '校验并预览'; form.append(button);
    const status = text(form, 'p', '尚未预览。请填写表单或导入完整观测。', 'hint'); status.id = 'observation-status'; status.setAttribute('role', 'status');
    const output = document.createElement('section'); output.id = 'observation-result'; output.hidden = true; output.setAttribute('aria-label', '观测评估预览'); form.append(output);
    const state = {root, version:0, busy:false, loading:false, importVersion:0, imported:null}; active = state; host.append(root);
    const scope = {...AnalysisMode.capture(), mode:view.mode};
    const live = () => active === state && current() && root.isConnected;
    const message = (value, error = false) => { status.textContent = value; status.classList.toggle('observation-error', error); };
    function invalidate() {
      ++state.version; output.replaceChildren(); output.hidden = true;
      const pending = method.value==='market' && !candidate;
      message(pending ? '请先核对并明确采用候选观测。' : state.busy ? '输入已变化，当前请求结束后可重新预览。' : '输入已变化，请重新校验并预览。');
    }
    let queryEpoch=0, candidate=null;
    const queryStatus=text(market,'p','','hint');
    queryStatus.setAttribute('role','status');
    const choices=text(market,'div','','stack');
    function describeQuality(result) {
      const quality=result.quality || {};
      const notes = [[quality.excluded_suspended,'停牌'],[quality.excluded_unavailable,'未发布'],
        [quality.excluded_future,'晚于目标日'],[quality.duplicate_rows,'重复']].filter(([n])=>n);
      return notes.length ? '已排除或合并'+notes.map(([n,label])=>label+' '+n+' 条').join('、')+'。' : '';
    }
    async function readSources() {
      const epoch=++queryEpoch;
      const current=()=>epoch===queryEpoch && live() && method.value==='market';
      candidate=null; choices.replaceChildren(); invalidate();
      queryStatus.textContent='正在核对已安装的工具和来源…';
      try {
        const catalog=await api('memory/tools','GET',undefined,undefined,scope);
        if (!current()) return;
        const tool=catalog.tools.find(item=>item.id==='stock:market_context');
        if (!tool?.installed) throw Error('请先在常用工具中安装「沪深收盘行情」，也可改用手动录入。');
        if (!tool.available || !tool.market_revision) throw Error(tool.reason || '没有可用的日线来源。');
        const providers=catalog.market.sources.filter(item=>item.bars).map(item=>item.label);
        if (!providers.length) throw Error('当前来源不提供历史收盘价。');
        text(choices,'strong',p.subject+' · 不复权收盘价（CNY）');
        text(choices,'p','目标时点 '+ForecastReview.stamp(d.target_at)+'。仅接受'+(p.synthetic?'合成':'声明真实的')+'数据。','hint');
        queryStatus.textContent='确认后将向以下来源按顺序查询该证券截至目标日的日线。'+providers.join(' → ');
        const query=action('授权本次查询',async()=>{
          if (!current() || state.busy) return;
          invalidate();
          queryStatus.textContent='正在查询日线并核对目标时点…';
          try {
            const result=await api('tasks/'+encodeURIComponent(tid)+'/forecast/market-observation','POST',
              {subject:p.subject,market_revision:tool.market_revision,forecast_record_id:r.integrity_id},undefined,scope);
            if (!current()) return;
            if (result.forecast_record_id!==r.integrity_id) throw Error('原预测已变化，请重新打开详情。');
            if (result.state!=='candidate') throw Error(result.reason+describeQuality(result));
            const point=result.observation;
            choices.replaceChildren();
            queryStatus.textContent='已取得候选观测，请核对来源和时间。尚未采用或保存。';
            text(choices,'strong',point.subject+' · '+point.value+' '+point.unit+' · '+(point.synthetic?'合成数据':'来源声明真实'));
            text(choices,'p',point.source+(result.fallback?'（备用来源）':''));
            for (const [name,stamp] of [['观测',point.observed_at],['可用',point.available_at],['采集',result.collected_at]]) {
              text(choices,'p',name+'时间 '+ForecastReview.stamp(stamp),'hint').title=stamp;
            }
            text(choices,'p',describeQuality(result)+'来源声明未经独立认证。候选仅在本机临时保留 '+result.expires_in/60+' 分钟。','hint');
            const use=action('采用这条观测',()=>{
              if (!current() || state.busy) return;
              candidate=result.candidate_id;
              invalidate(); use.remove();
              queryStatus.textContent='已采用本次行情。下一步请校验并预览。';
              button.focus();
            });
            use.id='observation-adopt'; choices.append(use,action('重新核对来源',readSources)); use.focus();
          } catch (error) { failed(error); }
        });
        query.id='observation-query'; choices.append(query);
      } catch (error) { failed(error); }
      function failed(error) {
        if (!current()) return;
        candidate=null; queryStatus.textContent=error.message;
        const retry=action('重新核对来源',readSources);
        choices.replaceChildren(retry); retry.focus();
      }
    }
    function showMethod() {
      manual.hidden = method.value !== 'form'; imports.hidden = method.value !== 'import';
      market.hidden=method.value!=='market';
      if (market.hidden) { ++queryEpoch; candidate=null; choices.replaceChildren(); }
      else readSources();
    }
    showMethod();
    for (const event of ['input','change']) method.addEventListener(event, () => {
      if (market.hidden !== (method.value!=='market') || manual.hidden !== (method.value!=='form')) showMethod();
      invalidate();
    });
    function useImport() { method.value = 'import'; showMethod(); invalidate(); }
    raw.addEventListener('input', () => { state.imported = null; useImport(); });
    for (const node of [cutoff, format, value, available, source]) node.addEventListener('input', invalidate);
    format.addEventListener('change', invalidate);
    file.onchange = async () => {
      const selected = file.files[0]; if (!selected) return;
      useImport(); const version = state.version;
      const importVersion = ++state.importVersion; state.loading = true; button.disabled = true;
      message('正在读取观测文件…');
      try {
        const kind = /\.json$/i.test(selected.name) ? 'json' : /\.csv$/i.test(selected.name) ? 'csv' : null;
        if (!kind) throw Error('请选择 .json 或 .csv 观测文件。');
        if (selected.size > MAX) throw Error('单次观测导入不得超过 256 KiB。');
        // Preserve a UTF-8 BOM as part of the imported text/hash, and reject
        // invalid encodings instead of silently replacing source characters.
        const content = new TextDecoder('utf-8', {fatal:true, ignoreBOM:true}).decode(await selected.arrayBuffer());
        if (!live() || version !== state.version) return;
        raw.value = content; format.value = kind;
        // Textareas normalize CRLF to LF. Keep the exact decoded file until
        // the user edits it, so the input hash still identifies file bytes.
        state.imported = {content, display:raw.value};
        message(`已导入 ${selected.name}，请点击校验并预览。`);
      } catch (error) { if (live() && version === state.version) message(error instanceof TypeError ? '观测文件必须使用有效 UTF-8 编码。' : error.message, true); }
      finally { file.value = ''; if (live() && importVersion === state.importVersion) { state.loading = false; button.disabled = state.busy; } }
    };
    function readObservation() {
      if (method.value === 'market') {
        if (!candidate) throw Error('请先授权查询并明确采用一条候选观测。');
        return {candidate_id:candidate};
      }
      if (method.value === 'form') {
        const invalid = (node, reason) => { node.focus(); throw Error(reason); };
        if (!Number.isFinite(value.valueAsNumber)) invalid(value, '请填写有效的实际观测值。');
        if (!available.value.trim()) invalid(available, '请声明数据可用时间。');
        if (!source.value.trim()) invalid(source, '请填写数据来源。');
        return {observation:{schema_version:'1', subject:p.subject, metric:d.metric, unit:d.unit,
          observed_at:d.target_at, synthetic:p.synthetic, value:value.valueAsNumber,
          available_at:available.value.trim(), source:source.value.trim()}};
      }
      if (!raw.value.trim()) throw Error('请先导入或粘贴完整观测。');
      const content = state.imported?.display === raw.value ? state.imported.content : raw.value;
      if (new TextEncoder().encode(content).length > MAX) throw Error('单次观测导入不得超过 256 KiB。');
      return {format:format.value, content};
    }
    button.onclick = async () => {
      if (state.busy || state.loading || !live()) return;
      invalidate(); const version = state.version;
      try {
        const request = readObservation();
        if (cutoff.value.trim()) request.as_of = cutoff.value.trim();
        state.busy = true; button.disabled = true; message('正在校验观测并计算预览…');
        const path = `tasks/${encodeURIComponent(tid)}/forecast`;
        const result = await api(path+'/preview', 'POST', request, undefined, scope);
        if (!live() || version !== state.version) return;
        if (result.forecast_record_id !== r.integrity_id) throw Error('预测归档已变化，请重新打开详情。');
        output.replaceChildren(); output.hidden = false;
        const label = {ready:'评分预览（未保存）',not_due:'目标尚未到期，未评分',awaiting_observation:'观测在截止时点尚不可用，未评分'}[result.state];
        text(output, 'h4', label);
        const actual = result.observation;
        text(output, 'p', (actual.synthetic ? '合成数据' : '来源声明真实')+' · 观测字段与事前定义匹配，来源仍为提供方声明。', 'hint');
        if (result.metrics) metrics(output, result.metrics, actual, r);
        const dl = document.createElement('dl'); dl.className = 'kv'; output.append(dl);
        for (const [name, value] of [['标的与口径', `${actual.subject} · ${ForecastReview.metric(actual.metric)} (${actual.unit})`],['观测值', `${actual.value} ${actual.unit}`],
          ['来源声明', actual.source],['数据标记', actual.synthetic ? '合成数据' : '来源声明真实'],['观测时点', ForecastReview.stamp(actual.observed_at)],
          ['可用时点', ForecastReview.stamp(actual.available_at)],['评价截止',ForecastReview.stamp(result.as_of)]]) { text(dl, 'dt', name); text(dl, 'dd', value); }
        const hashes = document.createElement('details'); hashes.className = 'advanced mt-14';
        text(hashes, 'summary', '核对内容摘要与原始时间');
        text(hashes, 'p', `观测 ${actual.observed_at} · 可用 ${actual.available_at} · 评价截止 ${result.as_of}`, 'hint');
        marketEvidence(output, hashes, result.input.market_evidence, false);
        output.append(hashes);
        for (const [name, value] of [['录入内容',result.input.content_sha256],['标准观测',result.observation_id],['预测与定义',result.forecast_content_id]]) text(hashes, 'p', `${name}：${value}`, 'mono');
        for (const note of result.limitations) text(output, 'p', note, 'hint mt-14');
        if (result.state === 'ready' && ['standard','professional'].includes(view.mode)) {
          text(output, 'p', '请核对数据标记、时点和来源。确认后保存正式回执，同一观测重复提交将返回原回执，其他观测会新增回执。', 'hint mt-14');
          const save = action('确认观测并保存评估', async () => {
            if (!live() || version !== state.version || state.busy) return;
            // Autofill and script-driven edits don't always emit input events.
            let currentRequest;
            try { currentRequest = readObservation(); }
            catch (error) { invalidate(); message(error.message,true); return; }
            if (cutoff.value.trim()) currentRequest.as_of = cutoff.value.trim();
            if (JSON.stringify(currentRequest)!==JSON.stringify(request)) return invalidate();
            state.busy = true;
            const controls = form.querySelectorAll('input, select, textarea, button');
            for (const node of controls) node.disabled = true;
            message('正在保存评估…');
            try {
              const receipt = await api(path+'/evaluate','POST',{
                preview:{...request, as_of:result.as_of},
                forecast_record_id:result.forecast_record_id, observation_id:result.observation_id, preview_id:result.preview_id,
              },AbortSignal.timeout(20000),scope);
              if (!live() || version !== state.version) return;
              if (!receipt.persisted || !receipt.evaluation?.evaluation_id) throw Error('没有收到正式回执，请重新核对可用时间。');
              ++state.version; save.remove();
              message('评估已保存。'); await saved?.(receipt.evaluation.evaluation_id);
            } catch (error) {
              if (!live() || version !== state.version) return;
              if (request.candidate_id && ['MARKET_CANDIDATE_EXPIRED','PERMISSION_DENIED','MARKET_DISABLED','MARKET_CONFIG'].includes(error.code)) {
                candidate=null; invalidate(); message(error.message+' 请重新核对行情来源。',true);
              } else if (error.code==='FORECAST_CONFLICT') {
                invalidate();
                message('预测或历史回执已变化。请核对最新记录，重新预览后再确认。',true);
              } else if (error.name === 'TimeoutError') {
                message('保存请求超时，尚未确认保存结果。可重新查看回执或重试同一份观测。',true);
              } else message(`未确认保存结果 · ${error.message} 可重新查看回执或重试同一份观测。`,true);
            } finally {
              state.busy = false;
              for (const node of controls) node.disabled = false;
            }
          });
          save.classList.add('primary');
          save.id='observation-save';output.append(save);
        }
        message('预览完成，未保存回执。原归档状态保持不变。');
        window.DesktopLibrary?.preview(result, view, output);
      } catch (error) { if (live() && version === state.version) message(`预览失败：${error.message}`, true); }
      finally { state.busy = false; if (live()) button.disabled = state.loading; }
    };
  }
  return {mount, clear, metrics, marketEvidence};
})();
