/* Read only. The composer re-reads the tool directory on an explicit handoff. */
window.CommonTools = (() => {
  const dialog = $('common-dialog'), list = $('common-list'), search = $('common-search');
  const errors = $('common-errors'), status = $('common-status'), more = $('common-more');
  const filters = [...dialog.querySelectorAll('[data-common-order]')];
  const endpoints = {catalog:'memory/tools', usage:'memory/tools/history?view=usage'};
  const labels = {catalog:'工具目录', usage:'调用统计'};
  const size = 8;
  let session;
  const current = s => s && session === s && dialog.open && AnalysisMode.current(s.scope) &&
    document.body.dataset.view === 'home';
  const normalize = value => value.normalize('NFKC').toLowerCase();
  function button(parent,label,click,cls='home-link') {
    const b = text(parent,'button',label,cls);
    b.type = 'button';
    b.onclick = click;
    return b;
  }
  function cancelDetails(s) {
    s.detail?.abort();
    s.detail = null;
  }
  function reset() {
    session?.controller.abort();
    session = null;
    dialog.close();
    search.value = status.textContent = '';
    list.replaceChildren();
    errors.replaceChildren();
    more.hidden = true;
  }
  function leave(s,page,item) {
    if (!current(s)) return;
    reset();
    ConsoleNavigation.navigate(page,{analysisMode:'standard',focus:true});
    if (item && AnalysisMode.current(s.scope)) ComposerControls.locateTool(item);
  }
  async function history(s,item,box) {
    cancelDetails(s);
    const ticket = s.detail = new AbortController();
    const valid = () => current(s) && s.detail === ticket && box.isConnected;
    box.textContent = '正在读取最近调用…';
    try {
      const signal = AbortSignal.any([ticket.signal,s.controller.signal,AbortSignal.timeout(10000)]);
      const query = new URLSearchParams({binding:item.id,limit:'3'});
      const data = await api('memory/tools/history?'+query,'GET',undefined,signal,s.scope);
      if (!valid()) return;
      box.textContent = data.items.length ? '最近调用 · 上海时间' : '暂无调用记录';
      const names = {completed:'已完成',failed:'失败',canceled:'已取消',retry:'重试'};
      for (const event of data.items) {
        const row = text(box,'div','');
        text(row,'span',ToolActivity.time(event.timestamp));
        const elapsed = Number.isFinite(event.duration_ms) ? event.duration_ms+' ms' : '';
        text(row,'span',[names[event.status] || event.status,elapsed,event.code].filter(Boolean).join(' · '));
      }
    } catch (_) {
      if (!valid()) return;
      box.textContent = '调用记录读取失败。';
      button(box,'重试',()=>history(s,item,box));
    }
  }
  function addRow(s,item) {
    const stat = s.stats?.get(item.id);
    const row = text(list,'div','','common-row');
    const toggle = button(row,'',null,'common-summary');
    toggle.dataset.commonTool = item.id;
    toggle.setAttribute('aria-expanded','false');
    const info = text(toggle,'span','');
    text(info,'strong',item.name);
    const usage = stat ? stat.count+' 次 · '+ToolActivity.time(stat.recent) :
      !s.stats ? '统计待核对' : s.truncated ? '未列入统计' : '暂无调用';
    text(info,'small',item.kind==='mcp-tool' ? [item.source,usage].filter(Boolean).join(' · ') : usage);
    const reason = !s.catalog ? '目录读取失败，暂时无法核对权限。' :
      !item.installed ? '工具未安装或已卸载。' : ComposerControls.toolReason(item);
    const label = !s.catalog ? '待核对' : !item.installed ? '未安装' : reason ? '暂不可用' :
      item.market_revision ? '按标的授权' : '已安装';
    text(toggle,'span',label,'common-badge').dataset.ready = String(!reason);
    text(toggle,'span','›','common-arrow').setAttribute('aria-hidden','true');
    const detail = text(row,'div','','common-detail');
    detail.hidden = true;
    toggle.onclick = () => {
      if (!current(s)) return;
      const expand = detail.hidden;
      cancelDetails(s);
      if (s.expanded) {
        s.expanded.toggle.setAttribute('aria-expanded','false');
        s.expanded.detail.hidden = true;
        s.expanded.detail.replaceChildren();
        s.expanded = null;
      }
      if (!expand) return;
      s.expanded = {toggle,detail};
      toggle.setAttribute('aria-expanded','true');
      detail.hidden = false;
      text(detail,'p',[item.source,item.kind==='mcp-tool' && item.id].filter(Boolean).join(' · '),'common-source');
      if (item.description) text(detail,'p',item.description);
      if (item.requirements) text(detail,'p',item.requirements);
      if (reason) text(detail,'p',reason,'common-reason');
      if (item.installed) {
        const action = button(detail,'在工作台查看',()=>leave(s,'analysis',item));
        action.setAttribute('aria-label','在工作台查看 '+item.name);
      }
      const box = text(detail,'div','','common-history');
      box.setAttribute('role','status');
      history(s,item,box);
      toggle.scrollIntoView({block:'nearest'});
    };
  }
  function append(s) {
    const start = list.childElementCount;
    s.rows.slice(start,start+size).forEach(item=>addRow(s,item));
    more.hidden = list.childElementCount >= s.rows.length;
    if (start) list.children[start]?.querySelector('button').focus();
  }
  function render(s) {
    if (!current(s)) return;
    cancelDetails(s);
    s.expanded = null;
    list.replaceChildren();
    errors.replaceChildren();
    more.hidden = true;
    $('common-refresh').disabled = s.loading;
    for (const filter of filters) {
      filter.setAttribute('aria-pressed',String(filter.dataset.commonOrder===s.order));
    }
    if (s.loading) {status.textContent = '正在读取个人工具和调用统计…';return;}
    for (const key of Object.keys(endpoints)) {
      if (!s[key]) {
        const line = text(errors,'div',labels[key]+'读取失败。');
        button(line,'重试'+labels[key],()=>load(s,[key]));
      }
    }
    if (!s.catalog && !s.usage) {
      status.textContent = '无法读取常用工具。请重试或返回工作台。';
      return;
    }
    const installed = s.order==='installed';
    if (!(installed ? s.catalog : s.usage)) {
      status.textContent = installed ? '可以切换到最近使用。' : '可以切换到已安装。';
      return;
    }
    const query = normalize(search.value.trim());
    const rows = installed ? [...s.catalog.values()].filter(item=>item.installed) :
      s.usage.flatMap(stat=>{
        const item = s.catalog?.get(stat.binding);
        if (item) return [item];
        // Removed MCP services may be absent from the current directory.
        if (!/^(?:stock|[a-f0-9]{32}):[\w.-]+$/.test(stat.binding)) return [];
        return [{id:stat.binding,name:ToolActivity.title(stat.binding),source:'历史工具'}];
      });
    if (s.order==='count') rows.sort((a,b)=>s.stats.get(b.id).count-s.stats.get(a.id).count);
    s.rows = rows.filter(item=>normalize([item.name,item.source,item.id].join(' ')).includes(query));
    status.textContent = !s.rows.length ? query ? '没有匹配的工具。' : installed ? '还没有安装工具。' :
      '暂无调用记录，可切换到已安装查看工具。' :
      s.rows.length+' 项 · 含失败和重试 · 上海时间';
    if (s.truncated) status.textContent += ' 仅统计最近使用的 2000 个工具。';
    append(s);
  }
  async function load(s,keys=Object.keys(endpoints)) {
    if (!current(s) || s.loading) return;
    s.loading = true;
    render(s);
    await Promise.all(keys.map(async key=>{
      try {
        const signal = AbortSignal.any([s.controller.signal, AbortSignal.timeout(10000)]);
        const data = await api(endpoints[key],'GET',undefined,signal,s.scope);
        if (!current(s)) return;
        if (key==='catalog') s.catalog = new Map(data.tools.map(item=>[item.id,item]));
        else {
          s.usage = data.items;
          s.stats = new Map(data.items.map(item=>[item.binding,item]));
          s.truncated = data.truncated;
        }
      } catch (_) {
        s[key] = null;
        if (key==='usage') {s.stats = null;s.truncated = false;}
      }
    }));
    if (!current(s)) return;
    s.loading = false;
    if (!s.usage && s.catalog) s.order = 'installed';
    else if (!s.catalog && s.order==='installed') s.order = 'recent';
    render(s);
  }
  $('home-tools').onclick = () => {
    const scope = AnalysisMode.capture();
    if (scope.mode!=='standard' || !scope.owner || dialog.open || document.body.dataset.view!=='home') return;
    session = {scope,controller:new AbortController(),order:'recent',loading:false};
    dialog.showModal();
    load(session);
  };
  for (const filter of filters) filter.onclick = () => {
    if (!current(session)) return;
    session.order = filter.dataset.commonOrder;
    render(session);
  };
  search.oninput = () => render(session);
  more.onclick = () => {if (current(session)) append(session);};
  $('common-refresh').onclick = () => load(session);
  $('common-close').onclick = reset;
  $('common-manage').onclick = () => leave(session,'tools');
  $('common-return').onclick = () => leave(session,'analysis');
  dialog.onclose = () => {if (!dialog.open && session) reset();};
  return {reset};
})();
