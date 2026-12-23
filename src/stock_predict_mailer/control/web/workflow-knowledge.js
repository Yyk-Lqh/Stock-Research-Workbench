/* The two retrieval nodes share the same settings, filters and read-only run receipts. */
window.WorkflowKnowledge = (() => {
  const methods={inherit:'沿用各库设置',auto:'自动检索',lexical:'关键词检索',vector:'向量检索'};
  const labels={...methods,hybrid:'混合检索',unavailable:'不可用'};
  const ranges={document_date:'文档日期',published:'发布时间',available:'可用时间',uploaded:'上传时间'};
  const metadata={filename:['文件名包含',200],source:['来源包含',1000],company:['公司',100],industry:['行业',100],
    report_type:['报告类型',100],report_period:['报告期',100],version:['文档版本 ID',32]};
  const topics={start_date:'起始日期',stock_code:'股票代码',entity:'实体',topic:'主题',document_format:'文件格式'};
  const modeLabels={disabled:['禁用','不添加额外条件，仍受授权和时点限制'],
    automatic:['自动','查询只含一个带市场后缀的股票代码时使用'],
    manual:['手动','仅保留同时符合全部已填条件的资料']};

  function invalid(field,message) { throw Object.assign(Error(message),{field}); }
  function cutoff(end,time) {
    const day=end.value, raw=time.value.trim(), today=new Date().toISOString().slice(0,10);
    if(end.validity.badInput || day && day.length!==10)invalid(end,'请填写有效的截止日期。');
    if(!raw){
      if(day>today)invalid(end,'截止日期不能晚于当前日期。');
      return '';
    }
    const stamp=raw.includes('T')?raw:KnowledgeTime.cutoff(day,time);
    if(!stamp)invalid(time,time.validationMessage);
    const date=stamp.slice(0,10), instant=Date.parse(stamp);
    if(!/^\d{4}-\d\d-\d\dT(?:[01]\d|2[0-3]):[0-5]\d(?::[0-5]\d(?:\.\d{1,6})?)?(?:Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)$/.test(stamp) ||
        !Number.isFinite(instant) || date.startsWith('0000') || new Date(date).toISOString().slice(0,10)!==date)
      invalid(time,'请核对日期、时刻和时区，例如 2026-04-18T15:00:00+08:00。');
    if(day && date!==day)invalid(time,'截止时刻与截止日期须为同一天。');
    if(instant>Date.now())invalid(time,'截止时刻不能晚于当前时刻。');
    return stamp;
  }

  function settings({host,library,anchor,cfg,profiles,text,control,checkbox,popup,button,changed}) {
    const recall=popup(library,anchor);
    recall.classList.add('knowledge-recall');
    text(recall,'strong','召回设置');
    const group=parent=>text(parent,'div','','workflow-retrieval-pair');
    function field(parent,key,label,type,value,options){
      const el=control(parent,label,options?'select':'input',value,options);
      if(!options)el.type=type;
      el.dataset.configKey=key;
      return el;
    }
    function numeric(parent,key,label,min,max,step='1'){
      const el=field(parent,key,label,'number',cfg[key]);
      Object.assign(el,{min,max,step});
      return el;
    }
    const selectors=group(recall);
    const retrieval=field(selectors,'retrieval','检索方式','',cfg.retrieval || 'inherit',methods);
    const preset=field(selectors,'preset','检索场景','',cfg.preset || 'stock',{general:'通用资料',stock:'股票研究'});
    const counts=group(recall);
    const limit=numeric(counts,'limit','Top K · 最终段数',1,8);
    limit.required=true;
    const candidates=numeric(counts,'candidate_limit','每库候选数',1,200);
    candidates.placeholder='自动，最多 200';
    const rerank=field(recall,'rerank','重排序','',cfg.rerank || 'off',{off:'关闭',local:'本地重排'});
    const threshold=checkbox(recall,'启用融合分阈值',cfg.score_threshold!==undefined);
    const scores=group(recall);
    const score=numeric(scores,'score_threshold','融合分（0–1）',0,1,'any');
    if(cfg.score_threshold===undefined)score.value='0';
    score.required=true;
    const similarity=numeric(scores,'min_similarity','向量相似度（0–1）',0,1,'any');
    similarity.placeholder='沿用默认阈值';
    const vectorHint=text(recall,'small','','hint');
    const end=field(recall,'as_of','截止日期（默认运行日）','date',cfg.as_of);
    const time=field(recall,'cutoff_at','截止时刻（可选）','text',cfg.cutoff_at);
    time.placeholder='15:00 或 2026-04-18T15:00:00+08:00';
    time.addEventListener('input',()=>time.setCustomValidity(''));
    text(recall,'small','只填时刻需先选日期，默认北京时间。留空按当前或预测时点限制，历史日期可查看当日资料。','hint');
    let invalidField;
    const done=button(recall,'完成',()=>{
      try{read(false,true);recall.hidePopover();anchor.focus();}
      catch(error){
        if(!error.field)throw error;
        invalidField=error.field;
        invalidField.setAttribute('aria-invalid','true');
        invalidField.closest('label').append(issue);
        issue.textContent=error.message;
        invalidField.focus();
      }
    });
    const issue=text(recall,'p','','warn');
    issue.role='alert';
    done.className='btn primary';
    const summary=text(library,'small','','hint workflow-retrieval-summary');

    const section=text(host,'section','','workflow-knowledge-section');
    const header=text(section,'header','','workflow-knowledge-heading');
    text(header,'h4','元数据过滤');
    let mode=cfg.metadata_mode || ([...Object.keys(topics),'metadata_filters'].some(key=>cfg[key])?'manual':'disabled');
    if(!Object.hasOwn(modeLabels,mode))mode='disabled';
    const modeButton=button(header,'');
    modeButton.ariaLabel='元数据过滤';
    modeButton.dataset.configKey='metadata_mode';
    const menu=popup(section,modeButton);
    let automatic;
    for(const [id,[label,hint]] of Object.entries(modeLabels)){
      const option=button(menu,label,()=>{
        mode=id;sync();menu.hidePopover();modeButton.focus();changed();
      });
      if(id==='automatic')automatic=option;
      text(option,'small',hint,'hint');
    }
    const explanation=text(section,'small','','hint');
    const manual=text(section,'div','','workflow-knowledge-filters');
    function bucket(title){
      const details=text(manual,'details','','workflow-retrieval-group');
      text(details,'summary',title);
      return details;
    }
    const basic={}, nested={};
    function filter(parent,key,label,{type='text',size,options,meta=false}={}){
      const el=field(parent,key,label,type,meta?cfg.metadata_filters?.[key]:cfg[key] || '',options);
      if(meta)el.dataset.fieldPath='metadata_filters.'+key;
      if(size)el.maxLength=size;
      if(el.value && el.closest('details'))el.closest('details').open=true;
      (meta?nested:basic)[key]=el;
      return el;
    }
    filter(manual,'stock_code',topics.stock_code,{size:80}).placeholder='例如 600000.SH';
    filter(manual,'entity',topics.entity,{size:200});
    filter(manual,'topic',topics.topic,{size:100});
    filter(manual,'start_date','文档和数据行起始日期',{type:'date'});
    const formats=Object.fromEntries('txt md csv tsv json docx xlsx pptx pdf html htm'.split(' ').map(ext=>[ext,ext.toUpperCase()]));
    filter(manual,'document_format',topics.document_format,{options:{'':'所有格式',...formats}});
    const documents=bucket('来源、公司与财报');
    for(const [key,[label,size]] of Object.entries(metadata))filter(documents,key,label,{size,meta:true});
    nested.version.placeholder='32 位小写十六进制标识';
    const periods=bucket('文档、发布、可用与上传日期');
    for(const [prefix,label] of Object.entries(ranges)){
      const pair=group(periods);
      filter(pair,prefix+'_from',label+'起',{type:'date',meta:true});
      filter(pair,prefix+'_to',label+'止',{type:'date',meta:true});
    }
    function hide(el,hidden){
      el.disabled=hidden;
      el.closest('label').hidden=hidden;
    }
    function sync(){
      const stock=preset.value==='stock';
      if(!stock && mode==='automatic')mode='disabled';
      automatic.disabled=!stock;
      hide(basic.stock_code,!stock);
      hide(score,!threshold.checked);
      hide(similarity,retrieval.value==='lexical');
      scores.hidden=score.disabled && similarity.disabled;
      modeButton.textContent=modeLabels[mode][0]+'⌄';
      manual.hidden=mode!=='manual';
      explanation.textContent=modeLabels[mode][1]+'。';
      const strategy=retrieval.value==='vector'?'请先为各库构建向量索引。纯向量不可用时不会切换为关键词。':
        retrieval.value==='lexical'?'当前方式不使用向量相似度。':'相似度仅影响向量候选。自动检索可降级为关键词，请核对运行记录。';
      vectorHint.textContent=(threshold.checked?'融合分来自多路排名，只有一路命中时最高为 1/3。':'')+strategy;
      candidates.min=limit.value || '1';
      if(invalidField){
        invalidField.removeAttribute('aria-invalid');
        invalidField=null;
        issue.textContent='';
      }
      const until=time.value.includes('T')?time.value:[end.value,time.value].filter(Boolean).join(' ');
      summary.textContent=[methods[retrieval.value], '最多 '+(limit.value || '—')+' 段',
        rerank.value==='local'?'本地重排':'',until].filter(Boolean).join(' · ');
    }
    recall.addEventListener('input',sync);
    sync();
    function read(draft,recallOnly=false){
      const config={metadata_mode:mode};
      if(!draft){
        for(const [el,message] of [[limit,'Top K 须为 1 至 8 的整数。'],[candidates,'每库候选数须为不小于 Top K 且不超过 200 的整数。'],
          [score,'融合分须为 0 至 1。'],[similarity,'向量相似度须为 0 至 1。']])
          if(!el.disabled && !el.checkValidity())invalid(el,message);
        if(similarity.value && retrieval.value==='inherit' && profiles().some(profile=>profile?.retrieval==='lexical'))
          invalid(similarity,'所选库包含纯关键词检索，请清空相似度或更改检索方式。');
      }
      for(const el of [limit,candidates,score,similarity])
        if(!el.disabled && (el.value!=='' || el.required))config[el.dataset.configKey]=draft?el.value:Number(el.value);
      for(const [el,defaultValue] of [[retrieval,'inherit'],[preset,'stock'],[rerank,'off']])
        if(el.value!==defaultValue || cfg[el.dataset.configKey])config[el.dataset.configKey]=el.value;
      if(end.value)config.as_of=end.value;
      const stamp=draft?time.value:cutoff(end,time);
      if(stamp)config.cutoff_at=stamp;
      if(recallOnly || mode!=='manual' && !draft)return config;
      const values=fields=>Object.fromEntries(Object.entries(fields).flatMap(([key,el])=>{
        if(el.disabled)return [];
        const value=el.value.trim();
        if(!draft && (!el.checkValidity() || el.type==='date' && value && value.length!==10 || /[\u0000-\u001f]/.test(value)))
          invalid(el,'请检查该筛选条件的格式。');
        return value?[[key,value]]:[];
      }));
      const filters=values(nested);
      if(!draft){
        if(basic.stock_code.value.trim() && !/(?<![A-Z0-9])\d{6}(?:[. ]?(?:SH|SZ|BJ))?(?![A-Z0-9])/i.test(basic.stock_code.value))
          invalid(basic.stock_code,'请填写六位股票代码，例如 600000.SH。');
        if(filters.version && !/^[0-9a-f]{32}$/.test(filters.version))invalid(nested.version,'请填写 32 位小写十六进制文档版本 ID。');
        if(basic.start_date.value>(end.value || stamp.slice(0,10) || new Date().toISOString().slice(0,10)))
          invalid(basic.start_date,'起始日期不能晚于截止日期。');
        for(const [prefix,label] of Object.entries(ranges)){
          const start=filters[prefix+'_from'], finish=filters[prefix+'_to'];
          if(start && finish && start>finish)invalid(nested[prefix+'_to'],label+'的结束日期不能早于起始日期。');
        }
      }
      if(Object.keys(filters).length)config.metadata_filters=filters;
      return {...config,...values(basic)};
    }
    return read;
  }

  function status(search){
    if(search.failure)return '资料检索失败，请核对权限和检索设置。';
    if(search.status==='unavailable')return '所选索引不可用，请检查索引状态或改用关键词检索。';
    if(!search.citations?.length)return '本轮未命中知识资料。可放宽过滤条件或补充可用资料。';
    return '命中 '+search.citations.length+' 段';
  }
  function trace(host,search){
    const details=text(host,'section','','workflow-node-section workflow-retrieval-trace');
    const elapsed=ms=>Number.isFinite(ms)?ms+' 毫秒':'';
    const line=(...items)=>items.filter(Boolean).join(' · ');
    const header=text(details,'h4',line('检索记录',elapsed(search.elapsed_ms)));
    header.dataset.knowledgeTrace=search.status || 'legacy';
    text(details,'p',line(search.preset==='general'?'通用资料':'股票研究','最多 '+search.limit+' 段',
      search.rerank==='local'?'本地重排':'',search.candidate_limit?'每库候选 '+search.candidate_limit+' 段':'',
      search.score_threshold!=null?'融合分 ≥ '+search.score_threshold:'',
      search.min_similarity!=null?'相似度 ≥ '+search.min_similarity:''),'hint');
    if(search.cutoff_at || search.as_of)text(details,'p','截止 '+(search.cutoff_at || search.as_of),'hint');
    const {metadata_filters={},...filters}=search.filters || {};
    const descriptions=Object.entries({...filters,...metadata_filters}).map(([key,value])=>{
      const [prefix,bound]=key.split(/_(from|to)$/);
      const label=topics[key] || metadata[key]?.[0] || (ranges[prefix] && ranges[prefix]+(bound==='from'?'起':'止'));
      return label?label+' '+value:'';
    });
    if(descriptions.length)text(details,'p',line(...descriptions),'hint');
    for(const row of search.libraries || []){
      const entry=text(details,'div','','workflow-retrieval-entry');
      text(entry,'strong',row.name || row.id);
      text(entry,'small',line(labels[row.retrieval] || row.retrieval,'候选 '+row.candidates+' 段',elapsed(row.elapsed_ms)),'hint');
      for(const warning of row.warnings || [])text(entry,'small',warning,'warn');
    }
  }
  function answer(host, value, task, events, context) {
    if (task?.status?.state !== 'completed' || !events || typeof value?.answer !== 'string' ||
        !value.answer.trim() || !Array.isArray(value.sources) || Object.keys(value).length !== 2) return false;
    const rows = value.sources;
    if (!rows.length) {
      if (value.answer !== '知识库证据不足。' || !events.some(e => e.kind === 'knowledge_search' &&
          e.status === 'no_hits' && !e.citations?.length)) return false;
      text(host,'p',value.answer,'wfchat-kb-answer');
      return true;
    }
    // Output values may be authored by a model or a user. Derive links from one complete
    // model receipt, never a union of events or names/IDs copied from the output.
    if (rows.length > 8 || rows.some(row => !row || row.expired)) return false;
    const fields = ['library_id','document_id','source_version','source_hash','citation_id','filename'];
    const receipt = events.find(e => e.kind === 'model_context' && e.citations?.length === rows.length &&
      e.citations.every((hit,i) => fields.every(k => hit?.[k] && hit[k] === rows[i][k])));
    if (!receipt) return false;
    const refs = receipt.citations.map(hit => '\n[' + hit.citation_id + ']').join('');
    const title = '\n\n可核对来源（请对照原文判断是否支持回答）' + refs;
    const body = value.answer.endsWith(title) ? value.answer.slice(0,-title.length).trim() : value.answer;
    if (!body) return false;
    text(host,'p',body,'wfchat-kb-answer');
    text(host,'p','模型收到的资料 · ' + rows.length + ' 段，请对照原文核实回答。','hint');
    const reference = window.KnowledgeUI.taskReference(task,context);
    for (const hit of receipt.citations) {
      const item = text(host,'div','','wfchat-kb-source');
      text(item,'strong',hit.filename);
      text(item,'span','片段 ' + (Number(hit.citation_id.split(':').at(-1))+1) +
        ' · 版本 ' + hit.source_version.slice(0,8),'hint');
      window.KnowledgeUI.renderCitation(item,hit,reference);
    }
    return true;
  }
  return {settings,labels,status,trace,answer};
})();
