/* Private documents, evidence and review. Source text is always rendered as text. */
window.createKnowledgeUI = () => {
  let timer = null, epoch = 0, documents = [], catalog = {total: 0, review: 0}, queueTimer = null, waiting = null;
  const PAGE = 50;
  const scopeKey = 'spm_knowledge_scope';
  let scope = memoryKey && sessionStorage.getItem(scopeKey) !== 'local' ? 'private' : 'local';
  let libraryId = 'default', libraryCards = [], libraryRequest = 0;
  const baseIdentity = () => scope === 'local' ? 'local' : (memoryKey ? 'private:' + memoryKey : '');
  const identity = () => baseIdentity() && baseIdentity() + ':' + libraryId;
  const capture = () => ({key:memoryKey, knowledgeScope:scope, knowledgeLibrary:libraryId, workspace:AnalysisMode.workspaceId()});
  const kbApi = (path, method, body, signal, context=capture()) => api(path,method,body,signal,context);
  const documentName = item => item.metadata?.origin?.title || item.logical || item.filename;
  sessionStorage.setItem(scopeKey, scope);
  let detailRequest = 0, searchRequest = 0, detailTimer = null;
  let linkedDocument = false;
  const LIBRARY_DEFAULTS = {name: '通用资料库', description: '', icon: 'library', top_k: 8, retrieval: 'auto'};
  const LIBRARY_ICONS = {library: '▣', reports: '▤', notes: '✎', research: '◎'};
  const FILTER_FIELDS = {as_of: 'knowledge-asof', start_date: 'knowledge-start', stock_code: 'knowledge-stock',
    entity: 'knowledge-entity', document_format: 'knowledge-format', topic: 'knowledge-topic'};
  let profile = null, profileRequest = null, activeModel = '', historyPage = 1, historyRequest = 0;
  const STATE = {pending: '已排队', processing: '处理中', ready: '已发布', review: '待审阅', failed: '处理失败',
    cancelled: '已取消', rejected: '已拒绝', deleting: '等待删除'};
  const docView = window.KnowledgeDocuments, selectedDocs = new Set();
  let libraryLoading = true, indexTimer = null, indexRequest = 0;
  const STEP = {received: '已接收', parsed: '已解析', chunked: '已切分', indexing: '建立索引', indexed: '已发布', published: '已发布',
    extracting: '历史提取', extracted: '历史提取完成', reviewed: '历史审阅完成', attachment: '视觉附件'};
  const TAG_LABEL = {companies: '主体', industries: '行业', topics: '主题', stock_codes: '代码'};
  const safe = fn => async event => { try { await fn(event); } catch (error) { notice(error.message, true); } };
  const section = document.createElement('section');
  section.className = 'view knowledge-shell'; section.dataset.viewPane = 'knowledge'; section.hidden = true;
  section.innerHTML = `
    <label class="field"><span>访问范围</span><select id="knowledge-scope"><option value="local">本机工作区</option><option value="private">当前私有空间</option></select></label>
    <div id="knowledge-access" class="note" hidden><p>暂时无法打开私有空间。请打开记忆页面恢复身份，或切换到本机工作区。</p><button type="button" data-goto="memory" class="btn">打开记忆</button></div>
    <div id="knowledge-body" hidden>
      <section data-kb-pane="search" hidden aria-labelledby="knowledge-recall-title">
        <div class="kb-recall-grid">
          <div class="kb-query-column">
            <header class="kb-pane-head"><h1 id="knowledge-recall-title" tabindex="-1">召回测试</h1><p>输入查询，核对知识库返回的原文和来源。</p></header>
            <form id="knowledge-search" class="kb-query">
              <div class="kb-query-header"><label for="knowledge-query">查询文本</label><button type="button" class="btn tiny" id="knowledge-retrieval-label" title="打开知识库的检索设置">关键词检索</button></div>
              <textarea id="knowledge-query" rows="6" required maxlength="4000" placeholder="例如：手册中有哪些恢复步骤？"></textarea>
              <div class="kb-query-footer"><span id="knowledge-query-count" class="hint">0 / 4000</span><button type="button" id="knowledge-answer" class="btn tiny">汇总证据</button><button type="submit" class="btn primary">运行测试</button></div>
              <button type="button" id="knowledge-jump-results" class="btn tiny kb-result-nav" aria-controls="knowledge-results-title" hidden>查看本轮结果</button>
              <p id="knowledge-search-status" role="status" class="hint kb-search-status" hidden></p>
              <p class="hint kb-method-note">运行测试会检索并记录本次条件。汇总证据使用本机规则。只有下方的「生成带引用的回答」会调用回答模型。</p>
              <details id="knowledge-search-filters" class="kb-filters"><summary>检索条件 <span id="knowledge-limit-label" class="hint">Top K 8</span></summary>
                <div class="kb-filter-grid">
                  <label class="field"><span>检索场景</span><select id="knowledge-preset"><option value="general">通用资料</option><option value="stock">股票研究</option></select></label>
                  <label class="field"><span>文件格式</span><select id="knowledge-format"><option value="">全部格式</option>${['PDF','DOCX','PPTX','HTML','MD','TXT','XLSX','CSV','TSV','JSON']
                    .map(format=>`<option value="${format.toLowerCase()}">${format}</option>`).join('')}</select></label>
                  <label class="field"><span>截止日期</span><input id="knowledge-asof" type="date"></label>
                  <label class="field"><span>截止时刻（可选）</span><input id="knowledge-cutoff" type="text" autocomplete="off" maxlength="21" placeholder="例如 15:00" aria-describedby="kb-cutoff-help"></label>
                  <p id="kb-cutoff-help" class="hint kb-cutoff-note">默认北京时间（UTC+08:00），可指定时区。留空按日期检索。填写后，同日只纳入可核对到时刻且已可用的资料。</p>
                  <label class="field"><span>主题标签</span><input id="knowledge-topic" maxlength="100" placeholder="输入导入时填写的标签"></label>
                  <label class="field"><span>文档日期不早于</span><input id="knowledge-start" type="date"></label>
                  <label class="field" hidden><span>股票代码</span><input id="knowledge-stock" maxlength="100" placeholder="可选，例如 600000.SH" disabled></label>
                  <label class="field"><span id="knowledge-entity-label">名称或术语</span><input id="knowledge-entity" maxlength="200"></label>
                  <label class="field"><span>Top K</span><input id="knowledge-limit" type="number" min="1" max="20" value="8" required></label>
                  <label class="field"><span>本次检索方式</span><select id="knowledge-query-mode" disabled><option value="">使用默认</option><option value="auto">自动选择</option><option value="lexical">关键词</option><option value="vector">向量</option></select></label>
                </div>
              </details>
              <div id="knowledge-recall-options"></div>
              <details id="knowledge-rag-options" class="kb-filters">
                <summary>基于资料回答</summary>
                <div class="kb-filter-grid">
                  <label class="field"><span>回答模型</span><select id="knowledge-rag-model"></select></label>
                  <button type="button" class="btn" id="knowledge-rag-answer">生成带引用的回答</button>
                </div>
                <p class="hint" id="knowledge-rag-hint">模型会收到本轮问题及命中的部分资料。</p>
              </details>
            </form>
          </div>
          <section class="kb-history" aria-labelledby="knowledge-history-title">
            <h2 id="knowledge-history-title">查询记录</h2>
            <p id="knowledge-history-status" class="hint" role="status">正在读取记录…</p>
            <table id="knowledge-history-table" hidden><thead><tr><th scope="col">查询内容</th><th scope="col">命中</th><th scope="col">测试时间</th></tr></thead><tbody id="knowledge-history"></tbody></table>
            <div id="knowledge-history-pages" class="kb-history-pages" hidden>
              <button type="button" class="btn tiny" id="knowledge-history-prev">上一页</button>
              <span id="knowledge-history-page" class="hint"></span>
              <button type="button" class="btn tiny" id="knowledge-history-next">下一页</button>
            </div>
          </section>
          <section class="kb-results" aria-labelledby="knowledge-results-title">
            <header><div class="kb-result-heading"><h2 id="knowledge-results-title" tabindex="-1">召回结果</h2>
              <button type="button" id="knowledge-back-query" class="btn tiny kb-result-nav" aria-controls="knowledge-recall-title" hidden>返回查询条件</button></div>
              <p id="knowledge-results-summary" class="hint" role="status">运行测试后查看命中片段。</p></header>
            <div id="knowledge-answer-result"></div>
            <div id="knowledge-results"></div>
          </section>
        </div>
      </section>
      <section data-kb-pane="pipeline" hidden aria-labelledby="knowledge-jobs-title">
        <header class="kb-pane-head"><h1 id="knowledge-jobs-title">导入与索引任务</h1>
        <p>RAG 入库流程逐份处理资料，在最终校验成功后切换版本。失败或取消时保留已发布版本。</p></header>
        <ol class="kb-job-stages" aria-label="RAG 入库流程">
          <li>上传排队</li><li>解析与清洗</li><li>分段与核对</li><li>向量化与索引</li><li>发布与召回</li>
        </ol>
        <div id="knowledge-worker" class="queue-bar"></div>
      </section>
      <section id="knowledge-task-list" hidden aria-label="文档和索引任务记录">
        <div class="kb-spread"><h2>最近的文档任务</h2>
          <button class="btn tiny" type="button" id="knowledge-refresh-jobs">刷新任务</button></div>
        <div id="knowledge-jobs" class="kb-job-list"></div>
        <div class="kb-spread"><h2>索引构建</h2><button class="btn tiny" id="knowledge-jobs-settings" type="button">管理模型与索引</button></div>
        <div id="knowledge-live-indexes"></div>
      </section>
      <section data-kb-pane="processing" hidden aria-labelledby="knowledge-settings-title">
        <header class="kb-pane-head"><h1 id="knowledge-settings-title">知识库设置</h1><p>管理资料库信息、索引和召回测试默认值。</p></header>
        <div class="kb-settings">
          <form id="knowledge-profile">
            <section class="kb-settings-row" aria-labelledby="knowledge-properties-title">
              <h2 id="knowledge-properties-title">基本信息</h2>
              <div class="kb-settings-fields">
                <div class="kb-name-row">
                  <label class="field"><span>名称</span><input id="knowledge-name" maxlength="80" required></label>
                  <label class="field"><span>图标</span><select id="knowledge-icon"><option value="library">▣ 资料库</option><option value="reports">▤ 报告</option><option value="notes">✎ 笔记</option><option value="research">◎ 研究</option></select></label>
                </div>
                <label class="field"><span>描述</span><textarea id="knowledge-description" rows="3" maxlength="500" placeholder="例如：季度报告和行业研究资料"></textarea></label>
                <div class="kb-setting-meta"><strong>可见权限</strong><span id="knowledge-visibility"></span></div>
              </div>
            </section>
            <section class="kb-settings-row" aria-labelledby="knowledge-segment-title">
              <h2 id="knowledge-segment-title">分段模式</h2>
              <div class="kb-setting-card"><strong id="knowledge-rule-label">读取默认分段规则…</strong>
                <p id="knowledge-rule-note"></p><button type="button" class="btn tiny" id="knowledge-rule-change">在添加资料时设置</button></div>
            </section>
            <section class="kb-settings-row" aria-labelledby="knowledge-index-title">
              <h2 id="knowledge-index-title">索引模式</h2>
                <div class="kb-setting-card"><strong id="knowledge-active-mode">正在读取索引</strong><p id="knowledge-active-model" class="hint"></p><button type="button" id="knowledge-configure-index" class="btn tiny">配置向量索引</button></div>
            </section>
            <section class="kb-settings-row" aria-labelledby="knowledge-retrieval-title">
              <h2 id="knowledge-retrieval-title">检索设置</h2>
              <div class="kb-setting-card kb-settings-fields">
                <label class="field"><span>召回测试默认检索方式</span><select id="knowledge-retrieval"><option value="auto">自动选择</option><option value="lexical">关键词</option><option value="vector">向量</option></select></label>
                <p class="hint">自动选择会在向量索引可用时使用混合检索。</p>
                <label for="knowledge-top-k">默认返回上限（Top K）</label>
                <div class="kb-top-k">
                  <input id="knowledge-top-k" type="number" min="1" max="20" required value="8">
                  <input id="knowledge-top-range" type="range" min="1" max="20" value="8" aria-label="默认返回上限滑块">
                </div>
              </div>
            </section>
            <div class="kb-settings-row kb-settings-save"><span id="knowledge-profile-status" class="hint" role="status"></span><button type="submit" class="btn primary" disabled>保存设置</button></div>
          </form>
          <details id="knowledge-advanced" class="kb-advanced">
            <summary>模型配置与索引版本</summary>
            <div id="knowledge-configs"></div>
            <div class="section-head"><h2>索引版本</h2><div class="actions"><button id="knowledge-verify" type="button" class="btn tiny">校验索引</button><button id="knowledge-rebuild" type="button" class="btn tiny">重建索引</button></div></div>
            <p class="hint" role="status" id="knowledge-verify-result"></p>
            <div id="knowledge-indexes"></div>
          </details>
        </div>
      </section>
    </div>`;
  const knowledgeContent = document.createElement('div');
  knowledgeContent.className = 'knowledge-dify-main knowledge-tools-main';
  while (section.firstChild) knowledgeContent.append(section.firstChild);
  let surface = 'catalog', documentsSearchTimer = null;
  const knowledgeLanding = document.createElement('div');
  knowledgeLanding.className = 'knowledge-dify-main knowledge-landing-main';
  knowledgeLanding.innerHTML = `
    <header class="kb-spread kb-catalog-head">
      <div><h1>知识库</h1><p>集中管理研究资料，按资料可用时间检索原文和历史版本。</p></div>
      <div class="knowledge-header-actions"><a class="btn tiny" href="#overview/knowledge">使用指引</a>
        <button type="button" class="btn primary" id="knowledge-create-landing">＋ 创建知识库</button></div>
    </header>
    <div class="knowledge-catalog-toolbar">
      <input id="knowledge-library-query" type="search" aria-label="搜索知识库名称、描述或模型" placeholder="搜索名称、描述或模型" maxlength="160">
      <select aria-label="筛选知识库" id="knowledge-library-filter"><option value="">全部可用库</option><option value="ready">有启用文档</option>
        <option value="attention">待处理</option><option value="empty">空库</option><option value="archived">已归档</option></select>
      <button type="button" id="knowledge-refresh-libraries" class="btn tiny">刷新</button>
      <span class="hint" id="knowledge-catalog-summary" role="status"></span>
    </div>
    <div class="kb-first" id="knowledge-first-steps" hidden>
      <div><h2>从第一份研究资料开始</h2>
        <p>选择文件或已授权的来源，核对披露时间与分段预览。发布后用原文中的问题做一次召回测试。</p>
        <p class="hint">资料保存在当前访问范围。使用外部模型前，请在设置中确认服务地址与授权。</p></div>
      <button type="button" class="btn" id="knowledge-first-import">添加到默认库</button>
    </div>
    <p class="empty" role="status" id="knowledge-library-empty" hidden>没有符合条件的知识库。请调整关键词或筛选条件。</p>
    <div class="knowledge-catalog-grid">
      <article class="kb-library">
      <button type="button" class="knowledge-base-card" id="knowledge-open-card">
        <span class="knowledge-base-icon" aria-hidden="true">▣</span>
        <span class="knowledge-base-copy">
          <strong>通用资料库</strong>
          <small class="hint" id="knowledge-card-description" hidden></small>
          <small class="hint" id="knowledge-card-count">正在读取</small>
        </span>
      </button>
      </article><div id="knowledge-library-cards"></div>
    </div>`;
  const knowledgeCreate = document.createElement('div');
  knowledgeCreate.className = 'knowledge-dify-main knowledge-create-main'; knowledgeCreate.hidden = true;
  const knowledgeDocuments = document.createElement('div');
  knowledgeDocuments.className = 'knowledge-dify-main knowledge-documents-main'; knowledgeDocuments.hidden = true;
  knowledgeDocuments.innerHTML = `
    <div class="knowledge-documents-head">
      <div><h1>文档</h1><p id="knowledge-documents-summary" class="hint"></p></div>
      <button type="button" class="btn primary" id="knowledge-documents-add">＋ 添加资料</button>
    </div>
    <div class="knowledge-documents-toolbar">
      <select id="knowledge-documents-filter" aria-label="按状态筛选"><option value="">全部状态</option></select>
      <input type="search" id="knowledge-documents-search" aria-label="搜索知识库文档" maxlength="200" placeholder="搜索文档、来源或标签">
      <button type="button" class="btn tiny" id="knowledge-documents-sort">上传时间 ↓</button>
      <button type="button" class="btn tiny" id="knowledge-documents-refresh">刷新</button>
    </div>
    <div id="knowledge-batch" class="actions kb-batch" hidden></div>
    <div id="knowledge-documents-list" class="knowledge-documents-list"></div>
    <p id="knowledge-documents-status" class="hint" role="status"></p>
    <details id="knowledge-company-preview" class="kb-advanced">
      <summary>旧资料公司标签预检</summary>
      <div data-company-preview-host></div>
    </details>
    <details><summary>入库进度</summary><div id="knowledge-queue" class="queue-bar"></div></details>
    <section id="knowledge-detail" class="knowledge-detail" hidden></section>`;
  for (const [value, label] of Object.entries({enabled:'已启用',disabled:'已停用',history:'历史版本',retired:'已下架',...STATE})) {
    knowledgeDocuments.querySelector('select').append(new Option(label, value));
  }
  knowledgeLanding.querySelector('.knowledge-catalog-toolbar').prepend(knowledgeContent.querySelector('#knowledge-scope').closest('label'));
  knowledgeLanding.querySelector('.knowledge-catalog-grid').before(knowledgeContent.querySelector('#knowledge-access'));
  const knowledgeSidebar = document.createElement('aside');
  knowledgeSidebar.className = 'knowledge-dify-sidebar';
  knowledgeSidebar.innerHTML = `
    <button type="button" class="btn tiny" data-knowledge-back>← 返回知识库</button>
    <div class="knowledge-sidebar-card">
      <div class="knowledge-sidebar-icon" aria-hidden="true">▣</div><strong>通用资料库</strong>
    </div>
    <nav class="knowledge-sidebar-actions" aria-label="知识库导航">
      <button type="button" class="active" data-dify-kb-tab="documents">▤ 文档</button>
      <button type="button" data-dify-kb-tab="pipeline">⌘ 导入与索引</button>
      <button type="button" data-dify-kb-tab="search">◎ 召回测试</button>
      <button type="button" data-dify-kb-tab="processing">☷ 设置</button>
    </nav>
    <a id="knowledge-guide" href="#overview/knowledge">查看使用指引 ↗</a>
    <div class="knowledge-sidebar-foot"><span id="knowledge-sidebar-count"></span><small>文档版本</small></div>`;
  const knowledgeLayout = document.createElement('div');
  knowledgeLayout.className = 'knowledge-dify-layout';
  knowledgeLayout.append(knowledgeSidebar, knowledgeLanding, knowledgeCreate, knowledgeDocuments, knowledgeContent);
  section.append(knowledgeLayout);
  document.querySelector('main').append(section);
  const currentCard = () => libraryCards.find(row=>row.id===libraryId);
  function renderLanding() {
    const library = profile || currentCard() || LIBRARY_DEFAULTS;
    section.querySelector('.knowledge-sidebar-card strong').textContent = library.name;
    section.querySelector('.knowledge-sidebar-icon').textContent = LIBRARY_ICONS[library.icon];
    $('knowledge-sidebar-count').textContent = currentCard()?.total ?? catalog.total;
    const selected = currentCard();
    $('knowledge-documents-summary').textContent = [library.name,
      selected && `${selected.active_count} 份已启用 · ${selected.chunks} 个分段`,
      selected && docView.INDEX[selected.index_state]].filter(Boolean).join('  /  ');
    docView.catalog(libraryCards.map(row=>row.id===libraryId?{...row,...profile}:row),
      {open:chooseLibrary, manage:manageLibrary, available:!!baseIdentity(), loading:libraryLoading});
  }
  async function manageLibrary(row, operation) {
    const key = baseIdentity();
    if (['import','processing','pipeline','search'].includes(operation)) {
      await chooseLibrary(row.id);
      if(key !== baseIdentity() || row.id !== libraryId || surface!=='documents') return;
      if (operation==='import') goCreate(true); else await openTab(operation);
      return;
    }
    const message = {archive:'归档后检索、任务及报告中的资料访问暂停，恢复后可重新访问。原件与版本将保留。',
      restore:'恢复后本范围内的任务和检索可以重新使用其中的资料。',delete:'仅可删除没有任何版本的空库，库设置和索引记录会永久删除。'};
    if(!confirm(`「${row.name}」${message[operation]}继续？`)) return;
    const path='knowledge/libraries/'+row.id;
    if(operation==='delete') await kbApi(path,'DELETE');
    else await kbApi(path+'/'+operation,'POST',{});
    if(key!==baseIdentity()) return;
    if(libraryId===row.id && operation!=='restore')identityReset();
    $('knowledge-library-filter').value=operation==='archive'?'archived':'';
    await loadLibraries();
    if(taskScopeField.value===scope) await loadTaskLibraries();
    notice({archive:'已归档，可在「已归档」中恢复。',restore:'已恢复访问。',delete:'空库已删除。'}[operation]);
  }
  $('knowledge-library-query').oninput = renderLanding;
  $('knowledge-library-filter').onchange = renderLanding;
  $('knowledge-refresh-libraries').onclick = safe(()=>loadLibraries());
  $('knowledge-first-import').onclick = safe(()=>manageLibrary({id:'default'},'import'));

  function showSurface(name) {
    if (surface === 'documents' && name !== 'documents') closeDetail();
    if (surface === 'create' && name !== 'create') window.KnowledgeImport?.leave();
    surface = name;
    section.classList.toggle('knowledge-catalog-mode', name === 'catalog');
    section.classList.toggle('knowledge-create-mode', name === 'create');
    knowledgeLanding.hidden = name !== 'catalog';
    knowledgeCreate.hidden = name !== 'create';
    knowledgeDocuments.hidden = name !== 'documents';
    knowledgeContent.hidden = name !== 'tools';
    if (name === 'documents') renderDifyDocuments();
  }
  async function openDocuments(id = '', focusOrdinal) {
    if (surface !== 'documents') {
      $('knowledge-documents-search').value = '';
      $('knowledge-documents-filter').value = '';
      selectTab('documents');
    }
    if (id) await detail(id, undefined, false, focusOrdinal);
  }
  const goCatalog = (leaveLink = true) => {
    if (leaveLink) leaveDocumentLink();
    showSurface('catalog');
    const key=baseIdentity();
    loadLibraries().catch(error=>{if(key===baseIdentity())notice(error.message,true);});
  };
  const goCreate = (existing=false, resume=false) => {
    if (!baseIdentity()) return notice('请先选择可访问的资料库。', true);
    leaveDocumentLink();
    showSurface('create');
    window.KnowledgeImport.open(knowledgeCreate, {
      context:capture(), existing, resume,
      name:profile?.name || libraryCards.find(item=>item.id===libraryId)?.name || LIBRARY_DEFAULTS.name,
      back:goCatalog, upload:uploadDocumentFile,
      viewDocument:(id, did) => chooseLibrary(id, did),
      recall:async id => {await chooseLibrary(id);await openTab('search');},
      refresh:async id => { await loadLibraries();if (id===libraryId)await load(); },
    });
  };
  $('knowledge-create-landing').onclick = () => goCreate();
  $('knowledge-open-card').onclick = safe(() => chooseLibrary('default'));
  async function chooseLibrary(id, did='', viewing=()=>true, focusOrdinal) {
    if (id !== libraryId) {
      libraryId=id;
      identityReset(false);
    }
    const key=identity();
    await openDocuments();
    await load();
    if(did&&key===identity()&&surface==='documents'&&viewing())await detail(did, viewing, false, focusOrdinal);
  }
  const inaccessibleDocument = '当前身份无法查看此文档，版本可能已删除。';
  async function openLinkedDocument(target, viewing) {
    linkedDocument = true;
    closeDetail();
    const position = AnalysisMode.capture();
    const current = () => AnalysisMode.current(position) && viewing();
    try {
      await kbApi('knowledge/documents/' + target.id, 'GET', undefined, undefined,
        {...position, knowledgeScope:target.scope, knowledgeLibrary:target.library});
      if (!current()) return;
      if ($('notice').textContent === inaccessibleDocument) $('notice').hidden = true;
      setScope(target.scope);
      await chooseLibrary(target.library, target.id, current);
    } catch (error) {
      if (current()) notice([403, 404].includes(error.status) ?
        inaccessibleDocument : '文档版本读取失败 · ' + error.message, true);
    }
  }
  function closeLinkedDocument() {
    if (!linkedDocument) return;
    linkedDocument = false;
    closeDetail();
  }
  function leaveDocumentLink() {
    if (!linkedDocument) return;
    closeLinkedDocument();
    window.ConsoleNavigation.documentChanged('', true);
  }
  async function loadLibraries() {
    const key=baseIdentity();
    if (!key) return;
    const request=++libraryRequest;
    libraryLoading=true;
    try {
      const data=await kbApi('knowledge/libraries?include_archived=1');
      if(key===baseIdentity()&&request===libraryRequest){libraryCards=data.items;recallOptions.setCards(libraryCards);}
    } finally {
      if(key===baseIdentity()&&request===libraryRequest){libraryLoading=false; renderLanding();}
    }
  }
  section.querySelectorAll('[data-knowledge-back]').forEach(button => { button.onclick = goCatalog; });
  $('knowledge-documents-add').onclick = () => goCreate(true);
  function updateDocumentFilters() {
    selectedDocs.clear();
    $('knowledge-batch').hidden=true;
    clearTimeout(documentsSearchTimer); clearTimeout(timer); ++epoch;
    leaveDocumentLink();
    closeDetail();
    $('knowledge-documents-list').replaceChildren();
    $('knowledge-documents-status').textContent = '正在查询文档…';
    documentsSearchTimer = setTimeout(() => load(), 180);
  }
  $('knowledge-documents-search').oninput = updateDocumentFilters;
  $('knowledge-documents-filter').onchange = updateDocumentFilters;
  $('knowledge-documents-refresh').onclick = safe(() => load());
  let newestFirst = true;
  $('knowledge-documents-sort').onclick = () => {
    newestFirst = !newestFirst;
    $('knowledge-documents-sort').textContent = `上传时间 ${newestFirst ? '↓' : '↑'}`;
    updateDocumentFilters();
  };
  showSurface('catalog');
  const selectionEditor = document.createElement('details'); selectionEditor.className = 'input-editor'; selectionEditor.id='task-knowledge';
  selectionEditor.innerHTML = `<summary>知识资料 · 为本轮检索证据</summary><div class="card stack">
    <label class="field"><span>检索问题</span><input id="task-knowledge-query" maxlength="4000" placeholder="留空时不使用知识库"></label>
    <details id="task-knowledge-advanced"><summary>多库联查与检索条件</summary><div id="task-knowledge-controls"></div></details>
    <div class="kb-task-info"><button type="button" class="btn tiny" id="task-knowledge-preview">预览本轮证据</button>
    <span class="hint" id="task-knowledge-count"></span></div>
    <div id="task-knowledge-hits" role="status" hidden></div>
    <label class="check"><input type="checkbox" id="task-knowledge-consent" aria-describedby="task-knowledge-recipients"> 允许将本轮检索资料发送给已配置的分析模型</label>
    <p class="hint" id="task-knowledge-recipients" aria-live="polite"></p>
    <p class="hint">预览只检索，不调用回答模型。授权后主分析与汇总模型可能收到命中片段，模型服务可能在外部。下轮需要重新授权。</p>
    <details id="task-knowledge-roles" hidden><summary>为协作角色分配资料</summary>
      <p class="hint">仅限本机配置的角色。每项可选本轮资料库的子集。请在角色协作中核对模型与调用额度，并选择自动或复杂任务、极高或 Ultra 推理强度。</p>
      <div id="task-knowledge-grants"></div></details>
    <div class="actions"><button type="button" class="btn tiny" data-goto="knowledge">管理资料与版本</button>
    <a class="btn tiny" href="#overview/knowledge-analysis">分析使用指引</a></div></div>`;
  $('facts-editor').after(selectionEditor);
  const taskScopeField = document.createElement('select');
  taskScopeField.id = 'task-knowledge-scope';
  taskScopeField.setAttribute('aria-label', '本轮资料库');
  taskScopeField.append(new Option('本机工作区', 'local'), new Option('当前私有空间', 'private'));
  taskScopeField.value = scope;
  const taskScopeLabel = document.createElement('label'); taskScopeLabel.className = 'field';
  text(taskScopeLabel, 'span', '访问范围'); taskScopeLabel.append(taskScopeField);
  $('task-knowledge-query').closest('label').before(taskScopeLabel);
  const taskLibraryLabel = document.createElement('label'); taskLibraryLabel.className = 'field';
  text(taskLibraryLabel, 'span', '本轮知识库');
  const taskLibraryField = document.createElement('select');
  taskLibraryField.id = 'task-knowledge-library';
  taskLibraryField.append(new Option(LIBRARY_DEFAULTS.name, 'default'));
  taskLibraryLabel.append(taskLibraryField); taskScopeLabel.after(taskLibraryLabel);
  const taskLibraryStatus = text(taskLibraryLabel, 'small', '', 'hint');
  taskLibraryStatus.role = 'status';
  taskLibraryStatus.id = 'task-knowledge-library-status';
  taskLibraryField.setAttribute('aria-describedby', taskLibraryStatus.id);
  let taskLibraryRequest = 0, taskCards = [], previewRequest=0;
  const taskControls=KnowledgeControls.mount($('task-knowledge-controls'),'task-knowledge',()=>taskLibraryField.value,{task:true});
  const consent=$('task-knowledge-consent');
  const taskQuery=$('task-knowledge-query');
  const taskHits=$('task-knowledge-hits');
  function clearPreview(){
    ++previewRequest;
    taskHits.hidden=true;taskHits.replaceChildren();
  }
  let approvedModels='';
  function modelTarget(role){
    const chosen=AnalysisMode.read('model'), assigned=settings?.agents?.[role];
    if(assigned?.endpoint_id && !(role==='main'&&chosen))return null;
    const id=role==='main'?AnalysisMode.model():assigned?.model_id||chosen||settings?.default_model_id;
    return id?{id,config_revision:profiles.find(p=>p.id===id)?.config_revision??null}:null;
  }
  function modelScope(){
    const roles=['main','prediction','risk','advice'];
    return JSON.stringify({mode:AnalysisMode.active(),targets:Object.fromEntries(roles.map(role=>[role,modelTarget(role)]))});
  }
  function recipientName(role){
    const model=profiles.find(p=>p.id===modelTarget(role)?.id);
    return model?[model.name,model.provider].filter(Boolean).join(' · '):'未选本机配置的模型';
  }
  function describeRecipients(){
    $('task-knowledge-recipients').textContent=AnalysisMode.active()==='standard'?
      '主分析与汇总 · '+recipientName('main'):'按本轮流程和节点选择的模型处理。';
  }
  selectionEditor.addEventListener('toggle',()=>{if(selectionEditor.open)describeRecipients();});
  function revokeRound(){
    approvedModels='';
    consent.checked=false;
    $('task-knowledge-roles').hidden=true;
    $('task-knowledge-roles').open=false;
    $('task-knowledge-grants').replaceChildren();
    clearPreview();
  }
  function describeTaskScope(){
    describeRecipients();
    const ids=taskControls.selection();
    const selected=taskCards.filter(row=>ids.includes(row.id));
    const remote=selected.some(card=>card.embedding_external) && taskControls.read().retrieval!=='lexical';
    $('task-knowledge-count').textContent=`${ids.length} 个库 · ${remote?'向量检索会将查询发给已授权的外部服务':'按预测时点核对资料'}`;
  }
  function renderRoleGrants(){
    const box=$('task-knowledge-roles'), choices=$('task-knowledge-grants');
    const allowed=consent.checked && AnalysisMode.active()==='standard' && !!taskQuery.value.trim();
    box.hidden=!allowed;choices.replaceChildren();
    if(!allowed)return;
    for(const [role,name] of Object.entries({prediction:'预测分析',risk:'风险分析',advice:'建议分析'})){
      const group=text(choices,'fieldset','','kb-role-scope');
      text(group,'legend',name+' · '+recipientName(role));
      const selected=taskCards.filter(row=>taskControls.selection().includes(row.id));
      const blocked=settings?.agents?.[role]?.endpoint_id || (!AnalysisMode.read('model') && settings?.agents?.main?.endpoint_id);
      if(blocked){text(group,'p','已连接外部 Agent，不提供知识原文。','hint');continue;}
      if(!selected.length)text(group,'p','请先核对当前访问范围。','hint');
      for(const row of selected){
        const line=text(group,'label','','check'), input=text(line,'input','');
        input.type='checkbox';input.value=row.id;input.dataset.role=role;text(line,'span',row.name);
      }
    }
  }
  consent.addEventListener('change',()=>{
    describeRecipients();
    approvedModels=consent.checked ? modelScope() : '';
    renderRoleGrants();
  });
  $('task-form').addEventListener('input',event=>{
    if(event.target.matches('#task-data,#p-generated,#p-asof,[id^="forecast-"]'))revokeRound();
  });
  taskQuery.addEventListener('input',revokeRound);
  $('task-knowledge-controls').addEventListener('input',()=>{revokeRound();describeTaskScope();});
  $('task-knowledge-controls').addEventListener('change',()=>{revokeRound();describeTaskScope();});
  selectionEditor.addEventListener('invalid',event=>{
    for(let el=event.target.parentElement;el&&el!==selectionEditor.parentElement;el=el.parentElement)
      if(el.tagName==='DETAILS')el.open=true;
  },true);
  $('task-knowledge-preview').onclick=safe(async()=>{
    const query=taskQuery.value.trim();
    if(!query){taskQuery.focus();throw Error('请先填写本轮检索问题。');}
    validateTaskSelection();
    const prediction=window.AnalysisInput.currentPrediction();
    if(!prediction)throw Error('请填写预测数据或载入示例，再按预测时间预览资料。');
    const data=JSON.parse($('task-data').value);
    const key=++previewRequest, request=selection(true);
    delete request.knowledge_to_model;
    request.prediction=prediction;
    if(data.evaluation_definition)request.evaluation_definition=data.evaluation_definition;
    const context={...AnalysisMode.capture(),knowledgeLibrary:taskLibraryField.value,knowledgeScope:taskScopeField.value};
    const current=()=>previewRequest===key && AnalysisMode.current(context);
    taskHits.hidden=false;taskHits.textContent='正在按本轮条件读取来源…';
    try{
      const result=await kbApi('knowledge/analysis-preview','POST',request,undefined,context);
      if(!current())return;
      taskHits.replaceChildren();
      text(taskHits,'strong',outcomeText(result));
      text(taskHits,'p','截至 '+KnowledgeTime.boundary(result)+' · '+modeName(result.retrieval_mode)+' · 执行时重新检索','hint');
      if(!result.results.length)text(taskHits,'p',result.diagnostics?.reason||result.warnings?.[0]||'未找到可用的来源。','hint');
      for(const item of result.results){
        const row=text(taskHits,'details','','kb-preview-row');
        text(row,'summary',[item.library_name||taskLibraryField.selectedOptions[0]?.textContent,item.filename,item.document_id.slice(0,8)].join(' / '));
        text(row,'p',item.text,'source-text');
        text(row,'p',sourceLocation(item.location)+' · '+KnowledgeTime.describe(item.metadata),'hint');
        renderCitation(row,item,context);
      }
      for(const warning of result.warnings||[])text(taskHits,'p',warning,'hint');
    }catch(error){if(current())taskHits.textContent='预览失败 · '+error.message;}
  });
  async function loadTaskLibraries() {
    const request = ++taskLibraryRequest;
    const context = {...AnalysisMode.capture(), knowledgeScope:taskScopeField.value};
    const current = () => request === taskLibraryRequest && AnalysisMode.current(context) && context.knowledgeScope === taskScopeField.value;
    taskLibraryStatus.textContent = '正在读取可访问的知识库…';
    try {
      const data = await kbApi('knowledge/libraries', 'GET', undefined, undefined, context);
      if (!current()) return;
      const selected = taskLibraryField.value;
      taskLibraryField.replaceChildren(...data.items.map(item => new Option(item.name, item.id)));
      const available = data.items.some(item => item.id === selected);
      if (!available) {
        const missing = new Option('已选知识库不可访问', selected);
        missing.disabled = true;
        taskLibraryField.append(missing);
      }
      taskLibraryField.value = selected;
      taskCards=data.items;
      taskControls.setCards(taskCards);
      describeTaskScope();
      if(consent.checked&&!$('task-knowledge-grants').childElementCount)renderRoleGrants();
      taskLibraryStatus.textContent = available ? '' : '请检查资料范围，或选择一个有权访问的知识库。';
    } catch (error) {
      if (current()) taskLibraryStatus.textContent = '无法读取知识库列表。' + error.message;
    }
  }
  taskLibraryField.onchange = () => {
    taskLibraryStatus.textContent = '';
    revokeRound();taskControls.restore({});taskControls.setCards(taskCards);describeTaskScope();
  };
  taskScopeField.onchange = safe(async () => {
    revokeRound();taskCards=[];taskControls.setCards([]);taskControls.restore({});
    taskLibraryField.replaceChildren(new Option(LIBRARY_DEFAULTS.name, 'default'));
    await loadTaskLibraries();
  });
  selectionEditor.addEventListener('toggle', safe(async () => {
    if (selectionEditor.open) await loadTaskLibraries();
  }));
  function setScope(value) {
    $('knowledge-scope').value = value;
    if (scope !== value) {
      scope = value;
      sessionStorage.setItem(scopeKey, scope);
      identityReset();
    }
  }
  $('knowledge-scope').value = scope;
  $('knowledge-scope').onchange = safe(async event => {
    leaveDocumentLink();
    setScope(event.currentTarget.value);
    await load();
  });
  function selectTab(name) {
    $('knowledge-task-list').hidden=name!=='pipeline';
    $('knowledge-guide').href = '#overview/'+({search:'knowledge-search',documents:'knowledge-documents',pipeline:'knowledge-index',processing:'knowledge-index'}[name] || 'knowledge');
    if (name !== 'documents') leaveDocumentLink();
    section.querySelectorAll('[data-kb-pane]').forEach(el => {
      el.hidden = el.dataset.kbPane !== name;
    });
    for (const button of section.querySelectorAll('[data-dify-kb-tab]')) {
      const active = button.dataset.difyKbTab === name;
      button.classList.toggle('active', active);
      if (active) button.setAttribute('aria-current', 'page');
      else button.removeAttribute('aria-current');
    }
    showSurface(name === 'documents' ? 'documents' : 'tools');
  }
  async function openTab(name) {
    if (name === 'documents') { await openDocuments(); return load(); }
    selectTab(name);
    if (!identity()) return;
    if (name === 'processing') await Promise.all([loadProfile(), configs(), loadRules()]);
    if (name === 'pipeline') await Promise.all([queueStatus(false),loadIndexes()]);
    if (name === 'search') await Promise.all([loadProfile(), loadHistory(historyPage), loadActiveIndex(), loadLibraries()]);
  }
  section.querySelectorAll('[data-dify-kb-tab]').forEach(el => {
    el.onclick = safe(() => openTab(el.dataset.difyKbTab));
  });
  function closeDetail() {
    clearTimeout(detailTimer);
    ++detailRequest;
    $('knowledge-detail').hidden = true;
    $('knowledge-detail').replaceChildren();
    knowledgeDocuments.classList.remove('kb-show-detail');
    window.DesktopLibrary?.resetKnowledge();
  }
  function reset() {
    $('task-knowledge-query').value = '';
    $('task-knowledge-consent').checked = false;
    taskScopeField.value = 'local';
    ++taskLibraryRequest;
    taskLibraryField.replaceChildren(new Option(LIBRARY_DEFAULTS.name, 'default'));
    taskCards=[];taskControls.restore({});taskControls.setCards([]);revokeRound();describeTaskScope();
    $('task-knowledge-advanced').open=false;
    taskLibraryStatus.textContent = '';
  }
  function identityReset(resetLibrary=true) {
    selectedDocs.clear();
    clearTimeout(indexTimer);
    ++libraryRequest;
    if (resetLibrary) {
      libraryId = 'default'; libraryCards = [];
      libraryLoading=true;
      $('knowledge-library-query').value=$('knowledge-library-filter').value='';
      $('knowledge-documents-search').value = '';
      $('knowledge-documents-filter').value = '';
      if (surface === 'create') goCatalog(false);
    }
    ++detailRequest; ++searchRequest; ++historyRequest; window.DesktopLibrary?.resetKnowledge();
    $('knowledge-company-preview').open = false;
    resetCompanyPreview?.();
    ++epoch; clearTimeout(timer); clearTimeout(queueTimer); clearTimeout(documentsSearchTimer); waiting = null;
    documents = []; catalog = {total: 0, review: 0};
    profile = profileRequest = null; activeModel = ''; historyPage = 1;
    for (const id of ['knowledge-configs','knowledge-indexes','knowledge-detail','knowledge-queue','knowledge-jobs',
      'knowledge-verify-result','knowledge-live-indexes','knowledge-worker','knowledge-rule-label','knowledge-rule-note']) $(id).replaceChildren();
    clearRecall();
    $('knowledge-profile').reset();
    $('knowledge-profile').querySelector('[type="submit"]').disabled = true;
    $('knowledge-profile-status').textContent = '';
    applyProfile();
    closeDetail(); renderLanding(); renderDifyDocuments();
  }
  function selection(draft=false) {
    const library=taskLibraryField.value, query=taskQuery.value.trim();
    const result={knowledge_query:query,knowledge_to_model:!draft&&!!query&&consent.checked};
    if(library!=='default')result.knowledge_library=library;
    if(!query&&!draft)return result;
    const libraries=taskControls.selection(), opts=taskControls.read();
    if(opts.preset==='stock')delete opts.preset;
    if(libraries.length>1)result.knowledge_libraries=libraries;
    if(Object.keys(opts).length)result.knowledge_options=opts;
    if(result.knowledge_to_model && AnalysisMode.active()==='standard'){
      const grants={};
      for(const el of $('task-knowledge-grants').querySelectorAll('input:checked')){
        (grants[el.dataset.role] ||= []).push(el.value);
      }
      if(Object.keys(grants).length)result.role_knowledge=grants;
      const {targets}=JSON.parse(approvedModels||modelScope());
      result.knowledge_model_targets=Object.fromEntries(['main',...Object.keys(grants)].map(role=>[role,targets[role]]));
    }
    return result;
  }
  function restore(value) {
    $('task-knowledge-query').value = value.knowledge_query || '';
    revokeRound();
    taskScopeField.value = value.scope === 'private' ? 'private' : 'local';
    ++taskLibraryRequest;
    taskLibraryStatus.textContent = '';
    taskLibraryField.replaceChildren(new Option(LIBRARY_DEFAULTS.name,'default'));
    if (/^[a-f0-9]{32}$/.test(value.knowledge_library || '')) {
      taskLibraryField.append(new Option('已保存的知识库', value.knowledge_library));
      taskLibraryField.value = value.knowledge_library;
    }
    taskCards=[];taskControls.setCards([]);
    taskControls.restore({...value.knowledge_options,libraries:value.knowledge_libraries});
    $('task-knowledge-advanced').open=Boolean(value.knowledge_options||value.knowledge_libraries);
    describeTaskScope();
    if (selectionEditor.open||value.knowledge_libraries||value.knowledge_library) loadTaskLibraries();
  }
  function selectionIssue() {
    if(consent.checked && approvedModels && modelScope()!==approvedModels) {
      revokeRound();
      describeRecipients();
      return '模型或角色配置已变化，请重新核对本轮资料授权。';
    }
    if ($('task-knowledge-query').value.trim() && taskLibraryField.selectedOptions[0]?.disabled)
      return '本轮所选知识库不可访问，请核对资料范围或重新选择知识库。';
    if(!taskQuery.value.trim())return;
    const options=taskControls.read(), primary=taskCards.find(row=>row.id===taskLibraryField.value);
    return taskControls.issue(options.limit||primary?.top_k||1,options.retrieval||primary?.retrieval);
  }
  function validateTaskSelection() {
    const issue = selectionIssue();
    if (issue) {
      window.AnalysisInput?.open('input');
      selectionEditor.open = true;
      taskLibraryField.focus();
      throw Error(issue);
    }
  }
  function renderDifyDocuments() {
    const host = $('knowledge-documents-list'); host.replaceChildren();
    const filtering = $('knowledge-documents-search').value.trim() || $('knowledge-documents-filter').value;
    docView.table(host,documents,{name:documentName,detail,labels:STATE,steps:STEP,selected:selectedDocs,apply:applyDocuments});
    if(!documents.length) {
      const note=text(host,'div','','empty');
      text(note,'p',filtering ? '没有符合筛选条件的文档。' : '尚未上传文档。请添加研究资料，核对资料时间后再发布。');
      if(filtering)note.append(action('清除筛选',()=>{
        $('knowledge-documents-filter').value=$('knowledge-documents-search').value='';
        updateDocumentFilters();
      }));
      else note.append(action('添加第一份资料',()=>goCreate(true)));
    }
    $('knowledge-documents-status').textContent = catalog.total ? `已显示 ${documents.length} / ${catalog.total} 个版本` : '';
    if (documents.length < catalog.total) host.append(action('加载更多文档', () => load(true)));
  }
  let resetCompanyPreview;
  $('knowledge-company-preview').addEventListener('toggle', safe(async event => {
    if (!event.currentTarget.open || resetCompanyPreview) return;
    const host = event.currentTarget.querySelector('[data-company-preview-host]');
    const { mount } = await import('/knowledge-company-preview.mjs');
    resetCompanyPreview ||= mount(host, {identity, capture, kbApi, openDocuments, text, action, ...window.KnowledgeImport});
  }));
  async function applyDocuments(ids, mode) {
    const key = identity(), context = capture();
    const warning = {disable:'所有时点的检索和新任务将暂停使用这些文档，原件和历史引用保留。',
      enable:'将按当前模型补齐缺失的历史向量，确认所需的向量服务已获授权。',
      cancel:'将停止后续处理。已经发出的模型请求无法撤回。',retry:'将从上次完成的步骤继续处理。'};
    if (!ids.length || !confirm(`${docView.TYPES[mode]}所选的 ${ids.length} 个版本？${warning[mode]}`))return;
    const result = await kbApi('knowledge/documents/batch','POST',{ids,action:mode},undefined,context);
    if(key!==identity())return;
    selectedDocs.clear(); notice(`已${docView.TYPES[mode]} · ${result.count} 个版本`);
    await Promise.all([load(), loadLibraries()]);
    if(key===identity() && !$('knowledge-detail').hidden && ids.includes($('knowledge-detail').dataset.version))
      await detail($('knowledge-detail').dataset.version);
  }

  function shortAge(seconds) {
    if (seconds === null || seconds === undefined) return '未知';
    if (seconds < 60) return `${Math.max(1, Math.round(seconds))} 秒前`;
    if (seconds < 5400) return `${Math.round(seconds / 60)} 分钟前`;
    return `${Math.round(seconds / 3600)} 小时前`;
  }
  function renderQueue(data) {
    const host = $('knowledge-queue'); host.replaceChildren();
    const counts = data.counts || {}, worker = data.worker || {};
    const head = document.createElement('p'); head.className = 'queue-head';
    const dot = document.createElement('span');
    dot.className = 'dot ' + (worker.online ? 'ok' : worker.seen ? 'warn' : 'off');
    const title = worker.online
      ? (worker.state === 'busy' ? `入库进程正在处理 · ${worker.current_logical || '其他资料'}` : '入库进程在线 · 空闲')
      : worker.seen
        ? (worker.state === 'stopped' ? '入库进程已退出' : `入库进程无响应 · 最近心跳 ${shortAge(worker.age)}`)
        : '入库进程尚未在本机启动';
    text(head, 'strong', title); head.prepend(dot);
    if (worker.seen) text(head, 'span', `最近心跳 ${shortAge(worker.age)} · 本次已处理 ${worker.processed} 份 · ${worker.host}:${worker.pid}`, 'hint');
    host.append(head);
    text(host, 'p', `排队 ${counts.pending || 0} · 处理中 ${counts.processing || 0} · 待审阅 ${counts.review || 0} · 失败 ${counts.failed || 0} · 已发布 ${counts.ready || 0}`, 'hint');
    if (!worker.online && data.waiting) {
      const note = document.createElement('p'); note.className = 'note warn';
      note.textContent = `有 ${data.waiting} 份资料在排队，但没有进程在处理。在本机运行 uv run stock-research-workbench knowledge-worker 常驻处理，或加 --once 处理完即退出。`;
      host.append(note);
    }
    const workerPanel = $('knowledge-worker');
    workerPanel.replaceChildren(...[...host.children].map(node=>node.cloneNode(true)));
    const step=data.jobs?.find(job=>job.status==='processing')?.step;
    const current=({received:1,parsed:2,chunked:3,indexing:3,indexed:4})[step]??(counts.pending?0:-1);
    section.querySelectorAll('.kb-job-stages li').forEach((node,index)=>{
      if(index===current)node.setAttribute('aria-current','step');else node.removeAttribute('aria-current');
    });
    docView.jobs($('knowledge-jobs'), data, {labels:STATE,steps:STEP,open:openDocuments,apply:applyDocuments});
    for (const item of data.attention || []) {
      const row = document.createElement('div'); row.className = 'queue-attention';
      text(row, 'span', `${STATE[item.status] || item.status} · ${item.logical}`, item.status === 'failed' ? 'error-text' : 'hint');
      if (item.status === 'failed') text(row, 'span', item.error_message || '处理失败', 'hint');
      row.append(action('查看', () => openDocuments(item.id)));
      host.append(row);
    }
  }
  async function queueStatus(reload = true) {
    clearTimeout(queueTimer);
    const key = identity();
    if (!key) { $('knowledge-queue').replaceChildren(); waiting = null; return; }
    let busy = waiting;
    try {
      const data = await kbApi('knowledge/queue');
      if (key !== identity()) return;
      renderQueue(data);
      busy = data.waiting || 0;
      // 队列从有到空：列表里的状态已经过期，补一次重载。load() 内部以 reload=false
      // 调用本函数，避免两边互相触发。
      const drained=reload && waiting !== null && waiting > 0 && busy === 0;
      waiting = busy;
      if(drained) {
        await Promise.all([load(),loadLibraries()]);
        return;
      }
    } catch (error) {
      if (key !== identity()) return;
      const host = $('knowledge-queue');
      host.replaceChildren();
      text(host, 'p', '入库进度读取失败，可刷新重试。', 'hint');
      $('knowledge-worker').textContent='进度读取失败 · '+error.message;
      $('knowledge-jobs').replaceChildren();
    }
    queueTimer = setTimeout(() => queueStatus(), busy ? 4000 : 8000);
  }
  async function load(append = false) {
    clearTimeout(timer);
    const resume = surface === 'catalog' && baseIdentity() && window.KnowledgeImport?.shouldResume(capture());
    if (resume) {
      if (resume.existing && resume.library !== libraryId) {
        libraryId = resume.library;
        identityReset(false);
      }
      goCreate(resume.existing, true);
    }
    const extend = append === true;
    const requestEpoch = ++epoch;
    const key = identity();
    $('knowledge-access').hidden = Boolean(key); $('knowledge-body').hidden = !key;
    if (!key) {
      documents = []; catalog = {total: 0, review: 0};
      $('knowledge-queue').replaceChildren();
      closeDetail(); clearTimeout(queueTimer); waiting = null;
      renderLanding(); renderDifyDocuments(); window.DesktopLibrary?.resetKnowledge();
      return;
    }
    if (!libraryCards.length || surface==='catalog') loadLibraries().catch(error => {if(key===identity())notice(error.message,true);});
    queueStatus(false);
    if (surface === 'tools') {
      const tab = section.querySelector('[data-dify-kb-tab].active')?.dataset.difyKbTab;
      if (tab === 'search' || tab === 'processing') openTab(tab).catch(error => notice(error.message, true));
    } else if (!profile) loadProfile();
    try {
      const offset = extend ? documents.length : 0;
      const limit = extend ? PAGE : Math.min(500, Math.max(PAGE, documents.length));
      const params = new URLSearchParams({limit, offset});
      const listing = surface === 'documents';
      const status = listing ? $('knowledge-documents-filter').value : '';
      if (status) params.set('status', status);
      if (listing) {
        params.set('q', $('knowledge-documents-search').value.trim());
        params.set('order', newestFirst ? 'desc' : 'asc');
      }
      const data = await kbApi(`knowledge/documents?${params}`);
      if (requestEpoch !== epoch || key !== identity()) return;
      documents = extend ? documents.concat(data.items) : data.items; catalog = data;
      renderLanding(); renderDifyDocuments();
      if (!section.hidden && data.items.some(item => ['pending', 'processing'].includes(item.status))) timer = setTimeout(() => load(), 4000);
    } catch (error) {
      if (requestEpoch === epoch) {
        $('knowledge-documents-status').textContent = '文档读取失败。可用「刷新」重试。';
        notice(error.message, true);
      }
    }
  }
  function sourceLocation(location = {}) {
    const {page, slide, paragraph, line, sheet, cells, row, table_block, json_pointer, extracted_text_offset} = location;
    return [page && `第 ${page} 页`, slide && `第 ${slide} 张幻灯片`, sheet && `工作表 ${sheet}`,
      table_block && `表格 ${table_block}`, cells, row && `第 ${row} 行`, line && `第 ${line} 行`,
      paragraph && `第 ${paragraph} 段`, json_pointer !== undefined && `JSON ${json_pointer || '根节点'}`,
      extracted_text_offset > 0 && `片段起始字符 ${extracted_text_offset + 1}`].filter(Boolean).join(' · ') || '来源文档';
  }
  function chunkText(host, chunks) {
    for (const chunk of chunks || []) {
      const article = document.createElement('article'); article.className = 'source-excerpt';
      text(article, 'span', sourceLocation(chunk.location || chunk.locator || chunk.loc), 'hint');
      const pair=chunk.qa || chunk.metadata?.qa;
      if(pair)text(article,'p',chunk.question_only?'仅提问，不参与检索':
        '提问 · '+sourceLocation(pair.question)+'　回答 · '+sourceLocation(pair.answer),'hint');
      if (chunk.heading && chunk.heading !== chunk.text) text(article, 'p', chunk.heading, 'hint');
      text(article, 'p', chunk.text || chunk.original || '', 'source-text');
      parentContext(article, chunk);
      if (chunk.original && chunk.original !== chunk.text) {
        const original = document.createElement('details');
        text(original, 'summary', '对照原文'); text(original, 'p', chunk.original, 'source-text'); article.append(original);
      }
      if (Object.keys(chunk.fields || {}).length || Object.keys(chunk.normalized_fields || {}).length) {
        const details = document.createElement('details'); text(details, 'summary', '结构化字段');
        text(details, 'pre', JSON.stringify({fields: chunk.fields, normalized_fields: chunk.normalized_fields}, null, 2), 'mono'); article.append(details);
      }
      host.append(article);
    }
  }
  function parentContext(host, chunk) {
    if (!chunk.parent_context) return;
    const details = text(host, 'details', '', 'knowledge-parent-context');
    text(details, 'summary', '父块上下文');
    text(details, 'p', chunk.parent_context, 'source-text');
  }
  function renderOrigin(host,origin) {
    if (!origin?.title) return;
    text(host,'p',origin.title+' · 获取于 '+fmt(origin.fetched_at),'hint');
    if (/^https?:\/\//i.test(origin.url)) {
      const link=text(host,'a','打开原始来源','btn tiny');link.href=origin.url;
      link.target='_blank';link.rel='noopener noreferrer';
    }
  }
  async function detail(id, viewing=()=>true, background=false, focusOrdinal) {
    clearTimeout(detailTimer);
    const key = identity();
    const request = ++detailRequest;
    const current = () => key === identity() && request === detailRequest && viewing();
    const [item, versions] = await Promise.all([kbApi('knowledge/documents/' + id), kbApi(`knowledge/documents/${id}/versions`)]);
    if (!current()) return;
    const summary = documents.find(doc => doc.id === id);
    if (summary && (summary.status !== item.status || summary.active !== item.active)) {
      Object.assign(summary, {status: item.status, active: item.active, step: item.step});
      renderLanding(); renderDifyDocuments();
    }
    const host = $('knowledge-detail'); host.replaceChildren(); host.hidden = false;
    host.dataset.version=id;
    host.dataset.pending=String(['pending','processing'].includes(item.status));
    knowledgeDocuments.classList.add('kb-show-detail');
    if (linkedDocument) window.ConsoleNavigation.documentChanged(['document',scope,libraryId,id].join('/'));
    text(host, 'h2', documentName(item));
    text(host, 'p', `${item.filename} · 上传于 ${fmt(item.uploaded)} · ${item.chunks?.length || 0} 个片段`, 'hint');
    if (item.error_message) text(host, 'p', item.error_message, 'error-text');
    text(host, 'p', `${docView.status(item,STATE)} · ${item.enabled ? '活动版本' : '非活动版本'} · ${item.id}`, 'hint');
    if (item.vector_index && item.step !== 'attachment') {
      const {indexed, total, dimension} = item.vector_index;
      text(host, 'p', total ? `当前向量索引已收录 ${indexed} / ${total} 段${dimension ? ` · ${dimension} 维` : ''}` : '待发布后可核对向量索引覆盖情况。', 'hint');
    }
    if (item.review) text(host, 'p', `历史候选审阅 · ${item.review.decision === 'approve' ? '已批准' : '已拒绝'} · ${fmt(item.review.at)}`, 'hint');
    text(host, 'p', `来源：${item.metadata.source} · 文档日期 ${item.metadata.document_date || '未知'} · 可用日期 ${item.metadata.available_date} · 失效日期 ${item.metadata.valid_to || '未声明'}`, 'hint');
    const publication = item.metadata.legacy || item.metadata;
    if (publication.published_at && publication.available_at) {
      const times = document.createElement('div');
      host.append(times);
      text(times, 'div', '发布于 ' + publication.published_at, 'hint');
      text(times, 'div', '可用于分析 ' + publication.available_at, 'hint');
      times.dataset.publication = 'precise';
    }
    renderOrigin(host,item.metadata?.origin);
    const tags = Object.keys(TAG_LABEL).filter(key => item.metadata[key]?.length);
    if (tags.length) text(host, 'p', tags.map(key => `${TAG_LABEL[key]}：${item.metadata[key].join('、')}`).join(' · '), 'hint');
    if (versions.length > 1) {
      const history = document.createElement('details'); history.className = 'knowledge-version-history'; text(history, 'summary', `版本历史 · ${versions.length} 个版本`);
      for (const version of versions) {
        const row = text(history, 'p', `${version.id.slice(0, 8)}${version.id === id ? '（当前查看）' : ''} · ${docView.status(version,STATE)}${version.active && version.step==='indexed' ? ' · 活动版本' : ''} · ${fmt(version.uploaded)}`, 'hint');
        if(version.id!==id)row.append(action('查看此版本',()=>detail(version.id)));
      }
      text(history, 'p', '检索按截止日期选用当时有效的最新版本；下架不退回到旧版本。', 'hint');
      host.append(history);
    }
    for (const warning of item.warnings || []) text(host, 'p', typeof warning === 'string' ? warning : JSON.stringify(warning), 'note warn');
    const actions = document.createElement('div'); actions.className = 'actions mt-16';
    const close = action('关闭详情', () => {leaveDocumentLink();closeDetail();$('knowledge-documents-search').focus();});
    close.classList.add('knowledge-detail-close'); actions.append(close);
    if (item.metadata.company_labels_from) actions.append(action('查看补标前版本', () => detail(item.metadata.company_labels_from)));
    if (!item.metadata.legacy) actions.append(action('下载原件', async () => {
      const original = await kbApi(`knowledge/documents/${id}/original`);
      if(!current())return;
      const raw = Uint8Array.from(atob(original.data), char => char.charCodeAt(0));
      const url = URL.createObjectURL(new Blob([raw], {type: 'application/octet-stream'}));
      const link = document.createElement('a'); link.href = url; link.download = original.filename; link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    }));
    const op = docView.allowed(item);
    if(op)actions.append(action(op==='retry'?'重试处理':docView.TYPES[op]+'文档',()=>applyDocuments([id],op)));
    if(item.metadata.revision_of)actions.append(action('查看修订前版本',()=>detail(item.metadata.revision_of)));
    if (!item.active && ['review', 'rejected'].includes(item.status)) actions.append(action('按 RAG 重新入队', async () => {
      if (!confirm('资料将按当前知识库的 RAG 设置处理，成功后自动发布。历史审阅和原件会保留，未批准的候选不会加入索引。继续？')) return;
      await kbApi(`knowledge/documents/${id}/rag-requeue`, 'POST', {});
      if (!current()) return;
      await load();
      if (current()) await detail(id);
    }));
    if (item.active) actions.append(action('下架此版本', async () => {
      if (!confirm('下架将撤回该文档全部版本的检索与引用访问，并中止待处理版本。原件仍可在文档管理中核对。需要恢复时请改用停用操作。继续下架？')) return;
      await kbApi(`knowledge/documents/${id}/retire`, 'POST', {});
      if(!current())return;
      await Promise.all([load(),loadLibraries()]); if(current())await detail(id);
    }));
    actions.append(action('永久删除', async () => {
      if (!confirm(`确定永久删除「${item.filename}」的这个版本？删除后无法恢复。`)) return;
      await kbApi('knowledge/documents/' + id, 'DELETE');
      if(!current())return;
      leaveDocumentLink();closeDetail();await Promise.all([load(),loadLibraries()]);
    }));
    host.append(actions);
    const submit=async change=>{
      if(!current())return;
      const operation=docView.REVISION[change.action];
      const external=currentCard()?.embedding_external?'将按已保存的授权向外部向量服务发送分段。':'';
      const warning=change.action==='reparse'?'将从原件重新解析，不沿用人工编辑及停用分段。':'';
      if(!confirm(`${operation}将创建新版本，校验成功后生效，历史引用保留。${warning}${external}继续？`))return;
      const result=await kbApi(`knowledge/documents/${id}/revisions`,'POST',change);
      if(!current())return;
      notice(result.duplicate?'该操作已提交，正在打开对应版本。':'修订已排队。原版本在新版本成功发布前仍可检索。');
      await Promise.all([load(),loadLibraries()]);
      if(current())await detail(result.id);
    };
    docView.revisions(host,item,submit);
    const target=docView.chunks(host,item,{submit,render:chunkText,locate:sourceLocation,focusOrdinal});
    if (item.status === 'review') await review(id, host, item, current);
    if (!current()) return;
    window.DesktopLibrary?.document(item, versions);
    host.tabIndex=-1;
    if(!background){
      (target||host).focus({preventScroll:true});
      (target||host).scrollIntoView({block:target?'center':'start'});
    }
    // The queue may still be busy with other files, or may have drained
    // before this version appeared. Track the open version independently.
    if(host.dataset.pending==='true'){
      const refresh=safe(async()=>{
        if(!current()||host.hidden||host.dataset.version!==id)return;
        if(section.hidden||document.hidden)detailTimer=setTimeout(refresh,2500);
        else await detail(id,viewing,true);
      });
      detailTimer=setTimeout(refresh,1800);
    }
  }
  async function review(id, host, sourceDocument, current = () => true) {
    const key = identity();
    const batch = await kbApi(`knowledge/documents/${id}/review`);
    if (key !== identity() || !current()) return;
    if (!batch.extraction?.complete) { text(host, 'p', '当前资料需要人工处理原件或补充字段，尚无完整的模型候选可批准。请核对警告，修正后上传新版本。', 'note warn'); return; }
    const group = document.createElement('section'); group.className = 'review-group';
    text(group, 'h3', '历史模型候选');
    text(group, 'p', '可继续审批这批候选，也可选择「按 RAG 重新入队」直接处理原文。只有勾选且批准的候选会随资料发布。', 'hint');
    for (const candidate of batch.extraction.candidates || []) {
      const card = document.createElement('article'); card.className = 'source-excerpt';
      const label = document.createElement('label'); label.className = 'check';
      const check = document.createElement('input'); check.type = 'checkbox'; check.value = candidate.id; check.disabled = !candidate.validated;
      label.append(check, document.createTextNode(`${candidate.kind} · ${candidate.subject} · ${candidate.predicate || ''} ${candidate.object || candidate.value || ''} ${candidate.unit || ''}`));
      card.append(label); text(card, 'blockquote', candidate.quote || '', 'source-text');
      text(card, 'p', `${candidate.validated ? '校验通过，仍须核对' : '校验未通过，不可批准'} · 声明 ${candidate.assertion} · 片段 ${candidate.chunk} · 原文字符 ${candidate.start}–${candidate.end} · 有效期 ${candidate.valid_from || '未知'} 至 ${candidate.valid_to || '未知'}`, 'hint');
      if (candidate.validation_errors?.length) text(card, 'p', candidate.validation_errors.join('；'), 'error-text');
      const source = sourceDocument.chunks?.find(chunk => chunk.ordinal === candidate.chunk) || sourceDocument.chunks?.[candidate.chunk];
      if (source) { const original = window.document.createElement('details'); text(original, 'summary', '查看完整来源片段'); text(original, 'p', source.text, 'source-text'); card.append(original); }
      group.append(card);
    }
    const actions = window.document.createElement('div'); actions.className = 'actions';
    for (const [label, decision] of [['批准所选并继续处理', 'approve'], ['拒绝本批候选', 'reject']]) actions.append(action(label, async () => {
      const ids = decision === 'approve' ? [...group.querySelectorAll('input:checked')].map(input => input.value) : [];
      if (!confirm(decision === 'approve' ? `批准 ${ids.length} 条候选并继续处理？` : '拒绝本批候选并保留旧活动版本？')) return;
      await kbApi(`knowledge/documents/${id}/review`, 'POST', {decision, digest: batch.digest, approved_ids: ids});
      await load(); await detail(id);
    }));
    group.append(actions); host.append(group);
  }
  function renderGroups(container, data, referenceContext) {
    const found = data.results || data.citations || [], groups = data.groups || [];
    const groupKey = item => item.document_id || item.citation_id?.split(':')[0] || (item.library_id || '')+'/'+item.logical;
    const order = [...new Set(found.map(groupKey))];
    for (const key of order) {
      const items = found.filter(item => groupKey(item) === key);
      if (!items.length) continue;
      const group = groups.find(item => groupKey(item) === key) || {};
      const slot = items[0].logical || key;
      const wrap = document.createElement('section'); wrap.className = 'evidence-group';
      const head = document.createElement('div'); head.className = 'section-head';
      text(head, 'h4', [items[0].library_name,group.filename || items[0].filename || slot].filter(Boolean).join(' / '));
      const state = group.expired ? `已于 ${group.valid_to} 失效` : group.valid_to ? `有效期至 ${group.valid_to}` : '未声明有效期';
      text(head, 'span', state, group.expired ? 'tag expired' : 'tag');
      wrap.append(head);
      const hits = group.hits ?? items.length, shown = group.shown ?? items.length;
      const meta = [`文档日期 ${group.document_date || items[0].metadata?.document_date || '未知'}`];
      if (group.available_date) meta.push(`可用 ${group.available_date}`);
      meta.push(hits > shown ? `命中 ${hits} 段，显示 ${shown} 段` : `命中 ${shown} 段`, `槽位 ${slot}`);
      text(wrap, 'p', meta.join(' · '), 'hint');
      for (const item of items) {
        const article = document.createElement('article'); article.className = 'source-excerpt';
        text(article, 'h4', item.citation_id);
        text(article, 'p', item.text || item.quote || '', 'source-text');
        text(article, 'p', `文档日期 ${item.metadata?.document_date || '未知'} · ${sourceLocation(item.location)}`, 'hint');
        text(article, 'p', KnowledgeTime.describe(item.metadata), 'hint');
        for (const warning of item.warnings || []) text(article, 'p', warning, 'note warn');
        renderCitation(article, item, referenceContext); wrap.append(article);
      }
      container.append(wrap);
    }
    if (data.logical_total && data.logical_total > groups.length) text(container, 'p', `另有 ${data.logical_total - groups.length} 个版本命中但未进入前 ${data.limit || ''} 段，可提高片段数或补充条件后再检索。`, 'hint');
  }
  function renderCitation(host, item, context) {
    const base = context || capture();
    const reference = {...base,knowledgeLibrary:item.library_id || base.knowledgeLibrary || 'default'};
    const position = AnalysisMode.capture();
    const card = document.createElement('div');
    const current = () => card.isConnected && reference.key === memoryKey && AnalysisMode.current(position);
    const source = document.createElement('div');
    source.setAttribute('aria-live', 'polite');
    const button = action('查看来源定位', async () => {
      if (!current()) return;
      if (!reference.knowledgeScope) {
        source.textContent = '此运行未保存资料范围，无法定位来源。';
        return;
      }
      source.textContent = '正在读取来源…';
      try {
        const citation = encodeURIComponent(item.citation_id).replace('%3A', ':');
        const cite = await kbApi('knowledge/citations/' + citation, 'GET', undefined, undefined, reference);
        if (!current()) return;
        source.replaceChildren();
        text(source, 'p', `${cite.document.filename} · 版本 ${cite.document.id}`, 'hint');
        if (cite.document.step === 'disabled') text(source, 'p', '资料已停用，仅供核对历史引用。', 'note warn');
        chunkText(source, [cite.chunk]); renderOrigin(source, cite.document.metadata?.origin);
        source.append(action('查看文档与版本', () => {
          if (!current()) return;
          const resource = ['document', reference.knowledgeScope, reference.knowledgeLibrary, cite.document.id].join('/');
          window.ConsoleNavigation.navigate('knowledge', {resource});
        }));
      } catch (error) {
        if (current()) source.textContent = [403, 404].includes(error.status)
          ? '来源已删除或当前无权访问。请检查资料是否已下架、知识库是否已归档。' : '无法读取来源。' + error.message;
      }
    });
    button.dataset.knowledgeCitation = item.citation_id;
    button.setAttribute('aria-label', `查看来源定位 ${item.filename || item.citation_id}`);
    card.append(button, source); host.append(card);
  }
  function taskReference(task, context = AnalysisMode.capture()) {
    const request = task.metadata?.request;
    return {...context, knowledgeScope:request?.knowledge_scope || task.metadata?.workflow?.flow?.selection?.knowledge_scope,
      knowledgeLibrary:request?.knowledge_library};
  }
  const outcomeText = data => data.status === 'unavailable' ? '知识库不可访问'
    : data.results?.length ? `知识库命中 ${data.results.length} 段` : '知识库未命中';
  function aliasHint(host, data) {
    if (!data.aliases?.length) return;
    const pairs = data.aliases.map(item => `${item.alias} → ${item.canonical.join(' / ')}`).join('；');
    text(host, 'p', `已按别名扩展查询：${pairs}。资料按原文写法入库，扩词只发生在查询侧。`, 'hint');
  }
  function anchorHint(host, data) {
    if (!data.anchors?.length) return;
    const items = data.anchors.map(item => {
      const origin = item.source === 'param' ? '参数指定' : '查询识别';
      const scope = item.slots?.length ? `${item.slots.length} 份资料` : '语料里没有对应资料';
      return `${item.value}（${origin} · ${scope}）`;
    });
    text(host, 'p', `已锚定主体：${items.join('；')}。锚定只决定先看谁的资料，不改变证据本身。`, 'hint');
  }
  function renderConflicts(host, data, context){
    if(!data.conflicts?.length)return;
    const hits=new Map((data.citations||data.results||[]).map(hit=>[hit.citation_id,hit]));
    text(host,'h4',`来源取值有差异 · ${data.conflicts.length} 项`);
    text(host,'p','请核对各份原文的统计范围与单位，系统保留不同取值。','hint');
    for(const item of data.conflicts){
      const row=text(host,'article','','answer-conflict');
      const labels=[item.subject,item.metric,item.field,item.period,item.currency,item.unit].filter(Boolean);
      text(row,'strong',[...new Set(labels)].join(' · '));
      for(const source of item.sources||[]){
        const hit=hits.get(source.citation_id);
        const value=typeof source.value==='object'?JSON.stringify(source.value):String(source.value);
        text(row,'p',[value,hit?.library_name,hit?.filename||source.citation_id,
          source.document_date,sourceLocation(hit?.location||{})].filter(Boolean).join(' · '));
        if(hit)renderCitation(row,hit,context);
      }
    }
  }
  function renderEvidence(host, data, referenceContext) {
    host.replaceChildren();
    const found = data.citations || data.results || [];
    const groups = data.groups || [];
    text(host, 'h3', groups.length ? `来源证据 · ${found.length} 段 · ${groups.length} 个版本` : `来源证据 · ${found.length} 条`);
    const scope = [(data.cutoff_at ? '截止时刻 ' : '截止日期 ') + KnowledgeTime.boundary(data)];
    if (data.start_date) scope.push(`文档日期不早于 ${data.start_date}`);
    if (data.limit) scope.push(`片段上限 ${data.limit} 段`);
    text(host, 'p', `${scope.join(' · ')}。来源声明与模型推断需要分别核对；日期未知、证据不足与冲突不代表事实已被确认。`, 'hint');
    aliasHint(host, data);
    anchorHint(host, data);
    if (!found.length) text(host, 'p', data.status === 'unavailable'
      ? '本轮所选知识库不可访问。' : '没有找到满足权限与截止时间的证据。', 'empty');
    renderGroups(host, data, referenceContext);
    for (const warning of data.warnings || []) text(host, 'p', typeof warning === 'string' ? warning : JSON.stringify(warning), 'note warn');
    renderConflicts(host,data,referenceContext);
    window.DesktopLibrary?.searchRendered(host, data);
  }
  /* 汇总回答：把 search 的结构化结果排成「摘录 → 关系 → 推断」，
     推断永远带 citation_id，且明确标注它是规则推断而不是模型结论。 */
  function citationToggle(host, controls, label, sources) {
    const scope = identity(), base = capture();
    const pop = text(host, 'div', '', 'citation-pop');
    pop.hidden = true;
    pop.setAttribute('aria-live', 'polite');
    const current = () => scope === identity() && pop.isConnected;
    const button = action(label, async () => {
      if (!current()) return;
      pop.replaceChildren();
      if (!pop.hidden) {
        pop.hidden = true;
        button.setAttribute('aria-expanded', 'false');
        return;
      }
      // Reopen against the original library. A hidden excerpt is not a new read grant.
      try {
        const citations = await Promise.all(sources.map(([id, library]) =>
          kbApi('knowledge/citations/' + id, 'GET', undefined, undefined,
            {...base, knowledgeLibrary:library || base.knowledgeLibrary})));
        if (!current()) return;
        citations.forEach(({document: doc, chunk}, index) => {
          const [id, library] = sources[index];
          const title = sources.length === 1 ? '版本 ' + doc.id
            : `${id} · ${doc.filename} · 文档日期 ${doc.metadata?.document_date || '未知'}`;
          text(pop, 'p', title, 'hint');
          if (doc.step === 'disabled') text(pop, 'p', '资料已停用，仅供核对历史引用。', 'note warn');
          chunkText(pop, [chunk]);
          if (sources.length === 1) pop.append(action('打开引用版本', () =>
            current() && chooseLibrary(library || base.knowledgeLibrary, doc.id, undefined, Number(id.split(':').at(-1)))));
        });
      } catch (error) {
        if (!current()) return;
        pop.replaceChildren();
        text(pop, 'p', [403,404].includes(error.status) ? '来源已下架、删除或当前无权访问。'
          : '无法读取来源。' + error.message, 'note warn');
      }
      pop.hidden = false;
      button.setAttribute('aria-expanded', 'true');
    });
    button.setAttribute('aria-expanded', 'false');
    controls.append(button);
    if (controls === host) host.append(pop);
  }
  function renderAnswer(host, data) {
    host.replaceChildren();
    const found = data.results || [], groups = data.groups || [], relations = data.relations || [];
    const wrap = document.createElement('section'); wrap.className = 'answer';
    text(wrap, 'h3', `汇总回答 · ${found.length} 段证据 · ${groups.length} 个版本`);
    const scope = [(data.cutoff_at ? '截止时刻 ' : '截止日期 ') + KnowledgeTime.boundary(data)];
    if (data.start_date) scope.push(`文档日期不早于 ${data.start_date}`);
    if (data.limit) scope.push(`片段上限 ${data.limit} 段`);
    scope.push(data.mode === 'evidence_extract' ? '规则汇总，非模型生成' : String(data.mode || '规则汇总'));
    text(wrap, 'p', scope.join(' · '), 'hint');
    aliasHint(wrap, data);
    anchorHint(wrap, data);
    if (!found.length) {
      text(wrap, 'p', '证据不足。请核对文档发布状态，或放宽日期和筛选条件。', 'note warn');
      host.append(wrap); window.DesktopLibrary?.searchRendered(host, data); return;
    }
    renderConflicts(wrap,data);
    if(relations.length)text(wrap, 'p', '关系证据可用于核对关联。影响规模、因果关系和收益仍需独立证据。', 'note');

    if(relations.length)text(wrap, 'h4', `关系证据 · ${relations.length} 条`);
    for (const edge of relations) {
      const row = document.createElement('div'); row.className = 'answer-edge';
      text(row, 'p', `${edge.subject} —${edge.predicate}→ ${edge.object}`);
      text(row, 'p', `有效期 ${edge.valid_from || '未知'} 至 ${edge.valid_to || '未声明'} · [${edge.doc}:${edge.chunk}]`, 'hint');
      wrap.append(row);
    }

    const inferences = data.inferences || [];
    if(inferences.length)text(wrap, 'h4', `条件性推断 · ${inferences.length} 条`);
    if(relations.length&&!inferences.length)text(wrap,'p','现有关系和事件证据不足以作出供应链风险推断。','hint');
    for (const item of inferences) {
      const card = document.createElement('article'); card.className = 'answer-edge';
      text(card, 'p', item.text);
      text(card, 'p', `依据 ${item.evidence_ids.join('、')} · ${item.kind === 'bounded_rule_inference' ? '有界规则推断' : item.kind}`, 'hint');
      const refs = item.evidence_ids.map(id => [id, found.find(hit => hit.citation_id === id)?.library_id]);
      citationToggle(card, card, '查看依据原文', refs);
      wrap.append(card);
    }

    if (data.warnings?.length) {
      const box = document.createElement('div'); box.className = 'note warn';
      text(box, 'h4', '需要注意');
      for (const warning of data.warnings) text(box, 'p', typeof warning === 'string' ? warning : JSON.stringify(warning));
      wrap.append(box);
    }

    const details = document.createElement('details');
    text(details, 'summary', `展开 ${found.length} 段来源原文`);
    renderGroups(details, data);
    wrap.append(details);
    if (data.answer) {
      const raw = document.createElement('details');
      text(raw, 'summary', '纯文本（可复制进报告）');
      text(raw, 'pre', data.answer, 'mono');
      wrap.append(raw);
    }
    host.append(wrap); window.DesktopLibrary?.searchRendered(host, data);
    if (!singleColumn.matches) host.scrollIntoView({block: 'start'});
  }
  function evidence(data, context = AnalysisMode.capture()) {
    let host = $('knowledge-report-evidence');
    if (!host) { host = document.createElement('section'); host.id = 'knowledge-report-evidence'; ($('analysis-pane-report') || $('inspector-content')).append(host); }
    renderEvidence(host, data, {...context,knowledgeLibrary:data.library_id || context.knowledgeLibrary || 'default'});
    host.scrollIntoView({block: 'start'});
  }
  const CONFIG_LABELS = {provider: '服务类型', base_url: '服务地址', model: '模型名称', version: '模型版本', timeout_seconds: '单次超时（秒）', allow_external: '允许向远程服务发送资料与查询'};
  function renderIndex(embedding) {
    activeModel = embedding.index_state==='ready' && embedding.dimension ? embedding.active_model : '';
    const state = embedding.index_state || (activeModel ? 'ready' : 'disabled');
    $('knowledge-active-mode').textContent = {
      disabled: '关键词检索', unbuilt: '向量索引待建立',
      config_changed: '向量配置已变更，待重建索引', ready: '混合检索可用'
    }[state];
    $('knowledge-active-model').textContent = activeModel ? `活动索引 ${activeModel} · ${embedding.dimension} 维`
      : state === 'unbuilt' ? `模型 ${embedding.model}。可重建索引，为已有资料补齐向量。` : '全文索引和资料关系可用。';
    updateRecallLabels();
  }
  async function loadActiveIndex() {
    const key = identity();
    const embedding = await kbApi('knowledge/config');
    if (key === identity()) renderIndex(embedding);
  }
  function applyProfile() {
    const current = profile || LIBRARY_DEFAULTS;
    $('knowledge-name').value = current.name;
    $('knowledge-description').value = current.description;
    $('knowledge-icon').value = current.icon;
    $('knowledge-top-k').value = $('knowledge-top-range').value = current.top_k;
    $('knowledge-retrieval').value = current.retrieval;
    $('knowledge-visibility').textContent = scope === 'local' ? '本机工作区' : '当前私有空间';
    $('knowledge-limit').value = current.top_k;
    $('knowledge-query-mode').disabled = !profile;
    $('knowledge-query-mode').value = '';
    updateRecallLabels();
    renderLanding();
  }
  function loadProfile() {
    if (profile) return Promise.resolve();
    if (!profileRequest) {
      const key = identity(), status = $('knowledge-profile-status');
      const pending = kbApi('knowledge/profile').then(data => {
        if (profileRequest !== pending || key !== identity()) return;
        profile = data;
        applyProfile();
        $('knowledge-profile').querySelector('[type="submit"]').disabled = false;
        status.textContent = '';
      }).catch(error => {
        if (profileRequest !== pending || key !== identity()) return;
        status.textContent = error.message.startsWith('NOT_FOUND')
          ? '请重启控制台以启用知识库设置。' : `读取设置失败 · ${error.message}`;
      }).finally(() => { if (profileRequest === pending) profileRequest = null; });
      profileRequest = pending;
    }
    return profileRequest;
  }
  $('knowledge-configure-index').onclick = () => {
    const advanced = $('knowledge-advanced');
    advanced.open = true;
    const editor = $('knowledge-configs').querySelector('details');
    if (editor) editor.open = true;
    advanced.scrollIntoView({block: 'nearest'});
    advanced.querySelector('summary').focus({preventScroll: true});
  };
  $('knowledge-top-range').oninput = event => { $('knowledge-top-k').value = event.target.value; };
  $('knowledge-top-k').oninput = event => {
    if (event.target.validity.valid && event.target.value) $('knowledge-top-range').value = event.target.value;
  };
  $('knowledge-profile').onsubmit = safe(async event => {
    event.preventDefault();
    const key = identity(), button = event.currentTarget.querySelector('[type="submit"]');
    const status = $('knowledge-profile-status');
    button.disabled = true;
    status.textContent = '正在保存…';
    try {
      const data = await kbApi('knowledge/profile', 'PUT', {
        name: $('knowledge-name').value, description: $('knowledge-description').value, icon: $('knowledge-icon').value,
        top_k: Number($('knowledge-top-k').value), retrieval: $('knowledge-retrieval').value
      });
      if (key !== identity()) return;
      profile = data;
      applyProfile();
      searchForm.dispatchEvent(new Event('input'));
      status.textContent = '设置已保存。';
    } catch (error) {
      if (key === identity()) status.textContent = `保存失败 · ${error.message}`;
    } finally {
      if (key === identity()) button.disabled = false;
    }
  });
  async function configs() {
    const key = identity();
    const path = 'knowledge/config';
    const [cfg, indexes] = await Promise.all([kbApi(path), kbApi('knowledge/indexes')]);
    if (key !== identity()) return;
    renderIndex(cfg);
    const host = $('knowledge-configs');
    const expanded = new Set([...host.querySelectorAll('details[open]')].map(el => el.dataset.config));
    host.replaceChildren();
    const details = document.createElement('details'); details.className = 'input-editor';
    details.dataset.config = path; details.open = expanded.has(path); text(details, 'summary', '语义检索 · Embedding');
    const form = document.createElement('form'); form.className = 'card stack'; const fields = {};
    form.onsubmit = event => event.preventDefault();
    const grid = document.createElement('div'); grid.className = 'grid-2';
    for (const [name, label] of Object.entries(CONFIG_LABELS)) {
      if (!(name in cfg)) continue;
      const field = document.createElement('label'); field.className = 'field'; text(field, 'span', label);
      let input;
      if (name === 'provider') {
        input = document.createElement('select');
        for (const [value, label] of [['none', '仅关键词检索'], ['ollama', 'Ollama'], ['openai_compatible', '外部 API（OpenAI 兼容）']]) {
          if (cfg.embeddings_required && value === 'none') continue;
          input.add(new Option(label, value));
        }
        input.value = cfg[name];
      } else { input = document.createElement('input'); input.type = typeof cfg[name] === 'boolean' ? 'checkbox' : typeof cfg[name] === 'number' ? 'number' : 'text'; if (input.type === 'checkbox') input.checked = cfg[name]; else input.value = cfg[name]; if (input.type === 'number') input.step = 'any'; }
      input.name = name;
      fields[name] = input; field.append(input); grid.append(field);
    }
    form.append(grid);
    const secretField = document.createElement('label'); secretField.className = 'field'; text(secretField, 'span', `API Key · ${cfg.has_secret ? '已保存，留空保留' : '尚未设置'}`);
    const secret = document.createElement('input'); secret.type = 'password'; secret.autocomplete = 'new-password'; secretField.append(secret); form.append(secretField);
    const clear = document.createElement('input');
    if(cfg.has_secret) {
      clear.type='checkbox'; clear.name='clear_api_key';
      const clearLabel=text(form,'label','','check');
      clearLabel.append(clear,'清除当前服务已保存的 API Key');
      clear.onchange=()=>{secret.disabled=clear.checked;if(clear.checked)secret.value='';};
    }
    const hint = text(form, 'p', '', 'hint');
    Object.assign(fields.timeout_seconds,{min:'1',max:'120',step:'1',required:true});
    fields.base_url.type = 'url';
    fields.allow_external.closest('label').classList.add('check');
    const showProvider = () => {
      const provider = fields.provider.value, compatible = provider === 'openai_compatible';
      for(const input of [fields.model,fields.base_url,fields.version])input.required=provider!=='none';
      fields.base_url.placeholder = compatible ? 'https://服务商地址/v1' : 'http://127.0.0.1:11434';
      fields.model.placeholder = compatible ? '服务商提供的 Embedding 模型名' : 'embeddinggemma';
      hint.textContent = compatible
        ? '填写服务商给出的 HTTPS API 地址和模型名。可粘贴完整 /embeddings 地址。远程接入需勾选外发授权。'
        : provider === 'ollama' ? '可使用本机 Ollama，服务端须已安装填写的模型。'
          : '选择模型服务后，先保存配置并测试连接，再重建索引。';
    };
    function destinationChanged() {
      fields.allow_external.checked=false;
      secret.value='';
      if(cfg.has_secret) {
        // Mirror endpoint_base so a pasted /embeddings URL has the same key policy as the server.
        const base=value=>{
          const root=value.replace(/\/+$/,'');
          return cfg.provider==='openai_compatible'?root.replace(/\/embeddings$/,''):root;
        };
        const same=cfg.provider===fields.provider.value && base(cfg.base_url)===base(fields.base_url.value);
        nodeLabel.textContent=same?'API Key · 已保存，留空保留':'API Key · 服务变更，不沿用原密钥';
        clear.checked=false;secret.disabled=false;
      }
    }
    const nodeLabel=secretField.querySelector('span');
    fields.provider.onchange = () => {destinationChanged();showProvider();};
    fields.base_url.addEventListener('input',destinationChanged);
    showProvider();
    const feedback = text(form, 'p', '', 'hint'); feedback.setAttribute('role', 'status');
    const buttons = document.createElement('div'); buttons.className = 'actions';
    if (cfg.provider === 'none') {
      buttons.append(action('填写本地 Ollama 示例', () => {
        fields.provider.value = 'ollama'; fields.base_url.value = 'http://127.0.0.1:11434';
        fields.model.value = 'embeddinggemma'; fields.allow_external.checked = false;
        fields.provider.dispatchEvent(new Event('change'));
        fields.model.focus();
      }));
    }
    buttons.append(action('保存配置', async () => {
      const body = {};
      for (const [name, input] of Object.entries(fields)) body[name] = input.type === 'checkbox' ? input.checked : input.type === 'number' ? Number(input.value) : input.value;
      if (clear.checked) body.clear_api_key=true;
      else if (secret.value) body.api_key = secret.value;
      if (!form.reportValidity()) return;
      const inputs=[...form.elements].filter(input=>!input.disabled);
      inputs.forEach(input=>input.disabled=true);
      feedback.textContent='正在保存模型配置…';
      try {
        await kbApi(path, 'PUT', body);
      } catch(error) {
        feedback.textContent='配置未保存 · '+error.message;
        return;
      } finally {
        inputs.forEach(input=>input.disabled=false);
      }
      if (key !== identity()) return;
      secret.value = '';
      await Promise.all([configs(),loadLibraries()]);
      const status = $('knowledge-configs').querySelector(`[data-config="${path}"] [role="status"]`);
      if (key === identity() && status) status.textContent = '配置已保存。测试连接后可重建索引。';
    }), action('测试连接', async () => {
      if(form.dataset.changed){feedback.textContent='模型配置尚未保存，请保存后再测试连接。';return;}
      if (!confirm('测试会使用已保存的配置。向量连接测试仅发送两条固定测试文本，远程服务可能计费。继续？')) return;
      try {
        const result = await kbApi('knowledge/test', 'POST', {});
        if (key !== identity()) return;
        feedback.textContent = result.message || (result.status === 'lexical_only' ? '当前使用关键词检索。'
          : `测试成功 · ${result.model} · ${result.dimension} 维。可以重建索引。`);
      } catch (error) {
        if (key === identity()) feedback.textContent = `测试失败 · ${error.message}`;
      }
    }));
    const changed=()=>{
      form.dataset.changed='true';
      feedback.textContent='配置尚未保存。切换服务地址后请重新核对密钥及外发授权。';
    };
    form.addEventListener('input',changed);form.addEventListener('change',changed);
    form.append(buttons); details.append(form); host.append(details);
    renderIndexes(indexes);
  }
  function renderIndexes(rows) {
    const cancel=async id=>{
      if(!confirm('取消本次重建？将清理未发布的向量，保留当前索引。')) return;
      const key=identity();
      await kbApi('knowledge/indexes/'+id+'/cancel','POST',{});
      if(key===identity())await Promise.all([loadIndexes(),loadLibraries()]);
    };
    docView.indexes($('knowledge-indexes'),rows,cancel);
    docView.indexes($('knowledge-live-indexes'),rows,cancel,true);
    clearTimeout(indexTimer);
    const busy=rows.some(job=>job.status==='building');
    $('knowledge-rebuild').disabled=busy;
    if(busy && !section.hidden)indexTimer=setTimeout(safe(()=>loadIndexes()),1800);
  }
  async function loadIndexes() {
    const key=identity(),request=++indexRequest;
    const rows=await kbApi('knowledge/indexes');
    if(key===identity()&&request===indexRequest)renderIndexes(rows);
  }
  async function loadRules() {
    const key=identity(),rules=await kbApi('knowledge/import/options');
    if(key!==identity())return;
    const settings=rules.segmentation || {};
    $('knowledge-rule-label').textContent=docView.modes[settings.mode || 'general'];
    $('knowledge-rule-note').textContent=`每段最多 ${rules.chunk_size} 字符 · 重叠 ${settings.overlap??Math.min(160,Math.floor(rules.chunk_size/10))} 字符。仅作为下次导入的默认值，现有版本不受影响。`;
  }
  $('knowledge-refresh-jobs').onclick=safe(()=>Promise.all([queueStatus(false),loadIndexes()]));
  $('knowledge-jobs-settings').onclick=safe(async()=>{await openTab('processing');$('knowledge-advanced').open=true;});
  $('knowledge-rule-change').onclick=()=>goCreate(true);
  $('knowledge-verify').onclick=safe(async()=>{
    const key=identity(),target=$('knowledge-verify-result'),button=$('knowledge-verify');
    button.disabled=true;
    target.textContent='正在本地核对分段、全文索引和向量…';
    try {
      const result=await kbApi('knowledge/indexes/verify','POST',{});
      if(key!==identity())return;
      const vector=result.dimension?`有效向量 ${result.vectors}/${result.chunks} · ${result.dimension} 维`:'未启用向量索引';
      const status=result.ok?'校验通过':result.compatible===false?'索引与当前模型或授权不匹配，请核对配置并重建':'索引不完整，请核对配置并重建';
      target.textContent=`${status} · 全文索引 ${result.fts}/${result.chunks} · ${vector}。含已启用文档的历史分段。`;
    }catch(error){if(key===identity())target.textContent='校验失败 · '+error.message;}
    finally{button.disabled=false;}
  });
  function init() {
    $('knowledge-asof').value = KnowledgeTime.today();
  }
  async function uploadDocumentFile(file, options = {}) {
    if (!file || !file.size || file.size > 10 * 1024 * 1024) throw new Error('请选择 1 字节至 10 MiB 的受支持文件');
    const key = identity(), context = options.context || capture();
    const data = await window.KnowledgeImport.fileData(file);
    const metadata = {source: '用户上传', available_date: KnowledgeTime.today(), ...(options.metadata || {})};
    if (!options.context && (!key || key !== identity())) throw new Error('资料库已切换，请重新上传');
    return kbApi('knowledge/documents', 'POST', {filename:file.name, data, logical:options.logical||file.name,
      metadata, chunk_size:options.chunkSize ?? 1600, segmentation:options.segmentation},undefined,context);
  }
  const retrievalMode = () => $('knowledge-query-mode').value || profile?.retrieval || LIBRARY_DEFAULTS.retrieval;
  const searchForm = $('knowledge-search');
  const recallOptions=KnowledgeControls.mount($('knowledge-recall-options'),'knowledge',()=>libraryId);
  const searchButton = searchForm.querySelector('[type="submit"]');
  const singleColumn = matchMedia('(max-width: 1080px)');
  const jumpResults = $('knowledge-jump-results'), backQuery = $('knowledge-back-query');
  function focusRecall(id) {
    const heading = $(id);
    heading.focus({preventScroll:true});
    heading.scrollIntoView({block:'start',behavior:'instant'});
  }
  jumpResults.onclick = () => focusRecall('knowledge-results-title');
  backQuery.onclick = () => focusRecall('knowledge-recall-title');
  function recallReady(kind, count, trigger, previousFocus) {
    const label = {search:'召回结果',answer:'汇总证据',rag:'回答与来源'}[kind];
    jumpResults.textContent = `查看${label} · ${count ? '命中 '+count+' 段' : '未命中'}`;
    jumpResults.hidden = backQuery.hidden = false;
    // Leave the user's focus alone if they moved off the form during a slow request.
    if (!singleColumn.matches || !trigger.checkVisibility() ||
        (document.activeElement !== document.body && document.activeElement !== previousFocus)) return;
    const rect = trigger.getBoundingClientRect();
    if (rect.top < innerHeight && rect.bottom > 0) focusRecall('knowledge-results-title');
  }
  function updateRecallLabels() {
    const stock = $('knowledge-preset').value === 'stock';
    const stockField = $('knowledge-stock');
    stockField.disabled = stockField.closest('label').hidden = !stock;
    $('knowledge-entity-label').textContent = stock ? '主体名称' : '名称或术语';
    $('knowledge-query-count').textContent = `${$('knowledge-query').value.length} / ${$('knowledge-query').maxLength}`;
    $('knowledge-limit-label').textContent = `Top K ${$('knowledge-limit').value || '—'}`;
    $('knowledge-retrieval-label').textContent = retrievalMode() === 'vector' ? '向量检索' :
      retrievalMode() === 'auto' && activeModel ? '混合检索' : stock ? '关键词与关系' : '关键词检索';
    recallOptions.update();
  }
  function searchStatus(message, failed = false) {
    const node = $('knowledge-search-status');
    node.classList.toggle('error-text', failed);
    node.textContent = message;
    node.hidden = !message;
  }
  function clearResults(summary = '运行测试后查看命中片段。') {
    jumpResults.hidden = backQuery.hidden = true;
    $('knowledge-results-title').textContent = '召回结果';
    $('knowledge-results-summary').textContent = summary;
    $('knowledge-results').replaceChildren();
    $('knowledge-answer-result').replaceChildren();
  }
  function clearRecall() {
    searchForm.reset();
    recallOptions.restore({});
    recallOptions.setCards(libraryCards);
    $('knowledge-cutoff').setCustomValidity('');
    $('knowledge-rag-options').open = false;
    $('knowledge-asof').value = KnowledgeTime.today();
    $('knowledge-history').replaceChildren();
    $('knowledge-history-table').hidden = $('knowledge-history-pages').hidden = true;
    $('knowledge-history-status').textContent = '正在读取记录…';
    updateRecallLabels();
    searchStatus('');
    clearResults();
  }
  function restoreRecall(filters) {
    ++searchRequest;
    recallOptions.restore(filters);
    $('knowledge-query-mode').value = filters.retrieval || '';
    $('knowledge-preset').value = filters.preset || 'stock';
    $('knowledge-query').value = filters.query;
    $('knowledge-limit').value = filters.limit;
    for (const [name, id] of Object.entries(FILTER_FIELDS)) $(id).value = filters[name] || '';
    // A live cap is recorded for audit. Replaying it as a user-specified
    // instant would exclude same-day publications that only have a date.
    $('knowledge-cutoff').value = filters.prior_day_only === false ? '' : filters.cutoff_at?.slice(11) || '';
    $('knowledge-search-filters').open = true;
    searchForm.dispatchEvent(new Event('input'));
    searchStatus('');
    clearResults('已载入记录中的条件。运行测试可查看当前结果。');
    $('knowledge-query').focus();
  }
  async function loadHistory(page) {
    const key = identity(), request = ++historyRequest;
    const current = () => key === identity() && request === historyRequest;
    const status = $('knowledge-history-status');
    try {
      const data = await kbApi(`knowledge/recall-history?page=${page}`);
      if (!current()) return;
      const host = $('knowledge-history');
      host.replaceChildren();
      for (const item of data.items) {
        const row = document.createElement('tr');
        const f = item.filters;
        const button = action(f.query, () => restoreRecall(f));
        button.className = 'kb-history-query';
        const when = item.effective_cutoff_at
          ? '当时检索至 ' + KnowledgeTime.boundary({cutoff_at:item.effective_cutoff_at, prior_day_only:false})
          : f.cutoff_at || f.as_of ? (f.prior_day_only === false ? '当时检索至 ' : '截止 ') + KnowledgeTime.boundary(f) : '';
        const conditions = [
          ...window.KnowledgeControls.metadataSummary(f.metadata_filters),
          f.stock_code, f.entity, f.topic, f.document_format, f.start_date && '起始 ' + f.start_date,
          f.libraries?.length && f.libraries.length + ' 个库联查',
          {lexical:'关键词', vector:'向量', auto:'自动选择'}[f.retrieval],
          f.limit && 'Top K ' + f.limit, f.rerank === 'local' && '本机重排',
          f.candidate_limit && '候选 ' + f.candidate_limit,
          f.min_similarity != null && '相似度 ≥ ' + f.min_similarity,
          f.score_threshold != null && '融合分 ≥ ' + f.score_threshold
        ].filter(Boolean).join(' · ');
        button.title = [f.query, when, conditions].filter(Boolean).join(' · ');
        button.setAttribute('aria-label','载入查询条件，' + button.title);
        const queryCell = text(row, 'td', '');
        queryCell.append(button);
        if (when) text(queryCell, 'small', when, 'hint kb-history-cutoff');
        if (conditions) text(queryCell, 'small', conditions, 'hint kb-history-conditions').title=conditions;
        const hits=text(row, 'td', String(item.hits));
        if(Number.isFinite(item.elapsed_ms))text(hits,'small',Math.round(item.elapsed_ms)+' ms','hint');
        text(row, 'td', fmt(item.at));
        host.append(row);
      }
      historyPage = data.page;
      const pages = Math.max(1, Math.ceil(data.total / data.page_size));
      $('knowledge-history-table').hidden = !data.items.length;
      $('knowledge-history-pages').hidden = pages === 1;
      $('knowledge-history-page').textContent = `${historyPage} / ${pages}`;
      $('knowledge-history-prev').disabled = historyPage <= 1;
      $('knowledge-history-next').disabled = historyPage >= pages;
      status.textContent = data.total ? '' : '暂无查询记录。';
    } catch (error) {
      if (current()) status.textContent = error.message.startsWith('NOT_FOUND')
        ? '重启控制台后可保存查询记录。' : `读取记录失败 · ${error.message}`;
    }
  }
  $('knowledge-history-prev').onclick = () => loadHistory(historyPage - 1);
  $('knowledge-history-next').onclick = () => loadHistory(historyPage + 1);
  const cutoffTime = () => KnowledgeTime.cutoff($('knowledge-asof').value, $('knowledge-cutoff'));
  $('knowledge-search-filters').addEventListener('invalid', () => { $('knowledge-search-filters').open = true; }, true);
  $('knowledge-retrieval-label').onclick = safe(() => openTab('processing'));
  searchForm.addEventListener('input', () => {
    updateRecallLabels();
    cutoffTime();
    if (searchButton.disabled || $('knowledge-results').childElementCount || $('knowledge-answer-result').childElementCount) {
      ++searchRequest;
      clearResults();
      searchStatus('查询条件已更改，请重新运行测试。');
    }
  });
  async function explainEmptyRecall(host, current) {
    let queue;
    try { queue = await kbApi('knowledge/queue', 'GET', undefined, AbortSignal.timeout(5000)); }
    catch { return; }
    if (!current() || !host.isConnected) return;
    const counts = queue.counts || {}, messages = [];
    if (queue.waiting) {
      messages.push(queue.worker?.online
        ? `有 ${queue.waiting} 份资料正在等待处理，索引完成后可重新运行测试。`
        : `有 ${queue.waiting} 份资料待处理，知识库处理进程未运行。用控制台的同一配置启动 knowledge-worker 后，再运行测试。`);
    }
    if (counts.review) messages.push(`有 ${counts.review} 份资料待审核，发布后才能召回。`);
    if (counts.failed) messages.push(`有 ${counts.failed} 份资料处理失败，可查看失败原因并重试。`);
    if (!queue.total) messages.push('当前知识库还没有文档，请先添加资料。');
    if (messages.length) {
      for (const message of messages) text(host, 'p', message, 'hint');
      host.append(action('查看文档状态', () => openDocuments()));
    }
  }
  function highlightSource(node,words) {
    const tokens=[...new Set((words||[]).filter(v=>typeof v==='string'&&v.trim().length>1))]
      .sort((a,b)=>b.length-a.length).slice(0,32);
    if(!tokens.length)return;
    const raw=node.textContent;
    const pattern=new RegExp(tokens.map(word=>word.replace(/[.*+?^${}()|[\]\\]/g,'\\$&')).join('|'),'giu');
    node.replaceChildren();
    let start=0;
    for(const match of raw.matchAll(pattern)){
      node.append(raw.slice(start,match.index));
      text(node,'mark',match[0]);start=match.index+match[0].length;
    }
    node.append(raw.slice(start));
  }
  const modeName = mode => ({hybrid:'混合检索',lexical:'关键词检索',vector:'向量检索',mixed:'多库组合检索',unavailable:'向量服务不可用'}[mode]||'未检索');
  function diagnostics(host,data) {
    const info=data.diagnostics;
    if(!info)return;
    const box=text(host,'details','','kb-diagnostics');
    const summary=`${info.eligible_chunks??0} 个可用分段 · ${info.candidate_count??0} 个候选 · ${info.rerank==='local'?'本机规则重排':'未重排'}`;
    text(box,'summary',summary);
    for(const item of info.libraries||[info]){
      const receipt=data.library_receipts?.find(row=>row.id===item.id);
      const label=receipt?.name || currentCard()?.name || profile?.name;
      const signals=[label,modeName(receipt?.retrieval||data.retrieval_mode),
        `关键词 ${item.keyword_matches||0}`,`向量 ${item.vector_matches||0}`,`阈值排除 ${item.threshold_excluded||0}`,
        item.model_called?'已请求向量模型':'未调用向量模型',item.vector_error,item.reason].filter(Boolean);
      text(box,'p',signals.join(' · '),'hint');
    }
    if(info.reason)text(host,'p',info.reason,'note warn');
  }
  function renderRecall(data, current) {
    const host = $('knowledge-results');
    const found = data.results || [];
    const mode = data.retrieval_mode==='lexical'&&data.preset==='stock'?'关键词与关系':modeName(data.retrieval_mode);
    const elapsed=Number.isFinite(data.elapsed_ms)?` · ${data.elapsed_ms.toFixed(1)} ms`:'';
    clearResults(`${mode} · Top K ${data.limit}${elapsed} · 截止 ${KnowledgeTime.boundary(data)}`);
    $('knowledge-results-title').textContent = `${found.length} 个召回片段`;
    diagnostics(host,data);
    aliasHint(host, data);
    anchorHint(host, data);
    const combined = data.libraries?.length > 1;
    if (combined && found.length) {
      text(host,'p','按所选库顺序轮流取片段并去重。除合并顺序外，名次和分数都只在各自库内比较。','hint');
    }
    if (!found.length) {
      text(host, 'p', '没有匹配的片段。请核对截止日期、已填写的筛选条件和文档发布状态。', 'hint');
      const availability = document.createElement('div');
      availability.setAttribute('role', 'status');
      host.append(availability);
      explainEmptyRecall(availability, current);
    }
    for (const item of found) {
      const card = document.createElement('article'); card.className = 'kb-hit';
      const heading = document.createElement('div'); heading.className = 'kb-hit-header';
      const ordinal = Number(item.citation_id.split(':').at(-1)) + 1;
      const position = item.combined_rank || item.display_rank || found.indexOf(item)+1;
      text(heading, 'strong', `${combined?'合并 ':''}#${position} · 片段 ${ordinal} · ${[...item.text].length} 字符`);
      text(heading, 'span', `${combined?'库内':''}融合分 ${item.score.toFixed(4)}`).title = '重排前的融合分，不能当作答案正确率';
      card.append(heading);
      text(card,'p',[item.library_name||currentCard()?.name,item.filename,'版本 '+item.document_id.slice(0,8),sourceLocation(item.location)].filter(Boolean).join(' / '),'kb-hit-location');
      const match = item.ranking;
      if (match) {
        const signals = [];
        if (match.keyword_rank) signals.push(`关键词第 ${match.keyword_rank}`);
        if (match.vector_rank) signals.push(`向量第 ${match.vector_rank}（余弦相似度 ${match.vector_similarity.toFixed(3)}）`);
        if (match.stock_context) signals.push('股票主体或关系');
        if(item.fused_rank)signals.push('库内融合第 '+item.fused_rank);
        if(Number.isFinite(item.normalized_score))signals.push('归一化分 '+item.normalized_score.toFixed(3));
        if(item.rerank_rank)signals.push(`${combined?'库内':''}重排第 ${item.rerank_rank}（${item.rerank_score.toFixed(3)}）`);
        if (signals.length) text(card, 'p', signals.join(' · '), 'hint');
        if(item.rerank_reasons?.length)text(card,'p','重排依据 · '+item.rerank_reasons.join(' / '),'hint');
      }
      const excerpt = document.createElement('details');
      const preview=text(excerpt, 'summary', [...item.text].slice(0,260).join('') + ([...item.text].length > 260 ? '…' : ''), 'source-text');
      highlightSource(preview,item.matched_terms);
      if (item.heading && item.heading !== item.text) text(card, 'p', item.heading, 'hint');
      highlightSource(text(excerpt, 'p', item.text, 'source-text'),item.matched_terms);
      parentContext(excerpt, item);
      const date = item.metadata?.document_date || '未知';
      text(excerpt, 'p', `文档日期 ${date} · ${sourceLocation(item.location)}`, 'hint');
      card.append(excerpt);
      text(card, 'p', KnowledgeTime.describe(item.metadata), 'hint');
      const tags = [...new Set(Object.keys(TAG_LABEL).flatMap(name => item.metadata?.[name] || []))].slice(0, 5);
      if (tags.length) text(card, 'p', tags.join(' · '), 'hint');
      for (const warning of item.warnings || []) text(card, 'p', warning, 'hint');
      const source = document.createElement('footer');
      text(source, 'span', [item.metadata?.report_type,item.metadata?.report_period].filter(Boolean).join(' · ')||item.document_format?.toUpperCase()||'');
      source.append(action('打开文档', () => item.library_id && item.library_id!==libraryId ?
        chooseLibrary(item.library_id,item.document_id,undefined,ordinal-1) : openDocuments(item.document_id,ordinal-1)));
      card.append(source); host.append(card);
    }
    for (const warning of data.warnings || []) text(host, 'p', warning, 'hint');
    window.DesktopLibrary?.searchRendered(host, data);
  }
  function searchFilters() {
    const body = {...recallOptions.read(),query: $('knowledge-query').value.trim(), limit: Number($('knowledge-limit').value), preset: $('knowledge-preset').value};
    const libraries=recallOptions.selection();
    if(libraries.length>1)body.libraries=libraries;
    for (const [name, id] of Object.entries(FILTER_FIELDS)) if (!$(id).disabled && $(id).value.trim()) body[name] = $(id).value.trim();
    const cutoff = cutoffTime();
    if (cutoff) body.cutoff_at = cutoff;
    if (profile) body.retrieval = retrievalMode();
    return body;
  }
  const ragButton = $('knowledge-rag-answer'), ragModel = $('knowledge-rag-model');
  function populateRagModels() {
    const previous = ragModel.value;
    const enabled = profiles.filter(item => item.enabled && !window.ModelDirectory?.readiness(item, 'knowledge_answer'));
    ragModel.replaceChildren(...enabled.map(item => new Option(item.name, item.id)));
    const preferred = enabled.find(item => item.id === previous) || enabled.find(item => item.id === settings?.default_model_id);
    if (preferred) ragModel.value = preferred.id;
    if (!enabled.length) ragModel.add(new Option('请先在模型服务中启用并测试模型', ''));
    $('knowledge-rag-hint').textContent = enabled.length
      ? '模型会收到本轮问题及命中的部分资料。请逐条核对回答中的引用。'
      : '本机 Ollama 需要通过带引用的知识问答测试。可先用「汇总证据」核对原文。';
  }
  function modelsChanged() {
    if ($('knowledge-rag-options').open) populateRagModels();
  }
  $('knowledge-rag-options').ontoggle = modelsChanged;
  function renderGenerated(data) {
    const result = data.rag, host = $('knowledge-answer-result');
    text(host, 'h3', '基于资料的回答');
    if(result.code==='MODEL_PROFILE_CHANGED'){
      text(host,'p','回答模型配置已变化。请刷新页面，核对模型和资料范围后重新授权。','note warn');
      return;
    }
    if (result.status !== 'answered') {
      text(host, 'p', result.status === 'failed' ? `生成失败（${result.code}）。可查看召回片段，检查模型后重试。`
        : result.message || '现有证据不足以回答。', 'note warn');
      return;
    }
    text(host, 'p', result.simulated ? `${result.model} · 模拟回答` : `${result.model} · 模型生成`, 'hint');
    const references = new Map(data.results.map(hit => [hit.citation_id, hit]));
    for (const section of result.sections) {
      const block = text(host, 'div', '', 'answer-edge');
      text(block, 'p', section.text, 'source-text');
      const links = text(block, 'div', '', 'actions');
      for (const id of section.citation_ids) {
        const source = references.get(id);
        if (!source) continue;
        const label = [source.library_name,source.filename].filter(Boolean).join(' / ') + ' · 片段 ' + (Number(id.split(':').at(-1)) + 1);
        citationToggle(block, links, label, [[id, source.library_id]]);
      }
    }
  }
  async function runRecall(kind = 'search') {
    (kind === 'rag' ? $('knowledge-rag-options') : jumpResults).after($('knowledge-search-status'));
    const issue=recallOptions.issue($('knowledge-limit').value,retrievalMode());
    if(issue){searchStatus(issue, true);return;}
    cutoffTime();
    if (!searchForm.reportValidity()) return;
    if (!$('knowledge-query').value.trim()) {
      $('knowledge-query').focus();
      return;
    }
    const answer = kind === 'answer', generated = kind === 'rag', answerButton = $('knowledge-answer');
    if (searchButton.disabled) return;
    const model = generated && profiles.find(item => item.enabled && item.id === ragModel.value);
    if (generated && !model) { searchStatus('请先在模型服务中启用回答模型。', true); return; }
    if (generated && !confirm(`本轮可向「${model.name}」发送问题与命中的资料片段。继续生成回答？`)) return;
    const trigger = generated ? ragButton : answer ? answerButton : searchButton;
    const previousFocus = document.activeElement;
    searchButton.disabled = answerButton.disabled = ragButton.disabled = true;
    const key = identity(), request = ++searchRequest, filters = searchFilters(), signature = JSON.stringify(filters);
    const current = () => key === identity() && request === searchRequest;
    const label = answer ? '汇总证据' : generated ? '检索并生成回答' : '检索';
    clearResults(`正在${label}…`);
    searchStatus(`正在${label}…`);
    window.DesktopLibrary?.searchLoading(label);
    try {
      const record = Boolean(profile) && kind === 'search';
      const body = generated ? {...filters, model_id: model.id, model_revision: model.config_revision, send_to_model: true}
        : record ? {...filters, record} : filters;
      const data = await kbApi('knowledge/' + kind, 'POST', body);
      if (current()) {
        if (signature === JSON.stringify(searchFilters())) {
          searchStatus('');
          if (answer) {
            clearResults('已汇总当前查询的证据。');
            renderAnswer($('knowledge-answer-result'), data);
          } else {
            renderRecall(data, () => current() && signature === JSON.stringify(searchFilters()));
            if (generated && ragModel.value === model.id) renderGenerated(data);
          }
          recallReady(kind,data.results?.length || 0,trigger,previousFocus);
        } else window.DesktopLibrary?.searchDiscarded();
      }
      // Updating encrypted history must not block a new query after the results appear.
      if (record && key === identity()) void loadHistory(1);
    } catch (error) {
      if (current()) {
        clearResults('读取失败。请核对检索条件和服务状态后重试。');
        searchStatus(`读取失败 · ${error.message}`, true);
        window.DesktopLibrary?.searchError(error.message);
      }
    } finally { searchButton.disabled = answerButton.disabled = ragButton.disabled = false; }
  }
  searchForm.onsubmit = safe(event => {
    event.preventDefault();
    return runRecall();
  });
  $('knowledge-answer').onclick = safe(() => runRecall('answer'));
  ragButton.onclick = safe(() => runRecall('rag'));
  $('knowledge-rebuild').onclick = safe(async () => {
    if($('knowledge-configs').querySelector('form[data-changed]')) {
      $('knowledge-verify-result').textContent='模型配置尚未保存，请先保存后再重建。';
      return;
    }
    if (!confirm('按已保存的配置重建索引？启用远程 Embedding 时会发送资料并可能计费，失败时保留旧索引。')) return;
    const button = $('knowledge-rebuild'); button.disabled = true;
    const key=identity();
    $('knowledge-verify-result').textContent='构建中 · 旧索引继续提供检索。';
    clearTimeout(indexTimer); indexTimer=setTimeout(safe(()=>loadIndexes()),450);
    try {
      await kbApi('knowledge/rebuild', 'POST', {});
      if(key===identity())$('knowledge-verify-result').textContent='索引重建完成。';
    } catch(error) {
      if(key===identity())$('knowledge-verify-result').textContent='重建未发布 · '+error.message;
    } finally {
      if(key===identity()){
        button.disabled=false;
        await Promise.all([loadActiveIndex(),loadIndexes(),loadLibraries()]);
      }
    }
  });
  return {init, load, reset, identityReset, scope: () => scope, taskScope: () => taskScopeField.value,
    taskLibraryName: () => [taskLibraryField.selectedOptions[0]?.textContent || LIBRARY_DEFAULTS.name,
      taskControls.selection().length>1?`共 ${taskControls.selection().length} 个库`:''].filter(Boolean).join(' · '),
    revokeRound, modelsChanged,
    restore, selection, selectionIssue, validateTaskSelection, evidence, renderEvidence, renderCitation, taskReference, outcomeText,
    sourceLocation, open:openDocuments, close(){leaveDocumentLink();closeDetail();}, openLinkedDocument, closeLinkedDocument,
    add:() => goCreate(true), processing: safe(() => openTab('processing'))};
};
