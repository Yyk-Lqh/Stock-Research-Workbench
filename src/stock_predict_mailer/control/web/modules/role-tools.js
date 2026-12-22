/* Local grants live in settings. Per-turn assignments never enter the saved draft. */
window.RoleTools = (() => {
  const children = ['prediction','risk','advice'];
  const plan = new Map();
  const assignment = (task, binding) => {
    const requests = task?.metadata?.request?.role_tools;
    const key = children.find(role => requests?.[role] === binding);
    return key ? roles[key] + '补查' : '';
  };
  const bounds = [
    ['max_calls','调用上限 (次)',50],
    ['timeout_seconds','执行时限 (秒)',120],
    ['budget_usd','费用上限 (美元)',100]
  ];
  function limits(row, role) {
    const group = text(row,'div','','role-limits');
    for (const [key, label, max] of bounds) {
      const wrap = text(group,'label','','field');
      text(wrap,'span',label);
      const field = document.createElement('input');
      field.id = 'role-' + role + '-' + key;
      field.type = 'number';
      field.min = key === 'budget_usd' ? 0 : 1;
      field.max = max;
      field.step = key === 'budget_usd' ? 'any' : '1';
      field.placeholder = '继承运行边界';
      field.value = settings.agents[role][key] ?? '';
      wrap.append(field);
    }
  }
  function readLimits(role, issue) {
    const result = {};
    for (const [key, label, max] of bounds) {
      const field = $('role-' + role + '-' + key);
      if (!field.validity.valid) {
        const hint = key === 'budget_usd' ? '应在 0 至 100 之间' : '应为 1 至 ' + max + ' 的整数';
        issue(field.id,roles[role] + '的' + label + hint + '，也可以留空。');
        return null;
      }
      result[key] = field.value === '' ? null : field.valueAsNumber;
    }
    return result;
  }
  const reasons = {ROLE_CALL_LIMIT:'角色调用次数已用完', CHILD_TIMEOUT:'角色超时', BUDGET_EXHAUSTED:'总预算不足',
    ROLE_BUDGET_EXHAUSTED:'角色费用额度不足',PRICE_REQUIRED:'缺少报价',NO_RESULTS:'未返回可用结论'};
  function reservation(used) {
    if (!Number.isFinite(used?.reserved_usd)) return '';
    return '费用预留 $'+used.reserved_usd+(used.budget_usd==null ? '' : ' / $'+used.budget_usd);
  }
  function usage(list, children) {
    for (const child of children) {
      if (!child.usage) continue;
      const {calls, max_calls, timeout_seconds} = child.usage;
      text(list,'dt',roles[child.role] || child.role);
      text(list,'dd',[`已调用 ${calls} / ${max_calls} 次`, `时限 ${timeout_seconds} 秒`,
        reasons[child.error] || child.error,reservation(child.usage)].filter(Boolean).join(' · '));
    }
  }
  function review(host,analysis) {
    const {entries,checks} = analysis.agent_review;
    const labels = {...roles,main:'主分析',merge:'最终汇总'};
    const names = {MODEL_UP:'预测上行',MODEL_FLAT:'预测持平',MODEL_DOWN:'预测下行',INSUFFICIENT:'证据不足',
      MARKET_RISK:'市场风险',DATA_LIMITED:'资料受限',NO_CONFIDENCE:'未提供置信度',NO_CONTEXT:'缺少可核对资料',MODEL_UNVERIFIED:'模型尚未独立验证'};
    const label = code => names[code] || code;
    const decisions = {included:'采用',excluded:'排除',limited:'保留限制'};
    const rationale = {direction_conflict:'与上游方向不一致',missing_prediction:'没有引用原预测',prediction_match:'方向和原预测一致',
      insufficient_evidence:'现有证据不足',reviewed:'已核对角色返回的依据'};
    const facts = new Map((analysis.facts || []).map(f=>[f.id,f]));
    const refs = (node,ids) => {
      for (const id of ids || []) {
        const fact = facts.get(id);
        const source = fact ? [fact.name,fact.source,fact.available_at?'可用 '+fmt(fact.available_at):''].filter(Boolean).join(' · ') :
          id==='prediction:'+analysis.prediction.prediction_id ? '本次上游预测' : '请在原报告的资料引用中核对';
        text(node,'p',id+' · '+source,'hint');
      }
    };
    host.style.overflowWrap='anywhere';
    for (const check of checks) {
      const row = text(host,'details','','advanced mt-10');
      row.dataset.reviewConclusion = check.code;
      text(row,'summary',decisions[check.status]+' · '+label(check.code)+' · '+rationale[check.reason]);
      text(row,'p',check.code+' · '+check.steps.map(k=>labels[k]).join('、'));
      refs(row,check.evidence_ids);
      if (check.shared_evidence_ids.length) text(row,'p','共享引用　'+check.shared_evidence_ids.join('、'),'hint');
    }
    text(host,'h4','分工与引用','mt-14');
    for (const entry of entries) {
      const row = text(host,'details','','advanced mt-10');
      row.dataset.reviewStep = entry.step;
      const state = entry.status==='completed' ? '已完成' : reasons[entry.error] || entry.error || '未完成';
      text(row,'summary',labels[entry.step]+' · '+state);
      if (entry.binding) text(row,'p','分配工具　'+entry.binding,'hint');
      if (entry.error) text(row,'p','该步骤未提供可采用的结论。原因代码 '+entry.error);
      if (entry.conclusions?.length) text(row,'p',entry.conclusions.map(label).join('、'));
      if (entry.uncertainty?.length) text(row,'p',entry.uncertainty.map(label).join('、'),'hint');
      refs(row,entry.evidence_ids);
    }
  }
  function setup() {
    for (const role of children) {
      const row = $('role-' + role + '-tools')?.closest('.role-row');
      if (row && !row.querySelector('.role-limits')) limits(row,role);
    }
    const parent = $('role-main-tools');
    if (!parent || parent.dataset.grantsReady) return;
    parent.dataset.grantsReady = 'true';
    const tools = new Map();
    for (const service of servers) {
      for (const name of service.allowed_tools) {
        tools.set(service.id + ':' + name, {
          title: service.name + ' · ' + name, read: service.effects[name] === 'read'
        });
      }
    }
    const names = text(parent.parentElement, 'span', '', 'role-tool-names');
    names.id = 'role-tool-names';
    parent.setAttribute('aria-describedby', names.id);
    function describe() {
      const labels = csv(parent.value).map(id => tools.get(id)?.title);
      names.textContent = labels.every(Boolean) ? labels.join('、') : '';
      parent.title = names.textContent ? names.textContent + ' · 点击编辑工具标识' : parent.placeholder;
    }
    parent.addEventListener('input', describe);
    describe();
    for (const role of children) {
      const field = $('role-' + role + '-tools');
      const remote = $('role-' + role + '-endpoint_id');
      const group = document.createElement('div');
      group.className = 'role-grants';
      group.setAttribute('role','group');
      group.setAttribute('aria-label',roles[role] + '可分配的工具');
      field.closest('label').hidden = true;
      field.closest('.role-row').append(group);
      function draw() {
        group.replaceChildren();
        const selected = new Set(csv(field.value));
        const readable = new Map();
        for (const id of csv(parent.value)) {
          const tool = tools.get(id);
          if (tool?.read) readable.set(id, tool.title);
        }
        if (remote.value) text(group,'p',selected.size ? '外部 A2A 对端不接收工具授权。请先取消已勾选的工具。' : '外部 A2A 对端不接收本机工具授权。','hint');
        if (!readable.size && !selected.size) {
          if (!remote.value) text(group,'p','请先为主 Agent 配置只读工具。','hint');
          return;
        }
        text(group,'strong','可分配的只读工具');
        // Keep the same order across roles, with revoked grants still removable at the end.
        for (const id of new Set([...readable.keys(), ...selected])) {
          const label = text(group,'label','','check');
          const box = document.createElement('input');
          box.type = 'checkbox';
          box.dataset.roleBinding = id;
          box.checked = selected.has(id);
          box.disabled = !box.checked && (!!remote.value || !readable.has(id));
          box.onchange = () => {
            if (box.checked) selected.add(id);
            else selected.delete(id);
            field.value = [...selected].join(',');
            field.dispatchEvent(new Event('input',{bubbles:true}));
            if (remote.value || !readable.has(id)) draw();
          };
          label.append(box);
          text(label,'span',readable.get(id) || (tools.get(id)?.title || id) + ' · 上级授权已移除或不可用');
        }
      }
      parent.addEventListener('input',draw);
      remote.addEventListener('change',draw);
      draw();
    }
  }
  function prune(selected) {
    for (const [id, item] of plan) {
      if (!selected.includes(id) || !AnalysisMode.current(item.scope) ||
          item.cid !== $('conversation-id').value) plan.delete(id);
    }
  }
  function authorized(role, id) {
    const config = settings?.agents[role];
    return config && !config.endpoint_id && config.tools.includes(id) && settings.agents.main.tools.includes(id);
  }
  function choice(list, item, scope, cid, repaint, defaultLabel) {
    const eligible = children.filter(key => authorized(key, item.id));
    if (!eligible.length && !plan.has(item.id)) return;
    const wrap = text(list,'label','','role-assignment');
    text(wrap,'span','本轮分工');
    const select = document.createElement('select');
    select.setAttribute('aria-label', item.name + ' · 本轮分工');
    select.dataset.assignTool = item.id;
    select.add(new Option(defaultLabel,''));
    for (const role of eligible) {
      const limited = settings.agents[role].max_calls === 1 || settings.limits.max_calls === 1;
      const option = new Option(roles[role] + (limited ? ' · 至少需要两次调用' : '补查事实'), role);
      option.disabled = limited || [...plan].some(([id, row]) => id !== item.id && row.role === role);
      select.add(option);
    }
    const current = plan.get(item.id);
    if (current && !eligible.includes(current.role)) select.add(new Option('授权变化，请重新选择',current.role));
    select.value = current?.role || '';
    select.onchange = () => {
      if (!list.isConnected || !AnalysisMode.current(scope) || cid !== $('conversation-id').value) return;
      if (select.value) plan.set(item.id,{role:select.value,scope,cid});
      else plan.delete(item.id);
      repaint();
      [...list.querySelectorAll('[data-assign-tool]')].find(el=>el.dataset.assignTool===item.id)?.focus({preventScroll:true});
    };
    wrap.append(select);
    if (current) text(wrap,'small','仅向此角色补充事实，汇总时复核。','hint');
  }
  function assignmentIssue(effort) {
    if (!plan.size) return;
    if (!['extreme','ultra'].includes(effort) || $('task-complexity').value === 'simple')
      return '角色分工需要自动或复杂任务和极高或 Ultra 推理强度。也可在本轮工具中取消分工。';
    if (!settings?.limits.max_depth || plan.size > settings.limits.max_subagents)
      return '角色分工超出运行边界，请检查委派深度和子 Agent 数量，或减少分工。';
    for (const [id,{role}] of plan) {
      if (!authorized(role,id)) return roles[role] + '的工具授权已变更，请重新选择本轮分工。';
      if (settings.agents[role].max_calls === 1 || settings.limits.max_calls === 1)
        return roles[role] + '补查和分析至少需要两次调用额度，请调整限额或取消分工。';
    }
  }
  function apply(request, selected, effort) {
    prune(selected);
    if (!plan.size) return;
    const issue = assignmentIssue(effort);
    if (issue) throw Error(issue);
    request.role_tools = Object.fromEntries([...plan].map(([id,row])=>[row.role,id]));
  }
  return {setup, limits, readLimits, usage, review, reservation, assignment, prune, choice, assignmentIssue, apply,
    assignedRole:id=>plan.get(id)?.role, clear:()=>plan.clear()};
})();
if ($('role-main-tools')) RoleTools.setup();
