/* Explicit per-turn definitions and task-authorized, read-only archive views. */
window.ForecastUI = (() => {
  const enabled = $('evaluation-enabled'), fields = $('evaluation-fields');
  const names = {target_at:'target', timezone:'timezone', metric:'metric', unit:'unit', flat_tolerance:'tolerance'};
  const labels = {pending:'待到期', due:'已到期，待观测', evaluated:'已评估'};
  let base = {}, rows = new Map(), cursor = null, epoch = 0, detailEpoch = 0, busy = false;
  let pages = 0, listState, listScroll = 0, returnFocus, selected = null, detailScroll = 0;
  let listRequest, detailRequest, refreshDetail;
  const archive = $('forecast-records'), count = () => window.DesktopRecords?.forecastCount(pages ? `${rows.size} 条归档` : '尚未读取归档');
  const scopeContext = () => window.DesktopRecords?.context() || AnalysisMode.capture();
  const storageKey = () => 'forecast-view.' + scopeContext().mode;
  function persistView() {
    AnalysisMode.write(storageKey(), {review:ForecastReview.snapshot(), state:$('forecast-state').value, task:selected, detailScroll, listScroll});
  }
  function remember() {
    if (archive.hidden || document.body.dataset.view!=='records') return;
    if (selected) detailScroll = scrollY;
    else listScroll = scrollY;
    persistView();
  }
  function leave() {
    if (archive.hidden) return;
    if (busy) {
      ++epoch; listRequest?.abort();
      pages=0; busy=false;
      $('forecast-refresh').disabled=$('forecast-more').disabled=false;
    }
    if (!archive.dataset.detail) return;
    ++detailEpoch; detailRequest?.abort(); refreshDetail = null;
    window.ObservationPreview?.clear();
    window.DesktopLibrary?.forecastClosed();
    $('forecast-detail').replaceChildren();
    $('forecast-detail').hidden=true;
    delete archive.dataset.detail;
  }
  const input = () => JSON.parse($('task-data').value || '{}');
  const put = value => { $('task-data').value = JSON.stringify(value, null, 2); draftSchedule(); };
  const value = id => $('evaluation-' + id).value.trim();
  const number = id => value(id) === '' ? null : Number(value(id));
  function paint() {
    fields.hidden = !enabled.checked; fields.disabled = !enabled.checked;
    let p; try { p = input().prediction; } catch (_) { /* invalid JSON remains editable */ }
    $('evaluation-calendar').hidden = p?.horizon?.unit !== 'trading_days';
    const marker = Object.hasOwn(base.reference || {}, 'synthetic') ? base.reference.synthetic : p?.synthetic;
    $('evaluation-synthetic').textContent = p ? marker !== p.synthetic ? '导入定义的基准合成标记与预测不一致，请核对并重新导入定义。' : `基准数据标记与本轮预测一致：${p.synthetic ? '合成数据' : '真实数据'}。` : '请先填写本轮预测；沿用会话预测时，请先重新导入要归档的完整预测。';
  }
  function restore(payload) {
    const d = payload?.evaluation_definition;
    base = d && typeof d === 'object' && !Array.isArray(d) ? d : {};
    enabled.checked = Boolean(d);
    for (const [key, id] of Object.entries(names)) $('evaluation-' + id).value = base[key] ?? '';
    for (const [key, id] of Object.entries({value:'reference', observed_at:'observed', available_at:'available', source:'source'})) $('evaluation-' + id).value = base.reference?.[key] ?? '';
    $('evaluation-calendar-source').value = base.calendar?.source ?? '';
    $('evaluation-sessions').value = Array.isArray(base.calendar?.sessions) ? base.calendar.sessions.join('\n') : '';
    paint();
  }
  function write() {
    try {
      const payload = input(), p = payload.prediction;
      if (!enabled.checked) delete payload.evaluation_definition;
      else {
        const d = {...base, schema_version:'1', target_at:value('target'), timezone:value('timezone'), metric:value('metric'), unit:value('unit'),
          flat_tolerance:number('tolerance'), reference:{...base.reference, value:number('reference'), observed_at:value('observed'),
            available_at:value('available'), source:value('source'), synthetic:Object.hasOwn(base.reference || {}, 'synthetic') ? base.reference.synthetic : p?.synthetic}};
        if (p?.horizon?.unit === 'trading_days') d.calendar = {source:value('calendar-source'), sessions:lines(value('sessions'))};
        else delete d.calendar;
        payload.evaluation_definition = d;
      }
      put(payload); paint(); $('evaluation-status').textContent = '已更新本轮定义；发送时将校验周期、时点与基准。';
    } catch (_) { $('evaluation-status').textContent = '原始 JSON 无法解析，请先修正原始输入。'; }
  }
  function reset() {
    try { const payload = input(); delete payload.evaluation_definition; put(payload); } catch (_) { /* preserve malformed input */ }
    restore({});
  }
  function invalid(id, message) {
    window.AnalysisInput?.open('input'); const field = $('evaluation-' + id);
    field.setAttribute('aria-invalid', 'true'); field.setCustomValidity?.(message); field.focus(); field.reportValidity?.();
    throw Error(message);
  }
  function validate() {
    const payload = input();
    if (payload.evaluation_definition != null && !enabled.checked) restore(payload);
    const issue = definitionIssue(payload);
    if (issue) invalid(issue.id, issue.message);
  }
  function definitionIssue(payload) {
    const d = payload.evaluation_definition;
    if (d == null) return;
    const issue = (id, message) => ({id, message});
    if (!payload.prediction) return issue('target', '归档需要本轮完整预测，请先导入预测再填写定义。');
    for (const [key, id] of Object.entries(names)) if (key !== 'flat_tolerance' && (typeof d[key] !== 'string' || !d[key].trim())) return issue(id, '请填写完整的目标、时区、指标和单位。');
    if (!Number.isFinite(d.flat_tolerance) || d.flat_tolerance < 0) return issue('tolerance', '平盘阈值须为不小于零的有限数字。');
    if (!Number.isFinite(d.reference?.value)) return issue('reference', '请填写有限的基准值。');
    if (typeof d.reference.synthetic !== 'boolean' || d.reference.synthetic !== payload.prediction.synthetic) return issue('source', '基准合成标记与预测不同，请核对并重新导入定义。');
    for (const [at, id] of [[d.target_at, 'target'], [d.reference?.observed_at, 'observed'], [d.reference?.available_at, 'available']]) {
      if (typeof at !== 'string' || !/(Z|[+-]\d{2}:\d{2})$/i.test(at) || !Number.isFinite(Date.parse(at))) return issue(id, '时点需要有效的日期时间及 Z 或 +08:00 等明确时区。');
    }
    if (Date.parse(d.target_at) <= Date.now()) return issue('target', '目标时点必须晚于现在，请核对本轮定义。');
    if (typeof d.reference?.source !== 'string' || !d.reference.source.trim()) return issue('source', '请填写基准来源。');
    const p = payload.prediction, h = p.horizon || {};
    if (p.value !== undefined && p.value_unit !== d.unit) return issue('unit','评价单位须与预测数值单位一致。');
    if (Date.parse(d.reference.observed_at) > Date.parse(d.reference.available_at))
      return issue('observed','基准观测时间不能晚于可用时间。');
    const generated = Date.parse(p.generated_at);
    if (!(Date.parse(d.reference.available_at) <= generated)) return issue('available','基准须在预测生成时已经可用。');
    let format;
    try { format = new Intl.DateTimeFormat('sv-SE',{timeZone:d.timezone,year:'numeric',month:'2-digit',day:'2-digit'}); }
    catch (_) { return issue('timezone','请填写有效的 IANA 时区，例如 Asia/Shanghai。'); }
    const end = Date.parse(d.target_at);
    if (h.unit !== 'trading_days' && d.calendar != null) return issue('target','非交易日周期请从定义中移除交易日历。');
    if (h.unit === 'hours') {
      if (end - generated !== h.value*3600000) return issue('target','目标时间须等于预测生成时间加上周期小时数。');
      return;
    }
    const start = format.format(generated), target = format.format(end);
    if (h.unit === 'calendar_days') {
      if (Date.parse(target)-Date.parse(start) !== h.value*86400000) return issue('target','目标日期与所选时区的自然日周期不符。');
      return;
    }
    if (h.unit !== 'trading_days') return issue('target','请重新核对预测的周期单位。');
    if (typeof d.calendar?.source !== 'string' || !d.calendar.source.trim()) return issue('calendar-source','请填写所用交易日历的来源。');
    const sessions = d.calendar.sessions;
    if (!Array.isArray(sessions) || sessions.length !== h.value) return issue('sessions','请填写与预测周期等长的后续交易日。');
    let prior = start;
    for (const date of sessions) {
      if (typeof date !== 'string' || !/^\d{4}-\d\d-\d\d$/.test(date) || !Number.isFinite(Date.parse(date)) ||
          new Date(date).toISOString().slice(0,10) !== date || date <= prior)
        return issue('sessions','交易日须晚于预测生成日且逐日递增，请每行填写一个有效日期 YYYY-MM-DD。');
      prior = date;
    }
    if (target !== prior) return issue('target','所选时区的目标日期应为最后一个交易日。');
  }
  enabled.onchange = write;
  fields.addEventListener('input', event => { if (!['evaluation-import','evaluation-fact'].includes(event.target.id)) write(); });
  $('evaluation-import').onchange = async event => {
    const field = event.currentTarget, file = field.files[0];
    if (!file) return;
    const scope = AnalysisMode.capture();
    try {
      const cid = $('conversation-id').value, draft = $('task-data').value;
      if (file.size > 1024 * 1024) throw Error('评价定义文件须小于 1 MiB。');
      const d = JSON.parse(await file.text());
      if (!AnalysisMode.current(scope) || cid !== $('conversation-id').value) return;
      if (draft !== $('task-data').value) throw Error('读取期间资料已改变，已保留最新输入。请重新导入评价定义。');
      if (!d || d.schema_version !== '1' || !d.reference || Array.isArray(d)) throw Error('请选择完整的 v1 评价定义文件。');
      const payload = {...input(), evaluation_definition:d}; put(payload); restore(payload);
      window.AnalysisInput?.update();
      notice('评价定义已导入，仅用于本轮归档。');
    } catch (error) { if (AnalysisMode.current(scope)) notice(error.message, true); } finally { field.value = ''; }
  };
  $('task-data').addEventListener('change', () => { try { restore(input()); } catch (_) { /* raw editor owns error */ } });
  function clearList() {
    window.ObservationPreview?.clear();
    listRequest?.abort(); detailRequest?.abort(); refreshDetail = null;
    ++epoch; ++detailEpoch; rows.clear(); cursor = null; busy = false; pages = 0; listState = undefined;
    const stored = AnalysisMode.read(storageKey()) || {};
    $('forecast-state').value = ['pending','due','evaluated'].includes(stored.state) ? stored.state : 'all';
    ForecastReview.reset(stored.review);
    listScroll = stored.listScroll || 0; detailScroll = stored.detailScroll || 0;
    selected = stored.task || null; returnFocus = null; delete archive.dataset.detail;
    $('forecast-list').replaceChildren(); $('forecast-detail').replaceChildren(); $('forecast-detail').hidden = true;
    $('forecast-more').hidden = true; $('forecast-refresh').disabled = $('forecast-more').disabled = false;
    $('forecast-list-status').textContent = '尚未读取，请刷新预测。';
    window.DesktopLibrary?.forecasts(null); window.DesktopLibrary?.forecastClosed();
  }
  function renderRows() {
    const host = $('forecast-list'); host.replaceChildren();
    for (const r of rows.values()) {
      const row = document.createElement('article'); row.className = 'forecast-row'; row.dataset.forecast = r.forecast_id;
      const main = document.createElement('div');
      text(main, 'h3', r.subject); text(main, 'p', [labels[r.state],r.synthetic ? '合成数据' : '上游声明真实',r.model_version].filter(Boolean).join(' · '), 'hint');
      text(main, 'p', `预测 ${ForecastReview.stamp(r.generated_at || r.registered_at)} · 目标 ${ForecastReview.stamp(r.target_at)} · ${ForecastReview.metric(r.metric)} (${r.unit})`, 'hint');
      if (r.horizon) text(main, 'p', [ForecastReview.horizon(r.horizon), r.value == null ? '' : r.value+' '+r.unit,
        {up:'上涨',down:'下跌',flat:'持平'}[r.direction]].filter(Boolean).join(' · '));
      if (r.evaluated_at) {
        const metrics = r.latest_metrics;
        const direction = metrics.direction_correct==null ? '' : metrics.direction_correct ? '方向命中' : '方向未命中';
        const error = metrics.absolute_error==null ? '' : '绝对误差 '+metrics.absolute_error+' '+r.unit;
        text(main,'p',['最近评价 '+ForecastReview.stamp(r.evaluated_at),direction,error].filter(Boolean).join(' · '),'hint');
      }
      const button = action('查看预测详情', () => openTask(r.task_id, false));
      button.setAttribute('aria-label',`查看预测详情 ${r.subject}，目标 ${ForecastReview.stamp(r.target_at)}`);
      row.append(main, button); host.append(row);
    }
    window.DesktopLibrary?.forecasts({items:[...rows.values()], state:$('forecast-state').value, cursor});
  }
  async function load(resetPage = false) {
    if (!resetPage && (busy || cursor == null)) return;
    const personal = ForecastReview.active();
    const filter = personal ? ForecastReview.url() : $('forecast-state').value;
    ForecastReview.hidePages();
    if (listState !== filter) {
      listState = filter; pages = 0; rows.clear(); cursor = null; renderRows();
      $('forecast-more').hidden = true;
    }
    listRequest?.abort();
    const controller = listRequest = new AbortController();
    const current = ++epoch, scope = AnalysisMode.capture(), context = scopeContext();
    const live = () => current === epoch && AnalysisMode.current(scope) && context.mode === scopeContext().mode;
    busy = true;
    $('forecast-refresh').disabled = true; $('forecast-more').disabled = true; $('forecast-list-status').textContent = personal ? '正在核验个人预测和评价回执，首次同步历史数据可能需要一些时间…' : '正在读取可访问任务的预测…';
    try {
      if (personal) {
        let page, synced=0;
        for (let attempt=0; ; ++attempt) {
          page = await api(filter,'GET',undefined,controller.signal,context);
          if (!live()) return;
          if (!page.needs_sync) break;
          rows.clear();
          renderRows();
          window.DesktopRecords?.forecastCount('正在核验归档');
          const status = '已核验 '+page.synced+' / '+page.total_records+' 条归档。';
          if (!(page.synced>synced) || attempt>=7 || archive.hidden || document.body.dataset.view!=='records') {
            $('forecast-list-status').textContent = status+'请点击刷新预测继续，完成后显示筛选结果。';
            return;
          }
          synced=page.synced;
          $('forecast-list-status').textContent = status+'正在继续核验，完成后显示筛选结果。';
        }
        rows = new Map((page.items || []).map(item=>[item.forecast_id,item]));
        pages = 1;
        cursor = null;
        renderRows();
        ForecastReview.render(page);
        if (!archive.hidden && !selected && listScroll) scrollTo(0,listScroll);
        return;
      }
      const updated = resetPage ? new Map() : new Map(rows);
      let next = resetPage ? null : cursor, read = 0, asOf;
      const pageCount = resetPage ? Math.max(1, pages) : 1;
      do {
        const page = await api(`forecasts?limit=20&state=${filter}${next == null ? '' : '&before=' + next}`, 'GET', undefined, controller.signal, context);
        if (!live()) return;
        for (const item of page.items) if (!updated.has(item.forecast_id)) updated.set(item.forecast_id, item);
        next = page.next_before; asOf = page.as_of; ++read;
      } while (next != null && read < pageCount);
      rows = updated; cursor = next; pages = resetPage ? read : pages + read;
      renderRows(); count(); $('forecast-more').hidden = cursor == null;
      $('forecast-list-status').textContent = rows.size ? `已载入 ${rows.size} 条预测 · 最近读取 ${fmt(asOf)}` : cursor != null ? '当前已载入范围没有匹配，可继续载入更早任务。' : '没有符合条件的预测。可在分析资料中启用本轮归档，或切换状态筛选。';
      if (!archive.hidden && !selected && listScroll) scrollTo(0,listScroll);
    } catch (error) {
      if (live()) {
        $('forecast-list-status').textContent = `读取失败：${error.message}。${$('forecast-list').childElementCount ? '仍显示上次结果。' : ''}请刷新重试。`;
        $('forecast-more').hidden = cursor == null;
      }
    } finally {
      if (listRequest===controller) listRequest=null;
      if (live()) { busy = false; $('forecast-refresh').disabled = false; $('forecast-more').disabled = false; }
    }
  }
  async function openTask(tid, navigate = true, mode, {restore = false, evaluationId = null} = {}) {
    if (mode && mode !== scopeContext().mode && !window.DesktopRecords?.useRange(mode)) return;
    if (navigate) showView('records');
    window.DesktopRecords?.selectTab('forecasts', false);
    if (window.ConsoleNavigation.recordRoute()) window.ConsoleNavigation.recordChanged('',false,true);
    window.ObservationPreview?.clear();
    window.DesktopLibrary?.forecastClosed();
    detailRequest?.abort();
    const controller = detailRequest = new AbortController();
    const current = ++detailEpoch, scope = AnalysisMode.capture(), context = scopeContext(), host = $('forecast-detail');
    const live = () => current === detailEpoch && AnalysisMode.current(scope) && context.mode === scopeContext().mode;
    const read = signal => api(`tasks/${encodeURIComponent(tid)}/forecast`, 'GET', undefined,
      AbortSignal.any([signal, AbortSignal.timeout(10000)]), context);
    if (host.hidden && !restore) {listScroll = scrollY; detailScroll=0; returnFocus = document.activeElement;}
    selected=tid; persistView();
    archive.dataset.detail = 'true';
    function renderHeader() {
      host.replaceChildren(action('返回预测列表', close));
      if (evaluationId) {
        const acknowledgement = text(host, 'p', '评估已保存。回执 ID ' + evaluationId, 'hint mono');
        acknowledgement.setAttribute('role', 'status');
      }
    }
    const reopen = () => openTask(tid, false, context.mode, {evaluationId});
    refreshDetail = reopen;
    function showReadError(message) {
      renderHeader();
      text(host, 'p', message, 'hint').setAttribute('role', 'status');
      host.append(action('重试详情', reopen));
      if (!restore) host.focus({preventScroll:true});
    }
    host.hidden = false;
    renderHeader();
    text(host, 'p', '正在读取预测详情…', 'hint');
    try {
      const view = await read(controller.signal);
      if (!live()) return;
      if (view.mode !== context.mode) throw Error('预测记录属于其他模式。');
      const r = view.record, d = r.definition, p = r.prediction;
      host.replaceChildren();
      const links = text(host,'div','','actions mt-14');
      links.append(action('返回预测列表', close), action('返回原任务', () => {
        if (live()) ConsoleNavigation.navigate('records',{resource:(context.mode==='legacy'?'legacy-task/':'task/')+tid});
      }));
      if (view.basis?.has_report) links.append(action('查看原报告', () => WorkflowChat.showTaskReport(tid,context,
        () => live() && !archive.hidden && document.body.dataset.view==='records',controller.signal)));
      const heading = text(host, 'h3', '');
      const status = text(host, 'p', '', 'hint');
      status.setAttribute('role', 'status');
      text(host, 'p', p.synthetic ? '合成数据，仅用于演示' : '真实数据，来源为上游声明', 'hint');
      if (!view.basis?.has_report) text(host,'p','本任务没有可回看的原始报告。','hint');
      text(host, 'h4', '预测数据', 'mt-14');
      const dl = document.createElement('dl'); dl.className = 'kv'; host.append(dl);
      for (const [label, v] of [['预测归档', r.forecast_id], ['预测时间', ForecastReview.stamp(p.generated_at)], ['注册时间', ForecastReview.stamp(r.registered_at)],
        ['预测周期', ForecastReview.horizon(p.horizon)],
        ['预测值', p.value == null ? '—' : `${p.value} ${p.value_unit}`], ['预测方向', {up:'上涨', down:'下跌', flat:'持平'}[p.direction] || '—'],
        ['上游版本', p.model_version], ['目标时点', `${ForecastReview.stamp(d.target_at)} · 口径时区 ${d.timezone}`],
        ['评价口径', `${ForecastReview.metric(d.metric)} (${d.unit})`], ['比较基准', `${d.reference.value} ${d.unit} · ${d.reference.source}`],
        ['基准观测 / 可用', `${ForecastReview.stamp(d.reference.observed_at)} / ${ForecastReview.stamp(d.reference.available_at)}`], ['平盘阈值', `${d.flat_tolerance} ${d.unit}（含边界）`]]) { text(dl, 'dt', label); text(dl, 'dd', v); }
      const times = text(host,'details','','review-evidence');
      text(times,'summary','核对预测与基准的原始时间');
      text(times,'p',`预测 ${p.generated_at} · 注册 ${r.registered_at} · 目标 ${d.target_at}`,'hint');
      text(times,'p',`基准观测 ${d.reference.observed_at} · 可用 ${d.reference.available_at}`,'hint');
      if (d.calendar) text(host, 'p', `声明日历：${d.calendar.source}；${d.calendar.sessions.join('、')}`, 'hint');
      if (view.basis) {
        const basis = text(host,'details','','review-basis');
        text(basis,'summary',`原报告依据与风险 · 预测时已可用的事实 ${view.basis.fact_count} 条`);
        if (!view.basis.fact_count) text(basis,'p','缺乏可在预测时点核对的事实，无法据此解释预测原因。','hint');
        for (const fact of view.basis.facts) {
          text(basis,'p',`${fact.name} · ${fact.value} ${fact.unit} · ${fact.source}`);
          text(basis,'p',`观测 ${fact.observed_at} · 可用 ${fact.available_at}`,'hint');
        }
        if (view.basis.fact_count>view.basis.facts.length) text(basis,'p','仅展示前 8 条，完整资料见原报告。','hint');
        for (const note of [...view.basis.limitations,...view.basis.risks]) text(basis,'p',note,'hint');
      }
      const receipts = document.createElement('div');
      host.append(receipts);
      function renderReceipts(updated) {
        heading.textContent = p.subject + ' · ' + labels[updated.state];
        receipts.replaceChildren();
        if (!updated.evaluations.length) text(receipts, 'p', updated.state === 'pending' ? '目标尚未到期，暂无评估结果。' : '已到期，尚无匹配观测的评估回执。到期不代表预测已验证。', 'hint mt-14');
        for (const receipt of [...updated.evaluations].reverse()) {
          const m = receipt.metrics, section = document.createElement('section'); section.className = 'forecast-receipt'; receipts.append(section);
          section.dataset.evaluation = receipt.evaluation_id; section.tabIndex = -1;
          text(section, 'h4', `评估回执 · ${ForecastReview.stamp(receipt.evaluated_at)}`);
          const evidence = text(section,'details','','review-evidence');
          text(evidence,'summary','核对回执标识和时间');
          text(evidence,'p',`回执标识 · ${receipt.evaluation_id}`,'mono');
          text(evidence,'p',`保存 ${receipt.evaluated_at} · 观测时点 ${receipt.observation.observed_at} · 观测可用 ${receipt.observation.available_at} · 评价截止 ${receipt.as_of}`,'hint');
          const kind = receipt.observation.synthetic ? '合成数据' : '来源声明真实';
          text(section, 'p', `${kind} · ${receipt.observation.source}`);
          window.ObservationPreview.metrics(section, m, receipt.observation, r);
          window.ObservationPreview.marketEvidence(section, evidence, receipt.market_evidence, true);
          section.append(evidence);
        }
        window.DesktopLibrary?.forecastDetail(tid, updated);
      }
      renderReceipts(view);
      text(host, 'p', '已保存的档案与回执只读。来源与日历未独立认证，摘要仅用于核对一致性。单次评价不代表历史准确率或交易收益。', 'hint mt-14');
      window.ObservationPreview?.mount(host, tid, view, () => live() && !host.hidden && !archive.hidden,
        async id => {
          await openTask(tid, false, context.mode, {evaluationId:id});
          if (AnalysisMode.current(scope) && context.mode === scopeContext().mode && selected === tid &&
              !host.hidden && !archive.hidden) await load(true);
        });
      refreshDetail = async () => {
        const request = detailRequest = new AbortController();
        status.textContent = '正在刷新预测详情…';
        try {
          const updated = await read(request.signal);
          if (!live() || detailRequest !== request) return;
          if (updated.mode !== context.mode || updated.record.integrity_id !== r.integrity_id) {
            throw Object.assign(new Error('预测记录或访问范围已变化，请重新读取。'), {status:409});
          }
          renderReceipts(updated);
          status.textContent = '预测详情已刷新。';
        } catch (error) {
          if (!live() || detailRequest !== request) return;
          const reason = error.name === 'TimeoutError' ? '读取超时。' : error.message;
          if ([401,403,404,409].includes(error.status)) {
            window.ObservationPreview?.clear();
            window.DesktopLibrary?.forecastClosed();
            evaluationId = null;
            refreshDetail = reopen;
            showReadError('读取失败 · ' + reason);
          } else {
            status.textContent = '刷新详情失败，当前显示上次读取的记录。可再次刷新。' + reason;
          }
        } finally { if (detailRequest === request) detailRequest = null; }
      };
      const receipt = evaluationId && [...receipts.children].find(node => node.dataset.evaluation === evaluationId);
      if (receipt) { receipt.focus(); receipt.scrollIntoView({block:'center'}); }
      else if (evaluationId) status.textContent = '评估已保存。回执 ID ' + evaluationId;
      else if (restore) scrollTo(0,detailScroll);
      else if (!archive.hidden && document.body.dataset.view==='records') {host.focus({preventScroll:true}); host.scrollIntoView({block:'start'});}
    } catch (error) {
      if (live()) {
        if ([401,403,404,409].includes(error.status)) evaluationId = null;
        showReadError('读取失败 · ' + (error.name === 'TimeoutError' ? '读取超时。' : error.message));
      }
    } finally { if (detailRequest===controller) detailRequest=null; }
  }
  function close() {
    detailRequest?.abort(); refreshDetail = null;
    ++detailEpoch; window.ObservationPreview?.clear(); $('forecast-detail').hidden = true; delete archive.dataset.detail;
    selected=null; detailScroll=0; persistView();
    window.DesktopLibrary?.forecastClosed();
    const target = returnFocus?.isConnected && archive.contains(returnFocus) && returnFocus.checkVisibility()
      ? returnFocus : $('forecast-records-title');
    returnFocus = null;
    target.focus({preventScroll:true}); scrollTo(0,listScroll);
  }
  $('forecast-refresh').onclick = () => load(true); $('forecast-more').onclick = () => load();
  $('forecast-state').onchange = () => {
    if (ForecastReview.active()) return ForecastReview.search();
    if (archive.dataset.detail) close(); persistView(); load(true); };
  restore(input());
  return {restore, reset, validate, definitionIssue, load, openTask, close, remember, leave, identityChanged:clearList,
    query(){
      selected=null; listScroll=0; detailScroll=0;
      persistView();
      load(true);
    },
    enter({restoreDetail=true}={}){
      if (!ForecastReview.active()) count();
      if(!pages&&!busy)load(true);
      if(restoreDetail && selected && !archive.dataset.detail)openTask(selected,false,undefined,{restore:true});
    }, refresh(){
      if ($('forecast-detail').hidden) return load(true);
      if (!detailRequest && refreshDetail) return Promise.all([refreshDetail(), load(true)]);
    }};
})();
