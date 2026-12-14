/* Compare explicit tool bindings locally. No graph writes or authorization queries. */
window.WorkflowBindingPreview = (() => {
  function bindings(data, edit) {
    if (!data || (edit?.enabled ?? data.enabled) === false) return new Set();
    const cfg = edit?.config ?? data.config ?? {};
    const type = edit?.type ?? data.type;
    let values = [];
    if (type === 'analysis') {
      const tools = edit?.tools ?? cfg.tools;
      const disabled = Array.isArray(cfg.disabled_tools) ? cfg.disabled_tools : [];
      if (Array.isArray(tools)) values = tools.filter(id => !disabled.includes(id));
    } else if (type === 'retrieval' || type === 'tool') {
      values = [edit?.binding ?? cfg.binding];
    }
    return new Set(values.filter(value => typeof value === 'string' && /^[A-Za-z0-9_-]{1,64}:[\w.-]{1,128}$/.test(value)));
  }

  function compare(saved, canvas, edits) {
    const index = graph => new Map(graph.nodes.map(node => [node.id, node.data]));
    const base = index(saved), current = index(canvas), rows = [];
    for (const id of new Set([...current.keys(), ...base.keys()])) {
      const data = current.get(id);
      const old = bindings(base.get(id)), live = bindings(data), proposed = bindings(data, edits.get(id));
      for (const binding of new Set([...old, ...live, ...proposed])) {
        const states = [old.has(binding), live.has(binding), proposed.has(binding)];
        const change = states[0] ? (states[2] ? '保留' : '解除') : (states[2] ? '新增' : '仅画布');
        rows.push({id, binding, states, change, pending:edits.has(id), label:(data || base.get(id)).label});
      }
    }
    return rows;
  }

  function show(dialog, saved, canvas, edits) {
    const rows = compare(saved, canvas, edits);
    if (!rows.some(row => row.pending || row.change !== '保留' || !row.states[1])) return;
    const add = (parent, tag, value) => {
      const element = document.createElement(tag);
      element.textContent = value;
      parent.append(element);
      return element;
    };
    const panel = add(dialog, 'details', '');
    panel.className = 'binding-preview';
    panel.open = true;
    const totals = ['新增','解除','保留','仅画布'].map(kind => {
      const n = rows.filter(row => row.change === kind).length;
      return n ? kind + ' ' + n : '';
    }).filter(Boolean);
    add(panel, 'summary', '工具引用预览 · ' + totals.join(' · '));
    add(panel, 'p', '对比打开时的保存版与拟提交结果。只统计明确绑定，未提交的参数不参与本次授权校验。').className = 'hint';
    for (const row of rows) {
      const section = add(panel, 'section', '');
      section.dataset.change = row.change;
      add(section,'strong', row.change + ' · ' + (row.label || row.id) + ' · ' + WorkflowLinks.toolName(row.binding));
      add(section,'code',row.binding);
      const steps = ['保存版','当前画布','含未提交参数'];
      add(section,'small',steps.map((step,i)=>step + (row.states[i] ? ' ✓' : ' —')).join('　'));
    }
  }
  return {compare, show};
})();
