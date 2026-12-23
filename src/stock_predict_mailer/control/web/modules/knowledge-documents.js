/* Owner-scoped catalog, jobs and immutable document revisions. No source markup is executed. */
window.KnowledgeDocuments = (() => {
  const INDEX = {building:'构建中', ready:'混合索引可用', config_changed:'配置已更改', unbuilt:'尚未建立向量索引', disabled:'仅关键词'};
  const TYPES = {enable:'启用',disable:'停用',retry:'重试',cancel:'取消任务'};
  const REVISION = {edit:'修订正文',split:'拆分',merge:'合并',disable:'停用分段',enable:'启用分段',metadata:'修订标签',reparse:'重新解析'};
  const ICON = {library:'▣', reports:'▤', notes:'✎', research:'◎'};
  const issue = row => Boolean(row.failed || row.review || row.index_error || row.index_state === 'config_changed');
  const bytes = n => !Number.isFinite(n) ? '大小未记录' : n < 1024 ? n+' B' :
    n < 1048576 ? (n / 1024).toFixed(1)+' KiB' : (n / 1048576).toFixed(2)+' MiB';
  const unit = (n, suffix) => Number(n || 0).toLocaleString('zh-CN') + ' ' + suffix;
  function status(item, labels) {
    if (item.step === 'retired') return '已下架';
    if (item.step === 'disabled') return '已停用';
    if (item.step === 'attachment') return '视觉附件';
    if (item.status === 'ready' && !item.active) return '历史版本';
    return labels[item.status] || item.status;
  }

  function progress(host, done, total) {
    if(!total)return;
    const box=text(host,'div','','kb-job-progress');
    const bar=text(box,'progress','');bar.max=total;bar.value=done || 0;
    bar.setAttribute('aria-label','已完成分段数');
    text(box,'small',`${done || 0} / ${total} 段`,'hint');
  }
  function jobs(host, data, {labels,steps,open,apply}) {
    host.replaceChildren();
    if(!data.jobs?.length)text(host,'p','尚无导入任务。可在文档页添加资料。','empty');
    for(const job of data.jobs||[]) {
      const row=text(host,'article','','kb-job'), copy=text(row,'div','');
      text(copy,'strong',job.filename);
      text(copy,'small',[job.id.slice(0,8),fmt(job.updated||job.uploaded),steps[job.step]].filter(Boolean).join(' · '),'hint');
      if(job.error_message)text(copy,'p',job.error_message,job.status==='failed'?'error-text':'hint');
      const state=text(row,'div','');
      chip(state,status(job,labels),job.status==='failed'?'attention':'');
      progress(state,job.completed,job.total);
      const actions=text(row,'div','','actions');
      if(job.status!=='deleting')actions.append(action('查看版本',()=>open(job.id)));
      const op=allowed(job);
      if(op)actions.append(action(TYPES[op],()=>apply([job.id],op)));
    }
  }
  function indexes(host, data, cancel, limited=false) {
    host.replaceChildren();
    const labels={active:'当前使用',retired:'已被替换',building:'构建中',failed:'重建失败',cancelled:'已取消'};
    if(!data.length)text(host,'p','尚无向量索引。启用文档仍可使用关键词检索。','hint');
    for (const item of data.slice(0,limited ? 4 : 12)) {
      const row=text(host,'article','','kb-job'), copy=text(row,'div','');
      text(copy,'strong',[item.model || '关键词',item.model && '版本 '+item.version,item.dimension && item.dimension+' 维'].filter(Boolean).join(' · '));
      text(copy,'small',[item.id.slice(0,8),item.updated&&fmt(item.updated)].filter(Boolean).join(' · '),'hint');
      const details=text(copy,'details','');
      text(details,'summary','版本与配置指纹');
      text(details,'p','索引 ID '+item.id,'mono');
      text(details,'p','配置指纹 '+item.fingerprint,'mono');
      if(item.started)text(details,'p','构建开始 '+fmt(item.started),'hint');
      const state=text(row,'div','');
      chip(state,labels[item.status] || item.status,item.status==='active'?'good':item.status==='failed'?'attention':'');
      progress(state,item.completed,item.total);
      if(item.error && item.status!=='cancelled')text(state,'p',item.error,'error-text');
      if(item.status==='building')row.append(action('取消重建',()=>cancel(item.id)));
    }
    if(data.length>12 && !limited)host.append(action('查看更多构建记录',()=>indexes(host,data.slice(12),cancel)));
  }

  const modes = {general:'通用文本',parent_child:'父子分段',heading:'标题层级',financial:'财报与公告',qa:'问答对'};
  const tags = {companies:'主体',industries:'行业',topics:'主题',stock_codes:'股票代码',report_type:'报告类型',report_period:'所属期间'};
  const hints = {company:'主体',stock_code:'股票代码',period:'期间',report_period:'期间',report:'报告类型',report_type:'报告类型',
    published:'披露',unit:'单位',metric:'指标',change:'变动'};
  function revisions(host,item,submit) {
    const meta=item.metadata;
    const info=text(host,'div','','kb-doc-meta');
    const summary = [bytes(item.byte_size),meta.report_type,meta.report_period,meta.document_date&&'文档日期 '+meta.document_date,
      meta.available_date&&'资料可用 '+meta.available_date,meta.valid_to&&'有效至 '+meta.valid_to,
      item.published&&'入库发布 '+fmt(item.published)].filter(Boolean);
    for(const value of summary)chip(info,value);
    if(meta.revision_kind) {
      text(host,'p',[REVISION[meta.revision_kind],meta.revision_of&&'源版本 '+meta.revision_of.slice(0,8),
        meta.revised_at&&'人工修订 '+fmt(meta.revised_at)].filter(Boolean).join(' · '),'hint');
    }
    if(!item.enabled||meta.legacy)return;
    const box=text(host,'details','','kb-advanced kb-doc-changes');
    text(box,'summary','核对标签与重新解析');
    text(box,'p','人工修订会创建独立版本。核对主体、代码与报告期间后再保存，旧版本与原件会保留。','hint');
    const grid=text(box,'div','','kb-field-grid'), fields={};
    for (const [key,label] of Object.entries(tags)) {
      const field=text(grid,'label','','field');text(field,'span',label);
      const input=text(field,'input',''); input.dataset.label=key;
      if(key.startsWith('report_')) {
        input.maxLength=80; input.value=meta[key]||'';
      } else {
        input.value=(meta[key]||[]).join('，'); input.placeholder='多个值用逗号分隔';
      }
      fields[key]=input;
    }
    box.append(action('保存标签为新版本',()=>{
      const metadata={};
      for(const [key,input] of Object.entries(fields)) {
        const value=input.value.trim();
        if(key.startsWith('report_')){
          if(value!==(meta[key]||''))metadata[key]=value || null;
        }else {
          const list=value.split(/[,，、\n]/).map(v=>v.trim()).filter(Boolean);
          if(JSON.stringify(list)!==JSON.stringify(meta[key]||[]))metadata[key]=list;
        }
      }
      if(!Object.keys(metadata).length)throw new Error('标签没有变化。');
      return submit({action:'metadata',metadata});
    }));
    text(box,'h3','从原件重新解析');
    text(box,'p','重新读取本版本的加密原件。人工编辑、拆分、合并与停用状态将不再应用。','hint');
    const fields2=text(box,'div','','kb-field-grid');
    const modeLabel=text(fields2,'label','','field'); text(modeLabel,'span','分段模式');
    const mode=text(modeLabel,'select','');mode.id='knowledge-reparse-mode';
    for(const [value,label] of Object.entries(modes)) mode.add(new Option(label,value));
    mode.value=meta.segmentation?.mode||'general';
    const sizeLabel=text(fields2,'label','','field');text(sizeLabel,'span','每段字符上限');
    const size=text(sizeLabel,'input','');size.id='knowledge-reparse-size';size.type='number';size.min=400;size.max=4000;
    size.required=true;size.value=meta.chunk_size||1600;
    const overlapLabel=text(fields2,'label','','field');text(overlapLabel,'span','重叠字符数');
    const overlap=text(overlapLabel,'input','');overlap.type='number';overlap.min=0;overlap.required=true;
    overlap.value=meta.segmentation?.overlap??Math.min(160, Math.floor(size.value/10));
    size.oninput=()=>{overlap.max=Math.min(400,Math.floor(size.value/2));}; size.oninput();
    box.append(action('重新解析并建索引',()=>{
      if(!size.reportValidity()||!overlap.reportValidity())return;
      const segmentation={...meta.segmentation,mode:mode.value,overlap:Number(overlap.value)};
      if(mode.value==='parent_child')segmentation.parent_size=Math.max(Number(size.value),segmentation.parent_size||3200);
      return submit({action:'reparse',chunk_size:Number(size.value),segmentation});
    }));
  }

  function editChunk(article,chunk,index,op,submit) {
    article.querySelector('.kb-edit-chunk')?.remove();
    const form=text(article,'div','','kb-edit-chunk');
    const label=text(form,'label','','field');
    text(label,'span',op==='edit'?'修订文本 · 最多 4000 字符':'在正文中定位光标，按光标位置拆分');
    const area=text(label,'textarea','');area.rows=6;area.required=true;area.value=chunk.text;
    area.readOnly=op==='split';area.focus();
    const feedback=text(form,'p','','hint');
    const update=()=>{feedback.textContent=op==='split'?`拆分点 · 第 ${[...area.value.slice(0,area.selectionStart)].length} 字之后`:
      `${[...area.value].length} / 4000`;};
    for(const event of ['keyup','click','input','select'])area.addEventListener(event,update);
    update();
    const controls=text(form,'div','','actions');
    controls.append(action('提交新版本',()=>{
      if(!area.reportValidity())return;
      const value=area.value;
      if(op==='split'){
        const offset=[...value.slice(0,area.selectionStart)].length;
        if(!value.slice(0,area.selectionStart).trim()||!value.slice(area.selectionStart).trim())
          throw new Error('请在分段内部选择拆分位置，两段需各有正文。');
        return submit({action:op,index,offset});
      }
      if(!value.trim()||[...value].length>4000)throw new Error('正文须为 1–4000 个字符。');
      return submit({action:op,index,text:value});
    }),action('放弃修改',()=>{form.remove();article.querySelector('[data-edit]')?.focus();}));
  }

  function chunks(host,item,{submit,render,locate,focusOrdinal}) {
    const all=(item.chunks || []).map((chunk,ordinal)=>({chunk,ordinal}));
    for(const row of item.disabled_chunks||[])all.splice(row.index,0,{chunk:row.chunk,disabled:true});
    const entries=all.map((row,index)=>({...row,index}));
    const box=text(host,'section','','kb-chunks');
    const head=text(box,'div','','kb-spread');
    text(head,'h3',`清洗后的来源片段与定位 · ${all.length} 段`);
    const search=text(head,'input','');search.type='search';search.id='knowledge-chunk-search';
    search.placeholder='搜索正文、章节、原文或字段';search.setAttribute('aria-label',search.placeholder);
    const state=text(box,'p','','hint');state.role='status';
    const list=text(box,'div','','kb-chunk-list'), pager=text(box,'div','','actions');
    const editable=item.enabled&&!item.metadata.legacy, pageSize=12;
    // Citation ordinals count published chunks only. Disabled rows still occupy a place on the page.
    const target=Number.isInteger(focusOrdinal)?entries.findIndex(row=>row.ordinal===focusOrdinal):-1;
    let page=target<0?0:Math.floor(target/pageSize);
    function display() {
      const needle=search.value.trim().normalize('NFKC').toLowerCase();
      const filtered=needle?entries.filter(({chunk:c})=>[c.text,c.heading,c.original,JSON.stringify(c.fields),
        locate(c.location),c.parent_context].some(v=>String(v||'').normalize('NFKC').toLowerCase().includes(needle))):entries;
      list.replaceChildren();pager.replaceChildren();
      state.textContent=filtered.length?`匹配 ${filtered.length} 段 · 停用 ${item.disabled_chunks?.length||0} 段 · Token 为字符估算值`:
        needle?'没有符合条件的片段。':'尚未生成可查看的清洗片段。';
      for(const {chunk:c,index,ordinal,disabled} of filtered.slice(page*pageSize,(page+1)*pageSize)) {
        render(list,[c]);
        const article=list.lastElementChild;
        article.dataset.chunkIndex=index;
        if(index===target) {
          article.setAttribute('aria-current','true');
          article.tabIndex=-1;
        }
        if(disabled)article.classList.add('kb-chunk-off');
        const title=document.createElement('div');title.className='kb-spread';
        text(title,'strong',`分段 ${index+1} · ${disabled?'已停用':item.status==='ready'?'引用序号 '+(ordinal+1):'未发布'}`);
        const count=[...(c.text || '')], ascii=count.filter(ch=>ch.codePointAt(0)<128).length;
        const tokens=c.estimated_tokens??(count.length-ascii+Math.ceil(ascii/4));
        text(title,'small',`${count.length} 字符 · 约 ${tokens} Token${c.manual?' · 人工修订':''}`,'hint');
        if(index===target)text(title,'span','当前引用','kb-chip good');
        article.prepend(title);
        if(c.merged_locations)text(article,'p','合并位置 · '+c.merged_locations.map(locate).join(' / '),'hint');
        if(c.split_offset)text(article,'p','按源段第 '+c.split_offset+' 字后拆分','hint');
        for(const stamp of c.source_timing||[])text(article,'p',`资料时间下限 · ${stamp.text} · ${locate(stamp.location)}`,'hint');
        if(c.financial_hints?.length) {
          const panel=text(article,'details','','kb-clues');
          text(panel,'summary','财报线索 · '+c.financial_hints.length+' 项待核对');
          text(panel,'p','线索按原文位置提取，请逐项核对。点击可在正文中定位。','hint');
          for(const hint of c.financial_hints) {
            if(count.slice(hint.start,hint.end).join('')!==hint.text)continue;
            const link=action((hints[hint.kind]||hint.kind)+' · '+hint.text,()=>{
              const source=article.querySelector('.source-text');
              source.replaceChildren(count.slice(0,hint.start).join(''));
              const mark=text(source,'mark',hint.text);
              source.append(count.slice(hint.end).join(''));
              mark.scrollIntoView({block:'center'});
            });
            panel.append(link);
          }
        }
        if(!editable)continue;
        const actions=text(article,'div','','actions kb-chunk-actions');
        if(!disabled && !c.qa && !Object.keys(c.fields||{}).length) {
          const edit=action('编辑',()=>editChunk(article,c,index,'edit',submit));edit.dataset.edit='';
          actions.append(edit,action('拆分',()=>editChunk(article,c,index,'split',submit)));
          const next=entries[index+1];
          if(next && !next.disabled && !next.chunk.qa && !Object.keys(next.chunk.fields||{}).length &&
             ['heading','data_date','normalized_fields','source_timing'].every(k=>JSON.stringify(c[k])===JSON.stringify(next.chunk[k])) &&
             ['page','sheet','slide'].every(k=>c.location?.[k]===next.chunk.location?.[k]))
            actions.append(action('与下一段合并',()=>submit({action:'merge',index})));
        }
        const op=disabled?'enable':'disable';
        actions.append(action(REVISION[op],()=>submit({action:op,index})));
        if(Object.keys(c.fields||{}).length)text(actions,'small','结构化行请在原文件中修改并重新上传。','hint');
        if(c.qa)text(actions,'small','请在原件中修改问答后重新上传，保留对应位置。','hint');
      }
      if(filtered.length>pageSize){
        if(page)pager.append(action('上一页',()=>{page--;display();head.scrollIntoView();}));
        text(pager,'span',`${page+1} / ${Math.ceil(filtered.length/pageSize)}`);
        if((page+1)*pageSize<filtered.length)pager.append(action('下一页',()=>{page++;display();head.scrollIntoView();}));
      }
    }
    search.oninput=()=>{page=0;display();};display();
    return list.querySelector('[aria-current=true]');
  }

  function allowed(row) {
    if (row.enabled) return 'disable';
    if (row.active && row.step === 'disabled') return 'enable';
    if (row.status === 'failed' || row.status === 'cancelled') return 'retry';
    if (row.status === 'pending' || row.status === 'processing') return 'cancel';
    return '';
  }
  function chip(host, label, tone='') {
    return text(host,'span',label,'kb-chip '+tone);
  }
  function catalog(libraries, {open, manage, available, loading}) {
    const list = $('knowledge-library-cards'), summary = $('knowledge-catalog-summary');
    const input = $('knowledge-library-query'), filter = $('knowledge-library-filter');
    const query = input.value.trim().normalize('NFKC').toLowerCase();
    const visible = row => {
      if (filter.value === 'archived' ? !row.archived : row.archived) return false;
      if (filter.value === 'attention' && !issue(row)) return false;
      if (filter.value === 'ready' && !row.active_count) return false;
      if (filter.value === 'empty' && row.total) return false;
      return !query || [row.name,row.description,row.active_model,row.embedding_model].some(v =>
        String(v || '').normalize('NFKC').toLowerCase().includes(query));
    };
    const primary = $('knowledge-open-card'), main = primary.closest('article');
    list.replaceChildren();
    main.hidden = true;
    const active = libraries.filter(row => !row.archived);
    const rows = available ? libraries.filter(visible) : [];
    $('knowledge-first-steps').hidden = !available || loading || Boolean(query || filter.value || !active.length || active.some(r => r.total));
    summary.textContent = !available ? '' : loading && !libraries.length ? '正在读取知识库…' :
      `共 ${active.length} 个库 · ${unit(active.reduce((n,r) => n + r.active_count,0),'份启用文档')} · ${active.filter(issue).length} 个库待处理`;
    $('knowledge-library-empty').hidden = !available || loading || rows.length > 0;
    for (const row of rows) {
      const isDefault = row.id === 'default';
      const outer = isDefault ? main : text(list, 'article', '', 'kb-library');
      outer.hidden = false;
      const button = isDefault ? primary : action(row.name, () => row.archived ? manage(row,'restore') : open(row.id));
      button.className = 'knowledge-base-card';
      button.replaceChildren();
      button.dataset.libraryId = row.id;
      button.setAttribute('aria-label', (row.archived ? '恢复知识库 ' : '打开知识库 ')+row.name);
      text(button,'span',ICON[row.icon] || ICON.library,'knowledge-base-icon').setAttribute('aria-hidden','true');
      const copy = text(button,'span','','knowledge-base-copy');
      text(copy,'strong',row.name);
      const desc = text(copy,'small',row.description || (isDefault ? '存放日常笔记、公告与研究资料' : '未填写描述'),'hint kb-lib-description');
      const counts = text(button,'span',`${unit(row.active_count,'份文档')} · ${unit(row.chunks,'个分段')} · ${unit(row.total,'个版本')}`,'kb-lib-count');
      if (isDefault) {
        desc.id = 'knowledge-card-description'; counts.id = 'knowledge-card-count';
      }
      const state = text(button, 'span', '', 'kb-lib-state');
      chip(state, row.archived ? '已归档' : INDEX[row.index_state] || '索引状态未知',
        !row.archived && row.index_state === 'ready' ? 'good' : issue(row) ? 'attention' : '');
      text(state,'small', [row.active_model || row.embedding_model,row.dimension && row.dimension+' 维'].filter(Boolean).join(' · '),'hint');
      const alerts = [row.failed && row.failed+' 失败',row.review && row.review+' 待审阅',row.waiting && row.waiting+' 处理中',
        row.disabled && row.disabled+' 停用',row.index_error && '重建异常 · '+row.index_error].filter(Boolean);
      if (alerts.length) text(button,'span',alerts.join(' · '),'kb-lib-alert');
      text(button,'small',row.updated ? '更新于 '+fmt(row.updated) : '尚未导入资料','hint kb-updated');
      const menu = document.createElement('details');
      menu.className = 'kb-library-menu';
      const more = text(menu,'summary','•••');
      more.setAttribute('aria-label','更多操作 · '+row.name);
      const panel = text(menu,'div','');
      const add = (label, mode) => panel.append(action(label, () => {menu.open = false;return manage(row, mode);}));
      if (!row.archived) {
        add('添加资料','import'); add('召回测试','search'); add('查看任务','pipeline'); add('修改设置','processing');
      }
      if (!isDefault) {
        add(row.archived ? '恢复知识库' : '归档知识库', row.archived ? 'restore' : 'archive');
        if (!row.total) add('删除空库','delete');
      }
      menu.ontoggle = () => {
        if (menu.open) document.querySelectorAll('.kb-library-menu[open]').forEach(node => {if(node!==menu) node.open=false;});
      };
      menu.onkeydown = e => {if(e.key==='Escape'){menu.open=false;more.focus();}};
      menu.onfocusout = e => {if(e.relatedTarget && !menu.contains(e.relatedTarget))menu.open=false;};
      outer.replaceChildren(button, menu);
    }
  }

  function table(host, rows, {name, detail, labels, steps, selected, apply}) {
    const toolbar = $('knowledge-batch');
    const columns = ['文档与来源','版本与标签','资料时间','处理与索引','操作'];
    toolbar.replaceChildren();
    toolbar.hidden = !rows.length;
    const ids = new Set(rows.filter(allowed).map(row => row.id));
    for (const id of selected) if (!ids.has(id)) selected.delete(id);
    if (!rows.length) return;
    const summary = text(toolbar,'span','','hint'); summary.role = 'status';
    const buttons = Object.entries(TYPES).map(([key,label]) => {
      const button = action(label, () => apply([...selected], key));
      button.dataset.batch = key;
      toolbar.append(button);
      return button;
    });
    const clear = action('清除选择',()=>{selected.clear();refresh();}); toolbar.append(clear);
    const table = text(host,'table','','knowledge-documents-table');
    const head = table.createTHead().insertRow();
    const all = text(text(head,'th',''),'input',''); all.type='checkbox'; all.setAttribute('aria-label','选择已显示的可操作版本，最多 50 个');
    all.onchange = () => {
      selected.clear();
      if (all.checked) for (const id of [...ids].slice(0,50)) selected.add(id);
      refresh();
    };
    for(const label of columns) text(head,'th',label).scope='col';
    const body = table.createTBody(), checks = [];
    function refresh() {
      all.disabled = ids.size === 0;
      all.checked = ids.size > 0 && selected.size === Math.min(50,ids.size);
      all.indeterminate = selected.size > 0 && !all.checked;
      checks.forEach(({input,row}) => {
        input.checked = selected.has(row.id);
        input.disabled = !ids.has(row.id) || (!input.checked && selected.size>=50);
        input.closest('tr').classList.toggle('kb-selected',input.checked);
      });
      const modes = new Set(rows.filter(r => selected.has(r.id)).map(allowed));
      toolbar.hidden = !selected.size;
      summary.textContent = `已选 ${selected.size} / 50${modes.size>1?' · 请选择可执行相同操作的版本':''}`;
      for (const button of buttons) button.disabled = modes.size!==1 || !modes.has(button.dataset.batch);
    }
    for (const item of rows) {
      const row = body.insertRow(); row.dataset.documentId = item.id;
      const input = text(row.insertCell(),'input',''); input.type = 'checkbox';
      input.setAttribute('aria-label','选择 '+name(item)+' · '+item.id.slice(0,8));
      input.onchange = () => {if (input.checked) selected.add(item.id); else selected.delete(item.id); refresh();};
      checks.push({input,row:item});
      const title = row.insertCell(), meta = item.metadata || {};
      const open = action(name(item), () => detail(item.id));
      open.classList.add('kb-document-name'); title.append(open);
      const fileInfo=text(title,'small','','hint');
      const ext=item.filename.match(/\.([a-z0-9]{1,5})$/i)?.[1].toUpperCase() || '文件';
      const icon=text(fileInfo,'span',ext,'kb-file-icon');
      icon.setAttribute('role','img');
      icon.setAttribute('aria-label','文件格式 '+ext);
      fileInfo.append(' '+bytes(item.byte_size)+' · '+(meta.source || '本机上传'));
      if(item.filename!==name(item)) text(title,'small',item.filename,'hint');
      const edition = row.insertCell();
      text(edition,'span',item.id.slice(0,8),'kb-version').title=item.id;
      const tags = [...(meta.companies||[]),...(meta.stock_codes||[]),...(meta.topics||[]),meta.report_type,meta.report_period].filter(Boolean);
      if(tags.length)text(edition,'small',tags.slice(0,4).join(' · ')+(tags.length>4?' …':''),'hint').title=tags.join(' · ');
      const when = row.insertCell();
      text(when,'span','可用 '+(meta.available_at ? fmt(meta.available_at) : meta.available_date || '未标注'));
      if(meta.document_date) text(when,'small','文档 '+meta.document_date,'hint');
      text(when,'small','上传 '+fmt(item.uploaded),'hint');
      if(item.updated)text(when,'small','更新 '+fmt(item.updated),'hint');
      const state = row.insertCell();
      chip(state,status(item,labels),item.enabled?'good':item.status==='failed'?'attention':'');
      if(item.chunk_count) text(state,'small',`${item.chunk_count} 段 · 向量 ${item.vector_count || 0}/${item.chunk_count}`,'hint');
      if(item.needs_review && item.status!=='review') text(state,'small','有解析提醒','kb-lib-alert');
      if(item.error_message || item.status==='processing')text(state,'small',item.error_message || steps[item.step],'hint');
      const operations = row.insertCell();
      operations.append(action('查看详情',()=>detail(item.id)));
      const op = allowed(item);
      if(op)operations.append(action(TYPES[op],()=>apply([item.id],op)));
    }
    refresh();
  }

  return {INDEX,TYPES,REVISION,modes,catalog,table,allowed,status,jobs,indexes,revisions,chunks};
})();
