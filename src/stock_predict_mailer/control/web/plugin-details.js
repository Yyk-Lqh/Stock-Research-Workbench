/* Local diagnostics and owner-scoped workflow references. No connection test on open. */
window.PluginDetails = (() => {
  const kinds = {mcp:'MCP 服务', market_source:'行情源', chart_renderer:'图表渲染', report_renderer:'报告渲染',
    notifier:'通知渠道', exporter:'数据导出'};
  const uses = {
    chart_renderer:['图表节点', '已校验的时间序列', '图表', '在图表节点选择渲染器，再预览报告。'],
    report_renderer:['报告节点', '已生成的研究分析', '格式化报告', '在报告节点选择支持 HTML 的渲染器。'],
    market_source:['行情与工具节点', '证券代码和时间范围', '报价或行情序列', '在工作区配置行情源，按能力选择报价或日线。'],
    notifier:['邮件交付', '报告与已授权收件人', '投递回执', '在邮件设置核对发送方式和收件人授权。'],
    exporter:['导出', '结构化记录', '指定格式文件', '在数据导出时选择格式。']
  };
  const origins = {current:'当前保存版', schedule:'定时', webhook:'Webhook', github:'GitHub'};
  const actions = {disable:'停用', enable:'启用', delete:'删除'};
  const states = {completed:'已完成',failed:'失败',canceled:'已取消'};
  let current;

  function add(host, tag, content, className) {
    const element = document.createElement(tag);
    if (content) element.textContent = content;
    if (className) element.className = className;
    host.append(element);
    return element;
  }
  function control(host, label, click, cls = 'btn tiny') {
    const button = add(host, 'button', label, cls);
    button.type = 'button';
    button.onclick = click;
    return button;
  }
  function button(id) {
    return control(document.createDocumentFragment(), '详情', () => open('plugin', id));
  }
  function pair(list, key, value) {
    add(list, 'dt', key);
    add(list, 'dd', value || '—');
  }
  function pluginInfo(host, data) {
    const plain = data.kind === 'report_renderer' && !data.capabilities.includes('html');
    const [scope, input, output, help] = uses[data.kind] || ['扩展', '', '', ''];
    const list = add(host, 'dl');
    pair(list,'来源',data.github_url || (data.manifest_sha256?'本地声明':'工作台内置'));
    pair(list,'接口版本','v' + data.api_version);
    pair(list,'内容指纹',(data.manifest_sha256 || data.module_digest)?.slice(0,12));
    pair(list,'插件能力',data.capabilities.join(' · '));
    pair(list,'可选依赖',data.requires.join('、') || '无');
    pair(list,'适用位置',plain ? '文本报告输出' : scope);
    pair(list,'输入与输出',input + ' → ' + output);
    if (data.kind === 'market_source') {
      pair(list,'来源顺序',data.primary_candles ? '首选走势图来源' : data.in_chain ? '已在行情链中' : '未加入行情链');
      if (!data.chain_ok) add(host,'p','行情链配置需要检查，请核对工作区的行情源。','pd-warning');
    }
    if (plain) {
      add(host,'p','用于生成纯文本报告，不能绑定到 HTML 报告节点。','hint');
    } else if (data.manifest_sha256) add(host,'p','使用已导入的声明式导出配置。只处理导出数据，不加载仓库代码。','hint');
    else add(host,'p',help,'hint');
    for (const reason of data.problems) add(host,'p',reason,'pd-warning');
  }

  function mcpInfo(host, profile) {
    const list = add(host,'dl');
    pair(list,'连接方式',profile.transport === 'stdio' ? '本机 stdio' : 'HTTP');
    pair(list,'超时',profile.timeout + ' 秒');
    pair(list,'角色引用',profile.roles.map(role=>role==='main'?'主 Agent':role).join('、') || '无');
    pair(list,'邮件引用',profile.mail ? '已关联邮件设置' : '无');
    add(host,'h3','工具授权 · ' + profile.tools.length);
    if (!profile.tools.length) add(host,'p','还没有授权工具，可通过测试与发现检查服务。','hint');
    for (const tool of profile.tools) {
      const row = add(host,'div','','pd-tool');
      add(row,'code',tool.name);
      const read = tool.effect === 'read';
      const label = read ? (tool.main ? '只读 · 主 Agent' : '只读 · 未分配主 Agent') :
        tool.effect === 'email' ? '邮件专用' : '未授权用于分析';
      const roles={main:'主 Agent',risk:'风险',prediction:'预测',advice:'建议'};
      const detail = read ? tool.blocked || (tool.reviewed?'已复核契约':'无发现记录，执行时校验') : '';
      add(row,'span',[label,detail].filter(Boolean).join(' · '),
        read && profile.enabled && tool.main && !tool.blocked && tool.reviewed ? 'pd-ok' : 'hint');
      if (tool.roles?.length) add(host,'p',tool.name+' 的角色引用 · '+tool.roles.map(role=>roles[role] || role).join('、'),'hint');
    }
    add(host,'p','这里只检查本地配置。测试与发现会连接服务，并读取工具输入说明。','hint');
  }

  function impact(host, flows, context) {
    const total = new Set(flows.map(flow=>flow.id)).size;
    const count = flows.reduce((n,flow)=>n+flow.nodes.length,0);
    add(host,'h3','工作流引用 · ' + total + ' 个流程 · ' + count + ' 个节点');
    add(host,'p','仅含当前身份的已保存流程和启用中的触发版本。不同版本分别计数。','hint');
    const changed=flows.filter(f=>f.nodes.some(n=>Object.values(n.compatibility || {}).some(c=>c.status==='changed')));
    if (changed.length) add(host,'p',changed.length+' 个版本需要重新绑定。请核对参数和输出后再保存。','pd-warning');
    if (!flows.length) add(host,'p','在此范围内未发现引用。','pd-empty');
    for (const flow of flows) {
      const group = add(host,'section','','pd-flow');
      add(group,'strong',flow.name);
      add(group,'p',flow.origins.map(key=>origins[key]).join(' · ') + (flow.draft?' · 草稿':'') + ' · ' +
        flow.revision.slice(0,10),'hint');
      WorkflowLinks.references(group,flow,context);
    }
  }

  async function recent(host, data, scope, visible, dialog, tool) {
    const source = {mcp:'mcp',chart_renderer:'chart',report_renderer:'report'}[data.kind];
    if (!source) return;
    const query = new URLSearchParams({source,limit:5});
    if (source === 'mcp' && !tool) query.set('q',data.id + ':');
    else query.set('binding',tool ? data.id + ':' + tool : data.id);
    add(host,'h3','近期调用 · ' + (scope.mode === 'professional' ? '专业模式' : '普通模式'));
    const status = add(host,'p','正在读取…','hint');
    try {
      const response = await api('memory/tools/history?' + query,'GET',undefined,AbortSignal.timeout(8000),scope);
      if (!visible()) return;
      const rows = response.items.filter(row=>source==='mcp' ? row.binding.startsWith(data.id+':') : row.binding===data.id);
      const count = state=>rows.filter(row=>row.status===state).length;
      status.textContent = rows.length ? '最近匹配的已结束调用，最多 5 条。已完成 '+count('completed')+
        ' · 失败 '+count('failed')+' · 其他 '+(rows.length-count('completed')-count('failed')) : '暂无匹配的已结束调用。';
      for (const row of rows) {
        const label = [row.binding.split(':').pop(),states[row.status] || row.status,
          row.event_id && row.step,row.attempt && '第 '+row.attempt+' 次尝试',
          new Date(row.timestamp).toLocaleString()].filter(Boolean).join(' · ');
        const group = add(host,'div','','revision-heading');
        control(group,label,()=>{
          if (!visible()) return;
          dialog.close();
          document.querySelector('dialog.plugin-workspace[open]')?.close();
          ConsoleNavigation.recordChanged(row.task);
        }, 'btn tiny pd-record');
        ToolActivity.locate(group,row,scope);
      }
    } catch {
      if (visible()) status.textContent = '调用记录读取失败，请重新检查。';
    }
  }

  function open(category, id, change, controls) {
    const tool = !change && category === 'mcp' && controls?.tool;
    current?.close();
    const dialog = document.createElement('dialog');
    current = dialog;
    dialog.className = 'pd-dialog';
    dialog.setAttribute('aria-labelledby','pd-title');
    dialog.dataset.resource = id;
    const head = add(dialog,'header');
    const title = add(head,'h2',category==='mcp'?'服务详情':'插件详情');
    title.id = 'pd-title';
    const close = control(head,'关闭',()=>dialog.close());
    const body = add(dialog,'div','','pd-body');
    const footer = add(dialog,'footer');
    const status = add(footer,'span','','hint');
    status.role = 'status';
    const refresh = control(footer,'重新检查',load);
    const buttons = add(footer,'div','','actions');
    let sequence = 0, busy = false;
    const leave = () => dialog.close();
    window.addEventListener('hashchange',leave);
    dialog.onclose = () => {
      if (current === dialog) current = null;
      window.removeEventListener('hashchange',leave);
      dialog.remove();
    };
    dialog.oncancel = event => { if (busy) event.preventDefault(); };
    document.body.append(dialog);
    dialog.showModal();
    load();

    async function load() {
      const ticket = ++sequence;
      const valid = () => current === dialog && dialog.open && ticket === sequence;
      body.replaceChildren(); buttons.replaceChildren();
      refresh.disabled = true;
      status.textContent = '正在检查依赖和引用…';
      try {
        if (!AnalysisMode.capture().owner) await ensureBrowserMemory();
        if (!valid()) return;
        const scope = AnalysisMode.capture();
        const visible = () => valid() && AnalysisMode.current(scope);
        const path = 'workflows/impact/' + category + '/' + encodeURIComponent(id) +
          (tool ? '?tool=' + encodeURIComponent(tool) : '');
        const result = await api(path,'GET',undefined,AbortSignal.timeout(10000),{...scope,mode:'professional'});
        if (!visible()) return;
        const data = result.resource;
        if (data.id !== id) throw Error('资源已变化，请刷新目录。');
        const mcp = category === 'mcp';
        title.textContent = (actions[change] || (mcp?'服务详情':'插件详情')) + ' · ' + (data.name || data.label);
        const info = add(body,'section','','pd-info');
        const ready = mcp ? data.enabled : data.available;
        const line = add(info,'div','','pd-tool');
        add(line,'h3',kinds[data.kind] || data.kind);
        add(line,'span',mcp ? (ready?'已启用':'已停用') : (ready?'依赖就绪':'缺少依赖'),ready?'pd-ok':'pd-warning');
        add(info,'code',id,'hint');
        if (tool) {
          title.textContent = '工具引用 · ' + tool;
          add(info,'p',data.name + ' · 仅检查已保存的明确绑定。Agent 候选工具不代表已实际调用。','hint');
        } else if (mcp) mcpInfo(info,data); else pluginInfo(info,data);
        const refs = add(body,'section','','pd-refs');
        impact(refs,result.flows,{data,scope,visible,dialog,status,change});
        if (!change) recent(refs,data,scope,visible,dialog,tool);
        status.textContent = '本地检查 · ' + new Date(result.checked_at).toLocaleTimeString();
        if (tool) return;
        if (mcp && !change) {
          const edit = async callback=>{
            try {
              const profile = await api('mcp/'+id,'GET',undefined,AbortSignal.timeout(8000),scope);
              if (visible()) { dialog.close(); callback(profile); }
            } catch (error) { if (visible()) status.textContent = error.message; }
          };
          control(buttons,'编辑授权',()=>edit(controls.edit));
          control(buttons,'主 Agent 授权',()=>{if(visible()){dialog.close();ConsoleNavigation.navigate('settings',{panel:'roles'});}});
          if (data.enabled) control(buttons,'测试与发现',()=>edit(controls.discover));
        }
        if (!change || !mcp) return;
        const deleting = change === 'delete';
        const referenced = data.roles.length || data.mail;
        const note = deleting ? (referenced ? '请先解除角色或邮件引用，再删除服务。' :
          '删除会移除服务配置，保存的节点不会自动解除绑定。') :
          change==='disable' ? '停用会影响整个工作区。使用此服务的节点可能无法运行，已有流程不会被改写。' :
          '启用会恢复服务开关。分析仍需只读授权和主 Agent 授权。';
        const warning = add(body,'p',note,'pd-warning pd-impact-warning');
        body.prepend(warning);
        const submit = control(buttons,'确认' + actions[change], async()=>{
          if (!visible() || busy) return;
          busy = submit.disabled = refresh.disabled = close.disabled = true;
          try {
            await api('mcp/'+id,deleting?'DELETE':'PUT',deleting?{expected_revision:data.revision}:{
              enabled:change==='enable', expected_revision:data.revision
            },undefined,scope);
            if (!visible()) return;
            dialog.close();
            await controls.refresh();
          } catch (error) {
            if (visible()) status.textContent = error.message + ' 请重新检查。';
            else if (AnalysisMode.current(scope)) notice(error.message,true);
          } finally { busy = close.disabled = refresh.disabled = false; }
        }, 'btn tiny primary');
        submit.disabled = deleting ? Boolean(referenced) : data.enabled === (change==='enable');
      } catch (error) {
        if (valid()) status.textContent = '读取失败。' + error.message;
      } finally { if (valid()) refresh.disabled = false; }
    }
  }
  return {open,button,close:()=>current?.close()};
})();
