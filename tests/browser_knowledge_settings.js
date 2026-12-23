/* gstack /browse only. The test console is new and empty, including on CI. */
(() => {
  if (location.origin !== 'http://127.0.0.1:19699') throw Error('Disposable knowledge fixture only');
  const key = 'qa.knowledge.settings';
  const prior = JSON.parse(sessionStorage.getItem(key) || 'null');
  const qa = window.kbSettingsQA = {stage: 'running', checks: prior?.checks || []};
  const before = window.fetch, calls = [], faults = [];
  const profile = {name:'研报复核库', description:'核对合成公告的期间和指标', icon:'reports', retrieval:'lexical', top_k:2};
  const company = '清岚智造', query = company + ' 营业收入';
  const visible = el => el?.checkVisibility() && !el.closest('[inert]');
  const find = selector => document.querySelector(selector);
  const get = id => document.getElementById('knowledge-' + id);
  const assert = (ok, label) => { if (!ok) throw Error(label); };
  const report = event => faults.push(event.message || event.reason?.message || '页面异常');
  const pass = label => {
    assert(!faults.length, '页面出现异常 · ' + faults.join('，'));
    qa.checks.push(label);
  };
  addEventListener('error', report);
  addEventListener('unhandledrejection', report);
  window.fetch = async (url, options) => {
    const response = await before(url, options);
    const {pathname,search} = new URL(url, location.origin);
    if (pathname.startsWith('/api/knowledge/')) {
      const data = await response.clone().json().catch(() => null);
      calls.push({path:pathname.replace('/api/knowledge/','') + search, method:options?.method || 'GET',
        body:JSON.parse(options?.body || '{}'), data, ok:response.ok});
    }
    return response;
  };
  const wait = async (test, label) => {
    qa.current = label;
    for (const end = performance.now() + 25000; performance.now() < end;) {
      const result = await test();
      if (result) return result;
      await new Promise(resolve => setTimeout(resolve, 80));
    }
    throw Error('超时 · ' + label);
  };
  const click = async selector => {
    const el = await wait(() => {
      const node = find(selector);
      return visible(node) && !node.disabled && node;
    }, selector);
    el.scrollIntoView({block:'center', behavior:'instant'});
    el.click();
  };
  const hit = id => click('#knowledge-' + id);
  const tab = name => click('[data-dify-kb-tab="' + name + '"]');
  const type = (id, value) => {
    const el = get(id);
    assert(el && !el.disabled, '不可输入 · ' + id);
    el.value = value;
    for (const event of ['input','change']) el.dispatchEvent(new Event(event, {bubbles:true}));
  };
  const apiCall = (path, body) => api('knowledge/' + path, body ? 'POST' : 'GET', body, undefined,
    {...AnalysisMode.capture(), knowledgeScope:'local', knowledgeLibrary:'default'});
  const observed = async (start, path, method='GET') => {
    const call = await wait(() => calls.slice(start).find(r => r.method === method && r.path.startsWith(path)), method + ' ' + path);
    assert(call.ok && call.data, '请求失败 · ' + path);
    return call;
  };
  const matches = values => Object.keys(profile).every(name => values[name] === profile[name]);

  async function openImport(id, expected) {
    const start=calls.length;
    await hit(id);
    await wait(() => find('.knowledge-create-body')?.textContent.includes('目标知识库 · ' + expected), '向导目标库');
    const options=await observed(start,'import/options');
    assert(options.data.library_name===expected && find('[data-import-target]')?.textContent==='目标知识库 · '+expected,
      '恢复草稿后目标库与服务器不一致');
    assert(!find('.knowledge-create-target'), '应添加到当前库');
    assert(visible(find('.knowledge-step-head button')), '向导返回按钮不可见');
    await click('.knowledge-step-head button');
    await wait(() => visible(get('open-card')), '取消后回到目录');
    assert((await apiCall('libraries')).items.length === 1, '取消向导意外创建了库');
  }

  async function setup() {
    const original = await apiCall('profile');
    await openImport('first-import', original.name);
    type('library-filter','ready');
    await wait(() => !visible(get('open-card')) && visible(get('library-empty')), '空库不在有启用文档的列表中');
    type('library-filter','empty');
    assert(visible(get('open-card')), '空库筛选');
    type('library-filter','');
    await hit('open-card');
    await wait(() => visible(get('documents-refresh')), '文档页');
    pass('首次使用入口、目录筛选、取消导入');
    const ids = [];
    for (const n of [1,2,3]) {
      const text = company + '营业收入为' + (28 + n) + '亿元，记录' + n + '。';
      const row = await apiCall('documents', {filename:'合成公告' + n + '.txt',
        data:btoa(String.fromCharCode(...new TextEncoder().encode(text))),
        metadata:{companies:[company],document_date:'2024-12-31',available_date:'2025-03-18'}});
      await wait(async () => {
        const doc = await apiCall('documents/' + row.id);
        assert(doc.status !== 'failed', '合成资料未发布');
        return doc.enabled;
      }, '等待文档发布');
      ids.push(row.id);
    }
    const start = calls.length;
    await hit('documents-refresh');
    await observed(start, 'documents?');
    await wait(() => ids.every(id => visible(find('[data-document-id="' + id + '"]'))), '刷新后显示全部文档');
    await tab('pipeline');
    await wait(() => get('jobs').childElementCount > 0, '任务状态');
    const jobs = calls.length;
    await hit('refresh-jobs');
    await observed(jobs,'queue');
    await observed(jobs,'indexes');
    await hit('jobs-settings');
    await wait(() => get('advanced').open && visible(get('profile')) && !find('#knowledge-profile [type=submit]').disabled,
      '从任务进入模型管理');
    pass('文档和任务刷新、索引管理跳转');

    for (const id of ['name','description','icon','retrieval']) type(id,profile[id]);
    type('top-range','6');
    assert(get('top-k').value === '6', '滑块没有同步数值');
    type('top-k','21');
    assert(!get('top-k').validity.valid && get('top-range').value === '6', '无效数值应被阻止');
    type('top-k',String(profile.top_k));
    assert(get('top-range').value === '2', '数值没有同步滑块');
    const saving = calls.length;
    await click('#knowledge-profile [type=submit]');
    const saved = await observed(saving, 'profile','PUT');
    assert(matches(saved.body) && matches(saved.data) && matches(await apiCall('profile')), '设置与数据库不一致');
    await wait(() => get('profile-status').textContent.includes('已保存'), '保存回执');
    await openImport('rule-change',profile.name);
    pass('档案、双向 Top K、默认策略和规则入口');
    sessionStorage.setItem(key, JSON.stringify({checks:qa.checks}));
    qa.stage = 'reload';
  }

  async function afterReload() {
    type('library-filter','ready');
    await wait(() => visible(get('open-card')) && get('open-card').textContent.includes(profile.name), '重载后按有文档筛选');
    await hit('open-card');
    await tab('search');
    await wait(() => !get('query-mode').disabled && get('limit').value === '2', '恢复检索默认值');
    await hit('retrieval-label');
    await wait(() => visible(get('profile')), '从检索标签返回设置');
    assert(['name','description','icon','retrieval'].every(id => get(id).value === profile[id])
      && get('top-k').value === '2' && get('top-range').value === '2', '重载后设置丢失');
    const unrestricted = await apiCall('search',{query, preset:'stock', retrieval:'lexical', limit:3});
    assert(unrestricted.results.length === 3, '需要三个合格候选验证 Top K');
    const defaults = await apiCall('search',{query,preset:'stock'});
    assert(defaults.results.length === 2 && defaults.retrieval_mode === 'lexical', '服务端默认设置未生效');
    pass('刷新后保留全部字段，服务端默认策略和 Top K 实际生效');

    await tab('search');
    await wait(() => visible(get('query')), '召回测试');
    get('search-filters').open = true;
    type('preset','stock');
    type('query',query);
    type('entity',company);
    const search = async (date, hits) => {
      type('start',date);
      const start = calls.length;
      await click('#knowledge-search [type=submit]');
      const {body,data} = await observed(start,'search','POST');
      assert(body.record && body.retrieval === 'lexical' && body.limit === 2 && body.start_date === date
        && body.entity === company && data.results.length === hits && !data.diagnostics.model_called, '检索未应用条件');
      await wait(() => !find('#knowledge-search [type=submit]').disabled, '召回测试完成');
    };
    await search('2025-01-01',0);
    for (let n=1; n<=9; n++) {
      await apiCall('search',{query:'合成留档' + n,preset:'general',retrieval:'lexical',record:true});
    }
    await search('2024-12-31',2);
    await wait(() => get('history-page').textContent === '1 / 2' && get('history').rows.length === 10,'首屏历史记录');
    assert(get('history-prev').disabled && !get('history-next').disabled, '首页翻页边界');
    const next = calls.length;
    await hit('history-next');
    await observed(next,'recall-history?page=2');
    await wait(() => get('history-page').textContent === '2 / 2' && get('history').rows.length === 1,'历史末页');
    assert(!get('history-prev').disabled && get('history-next').disabled, '末页翻页边界');
    await click('#knowledge-history button');
    assert(get('start').value === '2025-01-01' && get('entity').value === company, '同题旧条件未正确回填');
    const prev = calls.length;
    await hit('history-prev');
    await observed(prev,'recall-history?page=1');
    await wait(() => get('history-page').textContent === '1 / 2','返回最新一页');
    await click('#knowledge-history button');
    assert(get('start').value === '2024-12-31' && get('entity').value === company, '同题新条件未正确回填');
    assert((await apiCall('recall-history?page=1')).total === 11, '载入历史不应再次执行或写入');
    pass('起始日期、主体筛选、双向翻页、历史回填不重发');
    sessionStorage.removeItem(key);
    qa.stage = 'passed';
  }

  (async () => {
    await wait(() => history.state?.analysisMode && memoryKey, '工作区身份');
    ConsoleNavigation.navigate('knowledge');
    await wait(() => visible(get('open-card')), '知识库目录');
    if (get('scope').value !== 'local') type('scope','local');
    if (prior) await afterReload(); else await setup();
  })().catch(error => {
    qa.stage = 'failed';qa.error = String(error);qa.stack = error.stack;
  }).finally(() => {
    window.fetch = before;
    removeEventListener('error',report);
    removeEventListener('unhandledrejection',report);
  });
})();
