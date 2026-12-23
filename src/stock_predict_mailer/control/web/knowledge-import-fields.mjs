/* Shared input and preview state. Raw previews stay in the current DOM only. */
export const modes = [
  ['general','通用分段','按结构、分隔符和长度切分。'],
  ['parent_child','父子分段','检索子块，展开父块查看上下文。'],
  ['heading','标题层级','按章节保留标题路径，长章节继续切分。'],
  ['financial','财报与公告','保留报表结构，提示原文里的期间、指标和单位。'],
  ['qa','问答对','合并相邻的“问”和“答”，也支持 Q 和 A。未配对的问题仅供查阅。']
];

export function ruleDefaults(size) {
  return {mode:'general', separator:'', overlap:Math.min(160, Math.floor(size / 10)),
    normalize_space:false, remove_contacts:false, parent_size:3200, parent_separator:'\n\n'};
}

export function availabilityLabel(item) {
  if (item.preview) return item.fetchedAt ? '抓取于 ' + item.fetchedAt : '按来源抓取时间入库';
  const {published,available} = item.timing || {};
  if (!published && !available) return item.metadata.available_date ? '可用日期 ' + item.metadata.available_date + '（仅日期）' : '待填写可用日期';
  if (!published || !available) return '请补全发布与可用时刻';
  return '可用 ' + available.replace('T',' ') + '（北京时间）';
}

export function validateStocks(tags) {
  return tags.every(value => /^\d{6}(?:\.(SH|SZ|BJ))?$/i.test(value));
}

const hintNames = {report_type:'报告类型',period:'期间',published:'披露',company:'公司',stock_code:'证券代码',
  metric:'指标',change:'变动',unit:'单位'};

export function reviewedSpan(content, hint) {
  const chars = [...content];
  const {start, end} = hint;
  if (!Number.isInteger(start) || !Number.isInteger(end) || start < 0 || end <= start || end > chars.length) return null;
  const quote = chars.slice(start,end).join('');
  return quote === hint.text ? [chars.slice(0,start).join(''),quote,chars.slice(end).join('')] : null;
}

function showSourceDetails(card, chunk, {text,button,mk}) {
  if(chunk.qa)text(card,'small',chunk.question_only?'仅提问，不参与检索':
    '提问 · '+KnowledgeUI.sourceLocation(chunk.qa.question)+'　回答 · '+KnowledgeUI.sourceLocation(chunk.qa.answer),'hint');
  if (chunk.field_names?.length) text(card,'small','字段 · '+chunk.field_names.join('、'),'hint');
  for (const item of chunk.source_timing || []) {
    text(card,'small',[item.text,KnowledgeUI.sourceLocation(item.location)].filter(Boolean).join(' · '),'hint');
  }
  if (chunk.original && chunk.original !== chunk.text) {
    const source = text(card,'details','');
    text(source,'summary','清洗前原文');
    text(source,'p',chunk.original,'source-text');
  }
  if (!chunk.financial_hints?.length) return;
  const details = text(card,'details','','kb-import-suggestions');
  text(details,'summary','财报原文提示 · '+chunk.financial_hints.length+' 项');
  text(details,'p','选择一项查看原文位置。请核对后手动填写，系统不自动写入。','hint');
  const list = text(details,'div','','actions');
  const excerpt = card.querySelector(':scope > .source-text');
  for (const item of chunk.financial_hints) {
    const parts = reviewedSpan(chunk.text,item);
    if (!parts) continue;
    const action = button((hintNames[item.kind] || '原文')+' · '+item.text,()=>{
      const mark = mk('mark'); mark.textContent = parts[1];
      excerpt.replaceChildren(parts[0],mark,parts[2]);
      mark.scrollIntoView({block:'nearest'});
      for (const control of list.querySelectorAll('button')) control.setAttribute('aria-pressed',String(control===action));
    });
    action.setAttribute('aria-pressed','false'); list.append(action);
  }
}

