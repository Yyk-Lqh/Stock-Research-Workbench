/* The catalog describes local configuration. Opening this dialog never pulls a quote. */
window.MarketSettings = (() => {
  const dialog = $('sources-dialog'), list = $('sources-list'), status = $('sources-status');
  const toggle = $('sources-auto'), feedback = $('sources-feedback');
  const stamp = new Intl.DateTimeFormat('zh-CN',{timeZone:'Asia/Shanghai', dateStyle:'short', timeStyle:'short', hour12:false});
  let session;
  const current = s => s && session === s && dialog.open && AnalysisMode.current(s.scope);
  const grantLabel = state => state.granted ? '已按标的授权' : state.selected ? '需重新授权' : '未授权';

  function summary() {
    if (document.body.dataset.view !== 'home' || AnalysisMode.active() !== 'standard') return;
    $('home-feed').textContent = ToolsCenter.marketConfig()?.enabled === false ? '工作区已停用' :
      PonyMarketFeed.autoRefresh() ? '大厅自动刷新' : '大厅已暂停';
    $('home-consent').textContent = grantLabel(ComposerControls.marketState());
  }
  function render() {
    if (!current(session)) return;
    const config = ToolsCenter.marketConfig();
    const state = ComposerControls.marketState();
    const feed = PonyMarketFeed.current();
    const time = Date.parse(feed.snapshot?.as_of);
    toggle.checked = PonyMarketFeed.autoRefresh();
    $('sources-mode').textContent = toggle.checked ? '已开启' : '已暂停';
    const snapshot = Number.isFinite(time) ? '上次快照 · ' + feed.snapshot.source + ' · ' + stamp.format(time) + ' 上海时间' : '本页尚未收到行情快照';
    $('sources-snapshot').textContent = snapshot + (['down','unavailable','stale'].includes(feed.status) ? ' · 暂未更新' : '');
    $('sources-model-name').textContent = $('home-model-name').textContent;
    $('sources-clear').hidden = !state.selected;
    $('sources-grant').textContent = session.loading ? '核对中' : grantLabel(state);
    $('sources-grant').dataset.active = String(!session.loading && state.granted);
    $('sources-refresh').disabled = session.loading;
    list.replaceChildren();
    const trusted = !session.loading && !session.failed && config;
    status.dataset.failed = String(!session.loading && (!trusted || !!config.reason));
    if (!trusted) {
      status.textContent = session.loading ? '正在读取本机配置…' : '暂时无法核对配置。请刷新配置后重试。';
      $('sources-detail').textContent = '请在发送前确认当前标的、工具和授权。';
      return;
    }
    status.textContent = config.reason || '按以下顺序选用，刷新间隔 ' + config.refresh_seconds + ' 秒。未测试外部连接。';
    for (const [index,item] of config.sources.entries()) {
      const row = text(list,'li','');
      text(row,'span',(index+1)+' · '+item.label);
      text(row,'span',[item.quotes && '大厅报价',item.bars && '历史收盘价'].filter(Boolean).join('、') || '请检查配置');
    }
    const prefix = [state.expert,state.ticker].filter(Boolean).join(' · ');
    const detail = state.reason === '已卸载或未安装' ?
      '请在「管理金融工具」中安装' + (state.id === 'stock:market_context' ? '沪深收盘行情' : '沪深日线') + '，再按标的授权。' :
      state.reason || (state.id === 'stock:market_context' ?
      '价格不足时可补充截至预测时点的历史收盘价。' : '专家可按需补查截至预测时点的沪深日线。');
    $('sources-detail').textContent = prefix + ' · ' + detail;
  }
  async function load() {
    const s = session;
    if (!current(s) || s.loading) return;
    s.loading = true;
    feedback.textContent = '';
    render();
    try {
      await ToolsCenter.loadInstalled(true);
      s.failed = false;
    } catch (_) { s.failed = true; }
    finally {
      s.loading = false;
      if (current(s)) render();
    }
  }
  function reset() {
    session = null;
    dialog.close();
    list.replaceChildren();
    toggle.checked = false;
    for (const id of ['status','detail','mode','snapshot','grant','model-name','feedback']) $('sources-'+id).textContent = '';
  }
  $('home-sources').onclick = () => {
    const scope = AnalysisMode.capture();
    if (!scope.owner || scope.mode !== 'standard' || document.body.dataset.view !== 'home' || dialog.open) return;
    session = {scope};
    dialog.showModal();
    load();
  };
  $('sources-close').onclick = reset;
  dialog.onclose = () => { if (!dialog.open && session) reset(); };
  $('sources-refresh').onclick = load;
  toggle.onchange = () => {
    if (!current(session)) return;
    const saved = PonyMarketFeed.setAutoRefresh(toggle.checked,session.scope);
    feedback.textContent = !saved ? '无法保存，请检查浏览器存储权限。' :
      toggle.checked ? '下次进入分析工作台时自动刷新。' : '已暂停大厅刷新，本轮分析授权保持不变。';
    summary();
    render();
  };
  $('sources-clear').onclick = () => {
    if (!current(session)) return;
    const removed = ComposerControls.removeMarket();
    feedback.textContent = removed ? '已从草稿移除行情工具。已提交的任务不受影响。' : '草稿正在切换，请稍后重试。';
    summary();
    render();
    if (removed) $('sources-review').focus();
  };
  function openPage(action) {
    if (!current(session)) return;
    reset();
    action();
  }
  $('sources-review').onclick = () => openPage(() => $('home-market').click());
  $('sources-model').onclick = () => openPage(() => $('home-model').click());
  $('sources-tools').onclick = () => openPage(() => {
    ConsoleNavigation.navigate('tools',{analysisMode:'standard',focus:true});
    document.querySelector('[data-tools-tab="finance"]')?.click();
  });
  const refresh = () => { summary(); render(); };
  document.addEventListener('analysis-tools-updated',refresh);
  window.addEventListener('storage',event => {
    if (!event.key || event.key.endsWith('.standard.hall-auto-refresh')) refresh();
  });
  return {summary,reset};
})();
