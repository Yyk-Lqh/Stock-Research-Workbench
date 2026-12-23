/* Run with gstack /browse against the disposable console fixture on port 8976. */
(() => {
  if (location.origin !== 'http://127.0.0.1:8976') throw Error('Use the disposable knowledge fixture');
  const wizard = () => document.querySelector('.knowledge-create-main');
  const wait = async (condition, label) => {
    for (let i = 0; i < 120; i++) {
      const result = condition();
      if (result) return result;
      await new Promise(resolve => setTimeout(resolve, 65));
    }
    throw Error(label);
  };
  const fill = (control, value) => {
    control.value = value;
    control.dispatchEvent(new Event('input', {bubbles: true}));
  };
  const button = (scope, label) => [...scope.querySelectorAll('button')].find(node => node.textContent.trim() === label);
  const realConfirm = window.confirm;
  (async () => {
    await wait(() => history.state?.analysisMode && memoryKey, 'Console identity unavailable');
    ConsoleNavigation.navigate('knowledge');
    $('knowledge-open-card').click();
    await wait(() => $('knowledge-documents-add').checkVisibility(), 'Library documents unavailable');
    $('knowledge-documents-add').click();
    await wait(() => $('knowledge-create-file').accept.includes('.pptx'), 'Multi-format import unavailable');
    const file = $('knowledge-create-file'), data = new DataTransfer();
    data.items.add(new File(['<h1>恢复操作手册</h1>\n<p>RollbackSafety 可从离线快照恢复服务。</p>'], '操作手册.html'));
    data.items.add(new File(['name\tmeaning\nRollbackSafety\t离线恢复\n'], '故障字典.tsv'));
    file.files = data.files;
    file.dispatchEvent(new Event('change', {bubbles: true}));
    const tag = await wait(() => [...wizard().querySelectorAll('label')].find(label =>
      label.textContent.includes('主题标签'))?.querySelector('input'), 'Topic input unavailable');
    fill(tag, '培训材料');
    button(wizard(), '开始导入').click();
    await wait(() => wizard().querySelectorAll('.tag').length === 2
      && [...wizard().querySelectorAll('.tag')].every(node => node.textContent === '可检索'), 'HTML and TSV were not both indexed');
    button(wizard(), '查看文档列表').click();
    await wait(() => $('knowledge-documents-add').checkVisibility(), 'Could not leave result view');
    document.querySelector('[data-dify-kb-tab="search"]').click();
    await wait(() => $('knowledge-query').checkVisibility(), 'Recall test unavailable');
    $('knowledge-search-filters').open = true;
    if ($('knowledge-preset').value !== 'general' || $('knowledge-stock').checkVisibility()) throw Error('General retrieval is not the default');
    fill($('knowledge-preset'), 'stock');
    if (!$('knowledge-stock').checkVisibility()) throw Error('Stock research filters unavailable');
    fill($('knowledge-stock'), '600000.SH');
    fill($('knowledge-preset'), 'general');
    fill($('knowledge-format'), 'html');
    fill($('knowledge-topic'), '培训材料');
    fill($('knowledge-query'), 'RollbackSafety');
    $('knowledge-search').requestSubmit();
    const host = $('knowledge-results');
    const result = await wait(() => [...host.querySelectorAll('.kb-hit')].find(node => node.textContent.includes('RollbackSafety')),
      'General source was not recalled');
    if (![...host.querySelectorAll('.kb-hit')].every(node => node.textContent.includes('操作手册.html'))
      || !result.textContent.includes('第 2 行') || !result.textContent.includes('关键词第 1'))
      throw Error('Scope, HTML source position, or keyword ranking is incorrect');
    fill($('knowledge-query'), '海上救援快艇需要多少人员？');
    $('knowledge-search').requestSubmit();
    await wait(() => host.textContent.includes('没有匹配的片段'), 'An unrelated query returned an excerpt');
    fill($('knowledge-query'), 'RollbackSafety');
    $('knowledge-search').requestSubmit();
    await wait(() => host.querySelector('.kb-hit')?.textContent.includes('RollbackSafety'), 'Exact term did not recover');

    const mock = await api('models', 'POST', {name: '通用知识问答 Mock', provider: 'mock'});
    await refresh();
    $('knowledge-rag-options').open = true;
    const model = $('knowledge-rag-model');
    await wait(() => [...model.options].some(option => option.value === mock.id), 'Answer model unavailable');
    model.value = mock.id;
    window.confirm = () => true;
    // A second client can replace a connection while this page still shows the old profile.
    const replaced = await api('models/'+mock.id, 'PUT', {...mock});
    if (replaced.config_revision === mock.config_revision) throw Error('Fixture did not rotate the model revision');
    $('knowledge-rag-answer').click();
    const answer = $('knowledge-answer-result');
    await wait(() => answer.textContent.includes('回答模型配置已变化'), 'Stale model was granted knowledge');
    if (!host.querySelector('.kb-hit')?.textContent.includes('RollbackSafety') || answer.querySelector('button'))
      throw Error('Model mismatch discarded the retrieved evidence or claimed an answer');
    await refresh();
    model.value = mock.id;
    const clockQuery = 'RollbackSafety 每天几点执行离线快照恢复？';
    const originalFetch = window.fetch;
    let sent, receipt;
    try {
      window.fetch = async (path, options) => {
        const response = await originalFetch(path, options);
        if (String(path).endsWith('/api/knowledge/rag') && options?.method === 'POST') {
          sent = JSON.parse(options.body);
          receipt = await response.clone().json();
        }
        return response;
      };
      fill($('knowledge-query'), clockQuery);
      $('knowledge-rag-answer').click();
      await wait(() => receipt?.rag && answer.textContent.includes('未调用回答模型'), 'No visible explanation for missing time evidence');
      if (sent.query !== clockQuery || !sent.send_to_model || sent.model_revision !== replaced.config_revision ||
          receipt.rag.status !== 'insufficient' || receipt.rag.reason !== 'time_evidence_missing' || receipt.rag.sections.length ||
          !receipt.results.some(hit => hit.text.includes('离线快照')) || !host.querySelector('.kb-hit')?.textContent.includes('操作手册.html') ||
          !answer.textContent.includes('钟点') || answer.querySelector('button'))
        throw Error('Missing clock evidence discarded recall, lost consent, or claimed a generated answer');
    } finally {
      window.fetch = originalFetch;
    }
    fill($('knowledge-query'), 'RollbackSafety');
    $('knowledge-rag-answer').click();
    const cite = await wait(() => [...answer.querySelectorAll('button')].find(node => node.textContent.includes('操作手册.html')),
      'Generated answer missing citation');
    cite.click();
    await wait(() => cite.getAttribute('aria-expanded') === 'true' && answer.textContent.includes('离线快照'),
      'Answer citation did not reveal original text');
    const version = answer.textContent.match(/版本 ([0-9a-f]{32})/)?.[1];
    if (!version) throw Error('Answer citation did not identify its original version');
    cite.click();
    await wait(() => cite.getAttribute('aria-expanded') === 'false', 'Answer citation did not collapse');
    if (answer.textContent.includes('离线快照')) throw Error('Closed citation retained a cached source');
    await api('knowledge/documents/'+version+'/retire','POST',{});
    cite.click();
    await wait(() => !cite.disabled && answer.textContent.includes('来源已下架'), 'Reopen did not check withdrawal');
    if (answer.textContent.includes('离线快照') || button(answer, '打开引用版本'))
      throw Error('Reopened citation restored a withdrawn source');
    window.knowledgeGeneralQA = {state: 'passed', checks: [
      'tagged HTML and TSV import', 'general and stock scene selection', 'type and topic scope',
      'unrelated query returns no excerpts', 'model replacement requires confirmation',
      'missing clock evidence keeps recall but skips generation', 'keyword ranking, HTML location and cited mock answer',
      'closing releases excerpts and reopening checks source withdrawal'
    ]};
  })().catch(error => { window.knowledgeGeneralQA = {state: 'failed', error: error.message}; })
    .finally(() => { window.confirm = realConfirm; });
})();
