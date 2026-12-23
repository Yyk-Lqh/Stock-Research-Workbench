/* Run only against a disposable console fixture via gstack /browse. */
window.verifyKnowledgeImportFlow = async ({pausedWorker = false} = {}) => {
  if (location.hostname !== '127.0.0.1') throw Error('仅限隔离本机工作区');
  const wait = async (read, label) => {
    for (let i = 0; i < 250; i++) {
      const value = read();
      if (value) return value;
      await new Promise(resolve => setTimeout(resolve, 80));
    }
    throw Error(label);
  };
  const expect = (value, message) => { if (!value) throw Error(message); };
  const root = () => document.querySelector('.knowledge-create-main');
  const buttons = (name, scope = root()) => [...scope.querySelectorAll('button')].filter(button =>
    button.textContent.trim() === name && !button.disabled && button.getClientRects().length);
  const click = async (name, scope) => (await wait(() => buttons(name,scope)[0],name)).click();
  const input = (name,scope = root()) => [...scope.querySelectorAll('label')].find(field =>
    field.querySelector('span')?.textContent === name)?.querySelector('input, textarea');
  const fill = (control,value) => {
    expect(control,'缺少输入控件');
    control.value = value; control.dispatchEvent(new Event('input',{bubbles:true}));
  };
  const choose = files => {
    const input = document.querySelector('#knowledge-create-file');
    const data = new DataTransfer();
    for (const file of files) data.items.add(file);
    input.files = data.files;
    input.dispatchEvent(new Event('change',{bubbles:true}));
  };
  await wait(() => window.KnowledgeUI && history.state?.analysisMode,'加载控制台');
  ConsoleNavigation.navigate('knowledge');
  if (root()?.getClientRects().length && buttons('← 返回知识库').length) await click('← 返回知识库');
  const landing = document.querySelector('#knowledge-create-landing');
  await wait(() => landing?.getClientRects().length,'打开知识库目录');
  const name = '导入向导回归 '+crypto.randomUUID().slice(-8);
  const add = document.querySelector('#knowledge-documents-add');
  const original = window.fetch;
  const optionsRead = [];
  let library, allowDefault;
  const firstRequest = new Promise(resolve=>{allowDefault=resolve;});
  try {
    window.fetch = async (url,options) => {
      const response = await original.call(window,url,options);
      if (String(url).endsWith('/import/options')) {
        optionsRead.push(new Headers(options.headers).get('X-Knowledge-Library') || 'default');
        if (optionsRead.length===1) await firstRequest;
      }
      return response;
    };
    landing.click();
    await wait(() => input('知识库名称')&&optionsRead.length,'延迟默认库规则');
    fill(input('知识库名称'),name);
    await click('创建空知识库');
    await wait(() => add?.getClientRects().length,'打开文档列表');
    library = (await api('knowledge/libraries')).items.find(item=>item.name===name);
    add.click();
    await wait(() => optionsRead.includes(library.id),'新库应有独立规则请求');
    allowDefault();
    await click('← 返回知识库');
    const reopen = await wait(() => [...document.querySelectorAll('[data-library-id]')].find(button =>
      button.dataset.libraryId===library.id&&button.getClientRects().length),'空库重新进入');
    reopen.click();
    await wait(() => add?.getClientRects().length,'重新打开文档列表');
  } finally { allowDefault();window.fetch=original; }
  let releaseRules;
  const reentry = new Promise(resolve=>{releaseRules=resolve;});
  window.fetch = async (url,...args) => {
    const response = await original.call(window,url,...args);
    if (String(url).endsWith('/import/options')) await reentry;
    return response;
  };
  try {
    add.click();
    await wait(() => document.querySelector('#knowledge-create-file'),'加载选择器');
    expect(root().textContent.includes(name),'重进空库后目标错误');
    choose([new File(['FastPreviewMarker 在设置返回前点击预览。'],'快速打开.txt')]);
    await click('查看分段预览');
    releaseRules();
    await wait(()=>root().querySelector('.knowledge-segment-results')?.textContent.includes('FastPreviewMarker'),
      '迟到的设置覆盖了当前文件预览');
    await click('返回数据源');
  } finally {releaseRules();window.fetch=original;}
  expect(root().querySelectorAll('.knowledge-steps li').length===6,'导入步骤不完整');
  const context = {...AnalysisMode.capture(),knowledgeScope:KnowledgeUI.scope(),knowledgeLibrary:library.id};
  const get = path => api('knowledge/'+path,'GET',undefined,undefined,context);
  const options = await get('import/options');
  expect(!options.embedding_external,'此验收仅使用本机模型');
  const source = '星簇新材股份有限公司 2025年年度报告\n证券代码：603432.SH\n营业收入为 108 万元，同比增长 16%。\n';
  const sample = () => new File([source],'财报导入试验.txt',{type:'text/plain'});
  choose([sample(),sample(),new File(['x'],'格式错误.exe')]);
  await wait(() => root().querySelector('.knowledge-segment-index')?.textContent.includes('Top K'),'读取本库规则');
  const mode = () => root().querySelector('[value="financial"]');
  mode().click(); fill(input('分段最大长度（字符）'),'480');
  fill(input('相邻分段重叠（字符）'),'241');
  expect(!root().querySelector('form').checkValidity(),'过大的重叠值应被拒绝');
  fill(input('相邻分段重叠（字符）'),'12');
  const cards = [...root().querySelectorAll('.kb-import-file')];
  expect(cards.length===2,'无效文件进入了导入候选');
  for (const card of cards) {
    fill(input('公司全称',card),'星簇新材股份有限公司');
    fill(input('行业分类',card),'新材料、制造业');
    fill(input('报告类型',card),'年度报告');
    fill(input('财报所属期间',card),'2025FY');
    fill(input('股票代码',card),'60343');
    expect(!root().querySelector('form').checkValidity(),'股票代码校验失效');
    fill(input('股票代码',card),'603432.sh');
    fill(input('资料可用日期',card),'2026-01-03');
  }
  let release, requested = false, returned = false;
  const delayed = new Promise(resolve=>{ release=resolve; });
  try {
    window.fetch = async (url,...args) => {
      const response = await original.call(window,url,...args);
      if (String(url).endsWith('/import/segments')) {
        requested = true; await delayed; returned = true;
      }
      return response;
    };
    await click('查看分段预览');
    await wait(()=>requested,'分段预览请求');
    fill(input('相邻分段重叠（字符）'),'14');
    release();
    await wait(()=>returned,'释放前一个预览');
    await new Promise(resolve=>setTimeout(resolve,100));
    expect(!root().querySelector('.knowledge-segment-results article'),'过期分段覆盖了新规则');
  } finally { release(); window.fetch=original; }

  await click('查看分段预览');
  const hints = await wait(()=>root().querySelector('.kb-import-suggestions'),'财报原文提示');
  hints.open=true; hints.querySelector('button').click();
  expect(root().querySelector('.source-text mark')?.textContent,'财报提示未定位到原文');
  await click('保存为本库默认');
  await wait(()=>root().textContent.includes('已保存为本库默认规则'),'持久化分段规则');
  const saved=await get('import/options');
  expect(saved.chunk_size===480&&saved.segmentation.mode==='financial'&&saved.segmentation.overlap===14,'分段规则与存储不一致');
  await click('核对导入清单');
  expect(root().querySelector('[aria-current=step]')?.dataset.phase==='5','未到确认步骤');
  expect(root().querySelector('.kb-import-confirm').textContent.includes('2026-01-03'),'确认清单未显示实际可用日期');
  expect(!(await get('documents')).total,'提交前写入了资料');
  await click('开始导入');
  await wait(()=>root().textContent.includes('重复资料'),'缺少重复文件回执');
  expect(root().textContent.includes('文件格式不支持'),'混合批次未列明错误');
  if (pausedWorker) {
    await wait(()=>root().textContent.includes('当前入库进程离线'),'未显示进程离线');
    await click('取消任务');
    await wait(()=>root().textContent.includes('已取消'),'取消回执');
    await click('重试处理');
    await wait(()=>root().textContent.includes('等待处理'),'等待重试');
  } else {
    await wait(()=>root().textContent.includes('2 / 3 项可检索'),'重复回执与真实进度');
  }
  const docs=await get('documents');
  expect(docs.total===1,'同批相同版本重复入库');
  const {metadata}=docs.items[0];
  expect(metadata.report_period==='2025FY'&&metadata.report_type==='年度报告'&&metadata.stock_codes[0]==='603432.SH'&&
    metadata.industries.join('、')==='新材料、制造业'&&metadata.available_date==='2026-01-03','财务元数据未保存');
  await click('继续添加资料');
  choose([sample()]);
  await wait(()=>mode()?.checked,'新批次没有复用分段规则');
  fill(input('分段最大长度（字符）'),'700');
  await click('重置分段规则');
  expect(input('分段最大长度（字符）').value==='480','重置未采用已保存规则');
  return {steps:6,documents:docs.total,duplicates:1,invalid:1,pausedWorker,library:name,delayedDefault:true,fastPreview:true};
};