function metadataCard(container, item, ui, changed) {
  const {mk, text, label, topicTags, companyLabels, invalidLabels} = ui;
  const box = mk('section', 'kb-import-file');
  container.append(box);
  text(box, 'h4', item.name);
  if (item.sameName) text(box, 'p', '本批存在同名资料，请核对版本。', 'hint');
  const tags = (host, key, title, hint, type='input') => {
    const field = mk(type); field.maxLength = 4100;
    if (type === 'textarea') field.rows = 2;
    field.value = item[key] || '';
    field.placeholder = hint;
    label(host, title, field);
    const sync = () => {
      item[key] = field.value;
      const values = (key === 'companyTags' ? companyLabels : topicTags)(field.value);
      field.setCustomValidity(invalidLabels(values) ? '最多 40 个标签，每个不超过 100 个字符。' :
        key === 'stockCodes' && !validateStocks(values) ? '请填写六位股票代码，可加 .SH、.SZ 或 .BJ。' : '');
    };
    sync();
    field.oninput = sync;
  };
  tags(box, 'companyTags', '公司全称', '一行一个，也可用顿号分隔', 'textarea');
  if (item.preview) {
    text(box, 'p', availabilityLabel(item) + '。来源快照有效期为 30 分钟，到期需重新读取。', 'hint');
  } else {
    const dates = mk('div','knowledge-segment-fields'); box.append(dates);
    const date = (title, key) => {
      const input = label(dates, title, mk('input'));
      input.type = 'date'; input.max = '9999-12-31'; input.value = item.metadata[key] || '';
      input.oninput = () => {
        if (input.value) item.metadata[key] = input.value;
        else delete item.metadata[key];
      };
      return input;
    };
    const documentDay = date('文档日期（可选）', 'document_date');
    const availableDay = date('资料可用日期', 'available_date');
    availableDay.required = true;
    text(box,'p','请核对实际获得资料的日期。仅知道日期时，资料不用于同日的历史时点分析。','hint');
    const reflectTime = () => {
      const precise = !!(item.timing?.published || item.timing?.available);
      documentDay.disabled = availableDay.disabled = precise;
      dates.hidden = precise;
    };
    KnowledgeTime.fields(box, item, label, () => { reflectTime(); changed(); });
    dates.addEventListener('input', () => box.querySelector('.kb-publication').dispatchEvent(new Event('input')));
    reflectTime();
  }
  const detail = mk('details','kb-import-finance'); box.append(detail);
  text(detail,'summary','行业、股票代码与报告期（可选）');
  const fields = mk('div','knowledge-segment-fields'); detail.append(fields);
  tags(fields, 'industryTags', '行业分类', '多个行业用逗号分隔');
  tags(fields, 'stockCodes', '股票代码', '六位代码，多个用逗号分隔');
  for (const [key,title,example] of [['reportType','报告类型','例如 年度报告'],['reportPeriod','财报所属期间','例如 2025Q3']]) {
    const input = label(fields,title,mk('input'));
    input.maxLength = 80; input.value = item[key] || ''; input.placeholder = example;
    input.oninput = () => { item[key] = input.value; };
  }
  detail.addEventListener('invalid', () => { detail.open = true; }, true);
  return detail;
}

