// Shared by the professional conversation, saved revisions and recorded canvas.
window.WorkflowDiagnostics = (() => {
  const categories = [
    ['模型与参数', ['model','shared_model','parameters','vision','reasoning_effort']],
    ['工具与授权绑定', ['tool','tools','binding','target','library','disabled_tools']],
    ['工具契约', ['contracts']],
    ['提示词与模板', ['instruction','system','assistant','template','prompt']],
    ['输入输出', ['source','sources','bindings','fields','format','value_type','context','prompt_variables']],
    ['重试与超时', ['retry','timeout','wait_seconds','recovery']],
    ['异常处理', ['on_error','on_invalid']],
    ['触发方式', ['schedule','webhook','integration']],
    ['投递设置', ['recipient','channel']],
    ['执行逻辑', ['program','expression','cases','conditions','strategy','fallback']],
  ];

  function changedGroups(before, after, differs) {
    const fields = [];
    if (before.enabled !== after.enabled) fields.push('启用状态');
    if (before.failurePolicy !== after.failurePolicy) fields.push('失败策略');
    for (const [label, keys] of categories) {
      if (keys.some(key => differs(before.config?.[key], after.config?.[key]))) fields.push(label);
    }
    return fields.length ? '（' + fields.join('、') + '）' : '';
  }

  function suggestion(code, type) {
    if (/PERMISSION|FORBIDDEN|AUTH|DENIED/.test(code)) return '检查工作区授权和节点绑定，确认权限后再运行。';
    if (/TIMEOUT|DEADLINE/.test(code)) return '检查服务响应时间、超时和重试设置。';
    if (/LIMIT|QUOTA/.test(code)) return '核对本轮执行上限和服务额度。';
    if (/PROFILE|CONTRACT/.test(code)) return '核对工具版本与输入输出契约，重新校验流程。';
    if (type === 'delivery') return '先核对投递回执，避免重复发送。';
    if (type === 'tool') return '核对工具绑定和上游输入，确认所需资料已提供。';
    if (type === 'http') return '核对目标服务、请求参数和响应格式。';
    return '核对上游输出和节点参数，再校验流程。';
  }

  function failure(task, events, nodes = task?.metadata?.workflow?.graph?.nodes) {
    if (task?.status?.state !== 'failed' || !nodes?.length) return null;
    // A skipped failure can be followed by a degraded result for the same node.
    const last = new Map();
    const timeline = Array.from(events).sort((a, b) => a.seq - b.seq);
    for (const event of timeline) {
      if (event.step && ['step','node_result'].includes(event.kind) && event.status) last.set(event.step, event);
    }
    const failed = [...last.values()].filter(event => event.status === 'failed');
    if (failed.length !== 1) return null;
    const event = failed[0];
    const matches = nodes.filter(node => node.id === event.step || node.data.actualKey === event.step);
    if (matches.length !== 1) return null;
    const node = matches[0], code = event.code || task.metadata?.error?.code || '';
    let attempts = Number.isSafeInteger(event.attempts) ? event.attempts : 0;
    for (const item of timeline) {
      if (item.step === event.step && ['model_attempt','workflow_code_attempt','tool'].includes(item.kind)
          && Number.isSafeInteger(item.attempt)) attempts = Math.max(attempts, item.attempt);
    }
    const label = node.data.label || node.id;
    return {id:node.id, title:'失败节点 · ' + label + (attempts > 0 ? ' · 第 ' + attempts + ' 次尝试' : ''),
      hint:suggestion(code, node.data.type)};
  }

  function revisionChanges(current, selected) {
    const canonical = value => JSON.stringify(value, (_, item) =>
      item && typeof item === 'object' && !Array.isArray(item)
        ? Object.fromEntries(Object.keys(item).sort().map(key => [key, item[key]])) : item);
    const differs = (left, right) => canonical(left) !== canonical(right);
    const changes = [];
    const previous = new Map(current.graph.nodes.map(node => [node.id, node]));
    const next = new Map(selected.graph.nodes.map(node => [node.id, node]));
    const name = node => node.data.label || node.id;
    for (const [id, node] of next) {
      const old = previous.get(id);
      if (!old) { changes.push('新增节点 · ' + name(node)); continue; }
      const fields = [];
      const {label, type, ...config} = node.data;
      const {label: oldLabel, type: oldType, ...oldConfig} = old.data;
      if (label !== oldLabel) fields.push('名称');
      if (type !== oldType) fields.push('类型');
      if (differs(oldConfig, config)) fields.push('配置');
      if (differs(old.position, node.position)) fields.push('画布位置');
      if (fields.length) {
        const label = name(old) === name(node) ? name(node) : name(old) + ' → ' + name(node);
        changes.push('更新节点 · ' + label + ' · ' + fields.join('、') + changedGroups(oldConfig, config, differs));
      }
    }
    for (const [id, node] of previous) if (!next.has(id)) changes.push('移除节点 · ' + name(node));
    if (differs([...previous.keys()].filter(id => next.has(id)), [...next.keys()].filter(id => previous.has(id))))
      changes.push('调整节点顺序');
    if ((previous.size !== current.graph.nodes.length || next.size !== selected.graph.nodes.length)
        && differs(current.graph.nodes, selected.graph.nodes)) changes.push('节点 ID 重复，请核对画布中的节点');

    function edges(graph) {
      return graph.edges.map(({source, target, output = 'value', input = 'value', field = '', condition = 'always'}) =>
        [source, output, field, target, input, condition]);
    }
    const oldEdges = edges(current.graph), newEdges = edges(selected.graph);
    const unmatched = oldEdges.map(edge => JSON.stringify(edge));
    const edgeLabel = ([source, output, field, target, input, condition], nodes) => {
      const label = id => nodes.has(id) ? name(nodes.get(id)) : id;
      return label(source) + '.' + output + (field && field !== output ? '［' + field + '］' : '') + ' → ' +
        label(target) + '.' + input + (condition !== 'always' ? ' · ' + condition : '');
    };
    let added = false;
    for (const edge of newEdges) {
      const index = unmatched.indexOf(JSON.stringify(edge));
      if (index !== -1) { unmatched.splice(index, 1); continue; }
      changes.push('新增连线 · ' + edgeLabel(edge, next)); added = true;
    }
    for (const edge of unmatched) changes.push('移除连线 · ' + edgeLabel(JSON.parse(edge), previous));
    if (!added && !unmatched.length && differs(oldEdges, newEdges)) changes.push('调整连线顺序');

    for (const [key, label] of Object.entries({name:'名称', description:'描述', image:'图标', inputs:'分析输入', model_id:'默认模型', reasoning_effort:'推理强度'}))
      if (differs(current[key] ?? null, selected[key] ?? null)) changes.push('更新流程' + label);
    if (Boolean(current.draft) !== Boolean(selected.draft)) changes.push('保存时的草稿状态不同');
    for (const [key, label] of Object.entries({notes:'注释', comments:'评论'}))
      if (differs(current.graph.canvas?.[key] || [], selected.graph.canvas?.[key] || [])) changes.push('更新画布' + label);
    if (differs(Object.fromEntries(current.draft_edits || []), Object.fromEntries(selected.draft_edits || [])))
      changes.push('更新未提交的节点参数');
    return changes;
  }
  async function compare(host, url, version, read, visible) {
    const status = document.createElement('p');
    status.role = 'status';
    status.textContent = '正在读取已保存的版本…';
    host.append(status);
    try {
      const latest = (await read(url)).items[0]?.revision;
      if (!visible()) return;
      if (!latest) throw Error();
      if (latest === version) {
        status.textContent = '执行版本与当前保存版本一致。';
        return;
      }
      const [previous, current] = await Promise.all([version, latest].map(id => read(url + '/' + encodeURIComponent(id))));
      if (!visible()) return;
      const changes = revisionChanges(previous, current);
      status.textContent = '执行 ' + version.slice(0, 10) + ' → 当前 ' + latest.slice(0, 10)
        + (current.draft ? '（草稿）' : '') + (changes.length ? '' : ' · 流程内容一致');
      const list = document.createElement('ul');
      for (const change of changes) {
        const row = document.createElement('li');
        row.textContent = change;
        list.append(row);
      }
      if (changes.length) host.append(list);
    } catch {
      if (visible()) status.textContent = '无法读取版本差异，请关闭后重试。';
    }
  }

  return {failure, revisionChanges, compare};
})();
