/* Shared optional controls for retrieval testing and this round of analysis. */
window.KnowledgeControls = (() => {
  const metadata = {
    filename:['文件名称',200],source:['来源',1000],company:['公司标签',100],industry:['行业标签',100],
    report_type:['报告类型',100],report_period:['财报所属期间',100],version:['文档版本 ID',32]
  };
  const ranges = {document_date:'文档日期',published:'披露日期',available:'资料可用日期',uploaded:'上传日期'};
  function metadataSummary(values = {}) {
    const parts=[];
    for(const key of ['company','report_period','report_type','industry','filename','source','version']){
      if(values?.[key])parts.push(metadata[key][0]+' '+values[key]);
    }
    for(const [key,name] of Object.entries(ranges)){
      const from=values?.[key+'_from'],to=values?.[key+'_to'];
      if(from||to)parts.push(name+' '+(from||'不限')+' 至 '+(to||'不限'));
    }
    return parts;
  }
  function field(host,label,name,type='text',options={}) {
    const group=text(host,'label','','field');
    text(group,'span',label);
    const input=document.createElement(type==='select'?'select':'input');
    if(type!=='select')input.type=type;
    input.id=name;
    Object.assign(input,options);group.append(input);return input;
  }
  const choice = (grid,label,id,items) => {
    const select = field(grid,label,id,'select');
    for(const [value,name] of Object.entries(items))select.add(new Option(name,value));
    return select;
  };
  function mount(host, prefix, primary, {task=false}={}) {
    const controls=text(host,'div','','kb-retrieval-controls');
    const heading=text(controls,'div','','kb-spread');
    const label=text(heading,'strong','选择知识库');
    const summary=text(heading,'span','','hint');
    const libraries=text(controls,'div','','kb-library-choices');
    libraries.id=prefix+'-libraries';libraries.setAttribute('role','group');libraries.setAttribute('aria-label','联查知识库，含主库最多 4 个');
    const privacy=text(controls,'p','','hint kb-privacy');
    const options={}, filters={}, chosen=new Set();
    let cards=[];
    function update(){
      const external=cards.filter(card=>(card.id===primary()||chosen.has(card.id))&&card.embedding_external);
      summary.textContent=`已选 ${chosen.size+1} / 4`;
      for(const input of libraries.querySelectorAll('input'))input.disabled=!input.checked&&chosen.size>=3;
      const mode=task?options.retrieval?.value:document.getElementById('knowledge-query-mode')?.value;
      privacy.textContent=mode==='lexical'?'关键词检索在本机执行。':
        external.length?'使用向量时，查询将按已保存的授权发送给外部向量服务。涉及 '+external.map(c=>c.name).join('、')+'。':
        '使用向量时会调用已配置的向量模型。重排在本机执行。';
      privacy.classList.toggle('kb-lib-alert',!!external.length&&mode!=='lexical');
    }
    function draw() {
      const current=primary();
      chosen.delete(current);
      const list=cards.filter(card=>card.id!==current&&!card.archived);
      const main=cards.find(card=>card.id===current);
      label.textContent='主库 · '+(main?.name||'当前知识库');
      const visible=new Set(list.map(card=>card.id));
      for(const id of chosen)if(!visible.has(id))list.push({id,name:'已选库不可用 · '+id.slice(0,8),missing:true});
      libraries.replaceChildren();
      for(const card of list) {
        const line=text(libraries,'label','','check');
        const input=text(line,'input',''); input.type='checkbox';input.value=card.id;input.checked=chosen.has(card.id);
        if(card.missing)line.classList.add('kb-lib-alert');
        input.onchange=()=>{if(input.checked)chosen.add(card.id);else chosen.delete(card.id);update();};
        text(line,'span',card.name);
      }
      libraries.hidden=!list.length;update();
    }
    if(task){
      const grid=text(controls,'div','','kb-retrieval-fields');
      options.preset=choice(grid,'检索场景',prefix+'-preset',{stock:'股票研究',general:'通用资料'});
      options.retrieval=choice(grid,'检索方式',prefix+'-retrieval',{'':'按库设置',auto:'自动选择',lexical:'关键词',vector:'向量'});
      options.limit=field(grid,'本轮返回上限（Top K）',prefix+'-limit','number',{min:1,max:20,placeholder:'按主库设置'});
      options.as_of=field(grid,'最晚可用日期',prefix+'-asof','date');
      options.entity=field(grid,'主体名称',prefix+'-entity','text',{maxLength:200});
      options.topic=field(grid,'主题标签',prefix+'-topic','text',{maxLength:100});
      text(controls,'p','预测任务会取本轮条件、预测时刻和数据快照中更早的时点。精确截止时，同日须有可核对的发布时间和可用时间。','hint');
    }
    const advanced=text(controls,'details','','kb-extra');
    text(advanced,'summary','阈值、候选集与重排');
    const grid=text(advanced,'div','','kb-retrieval-fields');
    options.candidate_limit=field(grid,'候选数',prefix+'-candidates','number',{min:1,max:200,placeholder:'自动，至少为 Top K'});
    options.min_similarity=field(grid,'最低向量相似度',prefix+'-similarity','number',{min:0,max:1,step:'any',placeholder:'留空按默认 · 0–1'});
    options.score_threshold=field(grid,'最低融合分',prefix+'-score','number',{min:0,max:1,step:'any',placeholder:'不限制 · 0–1'});
    options.rerank=choice(grid,'重排',prefix+'-rerank',{'':'关闭',local:'本机规则重排'});
    text(advanced,'p','相似度只约束向量通道。融合分是不同召回排名合并后的归一化分数，不表示正确概率。规则重排依据实际匹配重新排序，无需额外模型。','hint');
    const metadataBox=text(controls,'details','','kb-extra');
    text(metadataBox,'summary','按元数据和时间范围筛选');
    text(metadataBox,'p','所有已填条件须同时满足。时间范围包含首尾两天，无法放宽当前资料截止时间。','hint');
    const predicates=text(metadataBox,'div','','kb-retrieval-fields');
    for(const [key,[name,maxLength]] of Object.entries(metadata))filters[key]=field(predicates,name,prefix+'-filter-'+key,'text',{maxLength});
    for(const [key,name] of Object.entries(ranges))for(const bound of ['from','to']){
      const id=key+'_'+bound;
      filters[id]=field(predicates,name+(bound==='from'?'起':'止'),prefix+'-filter-'+id,'date');
    }
    const extraCount=text(controls,'p','','hint kb-active-filters');
    const clear=action('清除附加条件',()=>{
      restore({});
      controls.dispatchEvent(new Event('input',{bubbles:true}));
      controls.dispatchEvent(new Event('change',{bubbles:true}));
    });
    clear.classList.add('kb-reset-extra');controls.append(clear);
    function count() {
      const active=[...Object.values(filters),...Object.values(options)].filter(el=>
        el.value.trim() && !(el===options.preset && el.value==='stock'));
      const n=active.length;
      const names=active.map(el=>el.labels[0].querySelector('span').textContent);
      extraCount.textContent=n?`已启用 ${n} 项附加条件 · ${names.slice(0,2).join('、')}${n>2?'等':''}`:'';
      extraCount.title=names.join('、');
      clear.hidden=!(n||chosen.size);
    }
    function read() {
      const values={};
      for(const [key,input] of Object.entries(options)) {
        const value=input.value.trim();
        if(value)values[key]=input.type==='number'?Number(value):value;
      }
      const metadata_filters={};
      for(const [key,input] of Object.entries(filters))if(input.value.trim())metadata_filters[key]=input.value.trim();
      if(Object.keys(metadata_filters).length)values.metadata_filters=metadata_filters;
      return values;
    }
    function restore(values={}) {
      chosen.clear();
      for(const library of values.libraries || [])if(library!==primary())chosen.add(library);
      for(const [key,node] of Object.entries(options))node.value=values[key]??(key==='preset'?'stock':'');
      for(const [key,node] of Object.entries(filters))node.value=values.metadata_filters?.[key]??'';
      advanced.open=Boolean(options.rerank.value||options.candidate_limit.value||options.min_similarity.value||options.score_threshold.value);
      metadataBox.open=Object.values(filters).some(input=>input.value);
      draw();count();
    }
    function issue(limit,mode) {
      const invalid=[...Object.values(options),...Object.values(filters)].find(input=>!input.validity.valid);
      if(invalid)return invalid.labels[0].querySelector('span').textContent+' · '+invalid.validationMessage;
      for(const [key,name] of Object.entries(ranges)){
        const from=filters[key+'_from'].value,to=filters[key+'_to'].value;
        if(from && to && from>to)return name+'的开始日期不能晚于结束日期。';
      }
      if(chosen.size>3||[...chosen].some(id=>!cards.some(card=>card.id===id&&!card.archived)))
        return '联查库不可用或数量超过 4 个。请移除不可用的库或重新选择。';
      if(options.min_similarity.value && mode==='lexical')return '关键词检索不使用向量相似度，请清除该阈值。';
      if(options.candidate_limit.value && Number(options.candidate_limit.value)<Number(limit))return '候选数不能小于 Top K。';
      return '';
    }
    controls.addEventListener('input',()=>{update();count();});
    controls.addEventListener('change',()=>{update();count();});
    restore({});
    return {read,restore,issue,update,selection:()=>[primary(),...chosen], setCards(items) {cards=items.filter(card=>!card.archived);draw();count();}};
  }
  return {mount,metadataSummary};
})();
