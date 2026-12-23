/* The import surface retains each source draft and follows real document receipts. */
window.KnowledgeImport = (() => {
  const sources=[['upload','▤','导入已有文本'],['notion','▣','同步自 Notion 内容'],['web','◎','同步自 Web 站点']];
  const tools=[['jina','Jina Reader'],['firecrawl','Firecrawl'],['watercrawl','WaterCrawl']];
  const names={notion:'Notion',...Object.fromEntries(tools)};
  const availability={connected:'已配置',unconfigured:'未配置',failed:'连接失败',unavailable:'暂未接入'};
  const statuses={pending:'等待处理',processing:'处理中',review:'待审阅',ready:'可检索',failed:'处理失败',
    rejected:'已拒绝',cancelled:'已取消',disabled:'已停用',superseded:'历史版本',deleting:'等待删除',unavailable:'文档不可用'};
  const phases=['选择数据源','选择资料','分段与标签','预览核对','确认导入','处理结果'];
  const stageNames={received:'已接收',parsed:'已解析',reviewed:'已审阅',chunked:'已分段',indexing:'建立索引',indexed:'已索引'};
  const defaults={formats:['.pdf','.docx','.pptx','.txt','.md','.html','.htm','.csv','.tsv','.xlsx','.json'],
    max_files:5,max_file_bytes:10*1024*1024,chunk_size:1600};
  const drafts=new Map();
  let active, host, timer, poll=0;
  let fieldTools;
  const loadFields=()=>import('/knowledge-import-fields.mjs').then(module=>fieldTools=module);
  loadFields().catch(()=>{}); // A retry and error are shown when the form is opened.
  const mk=(tag,cls)=>Object.assign(document.createElement(tag),{className:cls||''});
  const id=()=>crypto.randomUUID().replaceAll('-','');
  const storage=(context,suffix)=>'knowledge.import.'+context.knowledgeScope+'.'+suffix;
  const scopeKey=context=>context.knowledgeScope==='private'?context.key:'local';
  const draftKey=(context,slot)=>context.workspace+'.'+storage(context,slot);
  function read(context,slot){
    if(context.knowledgeScope!=='private')return AnalysisMode.read(storage(context,slot),'shared');
    try{return JSON.parse(sessionStorage.getItem(draftKey(context,slot)));}catch(_){return null;}
  }
  function write(context,slot,value){
    if(context.knowledgeScope!=='private')return AnalysisMode.write(storage(context,slot),value,'shared');
    try{
      const key=draftKey(context,slot);
      if(value===null)sessionStorage.removeItem(key);
      else sessionStorage.setItem(key,JSON.stringify(value));
    }catch(_){/* Storage is optional. */}
  }
  const visible=draft=>active===draft&&!host.hidden&&document.body.dataset.view==='knowledge';
  const current=draft=>job(draft);
  function job(draft, source=draft.source==='web'?draft.tool:draft.source){
    return draft.jobs[source] ||= {source,step:1,items:[],selected:{},size:draft.rules?.chunk_size||1600,
      segmentation:draft.rules?.segmentation || null};
  }
  function persist(draft){
    const context=draft.bridge.context;
    if(context.workspace!==AnalysisMode.workspaceId())return;
    const {source,tool,jobs,target,library,name,description}=draft;
    const plain=Object.fromEntries(Object.entries(jobs).map(([key,value])=>{
      const {step,items,selected,size,query,addresses,topicTags,segmentation,edited,previewKey,history=[]}=value;
      const receipt=({file,segments,excerpt,pollError,changing,...item})=>item;
      return [key,{source:key,step,selected,size,query,addresses,topicTags,segmentation,edited,previewKey,
        items:items.map(receipt),history:history.map(receipt)}];
    }));
    const value={source,tool,jobs:plain,target,library,name,description};
    if(drafts.get(draftKey(context,draft.slot))===draft)write(context,draft.slot,value);
    if(!draft.existing&&target){
      const slot='library.'+target+'.'+scopeKey(context), key=draftKey(context,slot);
      if(!drafts.has(key))drafts.set(key,draft);
      if(drafts.get(key)===draft)write(context,slot,value);
    }
  }
  function call(draft,path,method='GET',body,library=draft.target||draft.library){
    return api('knowledge/'+path,method,body,undefined,{...draft.bridge.context,knowledgeLibrary:library});
  }
  function button(label,fn,primary=false,id=''){
    const control=mk('button',primary?'btn primary':'btn');
    control.type='button';control.textContent=label;
    if(id)control.id=id;
    control.onclick=fn;return control;
  }
  function label(host,caption,control){
    const field=text(host,'label','','field');text(field,'span',caption);field.append(control);return control;
  }
  function same(draft,entry){return visible(draft)&&current(draft)===entry;}
  function message(draft,entry,value){
    entry.message=value;
    if(same(draft,entry))render();
  }
  function refreshView(draft,entry){
    persist(draft);if(same(draft,entry))render();
  }
  async function ensureTarget(draft){
    if(draft.target)return draft.target;
    if(!draft.name.trim())throw Error('请先填写知识库名称。');
    if(!draft.creation){
      draft.creation=call(draft,'libraries','POST',{id:draft.library,name:draft.name.trim(),description:draft.description},'default')
        .then(value=>{draft.target=value.id;draft.name=value.name;persist(draft);return value.id;})
        .finally(()=>{draft.creation=null;});
    }
    return draft.creation;
  }
  function settings(draft){
    const library=draft.target||'default';
    // Creating a library can finish while the initial defaults are still in flight.
    if(draft.reading&&draft.readingLibrary===library)return draft.reading;
    draft.readingLibrary=library;
    const request=Promise.allSettled([call(draft,'import/options','GET',undefined,library),call(draft,'sources')])
      .then(([rules,connections])=>{
        if(draft.reading!==request||(draft.target||'default')!==library)return;
        if(rules.status==='fulfilled'){
          draft.rules=rules.value;
          if(!draft.target)draft.rules={...draft.rules,chunk_size:defaults.chunk_size,segmentation:null};
          else if(draft.rules.library_name && draft.name!==draft.rules.library_name){
            draft.name=draft.rules.library_name;
            if(visible(draft)){
              const receipt=host.querySelector('[data-import-target]');
              if(receipt)receipt.textContent='目标知识库 · '+draft.name;
            }
            persist(draft);
          }
          for(const entry of Object.values(draft.jobs)){
            if(entry.edited)continue;
            entry.size=draft.rules.chunk_size;
            entry.segmentation=draft.rules.segmentation||null;
          }
          draft.settingsError='';
        }
        else if(rules.status==='rejected')draft.settingsError=rules.reason.message;
        if(connections.status==='fulfilled'){
          draft.connections=Object.fromEntries(connections.value.items.map(item=>[item.id,item]));
          draft.connectionError='';
        }else draft.connectionError=connections.reason.message;
        if (visible(draft) && !current(draft).configuring) {
          const index = host.querySelector('.knowledge-segment-index');
          if (current(draft).step === 2 && index) {
            renderIndexStatus(index, draft);
            index.dispatchEvent(new Event('rulesready'));
          } else render();
        }
      }).finally(()=>{if(draft.reading===request)draft.reading=null;});
    draft.reading=request;
    return request;
  }
  function open(container,bridge){
    host=container;
    const library=bridge.context.knowledgeLibrary;
    const slot=(bridge.existing?'library.'+library:'new')+'.'+scopeKey(bridge.context);
    const key=draftKey(bridge.context,slot);
    let saved=read(bridge.context,slot)||{};
    let draft=drafts.get(key);
    if(!bridge.existing&&!bridge.resume&&(draft?.target||saved.target)){saved={};draft=null;}
    if(!draft){
      draft={slot, existing:bridge.existing,library:bridge.existing?library:id(),target:bridge.existing?library:'',
        name:bridge.existing?bridge.name:'',description:'',source:'upload',tool:'jina',jobs:{},...saved};
      for(const entry of Object.values(draft.jobs)){
        entry.edited??=Boolean(entry.segmentation||entry.size!==defaults.chunk_size);
        for(const item of entry.items){
          if(item.status==='sending'||entry.source==='upload'&&item.status==='candidate'){
            item.status='submit_failed';item.error=item.preview?'上次提交尚未确认，可以重试。':'请重新选择原文件以继续。';
          }
        }
        if(entry.step===2&&!entry.items.some(item=>item.status==='candidate'))entry.step=1;
        if(entry.step===3&&!entry.items.some(item=>item.doc))entry.step=1;
      }
      drafts.set(key,draft);
    }
    draft.bridge=bridge;
    if(bridge.existing){
      // Keep pending files and settings, but bind the draft to the current library after a rename.
      draft.existing=true; draft.slot=slot; draft.library=draft.target=library;
      if(!bridge.resume || !draft.name)draft.name=bridge.name;
    }
    active=draft;
    write(bridge.context,'open',{existing:bridge.existing,library,key:scopeKey(bridge.context)});
    persist(draft);render();settings(draft);schedule();
  }
  function shouldResume(context){
    const record=read(context,'open');
    return record?.key===scopeKey(context)?record:null;
  }
  function leave(){
    if(active){
      const context=active.bridge.context;
      write(context,'open',null);
      persist(active);
    }
    active=null;poll++;clearTimeout(timer);
  }
  function choose(draft,source){
    draft.source=source;persist(draft);render();schedule();
  }
  function renderIndexStatus(index, draft) {
    index.replaceChildren();
    const ready = draft.rules?.index_state === 'ready';
    const name = {ready:'关键词与向量', disabled:'关键词', unbuilt:'向量索引待建立',
      config_changed:'向量配置待重建'}[draft.rules?.index_state];
    if (name) {
      const policy = draft.rules.retrieval === 'lexical' ? '关键词检索' : draft.rules.retrieval === 'vector' ? '纯向量检索'
        : ready || draft.rules.embeddings_required ? '自动混合检索' : '自动使用关键词';
      text(index, 'p', [name, draft.rules.embedding_model, policy, 'Top K ' + draft.rules.top_k].filter(Boolean).join(' · '));
      text(index, 'p', draft.rules.embeddings_required ? '每个分段完成向量化后才发布。索引由知识库设置管理。'
        : '索引和默认召回参数由知识库设置管理。', 'hint');
      if(draft.rules.embedding_external)text(index,'p',draft.rules.allow_external
        ? '向量化时会将分段正文发送至已授权的外部模型服务。'
        : '外部模型尚未获准接收正文。请先核对模型设置。','note warn');
      if(draft.rules.index_state==='config_changed')
        text(index,'p','当前模型和已发布索引不兼容。请到知识库设置核对配置并重建索引。','note warn');
    } else text(index, 'p', draft.settingsError || '正在读取知识库设置…', 'hint');
    if (draft.settingsError) index.append(button('重试读取设置', () => settings(draft)));
  }
  async function settingsPanel(draft, entry, main) {
    const status=text(main,'p','正在打开分段与标签…','hint');
    status.setAttribute('role','status');
    const fresh=()=>main.isConnected&&entry.step===2&&same(draft,entry);
    try {
      const fields=fieldTools || await loadFields();
      if (!fresh()) return;
      status.remove();
      fields.mount(draft, entry, main, {mk,text,label,button,submit,fileData,topicTags,companyLabels,invalidLabels,
        call,persist,refreshView,same,renderIndexStatus,listItems,expired,step:phase=>markStep(main,phase)});
    } catch (error) {
      if (!fresh()) return;
      status.remove();
      text(main,'p','分段设置加载失败。'+error.message,'error-text');
      main.append(button('重新打开设置',render), button('返回数据源',()=>{entry.step=1;refreshView(draft,entry);}));
    }
  }
  async function fileData(file) {
    let data = '';
    const bytes = new Uint8Array(await file.arrayBuffer());
    for (let offset = 0; offset < bytes.length; offset += 8192)
      data += String.fromCharCode(...bytes.subarray(offset, offset + 8192));
    return btoa(data);
  }
  const topicTags = value => [...new Set(value.split(/[，,、]/).map(tag => tag.trim()).filter(Boolean))];
  const companyLabels = value => [...new Set(value.split(/[\r\n、，]/).map(tag => tag.trim()).filter(Boolean))];
  const invalidLabels = values => values.length > 40 || values.some(value => [...value].length > 100);
  function itemLabels(item){
    const companies=companyLabels(item.companyTags||''), industries=topicTags(item.industryTags||'');
    const stock_codes=topicTags(item.stockCodes||'').map(value=>value.toUpperCase());
    const report_type=item.reportType?.trim(), report_period=item.reportPeriod?.trim();
    if([companies,industries,stock_codes].some(invalidLabels))throw Error('每类最多 40 个标签，每个不超过 100 个字符。');
    if(stock_codes.length&&!fieldTools?.validateStocks(stock_codes))throw Error('请填写六位代码，可加 .SH、.SZ 或 .BJ。');
    return {companies,industries,stock_codes,...(report_type?{report_type}:{}),...(report_period?{report_period}:{})};
  }

  function filesPanel(draft,entry,main){
    const rules=draft.rules||defaults;
    const file=mk('input');file.type='file';file.accept=rules.formats.join(',');file.multiple=true;
    file.hidden=true;file.id='knowledge-create-file';
    const drop=mk('div','knowledge-dropzone');drop.dataset.importPhase=2;main.append(drop);
    drop.append(button('选择文件',()=>file.click(),true,'knowledge-upload-from-create'),file);
    text(drop,'p',`也可拖放文件。支持 ${rules.formats.join('、')}，每次最多 ${rules.max_files} 个，每个不超过 ${rules.max_file_bytes/1024/1024} MiB。`,'hint');
    text(drop,'p','选择文件后先核对分段与标签，点击「开始导入」才会提交。','hint');
    file.onchange=()=>selectFiles(draft,entry,[...file.files]);
    for(const event of ['dragover','dragleave','drop'])drop.addEventListener(event,value=>{
      value.preventDefault();drop.classList.toggle('is-dragging',event==='dragover');
      if(event==='drop')selectFiles(draft,entry,[...value.dataTransfer.files]);
    });
    if(entry.items.length)listItems(draft,entry,main);
    if(entry.items.some(item=>item.status==='candidate'))
      main.append(button('继续分段与标签',()=>{entry.step=2;refreshView(draft,entry);},true));
    if(entry.items.some(item=>item.doc))
      main.append(button('查看处理结果',()=>{entry.step=3;refreshView(draft,entry);schedule();}));
  }
  function selectFiles(draft,entry,files){
    if(!files.length||entry.busy)return;
    if(!draft.target&&!draft.name.trim())return message(draft,entry,'请先填写知识库名称。');
    const rules=draft.rules||defaults;
    const metadata={available_date:KnowledgeTime.today()};
    const names=new Set();
    const items=files.slice(0,rules.max_files).map(file=>{
      let error;
      if(!file.size)error='文件为空';
      else if(file.size>rules.max_file_bytes)error='文件体积超过上限';
      else if([...file.name].length>200)error='文件名超过 200 个字符';
      else if(!rules.formats.some(ext=>file.name.toLowerCase().endsWith(ext)))error='文件格式不支持';
      const sameName=names.has(file.name);
      if(!error)names.add(file.name);
      return {key:id(),name:file.name,file,sameName,bytes:file.size,metadata:{...metadata},status:error?'invalid':'candidate',error};
    });
    keepPrevious(entry);
    entry.items=items;
    entry.previewKey = '';
    entry.message=[files.length>rules.max_files?'本批只接收前 '+rules.max_files+' 个文件，请另开一批处理其余文件。':'',
      items.some(item=>item.sameName)?'存在同名文件。内容、元数据及分段规则一致时复用原版本，其余按新版本处理。':''].filter(Boolean).join(' ');
    entry.step=items.some(item=>item.status==='candidate')?2:1;
    refreshView(draft,entry);
  }
  function connectionPanel(draft,entry,main){
    const connection=draft.connections?.[entry.source];
    const state=connection?.state;
    const panel=mk('section','knowledge-source-panel');main.append(panel);
    if(!connection){
      text(panel,'h3',draft.connectionError?'来源状态暂未读取':'正在读取来源状态');
      if(draft.connectionError){text(panel,'p',draft.connectionError,'error-text');panel.append(button('重试读取',()=>settings(draft)));}
      return false;
    }
    const name=names[entry.source];
    text(panel,'h3',name+' '+(entry.source==='notion'?{connected:'已绑定',unconfigured:'未绑定'}[state]||availability[state]:availability[state]));
    if(connection.tested_at)text(panel,'p',[connection.workspace,'连接测试 '+fmt(connection.tested_at)].filter(Boolean).join(' · '),'hint');
    if(connection.error)text(panel,'p',connection.error,'error-text');
    if(state==='unavailable'){
      text(panel,'p','当前控制台尚无该工具的读取适配器。可选择 Jina Reader。','hint');return false;
    }
    if(!entry.configuring){
      if(state!=='connected')text(panel,'p',entry.source==='notion'?'使用官方内部集成令牌，先在 Notion 中向集成共享要导入的页面。':'保存并测试 Reader API Key 后可预览公开网页。','hint');
      panel.append(button(state==='connected'?'更换凭据':entry.source==='notion'?'去绑定':'配置工具',()=>{
        entry.configuring=true;render();
      },state!=='connected'));
      if(state==='connected'||state==='failed')panel.append(button(entry.source==='notion'?'解除绑定':'清除配置',async()=>{
        try{
          await call(draft,'sources/'+entry.source,'DELETE');
          keepPrevious(entry);entry.pages=[];entry.selected={};entry.items=[];
          await settings(draft);
        }
        catch(error){message(draft,entry,error.message);}
      }));
      return state==='connected';
    }
    const secret=mk('input');secret.type='password';secret.autocomplete='new-password';
    secret.placeholder=entry.source==='notion'?'粘贴内部集成令牌':'粘贴 Reader API Key';
    label(panel,entry.source==='notion'?'Notion 集成令牌':'Reader API Key',secret);
    const actions=mk('div','actions mt-12');panel.append(actions);
    if(entry.source==='notion'){
      const guide=text(panel,'a','管理 Notion 内部集成','hint');
      guide.href='https://www.notion.so/my-integrations';guide.target='_blank';guide.rel='noopener noreferrer';
    }
    const cancel=button('取消配置',()=>{entry.configuring=false;entry.message='配置已取消，表单内容已保留。';render();});
    actions.append(cancel,button('保存并测试',async event=>{
      if(!secret.value.trim()){secret.focus();return;}
      const control=event.currentTarget;control.disabled=cancel.disabled=true;
      const status=text(panel,'p','正在测试连接…','hint');
      try{
        await call(draft,'sources/'+entry.source,'PUT',{token:secret.value.trim()});
        entry.configuring=false;entry.message='连接测试通过。';entry.pages=null;
        forgetPreviews(draft,entry,main);
        await settings(draft);
      }catch(error){
        entry.message=error.message;status.textContent=error.message;status.className='error-text';
      }finally{secret.value='';control.disabled=cancel.disabled=false;}
    },true));
    return false;
  }
  async function findPages(draft,entry,append=false){
    const request=entry.searchRequest=(entry.searchRequest||0)+1;
    entry.searching=true;entry.error='';
    try{
      const value=await call(draft,'sources/notion/pages','POST',{q:entry.query||'',cursor:append?entry.cursor:null});
      if(request!==entry.searchRequest)return;
      const pages=new Map((append?entry.pages:[]).map(item=>[item.id,item]));
      for(const item of value.items)pages.set(item.id,item);
      entry.pages=[...pages.values()];entry.cursor=value.next_cursor;
    }catch(error){
      if(request===entry.searchRequest){entry.error=error.message;await settings(draft);}
    }finally{
      if(request===entry.searchRequest){entry.searching=false;if(same(draft,entry)&&entry.step===1)render();}
    }
  }
  function notionPages(draft,entry,main){
    const query=mk('input');query.type='search';query.placeholder='按页面标题搜索';query.value=entry.query||'';query.maxLength=100;
    label(main,'选择共享给集成的页面',query);
    query.oninput=()=>{entry.query=query.value;persist(draft);};
    main.append(button('搜索页面',()=>findPages(draft,entry)));
    if(entry.error)text(main,'p',entry.error,'error-text');
    if(!entry.pages&&!entry.searching&&!entry.error)queueMicrotask(()=>findPages(draft,entry));
    if(entry.searching)text(main,'p','正在读取页面…','hint');
    if(entry.pages&&!entry.pages.length)text(main,'p','暂无匹配页面。请核对共享权限或搜索词。','hint');
    const list=mk('div','knowledge-source-pages');main.append(list);
    const selected=Object.values(entry.selected);
    const caption=text(main,'p',`已选 ${selected.length} 个页面`,'hint');
    const next=button('读取所选页面',()=>preview(draft,entry,Object.keys(entry.selected)),true);
    next.disabled=!selected.length||entry.busy;
    for(const page of new Map([...selected,...(entry.pages||[])].map(item=>[item.id,item])).values()){
      const row=text(list,'label','','check'), check=mk('input');
      check.type='checkbox';check.checked=Boolean(entry.selected[page.id]);row.append(check,document.createTextNode(page.title));
      check.disabled=Boolean(entry.busy);
      check.onchange=()=>{
        if(check.checked&&Object.keys(entry.selected).length>=defaults.max_files){
          check.checked=false;caption.textContent='每批最多选择 5 个页面。';return;
        }
        if(check.checked)entry.selected[page.id]=page;else delete entry.selected[page.id];
        forgetPreviews(draft,entry,main);
        next.disabled=!Object.keys(entry.selected).length||entry.busy;
        caption.textContent=`已选 ${Object.keys(entry.selected).length} 个页面`;persist(draft);
      };
    }
    if(entry.cursor)main.append(button('加载更多页面',()=>findPages(draft,entry,true)));
    main.append(next);
  }
  function webPanel(draft,entry,main){
    const field=mk('textarea');field.rows=3;field.value=entry.addresses||'';field.placeholder='https://example.com/report';
    label(main,'公开网页地址（每行一个，最多 5 个）',field);
    field.readOnly=Boolean(entry.busy);
    field.oninput=()=>{entry.addresses=field.value;forgetPreviews(draft,entry,main);persist(draft);};
    const read=button('读取网页预览',()=>preview(draft,entry,lines(field.value)),true);
    read.disabled=Boolean(entry.busy);main.append(read);
  }
  function forgetPreviews(draft,entry,main){
    if(!entry.items.some(item=>!item.doc))return;
    entry.pendingTags=Object.fromEntries(entry.items.map(item=>[item.input,copyTags(item)]));
    entry.items=entry.items.filter(item=>item.doc);
    main.querySelector('[data-confirm-sources]')?.remove();
    main.querySelector('.knowledge-import-list')?.remove();
    text(main,'p','来源已更改，请重新读取预览。','hint').setAttribute('role','status');
    persist(draft);
  }
  function copyTags({companyTags,industryTags,stockCodes,reportType,reportPeriod}){
    return {companyTags,industryTags,stockCodes,reportType,reportPeriod};
  }
  function expired(item,error){
    if(!item.preview||!(error.status===404||error.code==='NOT_FOUND'||error.message.includes('已过期')))return false;
    item.status='preview_failed';item.error='预览已过期或来源授权已更新，请重新读取并核对。';
    delete item.preview;delete item.excerpt;return true;
  }
  async function preview(draft,entry,inputs,retry=false){
    if(entry.busy)return;
    if(!inputs.length||inputs.length>defaults.max_files)return message(draft,entry,'请提供 1 至 5 条来源。');
    if(!draft.target&&!draft.name.trim())return message(draft,entry,'请先填写知识库名称。');
    entry.busy=true;message(draft,entry,'正在读取来源，请稍候。');
    try{
      const response=await call(draft,'sources/'+entry.source+'/preview','POST',{items:inputs},draft.target||draft.library);
      const items=response.items.map(item=>({key:id(),input:item.input,name:item.title||entry.selected[item.input]?.title||item.input,
        ...(entry.pendingTags?.[item.input]||{}),preview:item.id,url:item.url,fetchedAt:item.fetched_at,
        excerpt:item.excerpt,status:item.error?'preview_failed':'candidate',error:item.error}));
      entry.pendingTags=null;
      if(retry){
        entry.items=entry.items.map(item=>{
          const replacement=item.status==='preview_failed'&&items.find(next=>next.input===item.input);
          return replacement?{...replacement,...copyTags(item)}:item;
        });
      }else {
        keepPrevious(entry);
        entry.items=items;
      }
      entry.step=1;
      entry.message=items.some(item=>item.error)?'部分来源读取失败，可重试失败项。':'已读取来源，请核对预览。';
      if(response.items.some(item=>item.code==='SOURCE_AUTH'))await settings(draft);
    }catch(error){entry.message=error.message;}
    finally{entry.busy=false;refreshView(draft,entry);}
  }
  function keepPrevious(entry){
    const receipts=entry.items.filter(item=>item.doc||item.error)
      .map(({file,segments,excerpt,preview,...item})=>item);
    if(receipts.length)entry.history=[...receipts,...(entry.history||[])].slice(0,20);
  }
  function updateReceipt(item,result){
    item.doc=result.id;
    item.status=result.status==='ready' && result.enabled===false
      ? (result.step==='disabled'?'disabled':'superseded') : result.status;
    item.error=result.error_message;
    item.step=result.step;
    item.completed=result.completed;
    item.total=result.total;
    item.errorCode=result.error;
    if(result.duplicate)item.duplicate=true;
    if(result.metadata)item.available=KnowledgeTime.describe(result.metadata);
    delete item.pollError;
    delete item.file;
    delete item.excerpt;
    delete item.preview;
  }
  async function submit(draft,entry,one=null){
    if(entry.busy)return;
    const candidates=one?[one]:entry.items.filter(item=>item.status==='candidate');
    if(!candidates.length){message(draft,entry,'请先选择可导入的资料。');return;}
    const tags=topicTags(entry.topicTags||'');
    if(tags.length>40||tags.some(value=>value.length>100))
      return message(draft,entry,'最多添加 40 个主题标签，每个不超过 100 个字符。');
    for(const item of candidates){
      try{itemLabels(item);if(!item.preview)KnowledgeTime.metadata(item);}
      catch(error){return message(draft,entry,item.name+' · '+error.message);}
    }
    if(entry.source!=='upload')entry.message='';
    entry.busy=true;entry.step=3;refreshView(draft,entry);
    try{
      const target=await ensureTarget(draft);
      const latest=await call(draft,'import/options');
      const changed=latest.embedding_external&&(!draft.rules?.embedding_external||
        latest.embedding_model!==draft.rules.embedding_model||latest.allow_external!==draft.rules.allow_external);
      draft.rules=latest;
      if(changed){
        entry.step=one?3:2;
        entry.message='外部向量配置已变化。请核对外发设置后重新确认。';
        return;
      }
      for(const item of candidates){
        item.status='sending';item.error='';refreshView(draft,entry);
        const labels=itemLabels(item);
        try{
          const result=item.preview
            ? await call(draft,'import/submit','POST',{id:item.preview,chunk_size:entry.size,topics:tags,...labels,segmentation:entry.segmentation})
            : await draft.bridge.upload(item.file,{context:{...draft.bridge.context,knowledgeLibrary:target},chunkSize:entry.size,
              segmentation:entry.segmentation, metadata:{...KnowledgeTime.metadata(item),topics:tags,...labels}});
          updateReceipt(item,result);
        }catch(error){
          if(!expired(item,error)){item.status='submit_failed';item.error=error.message;}
        }
        refreshView(draft,entry);
      }
      if(visible(draft))await draft.bridge.refresh(target).catch(error=>{
        entry.message='已接收的资料保留，列表刷新失败。'+error.message;
      });
    }catch(error){
      entry.step=one||entry.items.some(item=>item.doc)?3:2;
      entry.message=error.message;
    }finally{
      entry.busy=false;refreshView(draft,entry);schedule();
    }
  }
  async function taskAction(draft,entry,item,action){
    if(item.changing||entry.busy)return;
    item.changing=true;entry.message='';poll++;render();
    try{
      await call(draft,'documents/batch','POST',{ids:[item.doc],action});
      for(const linked of [...entry.items,...(entry.history||[])]){
        if(linked.doc!==item.doc)continue;
        linked.status=action==='retry'?'pending':'cancelled';
        linked.completed=0;linked.error=linked.errorCode=linked.pollError='';
      }
    }catch(error){entry.message=error.message;}
    finally{delete item.changing;refreshView(draft,entry);if(visible(draft))schedule();}
  }
  function listItems(draft,entry,main,items=entry.items){
    const list=mk('div','knowledge-import-list');main.append(list);
    for(const item of items){
      const row=mk('article','knowledge-import-row');list.append(row);
      text(row,'strong',item.name);
      text(row,'span',statuses[item.status]||({candidate:'待确认',sending:'正在提交',invalid:'无效文件',
        preview_failed:'读取失败',submit_failed:'提交失败'})[item.status]||item.status,'tag');
      if(item.url)text(row,'p',item.url,'hint');
      if(item.duplicate)text(row,'p','重复资料，已复用原版本。','hint');
      if(item.available||item.fetchedAt)text(row,'p',item.available||'抓取于 '+item.fetchedAt,'hint');
      if(item.status==='processing'||item.status==='pending'){
        const stage=stageNames[item.step];
        if(stage)text(row,'p',stage+(item.total>0?' · 完成 '+item.completed+' / '+item.total+' 段':''),'hint');
        if(item.total>0){
          const bar=mk('progress');bar.max=item.total;bar.value=item.completed||0;
          bar.setAttribute('aria-label',item.name+' 向量化进度');row.append(bar);
        }
      }
      if(item.error)text(row,'p',item.error,'error-text');
      if(item.errorCode?.startsWith('EMBEDDING_'))
        text(row,'p','请到知识库设置检查模型服务和索引，恢复后重试本文件。','hint');
      if(item.status==='unavailable')text(row,'p','当前知识库找不到这份文档，或你已无权访问。可回到文档列表核对。','hint');
      if(item.pollError)text(row,'p','暂时无法读取这份文档的状态 · '+item.pollError+'。将自动重试。','error-text');
      if(item.excerpt&&entry.step!==3){
        const details=mk('details');row.append(details);
        text(details,'summary','正文预览');text(details,'p',item.excerpt,'source-text');
      }
      const actions=mk('div','actions');row.append(actions);
      if(item.doc&&item.status!=='unavailable'){
        actions.append(button('查看文档',()=>draft.bridge.viewDocument(draft.target,item.doc)));
        if(item.status==='ready')actions.append(button('召回测试',()=>draft.bridge.recall(draft.target)));
        const action=['failed','cancelled'].includes(item.status)?'retry':
          ['processing','pending'].includes(item.status)?'cancel':null;
        if(action){
          const control=button(action==='retry'?'重试处理':'取消任务',()=>taskAction(draft,entry,item,action));
          control.disabled=Boolean(entry.busy||item.changing);actions.append(control);
        }
      }
      if(items===entry.items&&item.status==='submit_failed'){
        if(item.file||item.preview)actions.append(button('重试提交',()=>submit(draft,entry,item)));
        else text(actions,'span','请选择原文件以重试。','hint');
      }
    }
    if(items===entry.items&&items.some(item=>item.status==='preview_failed'))main.append(button('重试读取失败项',()=>
      preview(draft,entry,entry.items.filter(item=>item.status==='preview_failed').map(item=>item.input),true)));
  }
  function previousImports(draft,entry,main){
    if(!entry.history?.length)return;
    const history=mk('details','knowledge-import-history');
    history.open=Boolean(entry.historyOpen);
    history.ontoggle=()=>{entry.historyOpen=history.open;};
    text(history,'summary',`近期导入 · ${entry.history.length} 条`);
    listItems(draft,entry,history,entry.history);
    main.append(history);
  }
  function schedule(){
    clearTimeout(timer);
    const request=++poll;
    const draft=active;
    if(!draft||!visible(draft)||!draft.target)return;
    const items=Object.values(draft.jobs).flatMap(entry=>[...entry.items,...(entry.history||[])])
      .filter(item=>item.doc&&!item.changing&&['pending','processing'].includes(item.status));
    if(!items.length)return;
    timer=setTimeout(async()=>{
      const responses=await Promise.allSettled([call(draft,'queue'),...items.map(item=>call(draft,'documents/'+item.doc))]);
      if(request!==poll)return;
      const [queue,...details]=responses;
      draft.worker=queue.status==='fulfilled'?queue.value.worker:null;
      draft.queueError=queue.status==='rejected'?queue.reason.message:'';
      let published=false;
      for(const [index,result]of details.entries()){
        const item=items[index];
        if(result.status==='fulfilled'){
          updateReceipt(item,result.value);
          published ||= result.value.status==='ready';
        }else if([403,404].includes(result.reason.status)){
          item.status='unavailable';
          delete item.error;
          delete item.pollError;
        }else item.pollError=result.reason.message;
      }
      persist(draft);
      if(visible(draft)){if(current(draft).step===3)render();if(published)draft.bridge.refresh(draft.target);schedule();}
    },1800);
  }
  function resultPanel(draft,entry,main){
    text(main,'h2','处理结果').dataset.importPhase=6;
    const waiting=entry.items.filter(item=>['pending','processing','candidate','sending'].includes(item.status)).length;
    const ready=entry.items.filter(item=>item.status==='ready').length;
    const other=entry.items.length-ready-waiting;
    const summary=text(main,'div','','knowledge-batch-summary');
    summary.setAttribute('role','status');
    text(summary,'strong',ready+' / '+entry.items.length+' 项可检索');
    text(summary,'span','提交或处理中 '+waiting+' 项 · 需核对 '+other+' 项');
    text(main,'p',draft.rules?.embeddings_required ? '文件依次解析、分段并生成向量，完成索引后才可检索。'
      : '文件接收后依次解析、分段、建立索引，显示「可检索」时即可用于召回。','hint');
    if(entry.items.some(item=>['pending','processing'].includes(item.status))){
      if(draft.queueError)text(main,'p','暂时无法读取处理队列 · '+draft.queueError+'。将自动重试。','error-text');
      else if(draft.worker&&!draft.worker.online){
        const note=text(main,'div','','note warn');
        text(note,'p','文件已保存，当前入库进程离线。使用启动控制台的同一配置启动入库进程，队列会自动继续。');
        text(note,'code','uv run stock-research-workbench --config config/local.toml runtime start knowledge_worker');
      } else if(draft.worker?.online)text(main,'p','入库进程在线，状态将自动更新。','hint');
    }
    listItems(draft,entry,main);
    const more=button('继续添加资料',()=>{entry.step=1;refreshView(draft,entry);});
    more.disabled=Boolean(entry.busy);main.append(more);
    if(draft.target)main.append(button('查看文档列表',()=>draft.bridge.viewDocument(draft.target),true));
    previousImports(draft,entry,main);
  }
  function markStep(main,phase){
    if(!main.isConnected)return;
    for(const button of main.previousElementSibling.querySelectorAll('[data-phase]')){
      if(+button.dataset.phase===phase)button.setAttribute('aria-current','step');
      else button.removeAttribute('aria-current');
    }
  }
  function render(){
    const draft=active;
    if(!draft||!visible(draft))return;
    const entry=job(draft), head=mk('div','knowledge-step-head'), main=mk('div','knowledge-create-body');
    host.replaceChildren(head,main);head.append(button('← 返回知识库',draft.bridge.back));
    const steps=mk('ol','knowledge-steps');steps.setAttribute('aria-label','导入步骤');head.append(steps);
    phases.forEach((title,index)=>{
      const row=mk('li');steps.append(row);
      const phase=index+1, page=phase<=2?1:phase<=5?2:3;
      const control=button(title,()=>{
        if(entry.step!==page){
          entry.step=page;entry.configuring=false;refreshView(draft,entry);
        }
        const section=host.querySelector('[data-import-phase="'+phase+'"]');
        if(section){
          section.tabIndex=-1;section.focus({preventScroll:true});section.scrollIntoView({block:'nearest'});
          markStep(section.closest('.knowledge-create-body'),phase);
        }
      });
      control.disabled=entry.busy||page===2&&entry.step!==2||page===3&&entry.step!==3&&!entry.items.some(item=>item.doc);
      control.dataset.phase=phase;
      if(phase===[0,1,3,6][entry.step])control.setAttribute('aria-current','step');
      text(control,'span',String(index+1),'knowledge-step-number').setAttribute('aria-hidden','true');
      row.append(control);
    });
    main.onfocusin=event=>{
      const section=event.target.closest('[data-import-phase]');
      if(section)markStep(main,+section.dataset.importPhase);
    };
    text(main,'h1',draft.target?'添加资料':'创建知识库');
    const help=text(main,'a','导入与发布指引','hint');
    help.href='#overview/imports';
    if(draft.target)text(main,'p','目标知识库 · '+draft.name,'hint').dataset.importTarget='';
    else{
      const fields=mk('div','knowledge-create-target');main.append(fields);
      const name=mk('input');name.value=draft.name;name.maxLength=80;name.required=true;
      const description=mk('input');description.value=draft.description;description.maxLength=500;
      label(fields,'知识库名称',name);label(fields,'描述（可选）',description);
      name.oninput=()=>{draft.name=name.value;persist(draft);};
      description.oninput=()=>{draft.description=description.value;persist(draft);};
      fields.append(button('创建空知识库',async event=>{
        if(!name.reportValidity())return;
        const control=event.currentTarget;control.disabled=true;
        try{const target=await ensureTarget(draft);if(visible(draft))await draft.bridge.viewDocument(target);}
        catch(error){message(draft,entry,error.message);}
        finally{control.disabled=false;}
      }));
    }
    if(entry.message)text(main,'p',entry.message,'hint').setAttribute('role','status');
    if(entry.step===2){settingsPanel(draft,entry,main);return;}
    if(entry.step===3){resultPanel(draft,entry,main);return;}
    text(main,'h2','选择数据源');
    const options=mk('div','knowledge-source-options');options.setAttribute('role','group');options.setAttribute('aria-label','资料来源');main.append(options);
    options.dataset.importPhase=1;
    for(const [key,icon,title]of sources){
      const control=button('',()=>choose(draft,key));
      control.dataset.knowledgeSource=key;control.classList.toggle('selected',draft.source===key);
      control.setAttribute('aria-pressed',String(draft.source===key));
      text(control,'span',icon,'knowledge-source-mark').setAttribute('aria-hidden','true');
      text(control,'span',title);options.append(control);
    }
    options.onkeydown=event=>{
      const keys=['ArrowLeft','ArrowRight','ArrowUp','ArrowDown'];
      if(!keys.includes(event.key))return;
      event.preventDefault();
      const index=sources.findIndex(([key])=>key===draft.source);
      const next=sources[(index+(keys.indexOf(event.key)%2?1:2))%3][0];
      choose(draft,next);host.querySelector('[data-knowledge-source="'+next+'"]')?.focus();
    };
    text(main,'h2',draft.source==='upload'?'选择本地资料':'连接并选择资料').dataset.importPhase=2;
    if(draft.source==='upload'){filesPanel(draft,entry,main);previousImports(draft,entry,main);return;}
    if(draft.source==='web'){
      const group=mk('div','actions knowledge-web-tools');group.setAttribute('role','group');group.setAttribute('aria-label','网页读取工具');
      main.append(group);
      for(const [key,title]of tools){
        const status=draft.connections?.[key]?.state;
        const choice=button(title+(status?' · '+availability[status]:''),()=>{draft.tool=key;persist(draft);render();});
        choice.setAttribute('aria-pressed',String(draft.tool===key));group.append(choice);
      }
    }
    if(!connectionPanel(draft,entry,main)){previousImports(draft,entry,main);return;}
    if(draft.source==='notion')notionPages(draft,entry,main);else webPanel(draft,entry,main);
    if(entry.items.length)listItems(draft,entry,main);
    if(entry.items.some(item=>item.status==='candidate')){
      const next=button('下一步',()=>{entry.step=2;refreshView(draft,entry);},true);
      next.dataset.confirmSources='';main.append(next);
    }
    if(entry.items.some(item=>item.doc))
      main.append(button('查看处理结果',()=>{entry.step=3;refreshView(draft,entry);schedule();}));
    previousImports(draft,entry,main);
  }
  return {open,leave,shouldResume,fileData,companyLabels,invalidLabels};
})();
