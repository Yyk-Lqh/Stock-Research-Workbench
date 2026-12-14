/* Directory projections and scope filters. */
window.ToolDirectory = (() => {
  function options(select, label, values) {
    if (select.options.length === values.length + 1 &&
        values.every((value,i) => select.options[i+1].value === value)) return;
    const current = select.value;
    select.replaceChildren(new Option(label,''), ...values.map(value => new Option(value,value)));
    select.value = values.includes(current) ? current : '';
  }

  // Filter and rank the complete catalog before building DOM for a single page.
  const size = 36;
  let offset = 0, previous = '';
  function page(root, items, tab, render) {
    const signature = JSON.stringify([AnalysisMode.capture().owner,tab,
      ...[...root.querySelectorAll('[data-tools-search],[data-directory],[data-tools-tag],[data-tools-sort]')].map(el=>el.value)]);
    if (previous !== signature) offset = 0;
    previous = signature;
    const last = Math.max(0,Math.floor((items.length-1)/size)*size);
    offset = Math.min(offset,last);
    const nav = root.querySelector('#tools-pages');
    nav.hidden = !last;
    if (last) {
      nav.querySelector('[role=status]').textContent =
        (offset+1)+'–'+Math.min(offset+size,items.length)+' / '+items.length+' · 第 '+(offset/size+1)+' 页';
      for (const [i,button] of [...nav.querySelectorAll('button')].entries()) {
        const next = [0,offset-size,offset+size,last][i];
        button.disabled = next < 0 || next > last || next === offset;
        button.onclick = () => {
          offset = next;
          render();
          const title = root.querySelector('#tools-resource-title');
          title.focus({preventScroll:true});
          title.scrollIntoView({block:'start'});
        };
      }
    }
    return items.slice(offset,offset+size);
  }

  function filtered(root, resources, activeTab) {
    const query = root.querySelector('[data-tools-search]').value.trim().toLowerCase();
    const tags = [...new Set(resources.flatMap(item => item.tags || []))].sort((a,b)=>a.localeCompare(b,'zh-CN'));
    options(root.querySelector('[data-tools-tag]'),'全部标签',tags);
    const tag = root.querySelector('[data-tools-tag]').value;
    const terms = query.normalize('NFKC').split(/\s+/);
    const facets = [...root.querySelectorAll('[data-directory]')];
    for (const item of resources) Object.assign(item, scope(item));
    for (const select of facets) {
      const field = select.dataset.directory;
      if (field !== 'source' && field !== 'node') continue;
      const values = [...new Set(resources.flatMap(row => row[field] || []))].sort();
      options(select,field === 'source' ? '全部来源' : '全部节点',values);
    }
    const filters = facets.filter(el => el.value).map(el => [el.dataset.directory,el.value]);
    const mode = root.querySelector('[data-directory="mode"]').value;
    return resources.filter(item => {
      if (mode && 'installed' in item.data) {
        const ready = mode === '普通分析' ? item.data.available : item.state.includes('professional');
        item.state = [...item.state.filter(s => !['ready','blocked'].includes(s)), ready ? 'ready' : 'blocked'];
      }
      if (!filters.every(([key,v]) => key === 'source' ? item.source === v :
          key === 'state' ? item.state.includes(v) : item[key].includes(v))) return false;
      const tabMatch = activeTab === 'all' || item.type === activeTab ||
        (activeTab === 'installed' && item.data.installed) ||
        (activeTab === 'finance' && item.tags.includes('金融股票')) ||
        (activeTab === 'mcp' && item.type === 'mcp-tool') ||
        (activeTab === 'analysis' && ['builtin', 'mcp-tool'].includes(item.type) && !['email','incompatible'].includes(item.data.state));
      const tagMatch = !tag || item.tags.includes(tag);
      if (!tabMatch || !tagMatch) return false;
      if (!query) return true;
      const searchable = [item.label, item.description, item.source, item.id, ...item.mode, ...item.node, ...(item.tags || [])].join(' ').normalize('NFKC').toLowerCase();
      return terms.every(term => searchable.includes(term));
    });
  }

  function scope({type, id, data}) {
    const stock = id === 'stock:daily_bars';
    const mcp = type === 'mcp-tool' && data.state !== 'email';
    const target = data.workflow_nodes?.[0];
    const mode = [], node = [], state = [];
    if (type === 'builtin' || mcp && data.state !== 'incompatible') mode.push('普通分析');
    if (stock || mcp) {
      mode.push('通用流程');
      node.push('工具','Agent');
    }
    if (mcp) {
      mode.push('预测流程');
      if (data.state !== 'incompatible') node.push('MCP 上下文');
    }
    if (target || type === 'workflow' && !data.canvas) {
      mode.push('预测流程');
      node.push(({chart:'图表',report:'报告'})[target] || '预测检查工具');
    }
    if ('installed' in data) state.push(data.installed ? 'installed' : 'pending');
    if (type === 'plugin') state.push('installed');
    if (type === 'mcp') state.push(data.enabled ? 'ready' : 'blocked');
    if (data.workflow_available || stock && !data.reason) state.push('professional');
    if ('available' in data || type === 'workflow') {
      state.push(data.available || type === 'workflow' || state.includes('professional') ? 'ready' : 'blocked');
    }
    return {mode, node, state};
  }

  function decorate(item, copy, footer, action, details) {
    const {type, data, label, id} = item;
    const add = (host, tag, message) => {
      const el = document.createElement(tag);
      el.textContent = message;
      host.append(el);
      return el;
    };
    const choose = (kind, binding, title='加入工作流') => {
      const button = action(title, async () => {
        button.disabled = true;
        try { await window.WorkflowChat.chooseToolTarget({kind, id:binding, label}); }
        catch (e) { add(copy,'p',e.message); }
        finally { button.disabled = false; }
      });
      button.dataset.workflowBinding = binding;
      footer.append(button);
    };
    if (type === 'workflow' && !data.canvas) choose('builtin',data.id,'选择目标流程');
    if (type === 'plugin') {
      const area = add(copy,'details','');
      area.className = 'tools-contract';
      add(area,'summary','查看详情');
      add(area,'p',id + ' · API v' + (data.api_version || 1) + ' · ' + (data.manifest_sha256 || data.module_digest || '').slice(0,12));
      add(area,'p',data.permission || '仅使用已声明的能力');
      add(area,'p','依赖 · ' + (data.requires?.join('、') || '无额外依赖'));
      for (const problem of data.problems || []) add(area,'p',problem);
      if (item.node.length) add(area,'p','预测流程 · ' + item.node.join('、'));
      if (data.available && data.workflow_nodes?.length) choose(data.workflow_nodes[0],id);
    }
    if (type === 'mcp-tool' && data.server_id) {
      const tool = id.slice(data.server_id.length + 1);
      details.append(action('检查工具引用', () => PluginDetails.open('mcp',data.server_id,null,{tool})));
    }
    if (type === 'mcp-tool' && data.tested_at) {
      add(details,'p','最近发现 · ' + new Date(data.tested_at).toLocaleString() + ' · ' +
        (data.diagnostic || (data.reviewed ? '已复核' : '未复核')));
    }
    if (details) {
      const history = add(details,'div','');
      const load = action('查看当前模式执行记录', async () => {
        const scope = AnalysisMode.capture();
        load.disabled = true;
        history.textContent = '读取中…';
        try {
          const data = await api('memory/tools/' + encodeURIComponent(id) + '/history','GET',undefined,AbortSignal.timeout(10000),scope);
          if (!AnalysisMode.current(scope) || !details.isConnected) return;
          history.textContent = data.items.length ? '最近 100 个任务中的执行事件' : '最近 100 个任务没有此工具的执行事件。';
          const states = {completed:'完成', canceled:'已取消', failed:'失败', empty:'无结果', returned:'已返回', not_called:'未调用'};
          for (const event of data.items) {
            const when = new Date(event.timestamp).toLocaleString();
            const elapsed = event.duration_ms == null ? '' : ' · ' + event.duration_ms + ' ms';
            const line = add(history, 'p', '');
            line.append(action(when + ' · ' + (states[event.status] || event.status) + elapsed, () => {
              if (AnalysisMode.current(scope)) ConsoleNavigation.recordChanged(event.task);
            }));
          }
        } catch (error) { history.textContent = '读取失败，可重试。' + error.message; }
        finally { load.disabled = false; }
      });
      details.append(load);
    }
    if (item.state.includes('professional')) {
      add(details,'p','专业模式可绑定 · ' + item.node.join('、') + '。参数和输出以工作流节点的契约为准。');
      choose('mcp',id);
    }
  }
  function bind(root, render, reset) {
    for (const select of root.querySelectorAll('[data-directory]')) select.onchange = render;
    root.querySelector('[data-directory-reset]').onclick = () => {
      for (const el of root.querySelectorAll('[data-tools-tag],[data-tools-search],[data-directory]')) el.value = '';
      reset();
    };
  }
  return {filtered, decorate, bind, page};
})();
