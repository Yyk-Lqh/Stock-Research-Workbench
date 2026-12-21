/* Inspect a draft without invoking submit, saving a grant or changing the installed catalog. */
window.AnalysisCheck = (() => {
  const dialog = $('check-dialog'), list = $('check-list'), summary = $('check-summary'), again = $('check-again');
  const levels = {blocked:'需修正', unknown:'待核对', optional:'可选', ok:'已核对'};
  const trigger = text(document.querySelector('.analysis-data-toolbar'),'button','分析前检查','btn tiny');
  trigger.type = 'button';
  trigger.id = 'analysis-check-open';
  trigger.setAttribute('aria-haspopup','dialog');
  let session, timer;
  const active = s => session === s && dialog.open && AnalysisMode.current(s.scope) &&
    document.body.dataset.view === 'analysis' && s.cid === $('conversation-id').value;
  function reset() {
    clearTimeout(timer);
    session?.controller.abort();
    session = null;
    dialog.close();
    list.replaceChildren();
    summary.textContent = '';
  }
  function render(s) {
    if (!active(s)) return;
    const total = key => s.rows.filter(row => row.level === key).length;
    const blocked = total('blocked'), unknown = total('unknown');
    summary.dataset.state = blocked ? 'blocked' : unknown ? 'unknown' : 'ok';
    summary.textContent = [blocked && blocked+' 项需修正', unknown && unknown+' 项待核对',
      !blocked && !unknown && '未发现阻止发送的问题', total('optional') && total('optional')+' 项可选'].filter(Boolean).join(' · ');
    list.replaceChildren();
    for (const {level,title,message,label,edit} of s.rows) {
      const row = text(list,'div','');
      row.dataset.level = level;
      const body = text(row,'div','');
      text(body,'small',levels[level]);
      text(body,'strong',title);
      text(body,'p',message);
      const button = text(row,'button',label,'home-link');
      button.type = 'button';
      button.setAttribute('aria-label',label+' · '+title);
      button.onclick = () => {
        if (!active(s)) return;
        reset();
        edit();
      };
    }
    again.disabled = false;
    dialog.scrollTop = 0;
  }
  function composer(show) {
    // On narrow screens the inspector otherwise covers the tool or model picker.
    if (matchMedia('(max-width: 760px)').matches) Workbench.inspector(false);
    ComposerControls.close();
    show();
  }
  function local(s, input, prediction, issues) {
    const locate = field => () => AnalysisInput.locate(field);
    for (const issue of issues) s.add('blocked',issue.group,issue.message,'去修正',locate(issue.field));
    if (prediction && !issues.some(item => item.group==='预测资料')) {
      s.add('ok','预测资料',(input.prediction?'':'沿用会话预测 · ')+prediction.subject+' · 有效期至 '+fmt(prediction.valid_until),
        '查看',locate($('p-subject')));
    }
    if (input && !issues.some(item => item.group==='客观事实')) {
      const count = input.context?.facts?.length;
      if (count) s.add('ok','客观事实','本轮填写 '+count+' 条事实，已核对来源和观测时间。','查看',locate($('fact-add')));
      else s.add('optional','客观事实',!input.prediction && !input.fresh_context && !('context' in input) ?
        '本轮未新增事实，可沿用会话已有资料。' : '本轮未填写事实，可补充来源和观测时间。','补充',locate($('fact-add')));
    }
    if (input?.evaluation_definition != null) {
      const issue = ForecastUI.definitionIssue(input);
      s.add(issue?'blocked':'ok','预测归档',issue?.message || '已填写本轮事前评价定义。',issue?'去修正':'查看',
        locate(issue ? $('evaluation-'+issue.id) : $('evaluation-enabled')));
    }
    const knowledge = window.KnowledgeUI?.selectionIssue();
    if (knowledge) s.add('blocked','知识库',knowledge,'去修正',locate($('task-knowledge-library')));
    if ($('task-notify').checked && !issues.some(i => i.group==='邮件'))
      s.add('unknown','邮件','已启用报告投递，发送时仍需核对收件授权。','查看',locate($('task-recipient')));
    const model = (level,message) => s.add(level,'分析模型',message,'选模型',()=>composer(ComposerControls.openModels));
    const expert = $('task-expert').value;
    if (consoleConfigState !== 'ready') model('unknown','配置暂不可用，请恢复连接后重新检查。');
    else if (!AnalysisMode.read('model') && settings?.agents?.main?.endpoint_id) {
      if (expert && expert!=='general') model('blocked','外部主 Agent 不支持专家视角，请选择本机模型。');
      else model('unknown','使用外部主 Agent，本次未测试连接。');
    } else {
      const profile = profiles.find(item => item.id === AnalysisMode.model());
      const reason = profile && window.ModelDirectory?.readiness(profile,'analysis');
      if (!profile) model('blocked','请先选择可用的分析模型。');
      else if (reason) model('blocked',profile.name+' · '+reason);
      else model('ok',profile.name+(profile.provider==='mock'?' · 离线模拟':' · 使用当前配置，未测试连接'));
    }
  }
  async function tools(s, prediction) {
    const ids = ComposerControls.toolSnapshot();
    const add = (level, message, title='本轮工具') => s.add(level,title,message,'查工具',()=>composer(()=>$('composer-tools').click()));
    if (!ids.length) return add('optional','未选择工具，可使用已有资料进行分析。');
    const issue = ComposerControls.assignmentIssue();
    if (issue) add('blocked',issue,'角色分工');
    const fetchData = (path,body) => api('memory/tools'+path,body?'POST':'GET',body,
      AbortSignal.any([s.controller.signal,AbortSignal.timeout(8000)]),s.scope);
    let catalog;
    try { catalog = (await fetchData('')).tools; }
    catch (_) { return add('unknown','目录读取失败，请重新检查安装和授权。'); }
    if (!active(s)) return;
    const pending = [];
    const expert = $('task-expert').value;
    const unavailable = expert && expert !== 'general' && ComposerControls.expertRuntime().reason;
    for (const id of ids) {
      const item = catalog.find(row => row.id===id);
      const reason = ComposerControls.toolReason(item) || ComposerControls.consentIssue(item);
      if (reason) add('blocked',reason,item?.name || id);
      else if (item.kind==='mcp-tool') pending.push(item);
      else if (unavailable) add('unknown',unavailable,item.name);
      else add('ok',item.market_revision?'本轮标的及行情来源授权有效。':'已安装，可用于本轮分析。',item.name);
    }
    if (!pending.length) return;
    const payload = ComposerControls.previewPayload(prediction);
    if (!payload.subject) return add('unknown','填写标的后可核对所选 MCP 工具的参数。');
    let checks;
    try { checks = (await fetchData('/preview',payload)).checks; }
    catch (_) { return add('unknown','MCP 参数预检暂不可用，请重新检查。'); }
    for (const item of pending) {
      const check = checks.find(row => row.binding===item.id);
      if (!check) add('unknown','未返回此工具的预检结果，请重新核对授权。',item.name);
      else if (check.reason) add('blocked',check.reason,item.name);
      else if (unavailable && !RoleTools.assignedRole(item.id)) add('unknown',unavailable,item.name);
      else {
        const role = RoleTools.assignedRole(item.id);
        const action = role ? roles[role] + '补查' : expert && expert !== 'general' ? '专家按需查询' : '主 Agent 先查询';
        add('ok', action + ' · 本轮参数符合已授权的工具要求。', item.name);
      }
    }
  }
  async function run() {
    const scope = AnalysisMode.capture();
    if (scope.mode!=='standard' || document.body.dataset.view!=='analysis') return;
    if ($('task-form').inert || window.DesktopInteractions?.draftBlocked()) {
      reset();
      notice('请等待当前会话加载完成后再检查。',true);
      return;
    }
    clearTimeout(timer);
    session?.controller.abort();
    const s = session = {scope, cid:$('conversation-id').value, controller:new AbortController(), rows:[],
      add(level,title,message,label,edit) { this.rows.push({level,title,message,label,edit}); }};
    if (!dialog.open) dialog.showModal();
    else if (list.contains(document.activeElement)) $('check-close').focus();
    list.replaceChildren();
    again.disabled = true;
    summary.dataset.state = 'loading';
    summary.textContent = '正在核对资料和本轮工具…';
    try {
      const {input,prediction,issues,deadline} = AnalysisInput.inspect();
      local(s,input,prediction,issues);
      await tools(s,prediction);
      if (!active(s)) return;
      render(s);
      const remaining = deadline-Date.now();
      if (remaining>0 && remaining<2147483647) timer=setTimeout(()=>{if (active(s)) run();},remaining+1);
      else if (deadline && remaining<=0) run();
    } catch (_) {
      if (!active(s)) return;
      summary.dataset.state = 'unknown';
      summary.textContent = '未能完成检查，请核对原始资料后重试。';
      again.disabled = false;
    }
  }
  function open() { if (!dialog.open) run(); }
  trigger.onclick = open;
  again.onclick = run;
  $('check-close').onclick = reset;
  dialog.onclose = () => { if (!dialog.open && session) reset(); };
  $('task-form').addEventListener('input',()=>{ if (dialog.open) reset(); });
  return {open,reset};
})();
