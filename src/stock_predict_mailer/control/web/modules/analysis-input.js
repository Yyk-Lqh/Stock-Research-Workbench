/* One structured request: a persistent composer and three inspector tabs. */
window.AnalysisInput = (() => {
  const form = $('task-form'), inspector = $('report-inspector'), content = $('inspector-content');
  let lastPrediction = null, mode = 'progress', composing = false;
  const tabs = document.createElement('div'); tabs.className = 'analysis-tabs'; tabs.setAttribute('role', 'tablist'); tabs.setAttribute('aria-label', '分析工作区面板');
  const panes = {};
  for (const [id, label] of [['input', '分析资料'], ['progress', '工作进度'], ['report', '报告与证据']]) {
    const button = document.createElement('button'); button.type = 'button'; button.textContent = label; button.id = 'analysis-tab-' + id; button.dataset.analysisTab = id;
    button.setAttribute('role', 'tab'); button.setAttribute('aria-controls', 'analysis-pane-' + id); button.onclick = () => open(id);
    const pane = document.createElement('section'); pane.id = 'analysis-pane-' + id; pane.setAttribute('role', 'tabpanel'); pane.setAttribute('aria-labelledby', button.id);
    panes[id] = pane; tabs.append(button); content.append(pane);
  }
  inspector.querySelector('.inspector-head').after(tabs);
  const toolbar = document.createElement('div'); toolbar.className = 'analysis-data-toolbar';
  const status = document.createElement('p'); status.id = 'analysis-data-status'; status.className = 'analysis-data-status'; status.setAttribute('role', 'status');
  const sampleAction = action('准备离线示例', () => $('try-sample').onclick());
  sampleAction.id = 'analysis-prepare-sample';
  sampleAction.title = '填入示例资料并准备 Mock 模型';
  const watch = action('自选股', () => window.PersonalWatchlist.open());
  watch.id = 'watch-open';
  watch.setAttribute('aria-haspopup', 'dialog');
  const recent = action('最近研究', () => window.RecentResearch.open());
  recent.id = 'recent-open';
  recent.setAttribute('aria-haspopup', 'dialog');
  toolbar.append(status, watch, recent, sampleAction); panes.input.append(toolbar);
  const composer = document.querySelector('.composer'), bar = document.querySelector('#task-form .submit-bar');
  const message = $('conversation-message');
  // Move existing controls rather than clone them: IDs, event handlers and values survive.
  const preferences = composer.querySelector('details');
  form.append(preferences);
  form.append($('task-data').closest('details'));
  panes.input.append(form);
  panes.progress.append($('task-status'), $('office-progress'));
  panes.report.append($('report'), $('mail-live'));
  panes.report.append($('task-output').closest('details'));
  const dock = document.createElement('section'); dock.id = 'analysis-composer'; dock.setAttribute('aria-label', 'AI 分析对话栏');
  const controls = document.createElement('div'); controls.className = 'analysis-composer-controls';
  const data = document.createElement('button'); data.id = 'analysis-data-open'; data.type = 'button'; data.className = 'btn'; data.onclick = () => open('input');
  const session = document.createElement('span'); session.id = 'analysis-session-label'; session.className = 'hint';
  controls.append(data, session);
  const send = bar.querySelector('[type=submit]'); send.id = 'analysis-send'; send.textContent = '发送'; send.setAttribute('form', form.id);
  controls.append($('task-cancel'), send);
  dock.append($('conversation-thread'), composer, controls);
  document.querySelector('.pony-office').append(dock);
  new MutationObserver(() => { dock.inert = form.inert; }).observe(form, {attributes:true, attributeFilter:['inert']});
  bar.remove();
  // Keep a form-owned submit target for native form semantics and existing automation.
  const hiddenSubmit = document.createElement('button'); hiddenSubmit.type = 'submit'; hiddenSubmit.hidden = true; form.append(hiddenSubmit);
  message.setAttribute('form', form.id); message.rows = 2; message.placeholder = '输入你的分析问题，例如：这份预测有哪些风险？';
  message.closest('label').querySelector('span').textContent = '分析问题';
  const autoSize = () => {
    message.style.height = dock.classList.contains('desktop-canvas-composer') ? '0px' : 'auto';
    message.style.height = `${message.scrollHeight}px`;
    layout();
  };
  message.addEventListener('input', () => { autoSize(); draftSchedule(); });
  message.addEventListener('compositionstart', () => { composing = true; }); message.addEventListener('compositionend', () => { composing = false; });
  message.addEventListener('keydown', event => {
    if (event.key === 'Enter' && !event.shiftKey && !event.isComposing && !composing && event.keyCode !== 229) { event.preventDefault(); if (!send.disabled) form.requestSubmit(send); }
  });
  function viewport() {
    const view = window.visualViewport;
    const inset = innerWidth <= 760 ? 8 : 20;
    dock.style.bottom = Math.max(0, view ? innerHeight - view.height - view.offsetTop : 0) + inset + 'px';
    window.PonyOffice?.layout();
  }
  window.visualViewport?.addEventListener('resize', viewport); window.visualViewport?.addEventListener('scroll', viewport);
  function locate(field) {
    if (!field || field.matches(':disabled')) field = $('task-data');
    open('input');
    for (let parent = field.parentElement; parent && parent !== form; parent = parent.parentElement) {
      if (parent.tagName === 'DETAILS') parent.open = true;
    }
    field.focus();
    field.scrollIntoView({block:'nearest'});
  }
  const day = 86400000;
  function instant(value) {
    return typeof value === 'string' && /(Z|[+-]\d{2}:?\d{2})$/i.test(value.trim()) ? Date.parse(value) : NaN;
  }
  function inspect(request) {
    let input;
    const issues = [];
    const add = (id, message, group = '预测资料') => issues.push({field:$(id), message, group});
    const filled = value => typeof value === 'string' && value.trim();
    try { input = request ?? JSON.parse($('task-data').value); } catch (_) { /* handled below */ }
    if (!input || typeof input !== 'object' || Array.isArray(input)) {
      add('task-data', '原始 JSON 无法解析，请检查格式。');
      return {issues};
    }
    const prediction = request ? input.prediction : input.prediction ?? lastPrediction;
    const p = prediction || {};
    if (!filled(p.subject)) add('p-subject', '请先填写本轮分析的标的代码。');
    if (!filled(p.model_version)) add('p-model-version', '请填写上游模型版本。');
    if (p.direction !== undefined ? !['up','down','flat'].includes(p.direction) : !Number.isFinite(p.value))
      add('p-direction-up', '请按上游预测选择本轮方向或填写数值。');
    if ('value' in Object(p) && !Number.isFinite(p.value)) add('p-value', '预测数值须为有限数字。');
    if (Number.isFinite(p.value) && !filled(p.value_unit)) add('p-unit', '请填写预测数值的单位。');
    if (p.value === undefined && p.value_unit !== undefined) add('p-value', '已有预测单位，请核对预测数值。');
    const days = p.horizon?.value;
    if (!Number.isInteger(days) || days < 1 || days > 365) add('p-horizon-value', '预测周期须为 1 至 365 的整数。');
    const now = Date.now(), generated = instant(p.generated_at), until = instant(p.valid_until);
    let deadline = Math.min(until, generated + day + 1);
    if (!(until > now)) add('p-valid-until', '预测已过期或有效期无效，请核对并更新预测。');
    else if (!(generated <= now)) add('task-data', '请核对预测生成时间和时区，生成时间不能在未来。');
    else if (now - generated > day) add('task-data', '预测生成已超过 24 小时，请导入最新预测。');
    if (p.confidence != null && !(Number.isFinite(p.confidence) && p.confidence >= 0 && p.confidence <= 1))
      add('p-confidence', '置信度须在 0 到 1 之间，也可以留空。');
    const facts = input.context?.facts;
    if (input.context != null && !Array.isArray(facts)) add('task-data', '请核对原始 JSON 中的事实列表。', '客观事实');
    if (Array.isArray(facts) && filled(p.subject) && filled(input.context.subject) !== p.subject.trim())
      add('task-data', '事实标的与本轮预测不一致，请核对原始 JSON。', '客观事实');
    if (Array.isArray(facts)) {
      const names = {source:'来源', name:'名称', value:'数值', unit:'单位'}, ids = new Set();
      for (const [i, fact] of facts.entries()) {
        const observed = instant(fact?.observed_at), available = instant(fact?.available_at);
        let key = Object.keys(names).find(k => !filled(fact?.[k]) && !(k==='value' && Number.isFinite(fact?.value)));
        let reason = key && '缺少'+names[key];
        if (!filled(fact?.id) || ids.has(fact.id.trim())) {
          key = 'id';
          reason = '编号为空或重复，请核对原始 JSON 或重新添加';
        } else ids.add(fact.id.trim());
        if (!reason && !(observed <= available && available <= now)) {
          key = Number.isFinite(observed) && observed <= now ? 'available_at' : 'observed_at';
          reason = '的时间无效，请核对观测时间、可用时间与时区';
        } else if (!reason && input.evaluation_definition && available > generated) {
          key = 'available_at';
          reason = '在预测生成后才可用，不能用于事前归档';
        } else if (!reason && now-observed > day) {
          key = 'observed_at';
          reason = '的观测时间已超过 24 小时，请更新资料';
        }
        if (reason) {
          const field = $('facts').children[i]?.querySelector('[data-fact-field="'+key+'"]') || $('task-data');
          issues.push({field, group:'客观事实', message:'第 '+(i+1)+' 条事实'+reason+'。'});
          break;
        }
        deadline = Math.min(deadline, observed+day+1);
      }
    }
    const recipient = $('task-recipient');
    if (!request && $('task-notify').checked && (!recipient.value.trim() || recipient.validity.typeMismatch))
      add('task-recipient', recipient.multiple?'请填写有效的收件地址，多个邮箱用逗号分隔。':'请填写有效的收件地址。', '邮件');
    return {input, prediction, issues, deadline: deadline > now ? deadline : null};
  }
  function validate() {
    form.querySelectorAll('[aria-invalid]').forEach(field => { field.removeAttribute('aria-invalid'); field.setCustomValidity?.(''); });
    const {input, prediction, issues} = inspect();
    if (issues.length) {
      const {field, message} = issues[0];
      field.setAttribute('aria-invalid', 'true');
      field.setCustomValidity?.(message);
      locate(field);
      field.reportValidity?.();
      throw new Error(message);
    }
    lastPrediction = prediction;
    window.PonyOffice?.hall?.capture(input);
  }
  function update() {
    const result = inspect(), {prediction, issues} = result;
    window.ResearchDraft?.update(result);
    const ready = !issues.length;
    const label = ready ? '资料已准备' : prediction?.subject ? '有信息需要修正' : '填写分析资料';
    data.textContent = label; status.dataset.state = ready ? 'ready' : prediction?.subject ? 'review' : 'empty';
    status.textContent = ready ? '资料已填写，发送时会再次校验。' : issues[0].message;
    session.textContent = $('conversation-id').value ? '当前分析会话' : '新分析会话';
    window.ComposerControls?.update();
    autoSize();
  }
  function availableTabs() {
    return Object.keys(panes).filter(id => id !== 'input' || AnalysisMode.active() === 'standard');
  }
  function modeChanged() {
    window.AnalysisCheck?.reset();
    window.StockLookup?.reset();
    window.PersonalWatchlist?.reset();
    window.RecentResearch?.reset();
    const allowsInput = availableTabs().includes('input');
    $('lookup-open').hidden = data.hidden = $('analysis-tab-input').hidden = !allowsInput;
    if (!allowsInput && mode === 'input') {
      open('progress', false);
      window.Workbench.inspector(false);
    }
  }
  function open(id = 'input', show = true) {
    if (!availableTabs().includes(id)) return;
    mode = id;
    for (const [name, pane] of Object.entries(panes)) {
      pane.hidden = name !== id;
      const button = $('analysis-tab-' + name); button.setAttribute('aria-selected', String(name === id)); button.tabIndex = name === id ? 0 : -1;
    }
    $('inspector-actions').hidden = id !== 'report';
    if (show) window.Workbench.inspector(true);
    update();
    window.DesktopWorkbench?.panel(id);
    window.DesktopReport?.panel(id);
  }
  function layout() {
    const root=document.documentElement, stage=document.querySelector('.office-stage');
    root.style.setProperty('--composer-height',dock.offsetHeight+'px');
    if(stage && document.body.dataset.view==='analysis') {
      const top=stage.getBoundingClientRect().top;
      root.style.setProperty('--office-height',Math.max(0,innerHeight-top)+'px');
    }
    viewport();
  }
  function observe(task) {
    const prediction = task.artifacts?.[0]?.parts?.[0]?.data?.analysis?.prediction;
    if (prediction) lastPrediction = prediction;
    update();
  }
  function reset() { window.AnalysisCheck?.reset(); lastPrediction = null; update(); }
  function restorePrediction(value) { lastPrediction = value || null; update(); }
  form.addEventListener('input', update); form.addEventListener('change', update);
  form.addEventListener('input', event => {
    const field = event.target.name === 'p-dir' ? $('p-direction-up') : event.target;
    if (field.hasAttribute('aria-invalid')) { field.removeAttribute('aria-invalid'); field.setCustomValidity?.(''); }
  });
  tabs.addEventListener('keydown', event => {
    if (!['ArrowLeft', 'ArrowRight'].includes(event.key)) return;
    event.preventDefault();
    const names = availableTabs(), step = event.key === 'ArrowRight' ? 1 : -1;
    open(names[(names.indexOf(mode) + step + names.length) % names.length]);
    $('analysis-tab-' + mode).focus();
  });
  $('report-open').onclick = () => open('report'); $('office-show-output').onclick = () => open('progress');
  $('inspector-content').querySelector('#analysis-pane-progress').hidden = false;
  for (const [name, pane] of Object.entries(panes)) {
    pane.hidden = name !== mode;
    $('analysis-tab-' + name).setAttribute('aria-selected', String(name === mode));
    $('analysis-tab-' + name).tabIndex = name === mode ? 0 : -1;
  }
  document.querySelectorAll('.office-heading, .office-footnote, .office-floor-line, .office-floor-caption, .office-legend, .office-welcome').forEach(node => { node.hidden = true; node.setAttribute('display', 'none'); });
  document.querySelector('[data-view-pane="analysis"] .page-head').hidden = true;
  document.querySelector('.inspector-launch').hidden = true;
  $('inspector-actions').hidden = true;
  const layoutObserver=new ResizeObserver(layout);
  layoutObserver.observe(dock);layoutObserver.observe($('tasks'));
  window.addEventListener('resize', autoSize);
  document.body.classList.toggle('analysis-composer-visible', document.body.dataset.view === 'analysis');
  update();
  const currentPrediction = () => {
    try { return JSON.parse($('task-data').value).prediction || lastPrediction; } catch (_) { return null; }
  };
  return {open, inspect, locate, availableTabs, modeChanged, pane: () => mode, validate, observe, reset, restorePrediction, update, layout, currentPrediction,resize:autoSize};
})();
