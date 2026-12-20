/* Read the professional catalog in its original workspace. Never use an open canvas as copy input. */
window.WorkflowTemplates = (() => {
  const groups = new Map([
    ['行情分析', ['stock-market-snapshot', 'stock-close-alert', 'stock-watchlist', 'stock-daily-review']],
    ['协同研究', ['stock-industry-review', 'stock-research', 'stock-qa', 'stock-filing-review', 'stock-joint-review']],
    ['预测报告', ['stock-prediction-analysis', 'stock-forecast-review', 'system']],
    ['人工复核', ['stock-market-recovery', 'stock-research-approval']]
  ]);
  const capabilities = {analysis:'模型', llm:'模型', knowledge:'知识库', 'knowledge-retrieval-v2':'知识库', document:'文档', human:'人工确认', delivery:'投递'};
  function open({layer, body, mk, text, button, catalog, isCurrent, inputFields, canChat, canvas, chat,
                 context, choices, endpoint, storeFlow, enterCanvas}) {
    async function check(item) {
      const selection = choices(context);
      const workflow = {mode:item.mode, key:crypto.randomUUID()};
      if (item.mode === 'custom') workflow.graph = window.WorkflowCanvasUI.templateLayout(item);
      const result = await api('workflows/validate', 'POST',
        {workflow, include_dependencies:true, ...selection}, undefined, context);
      return {result, selection};
    }
    async function create(item, selection, current) {
      const saved = await api(endpoint, 'POST', {name:item.name + ' 副本', description:item.description,
        graph:window.WorkflowCanvasUI.templateLayout(item), inputs:item.inputs, ...selection}, undefined, context);
      if (!current()) return;
      storeFlow({...saved, runnable:true});
      if (!enterCanvas(saved)) throw Error('副本已保存，请从流程目录打开。');
      layer.close();
      requestAnimationFrame(window.DesktopWorkbench.fitCanvas);
    }
    layer.classList.add('wfcat-template-dialog');
    const current = () => layer.open && isCurrent();
    const toolbar = mk('div', 'wftpl-toolbar');
    const filters = mk('div', 'wftpl-filters');
    filters.role = 'group';
    filters.setAttribute('aria-label', '模板场景');
    let group = '全部', ready = false, busy = false, templates = [];
    for (const name of ['全部', ...groups.keys()]) {
      const tab = button(name, () => { group = name; render(); });
      filters.append(tab);
    }
    const available = button('仅看可运行', () => { ready = !ready; render(); });
    const search = mk('input');
    search.type = 'search';
    search.placeholder = '名称、用途或必填参数';
    search.setAttribute('aria-label', '搜索模板');
    toolbar.append(filters, available, search);
    const status = mk('p', 'hint wfcat-status');
    status.role = 'status';
    const listing = mk('div', 'wfchat-picker');
    body.append(toolbar, status, listing);
    function lock(value) {
      busy = value;
      for (const control of body.querySelectorAll('button, input')) control.disabled = value;
    }
    function cardFor({item, required, category}) {
      const card = mk('article', 'wfchat-choice');
      card.dataset.template = item.id;
      const nodes = item.graph.nodes;
      const heading = mk('div', 'wftpl-heading');
      text(heading, 'strong', item.name);
      text(heading, 'span', item.runnable ? '可运行' : '待配置', item.runnable ? 'wftpl-ready' : 'warn');
      card.append(heading);
      text(card, 'small', [category, nodes.length + ' 个节点',
        ...new Set(nodes.map(node => capabilities[node.data.type]).filter(Boolean))].join(' · '), 'hint');
      if (item.description) text(card, 'p', item.description);
      if (required.length) text(card, 'p', '必填参数 · ' + required.join('、'), 'hint');
      if (!item.runnable) text(card, 'p', item.reason || '运行前需要完成配置', 'warn');
      const panel = mk('div', 'wftpl-check');
      panel.hidden = true;
      panel.role = 'status';
      async function inspect(copy) {
        if (busy || !current()) return;
        lock(true);
        panel.hidden = false;
        panel.textContent = '正在检查当前工作区的配置…';
        try {
          const {result, selection} = await check(item);
          if (!current()) return;
          const {issues, dependencies, runnable} = result;
          panel.replaceChildren();
          text(panel, 'strong', runnable ? '配置校验通过' : '运行前需要处理');
          for (const issue of issues) text(panel, 'p', issue.message, 'warn');
          for (const row of dependencies) {
            text(panel, 'p', row.name + ' · ' + row.message, row.status === 'ready' ? '' : 'warn');
          }
          text(panel, 'p', '仅检查本地配置。行情、资料与服务响应以运行时为准。', 'hint');
          if (copy && runnable) {
            panel.textContent = '正在保存独立副本…';
            await create(item, selection, current);
          }
        } catch (error) {
          if (current()) {
            panel.replaceChildren();
            text(panel, 'p', error.message || '操作失败，请重试', 'warn');
          }
        } finally {
          if (current()) lock(false);
        }
      }
      const actions = mk('div', 'actions');
      const command = (name, action, style) => {
        const control = button(name, () => { if (current() && !busy) action(); }, style);
        control.setAttribute('aria-label', name + ' · ' + item.name);
        actions.append(control);
      };
      if (item.runnable && item.mode === 'custom') command('创建并打开', () => inspect(true), 'btn primary tiny');
      if (item.runnable && canChat(item)) command('在对话中使用', () => { layer.close(); chat(item.id); });
      command('检查依赖', () => inspect(false));
      command('打开画布', () => canvas(item));
      command('另存为流程', () => canvas(item, true));
      card.append(panel, actions);
      return card;
    }
    function render() {
      for (const tab of filters.children) tab.setAttribute('aria-pressed', String(tab.textContent === group));
      available.setAttribute('aria-pressed', String(ready));
      const normalize = value => value.normalize('NFKC').toLowerCase();
      const terms = normalize(search.value).trim().split(/\s+/);
      const results = templates.filter(({item, category, required}) => {
        if ((group !== '全部' && group !== category) || (ready && !item.runnable)) return false;
        const description = normalize([item.name, item.description, ...required].join(' '));
        return terms.every(term => description.includes(term));
      });
      status.textContent = results.length ? results.length + ' 个模板 · 创建副本后可编辑，需手动运行' :
        templates.length ? '没有匹配的模板' : '当前没有默认模板';
      listing.replaceChildren(...results.map(cardFor));
    }
    async function show() {
      listing.replaceChildren();
      lock(true);
      status.classList.remove('warn');
      status.textContent = '正在读取流程…';
      const {items, error} = await catalog();
      if (!current()) return;
      if (error) {
        status.classList.add('warn');
        status.textContent = '读取失败 · ' + error;
        const retry = button('重新读取', show);
        listing.append(retry);
        retry.focus();
        return;
      }
      templates = items.map(item => ({
        item, category:[...groups].find(([, ids]) => ids.includes(item.id))?.[0] || '其他',
        required:inputFields(item).filter(field => field.required).map(field => field.label)
      }));
      lock(false);
      render();
      search.focus();
    }
    search.oninput = render;
    show();
  }
  return {open};
})();
