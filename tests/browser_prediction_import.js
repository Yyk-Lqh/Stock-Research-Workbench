/* Use gstack with the disposable console fixture and its Mock analysis model. */
(async () => {
  const byId = id => document.getElementById(id);
  const fetchNormally = window.fetch;
  const createUrl = URL.createObjectURL;
  const clickNormally = HTMLAnchorElement.prototype.click;
  const noticeText = () => byId('notice').textContent;
  const checks = {};
  const wait = async (condition, label) => {
    for (let attempt = 0; attempt < 150; attempt++) {
      const value = condition();
      if (value) return value;
      await new Promise(resolve => setTimeout(resolve, 100));
    }
    throw new Error('等待超时 · ' + label);
  };
  const assertion = (value, message) => { if (!value) throw new Error(message); };
  window.predictionImportQA = {stage: 'starting'};
  try {
    await wait(() => history.state?.analysisMode && memoryKey && consoleConfigState === 'ready', '控制台初始化');
    assertion(profiles.every(profile => profile.provider === 'mock'), '验收仅使用 Mock 模型');
    const model = profiles[0] || await api('models', 'POST', {provider:'mock', name:'预测导入验收'});
    await api('settings', 'PUT', {...settings, default_model_id:model.id});
    await refresh();
    document.querySelector('#rail-modes [data-desktop-mode="hall"]').click();
    const prior = byId('conversation-id').value;
    byId('new-analysis').click();
    // select() assigns the new ID before it finishes restoring the conversation draft.
    await wait(() => byId('conversation-id').value && byId('conversation-id').value !== prior &&
      !byId('new-analysis').disabled && !byId('task-form').inert, '独立会话草稿就绪');
    AnalysisInput.open('input');
    byId('conversation-message').value = '核对交付模型的预测值、单位和证据。';
    byId('conversation-message').dispatchEvent(new Event('input', {bubbles:true}));

    const source = sessionStorage.getItem('prediction-import-fixture') || JSON.stringify({
      schema_version:'1', prediction_id:'forecast-import-example', subject:'DEMO.SZ',
      generated_at:new Date(Date.now()-5000).toISOString(), valid_until:new Date(Date.now()+3600000).toISOString(),
      horizon:{value:30,unit:'calendar_days'}, value:.27, value_unit:'下月收益截面排名前30%的模型概率',
      confidence:null, model_version:'forecast-import-model', synthetic:true, metrics:{feature_date_yyyymmdd:20261030}
    });
    const prediction = JSON.parse(source);
    const upload = byId('prediction-import');
    function select(contents) {
      byId('notice').hidden = true;
      const files = new DataTransfer();
      files.items.add(new File([contents], 'forecast.json', {type:'application/json'}));
      upload.files = files.files;
      upload.dispatchEvent(new Event('change', {bubbles:true}));
    }
    async function choose(contents) {
      select(contents);
      await wait(() => !byId('notice').hidden && !upload.value, '预测导入回执');
    }
    const draft = JSON.stringify({context:{subject:prediction.subject, facts:[]}, note:'保留未提交草稿'});
    byId('task-data').value = draft;
    const invalid = {...prediction};
    delete invalid.value_unit;
    await choose(JSON.stringify(invalid));
    checks.invalidNotice = noticeText();
    checks.invalidPreservedDraft = byId('task-data').value === draft;
    assertion(checks.invalidPreservedDraft && checks.invalidNotice.includes('value_unit'), '缺少单位时未保留草稿或未解释原因');
    const duplicate = '{"prediction_id":"duplicate",' + JSON.stringify(prediction).slice(1);
    await choose(duplicate);
    assertion(noticeText().includes('重复') && byId('task-data').value === draft, '重复字段覆盖了草稿');

    byId('task-data').value = JSON.stringify({prediction, context:{subject:prediction.subject, facts:42}});
    let release;
    let validationRequests = 0;
    window.fetch = async (path, ...options) => {
      const response = await fetchNormally(path, ...options);
      if (path === '/api/predictions/validate' && ++validationRequests === 1) {
        await new Promise(resolve => { release = resolve; });
      }
      return response;
    };
    select(JSON.stringify({...prediction, prediction_id:'older-file'}));
    await wait(() => release, '延迟先选文件的校验回执');
    await choose(source);
    release();
    window.fetch = fetchNormally;
    await new Promise(resolve => setTimeout(resolve, 100));
    const imported = JSON.parse(byId('task-data').value).prediction;
    assertion(imported.prediction_id === prediction.prediction_id && imported.value === prediction.value &&
      imported.value_unit === prediction.value_unit && imported.metrics.feature_date_yyyymmdd === prediction.metrics.feature_date_yyyymmdd,
      '导入改变了预测核心字段');
    assertion(JSON.parse(byId('task-data').value).context === null, '导入保留了格式错误的旧事实');
    checks.latestImportPreserved = true;
    assertion(byId('numeric-prediction').textContent.includes(prediction.value_unit) && !byId('numeric-prediction').hidden,
      '数值预测未在表单显示');
    assertion(!byId('task-notify').checked, '导入不应开启通知');
    byId('analysis-send').click();
    const task = await wait(() => {
      const value = Workbench.result();
      assertion(value?.status.state !== 'failed', value?.metadata?.error?.message || '分析失败');
      return value?.status.state === 'completed' && value;
    }, '完成实际任务');
    const saved = task.artifacts[0].parts[0].data.analysis.prediction;
    assertion(saved.prediction_id === prediction.prediction_id && saved.model_version === prediction.model_version &&
      saved.value === prediction.value && saved.value_unit === prediction.value_unit && saved.synthetic,
      '报告未保留上游预测身份和口径');
    checks.taskId = task.id;
    checks.modelVersion = saved.model_version;
    checks.predictionId = saved.prediction_id;

    AnalysisInput.open('report');
    const button = await wait(() => [...byId('inspector-actions').querySelectorAll('button')]
      .find(el => el.textContent === '下载 HTML 报告' && el.checkVisibility()), '报告下载入口');
    const reportPath = '/api/tasks/' + task.id + '/report';
    let reads = 0, downloaded;
    const blobs = new Map();
    window.fetch = (path, ...options) => {
      if (path === reportPath && ++reads === 1) {
        return Promise.resolve(new Response('<p>unavailable</p>', {status:502, headers:{'Content-Type':'text/html'}}));
      }
      return fetchNormally(path, ...options);
    };
    URL.createObjectURL = blob => {
      const url = createUrl.call(URL, blob);
      blobs.set(url, blob);
      return url;
    };
    HTMLAnchorElement.prototype.click = function () {
      if (this.download && blobs.has(this.href)) downloaded = {file:this.download, blob:blobs.get(this.href)};
      else return clickNormally.call(this);
    };
    button.click();
    await wait(() => !button.disabled && !byId('notice').hidden && reads === 1, '502 下载回执');
    checks.downloadNotice = noticeText();
    assertion(!downloaded, '502 响应产生了文件');
    button.click();
    await wait(() => downloaded, '重试下载报告');
    const html = await downloaded.blob.text();
    assertion(downloaded.file === 'analysis-' + task.id + '.html' && html.includes(prediction.value_unit) &&
      html.includes(prediction.model_version), '重试后下载的报告缺少预测口径');
    checks.reportBytes = downloaded.blob.size;
    checks.downloadRequests = reads;
    const passed = checks.invalidPreservedDraft && checks.invalidNotice.includes('value_unit') &&
      checks.downloadNotice.includes('HTTP 502') && reads === 2;
    window.predictionImportQA = {stage:passed ? 'passed' : 'failed', ...checks};
  } catch (error) {
    window.predictionImportQA = {stage:'failed', error:error.stack, ...checks};
  } finally {
    window.fetch = fetchNormally;
    URL.createObjectURL = createUrl;
    HTMLAnchorElement.prototype.click = clickNormally;
  }
})();