export function mount(draft, entry, main, ui) {
  const {mk, text, label, button, submit, fileData, topicTags, invalidLabels,
         call, persist, refreshView, same, renderIndexStatus, listItems, expired, step} = ui;
  const layout = mk('div', 'knowledge-segment-layout'); main.append(layout);
  const form = mk('form', 'knowledge-segment-form'), side = mk('section', 'knowledge-segment-preview');
  const reviewColumn = mk('div', 'kb-import-review');
  form.id = 'knowledge-segment-form';
  side.setAttribute('aria-label', '分段预览'); layout.append(form, reviewColumn); reviewColumn.append(side);
  form.dataset.importPhase = 3; side.dataset.importPhase = 4;
  text(form,'h2','分段与标签');

  const group = (legend, hint) => {
    const box = mk('fieldset', 'knowledge-segment-group'); form.append(box);
    text(box, 'legend', legend);
    if (hint) text(box, 'p', hint, 'hint');
    return box;
  };
  const split = group('分段规则', '保留文件的来源定位。结构化表格按原有行和字段处理。');
  const choices = mk('div', 'knowledge-segment-modes'); split.append(choices);
  for (const [value, title, help] of modes) {
    const card = mk('label', 'knowledge-segment-mode'); choices.append(card);
    const radio = mk('input'); radio.type = 'radio'; radio.name = 'segment-mode'; radio.value = value;
    card.append(radio);
    const caption = text(card, 'span', '');
    text(caption, 'strong', title); text(caption, 'small', help);
  }
  const parent = mk('div', 'knowledge-segment-fields'); split.append(parent);
  const children = mk('div', 'knowledge-segment-fields'); split.append(children);
  const limit = (host, title, min, max) => {
    const field = mk('input'); field.type = 'number'; field.min = min; field.max = max; field.required = true;
    return label(host, title, field);
  };
  const separatorOptions = mk('datalist'); separatorOptions.id = 'knowledge-separators';
  form.append(separatorOptions);
  for (const [value, caption] of [['\\n','换行'],['\\n\\n','空行'],['。','句号'],['；','分号']])
    separatorOptions.append(new Option(caption, value));
  const separator = (host, title) => {
    const field = mk('input'); field.maxLength = 48;
    field.setAttribute('list', separatorOptions.id);
    field.placeholder = '留空自动 · \\n 表示换行';
    return label(host, title, field);
  };
  const decodeSeparator = field => field.value.replaceAll('\\n','\n').replaceAll('\\t','\t');
  const encodeSeparator = value => value.replaceAll('\n','\\n').replaceAll('\t','\\t');
  const parentSeparator = separator(parent, '父块分隔符');
  const parentSize = limit(parent, '父块最大长度（字符）', 400, 4000);
  const childSeparator = separator(children, '分段分隔符');
  const size = limit(children, '分段最大长度（字符）', 400, 4000);
  const overlap = limit(children, '相邻分段重叠（字符）', 0, 400);
  const cleaning = group('文本清洗');
  const check = title => {
    const input = mk('input'); input.type = 'checkbox';
    const field = text(cleaning, 'label', '', 'check');
    field.append(input, document.createTextNode(title));
    return input;
  };
  const whitespace = check('将连续空白折叠为单个空格');
  const contacts = check('从检索文本移除网址和电子邮件地址');
  const tagsBox = group('主题标签', '标签随本批资料保存，可在召回测试中筛选。');
  const topics = mk('input'); topics.maxLength = 1000; topics.placeholder = '例如：财报、供应链';
  label(tagsBox, '主题标签（可选，逗号分隔）', topics);
  const tagList = text(tagsBox, 'p', '', 'knowledge-segment-tags hint');
  const candidates = entry.items.filter(item => item.status === 'candidate');
  const companiesBox = group('公司标签', '逐份核对资料。仅保存你填写的标签，资料可用时间决定何时可以检索。');
  companiesBox.dataset.importPhase = 4;
  const finance = candidates.map(item => metadataCard(companiesBox, item, ui, metadataChanged));

  text(side, 'h3', '分段预览');
  const fileSelect = mk('select'); label(side, '预览来源', fileSelect);
  for (const item of candidates) fileSelect.add(new Option(item.name, item.key));
  fileSelect.value = candidates.some(item => item.key === entry.previewKey) ? entry.previewKey : candidates[0]?.key || '';
  fileSelect.disabled = candidates.length < 2;
  const status = text(side, 'p', '', 'hint'); status.setAttribute('role', 'status');
  const result = mk('div', 'knowledge-segment-results'); side.append(result);
  if (entry.items.some(item => item.status !== 'candidate')) {
    const issues = mk('details'); side.append(issues);
    text(issues, 'summary', '查看其他资料状态');
    listItems(draft, entry, issues, entry.items.filter(item => item.status !== 'candidate'));
  }

  const confirmation = mk('section','kb-import-confirm'); reviewColumn.append(confirmation);
  confirmation.dataset.importPhase = 5;
  text(confirmation,'h2','确认导入与索引');
  const plan = text(confirmation,'p','','hint');
  const checks = mk('div','kb-import-checks'); confirmation.append(checks);
  const index = mk('div', 'knowledge-segment-index');
  confirmation.append(index); renderIndexStatus(index, draft);
  const actions = mk('div','actions knowledge-segment-actions'); confirmation.append(actions);
  const back = button('返回数据源', () => { entry.step = 1; refreshView(draft, entry); });
  const previewButton = button('查看分段预览', renderPreview);
  const previewActions = mk('div','actions'); side.insertBefore(previewActions,status);
  const review = button('核对导入清单', () => {
    if (!form.reportValidity()) return;
    step(5); confirmation.tabIndex = -1; confirmation.focus({preventScroll:true});
    confirmation.scrollIntoView({block:'nearest'});
  });
  previewActions.append(previewButton,review);
  const ruleActions = mk('div','actions');split.append(ruleActions);
  const reset = button('重置分段规则', () => {
    entry.size = draft.rules?.chunk_size || 1600;
    entry.segmentation = draft.rules?.segmentation || null;
    entry.edited = false;
    loadFields(); captureRules(); invalidate(true);
    saved.textContent = '已恢复默认分段规则。已填写的资料信息保留。';
  });
  const save = button('保存为本库默认', saveRules);
  ruleActions.append(reset);
  if (draft.target) ruleActions.append(save);
  const saved = text(split,'p',draft.target ? '保存规则仅影响以后的导入。已发布的资料保持原样。'
    : '新建知识库后，可在下次导入时保存本库默认规则。','hint');
  saved.setAttribute('role','status');
  const start = mk('button', 'btn primary'); start.type = 'submit'; start.textContent = '开始导入';
  start.setAttribute('form', form.id);
  actions.append(back, button('修改分段规则', () => {
    step(3); form.querySelector('[name=segment-mode]:checked').focus();
  }), start);
  start.disabled = candidates.length === 0;

  let revision = 0;
  const inspections = new Map();
  const selected = () => candidates.find(item => item.key === fileSelect.value);
  const available = item => item?.preview || item?.file?.size <= (draft.rules?.preview_max_bytes || 512 * 1024);
  function loadFields() {
    const value = {...ruleDefaults(entry.size), ...entry.segmentation};
    form.elements['segment-mode'].value = value.mode;
    size.value = entry.size; overlap.value = value.overlap; childSeparator.value = encodeSeparator(value.separator);
    parentSize.value = value.parent_size; parentSeparator.value = encodeSeparator(value.parent_separator);
    whitespace.checked = value.normalize_space; contacts.checked = value.remove_contacts;
    topics.value = entry.topicTags || '';
    parent.hidden = value.mode !== 'parent_child'; parentSize.disabled = parentSeparator.disabled = parent.hidden;
    for (const detail of finance) detail.open = value.mode === 'financial';
    setBounds();
    updateTags();
  }
  function updateTags() {
    const tags = topicTags(topics.value);
    tagList.textContent = tags.join(' · ');
    topics.setCustomValidity(invalidLabels(tags) ? '最多 40 个主题，每个不超过 100 个字符。' : '');
  }
  function updateReview() {
    const mode = modes.find(([key]) => key === form.elements['segment-mode'].value);
    const skipped = entry.items.length - candidates.length;
    plan.textContent = [candidates.length + ' 份待导入', skipped ? skipped + ' 份不在本次提交范围内' : '',
      mode?.[1], size.value ? '每段最多 ' + size.value + ' 字符' : '待填写分段长度',
      '已预览 ' + inspections.size + ' / ' + candidates.length + ' 份'].filter(Boolean).join(' · ');
    checks.replaceChildren();
    for (const item of candidates) {
      const line = mk('div'); checks.append(line);
      text(line,'strong',item.name);
      const labels = [availabilityLabel(item),item.companyTags,item.reportType,item.reportPeriod,item.stockCodes,item.industryTags,
        inspections.get(item.key) || (available(item)?'未预览':'超出预览上限')];
      text(line,'span',labels.filter(Boolean).join(' · '),'hint');
    }
  }
  function metadataChanged() {
    updateReview(); persist(draft);
  }
  function setBounds() {
    overlap.max = Math.min(400, Math.floor(size.valueAsNumber / 2) || 0);
    parentSize.min = Math.max(400, size.valueAsNumber || 0);
  }
  function captureRules() {
    const mode = form.elements['segment-mode'].value;
    parent.hidden = mode !== 'parent_child'; parentSize.disabled = parentSeparator.disabled = parent.hidden;
    setBounds();
    const boundary = decodeSeparator(childSeparator), parentBoundary = decodeSeparator(parentSeparator);
    childSeparator.setCustomValidity([...boundary].length > 24 ? '分隔符最多 24 个字符' : '');
    parentSeparator.setCustomValidity([...parentBoundary].length > 24 ? '分隔符最多 24 个字符' : '');
    entry.size = size.valueAsNumber || '';
    entry.segmentation = {mode, separator:boundary, overlap:overlap.valueAsNumber,
      parent_size:parentSize.valueAsNumber || 3200, parent_separator:parentBoundary,
      normalize_space:whitespace.checked, remove_contacts:contacts.checked};
    entry.topicTags = topics.value;
    updateTags();
  }
  function invalidate(rulesChanged=false) {
    revision++; result.replaceChildren();
    if (rulesChanged) inspections.clear();
    previewButton.disabled = !available(selected());
    status.textContent = !selected() ? '暂无可预览的资料。' : previewButton.disabled
      ? '此文件超过 512 KiB，入库后可查看实际分段。' : rulesChanged
        ? '规则已修改。上一次预览已清除，请重新预览。' : '按当前规则试跑所选资料。预览不建索引。';
    start.disabled = !candidates.length;
    metadataChanged();
  }
  form.oninput = event => {
    if (companiesBox.contains(event.target)) return metadataChanged();
    captureRules();
    if (event.target === topics) return metadataChanged();
    entry.edited = true;
    if (event.target.value === 'financial') for (const detail of finance) detail.open = true;
    saved.textContent = '本次规则尚未保存为默认。入库后修改规则需要重新处理该资料。';
    invalidate(true);
  };
  fileSelect.onchange = () => { entry.previewKey = fileSelect.value; invalidate(); };
  async function rulesReady(item) {
    if (draft.reading && !entry.edited) await draft.reading;
    return form.isConnected && same(draft,entry) && entry.step === 2 && selected() === item;
  }
  form.onsubmit = async event => {
    event.preventDefault();
    if (!await rulesReady(selected())) return;
    captureRules();
    if (!start.disabled && form.reportValidity()) submit(draft, entry);
  };

  async function saveRules() {
    captureRules();
    if (![size,overlap,childSeparator,parentSize,parentSeparator].every(field => field.reportValidity())) return;
    const current = JSON.stringify(entry.segmentation), sizeAtSave = entry.size;
    save.disabled = true; saved.textContent = '正在保存本库规则…';
    try {
      const value = await call(draft,'import/rules','PUT',{chunk_size:entry.size,segmentation:entry.segmentation});
      draft.rules = {...draft.rules, ...value};
      if (current === JSON.stringify(entry.segmentation) && entry.size === sizeAtSave) {
        entry.edited = false;
        saved.textContent = '已保存为本库默认规则，下一批资料可复用。';
      } else saved.textContent = '已保存提交时的规则，后续修改只用于本次导入。';
      persist(draft);
    } catch (error) {
      saved.textContent = '规则未保存。' + error.message;
    } finally { save.disabled = false; }
  }

  async function renderPreview() {
    if (!await rulesReady(selected()) || !form.reportValidity()) return;
    captureRules(); step(4);
    const item = selected(), request = ++revision;
    const options = {chunk_size:entry.size, segmentation:entry.segmentation, detailed:true};
    previewButton.disabled = start.disabled = true; status.textContent = '正在解析并切分…'; result.replaceChildren();
    inspections.delete(item.key); updateReview();
    if (matchMedia('(max-width: 900px)').matches) side.scrollIntoView({block:'start'});
    const currentRequest = () => request === revision && form.isConnected && same(draft, entry) && entry.step === 2;
    try {
      const body = item.preview ? {id:item.preview} : {filename:item.name, data:await fileData(item.file)};
      if (!currentRequest()) return;
      const library = draft.target || (item.preview ? draft.library : 'default');
      const data = await call(draft, 'import/segments', 'POST', {...body, ...options}, library);
      if (!currentRequest()) return;
      status.textContent = data.count ? '共 ' + data.count + ' 段 · ' + data.characters + ' 字符 · 约 ' +
        data.estimated_tokens + ' tokens（含重叠）' + (data.items.length < data.count
        ? ' · 显示前 ' + data.items.length + ' 段' : '') : '当前规则未生成可索引的分段。';
      if (data.count) inspections.set(item.key,data.count+' 段');
      updateReview();
      for (const [index, chunk] of data.items.entries()) {
        const card = mk('article','knowledge-segment-result'); result.append(card);
        text(card,'strong','分段 ' + (index + 1) + ' · ' + [...chunk.text].length + ' 字符');
        text(card,'small',[chunk.heading,KnowledgeUI.sourceLocation(chunk.location),
          chunk.estimated_tokens && '约 ' + chunk.estimated_tokens + ' tokens'].filter(Boolean).join(' · '),'hint');
        text(card,'p',chunk.text,'source-text');
        if (chunk.parent_context) {
          const detail = text(card,'details','');
          text(detail,'summary','父块上下文'); text(detail,'p',chunk.parent_context,'source-text');
        }
        showSourceDetails(card,chunk,ui);
      }
      for (const warning of data.warnings) text(result,'p',warning,'hint');
    } catch (error) {
      if (!currentRequest()) return;
      if (expired(item,error)) {
        entry.step = 1; entry.message = item.error; refreshView(draft,entry);
      } else status.textContent = '预览失败。' + error.message + '。请核对文件和规则后重试。';
    } finally {
      if (currentRequest()) previewButton.disabled = start.disabled = false;
    }
  }
  loadFields(); captureRules(); invalidate();
  // Settings may arrive after a user has opened the form or requested a preview.
  // Do not replace the controls and lose the user's in-flight work.
  const ruleKey = () => JSON.stringify([entry.size,{...ruleDefaults(entry.size),...entry.segmentation}]);
  let activeRules = ruleKey();
  index.addEventListener('rulesready', () => {
    if (entry.edited || activeRules === ruleKey()) return;
    loadFields(); captureRules(); invalidate(true);
    activeRules = ruleKey();
  });
}
