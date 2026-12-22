/* All guide chapters and destinations, only on the disposable local fixture. */
(async () => {
  const state = window.usageCatalogQA = {stage:'starting', width:innerWidth, chapters:[], nodes:[], manuals:[], routes:[]};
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
    const manual = path => root.querySelector('[data-guide-manual="' + path.split('/')[1] + '"]');
    const checkLinks = article => {
      for (const link of article.querySelectorAll('[data-guide-topic]')) {
        const path = link.dataset.guideTopic;
        assert((chapter(path) || manual(path)) && ConsoleGuide.resolve(path) === path &&
          link.hash === (path === 'start' ? '#overview' : '#overview/' + path),
          'Broken link from ' + article.querySelector('h2').textContent + ' to ' + path);
      }
    };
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
      const target = entry.closest('article').dataset.guideChapter + '/' + key;
      assert(result?.querySelector('a').dataset.guideTopic === target && result.querySelector('a').textContent.includes(name) &&
        result.querySelector('p').textContent.includes('用途与输入'), 'Wrong node preview for ' + key + ' · ' + result?.textContent);
      state.nodes.push(key);
    }
    const market = search('ｍａｒｋｅｔ＿ｂｒｅａｄｔｈ');
    assert(market.textContent.includes('市场涨跌分布'), 'Full-width identifier');
    $('guide-search').requestSubmit();
    await frame();
    const hit = $('guide-node-market_breadth-title');
    assert(location.hash === '#overview/node-market/market_breadth' && visible(hit) &&
      document.activeElement === hit && hit.getBoundingClientRect().top < innerHeight, 'Search did not open the node manual');
    await capture('market-node');
    for (const [query, target, excerpt] of [
      ['预测归档','forecasts'], ['MAE，RMSE','observations'], ['报告对比','reports'],
      ['本机 Ollama','settings'], ['召回测试，汇总证据','knowledge'], ['IF／ELSE','node-logic/branch'],
      ['MCP','mcp'], ['MCP 上下文','node-prediction/retrieval'], ['节点说明','nodes'],
      ['预测归档节点','node-prediction/forecast'], ['主分析节点','node-prediction/prediction-analysis'],
      ['风险复核','node-prediction/review-risk'], ['GitHub 集成事件','triggers/integration'],
      ['本轮分工','roles'], ['OpenAPI','extensions'], ['魔法日历','profile'], ['模型已删除','help'],
      ['角色专家工具联用','collaboration','预测角色查行情'], ['没有分工选项','collaboration','配置角色授权'],
      ['专家按需查询','collaboration','预测分析补查事实'], ['专家没有调用工具','collaboration','tool_calls'],
      ['EXPERT_TOOL_LIMIT','collaboration','汇总'], ['EXPERT_TOOL_UNAVAILABLE','collaboration','模型服务'],
      ['角色没有参与','collaboration','最大委派深度'], ['分工不见了','collaboration','一次提交'],
      ['谁调用了工具','collaboration','返回专家研判'], ['CHILD_TIMEOUT','collaboration','迟到的事实'],
      ['预测复盘','forecasts','个人预测复盘'], ['导入预测','materials','导入上游预测 JSON'],
      ['下载报告','reports','查看报告'], ['配置模型','settings','模型服务'], ['模型密钥','settings','API 密钥'],
      ['模型连接失败','help','基础地址'], ['个人资料','profile','头像'], ['测试连接','settings','计费'],
      ['行情授权','market','工具'], ['普通分析','analysis','新建分析'], ['发送邮件','mail','投递'],
      ['模型参数','model-controls','模型设置'], ['参数不生效','model-controls','保存节点'],
      ['共享模型配置','model-controls','同一画布'], ['同步参数','model-controls','保存节点时同步生成参数'],
      ['恢复继承','model-controls','同步未勾选'], ['读取链接','model-controls','公开链接'],
      ['生成会话标题','model-controls','原会话名'], ['SMTP 授权码','mail','SMTP_PASSWORD'],
      ['普通模式发邮件','mail','分析完成后投递'], ['专业模式邮件','mail','本轮授权'],
      ['研究问答邮件','mail','填写收件邮箱'], ['邮件回执','mail-receipts','任务详情'],
      ['收不到邮件','mail-receipts','垃圾邮件'], ['结果未知','mail-receipts','不会自动重发'],
      ['部分投递完成','mail-receipts','明确失败'], ['没有附件','mail-receipts','PNG'],
      ['取消任务','analysis','停止任务'], ['交易日历','forecasts','导入日历'], ['观测 CSV','observations','synthetic']
    ]) {
      const result = search(query);
      assert(result?.querySelector('a').dataset.guideTopic === target && fits(),
        'Unexpected first result for ' + query + ' · ' + result?.querySelector('a').dataset.guideTopic);
      if (excerpt) assert(result.querySelector('p').textContent.includes(excerpt), 'Wrong preview for ' + query);
    }
    for (const [query, destination, phrase] of [
      ['参数不生效','model-controls','保存节点'], ['收不到邮件','mail-receipts','垃圾邮件'],
      ['找不到本轮分工','collaboration','配置角色授权'], ['选了工具没调用','collaboration','调用次数']
    ]) {
      search(query);
      $('guide-search').requestSubmit();
      await frame();
      const section = chapter(destination), hit = section.querySelector('.guide-hit');
      const answer = hit?.tagName === 'DT' ? hit.nextElementSibling : hit;
      assert(visible(section) && visible(hit) && answer.textContent.includes(phrase) &&
        hit.getBoundingClientRect().top < innerHeight && answer.getBoundingClientRect().bottom > 0,
        'Lookup did not reveal the matching answer for ' + query);
    }
    search('');
    const manuals = [...$('guide-node-directory').querySelectorAll('a')];
    const entries = [...root.querySelectorAll('dt[data-guide-node],dt[data-guide-variant]')];
    assert(manuals.length === entries.length && manuals.length === root.querySelectorAll('[data-guide-manual]').length,
      'Manual directory incomplete');
    const examples = new Set();
    for (const [n, shortcut] of manuals.entries()) {
      const path = shortcut.dataset.guideTopic, [parent, key] = path.split('/');
      const entry = entries[n], page = manual(path), heading = page.querySelector('h2');
      assert(entry.querySelector('a').hash === shortcut.hash && entry.closest('article') === chapter(parent) &&
        key === (entry.dataset.guideNode || entry.dataset.guideVariant), 'Wrong guide destination ' + path);
      shortcut.click();
      await frame();
      assert(visible(page) && root.querySelectorAll('article:not([hidden])').length === 1 &&
        location.hash === shortcut.hash && selector.value === parent && heading === document.activeElement &&
        heading.textContent === shortcut.textContent, 'Manual navigation ' + path);
      assert(fits() && page.scrollWidth <= page.clientWidth + 1, 'Horizontal overflow ' + path);
      const sample = page.querySelector('.guide-checks p')?.textContent;
      assert(page.querySelectorAll('ol li').length >= 3 && sample && !examples.has(sample) &&
        ['用途与输入','输出与接线','遇到问题'].every(label => page.textContent.includes(label)), 'Incomplete manual ' + path);
      examples.add(sample);
      checkLinks(page);
      if (['llm','analysis','prediction-analysis','classifier','extract'].includes(key))
        assert(page.querySelector('[data-guide-topic="model-controls"]'), 'Missing model settings link for ' + key);
      if (['delivery','variable-delivery'].includes(key))
        assert(['mail','mail-receipts'].every(id => page.querySelector('[data-guide-topic="' + id + '"]')),
          'Missing mail setup or receipt link for ' + key);
      for (const [direction, adjacent] of [['previous', manuals[n-1]], ['next', manuals[n+1]]]) {
        const link = $('guide-' + direction);
        assert(adjacent ? visible(link) && link.hash === adjacent.hash : !visible(link), 'Wrong manual ' + direction + ' ' + key);
      }
      if (key === 'code') {
        await capture('manual-code');
        const copy = page.querySelector('.guide-checks button'), code = page.querySelector('pre').textContent;
        const status = page.querySelector('[role=status]');
        // Do not write to a real clipboard during browser acceptance.
        let copied;
        const stub = {writeText:async text => {copied = text;}};
        Object.defineProperty(navigator, 'clipboard', {configurable:true, value:stub});
        try {
          copy.click();
          await frame();
          assert(copied === code && status.textContent.includes('已复制'), 'Code sample was not copied verbatim');
          stub.writeText = async () => {throw Error('Clipboard permission disabled');};
          copy.click();
          await frame();
          assert(window.getSelection().toString() === code && status.textContent.includes('手动复制'), 'Copy fallback');
          window.getSelection().removeAllRanges();
        } finally {
          delete navigator.clipboard;
        }
      }
      state.manuals.push(path);
    }
    $('guide-previous').click();
    await frame();
    assert(location.hash === manuals.at(-2).hash, 'Previous manual');
    $('guide-next').click();
    await frame();
    assert(location.hash === manuals.at(-1).hash, 'Next manual');
    manual(state.manuals.at(-1)).querySelector('[data-guide-topic="nodes"]').click();
    await frame();
    assert(visible(chapter('nodes')), 'Manual directory link');
    await capture('node-directory');
    chapter('node-logic').querySelector('[data-guide-node="branch"] a').click();
    await frame();
    const branch = manual('node-logic/branch'), relative = branch.querySelector('[data-guide-topic="node-logic/aggregate"]');
    relative.scrollIntoView({block:'center',behavior:'instant'});
    relative.focus({preventScroll:true});
    const before = scrollY;
    relative.click();
    await frame();
    assert(visible(manual('node-logic/aggregate')), 'Related node link');
    history.back();
    await wait(() => visible(branch) && relative === document.activeElement && Math.abs(scrollY-before) <= 1,
      'Restore manual reading position and focus');
    ConsoleNavigation.navigate('overview', {panel:'node-logic/retired-node'});
    await frame();
    assert(visible(chapter('node-logic')) && location.hash === '#overview/node-logic', 'Unknown node fallback');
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
      checkLinks(section);
      state.chapters.push(key);
      if (['start','collaboration','observations','node-logic','extensions','model-controls','mail','mail-receipts'].includes(key))
        await capture('guide-' + key);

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
