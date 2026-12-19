/* Personal queries share the existing archive detail and observation lifecycle. */
window.ForecastReview = (() => {
  const form = $('review-search'), toggle = $('review-toggle'), pages = $('review-pages');
  const fields = ['subject','start','end'], state = $('forecast-state');
  const stats = $('review-stats'), archive = $('forecast-records');
  const empty = () => ({active:false, stats:false, filters:{}, cursors:[], alternate:[]});
  let view = empty();
  let paging = false;
  const available = () => DesktopRecords.context().mode==='standard' && Boolean(AnalysisMode.capture().owner);
  function paint() {
    toggle.hidden = !available();
    form.hidden = !view.active;
    toggle.textContent = view.active ? '全部可访问归档' : '个人预测复盘';
    $('forecast-records-title').textContent = view.active ? '个人预测复盘' : '预测归档';
    for (const key of fields) $('review-'+key).value = view.filters[key] || '';
    stats.setAttribute('aria-pressed', String(view.stats));
    stats.textContent = view.stats ? '返回预测明细' : '历史表现';
    archive.toggleAttribute('data-personal',view.active);
    archive.toggleAttribute('data-stats',view.stats);
    pages.hidden = true;
  }
  function reset(saved) {
    view = available() && saved?.active && Array.isArray(saved.cursors) && saved.filters ? {...empty(),...saved} : empty();
    paging = false;
    paint();
  }
  function apply(turnPage = false) {
    paging = turnPage;
    if (archive.dataset.detail) ForecastUI.close();
    paint();
    ForecastUI.query();
  }
  function open(filter, tid) {
    if (AnalysisMode.active()!=='standard' || !AnalysisMode.capture().owner) return;
    DesktopRecords.openReview();
    if (!available()) return;
    view = {...empty(),active:true};
    state.value = filter;
    apply();
    if (tid) ForecastUI.openTask(tid,false);
    else $('review-subject').focus({preventScroll:true});
  }
  function search(switchView = false) {
    const filters = Object.fromEntries(fields.map(k=>[k,$('review-'+k).value.trim()]).filter(([,v])=>v));
    if (JSON.stringify(filters)!==JSON.stringify(view.filters)) {
      view.filters=filters;
      view.cursors=[]; view.alternate=[];
    }
    if (switchView) {
      view.stats=!view.stats;
      [view.cursors, view.alternate] = [view.alternate, view.cursors];
    } else view.cursors=[];
    apply();
  }
  toggle.onclick = () => {
    view = {...empty(),active:!view.active};
    state.value = 'all';
    apply();
  };
  form.onsubmit = event => { event.preventDefault(); search(); };
  $('review-clear').onclick = () => { state.value='all'; view.filters={}; view.cursors=[]; view.alternate=[]; apply(); };
  stats.onclick = () => search(true);
  $('review-prev').onclick = () => { view.cursors.pop(); apply(true); };
  function url() {
    const params = new URLSearchParams({review:view.stats?'stats':'1',limit:'20',...view.filters});
    if (!view.stats) params.set('state',state.value);
    if (view.cursors.length) params.set('before',view.cursors.at(-1));
    return 'forecasts?'+params;
  }
  const horizon = h => h.value + ' ' + ({hours:'小时',calendar_days:'自然日',trading_days:'交易日',minutes:'分钟'}[h.unit] || h.unit);
  const number = n => n==null ? '不适用' : Number(n.toPrecision(5));
  const metric = value => value==='close_unadjusted' ? '不复权收盘价' : value==='close' ? '收盘价' : value;
  const clock = new Intl.DateTimeFormat('zh-CN',{timeZone:'Asia/Shanghai',year:'numeric',month:'2-digit',day:'2-digit',
    hour:'2-digit',minute:'2-digit',second:'2-digit',hourCycle:'h23'});
  function stamp(value) {
    if (typeof value!=='string' || !/(?:Z|[+-]\d\d:\d\d)$/.test(value)) return value || '—';
    const date = new Date(value);
    // Date truncates sub-millisecond evidence. Preserve the original fractional seconds.
    const fraction = value.match(/\.\d+/)?.[0] || '';
    return Number.isFinite(date.getTime()) ? clock.format(date)+fraction+'（上海）' : value;
  }
  function comparison(parent, samples, unit) {
    const table = text(parent,'table','');
    table.setAttribute('aria-label','预测与事前基准的同样本误差对照，单位 '+unit);
    const header = table.createTHead().insertRow();
    for (const label of ['样本范围','预测误差','基准误差']) text(header,'th',label).scope='col';
    const body = table.createTBody();
    for (const sample of samples) {
      const row = body.insertRow();
      const scope = text(row,'th',sample.month || '全部月份');
      scope.scope='row';
      const direction = sample.direction_count ? '方向命中 '+sample.correct_count+' / '+sample.direction_count : '无方向样本';
      text(scope,'small',direction);
      text(scope,'small','数值样本 '+sample.numeric_count);
      if (!sample.numeric_count) {
        text(row,'td','未预测数值，无法对照误差。','hint').colSpan=2;
        continue;
      }
      for (const prefix of ['','baseline_']) {
        const cell=text(row,'td','');
        text(cell,'strong','MAE '+number(sample[prefix+'mae']));
        text(cell,'small','RMSE '+number(sample[prefix+'rmse']));
      }
    }
  }
  function render(page) {
    const host = $('forecast-list');
    if (view.stats && page.groups.length) {
      text(host,'p','每条预测取最新回执。基准假设事前参考值不变。单个样本无法判断稳定性，结果不代表交易收益。','hint');
      text(host,'p','MAE 是平均绝对误差，RMSE 是均方根误差。预测与基准 RMSE 使用同一批数值样本，误差单位同指标。','hint');
      for (const g of page.groups) {
        const group = text(host,'article','','review-group');
        text(group,'h3',[g.subject,horizon(g.horizon),metric(g.metric)+' ('+g.unit+')',g.synthetic?'合成数据':'上游声明真实'].join(' · '));
        text(group,'p',[g.model_version,g.timezone,'平盘阈值 '+g.flat_tolerance+' '+g.unit].join(' · '),'hint');
        text(group,'p',g.start+' 至 '+g.end+' · '+g.count+' 条评价','hint');
        comparison(group,[g],g.unit);
        if (g.trend.length>1) {
          const history = text(group,'details','');
          text(history,'summary','按预测月份对比 · 最近 '+g.trend.length+' 个有样本月份（上海时间）');
          comparison(history,g.trend,g.unit);
        } else text(group,'p','不足两个月，暂无法比较月度变化。','hint');
      }
    }
    const index = view.cursors.length+1;
    $('review-page').textContent = '第 '+index+' 页';
    $('review-prev').disabled = index===1;
    $('review-next').disabled = page.next_before==null;
    $('review-next').onclick = () => { view.cursors.push(page.next_before); apply(true); };
    pages.hidden = index===1 && page.next_before==null;
    const count = '共 '+page.total+(view.stats?' 组':' 条预测');
    DesktopRecords.forecastCount(count);
    const status = $('forecast-list-status');
    status.textContent = page.total ? count+' · 第 '+index+' 页'+
      ((page.items || page.groups).length ? '' : ' · 当前页已无匹配记录，请返回上一页。') :
      view.stats ? '没有匹配的已评价样本。请检查代码和日期，或先完成到期评价。' :
      '暂无匹配的个人预测。请重置筛选，或在新建分析时启用本轮归档。';
    if (paging && !archive.hidden && !archive.dataset.detail && document.body.dataset.view==='records') {
      status.focus({preventScroll:true});
      status.scrollIntoView({block:'center'});
    }
    paging = false;
  }
  return {open, reset, url, render, horizon, metric, stamp, search, snapshot:()=>view,
    active:()=>view.active, hidePages:()=>{ pages.hidden=true; }};
})();
