/* Plugin cards and workspace-local GitHub imports for both console views. */
globalThis.PonyPluginBoard=(()=>{
  const KEY='stock_predict_mailer.plugin.board.v1';
  const desktop=matchMedia('(min-width: 761px)');
  const KINDS={market_source:'行情源',chart_renderer:'图表绘制',report_renderer:'页面渲染',notifier:'通知渠道',exporter:'数据导出'};
  const CAPABILITIES={quotes:'行情报价',candles:'走势图',bars:'历史日线',html:'HTML 报告',text:'纯文本报告',send:'邮件投递',csv:'CSV',json:'JSON',parquet:'Parquet',line:'时间序列折线',bar:'同时间点分组对比'};
  const PAGE_DESCRIPTIONS={report_dashboard:'汇总上游模型、事实和图表',report_evidence:'按事实列出来源和观测时间'};
  const MARKS={market_source:'行',chart_renderer:'图',report_renderer:'页',notifier:'邮',exporter:'出'};
  let cache=null,pending=null,observer=null,hallMounted=false,focusMounted=false;
  let renderWorkspace;

  async function load(force){
    if(cache&&!force)return cache;
    if(pending)return pending;
    pending=api('plugins','GET',undefined,AbortSignal.timeout(10000))
      .then(body=>{cache=body;return body;}).finally(()=>{pending=null;});
    return pending;
  }
  const saved=()=>{try{return JSON.parse(localStorage.getItem(KEY))||{};}catch{return{};}};
  const remember=map=>{try{localStorage.setItem(KEY,JSON.stringify(map));}catch{}};

  function githubSource(plugin) {
    const source=document.createElement('a');
    source.href=plugin.github_url;source.target='_blank';source.rel='noopener noreferrer';
    source.textContent='GitHub ↗';source.title=plugin.github_url;
    return source;
  }

  function declarationActions(plugin) {
    const actions=document.createDocumentFragment();
    function command(action,title) {
      const button=document.createElement('button');
      button.type='button';
      button.dataset.declaration=action;
      button.className='tools-card-button';
      button.textContent=title;
      button.onclick=()=>openDeclaration(plugin,action,title);
      actions.append(button);
    }
    if(!plugin)command('local','导入本地声明');
    else {
      command(plugin.github_url?'update':'local',plugin.github_url?'检查更新':'更新声明');
      if(plugin.previous_sha256)command('rollback','回退上一版');
      command(plugin.available?'disable':'enable',plugin.available?'停用':'启用');
    }
    return actions;
  }

  function renderImpact(host, {impact,after}) {
    const labels = {format:'文件格式',delimiter:'分隔符',bom:'UTF-8 BOM',indent:'JSON 缩进'};
    const describe = (key,value) => {
      if (key==='format') return value.toUpperCase();
      if (key==='delimiter') return {',':'逗号',';':'分号','\t':'制表符'}[value];
      if (key==='bom') return value?'写入':'不写入';
      return value ? value+' 个空格' : '无缩进';
    };
    const notes = {
      install:'首次安装，仅使用工作台内置的导出功能。',
      enable:'启用后可再次导出，文件格式保持不变。',
      disable:'停用后无法使用此插件导出，已生成的文件仍可读取。',
      reader:'读取方式可能变化。请在确认前核对下游导入设置。',
      layout:'仅缩进变化。JSON 数据结构不变，文件内容的校验值可能变化。',
      unchanged:'生效的导出选项不变。'
    };
    host.replaceChildren();
    host.dataset.exportImpact=impact.level;
    host.className=impact.level==='reader'?'note warn':'hint';
    const note=document.createElement('strong');
    note.textContent=notes[impact.level];
    host.append(note);
    for (const {field,before,after} of impact.changes) {
      const line=document.createElement('div');
      line.textContent=labels[field]+' · '+describe(field,before)+' → '+describe(field,after);
      host.append(line);
    }
    host.hidden=false;
    return after.format==='csv'
      ? 'CSV · '+describe('delimiter',after.delimiter ?? ',')+'分隔 · '+describe('bom',after.bom)+' UTF-8 BOM'
      : 'JSON 数组 · '+describe('indent',after.indent);
  }

  function openDeclaration(plugin,action,title) {
    const dialog=document.createElement('dialog'), scope=AnalysisMode.capture();
    dialog.className='plugin-dialog workflow-run-dialog';
    dialog.setAttribute('aria-label',title);
    dialog.innerHTML=`<form>
      <h3></h3>
      <p class="hint">只支持声明式 JSON 或 CSV 数据导出。操作影响当前工作区后续导出，不改变历史文件。更新保留上一版，回退后不可撤销。</p>
      <label>清单文件（UTF-8，最多 8 KiB）<input type="file" accept=".json,application/json"></label>
      <label>或粘贴声明 JSON<textarea name="manifest" rows="5" required></textarea></label>
      <div data-preview hidden></div>
      <p role="status" class="hint"></p>
      <div class="actions"><button class="btn primary" type="submit">预检</button>
        <button type="button" class="btn" data-close>关闭</button></div></form>`;
    const form=dialog.querySelector('form'), raw=form.elements.manifest, file=form.querySelector('input');
    const submit=form.querySelector('[type=submit]'),status=form.querySelector('[role=status]');
    form.querySelector('h3').textContent=title+(plugin?' · '+plugin.label:'');
    raw.placeholder='{"id":"export_sample","kind":"exporter","label":"示例导出","api_version":1,"export":{"format":"json"}}';
    for(const field of [raw,file])field.parentElement.hidden=field.disabled=action!=='local';
    const current=()=>dialog.open && AnalysisMode.current(scope);
    const impact=form.querySelector('[data-preview]');
    let preview=null, generation=0;
    function reset(){
      impact.hidden=true;impact.replaceChildren();delete impact.dataset.exportImpact;
      generation++;preview=null;submit.textContent='预检';submit.disabled=false;status.textContent='';
    }
    raw.oninput=reset;
    file.onchange=async()=>{
      reset();
      const source=file.files[0], ticket=generation;
      if(!source)return;
      raw.value='';file.value='';
      try{
        if(source.size>8192)throw Error('文件超过 8 KiB。');
        const content=new TextDecoder('utf-8',{fatal:true}).decode(await source.arrayBuffer());
        if(current() && ticket===generation)raw.value=content;
      }catch(error){if(current() && ticket===generation)status.textContent=error.message;}
    };
    form.onsubmit=async event=>{
      event.preventDefault();
      if(!current() || submit.disabled)return;
      const applying=Boolean(preview);
      const payload=action==='local'?{action,manifest:raw.value}:{action,id:plugin.id};
      if(applying)payload.expected=preview.expected;
      raw.readOnly=file.disabled=submit.disabled=true;
      status.textContent=applying?'正在确认变更…':'正在校验声明…';
      try{
        const result=await api('plugins/declarations/'+(applying?'apply':'preview'),'POST',payload,AbortSignal.timeout(20000),scope);
        if(applying){
          submit.hidden=true;
          status.textContent='已保存，正在刷新目录…';
          const body=await refresh();
          if(document.body.dataset.view==='tools')await ToolsCenter.refresh(body);
          dialog.close();
          return;
        }
        if(!current())return;
        if(plugin && (plugin.id!==result.id || plugin.manifest_sha256!==result.expected.current))
          throw Error('清单标识或版本不一致，请刷新目录并选择同一插件。');
        if(!result.changed){status.textContent='内容和状态均无变化。';return;}
        const stamp=value=>value?.slice(0,12)||'未安装';
        const target=renderImpact(impact,result);
        const enabled=result.enabled===result.expected.enabled && result.before
          ? (result.enabled?'保持启用':'保持停用') : (result.enabled?'确认后启用':'确认后停用');
        status.textContent=[result.label+' ('+result.id+')',stamp(result.expected.current)+' → '+stamp(result.expected.candidate),
          target, enabled].join(' · ');
        preview=result;submit.textContent='确认'+title;
      }catch(error){
        reset();
        status.textContent=(submit.hidden?'已保存，请手动刷新目录。':'')+error.message;
      }finally{raw.readOnly=false;file.disabled=action!=='local';submit.disabled=false;}
    };
    form.querySelector('[data-close]').onclick=()=>dialog.close();
    dialog.onclose=()=>dialog.remove();
    document.body.append(dialog);dialog.showModal();
  }

  function removePlugin(plugin,container) {
    const button=document.createElement('button');
    button.type='button';button.textContent='移除';
    button.setAttribute('aria-label',`移除插件 ${plugin.label}`);
    button.onclick=()=>{
      if(confirm(`移除插件“${plugin.label}”？`))
        mutate(container,button,`plugins/github/${encodeURIComponent(plugin.id)}`,'DELETE',undefined,'插件已移除');
    };
    return button;
  }

  function card(plugin,container){
    const node=document.createElement('article');
    node.className='plugin-card';
    node.dataset.pluginId=plugin.id;
    node.dataset.state=plugin.available?'ok':'warn';
    node.innerHTML='<header><span class="plugin-dot" aria-hidden="true"></span><strong></strong><code></code></header>'+
      '<p class="plugin-kind"></p><ul class="plugin-caps"></ul><p class="plugin-meta"></p>';
    node.querySelector('strong').textContent=plugin.label;
    node.querySelector('code').textContent=plugin.id;
    node.querySelector('.plugin-kind').textContent=`${KINDS[plugin.kind]||plugin.kind}${plugin.default?' · 默认链':''}`;
    const caps=node.querySelector('.plugin-caps');
    for(const capability of plugin.capabilities){const item=document.createElement('li');item.textContent=capability;caps.append(item);}
    const missing=plugin.requires.length?` · 需 ${plugin.requires.join(', ')}`:'';
    const meta=node.querySelector('.plugin-meta');
    if(plugin.manifest_sha256){
      meta.append(plugin.github_url?githubSource(plugin):'本地声明',` · ${plugin.manifest_sha256.slice(0,8)} `,removePlugin(plugin,container));
    }else{
      const signature=plugin.module_digest?.slice(0,8)||'—';
      meta.textContent=`${plugin.available?'可用':'缺依赖'}${missing} · 模块 ${signature}`;
      node.title=`${plugin.id}\n${plugin.module}`;
    }
    meta.append(PluginDetails.button(plugin.id));
    return node;
  }

  function inventoryCard(plugin,container) {
    const node=document.createElement('article');
    node.className='plugin-entry';node.dataset.pluginId=plugin.id;node.dataset.kind=plugin.kind;
    const main=document.createElement('div');main.className='plugin-entry-main';
    const mark=text(main,'span',MARKS[plugin.kind]||'件','plugin-entry-mark');mark.setAttribute('aria-hidden','true');
    const copy=document.createElement('div');copy.className='plugin-entry-copy';
    text(copy,'h3',plugin.label);
    text(copy,'p',PAGE_DESCRIPTIONS[plugin.id]||plugin.capabilities.map(value=>CAPABILITIES[value]||value).join(' · '));
    if(plugin.requires.length) text(copy,'p',`依赖 ${plugin.requires.join('、')}`,'plugin-entry-deps');
    main.append(copy);
    const kind=text(main,'span',KINDS[plugin.kind]||plugin.kind,'plugin-entry-kind');
    kind.title=plugin.problems.join('；');
    const foot=document.createElement('footer');foot.className='plugin-entry-foot';
    const digest=(plugin.manifest_sha256||plugin.module_digest)?.slice(0,8);
    const identifier=text(foot,'code',plugin.id);identifier.title=digest?`${plugin.id} · ${digest}`:plugin.id;
    const meta=document.createElement('div');meta.className='plugin-entry-meta';
    meta.append(PluginDetails.button(plugin.id));
    if(plugin.default)text(meta,'span','默认行情链');
    const state=text(meta,'span',plugin.available?'可用':plugin.manifest_sha256?'已停用':'缺依赖','plugin-entry-state');state.dataset.available=String(plugin.available);
    if(plugin.manifest_sha256)meta.append(plugin.github_url?githubSource(plugin):'本地声明',declarationActions(plugin),removePlugin(plugin,container));
    else text(meta,'span','内置');
    const kindForNode=plugin.kind==='chart_renderer'?'chart':plugin.kind==='report_renderer'&&plugin.capabilities.includes('html')?'report':null;
    if(kindForNode && plugin.available){
      const use=text(meta,'button','应用到流程');use.type='button';
      use.setAttribute('aria-label',`将${plugin.label}应用到流程`);
      use.onclick=async()=>{
        const scope=AnalysisMode.capture(), dialog=container.closest('dialog');
        await window.DesktopWorkbench?.ensureToolCatalog();
        if(!AnalysisMode.current(scope) || !dialog.open)return;
        if(window.DesktopWorkbench?.useRenderer(kindForNode,plugin.id))container.closest('dialog').close();
        else container.querySelector('.plugin-feedback').textContent='请打开可编辑的预测分析流程，并确认节点目录已加载且画布仍可添加节点。';
      };
    }
    foot.append(meta);node.append(main,foot);return node;
  }

  async function mutate(container,button,path,method,body,success){
    let status=container.querySelector('.plugin-feedback'), changed=false;
    button.disabled=true;
    status.textContent=method==='POST'?'正在从 GitHub 获取插件…':'正在移除插件…';
    try{
      await api(path,method,body);
      changed=true;
      status.textContent=success;
      await refresh();
      status=container.querySelector('.plugin-feedback');
      status.textContent=success;
      return true;
    }catch(error){
      const message=changed?`${success}，列表刷新失败`:'操作失败';
      status.textContent=`${message}。 ${error.message}`;
    }finally{
      button.disabled=false;
    }
  }

  async function refresh(){
    if(pending)await pending.catch(()=>{});
    cache=null;
    const body=await load(true);
    const hall=document.getElementById('plugin-board-hall');
    if(hall?.dataset.state==='ready')fill(hall,body);
    renderWorkspace?.(body);
    return body;
  }

  function githubForm(container){
    const details=document.createElement('details');
    details.className='plugin-github';
    details.innerHTML='<summary>从 GitHub 添加</summary><form>'+
      '<label>GitHub 仓库地址 <input name="url" type="url" required maxlength="256" placeholder="https://github.com/owner/repo"></label>'+
      '<button type="submit">添加插件</button></form>'+
      '<p class="plugin-board-hint">仓库默认分支的根目录需包含 stock-predict-mailer-plugin.json。</p>';
    const form=details.querySelector('form');
    form.onsubmit=async event=>{
      event.preventDefault();
      if(await mutate(container,form.querySelector('button'),'plugins/github','POST',{url:form.elements.url.value},'插件已添加')){
        form.reset();details.open=false;
      }
    };
    return details;
  }

  function head(body,container){
    const line=document.createElement('div');
    line.className='plugin-board-head';
    line.innerHTML='<strong>插件</strong><span></span><button type="button">刷新</button>';
    const chain=body.source_chain.join(' → ')||'—';
    const text=body.problems.length?body.problems.join('；'):`默认链 ${chain} · 日线 ${body.candles_from||'无'}`;
    line.querySelector('span').textContent=text;
    line.dataset.state=body.ok?'ok':'warn';
    line.querySelector('button').onclick=()=>refresh().catch(error=>{
      container.querySelector('[role="status"]').textContent=`刷新失败。 ${error.message}`;
    });
    return line;
  }

  function fill(container,body){
    container.replaceChildren();
    const status=document.createElement('p');
    status.className='plugin-feedback';
    status.setAttribute('role','status');
    container.append(head(body,container),githubForm(container),status);
    const grid=document.createElement('div');
    grid.className='plugin-cards';
    grid.append(...body.plugins.map(plugin=>card(plugin,container)));
    container.append(grid);container.dataset.state='ready';
  }

  function fillLayout(grid,plugins,container) {
    const spots=saved();
    grid.replaceChildren(...plugins.map((plugin,index)=>{
      const node=card(plugin,container);
      const fallback={x:12+(index%3)*232,y:12+Math.floor(index/3)*128};
      const spot=spots[plugin.id]||fallback;
      node.style.left=spot.x+'px';
      node.style.top=spot.y+'px';
      node.addEventListener('pointerdown',event=>drag(event,node,plugin.id));
      return node;
    }));
  }

  function drag(event,node,id){
    if(event.button!==0||!node.parentElement||event.target.closest('a,button'))return;
    event.preventDefault();
    const origin={x:event.clientX,y:event.clientY,left:parseFloat(node.style.left)||0,top:parseFloat(node.style.top)||0};
    node.setPointerCapture(event.pointerId);
    node.dataset.dragging='true';
    const move=step=>{
      node.style.left=Math.max(0,origin.left+step.clientX-origin.x)+'px';
      node.style.top=Math.max(0,origin.top+step.clientY-origin.y)+'px';
    };
    const stop=()=>{
      node.removeEventListener('pointermove',move);
      node.removeEventListener('pointerup',stop);
      node.removeEventListener('pointercancel',stop);
      delete node.dataset.dragging;
      const map=saved();
      map[id]={x:parseFloat(node.style.left)||0,y:parseFloat(node.style.top)||0};
      remember(map);
    };
    node.addEventListener('pointermove',move);
    node.addEventListener('pointerup',stop);
    node.addEventListener('pointercancel',stop);
  }

  async function fillWorkflowTools(host,dialog){
    host.textContent='正在读取工作流工具…';
    try {
      const catalog=await window.ToolsCenter.loadWorkflowCatalog();
      host.replaceChildren();
      for (const [id,spec] of Object.entries(catalog.nodes.tool?.options||{})) {
        const tool=document.createElement('article');tool.className='plugin-tool-entry';
        const copy=document.createElement('div');
        text(copy,'h3',spec.label);text(copy,'p',spec.detail);
        const button=document.createElement('button');
        button.type='button';
        button.textContent='添加到画布';
        button.setAttribute('aria-label',`添加${spec.label}节点`);
        button.onclick=async()=>{
          const scope=AnalysisMode.capture();
          await window.DesktopWorkbench?.ensureToolCatalog();
          if(!AnalysisMode.current(scope) || !dialog.open)return;
          if (window.DesktopWorkbench?.addBuiltinTool?.(id)) dialog.close();
          else dialog.querySelector('.plugin-feedback').textContent='请打开可编辑的预测分析流程，并确认节点目录已加载且画布仍可添加节点。';
        };
        tool.append(copy,button);host.append(tool);
      }
      if(!host.childElementCount) host.textContent='暂无可用的工作流工具。';
    } catch(error) {host.textContent=error.message;}
  }

  function workspace(dialog) {
    dialog.classList.add('plugin-workspace');
    dialog.innerHTML=`<div id="plugin-board-focus" class="plugin-board">
      <header class="plugin-workspace-head">
        <h2 id="plugin-title-focus">插件管理</h2>
        <div class="plugin-workspace-tabs" role="group" aria-label="插件管理视图">
          <button type="button" data-plugin-view="catalog" aria-controls="plugin-catalog">插件 <span data-plugin-count></span></button>
          <button type="button" data-plugin-view="tools" aria-controls="plugin-tools">工作流工具</button>
          <button type="button" data-plugin-view="layout" aria-controls="plugin-layout">卡片布局</button>
        </div>
        <div class="plugin-workspace-actions"><button type="button" data-plugin-refresh>刷新</button><button type="button" data-close>返回画布</button></div>
      </header>
      <p class="plugin-feedback" role="status"></p>
      <div class="plugin-workspace-content">
        <section id="plugin-catalog" data-plugin-pane="catalog" aria-label="插件列表">
          <div class="plugin-filters">
            <select aria-label="插件类别" data-plugin-kind><option value="">全部类别</option></select>
            <select aria-label="插件来源" data-plugin-source><option value="">全部来源</option><option value="builtin">内置</option><option value="github">GitHub</option><option value="local">本地声明</option></select>
            <input type="search" aria-label="搜索插件" placeholder="搜索名称、标识或能力" data-plugin-search>
            <span data-plugin-matches role="status"></span>
          </div>
          <div class="plugin-inventory" data-plugin-list></div>
          <p data-plugin-empty class="plugin-workspace-empty" hidden>没有符合当前筛选条件的插件。</p>
          <p data-plugin-diagnostics class="plugin-workspace-diagnostics"></p>
        </section>
        <section id="plugin-tools" data-plugin-pane="tools" aria-label="工作流工具" class="plugin-inventory" hidden></section>
        <section id="plugin-layout" data-plugin-pane="layout" aria-label="自定义卡片布局" data-draggable="true" hidden>
          <p class="hint">拖动卡片以调整位置，布局保存在当前浏览器。</p><div class="plugin-cards"></div>
        </section>
      </div></div>`;
    const board=dialog.querySelector('#plugin-board-focus');
    const kind=board.querySelector('[data-plugin-kind]'), source=board.querySelector('[data-plugin-source]'), search=board.querySelector('[data-plugin-search]');
    const list=board.querySelector('[data-plugin-list]'), tools=board.querySelector('#plugin-tools'), grid=board.querySelector('#plugin-layout .plugin-cards');
    const status=board.querySelector('.plugin-feedback');
    const importer=githubForm(board), refreshButton=board.querySelector('[data-plugin-refresh]');
    importer.querySelector('summary').textContent='＋ 从 GitHub 导入';
    const importFields=document.createElement('div');importFields.className='plugin-import-fields';
    importFields.append(importer.querySelector('form'),importer.querySelector('p'));importer.append(importFields);
    refreshButton.before(declarationActions(),importer);
    for(const [value,label] of Object.entries(KINDS))kind.add(new Option(label,value));

    let plugins=[], view='catalog';
    function drawCatalog() {
      const query=search.value.trim().toLowerCase();
      const matches=plugins.filter(plugin=>{
        const origin=plugin.manifest_sha256?plugin.source:'builtin';
        return (!kind.value||plugin.kind===kind.value)&&(!source.value||origin===source.value)&&
          [plugin.label,plugin.id,KINDS[plugin.kind],plugin.github_url,...plugin.capabilities.map(value=>CAPABILITIES[value]||value),...plugin.capabilities].join(' ').toLowerCase().includes(query);
      });
      list.replaceChildren(...matches.map(plugin=>inventoryCard(plugin,board)));
      board.querySelector('[data-plugin-matches]').textContent=matches.length===plugins.length?'':`${matches.length} 个匹配`;
      board.querySelector('[data-plugin-empty]').hidden=board.dataset.state!=='ready'||Boolean(matches.length);
    }
    function select(name) {
      view=name;
      for(const control of board.querySelectorAll('[data-plugin-view]')) control.setAttribute('aria-pressed',String(control.dataset.pluginView===name));
      for(const pane of board.querySelectorAll('[data-plugin-pane]')) pane.hidden=pane.dataset.pluginPane!==name;
      if(name==='tools')fillWorkflowTools(tools,dialog);
      if(name==='layout')fillLayout(grid,plugins,board);
    }
    kind.onchange=source.onchange=search.oninput=drawCatalog;
    for(const button of board.querySelectorAll('[data-plugin-view]')) button.onclick=()=>select(button.dataset.pluginView);
    refreshButton.onclick=async()=>{
      refreshButton.disabled=true;status.textContent='正在刷新插件…';
      try{await refresh();status.textContent='插件列表已刷新。';}
      catch(error){status.textContent=`刷新失败。 ${error.message}`;}
      finally{refreshButton.disabled=false;}
    };
    select('catalog');
    renderWorkspace=body=>{
      plugins=body.plugins;board.dataset.state='ready';
      board.querySelector('[data-plugin-count]').textContent=plugins.length;
      board.querySelector('[data-plugin-diagnostics]').textContent=body.problems.length?body.problems.join('；'):`当前行情链  ${body.source_chain.join(' → ')||'—'}`;
      drawCatalog();
      if(view==='layout')fillLayout(grid,plugins,board);
    };
    return board;
  }

  function mountDialog(toolbar,professional){
    const button=document.createElement('button');
    button.type='button';
    if(!professional)button.id='hall-plugins-open';
    button.textContent='插件';
    button.setAttribute('aria-haspopup','dialog');
    button.setAttribute('aria-label',professional?'打开插件管理':'打开插件面板');
    toolbar.prepend(button);
    const dialog=document.createElement('dialog');
    dialog.className='plugin-dialog';
    dialog.setAttribute('aria-labelledby',professional?'plugin-title-focus':'plugin-title-hall');
    if(!professional)dialog.innerHTML='<div class="plugin-dialog-head"><strong id="plugin-title-hall">插件面板</strong><button type="button" data-close>关闭</button></div><div id="plugin-board-hall" class="plugin-board"></div>';
    const board=professional?workspace(dialog):dialog.querySelector('.plugin-board');
    document.body.append(dialog);
    const close=dialog.querySelector('[data-close]');
    close.onclick=()=>dialog.close();
    dialog.addEventListener('click',event=>{if(event.target===dialog)dialog.close();});
    if(professional)dialog.addEventListener('close',()=>{
      if(button.getClientRects().length)button.focus({preventScroll:true});
    });
    button.onclick=()=>{
      dialog.showModal();
      const status=board.querySelector('.plugin-feedback');
      if(professional&&!cache)status.textContent='正在读取插件…';
      if(!professional&&!cache)board.textContent='正在读取插件…';
      load().then(body=>{
        if(professional){renderWorkspace(body);status.textContent='';}
        else fill(board,body);
      }).catch(error=>{
        if(professional){board.querySelector('.plugin-feedback').textContent=`插件状态读取失败。 ${error.message}`;return;}
        board.replaceChildren();
        const note=document.createElement('p');
        note.className='plugin-board-hint';
        note.textContent=`插件状态读取失败：${error.message}`;
        board.append(note);
        const retry=text(board,'button','重试读取插件','btn tiny');
        retry.type='button';
        retry.onclick=()=>{dialog.close();button.click();};
      });
    };
  }

  function install(){
    if(!hallMounted){
      const toolbar=document.querySelector('.market-wall-actions');
      if(toolbar){mountDialog(toolbar,false);hallMounted=true;}
    }
    if(!focusMounted&&desktop.matches){
      const toolbar=document.querySelector('#desktop-focus .desktop-flow-toolbar-actions');
      if(toolbar){mountDialog(toolbar,true);focusMounted=true;}
    }
    if(hallMounted&&(focusMounted||!desktop.matches)&&observer){observer.disconnect();observer=null;}
  }

  if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',install,{once:true});
  install();
  observer=new MutationObserver(()=>{try{install();}catch{}});
  observer.observe(document.body,{childList:true,subtree:true});
  desktop.addEventListener('change',event=>{
    if(event.matches)requestAnimationFrame(install);
    else document.querySelector('.plugin-workspace[open]')?.close();
  });
  return{install, catalog:load, refresh, declarationActions};
})();
