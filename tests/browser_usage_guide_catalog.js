/* All guide chapters and destinations, only on the disposable local fixture. */
(async () => {
  const state = window.usageCatalogQA = {stage:'starting', width:innerWidth, chapters:[], nodes:[], routes:[]};
  const assert = (ok, label) => { if (!ok) throw Error(label); };
  const frame = () => new Promise(resolve => requestAnimationFrame(resolve));
  async function wait(test, label) {
    for (let i = 0; i < 180; i++) {
      if (test()) return;
      await new Promise(resolve => setTimeout(resolve, 40));
    }
    throw Error(label + ' · ' + location.hash);
  }
  async function capture(name) {
    state.stage = name;
    await wait(() => window.usageCatalogContinue === name, 'Screenshot ' + name);
  }
  try {
    assert(location.origin === 'http://127.0.0.1:19923', 'Use the guide fixture');
    const root = document.querySelector('.guide-page');
    const index = root.querySelector('.guide-index');
    const topics = [...index.querySelectorAll('[data-guide-topic]')];
    const selector = $('guide-topic'), input = $('guide-query');
    const small = innerWidth <= 760;
    const visible = el => el?.checkVisibility() && !el.closest('[inert]');
    const chapter = key => root.querySelector('[data-guide-chapter="' + key + '"]');
    const fits = () => document.documentElement.scrollWidth <= innerWidth + 1;
    const search = query => {
      input.value = query;
      input.dispatchEvent(new Event('input', {bubbles:true}));
      return $('guide-search-links').firstElementChild;
    };
    await wait(() => visible(chapter('node-market')) && AnalysisMode.capture().owner, 'Deep link');
    if (small && document.documentElement.dataset.theme !== 'dark') $('theme-toggle').click();
    assert(visible(selector) === small && visible(index) !== small, 'Wrong navigation for this viewport');
    assert(selector.options.length === topics.length, 'Incomplete mobile index');
    assert(new Set([...root.querySelectorAll('[id]')].map(el => el.id)).size === root.querySelectorAll('[id]').length,
      'Duplicate guide control or heading ID');

    // Exercise both names and machine identifiers from the actual node library.
    const nodes = WorkflowNodeUI.groups.flatMap(([, , items]) => items);
    for (const [key, name] of nodes) {
      const entry = root.querySelector('[data-guide-node="' + key + '"]');
      assert(entry && entry.textContent.includes(name) && entry.nextElementSibling?.textContent.trim(), 'Node entry ' + key);
      const result = search(key);
      assert(result?.querySelector('a').dataset.guideTopic === entry.closest('article').dataset.guideChapter &&
        result.querySelector('p').textContent.includes(name), 'Wrong node preview for ' + key);
      state.nodes.push(key);
    }
    const market = search('ｍａｒｋｅｔ＿ｂｒｅａｄｔｈ');
    assert(market.textContent.includes('市场涨跌分布'), 'Full-width identifier');
    $('guide-search').requestSubmit();
    await frame();
    const hit = chapter('node-market').querySelector('.guide-hit');
    assert(hit?.dataset.guideNode === 'market_breadth' && hit.getBoundingClientRect().top < innerHeight,
      'Search did not bring the matching node into view');
    await capture('market-node');
    for (const [query, target, excerpt] of [
      ['预测归档','forecasts'], ['MAE，RMSE','observations'], ['报告对比','reports'],
      ['本机 Ollama','settings'], ['召回测试，汇总证据','knowledge'], ['IF／ELSE','node-logic'],
      ['本轮分工','roles'], ['OpenAPI','extensions'], ['魔法日历','profile'], ['模型已删除','help'],
      ['预测复盘','forecasts','个人预测复盘'], ['导入预测','materials','导入上游预测 JSON'],
      ['下载报告','reports','查看报告'], ['配置模型','settings','模型服务'], ['模型密钥','settings','API 密钥'],
      ['模型连接失败','help','基础地址'], ['个人资料','profile','头像'], ['测试连接','settings','计费'],
      ['行情授权','market','工具'], ['普通分析','analysis','新建分析'], ['发送邮件','mail','投递'],
      ['取消任务','analysis','停止任务'], ['交易日历','forecasts','导入日历'], ['观测 CSV','observations','synthetic']
    ]) {
      const result = search(query);
      assert(result?.querySelector('a').dataset.guideTopic === target && fits(), 'Unexpected first result for ' + query);
      if (excerpt) assert(result.querySelector('p').textContent.includes(excerpt), 'Wrong preview for ' + query);
    }
    search('');
    state.stage = 'running';
    for (const [n, topic] of topics.entries()) {
      const key = topic.dataset.guideTopic, section = chapter(key);
      const title = section.querySelector('h2');
      assert(selector.options[n].value === key && topic.textContent === title.textContent &&
        selector.options[n].label === title.textContent, 'Title mismatch ' + key);
      if (small) {
        selector.value = key;
        selector.dispatchEvent(new Event('change', {bubbles:true}));
      } else topic.click();
      await frame();
      assert(visible(section) && root.querySelectorAll('article:not([hidden])').length === 1 &&
        location.hash === topic.hash && selector.value === key && topic.getAttribute('aria-current') === 'location' &&
        document.activeElement === title, 'Chapter navigation ' + key);
      assert(fits() && section.scrollWidth <= section.clientWidth + 1, 'Horizontal overflow ' + key);
      assert(scrollY === 0, 'Chapter opened at the previous scroll position ' + key);
      for (const [direction, adjacent] of [['previous', topics[n-1]], ['next', topics[n+1]]]) {
        const link = $('guide-' + direction);
        assert(adjacent ? visible(link) && link.hash === adjacent.hash : !visible(link), 'Wrong ' + direction + ' ' + key);
      }
      if (!small) {
        const rect = topic.getBoundingClientRect(), panel = index.getBoundingClientRect();
        assert(rect.top >= panel.top - 1 && rect.bottom <= Math.min(innerHeight,panel.bottom) + 1, 'Active link outside index ' + key);
      }
      for (const link of section.querySelectorAll('[data-guide-topic]'))
        assert(chapter(link.dataset.guideTopic), 'Broken link from ' + key);
      state.chapters.push(key);
      if (['start','observations','node-logic','extensions'].includes(key)) await capture('guide-' + key);

      // The 320px case checks all text, touch targets and the dropdown. Desktop follows each shortcut.
      for (const action of section.querySelectorAll('[data-guide-route]')) {
        action.scrollIntoView({block:'center', behavior:'instant'});
        const rect = action.getBoundingClientRect();
        assert(visible(action) && !action.disabled && rect.left >= 0 && rect.right <= innerWidth + 1 &&
          action.contains(document.elementFromPoint(rect.x + rect.width/2,rect.y + rect.height/2)), 'Blocked ' + action.id);
        if (small) continue;
        const {guideRoute:view, guideMode:mode, guidePanel:tab} = action.dataset;
        const source = location.hash, priorMode = AnalysisMode.active();
        action.focus({preventScroll:true});
        action.click();
        await wait(() => location.hash.split('/')[0] === '#' + view && !visible(root), 'Destination ' + action.id);
        if (mode) assert(AnalysisMode.active() === mode, 'Unexpected analysis mode ' + action.id);
        if (view === 'tools')
          assert(document.querySelector('[data-tools-tab][aria-selected="true"]').dataset.toolsTab === tab, 'Tool tab ' + tab);
        if (view === 'settings')
          assert($('settings-nav').querySelector('[aria-current]').dataset.panel === tab, 'Settings panel ' + tab);
        if (view === 'records')
          assert(visible($(tab === 'forecasts' ? 'forecast-records' : 'task-records')), 'Record tab ' + action.id);
        if (view === 'personalization')
          assert(visible(document.querySelector('[data-personalization-panel="' + tab + '"]')), 'Appearance ' + tab);
        if (view.startsWith('workflow-')) assert(AnalysisMode.active() === 'professional', 'Workflow mode');
        state.routes.push(action.id);
        history.back();
        await wait(() => visible(section) && location.hash === source && document.activeElement === action &&
          AnalysisMode.active() === priorMode, 'Return from ' + action.id);
      }
    }
    $('guide-previous').click();
    await frame();
    assert(selector.value === topics.at(-2).dataset.guideTopic, 'Previous chapter');
    $('guide-next').click();
    await frame();
    assert(selector.value === topics.at(-1).dataset.guideTopic, 'Next chapter');
    index.scrollTop = 0;
    $('guide-directory').scrollIntoView({block:'end', behavior:'instant'});
    $('guide-directory').click();
    assert(document.activeElement === (small ? selector : topics.at(-1)) && !scrollY, 'Return to table of contents');
    if (!small) {
      const current = document.activeElement.getBoundingClientRect(), panel = index.getBoundingClientRect();
      assert(current.top >= panel.top && current.bottom <= panel.bottom + 1, 'Focused chapter is outside the index');
    }
    assert(state.chapters.length === topics.length && state.nodes.length === nodes.length, 'Unvisited entries');
    if (!small) assert(state.routes.length === root.querySelectorAll('[data-guide-route]').length, 'Untested shortcuts');
    state.stage = 'passed';
  } catch (error) {
    state.error = error.stack;
    state.stage = 'failed';
  }
})();
