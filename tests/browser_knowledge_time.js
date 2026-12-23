/* 仅在隔离回环工作区声明合成资料的发布时间，调用实际上传、检索和汇总接口。 */
(() => {
  if (location.origin !== 'http://127.0.0.1:19591') throw Error('仅限隔离资料时点验收');
  const qa = window.publicationQA = {stage:'running', checks:[], calls:0};
  const assert = (ok, label) => { if (!ok) throw Error(label); };
  const wait = async (fn, label, timeout = 25000) => {
    const end = performance.now() + timeout;
    while (performance.now() < end) {
      const result = fn();
      if (result) return result;
      await new Promise(resolve => setTimeout(resolve, 70));
    }
    throw Error([label, $('notice')?.textContent, $('knowledge-search-status')?.textContent].join(' · '));
  };
  const frame = async stage => {
    qa.stage = stage;
    await wait(() => window.publicationContinue === stage, '截图 ' + stage, 95000);
  };
  const type = (control, value) => {
    control.value = value;
    control.dispatchEvent(new Event('input', {bubbles:true}));
  };
  const wizard = () => document.querySelector('.knowledge-create-main');
  const click = title => [...wizard().querySelectorAll('button')].find(el => el.textContent === title).click();
  const form = $('knowledge-search'), result = $('knowledge-results'), cutoff = $('knowledge-cutoff');
  const buttons = () => [...document.querySelectorAll('.kb-history-query')];
  const real = window.fetch;
  let release, blocking = false;
  window.fetch = async (url, options) => {
    if (String(url).split('?')[0] === '/api/knowledge/search') {
      qa.calls++;
      const response = await real(url, options);
      if (blocking) await new Promise(resolve => { release = resolve; });
      return response;
    }
    return real(url, options);
  };
  window.measureReview = () => {
    applyTheme(qa.stage === 'query-time' ? 'dark' : 'light', {animate:false});
    const root = qa.stage === 'source-time' ? document.querySelector('.kb-publication')
      : qa.stage === 'query-time' ? $('knowledge-search-filters') : result;
    const blocked = [];
    const controls = [...root.querySelectorAll('summary,button,input,select')].filter(el => el.checkVisibility());
    for (const el of controls) {
      el.scrollIntoView({block:'center', behavior:'instant'});
      const r = el.getBoundingClientRect();
      if (r.left < -1 || r.right > innerWidth + 1 || !el.contains(document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2)))
        blocked.push(el.id || el.tagName);
    }
    (qa.stage === 'query-time' ? cutoff : root).scrollIntoView({block:'center', behavior:'instant'});
    const doc = document.documentElement;
    return JSON.stringify({blocked, controls:controls.length, overflow:Math.max(doc.scrollWidth - innerWidth, root.scrollWidth - root.clientWidth)});
  };
  (async () => {
    await wait(() => window.KnowledgeUI && history.state?.analysisMode && memoryKey, '等待控制台');
    ConsoleNavigation.navigate('knowledge');
    await wait(() => $('knowledge-open-card').checkVisibility(), '资料目录');
    $('knowledge-open-card').click();
    await wait(() => $('knowledge-documents-add').checkVisibility(), '文档列表');
    $('knowledge-documents-add').click();
    const picker = await wait(() => $('knowledge-create-file'), '选择文件');
    const files = new DataTransfer();
    for (const marker of ['晨报', '修订', '日刊']) files.items.add(new File(['RiverClock 合成资料 ' + marker], marker + '.txt'));
    picker.files = files.files;
    picker.dispatchEvent(new Event('change', {bubbles:true}));
    await wait(() => document.querySelectorAll('.kb-publication').length === 3, '逐份资料时刻');
    const fields = [...document.querySelectorAll('.kb-publication')];
    // Use a completed day for the 09:30 boundary, including runs before 09:30 Beijing time.
    const day = '2025-12-31';
    const today = () => new Date(Date.now()+8*3600000).toISOString().slice(0,10);
    const dayOnly = fields[2].closest('.kb-import-file').querySelector('input[type=date][required]');
    assert(dayOnly.value === today(), '上传的默认可用日与北京时间不符');
    type(dayOnly, day);
    const set = (i, name, time) => type(fields[i].querySelector('[data-publication-field=' + name + ']'), day + 'T' + time);
    fields[0].open = true;
    set(0, 'published', '09:00');
    click('开始导入');
    assert(!$('knowledge-segment-form').checkValidity(), '单边声明被接受');
    set(0, 'available', '08:59:59');
    click('开始导入');
    assert(!$('knowledge-segment-form').checkValidity() && fields[0].textContent.includes('不得早于'), '倒序时刻被接受');
    set(0, 'available', '09:30:00');
    set(1, 'published', '09:20');
    set(1, 'available', '09:30:01');
    assert($('knowledge-segment-form').checkValidity() && !fields[2].querySelector('input').value, '文件之间相互污染');
    await frame('source-time');
    click('开始导入');
    await wait(() => [...wizard().querySelectorAll('.knowledge-import-row .tag')].filter(el => el.textContent === '可检索').length === 3,
      '三份资料发布');
    click('查看文档列表');
    await wait(() => $('knowledge-documents-add').checkVisibility(), '返回文档列表');
    const docs = (await api('knowledge/documents')).items;
    const late = docs.find(doc => doc.filename === '修订.txt').metadata;
    const unknown = docs.find(doc => doc.filename === '日刊.txt').metadata;
    assert(late.available_at.endsWith('09:30:01+08:00') && !unknown.available_at && unknown.available_date === day, '可用时间精度丢失');
    qa.checks.push('三份上传、成对校验、跨文件隔离与日期精度');
    const tab = [...document.querySelectorAll('[data-dify-kb-tab="search"]')].find(n => n.checkVisibility());
    tab.click();
    await wait(() => $('knowledge-query').checkVisibility() && !$('knowledge-profile').querySelector('[type="submit"]').disabled, '召回测试');
    $('knowledge-search-filters').open = true;
    assert($('knowledge-asof').value === today(), '召回的默认截止日与北京时间不符');
    type($('knowledge-query'), 'RiverClock');
    type($('knowledge-query-mode'), 'lexical');
    type($('knowledge-asof'), day);
    type(cutoff, '25:61');
    form.requestSubmit();
    assert(qa.calls === 0 && !form.checkValidity(), '无效截止时刻仍发出查询');
    type(cutoff, '09:30:00');
    await frame('query-time');
    const search = async (value, count) => {
      type(cutoff, value);
      assert(!result.childElementCount, '变更时点仍显示旧证据');
      const previous = qa.calls;
      form.requestSubmit();
      await wait(() => qa.calls > previous && !form.querySelector('[type=submit]').disabled &&
        $('knowledge-results-title').textContent === count + ' 个召回片段', '时点 ' + value + ' 命中 ' + count);
    };
    await search('09:29:59.999999', 0);
    await search('09:30:00', 1);
    assert(result.textContent.includes('晨报') && !result.textContent.includes('修订') && !result.textContent.includes('日刊') &&
      result.textContent.includes('09:30:00+08:00'), '等时窗口包含未知或更晚资料');
    await frame('asof-evidence');
    await search('23:59:59.999999+08:00', 2);
    assert($('knowledge-results-summary').textContent.includes('23:59:59.999999+08:00'), '精确截止不应视为整日');
    await search('01:30:01Z', 2);
    await search('', 3);
    assert($('knowledge-results-summary').textContent.includes(day+'（北京时间当日结束）') &&
      buttons()[0].closest('td').textContent.includes(day+'（北京时间当日结束）'), '整日查询与历史记录显示不一致');
    assert(buttons()[1].closest('td').textContent.includes('01:30:01Z'), '重复查询缺少时点区分');
    buttons()[1].click();
    assert(cutoff.value === '01:30:01Z' && !result.childElementCount, '历史时区没有保留或错误恢复旧结果');
    $('knowledge-answer').click();
    await wait(() => $('knowledge-answer-result').textContent.includes('01:30:01Z'), '汇总时点');
    assert(!$('knowledge-answer-result').textContent.includes('日刊'), '汇总看见了不确定的同日证据');
    qa.checks.push('微秒边界、等时可见、跨时区、日精度、重载条件和规则汇总');
    type($('knowledge-asof'), today());
    await search('', 3);
    const live = (await api('knowledge/recall-history')).items[0];
    assert(live.filters.as_of===today() && !live.filters.cutoff_at &&
      live.effective_cutoff_at.startsWith(today()+'T') && live.effective_cutoff_at.endsWith('+08:00') &&
      Date.parse(live.effective_cutoff_at)<=Date.now(), '默认检索未按实际时刻截断或混入自填时间');
    type($('knowledge-asof'), '2099-01-01');
    type(cutoff, '00:01');
    const beforeFuture = qa.calls;
    form.requestSubmit();
    await wait(() => qa.calls > beforeFuture && !form.querySelector('[type=submit]').disabled &&
      $('knowledge-search-status').textContent.includes('不能晚于'), '明确拒绝未来时刻');
    assert(!result.childElementCount && !$('knowledge-answer-result').childElementCount, '未来截止时刻保留了先前结果');
    type($('knowledge-asof'), day);
    qa.checks.push('北京时间的实时截止和未来时间拒绝');
    blocking = true;
    type(cutoff, '10:00');
    form.requestSubmit();
    await wait(() => release, '拦截已完成的晚窗口响应');
    type(cutoff, '09:00');
    release();
    await wait(() => !form.querySelector('[type=submit]').disabled, '释放较晚响应');
    assert(!result.childElementCount && !$('knowledge-answer-result').childElementCount, '旧请求覆盖新截止时间');
    qa.checks.push('查询中修改时刻丢弃旧响应');
    qa.stage = 'passed';
  })().catch(error => { qa.stage = 'failed'; qa.error = String(error); qa.stack = error.stack; })
    .finally(() => { window.fetch = real; });
})();
