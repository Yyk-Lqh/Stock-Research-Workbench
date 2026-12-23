/* Desktop professional workflow canvas. Mobile keeps the original shell. */
window.DesktopWorkbench = (() => {
  const desktop = matchMedia('(min-width: 761px)');
  const NodeUI = window.WorkflowNodeUI;
  const GraphEdit = window.WorkflowGraphEdit;
  const CanvasUI = window.WorkflowCanvasUI;

  const professional = 'professional';
  const legacyWorkflowKey = 'stock_predict_mailer.desktop.workflow.v1';
  const office = document.querySelector('.pony-office');
  const inspectorTitle = document.querySelector('.inspector-head h2');
  const originalTitle = inspectorTitle.textContent;
  const STATUS_LABEL = {
    idle: '未开始', waiting: '等待前置节点', running: '执行中', completed: '已完成',
    failed: '执行失败', skipped: '已跳过', degraded: '降级完成', needs_input: '等待用户处理', canceled: '已取消'
  };
  const STATUS_ICON = {idle: '○', waiting: '⋯', running: '◌', completed: '✓', failed: '!', skipped: '–', degraded: '≈', needs_input: '?', canceled: '×'};
  const TYPE_LABEL = {
    model: '模型', trained: '模型版本', input: '资料', validation: '校验', retrieval: '上下文', analysis: '分析',
    review: '风险', forecast: '归档', knowledge: '知识', database: '数据库', tool: '工具', merge: '汇总',
    chart: '图表', report: '报告', delivery: '交付', custom: '自定义'
  };
  const PREDICTION_PANELS = {
    input:['本轮资料','读取本轮或会话中的预测、事实与序列。'],
    validation:['校验范围','检查预测时点、事实来源和图表序列。'],
    forecast:['归档条件','本轮提供评价定义时保存预测与评价口径。调试时跳过归档。'],
    knowledge:['检索条件','按本轮资料范围、检索问题与预测日期检索。提供给模型的引用需获本轮授权。'],
    retrieval:['只读 MCP 工具','查询结果可补充事实和时间序列。'],
    merge:['汇总模型','汇总同一预测上下文中已完成的分析结果与证据。'],
    chart:['图表渲染','使用已校验的时间序列生成图表。'],
    report:['报告渲染','将分析、证据与图表写入报告。'],
    delivery:['发送条件','可在投递前查看报告、图表与收件人。只向本轮已授权的收件人发送。'],
    database:['只读查询',''],
    tool:['内置工具',''],
  };
  const PREDICTION_PORTS = {request:'预测任务',context:'已校验的预测与事实',analysis:'分析结果',report:'分析报告',receipt:'交付回执'};
  const STEP_TO_KEY = {input:'prediction', validate:'evidence', forecast:'forecast', knowledge:'knowledge',
    tools:'context', main:'main', merge:'merge', charts:'charts', report:'report', mail:'delivery'};
  const CHILDREN = {prediction:'预测子 Agent', risk:'风险子 Agent', advice:'建议子 Agent'};
  const EDGE_CONDITIONS = {always:'始终', has_facts:'有已校验事实', no_facts:'没有已校验事实', notify:'启用邮件通知', no_notify:'未启用邮件通知'};
  const clone = value => JSON.parse(JSON.stringify(value));
  const GRID_SPACING = 18;
  const defaultCanvasPan = () => ({x: 30, y: 22});
  const nodeDrafts = new Map();
  let workflowCatalog = null, workSurface = 'edit', archived = null, archivedEvents = [], submitKey = null, submitBody = null;
  let catalogLoading = false, catalogFailed = false;
  let systemTemplate = null, debugDialog = null, selectingPort = null;
  let canvasUI, pickerPlacement, replacement;
  let selectedEdge = null, edgeDrag = null;
  const narrowCanvas = matchMedia('(max-width: 1050px)');
  let libraryOpen = !narrowCanvas.matches, inspectorOpen = !narrowCanvas.matches;
  let inspectorTab = 'config', editorView = null;

  const systemPosition = index => {
    const row=Math.floor(index/4), column=index%4;
    return {x:36+column*248,y:160+row*232};
  };
  const defaultGraph = () => {
    if (systemTemplate) return normalizeGraph({...CanvasUI.templateLayout({id:'system',graph:systemTemplate}),mode:'system'});
    const spec = [
      ['prediction','input','资料输入'], ['evidence','validation','资料校验'], ['forecast','forecast','预测归档'],
      ['knowledge','knowledge','知识检索'], ['context','retrieval','MCP 上下文'], ['main','analysis','主分析'],
      ['merge','merge','结果汇总'], ['charts','chart','图表'], ['report','report','报告'], ['delivery','delivery','邮件交付']
    ];
    return normalizeGraph({version:2, mode:'system', nodes:spec.map(([id,type,label], index) => ({
      id, position:systemPosition(index), data:{type,label,actualKey:Object.keys(STEP_TO_KEY).find(key=>STEP_TO_KEY[key]===id)}
    })), edges:spec.slice(1).map(([target],index)=>({source:spec[index][0],target}))});
  };

  let root = null, focus = null, feedback = null, task = null, pane = 'progress';
  let selectionFeedback;
  const modeSwitch = $('rail-modes');
  let origin = null, mode = 'focus', expiry = null, expiresAt = 0;
  let disconnected = false, sampling = false, selected = 'prediction', graph = defaultGraph(), savedGraph = clone(graph), dirty = false;
  let history = [], redoHistory = [], message = '', canvasPan = defaultCanvasPan(), canvasZoom = .72, canvasDrag = null, composerParent = null;
  const runtime = {taskId: null, states: new Map(), details: new Map(), events: []};
  let archivedId = null, debugNode = null;
  let definition = null, lastRun = null, lastRunRequest = 0, lastRunTimer, recordRequest = 0, blankCanvas = false;
  let workspaceLoaded = false, hasViewport = false;
  const read = (key, scope = professional) => AnalysisMode.read(key, scope);
  const write = (key, value, scope = professional) => AnalysisMode.write(key, value, scope);
  const knowledgeScope = () => read('workflow-knowledge-scope') === 'private' ? 'private' : 'local';
  const knowledgeContext = () => ({...AnalysisMode.capture(), knowledgeScope:knowledgeScope()});
  const setKnowledgeScope = scope => { write('workflow-knowledge-scope', scope); renderCanvas(); };
  const canvasKey = key => definition ? [key, definition.id, definition.revision].join('.') : blankCanvas ? key+'.blank' : key;
  const nodeRunKey = () => definition ? 'node-run-ids.'+definition.id : canvasKey('node-run-ids');
  const canvasVisible = () => AnalysisMode.active() === professional && document.body.dataset.view === 'analysis' &&
    document.body.classList.contains('workflow-mobile-canvas');
  const submissions = new Map();
  function saveIdentityState() {
    if (!workspaceLoaded) return;
    canvasUI?.flush();
    persistDraft(); persistUI(); closeDialogs();
  }
  function restoreWorkspace({reset = false} = {}) {
    if (workspaceLoaded && !reset) return;
    if (reset) {
      closeDialogs(); closeNodePicker(); canvasUI?.reset();
      clearArchive();
      task=null; disconnected=false; runtime.taskId=null; runtime.events=[];
      runtime.states.clear(); runtime.details.clear();
      runtimeStamp=null; checkedGraph=null; diagnostics=[];
      submitKey=submitBody=null; submissions.clear();
      databaseFiles=mcpTools=null; databaseScan={scope:'common',directory:''};
    }
    workspaceLoaded = true;
    AnalysisMode.importLegacy('active-mode', 'shared', 'stock_predict_mailer.desktop.view.v1', value => value === 'hall' ? 'standard' : professional);
    AnalysisMode.importLegacy('workflow', professional, legacyWorkflowKey);
    AnalysisMode.importLegacy('workflow-draft', professional, legacyWorkflowKey + '.draft');
    AnalysisMode.importLegacy('workflow-library', professional, legacyWorkflowKey + '.library');
    AnalysisMode.importLegacy('canvas-pan', professional, 'stock_predict_mailer.desktop.canvas.pan.v1');
    AnalysisMode.importLegacy('canvas-zoom', professional, 'stock_predict_mailer.desktop.canvas.zoom.v1', Number);
    definition = read('canvas-definition');
    blankCanvas = Boolean(read('canvas-blank'));
    restoreCanvas();
    const initial = AnalysisMode.read('active-mode', 'shared') || (desktop.matches ? professional : 'standard');
    AnalysisMode.activate(initial);
    setMode(initial === professional ? 'focus' : 'hall', {boot:true,read:false});
    if (focus) { updateWorkspaceTabs(); update(); }
  }

  function restoreCanvas() {
    clearTimeout(lastRunTimer);lastRun=null;++lastRunRequest;++recordRequest;
    canvasPan = defaultCanvasPan(); canvasZoom = .72; hasViewport = false;
    savedGraph = definition ? normalizeGraph({
      ...window.WorkflowNodeUpgrade.editorGraph(definition,CanvasUI.templateLayout(definition)),mode:definition.mode
    },{historical:true}) : blankCanvas ? {version:2,mode:'custom',nodes:[],edges:[]} : defaultGraph();
    graph = editableGraph(savedGraph); nodeDrafts.clear();setDraftWarning('');
    for(const [key,value] of definition?.draft_edits || [])nodeDrafts.set(key,value);
    history = []; redoHistory = []; dirty = false;
    selected = graph.nodes[0]?.id || ''; selectedEdge = null; workSurface = 'edit'; archivedId = debugNode = null;
    inspectorTab = 'config'; libraryOpen = inspectorOpen = !narrowCanvas.matches; editorView=null;message = '';
    try {
      const pan = read(canvasKey('canvas-pan')), zoom = read(canvasKey('canvas-zoom'));
      if (Number.isFinite(pan?.x) && Number.isFinite(pan.y)) canvasPan = pan;
      if (zoom > 0 && zoom <= 1.6) { canvasZoom = zoom; hasViewport = true; }
      const stored = read(canvasKey('workflow')), draft = read(canvasKey('workflow-draft'));
      if (stored) savedGraph = normalizeGraph(stored,{historical:true});
      const storedDraft=draft?.graph?normalizeGraph(draft.graph,{historical:true}):savedGraph;
      graph = editableGraph(storedDraft);
      if(draft)nodeDrafts.clear();
      for (const [key, value] of draft?.fields || []) nodeDrafts.set(key, value);
      upgradeDraftConfigs(storedDraft);
      history = Array.isArray(draft?.history) ? draft.history.slice(-20) : [];
      redoHistory = Array.isArray(draft?.redo) ? draft.redo.slice(-20) : [];
      dirty = JSON.stringify(graph) !== JSON.stringify(savedGraph) ||
        JSON.stringify([...nodeDrafts])!==JSON.stringify(definition?.draft_edits || []);
      const ui = read(canvasKey('workflow-ui'));
      if (ui) {
        ({workSurface, selected, selectedEdge, inspectorTab, libraryOpen, inspectorOpen, archivedId, debugNode, message} = ui);
        editorView=ui.editorView || null;
      }
    } catch (_) { /* Invalid or unavailable local storage keeps system defaults. */ }
  }

  const put = (id, value) => { const node = $(id); if (node && node.textContent !== value) node.textContent = value; };
  const safeProfiles = () => { try { return profiles; } catch (_) { return []; } };
  const shownTask = () => archived || task;
  const showingRun = () => workSurface === 'run';
  const scheduleTimestamp = new Intl.DateTimeFormat('zh-CN',{dateStyle:'short',timeStyle:'short',timeZone:'Asia/Shanghai'});
  const nodeById = id => shownGraph().nodes.find(node => node.id === id);
  const runtimeFor = id => runtime.details.get(id) || {};
  const statusFor = id => runtime.states.get(id) || 'idle';
  const statusText = id => STATUS_LABEL[statusFor(id)] || STATUS_LABEL.idle;
  const nodeTypeLabel = kind => kind==='tool' && NodeUI.isVariable(shownGraph())?'只读工具':NodeUI.label(kind) || workflowCatalog?.nodes[kind]?.label || kind || '';

  function retiredType(type){
    return ['model','trained','review','custom'].includes(type) ||
      !Object.hasOwn(TYPE_LABEL,type) && !NodeUI.variableTypes.includes(type);
  }
  function legacyData(value) {
    if(Array.isArray(value))return value.map(legacyData);
    if(!value || typeof value!=='object')return GraphEdit.secretContent(value,true)?null:value;
    if(GraphEdit.secretName(value.name) && ('value' in value || 'valueRaw' in value))return {};
    return Object.fromEntries(Object.entries(value)
      .filter(([key])=>!GraphEdit.secretName(key) && !/^(env|headers|credentials?)$/i.test(key))
      .map(([key,item])=>[key,legacyData(item)]));
  }

  function safeLegacy(value, parent='', schema=false, typed=false) {
    if (Array.isArray(value)) return value.map(item=>safeLegacy(item,parent,schema,typed));
    if (value && typeof value === 'object') return Object.fromEntries(Object.entries(value)
      .filter(([key,item]) => schema || !/(token|secret|password|api.?key|authorization|headers|env)/i.test(key) ||
        parent==='contracts' && /^[\w-]{1,64}:[\w.-]{1,128}$/.test(key) && typeof item==='string' && /^[a-f0-9]{64}$/.test(item) ||
        parent==='parameters' && ['max_tokens','max_completion_tokens'].includes(key) &&
          ['string','number'].includes(typeof item) && /^\d+$/.test(String(item)))
      .map(([key,item]) => {
        // Preserve JSON business data verbatim, including environment, headers and token_count.
        // Unknown legacy attributes still use the restricted import/export rule.
        if(typed && ['default','defaultRaw','value','valueRaw'].includes(key) &&
            !GraphEdit.secretContent(item,key.endsWith('Raw')) && !GraphEdit.secretName(value.name))
          return [key,item===undefined?item:clone(item)];
        return [key,safeLegacy(item,key,schema || parent==='config' && key==='schema',typed && key!=='legacy')];
      }));
    return value;
  }

  function safeNodeData(data, type=data.type, portable=false) {
    const cleaned=safeLegacy(data,'',false,true);
    if(data.legacy)cleaned.legacy=legacyData(data.legacy);
    if(data.config && retiredType(type))cleaned.config=legacyData(data.config);
    if(type==='http' && Array.isArray(data.config?.headers)) {
      const credentials=/(token|secret|password|credential|api.?key|authorization|cookie|(?:^|-)auth(?:-|$))/i;
      const headers=portable?data.config.headers.filter(row=>!credentials.test(row?.name)):data.config.headers;
      cleaned.config.headers=safeLegacy(headers);
    }
    return cleaned;
  }

  const safeNode = ({data,...node},portable=false) => ({...safeLegacy(node),data:safeNodeData(data,data.type,portable)});
  const safeGraph = ({nodes,...value},portable=false) => ({...safeLegacy(value),nodes:nodes.map(node=>safeNode(node,portable))});
  const safeDraftEdits = () => [...nodeDrafts].flatMap(([id,edit])=>{
    const node=nodeById(id);
    return node?[[id,safeNodeData(edit,node.data.type)]]:[];
  });

  function normalizeGraph(raw, {historical=false,imported=false}={}) {
    if (!raw || ![1,2].includes(raw.version) || !Array.isArray(raw.nodes) || !Array.isArray(raw.edges) ||
        raw.nodes.length > 24 || raw.edges.length > 64) throw Error('流程文件版本、节点或连线数量无效');
    const typed=raw.nodes.some(node=>node?.data?.type==='input' && Object.hasOwn(node.data.config || {},'fields'));
    const coord = value => Number.isFinite(Number(value)) ? Number(value) : 0;
    const nodes = raw.nodes.map(node => {
      if (!node || typeof node.id !== 'string' || !node.data || typeof node.data !== 'object') throw Error('流程文件中有无效节点');
      const data = node.data;
      // v1 actualKey labels historical events. It must never assign an executor to a card.
      const type = typeof data.type==='string' && data.type || 'custom';
      const fields = type==='database' ? {source:'string',query:'string',scope:'string',path:'string',table:'string',
        symbol_column:'string',limit:'number',include_fact:'boolean'} : type==='tool' ? {tool:'string',required:'boolean'} :
        type==='delivery' ? {review_seconds:'number'} : ['chart','report'].includes(type) ? {renderer:'string'} : type==='analysis' ? {model:'string',shared_model:'string',
          instruction:'string',instruction_mode:'string',strategy:'string',max_iterations:'number',template:'string',context:'string'} :
          {model:'string',binding:'string'};
      const variable = NodeUI.variableTypes.includes(type) || typed && ['input','analysis','tool','knowledge','delivery'].includes(type);
      const config = retiredType(type) ? legacyData(data.config || {}) : variable ? clone(data.config || {}) : Object.fromEntries(Object.entries(fields)
        .filter(([key,kind])=>typeof data.config?.[key]===kind).map(([key]) => [key,data.config[key]]));
      if(!variable && ['analysis','retrieval'].includes(type) && data.config?.contracts)config.contracts=clone(data.config.contracts);
      if(type==='analysis' && !variable) {
        for(const key of ['tools','disabled_tools'])if(Array.isArray(data.config?.[key]))config[key]=[...data.config[key]];
        const parameters=data.config?.parameters;
        if(parameters && typeof parameters==='object' && !Array.isArray(parameters))config.parameters=clone(parameters);
      }
      return {id:node.id.trim(), position:{x:coord(node.position?.x),y:coord(node.position?.y)}, data:{
        label:String(data.label||'未命名节点'), type, detail:String(data.detail||''), actualKey:data.actualKey||null,
        enabled:data.enabled!==false, failurePolicy:data.failurePolicy==='report'?'stop':data.failurePolicy||'stop', config,
        ...(data.modelVersion?{modelVersion:legacyData(data.modelVersion)}:{}),
        ...(raw.version===1 || data.legacy || retiredType(type) ?
          {legacy:legacyData(data.legacy || data)} : {})
      }};
    });
    const edges = raw.edges.map(edge=>{
      if (!edge || typeof edge.source!=='string' || typeof edge.target!=='string') throw Error('流程文件中有无效连线');
      return {id:String(edge.id||[edge.source,edge.output,edge.target,edge.input,edge.field].filter(Boolean).join('-')),source:edge.source,target:edge.target,
        condition:edge.condition||'always', ...(edge.input?{input:edge.input}:{}), ...(edge.output?{output:edge.output}:{}), ...(edge.field?{field:edge.field}:{})};
    });
    const canvas=CanvasUI.normalize(raw.canvas);
    const normalized={version:2,mode:raw.mode==='system'?'system':'custom',nodes,edges,...(canvas?{canvas}:{})};
    const value=historical || imported?CanvasUI.initialLayout(normalized):normalized;
    return historical || !typed?value:window.WorkflowNodeUpgrade.graph(value);
  }

  function editableGraph(raw) {
    const value=normalizeGraph(raw);
    if(value.mode==='system'){
      // Cached labels and coordinates vary by version. The execution plan must still be the system plan.
      const plan=g=>JSON.stringify([
        g.nodes.map(({id,data})=>[id,data.type,data.enabled,data.failurePolicy,data.config]),
        g.edges.map(({source,target,condition,input,output,field})=>[source,target,condition,input,output,field])
      ]);
      if(plan(value)!==plan(defaultGraph()))value.mode='custom';
    }
    return value;
  }

  function upgradeDraftConfigs(snapshot) {
    if(!nodeDrafts.size)return;
    const edits=normalizeGraph({...snapshot,nodes:snapshot.nodes.map(node=>{
      const edit=nodeDrafts.get(node.id);
      return edit?.config?{...node,data:{...node.data,config:edit.config}}:node;
    })});
    for(const node of edits.nodes){
      const edit=nodeDrafts.get(node.id);
      if(edit?.config)nodeDrafts.set(node.id,{...edit,config:node.data.config});
    }
  }

  let diagnostics=[], checkedGraph=null, validationTimer, validationRequest=0, pendingReview=null, issuesDialog=null;
  let previewRequest=0, importRequest=0;
  function invalidateEditorRequests(){
    // The same graph object may be restored after closing the canvas or viewing a run.
    clearTimeout(validationTimer);
    ++validationRequest;++previewRequest;++importRequest;
    pendingReview=null;
  }
  function localIssues() {
    if(graph.mode==='system')return [];
    const result=[], variables=NodeUI.isVariable(graph);
    const starts=graph.nodes.filter(node=>node.data.type==='input');
    if(starts.length!==1)for(const start of starts.length?starts:[null]) {
      result.push({node:start?.id,severity:'error',message:'流程需要唯一的用户输入节点'});
    }
    for(const [index,edge] of graph.edges.entries()) {
      const from=nodeById(edge.source), to=nodeById(edge.target);
      const location={edge:edge.id,edge_index:index,node:edge.target,source:edge.source,input:edge.input||'value',output:edge.output||'value',severity:'error'};
      if(!draftCompatibility(from,to,location.output,location.input,variables,edge.field))
        result.push({...location,message:'端口不匹配或已删除'});
      if(wouldCycle(edge.source,edge.target,edge.id))
        result.push({...location,message:'此连线形成循环依赖'});
    }
    return result;
  }
  const pendingIssues=()=>[...nodeDrafts.keys()].filter(id=>nodeById(id))
    .map(node=>({severity:'error',node,message:'此节点还有待提交的配置，请保存节点参数。'}));
  const activeIssues=()=>[...(checkedGraph===graph?diagnostics:localIssues()),...pendingIssues()];
  const issueLabel=item=>{
    const node=nodeById(item.node)?.data.label, origin=nodeById(item.source)?.data.label;
    const location=origin && node ? origin+'.'+item.output+' → '+node+'.'+item.input : node;
    const prefix=item.node+' · ';
    const message=node && item.message.startsWith(prefix)?item.message.slice(prefix.length):item.message;
    return [item.severity==='warning'?'提醒':'错误',location,message].filter(Boolean).join(' · ');
  };
  function issueButton(item) {
    const button=makeButton(issueLabel(item),()=>{
      if(issuesDialog?.open)issuesDialog.close();
      locateIssue(item);
    });
    button.className='desktop-flow-issue';button.dataset.severity=item.severity;
    return button;
  }
  function locateIssue(item) {
    const edge=graph.edges.find(link=>link.id===item.edge) || graph.edges[item.edge_index];
    const node=nodeById(item.node) || (edge && nodeById(edge.source));
    if(!node)return;
    inspectorTab='config';
    if(edge)selectedEdge=edge.id;
    focusDownstream(node.id);
    const prefix=node.id+' · ';
    explainError(Error(item.message.startsWith(prefix)?item.message:prefix+item.message),item.field);
    const row=edge && $('desktop-node-config').querySelector('[data-connection-id="'+CSS.escape(edge.id)+'"]');
    if(row) {
      row.setAttribute('data-located','');
      row.scrollIntoView({block:'nearest'});row.querySelector('button')?.focus({preventScroll:true});
    }
  }
  function markIssues() {
    if(!focus || showingRun())return;
    const issues=activeIssues(), errors=issues.filter(item=>item.severity==='error');
    const indicator=$('desktop-workflow-validation');
    if(indicator) {
      indicator.dataset.state=errors.length?'invalid':'valid';
      indicator.textContent=errors.length+' 错误 · '+(issues.length-errors.length)+' 提醒';
    }
    const badNodes=new Set(errors.flatMap(item=>[item.node,item.source]).filter(Boolean));
    for(const card of focus.querySelectorAll('[data-workflow-node]')) {
      const id=card.dataset.workflowNode, bad=badNodes.has(id);
      card.toggleAttribute('data-invalid',bad);
      const mark=card.querySelector('.workflow-node-invalid');
      if(mark)mark.hidden=!bad;
      for(const port of card.querySelectorAll('.desktop-flow-port')) {
        const invalid=errors.some(item=>port.classList.contains('in')?
          item.node===id && item.input===port.dataset.port:item.source===id && item.output===port.dataset.port);
        port.toggleAttribute('data-invalid',invalid);
        if(invalid)port.setAttribute('aria-invalid','true');else port.removeAttribute('aria-invalid');
      }
    }
    const invalid=new Set(errors.map(item=>item.edge || graph.edges[item.edge_index]?.id).filter(Boolean));
    for(const line of focus.querySelectorAll('[data-edge-id]')) {
      line.toggleAttribute('data-invalid',invalid.has(line.dataset.edgeId));
      let title=line.querySelector('title');
      const issue=errors.find(item=>(item.edge || graph.edges[item.edge_index]?.id)===line.dataset.edgeId);
      if(issue && !title) {title=document.createElementNS(line.namespaceURI,'title');line.append(title);}
      if(title)title.textContent=issue?.message || '';
    }
    const panel=$('workflow-node-issues');
    if(panel) {
      const relevant=issues.filter(item=>item.node===selected || item.source===selected);
      const signature=JSON.stringify(relevant);
      if(panel.dataset.signature!==signature) {
        panel.dataset.signature=signature;panel.replaceChildren();
        if(relevant.length) {
          text(panel,'h4','校验问题');
          panel.append(...relevant.map(issueButton));
        }
        panel.hidden=!relevant.length;
      }
    }
  }
  function showIssues(items=activeIssues(), dependencies=[]) {
    if(issuesDialog?.open)issuesDialog.close();
    const dialog=document.createElement('dialog');dialog.className='plugin-dialog workflow-run-dialog workflow-issues';
    dialog.setAttribute('aria-label','流程校验结果');
    text(dialog,'h3',items.some(item=>item.chatScope)?'本轮对话的资料范围':'流程校验');
    if(items.length)dialog.append(...items.map(issueButton));
    else text(dialog,'p',dependencies.some(item=>item.binding)?'当前流程校验通过。工具参数将在调用时核对。':'校验通过，可以运行。');
    const source=graph;
    WorkflowBindingPreview.show(dialog,savedGraph,graph,nodeDrafts,dependencies,id=>{
      if(source!==graph || !canvasVisible() || showingRun() || !nodeById(id))return;
      dialog.close();
      focusReference(id);
    });
    if(dependencies.length) WorkflowLinks.dependencies(dialog,dependencies,{
      graph, snapshot:canvasSnapshot, nodeById, focus:focusReference, check:checkWorkflow,
      pending:id=>nodeDrafts.has(id),
      current:source=>source===graph && graph===checkedGraph && canvasVisible() && !showingRun(),
      replace:(nodes,rebind)=>commit({nodes},(rebind?'已重新绑定':'已替换工具')+' · 本机草稿，可撤销')
    });
    const close=makeButton('关闭',()=>dialog.close());
    close.className='btn';dialog.append(close);
    dialog.onclose=()=>{dialog.remove();if(issuesDialog===dialog)issuesDialog=null;};
    issuesDialog=dialog;document.body.append(dialog);dialog.showModal();
  }
  async function checkWorkflow({show=false, requireClean=false}={}) {
    if(showingRun())return false;
    clearTimeout(validationTimer);
    const source=graph, scope=AnalysisMode.capture(), review=show||requireClean;
    const model=AnalysisMode.read('model'), tools=AnalysisMode.read('tools')?AnalysisMode.tools():undefined;
    // A background refresh must not discard the dependency dialog for the same inputs.
    const settings=JSON.stringify([model,tools]);
    if(!review && pendingReview?.source===source && pendingReview.settings===settings &&
        AnalysisMode.current(pendingReview.scope))return false;
    const id=++validationRequest;
    pendingReview=review?{id,source,scope,settings}:null;
    const current=()=>id===validationRequest && graph===source && AnalysisMode.current(scope) &&
      !showingRun() && (!review || canvasVisible());
    try {
      const data={workflow:graphSubmission(crypto.randomUUID()),include_dependencies:review};
      if(model)data.model_id=model;
      if(tools)data.tools=tools;
      const result=await api('workflows/validate','POST',data,undefined,scope);
      if(!current())return false;
      checkedGraph=source;diagnostics=result.issues;markIssues();
      const items=activeIssues(), valid=!items.some(item=>item.severity==='error');
      if(show || requireClean && !valid)showIssues(items,result.dependencies);
      return valid;
    } catch(error) {
      if(review && current()) {
        showIssues([{severity:'error',message:error.message}]);
      }
      return false;
    } finally {
      if(pendingReview?.id===id)pendingReview=null;
    }
  }
  function scheduleValidation() {
    if(checkedGraph===graph || !workflowCatalog || showingRun() || AnalysisMode.active()!==professional ||
        !document.body.classList.contains('workflow-mobile-canvas'))return;
    clearTimeout(validationTimer);
    validationTimer=setTimeout(()=>checkWorkflow(),220);
  }

  function setDraftWarning(text) {
    let warning=focus?.querySelector('[data-draft-warning]');
    if(!warning && text && focus){
      warning=document.createElement('div');warning.dataset.draftWarning='';
      warning.setAttribute('role','alert');focus.append(warning);
    }
    if(warning){warning.hidden=!text;warning.textContent=text;}
  }
  const literalWarning='检测到凭据，本机与流程目录均未保存。请删除该值并在服务设置中管理凭据。';
  function blockedLiteral(value=graph,edits=nodeDrafts){
    for(const [id,edit] of edits){
      const path=GraphEdit.literalIssue(edit?.config || edit);
      if(path)return id+' · '+path+' · '+literalWarning;
    }
    for(const item of value.nodes){
      const path=GraphEdit.literalIssue(item.data?.config);
      if(path)return item.id+' · '+path+' · '+literalWarning;
    }
    return '';
  }
  const checkedHistory=new WeakMap();
  const safeHistory=entries=>entries.slice(-20).filter(snapshot=>{
    if(!checkedHistory.has(snapshot)){
      const drafts=snapshot.formState?.fields || snapshot.editors || (snapshot.editor?[snapshot.editor]:[]);
      checkedHistory.set(snapshot,!blockedLiteral(snapshot,drafts));
    }
    return checkedHistory.get(snapshot);
  });
  function persistDraft() {
    const blocked=blockedLiteral();
    if(blocked){setDraftWarning(blocked);return false;}
    const ok=write(canvasKey('workflow-draft'), {graph, fields:[...nodeDrafts], history:safeHistory(history), redo:safeHistory(redoHistory)});
    setDraftWarning(!ok && dirty?'本机草稿未保存。当前编辑仍在页面中，请保存到流程目录或释放浏览器存储空间后重试。':'');
    return ok;
  }
  function rememberEditor(node,edit){
    // Keep every keystroke recoverable. The graph and the pending-issue list
    // only change on the first edit of this node, or when the form is applied.
    const pending=dirty && nodeDrafts.has(node.id);
    nodeDrafts.set(node.id,edit);
    dirty=true;persistDraft();
    if(!pending)updateSaveState();
  }
  function persistUI() {
    write(canvasKey('workflow-ui'), {workSurface, selected, selectedEdge, inspectorTab, libraryOpen, inspectorOpen, archivedId, debugNode, editorView, message});
  }

  function enterRunSurface() {
    if(!showingRun()){
      invalidateEditorRequests();
      editorView={selected,selectedEdge,inspectorOpen,inspectorTab,canvasPan,canvasZoom};
    }
    workSurface='run';
  }
  function restoreEditorView() {
    if(!editorView)return;
    ({selected,selectedEdge,inspectorOpen,inspectorTab,canvasPan,canvasZoom}=editorView);
    if(inspectorOpen && narrowCanvas.matches) libraryOpen=false;
    editorView=null;applyCanvasViewport();saveCanvasViewport();
  }

  function customCopy(value = graph) {
    const copy = clone(value);
    if (copy.mode==='system') {
      copy.mode='custom';
      for (const node of copy.nodes) {
        node.data.actualKey=null;
        if (node.data.type==='analysis') node.data.failurePolicy='degrade';
        if (node.data.type==='merge') node.data.enabled=false;
      }
    }
    return copy;
  }

  const runViews=new WeakMap();
  function shownGraph() {
    if (!showingRun()) return graph;
    const current=shownTask(), metadata=current?.metadata?.workflow;
    const events=archived?archivedEvents:runtime.events;
    const plan=events.findLast(event=>event.kind==='plan');
    const cached=current && runViews.get(current);
    if(cached && cached.plan===plan && cached.template===systemTemplate && cached.catalog===workflowCatalog)return cached.run;
    const run=metadata?.graph ? normalizeGraph({...metadata.graph,mode:metadata.mode},{historical:true}) : defaultGraph();
    if(run.mode!=='custom')WorkflowPrediction.runLayout(run,plan?.steps || [],CHILDREN);
    if(current)runViews.set(current,{plan,template:systemTemplate,catalog:workflowCatalog,run});
    return run;
  }

  function compatible(source, targetType, port, variables=NodeUI.isVariable(graph)) {
    const spec=workflowCatalog?.nodes;
    if (variables) return targetType!=='input' && spec?.[targetType]?.variables && NodeUI.ports(source,true).some(item=>item.id===port);
    return targetType!=='input' && (spec?.[source.data.type] && spec?.[targetType]
      ? spec[source.data.type].output!=null && spec[source.data.type].output===spec[targetType].input : true);
  }
  function draftCompatibility(from,to,output,input,variables,field) {
    if(!from || !to || !compatible(from,to.data.type,output,variables))return false;
    return !variables || GraphEdit.valid(from,to,{output,input,field});
  }
  function canConnect(source,target,ignoredEdge,port='value',input='value',field) {
    const from=nodeById(source);
    if(!from || !nodeById(target))return false;
    const mapped=edge=>(input==='value' && !edge.field)?'':NodeUI.edgeField(from,edge);
    return !graph.edges.some(edge=>edge.id!==ignoredEdge && edge.source===source && edge.target===target &&
      (edge.output||'value')===port && (edge.input||'value')===input && mapped(edge)===mapped({output:port,field}));
  }
  function wouldCycle(source,target,ignoredEdge) {
    const visited=new Set(), todo=[target];
    while(todo.length) {
      const item=todo.pop();
      if(item===source)return true;
      if(visited.has(item))continue;
      visited.add(item);
      todo.push(...graph.edges.filter(edge=>edge.id!==ignoredEdge && edge.source===item).map(edge=>edge.target));
    }
    return false;
  }
  function setMessage(value) { message = value; const node = $('desktop-workflow-message'); if (node) node.textContent = value; }
  function updateDefinitionVisual() {
    const host = root?.querySelector('.desktop-workflow-heading > div');
    if (!host) return;
    let visual = host.querySelector('.desktop-definition-image');
    if (!visual) { visual = document.createElement('span'); visual.className = 'desktop-definition-image'; host.prepend(visual); }
    visual.replaceChildren(); visual.classList.toggle('wfcat-default-image', !definition?.image);
    if (definition?.image) { const image = document.createElement('img'); image.src = 'data:' + definition.image.mime + ';base64,' + definition.image.data; image.alt = ''; image.onerror = () => { image.remove(); visual.classList.add('wfcat-default-image'); }; visual.append(image); }
  }
  function commit(next, announcement, clearDraft, nextDraft) {
    const updated=normalizeGraph(customCopy({...graph,...next}));
    const snapshot=clone(graph);
    if(Array.isArray(clearDraft)){
      snapshot.editors=clearDraft.map(id=>[id,nodeDrafts.get(id) || null]);
      for(const id of clearDraft)nodeDrafts.delete(id);
    }else if(clearDraft){
      snapshot.editor=[clearDraft,nodeDrafts.get(clearDraft) || null];
      if(nextDraft)nodeDrafts.set(clearDraft,nextDraft);else nodeDrafts.delete(clearDraft);
    }
    history=[...history.slice(-19),snapshot];redoHistory=[];graph=updated;
    dirty=true;persistDraft();setMessage(announcement);renderCanvas();renderInspector();updateSaveState();
  }
  const paintedViews=new WeakMap();
  function selectNode(id, moveFocus = false, {preserveViewport=false}={}) {
    if (!nodeById(id)) return;
    canvasUI?.deselect();
    selected = id;
    if(moveFocus) showCanvasPanel('inspector',true);
    const host=$('desktop-workflow-nodes'), card=nodeElement(id);
    if(!card || paintedViews.get(host.firstElementChild)!==shownGraph())renderCanvas();
    else {
      const old=host.querySelector('.desktop-flow-node.selected');
      for(const item of host.querySelectorAll('.box-selected'))item.classList.remove('box-selected');
      if(old!==card){
        old?.classList.remove('selected');card.classList.add('selected');
      }
      // Only these compact cards reveal extra rows when selected.
      const expands=el=>['data','repeat','request','list'].includes(el?.dataset.variant);
      if(selectedEdge || $('desktop-workflow-edge-paths').querySelector('.workflow-edge-group.selected'))renderEdges();
      else if(old!==card && (expands(old) || expands(card)))renderEdges(true);
    }
    renderInspector();persistUI();
    if (moveFocus) {
      if(!preserveViewport)keepCardVisible(id);
      nodeElement(id)?.focus({preventScroll:true});
    }
    if (inspectorOpen && inspectorTab==='runtime' && !showingRun()) loadLastRun();
  }
  function selectionFor(id) {
    return canvasUI?.contains(id)?graph.nodes.filter(node=>canvasUI.contains(node.id)).map(node=>node.id):[id];
  }
  function removeNode(target=selected) {
    if(showingRun() || canvasDrag)return;
    const ids=new Set(Array.isArray(target)?target:[target]);
    const removed=graph.nodes.filter(node=>ids.has(node.id));
    if(!ids.size || removed.length!==ids.size)return;
    const nodes=graph.nodes.filter(node=>!ids.has(node.id));
    // The input's fields distinguish variable workflows from prediction workflows.
    // Removing that marker would silently discard typed settings on surviving nodes.
    if(NodeUI.isVariable(graph) && !NodeUI.isVariable({nodes}) &&
        nodes.some(node=>['analysis','tool','knowledge','delivery'].includes(node.data.type))){
      setMessage('删除入口会丢失其他节点的变量配置。请编辑入口设置，或同时删除依赖入口类型的节点。');return;
    }
    const edges=graph.edges.filter(edge=>!ids.has(edge.target) && !ids.has(edge.source));
    const readers=nodes.filter(item=>[item.data.config,nodeDrafts.get(item.id)?.config]
      .some(config=>NodeUI.references(config).some(ref=>ids.has(String(ref).split('.')[0]))));
    const links=graph.edges.length-edges.length;
    const caption=ids.size===1?removed[0].data.label:ids.size+' 个节点（'+removed.map(item=>item.data.label).join('、')+'）';
    const hasEdits=removed.some(node=>nodeDrafts.has(node.id));
    if((ids.size>1 || links || readers.length || hasEdits) && !confirm('删除 '+caption+' 会移除 '+links+' 条连线'+
      (readers.length?'；需检查变量引用：'+readers.map(item=>item.data.label).join('、'):'')+
      (hasEdits?'；包含未应用的节点表单':'')+'。此操作可撤销。'))return;
    selected=nodes[0]?.id || '';selectedEdge=null;canvasUI?.deselect();
    commit({nodes,edges},'节点与连线已删除，可撤销',[...ids]);
  }
  const TYPE_DEFAULTS = {
    input: ['资料输入', '分析所需的行情、财报或研究资料。'], validation: ['数据校验', '核对交易日、缺口与价格口径。'],
    model: ['预测模型', '产出预测的模型与参数。'], retrieval: ['上下文检索', '从知识库补充可核对的事实。'],
    analysis: ['分析', '综合预测与资料形成结论。'], review: ['风险复核', '检查极端值与失效条件。'],
    trained: ['已训练模型', '接入注册表里的某个版本，参数与训练区间取自模型清单。'],
    forecast: ['预测归档','按事前评价定义固定预测。'], knowledge: ['知识检索','按预测时点检索持有访问权的来源。'],
    database: ['数据库','查询本机 SQLite 文件或项目任务库。'],
    tool: ['内置工具','选择只读检查或查询工具。'],
    merge: ['结果汇总','复核结构化分析。'], chart: ['图表', '生成走势与分布图。'], report: ['报告', '汇总为可交付的文本。'],
    delivery: ['交付', '发送邮件或归档。'], custom: ['新建节点', '请说明此节点的输入、输出和执行边界。']
  };
  const TYPE_COLOR = {input: '#3f8f6a', validation: '#7a6fbf', model: '#4a6cc4', trained: '#5a5fb0', retrieval: '#3f7f9f', analysis: '#a0703f', review: '#b5544f', chart: '#3f8a84', report: '#6a6f8a', delivery: '#8a7a3f', custom: '#8a8f94'};
  function addNode(type = 'input', overrides = {}, from = null, position = null) {
    if(type==='input' && graph.nodes.some(node=>node.data.type==='input')) {
      setMessage('每条手动流程只使用一个用户输入节点。');return;
    }
    const start = !graph.nodes.length && type!=='input'
      ? {id:'input-'+crypto.randomUUID().slice(0,8),position:{x:40,y:80},
         data:{type:'input',label:NodeUI.label('input'),detail:workflowCatalog?.nodes.input.variable_detail,config:{fields:[]}}}
      : null;
    if (showingRun() || graph.nodes.length+Number(Boolean(start))>=24) {
      setMessage('此流程已达到 24 个节点的上限。');return;
    }
    if (start) from={id:start.id,port:'value'};
    const base = start || nodeById(from?.id || selected), id = `${type}-${crypto.randomUUID().slice(0,8)}`;
    const variables = variableDraft();
    const label=variables && type==='tool'?'只读工具':NodeUI.label(type) || TYPE_DEFAULTS[type]?.[0] || type;
    const detail=(['analysis','classifier','branch'].includes(type) || variables && ['human','output','template','code','list',...NodeUI.knowledgeKinds,...NodeUI.variableEditors,...NodeUI.repeatKinds].includes(type))?'':(variables && workflowCatalog?.nodes[type]?.variable_detail) ||
      workflowCatalog?.nodes[type]?.detail || TYPE_DEFAULTS[type]?.[1] || '';
    const node = {id, position: {x: (base?.position.x ?? 80) + 248, y: base?.position.y ?? 80}, data: {...{label, type, detail, source: '用户配置', input: '等待数据', output: '等待数据', enabled: true, condition: '前置节点完成', failurePolicy: 'stop', actualKey: null}, ...overrides}};
    if(type==='tool' && !variables && !node.data.config) {
      const [first]=Object.keys(workflowCatalog?.nodes.tool?.options||{});
      if(first) node.data.config={tool:first,required:false};
    }
    if (!node.data.config && variables) node.data.config=NodeUI.defaults(type);
    if(variables && type==='document' && from && !start && !node.data.config.source){
      const attachment=NodeUI.outputs(base,true)[from.port];
      if(['file','file_list'].includes(attachment))node.data.config={source:base.id+'.'+from.port,...(attachment==='file_list'?{mode:'list'}:{})};
    }
    if (start) {
      const ref=start.id+'.message', cfg=node.data.config;
      if ('source' in cfg && ['text','any'].includes(NodeUI.sourceTypes[type]) && type!=='document') cfg.source=ref;
      if (type==='template' && cfg.mode==='jinja2' && cfg.bindings?.[0])cfg.bindings[0].source=ref;
      else if (type==='llm' && cfg.messages?.[0])cfg.messages[0].content='{{'+ref+'}}';
      else if ('template' in cfg) cfg.template='{{'+ref+'}}';
      if (type==='aggregate') cfg.sources=[ref];
    }
    const insertion=from?.edge && graph.edges.find(edge=>edge.id===from.edge);
    if(from?.edge && !insertion) { closeNodePicker();return; }
    const options=insertion?insertionOptions(node,insertion,variables):[];
    if(from && !start && (!base || !compatible(base,type,from.port,variables) || insertion && !options.length)) {
      setMessage('请选择能够连接此端口的节点。');return;
    }
    if(graph.edges.length>=64 && from) {setMessage('此流程已达到 64 条连线的上限。');return;}
    if(!base) node.position={x:40,y:80};
    else if(from) node.position.y += Math.max(0, NodeUI.ports(base,variables).findIndex(port=>port.id===from.port))*155;
    else node.position.y += 150;
    if(position)node.position=position;
    else if(from) node.position=availableNodePosition(from.position || node.position);
    const outgoing=(source,target,output)=>({id:crypto.randomUUID(),source,target,condition:'always',...(variables?{output}:{})});
    const original=graph, scope=AnalysisMode.capture();
    const apply=option=>{
      if(graph!==original || showingRun() || !AnalysisMode.current(scope))return;
      const next=insertion?GraphEdit.insert(graph,insertion,node,option):{
        nodes:[...graph.nodes,...(start?[start]:[]),node],
        edges:from?[...graph.edges,outgoing(from.id,id,from.port)]:graph.edges};
      closeNodePicker();selected=id;selectedEdge=null;inspectorTab='config';
      commit(next,insertion ? `已插入 ${label} · ${option.label}，可撤销此次插入` : `已添加 ${label}${from?' 并连线':''}`);
      showCanvasPanel('inspector',true);keepCardVisible(id);
      const controls=$('workflow-node-editor')?.querySelectorAll('input,textarea,select,button') || [];
      const control=[...controls].find(item=>!item.disabled && item.getClientRects().length);
      (control || nodeElement(id))?.focus({preventScroll:true});
    };
    if(options.length<=1){apply(options[0]);return;}
    const dialog=document.createElement('dialog');dialog.className='plugin-dialog workflow-run-dialog workflow-insert-options';
    dialog.setAttribute('aria-label','选择插入后的连线');
    text(dialog,'h3','选择 '+label+' 的出口');
    text(dialog,'p',base.data.label+' → '+label+' → '+nodeById(insertion.target).data.label+'。选择后替换原连线，其他出口需要另行连接。','hint');
    for(const option of options) {
      const button=makeButton(option.label+' · '+option.output,()=>{dialog.close();apply(option);});
      button.dataset.insertPort=option.output;dialog.append(button);
    }
    dialog.append(makeButton('取消',()=>dialog.close()));
    dialog.onclose=()=>dialog.remove();document.body.append(dialog);dialog.showModal();
  }
  function cardBounds(node) {
    const card=nodeElement(node.id);
    return {...node.position,width:card?.offsetWidth || 208,height:card?.offsetHeight || 126};
  }
  function availableNodePosition(origin) {
    const occupied=graph.nodes.map(cardBounds);
    const step=156, clear=(x,y)=>occupied.every(box=>
      x+222<=box.x || x>=box.x+box.width+14 || y+142<=box.y || y>=box.y+box.height+22);
    if(clear(origin.x,origin.y))return origin;
    for(let offset=1;offset<=occupied.length;offset++) {
      for(const direction of [1,-1]) {
        const y=origin.y+offset*step*direction;
        if(clear(origin.x,y))return {x:origin.x,y};
      }
    }
    return {x:Math.max(...occupied.map(box=>box.x+box.width))+28,y:origin.y};
  }
  function insertionOptions(middle,edge,variables) {
    const target=nodeById(edge.target);
    if(!target)return [];
    if(variables)return GraphEdit.insertions(nodeById(edge.source),middle,target,edge);
    return compatible(middle,target.data.type,'value',false)?[{input:'value',output:'value',label:'按原条件继续'}]:[];
  }
  function applyWorkflowTool(item,resource,contract) {
    if(AnalysisMode.active()!==professional)return;
    if(showingRun()){workSurface='edit';clearArchive();restoreEditorView();updateWorkspaceTabs();}
    const target=item.node && nodeById(item.node);
    if(item.node && (!target || nodeDrafts.has(item.node)))return;
    const config=WorkflowToolFields.configFor(target?.data.config || {},resource.kind,resource.id,item.type,contract);
    selectedEdge=null;inspectorTab='config';
    if(!target){
      if(!graph.nodes.length){libraryOpen=false;syncCanvasPanels();}
      addNode(item.type,{config,label:(resource.label||resource.id).slice(0,80)});
    }else{
      selected=target.id;
      const updated={...target,data:{...target.data,config}};
      commit({nodes:graph.nodes.map(node=>node===target?updated:node)},'工具已绑定，请核对节点参数。');
    }
    selectNode(selected,true);
  }
  function addBuiltinTool(id) {
    const spec=workflowCatalog?.nodes.tool?.options[id];
    if (AnalysisMode.active() !== professional || !spec || variableDraft()) return false;
    if(graph.nodes.length>=24)return false;
    if(showingRun()){workSurface='edit';clearArchive();updateWorkspaceTabs();}
    addNode('tool',{label:spec.label,detail:spec.detail,config:{tool:id,required:false}});
    return true;
  }
  function useRenderer(kind,id) {
    if(AnalysisMode.active() !== professional || variableDraft() || !['chart','report'].includes(kind) ||
      !Object.hasOwn(workflowCatalog?.nodes[kind]?.options||{},id))return false;
    const target=graph.nodes.find(node=>node.id===selected && node.data.type===kind) || graph.nodes.find(node=>node.data.type===kind);
    if(!target && graph.nodes.length>=24)return false;
    if(showingRun()){workSurface='edit';clearArchive();updateWorkspaceTabs();}
    inspectorTab='config';showCanvasPanel('inspector',true);
    if(!target){addNode(kind,{config:{renderer:id}});return true;}
    selected=target.id;
    if(nodeDrafts.has(selected))nodeDrafts.get(selected).renderer=id;
    const updated={...target,data:{...target.data,config:{...target.data.config,renderer:id}}};
    commit({...graph,nodes:graph.nodes.map(node=>node.id===selected?updated:node)},'已将渲染插件应用到流程草稿');
    return true;
  }
  function editNode(event) {
    event.preventDefault();
    const form=event.currentTarget, node=nodeById(selected);
    if (!node || showingRun()) return;
    const fields=Object.fromEntries(new FormData(form));
    const type=fields.type, config=type===node.data.type && !workflowCatalog?.nodes[type]?{...node.data.config}:{};
    if (fields.binding?.trim() && type==='retrieval')Object.assign(config,{binding:fields.binding.trim()},form.workflowBinding.read());
    if (fields.model && ['analysis','merge'].includes(type)) config.model=fields.model;
    if (type==='delivery' && fields.review_seconds) config.review_seconds=Number(fields.review_seconds);
    if (fields.renderer && ['chart','report'].includes(type)) config.renderer=fields.renderer;
    if (type==='tool') Object.assign(config,{tool:fields.tool,required:form.elements.required.checked});
    if (type==='database') {
      Object.assign(config,{limit:Number(fields.limit),include_fact:form.elements.include_fact.checked});
      if (fields.source==='sqlite') Object.assign(config,{source:'sqlite',path:fields.path.trim(),table:fields.table,
        symbol_column:fields.symbol_column});
      else Object.assign(config,{query:fields.query,scope:fields.scope});
    }
    const data={...node.data,type,label:fields.label.trim(),detail:fields.detail.trim(),enabled:form.elements.enabled.checked,
      failurePolicy:fields.failurePolicy,config};
    if (!data.label) return;
    document.activeElement?.blur();
    commit({...graph,nodes:graph.nodes.map(item=>item.id===node.id?{...item,data}:item)}, '节点配置已更新',node.id);
  }
  function needsValidationLink(source,target,variables) {
    return !variables && source?.data.type==='input' && workflowCatalog?.nodes[target?.data.type]?.input==='context';
  }
  function planValidationLink(source,target,existing) {
    const incoming=graph.edges.filter(edge=>edge.target===target.id && edge!==existing);
    const candidates=graph.edges.filter(edge=>{
      if(edge.source!==source.id || edge.condition!=='always' && edge!==existing)return false;
      const data=nodeById(edge.target)?.data;
      return data?.type==='validation' && data.enabled!==false;
    });
    const connected=candidates.find(edge=>incoming.some(link=>link.source===edge.target));
    if(connected)return {via:connected.target,connected:true};
    if(incoming.length)return {error:'目标已有上游。请改接现有连线，避免加入重复的资料来源。'};
    const upstream=candidates.find(edge=>canConnect(edge.target,target.id,existing?.id) && !wouldCycle(edge.target,target.id,existing?.id));
    const extra=upstream ? Number(!existing || upstream===existing) : existing ? 1 : 2;
    if(graph.edges.length+extra>64 || !upstream && graph.nodes.length>=24)
      return {error:'流程已达节点或连线上限，无法补充资料校验。'};
    return {via:upstream?.target,upstream};
  }
  function connectThroughValidation(source,target,condition,existing,route) {
    if(route.error){setMessage(route.error);return;}
    const label=nodeById(target).data.label;
    if(route.connected || existing && route.via===existing.source && target===existing.target) {
      setMessage(`已通过资料校验连接到 ${label}`);return;
    }
    const original=existing && existing!==route.upstream ? existing : null;
    const edges=graph.edges.filter(edge=>edge!==original);
    let via=route.via, nodes=graph.nodes;
    if(!via) {
      via='validation-'+crypto.randomUUID().slice(0,8);
      const {x,y}=nodeById(source).position, end=nodeById(target).position;
      const position=availableNodePosition({x:Math.round((x+end.x)/2),y:Math.round((y+end.y)/2)});
      const data={type:'validation',label:NodeUI.label('validation'),detail:workflowCatalog.nodes.validation.detail,config:{}};
      nodes=[...nodes,{id:via,position,data}];
      edges.push({id:crypto.randomUUID(),source,target:via,condition:'always'});
    }
    edges.push({id:original?.id || crypto.randomUUID(),source:via,target,condition});
    commit({nodes,edges},`已通过资料校验连接到 ${label}，可撤销`);
  }
  function linkNodes(source,target,condition='always',existing=null,port=existing?.output || 'value',input=existing?.input || 'value',{bridge=true}={}) {
    if(source===target){setMessage('节点不能连接自身。');return;}
    if(existing && existing.source===source && existing.target===target && (existing.output||'value')===port &&
        (existing.input||'value')===input)return;
    const from=nodeById(source), to=nodeById(target), variables=NodeUI.isVariable(graph);
    if(!from || !to){setMessage('端点已变化，请重新选择上游和下游节点。');return;}
    const field=variables?GraphEdit.wireField(from,port,input,existing):undefined;
    if(!canConnect(source,target,existing?.id,port,input,field)) {setMessage('此端口组合已有连线，已保留原连线。');return;}
    if(bridge && input==='value' && port==='value' && !wouldCycle(source,target,existing?.id) && needsValidationLink(from,to,variables)) {
      const route=planValidationLink(from,to,existing);
      if(!route.error){connectThroughValidation(source,target,condition,existing,route);return;}
    }
    if(!existing && graph.edges.length>=64) {setMessage('此流程已达到 64 条连线的上限。');return;}
    const wire={id:existing?.id || crypto.randomUUID(),source,target,condition,
      ...((variables || port!=='value')?{output:port}:{}),...(input!=='value'?{input}:{}),
      ...(field?{field}:{})};
    document.activeElement?.blur();
    commit({edges:existing?graph.edges.map(edge=>edge===existing?wire:edge):[...graph.edges,wire]},
      existing?'连线已改接，可撤销':'连线已创建');
  }
  function connectNodes(event) {
    event.preventDefault();
    const {source,target,condition,output,input}=event.currentTarget.elements;
    linkNodes(source.value,target.value,condition.value,null,output.value,input.value,{bridge:false});
  }
  function fullSnapshot() {
    return clone({...graph,formState:{fields:[...nodeDrafts],selected,selectedEdge,inspectorTab}});
  }
  function replaceGraph(next, label) {
    const refit=desktop.matches && (!hasViewport || fittedViews.get(graph)?.pan===canvasPan);
    canvasUI?.flush();canvasUI?.reset();closeNodePicker();
    history=[...history.slice(-19),fullSnapshot()];redoHistory=[];
    graph=next;nodeDrafts.clear();dirty=true;workSurface='edit';
    selected=graph.nodes[0]?.id || '';selectedEdge=null;inspectorTab='config';
    persistDraft();setMessage(label);updateWorkspaceTabs();renderCanvas();renderInspector();persistUI();
    if(refit)fitCanvas();
    else if(selected)keepCardVisible(selected);
  }
  function restoreEdit(from,to,message) {
    if(showingRun() || !from.length) return;
    const previous=from.at(-1), restored=editableGraph(previous);
    const snapshot=previous.formState?fullSnapshot():clone(graph);
    from.pop();
    if(previous.formState){
      canvasUI?.reset();
      nodeDrafts.clear();
      for(const [id,fields] of previous.formState.fields)nodeDrafts.set(id,fields);
      ({selected,selectedEdge,inspectorTab}=previous.formState);
    }
    const edits=previous.editors || (previous.editor?[previous.editor]:[]);
    if(edits.length)snapshot.editors=edits.map(([id])=>[id,nodeDrafts.get(id) || null]);
    for(const [id,fields] of edits){
      if(fields)nodeDrafts.set(id,fields);else nodeDrafts.delete(id);
    }
    canvasUI?.deselect();
    to.push(snapshot);graph=restored;dirty=true;selectingPort=null;
    if(!graph.edges.some(edge=>edge.id===selectedEdge))selectedEdge=null;
    if(!nodeById(selected))selected=graph.nodes[0]?.id || '';
    for(const id of nodeDrafts.keys())if(!nodeById(id))nodeDrafts.delete(id);
    upgradeDraftConfigs(previous);
    persistDraft();setMessage(message);renderCanvas();renderInspector();persistUI();
    if(previous.formState && selected)keepCardVisible(selected);
  }
  const undo=()=>restoreEdit(history,redoHistory,'已撤销上一次编辑');
  const redo=()=>restoreEdit(redoHistory,history,'已重做上一次编辑');
  function saveWorkflow() {
    if (showingRun()) return;
    canvasUI?.flush();
    const blocked=blockedLiteral();
    if(blocked){setDraftWarning(blocked);setMessage(blocked);return;}
    if (definition?.mode === 'custom') {
      window.WorkflowChat?.saveCanvas(canvasSnapshot(), {direct:true});
      return;
    }
    if (blankCanvas || NodeUI.isVariable(graph)) {window.WorkflowChat?.saveCanvas(canvasSnapshot());return;}
    try {
      if(!persistDraft() || !write(canvasKey('workflow'),graph))throw Error('本机存储不可用');
      savedGraph=clone(graph);dirty=nodeDrafts.size>0;
      setMessage(dirty?'流程已保存。节点表单还有未提交修改':'流程已保存到本机');updateSaveState();
    } catch (_) {setMessage('本机存储不可用，当前编辑仍保留在页面中');}
  }
  function readyToSave() {
    const pending=[...nodeDrafts.keys()].find(id=>nodeById(id));
    if (!pending) return true;
    inspectorTab='config';selectNode(pending,true);
    $('desktop-node-config').querySelector('[type="submit"]')?.focus();
    setMessage('请先保存当前节点配置，再保存或运行流程。');
    return false;
  }
  function canvasSnapshot() {
    canvasUI?.flush();
    const blocked=blockedLiteral();
    if(blocked)return {definition,graph:safeGraph(customCopy(),true),edits:[],source:graph,blocked};
    return {definition, graph:safeGraph(customCopy()), edits:safeDraftEdits(),source:graph};
  }
  function useDefinition(value, {empty=false} = {}) {
    if (!focus || AnalysisMode.active() !== professional) return false;
    canvasUI?.flush();
    if(!persistDraft() && dirty){
      setDraftWarning('本机草稿未保存，暂时保留当前画布。请先保存到流程目录。');return false;
    }
    closeDialogs();canvasUI?.reset();closeNodePicker();
    persistUI();clearArchive();
    definition = value;blankCanvas=empty;lastRun=null;++lastRunRequest;
    write('canvas-definition', definition);
    write('canvas-blank', blankCanvas);
    restoreCanvas();
    workSurface = 'edit'; archivedId = null;restoreEditorView();
    selectingPort = null;
    updateWorkspaceTabs(); update(); applyCanvasViewport();
    if(value?.builtin && !hasViewport && graph.nodes.length>12){
      libraryOpen=inspectorOpen=false;syncCanvasPanels();
    }
    scheduleFirstFit();
    loadLastRun();
    setMessage(value?.upgrade ? value.name+' · 已载入新版节点，请保存新版本' :
      value ? value.name + ' · 已打开可编辑草稿' : '已打开本机画布');
    return true;
  }
  function savedDefinition(value,snapshot) {
    const changed = graph !== snapshot.source;
    if (definition !== snapshot.definition || changed && (!definition || definition.builtin)) return false;
    if (blankCanvas && !definition) {
      for (const key of ['workflow','workflow-draft','workflow-ui','canvas-pan','canvas-zoom']) write(canvasKey(key),null);
    }
    definition = value;blankCanvas=false;
    savedGraph = normalizeGraph({...window.WorkflowNodeUpgrade.editorGraph(value),mode:value.mode});
    if(!changed)graph = clone(savedGraph);
    write('canvas-definition', value);
    write('canvas-blank', false);
    write(canvasKey('workflow'), savedGraph);
    dirty=changed || JSON.stringify(safeDraftEdits())!==JSON.stringify(snapshot.edits);
    persistDraft(); persistUI(); saveCanvasViewport();
    message=(value.draft?'已保存流程草稿 · ':'已保存可运行版本 · ')+value.revision.slice(0,8)
      +(dirty?' · 当前编辑含后续改动':'');
    if (canvasVisible()) {setMessage(message);update();}
    return !dirty;
  }
  function restoreDefault() {
    if (dirty && !confirm('恢复系统模板会替换当前画布和节点表单。继续吗？')) return;
    replaceGraph(defaultGraph(),'已恢复系统模板，可撤销');
  }
  function copiedNodes(node, ids) {
    if(!ids?.length)return safeNode(node);
    const group=new Set(ids);
    return {nodes:graph.nodes.filter(item=>group.has(item.id)).map(item=>safeNode(item)),
      edges:clone(graph.edges.filter(item=>group.has(item.source) && group.has(item.target)))};
  }
  function duplicateNode(node, position) {
    if(node.nodes){
      if(graph.nodes.length+node.nodes.length>24 || graph.edges.length+node.edges.length>64){
        setMessage('无法复制整组，流程最多包含 24 个节点和 64 条连线。');return;
      }
      if(node.nodes.some(item=>nodeDrafts.has(item.id)) &&
          !confirm('选中节点有尚未应用的表单。只复制画布上已应用的配置，保留原表单。继续吗？'))return;
      try{
        const origin=GraphEdit.copyOrigin(node.nodes.map(cardBounds),graph.nodes.map(cardBounds),position);
        const copies=GraphEdit.duplicate(node,node.nodes.map(item=>item.id),origin);
        const ids=copies.nodes.map(item=>item.id);
        selected=ids[0];selectedEdge=null;inspectorTab='config';
        canvasUI?.selectGroup(ids);
        commit({nodes:[...graph.nodes,...copies.nodes],edges:[...graph.edges,...copies.edges]},
          `已复制 ${ids.length} 个节点与 ${copies.edges.length} 条内部连线。请重新连接外部输入。`);
        fitCanvas();persistUI();
      }catch(error){setMessage(error.message);}
      return;
    }
    if(node.data.type==='input' && graph.nodes.some(item=>item.data.type==='input')) {
      setMessage('每条手动流程只使用一个用户输入节点。');return;
    }
    if(graph.nodes.length>=24){setMessage('此流程已达到 24 个节点的上限。');return;}
    const copy=safeNode(node);
    copy.id=crypto.randomUUID();copy.data.label=(copy.data.label+' 副本').slice(0,80);
    copy.position=GraphEdit.copyOrigin([cardBounds(node)],graph.nodes.map(cardBounds),position);
    if(Object.values(copy.position).some(v=>!Number.isFinite(v) || Math.abs(v)>20000)){
      setMessage('复制位置超出画布范围，请移动到画布中间。');return;
    }
    selected=copy.id;commit({...graph,nodes:[...graph.nodes,copy]},'节点已复制，请连接输入和输出');
    // Explicit paste targets are world coordinates under the pointer. Keep that anchor.
    selectNode(copy.id,true,{preserveViewport:!!position});
  }
  function replaceNode(origin, kind) {
    const old=nodeById(origin.id);
    if(origin.graph!==graph || !old || old.data.type===kind)return;
    if(kind==='input' && graph.nodes.some(node=>node.data.type==='input')) {
      setMessage('每条手动流程只使用一个用户输入节点。');return;
    }
    const legacy=retiredType(old.data.type);
    if(legacy && !window.WorkflowNodeUpgrade.legacyChoices(graph,workflowCatalog?.nodes).includes(kind)){
      setMessage('请按当前流程选择可用的替换节点。');return;
    }
    const variables=NodeUI.isVariable(graph) || kind==='input' && variableDraft();
    const config=variables?NodeUI.defaults(kind):{};
    const shared=variables?Object.keys(config).concat(kind==='llm'?['model']:[]):
      ({analysis:['model','tools','instruction'],merge:['model'],retrieval:['binding']}[kind] || []);
    // A retired card has no compatible parameter contract, even for an identical key.
    if(!legacy)for(const field of shared)if(field!=='cases' && Object.hasOwn(old.data.config,field))config[field]=old.data.config[field];
    const missing=[];
    if(variables && config.source) {
      const actual=NodeUI.upstream(graph,old.id).find(item=>item.ref===config.source)?.type;
      const expected=NodeUI.sourceTypes[kind];
      if(!actual || expected && !['any',actual].includes(expected) && actual!=='any'){
        missing.push('需要重新绑定来源 '+config.source);config.source='';
      }
    }
    const label=origin.change?.label || (old.data.label===nodeTypeLabel(old.data.type)?nodeTypeLabel(kind):old.data.label);
    const next={...old,data:{type:kind,label,detail:origin.change?.detail ?? old.data.detail,
      enabled:legacy?old.data.enabled!==false:true,failurePolicy:'stop',config}};
    if(legacy){
      const prior=legacyData(old.data.legacy || old.data);
      const original=prior && typeof prior==='object' && !Array.isArray(prior)?prior:{previous:prior};
      next.data.legacy={...original,type:old.data.type,
        ...(old.data.modelVersion?{modelVersion:old.data.modelVersion}:{}),
        config:original.config ?? legacyData(old.data.config)};
    }else if(old.data.legacy)next.data.legacy=old.data.legacy;
    const outputs=NodeUI.outputs(next,variables), previousOutputs=NodeUI.outputs(old,variables);
    const removed=graph.edges.filter(edge=>{
      if(edge.source!==old.id && edge.target!==old.id)return false;
      const from=edge.source===old.id?next:nodeById(edge.source),to=edge.target===old.id?next:nodeById(edge.target);
      const port=edge.output || 'value', input=edge.input || 'value';
      return !draftCompatibility(from,to,port,input,variables,edge.field) ||
        variables && edge.source===old.id && edge.field && !outputs[edge.field];
    });
    const nextGraph={nodes:graph.nodes.map(node=>node===old?next:node),edges:graph.edges.filter(edge=>!removed.includes(edge))};
    const references=graph.nodes.flatMap(node=>{
      const refs=NodeUI.references(nodeDrafts.get(node.id)?.config || node.data.config).filter(ref=>ref.startsWith(old.id+'.'));
      if(!refs.length)return [];
      const available=new Set(NodeUI.upstream(nextGraph,node.id).map(item=>item.ref));
      return refs.filter(ref=>{
        const field=ref.split('.')[1];return !available.has(ref) || outputs[field]!==previousOutputs[field];
      }).map(ref=>`${node.data.label} · ${ref}`);
    });
    const details=[...missing,...removed.map(edge=>`移除连线 ${nodeById(edge.source)?.data.label} · ${edge.output || 'value'} → ${nodeById(edge.target)?.data.label} · ${edge.input || 'value'}`),
      ...references.map(ref=>'需重新绑定 '+ref)];
    if(legacy)details.unshift('原类型 '+old.data.type+' 的参数仅保留在旧版配置中。替换后请重新配置并核对上下游。');
    else {
      const fields=Object.keys(old.data.config).filter(field=>field==='cases' || !Object.hasOwn(config,field));
      if(fields.length)details.push('无法迁移的配置：'+fields.join('、'));
    }
    if(!origin.change && nodeDrafts.has(old.id))details.push('未保存的节点表单将暂存到撤销记录。');
    if(details.length && !confirm(`将 ${old.data.label} 更改为 ${nodeTypeLabel(kind)}？\n\n${details.join('\n')}`))return;
    // The new inspector can be wider than the old one. Carry a whole-graph
    // fit across the replacement, leaving manual zoom and pan alone.
    const refit=desktop.matches && fittedViews.get(graph)?.pan===canvasPan;
    closeNodePicker();selected=old.id;selectedEdge=null;
    commit(nextGraph,`已更改为 ${nodeTypeLabel(kind)}，可撤销`,old.id);
    selectNode(old.id,true,{preserveViewport:refit});
    if(refit)fitCanvas();
  }
  function changeEntry(kind) {
    const existing=replacement && nodeById(replacement.id);
    const automatic=kind!=='manual', label=NodeUI.entryNames[kind];
    const defaults={schedule:NodeUI.scheduleDefaults(),webhook:{knowledge_scope:'private'},
      integration:{provider:'github',repository:'',branch:'',knowledge_scope:'private'}};
    const config=automatic?{[kind]:defaults[kind]}:{};
    if(!existing) {
      if(automatic)addNode('input',{label,detail:workflowCatalog.triggers[kind].reason,config:{fields:[],...config}});
      return;
    }
    if(existing.data.type!=='input' || !NodeUI.isVariable(graph))return;
    if(existing.data.config.integration && kind!=='integration') {
      const links=graph.edges.filter(edge=>edge.source===existing.id && (edge.output==='event' || edge.field==='event'));
      const readers=graph.nodes.filter(node=>NodeUI.references(nodeDrafts.get(node.id)?.config || node.data.config)
        .includes(existing.id+'.event')).map(node=>node.data.label);
      if((links.length || readers.length) && !confirm(`切换入口后 event 将不可用。请修复 ${links.length} 条连线及这些节点的引用：${readers.join('、') || '无'}。可撤销此修改。继续吗？`))return;
    }
    const data={...existing.data,config:{...existing.data.config}};
    for(const key of Object.keys(defaults))delete data.config[key];
    Object.assign(data.config,config);
    if(Object.values(NodeUI.entryNames).includes(data.label))data.label=label;
    closeNodePicker();selected=existing.id;
    commit({...graph,nodes:graph.nodes.map(node=>node===existing?{...node,data}:node)},
      '已切换为'+label+'，连线已保留，可撤销',existing.id);
    selectNode(existing.id,true);
  }
  function exportWorkflow() {
    const blocked=blockedLiteral(graph,[]);
    if(blocked){setMessage(blocked);return;}
    const blob=new Blob([JSON.stringify(safeGraph(graph,true),null,2)],{type:'application/json'}), url=URL.createObjectURL(blob);
    const link=document.createElement('a');link.href=url;link.download='stock-research-workbench-workflow.json';link.click();URL.revokeObjectURL(url);
    setMessage('工作流已导出');
  }
  async function importWorkflow(event) {
    const file=event.target.files?.[0];event.target.value='';if (!file) return;
    if(!canvasVisible() || showingRun())return;
    const scope=AnalysisMode.capture(), source=graph, id=++importRequest;
    const matching=()=>id===importRequest && AnalysisMode.current(scope) && graph===source && canvasVisible() && !showingRun();
    try {
      if (file.size>384*1024) throw Error('流程文件超过 384 KiB');
      const contents=await file.text();
      if (!matching()) return;
      const candidate=normalizeGraph({...JSON.parse(contents),mode:'custom'},{imported:true});
      const blocked=blockedLiteral(candidate,[]);
      if(blocked)throw Error(blocked);
      const keys=new Set(candidate.nodes.map(node=>node.id));
      if(keys.size!==candidate.nodes.length) throw Error('文件包含重复节点');
      replaceGraph(candidate,'已导入为自定义流程，请运行校验后保存');
    } catch (error) {if (matching()) setMessage('导入失败 · '+error.message);}
  }
  function updateSaveState() {
    const save=$('desktop-workflow-save'), undoButton=$('desktop-workflow-undo');
    if(save){save.disabled=!dirty;save.textContent=dirty?'保存流程 *':'已保存';}
    if(undoButton)undoButton.disabled=showingRun() || !history.length;
    markIssues();scheduleValidation();
  }

  function nodeElement(id) {
    return $('desktop-workflow-nodes')?.querySelector(`[data-workflow-node="${CSS.escape(id)}"]`);
  }

  function nodePosition(node) {
    return canvasDrag?.preview?.get(node.id) || node.position;
  }

  function drawNodePosition(element, {x, y}) {
    if (!element) return;
    element.style.left = `${x}px`;
    element.style.top = `${y}px`;
  }

  function shiftedPositions(ids,dx,dy) {
    return new Map(ids.map(id=>{
      const {x,y}=nodeById(id).position;
      return [id,{x:x+dx,y:y+dy}];
    }));
  }
  function moveNodes(id, positions) {
    if(showingRun())return;
    if(!canvasUI?.contains(id))canvasUI?.deselect();
    selected=id;selectedEdge=null;
    commit({nodes:graph.nodes.map(node=>positions.has(node.id)?{...node,position:positions.get(node.id)}:node)},
      `已移动 ${positions.size} 个节点，可撤销`);
    nodeElement(id)?.focus({preventScroll: true});
  }
  function arrangeNodes(){
    if(showingRun() || canvasDrag || !graph.nodes.length)return;
    const nodes=CanvasUI.layout(graph,id=>{
      const card=nodeElement(id);
      return {width:card?.offsetWidth || 208,height:card?.offsetHeight || 126};
    });
    if(!nodes){setMessage('请先检查重复节点、断开的连线或循环路径，原有布局已保留。');return;}
    if(nodes.some(({position:{x,y}},i)=>x!==graph.nodes[i].position.x || y!==graph.nodes[i].position.y))
      commit({nodes},'已按连线排列节点，注释与评论保留原位，可撤销');
    fitCanvas();
  }

  function createNodeElement(node) {
    const status = statusFor(node.id), details = runtimeFor(node.id), article = document.createElement('article');
    article.className = `desktop-flow-node status-${status}`;
    article.dataset.workflowNode = node.id;
    article.dataset.status = status;
    article.dataset.type = node.data.type;
    const kind=node.data.type, entry=NodeUI.entryKind(node.data.config);
    const role=kind==='review' && showingRun() && WorkflowPrediction.roleName(node.data.actualKey);
    const typeLabel=role || (entry==='manual'?WorkflowLinks.toolType(node.data)||nodeTypeLabel(kind):NodeUI.entryNames[entry]);
    const valueGraph=shownGraph(), variables=NodeUI.isVariable(valueGraph);
    const agent=kind==='analysis', classifier=variables && kind==='classifier', logic=variables && kind==='branch';
    const knowledge=variables && NodeUI.knowledgeKinds.includes(kind);
    const prediction=!variables && Object.hasOwn(PREDICTION_PANELS,kind);
    const compactModel=agent || classifier || variables && kind==='llm';
    const human=variables && kind==='human', report=variables && kind==='output';
    const transform=variables && ['template','code'].includes(kind);
    const dataNode=variables && NodeUI.variableEditors.includes(kind);
    const repeat=variables && NodeUI.repeatKinds.includes(kind);
    const requestNode=variables && NodeUI.requestKinds.includes(kind);
    const listNode=variables && kind==='list';
    const compact=compactModel || logic || knowledge || human || report || transform || dataNode || repeat || requestNode || listNode;
    if(prediction)article.dataset.variant='prediction';
    else if(compact && kind!=='llm')article.dataset.variant=agent?'agent':logic?'branch':knowledge?'knowledge':repeat?'repeat':dataNode?'data':requestNode?'request':kind;
    article.style.setProperty('--node-accent', NodeUI.appearance.get(kind)?.color || TYPE_COLOR[kind] || TYPE_COLOR.custom);
    article.tabIndex = 0;
    article.setAttribute('aria-label', `${node.data.label}，${typeLabel}，${STATUS_LABEL[status] || '未开始'}`);
    drawNodePosition(article, nodePosition(node));
    article.classList.toggle('selected', node.id === selected);
    article.classList.toggle('disabled', node.data.enabled === false);
    article.classList.toggle('dragging', canvasDrag?.id === node.id && Boolean(canvasDrag.preview));
    if (workflowCatalog && !workflowCatalog.nodes[node.data.type] && !showingRun()) article.dataset.draft='true';
    if (node.data.modelVersion) article.title = `模型版本 ${node.data.modelVersion}`;
    const head = document.createElement('header'), icon = NodeUI.icon(kind,agent), title = document.createElement('div'), label = document.createElement('strong'), type = document.createElement('small');
    label.textContent = agent ? node.data.label.replace(/^Agent\b/i,'AGENT') : node.data.label;
    label.title=node.data.label;
    type.textContent = typeLabel + (article.dataset.draft?' · 草稿':'');
    title.append(label);
    if(!compact && !prediction)title.append(type);
    head.append(icon, title);
    const database=workflowCatalog?.nodes.database?.options;
    const query=node.data.config?.source==='sqlite' ? (node.data.config.table || '本机 SQLite 文件') :
      database?.queries[node.data.config?.query || database?.defaults.query];
    const tool=workflowCatalog?.nodes.tool?.options[node.data.config?.tool]?.label;
    const renderer=node.data.config?.renderer && workflowCatalog?.nodes[node.data.type]?.options?.[node.data.config.renderer];
    const configured=(node.data.type==='database' && query ? `${query} · 最多 ${node.data.config?.limit ?? database.defaults.limit} 条` : '') ||
      (node.data.config?.review_seconds && '本人复核 · ' + PredictionReview.labels[node.data.config.review_seconds]) ||
      renderer || tool || node.data.config?.binding || (node.data.config?.model && safeProfiles().find(profile=>profile.id===node.data.config.model)?.name);
    const actual=showingRun()?(archived?archivedEvents:runtime.events):[];
    const used=actual.findLast(event=>event.step===node.id && event.kind==='model' && event.model_id);
    const endpoint=actual.findLast(event=>event.step===node.id && event.kind==='agent_endpoint');
    const modelName=id=>showingRun()?used?.model_name || endpoint?.agent_name || used?.model_id || '模型未记录':
      safeProfiles().find(item=>item.id===(id||AnalysisMode.model()))?.name || '待配置 · 模型';
    const summaries=compact?[]:article.dataset.draft?['缺少执行器 · 更换节点类型']:NodeUI.summary(node,valueGraph,modelName,showingRun());
    if(role)summaries.splice(0,summaries.length,role+' · '+(STATUS_LABEL[status] || '未开始'));
    if(!compact && !summaries.length && !NodeUI.branched(kind)) summaries.push(configured || details.source || workflowCatalog?.nodes[kind]?.detail || '待配置');
    const errorMark=text(head,'span','⚠','workflow-node-invalid');errorMark.hidden=true;errorMark.title='节点有校验错误';
    const badge = document.createElement('span');
    badge.className = 'desktop-flow-status';
    badge.textContent = STATUS_ICON[status] || '○';
    badge.title=STATUS_LABEL[status] || '未开始';
    badge.setAttribute('aria-hidden','true');
    if(!compact || showingRun())head.append(badge);
    article.append(head);
    if(compactModel) {
      const cfg=node.data.config || {};
      const inheritedAgent=!showingRun() && agent && !variables && !cfg.model && !cfg.shared_model && forecastAgentService();
      const id=cfg.model || cfg.shared_model || AnalysisMode.read('model',professional) ||
        settings?.agents?.main?.model_id || settings?.default_model_id;
      const profile=showingRun()?null:safeProfiles().find(item=>item.id===id);
      const service=used?null:endpoint?{name:endpoint.agent_name,enabled:true}:inheritedAgent;
      const keyword=classifier && cfg.strategy!=='model';
      const name=keyword?'关键词匹配':service?.name || used?.model_name || profile?.name ||
        (showingRun()?'未记录执行模型':id?'模型不可用':'选择模型');
      const roles=agent && showingRun() && valueGraph.mode==='system'?valueGraph.nodes.filter(n=>n.data.type==='review'):null;
      if(agent) {
        const strategy=text(article,'div','','workflow-agent-card-strategy');
        text(strategy,'span','策略');
        text(strategy,'strong',roles?'系统编排':NodeUI.agentStrategies[cfg.strategy || 'fixed']);
        text(article,'small','模型','workflow-agent-card-caption');
      }
      const model=text(article,'div','','workflow-llm-card-model');
      if(!keyword && (service || used || profile))NodeUI.modelChip(model,name,service?.name || used?.model || profile?.model,service?'A2A':'CHAT');
      else text(model,'span',name,'workflow-llm-model-name');
      model.title=keyword?name:[name,service?'A2A':used?.model || profile?.model].filter(Boolean).join(' · ');
      if(!showingRun() && !keyword && !used && !(service?service.enabled:profile?.enabled))article.dataset.configState='missing';
      if(roles){
        text(article,'small','委派角色','workflow-agent-card-caption');
        text(text(article,'div','','workflow-agent-card-tools'),'small',
          roles.map(role=>WorkflowPrediction.roleName(role.data.actualKey)).join('、') || '本轮未记录委派');
      }else if(agent) {
        text(article,'small','工具箱','workflow-agent-card-caption');
        const tools=text(article,'div','','workflow-agent-card-tools');
        const enabled=(cfg.tools || []).filter(id=>!cfg.disabled_tools?.includes(id));
        for(const id of enabled.slice(0,7))NodeUI.toolBadge(tools,'',id);
        if(enabled.length>7)text(tools,'small','+'+(enabled.length-7));
        if(!enabled.length)text(tools,'small','暂无启用工具');
      }
    }
    if(knowledge)NodeUI.knowledgeCard(text(article,'div','','workflow-knowledge-card'),kind,node.data.config,
      showingRun() ? window.KnowledgeUI.taskReference(shownTask() || {}) : knowledgeContext());
    if(listNode){
      const cfg=node.data.config, pipeline=cfg.pipeline;
      const operations=pipeline?[pipeline.filter && '过滤',pipeline.sort && (pipeline.sort.order==='desc'?'降序':'升序'),
        pipeline.selection && (pipeline.selection.mode==='nth'?'第 ':'前 ')+pipeline.selection.count+' 项'].filter(Boolean):
        [{filter:'过滤',sort:cfg.order==='desc'?'降序':'升序',slice:'切片',item:'取值'}[cfg.operation]].filter(Boolean);
      if(operations.length)text(article,'small',operations.join(' · '),'workflow-list-card-summary');
    }
    if(requestNode){
      const cfg=node.data.config, row=text(article,'div','','workflow-request-card');
      if(kind==='extract'){
        const binding=cfg.model || cfg.shared_model || AnalysisMode.model() || settings?.agents?.main?.model_id || settings?.default_model_id;
        const actual=(showingRun()?(archived?archivedEvents:runtime.events):[]).findLast(event=>event.step===node.id && event.kind==='model');
        text(row,'strong',cfg.strategy==='model'?(showingRun()?actual?.model_name || '未记录执行模型':
          safeProfiles().find(item=>item.id===binding)?.name || '跟随工作区模型'):'JSON 解析');
        text(row,'small',(cfg.fields || []).length+' 个参数');
      } else {
        const profile=workflowCatalog?.nodes.http?.options?.[cfg.target];
        const logged=(showingRun()?(archived?archivedEvents:runtime.events):[]).findLast(event=>event.step===node.id && event.transport==='http');
        text(row,'strong',logged?.method || profile?.method || 'HTTPS');
        const target=text(row,'small',logged?.label || cfg.target || '选择授权目标');target.title=target.textContent;
      }
    }
    if(repeat){
      const body=node.data.config.body, region=text(article,'div','','workflow-repeat-region');
      const children=Array.isArray(body?.nodes)?body.nodes.filter(item=>item?.data && !['input','output'].includes(item.data.type)):[];
      for(const child of children.slice(0,3))text(region,'small',child.data.label,'workflow-repeat-node-chip');
      const title=body?children.length?'编辑子流程':'＋ 添加子节点':'查看计算设置';
      const open=makeButton(title,event=>{
        event.stopPropagation();selectNode(node.id,true);
        if(!showingRun() && body)$('desktop-node-config').querySelector('[data-repeat-edit]')?.click();
      });
      open.disabled=showingRun();region.append(open);
      if(body && !children.length)text(region,'small',kind==='iteration'?'局部输入 item / index':'局部输入 state / round','hint');
    }
    if(dataNode){
      const receipt=kind==='aggregate' && showingRun()?
        actual.findLast(event=>event.step===node.id && event.kind==='workflow_aggregate') || {}:null;
      const rows=NodeUI.dataCard(node,valueGraph,receipt).filter(Boolean);
      if(!rows.length || rows[0].startsWith('待配置'))article.dataset.configState='missing';
      const shown=rows.length>3?[...rows.slice(0,2),'另有 '+(rows.length-2)+' 项']:rows;
      for(const [index,label] of shown.entries()){
        const line=text(article,'small',label,'workflow-data-card-row');
        line.title=index===2 && rows.length>3?rows.slice(2).join('、'):label;
      }
    }
    if(report){
      const cfg=node.data.config || {}, refs=NodeUI.upstream(valueGraph,node.id);
      const items=cfg.fields || (cfg.source?[{name:'value',source:cfg.source}]:[]);
      for(const item of items){
        const wire=valueGraph.edges.find(edge=>edge.target===node.id && edge.input===item.name);
        const prior=wire && valueGraph.nodes.find(entry=>entry.id===wire.source);
        const source=refs.find(ref=>ref.ref===item.source)?.label || (prior?prior.data.label+' · '+NodeUI.edgeField(prior,wire):item.source || item.name);
        text(article,'small',source,'workflow-report-chip').title=source;
      }
      if(node.data.detail)text(article,'small',node.data.detail,'workflow-report-detail');
    }
    for(const value of knowledge?[]:summaries) {
      const item=text(article,'p',value,'workflow-card-summary');item.title=value;
      if(value.startsWith('待配置'))article.dataset.configState='missing';
    }
    function makePort(direction, outlet) {
      const outgoing=direction==='out';
      const port=makeButton('',event=>{
        event.stopPropagation();
        if(outgoing) {
          openNodePicker({id:node.id,port:outlet.id},port);
        } else if(selectingPort) {
          const source=selectingPort;
          if(source.edge)return;
          closeNodePicker();
          linkNodes(source.id,node.id,'always',null,source.port,outlet.id);
        }
      });
      port.className='desktop-flow-port '+direction;port.dataset.port=outlet.id;
      const attached=outgoing ? valueGraph.edges.some(edge=>edge.source===node.id && (edge.output || 'value')===outlet.id) :
        valueGraph.edges.some(edge=>edge.target===node.id && (edge.input||'value')===outlet.id);
      port.classList.toggle('connected',attached);
      port.disabled=showingRun() || outgoing && Boolean(workflowCatalog && !workflowCatalog.nodes[kind]);
      const type=outlet.type || workflowCatalog?.nodes[kind]?.[outgoing?'output':'input'];
      port.title=[node.data.label,outlet.label,NodeUI.types[type] || type].filter(Boolean).join(' · ');
      port.setAttribute('aria-label',port.title+(outgoing?'，拖动连线或点击添加节点':'，拖动连接上游节点'));
      if(outgoing)port.setAttribute('aria-haspopup','dialog');
      return port;
    }
    for(const port of NodeUI.inputPorts(node,variables)) {
      if(port.id==='value' || agent && port.id==='source')article.append(makePort('in',port));
      else if(classifier && port.id==='source'){
        article.querySelector('.workflow-llm-card-model').append(makePort('in',{...port,label:'待分类文本'}));
      }
      else {
        const row=text(article,'div','','workflow-card-inlet');
        const label=text(row,'span',port.label+(port.required?' *':''));
        label.title=port.id+(port.label!==port.id?' · '+port.label:'');
        text(row,'small',NodeUI.types[port.type] || port.type,'workflow-port-type');
        row.append(makePort('in',port));
      }
    }
    const auxiliary=compactModel && !classifier?text(article,'div','','workflow-llm-card-outlets'):null;
    for(const [index,port] of NodeUI.ports(node,variables).entries()) {
      if(transform && port.id==='error'){
        const row=text(article,'div','异常分支','workflow-transform-error');
        row.classList.toggle('matched',Boolean(details.branch?.includes('error')));row.append(makePort('out',port));continue;
      }
      if(human && port.route){
        const row=text(article,'div','','workflow-card-outlet');
        row.dataset.case=port.id;row.classList.toggle('matched',Boolean(details.branch?.includes(port.id)));
        text(row,'strong',port.label);row.append(makePort('out',port));continue;
      }
      if(!NodeUI.branched(kind) && port.id==='value' && !port.route){article.append(makePort('out',port));continue;}
      if(auxiliary){auxiliary.append(makePort('out',port));continue;}
      const row=text(article,'div',classifier || logic?'':port.label,'workflow-card-outlet');
      if(logic) {
        const cases=node.data.config.cases || [];
        const item=cases[index], tests=item?.conditions || (item?.operation?[item]:[]);
        const name=port.id==='default'?'ELSE':index===0?'IF':'ELIF';
        row.dataset.case=port.id;row.title=[port.label,name].join(' · ');
        row.classList.toggle('matched',Boolean(details.branch?.includes(port.id)));
        const preview=text(row,'div','','workflow-branch-outlet-preview');
        if(item && (cases.length>1 || tests.length))text(preview,'small',port.label);
        if(tests.length)text(preview,'span',NodeUI.branchSummary(tests[0],node.data.config.source));
        text(row,'strong',name);
        row.append(makePort('out',port));continue;
      }
      if(classifier) {
        row.dataset.case=port.id;row.title=port.label;
        row.classList.toggle('matched',Boolean(details.branch?.includes(port.id)));
        const entry=node.data.config.cases?.find(item=>item.id===port.id);
        const description=node.data.config.strategy==='keyword'?entry?.match:entry?.description;
        const summary=text(row,'div','','workflow-classifier-case-preview');
        text(summary,'strong',port.label);
        if(description)text(summary,'small',description);
        row.append(makePort('out',port));continue;
      }
      if(port.route && details.branch?.includes(port.id))row.classList.add('tr-active');
      if(port.type)text(row,'small',NodeUI.types[port.type] || port.type,'workflow-port-type');
      const targets=valueGraph.edges.filter(edge=>edge.source===node.id&&(edge.output||'value')===port.id)
        .map(edge=>valueGraph.nodes.find(item=>item.id===edge.target)?.data.label);
      if(targets.length)text(row,'small',targets.join('、'));
      row.append(makePort('out',port));
    }
    article.addEventListener('click', () => {if(!canvasUI?.takeClick())selectNode(node.id,true);});
    article.addEventListener('keydown', event => {
      if(event.target!==article) return;
      if (canvasDrag || (showingRun() && !['Enter',' '].includes(event.key))) return;
      if (event.key === 'Enter' || event.key === ' ') {
        event.preventDefault();
        selectNode(node.id, true);
      } else if (event.key.startsWith('Arrow')) {
        event.preventDefault();
        const step = event.shiftKey ? 32 : 8, next = {...node.position};
        if (event.key === 'ArrowLeft') next.x -= step;
        if (event.key === 'ArrowRight') next.x += step;
        if (event.key === 'ArrowUp') next.y -= step;
        if (event.key === 'ArrowDown') next.y += step;
        moveNodes(node.id,shiftedPositions(selectionFor(node.id),next.x-node.position.x,next.y-node.position.y));
      } else if (event.key === 'Delete' && document.activeElement === article) {
        event.preventDefault();
        removeNode(selectionFor(node.id));
      }
    });
    return article;
  }

  function canvasRoutes(view) {
    // Dragging translates cards without changing their size or relative port
    // offsets. The cache belongs only to this pointer gesture and render.
    const drag=canvasDrag?.source===view && canvasDrag.preview?canvasDrag:null;
    let boxes=drag?.boxes;
    if(!boxes){
      const elements=new Map(Array.from($('desktop-workflow-nodes').children,el=>[el.dataset.workflowNode,el]));
      boxes=new Map(view.nodes.map(node=>{
        const element=elements.get(node.id);
        return [node.id,{id:node.id,element,width:element?.offsetWidth || 208,
          height:element?.offsetHeight || 100,ports:new Map()}];
      }));
      if(drag)drag.boxes=boxes;
    }
    for(const node of view.nodes){
      const box=boxes.get(node.id), {x,y}=nodePosition(node);
      box.left=x;box.top=y;box.right=x+box.width;box.bottom=y+box.height;
    }
    const route=CanvasUI.edgeRouter([...boxes.values()]);
    // A newly opened graph can render before its saved zoom reaches the surface.
    // Measure in the currently painted coordinate system and discard screen jitter.
    const scale=new DOMMatrixReadOnly($('desktop-workflow-surface').style.transform || undefined).a;
    const local=delta=>Math.round(delta/scale*64)/64;
    function anchor(id,direction,portId='value'){
      const box=boxes.get(id), key=direction+'-'+portId;
      let offset=box.ports.get(key);
      if(!offset){
        box.bounds??=box.element?.getBoundingClientRect();
        const button=box.element?.querySelector(`.desktop-flow-port.${direction}[data-port="${CSS.escape(portId)}"]`);
        const port=button?.getBoundingClientRect();
        offset=port?.width?{x:local(port.left+port.width/2-box.bounds.left),
          y:local(port.top+port.height/2-box.bounds.top),
          bottom:button.parentElement.classList.contains('workflow-llm-card-outlets')}:{x:direction==='out'?box.width:0,y:box.height/2};
        box.ports.set(key,offset);
      }
      return {id,x:box.left+offset.x,y:box.top+offset.y,bottom:offset.bottom};
    }
    return edge=>{
      const from=anchor(edge.source,'out',edge.output), to=anchor(edge.target,'in',edge.input);
      if(showingRun() && edge.lane!=null)return WorkflowPrediction.nextRow(from,to,edge.lane);
      return route(from,to) || edgeCurve(from,to);
    };
  }
  function edgeCurve(from,to) {
    const dx=to.x-from.x, dy=Math.abs(to.y-from.y);
    const bend=Math.max(28,Math.min(190,dx>0 ? dx*.46+Math.min(dy*.16,35) : Math.abs(dx)*.28+dy*.35));
    return `M ${from.x} ${from.y} C ${from.x+bend} ${from.y}, ${to.x-bend} ${to.y}, ${to.x} ${to.y}`;
  }

  function selectConnection(edge) {
    selectedEdge=showingRun()?null:edge.id;
    nodeElement(selected)?.classList.remove('selected');
    selected=edge.source;
    nodeElement(selected)?.classList.add('selected');
    renderEdges();renderInspector();
    if(selectedEdge)setMessage('拖动线身后选择左侧输入或右侧输出。右键可删除连线。');
  }

  function removeConnection(id) {
    if(showingRun() || !graph.edges.some(edge=>edge.id===id))return;
    if(selectedEdge===id)selectedEdge=null;
    commit({edges:graph.edges.filter(edge=>edge.id!==id)},'连线已删除，可撤销');
  }

  let measureWhenVisible=false;
  function renderEdges(moved) {
    const layer = $('desktop-workflow-edge-paths');
    if (!layer) return;
    const focused=layer.contains(document.activeElement) && document.activeElement.dataset.edgeId;
    const paths = [];
    const view=shownGraph(), route=canvasRoutes(view);
    measureWhenVisible=Boolean(view.edges.length && !$('desktop-workflow-nodes').firstElementChild?.offsetWidth);
    const changes=[];
    for (const edge of view.edges) {
      const source = nodeById(edge.source), target = nodeById(edge.target);
      if (!source || !target) continue;
      const geometry = route(edge);
      if (moved) {
        changes.push([edge.id,geometry]);
        continue;
      }
      const path = document.createElementNS('http://www.w3.org/2000/svg', 'path');
      path.setAttribute('d', geometry);
      path.setAttribute('class', edge.id===selectedEdge&&!showingRun()?'desktop-flow-edge selected':'desktop-flow-edge');
      path.dataset.edgeId = edge.id;
      path.dataset.source=source.id;path.dataset.target=target.id;
      const skipped=showingRun() && (statusFor(target.id)==='skipped' || statusFor(source.id)==='skipped' ||
          !NodeUI.edgeUsed(source,edge.output,runtimeFor(source.id),runtimeFor(target.id).parents));
      if(skipped)path.classList.add('skipped');
      path.setAttribute('tabindex', '0');
      path.setAttribute('aria-label', `${source.data.label} → ${target.data.label}${skipped?' · 未经过':''}`);
      const selectEdge=()=>selectConnection(edge);
      path.addEventListener('click',selectEdge);
      path.addEventListener('keydown',event=>{if(event.key==='Enter'){event.preventDefault();selectEdge();}});
      const group=document.createElementNS(path.namespaceURI,'g');
      group.setAttribute('class','workflow-edge-group'+(edge.id===selectedEdge?' selected':''));
      if(edge.id===selectingPort?.edge)group.setAttribute('data-picking','');
      if(!showingRun()) {
        const hit=document.createElementNS(path.namespaceURI,'path');
        hit.dataset.edgeHit=edge.id;
        hit.setAttribute('d',geometry);hit.setAttribute('class','desktop-flow-edge-hit');
        hit.setAttribute('aria-hidden','true');
        hit.addEventListener('click',selectEdge);
        group.append(hit,path);
        group.append(edgeInsertButton(edge,path));
      } else {
        group.append(path);
      }
      paths.push(group);
    }
    if (moved) {
      const updates=new Map(changes);
      for(const path of layer.querySelectorAll('[data-edge-id],[data-edge-hit]')){
        const d=updates.get(path.dataset.edgeId || path.dataset.edgeHit);
        if(d && path.getAttribute('d')!==d)path.setAttribute('d',d);
      }
    }else{
      layer.replaceChildren(...paths);
      if(focused)(layer.querySelector(`[data-edge-id="${CSS.escape(focused)}"]`) || $('desktop-workflow-canvas')).focus({preventScroll:true});
    }
    positionEdgeInsertButtons(layer);
    if(!moved)markIssues();
  }

  const edgeCenters=new WeakMap();
  function positionEdgeInsertButtons(layer) {
    const positions=[];
    for(const button of layer.querySelectorAll('[data-edge-insert]')) {
      const path=button.parentElement.querySelector('[data-edge-id]');
      const geometry=path.getAttribute('d');
      let center=edgeCenters.get(path);
      if(center?.geometry!==geometry){
        center={geometry,point:path.getPointAtLength(path.getTotalLength()/2)};
        edgeCenters.set(path,center);
      }
      if(center.zoom===canvasZoom)continue;
      center.zoom=canvasZoom;
      positions.push([button,center.point]);
    }
    for(const [button,point] of positions)
      button.setAttribute('transform',`translate(${point.x} ${point.y}) scale(${1/canvasZoom})`);
  }
  function edgeInsertButton(edge,path) {
    const make=tag=>document.createElementNS(path.namespaceURI,tag);
    const button=make('g'), target=nodeById(edge.target);
    button.dataset.edgeInsert=edge.id;
    button.setAttribute('role','button');button.setAttribute('tabindex','0');
    button.setAttribute('aria-label','在 '+nodeById(edge.source).data.label+' 与 '+target.data.label+' 之间插入节点');
    button.setAttribute('aria-haspopup','dialog');
    const circle=make('circle'), plus=make('path');
    circle.setAttribute('r','11');plus.setAttribute('d','M -4 0 H 4 M 0 -4 V 4');
    button.append(circle,plus);
    const open=event=>{
      event.preventDefault();event.stopPropagation();
      const point=path.getPointAtLength(path.getTotalLength()/2).matrixTransform(path.getScreenCTM());
      const start=nodeById(edge.source), end=nodeById(edge.target);
      const position={x:Math.round((end.position.x+start.position.x)/2),
        y:Math.round((end.position.y+start.position.y)/2)};
      openNodePicker({id:edge.source,port:edge.output || 'value',edge:edge.id,position},button,point);
    };
    button.addEventListener('click',open);
    button.addEventListener('keydown',event=>{if(['Enter',' '].includes(event.key))open(event);});
    return button;
  }

  function installEdgeDragging(canvas) {
    const svg=$('desktop-workflow-edges');
    const line=document.createElementNS(svg.namespaceURI,'path');
    line.setAttribute('class','desktop-flow-edge-preview');
    svg.append(line);
    const center=rect=>({x:rect.x+rect.width/2,y:rect.y+rect.height/2});
    const distance=(a,b)=>Math.hypot(a.x-b.x,a.y-b.y);
    const pointOf=event=>({x:event.clientX,y:event.clientY});
    function cardDistance(card,point) {
      const rect=card.getBoundingClientRect();
      return Math.hypot(Math.max(rect.left-point.x,0,point.x-rect.right),Math.max(rect.top-point.y,0,point.y-rect.bottom));
    }
    function destination(event,drag) {
      const hit=document.elementFromPoint(event.clientX,event.clientY);
      if(!hit || !canvas.contains(hit))return null;
      const card=hit.closest('[data-workflow-node]'), direct=hit.closest('.desktop-flow-port');
      const point=pointOf(event), variables=NodeUI.isVariable(graph);
      const candidates=card?[card]:[...canvas.querySelectorAll('[data-workflow-node]')]
        .map(node=>({node,gap:cardDistance(node,point)}))
        .filter(({gap})=>gap<=20).sort((a,b)=>a.gap-b.gap).map(({node})=>node);
      for(const candidate of candidates) {
        const right=direct?direct.classList.contains('out'):point.x>=center(candidate.getBoundingClientRect()).x;
        const end=drag.edge?(right?'source':'target'):drag.end;
        const side=end==='source'?'out':'in';
        const ports=direct?[direct]:[...candidate.querySelectorAll('.desktop-flow-port.'+side)];
        const drop=ports.filter(port=>!port.disabled && port.classList.contains(side))
          .map(port=>({port,position:center(port.getBoundingClientRect())}))
          .sort((a,b)=>distance(point,a.position)-distance(point,b.position))[0];
        if(!drop)continue;
        const id=candidate.dataset.workflowNode, name=drop.port.dataset.port;
        const source=end==='source'?id:drag.source, target=end==='target'?id:drag.target;
        const output=(end==='source'?name:drag.output) || 'value', input=(end==='target'?name:drag.input) || 'value';
        const from=nodeById(source), to=nodeById(target), cyclic=wouldCycle(source,target,drag.edge?.id);
        const field=variables && from?GraphEdit.wireField(from,output,input,drag.edge):undefined;
        const blocked=source===target?'节点不能连接自身。':!canConnect(source,target,drag.edge?.id,output,input,field)?'此端口组合已有连线。':'';
        const bridge=!blocked && !cyclic && input==='value' && output==='value' && needsValidationLink(from,to,variables)
          ?planValidationLink(from,to,drag.edge):null;
        const valid=!blocked && (bridge && !bridge.error || draftCompatibility(from,to,output,input,variables,field) && !cyclic);
        return {...drop,card:candidate,source,target,output,input,end,bridge,valid,blocked};
      }
      return null;
    }
    function highlightDrop(drag,drop) {
      if(drag.drop?.port===drop?.port)return;
      drag.drop?.port.classList.remove('edge-drop-target');
      drag.drop?.card.classList.remove('edge-drop-card');
      drag.drop?.card.removeAttribute('data-drop-invalid');
      drop?.port.classList.add('edge-drop-target');
      drop?.card.classList.add('edge-drop-card');
      if(drop && !drop.valid) {
        drop.card.setAttribute('data-drop-invalid','');
        setMessage(drop.blocked || '此端口组合有校验问题，松手后会保留草稿连线。');
      } else if(drop?.bridge && !drop.bridge.error) {
        const label=nodeById(drop.target).data.label;
        setMessage(drop.bridge.via?`松手后经资料校验连接到 ${label}`:`松手后添加资料校验并连接到 ${label}`);
      } else if(drop && drag.edge)setMessage(`松手后改接${drop.end==='source'?'起点':'终点'} · ${drop.port.title}`);
      else if(drag.drop)setMessage(drag.message);
      drag.drop=drop;
    }
    canvas.addEventListener('pointerdown',event=>{
      if(showingRun() || canvasUI?.panning() || event.button!==0 || edgeDrag || canvasDrag) return;
      const port=event.target.closest('.desktop-flow-port');
      const start=pointOf(event);
      if(port && !port.disabled) {
        const id=port.closest('[data-workflow-node]').dataset.workflowNode, outbound=port.classList.contains('out');
        edgeDrag={end:outbound?'target':'source',source:outbound?id:null,target:outbound?null:id,
          output:outbound?port.dataset.port:'value',input:outbound?'value':port.dataset.port,
          fixed:center(port.getBoundingClientRect()),start,pointer:event.pointerId,port,graph};
        return;
      }
      const stroke=event.target.closest('[data-edge-id], [data-edge-hit], [data-edge-insert]');
      const edge=graph.edges.find(item=>item.id===(stroke?.dataset.edgeId || stroke?.dataset.edgeHit || stroke?.dataset.edgeInsert));
      if(!edge)return;
      const path=svg.querySelector('[data-edge-id="'+CSS.escape(edge.id)+'"]');
      if(!path)return;
      const matrix=path.getScreenCTM(), length=path.getTotalLength();
      const source=path.getPointAtLength(0).matrixTransform(matrix), target=path.getPointAtLength(length).matrixTransform(matrix);
      const end=!stroke.dataset.edgeInsert && distance(start,source)<distance(start,target)?'source':'target';
      edgeDrag={edge,end,anchors:{source,target},start,pointer:event.pointerId,source:edge.source,target:edge.target,
        output:edge.output,input:edge.input,graph};
    });
    canvas.addEventListener('pointermove',event=>{
      if(event.pointerId!==edgeDrag?.pointer) return;
      const drag=edgeDrag;
      if(!drag.moved) {
        if(distance(drag.start,pointOf(event))<4)return;
        drag.moved=true;
        canvas.setPointerCapture(event.pointerId);
        closeNodePicker();
        if(drag.edge)selectConnection(drag.edge);
        drag.message=message;
        canvas.classList.add('connecting');
        drag.port?.classList.add('edge-origin');
      }
      const drop=destination(event,drag);
      highlightDrop(drag,drop);
      const inverse=svg.getScreenCTM().inverse(), point=drop?.position || pointOf(event), end=drop?.end || drag.end;
      const fixed=drag.anchors?(end==='source'?drag.anchors.target:drag.anchors.source):drag.fixed;
      const [a,b]=(end==='source'?[point,fixed]:[fixed,point])
        .map(({x,y})=>new DOMPoint(x,y).matrixTransform(inverse));
      line.setAttribute('d',edgeCurve(a,b));
      line.classList.toggle('snapped',Boolean(drop?.valid));
      line.classList.toggle('invalid',Boolean(drop && !drop.valid));
    });
    function finish(event) {
      if(event.pointerId!==edgeDrag?.pointer || event.type==='lostpointercapture' && event.target!==canvas)return;
      const drag=edgeDrag, {edge}=drag;
      const dropped=drag.moved && event.type==='pointerup' && !showingRun() && drag.graph===graph;
      const drop=dropped && destination(event,drag);
      edgeDrag=null;
      highlightDrop(drag,null);
      drag.port?.classList.remove('edge-origin');
      canvas.classList.remove('connecting');
      line.removeAttribute('d');
      if(!dropped)return;
      if(drop) {
        if(drop.blocked){setMessage(drop.blocked);return;}
        linkNodes(drop.source,drop.target,edge?.condition || 'always',edge,drop.output,drop.input);
        return;
      }
      const hit=document.elementFromPoint(event.clientX,event.clientY);
      const card=hit?.closest('[data-workflow-node]');
      const from=nodeById(drag.source), to=card && nodeById(card.dataset.workflowNode);
      if(drag.end==='target' && needsValidationLink(from,to,NodeUI.isVariable(graph))) {
        const route=planValidationLink(from,to,drag.edge);
        if(route.error){setMessage(route.error);return;}
      }
      if(!edge && drag.end==='target' && hit && canvas.contains(hit) && !hit.closest('[data-workflow-node], [data-edge-insert],button')) {
        const position=worldPoint(canvasPoint(canvas,event));
        openNodePicker({id:drag.source,port:drag.output,position},drag.port,pointOf(event));
        return;
      }
      setMessage(edge?'请在左侧输入或右侧输出高亮后松手。':'请拖到兼容节点，或从输出拖到空白处添加节点。');
    }
    for(const event of ['pointerup','pointercancel','lostpointercapture'])canvas.addEventListener(event,finish);
    canvas.addEventListener('pointerleave',event=>{if(!edgeDrag?.moved)finish(event);});
    document.addEventListener('keydown',event=>{
      if(event.key==='Escape' && edgeDrag) {
        event.preventDefault();finish({type:'pointercancel',pointerId:edgeDrag.pointer});
      }
    });
  }

  let fittedRun=null;
  function renderCanvas() {
    const host = $('desktop-workflow-nodes');
    if (!host) return;
    const focusedId = document.activeElement?.dataset.workflowNode;
    const view=shownGraph();
    if(canvasDrag)canvasDrag.boxes=null;
    host.replaceChildren(...view.nodes.map(createNodeElement));
    if(host.firstElementChild)paintedViews.set(host.firstElementChild,view);
    for(const card of host.children)card.classList.toggle('box-selected',Boolean(canvasUI?.contains(card.dataset.workflowNode)));
    $('workflow-canvas-empty').hidden=Boolean(shownGraph().nodes.length);
    $('desktop-workflow-redo').disabled=!redoHistory.length || showingRun();
    refreshLibrary();
    renderEdges();
    canvasUI?.render();
    const next=showingRun() && view.mode==='system'?shownTask()?.id+'-'+view.nodes.length:null;
    if(next && fittedRun!==next && canvasVisible()){
      requestAnimationFrame(()=>{if(fittedRun===next && showingRun() && canvasVisible())fitCanvas();});
    }
    fittedRun=next;
    if (focusedId) nodeElement(focusedId)?.focus({preventScroll: true});
    updateSaveState();
  }

  function makeButton(label, callback) {
    const button=document.createElement('button');
    button.type='button';button.textContent=label;button.onclick=callback;
    return button;
  }

  function terms(values, className='desktop-flow-runtime') {
    const list=document.createElement('dl');list.className=className;
    for (const [label,value] of values) {
      if(value==null || value==='') continue;
      const dt=document.createElement('dt'), dd=document.createElement('dd');
      dt.textContent=label;dd.textContent=typeof value==='object'?JSON.stringify(value,null,2):String(value);list.append(dt,dd);
    }
    return list;
  }

  function connectionEditor(host,node) {
    const variables=NodeUI.isVariable(graph);
    const prediction=!variables && Object.hasOwn(PREDICTION_PANELS,node.data.type);
    const ports=NodeUI.ports(node,variables), outgoing=graph.edges.filter(edge=>edge.source===node.id);
    const incoming=graph.edges.filter(edge=>edge.target===node.id);
    const agent=node.data.type==='analysis', classifier=variables && node.data.type==='classifier';
    const logic=variables && node.data.type==='branch', knowledge=variables && NodeUI.knowledgeKinds.includes(node.data.type);
    const human=variables && node.data.type==='human';
    const transform=variables && ['template','code','list',...NodeUI.repeatKinds].includes(node.data.type);
    const dataNode=variables && NodeUI.variableEditors.includes(node.data.type);
    const requestNode=variables && NodeUI.requestKinds.includes(node.data.type);
    if(variables && node.data.type==='output' && !node.data.config.continue_flow && !outgoing.length &&
        node.data.config.fields && !node.data.config.fields.some(item=>!item.source && item.template===undefined))return;
    if(incoming.length && !prediction && !agent && !classifier && !logic && !knowledge && !human && !transform && !dataNode && !requestNode) {
      const sources=nodeSection(host,'上游连线');
      for(const edge of incoming)connectionRow(sources,edge,edge.source,variables);
    }
    const section=nodeSection(host,ports.length || outgoing.length?'下一步':'连线');
    const compactModel=node.data.type==='llm' || agent || classifier || logic || knowledge || human || transform || dataNode || requestNode || prediction;
    if(compactModel) {
      section.classList.add('workflow-llm-next');
      if(!prediction)text(section,'small','添加此工作流程中的下一个节点','hint');
    }
    for(const edge of outgoing) {
      const port=edge.output || 'value';
      if(!ports.some(item=>item.id===port))ports.push({id:port,label:'旧版出口 · '+port,legacy:true});
    }
    let extra, branchGroup;
    if(classifier || logic || human && node.data.config.actions) {
      branchGroup=text(section,'div','',logic?'workflow-classifier-next workflow-branch-next':'workflow-classifier-next');
      const badge=text(branchGroup,'div','','workflow-agent-next-source');
      badge.append(NodeUI.icon(node.data.type));
    }
    for (const [index,port] of ports.entries()) {
      if(knowledge && index>0)continue;
      const edges=knowledge?outgoing:outgoing.filter(edge=>(edge.output || 'value')===port.id);
      if(transform && node.data.type==='template' && port.id==='output' && !edges.length)continue;
      if(human && node.data.config.actions && !port.route && !edges.length)continue;
      const secondary=compactModel && !classifier && !logic && !human && !['value','error'].includes(port.id) && !edges.length;
      if(secondary && !extra) {
        extra=text(section,'details','','workflow-connect-manual');
        text(extra,'summary','更多输出端口');
      }
      const links=text(branchGroup || (secondary?extra:section),'div','','workflow-next-port');
      if((agent || knowledge || transform || dataNode || requestNode || prediction) && port.id==='value') {
        links.classList.add('workflow-agent-next-main');
        if(knowledge || transform || dataNode || requestNode)links.classList.add('workflow-knowledge-next');
        const badge=text(links,'div','','workflow-agent-next-source');
        badge.append(NodeUI.icon(node.data.type,agent));
      }
      if(!compactModel || port.id!=='value')text(links,'small',(transform || requestNode) && port.id==='error'?'异常分支':
        logic && !port.legacy?(port.id==='default'?'ELSE':node.data.config.cases.length===1?'IF':port.label):
          classifier && port.id!=='default' && !port.legacy?'分类 '+(index+1)+' · '+port.label:port.label);
      for(const edge of edges)connectionRow(links,edge,edge.target,variables);
      if(!port.legacy && workflowCatalog?.nodes[node.data.type]) {
        const label=compactModel && (port.id==='value' || classifier || logic || human)?(edges.length?'＋ 添加并行节点':'＋ 选择下一个节点'):'+ 添加下游';
        const add=makeButton(label,()=>openNodePicker({id:node.id,port:port.id},add));
        links.append(add);
      }
    }
    const manual=document.createElement('details');manual.className='workflow-connect-manual';
    text(manual,'summary','手动连接');
    if((agent || classifier || logic || knowledge || human || transform || dataNode || requestNode || prediction) && incoming.length) {
      const sources=nodeSection(manual,'上游连线');
      for(const edge of incoming)connectionRow(sources,edge,edge.source,variables);
    }
    const form=document.createElement('form');form.className='desktop-flow-connect';
    form.innerHTML='<label>从<select name="source"></select></label><label>到<select name="target"></select></label>'+
      '<label>源端口<select name="output"></select></label><label>目标端口<select name="input"></select></label><label>条件<select name="condition"></select></label><button type="submit">连接节点</button>';
    const {source,target}=form.elements;
    for(const item of graph.nodes) source.add(new Option(nodeCaption(item),item.id));

    form.elements.condition.closest('label').hidden=variables;
    form.elements.output.closest('label').hidden=!variables;
    form.elements.input.closest('label').hidden=!variables;
    const choices=()=>{
      const from=nodeById(source.value), ports=from?NodeUI.ports(from,variables):[];
      form.elements.output.replaceChildren(...ports.map(item=>new Option(item.label,item.id)));
      const to=nodeById(target.value), inputs=to?NodeUI.inputPorts(to,variables):[];
      form.elements.input.replaceChildren(...inputs.map(item=>new Option(item.label,item.id)));
      if(!inputs.length)form.elements.input.add(new Option('输入','value'));
      if(!ports.length)form.elements.output.add(new Option('输出','value'));
    };
    source.value=node.id;target.onchange=choices;
    (source.onchange=()=>{
      form.elements.condition.replaceChildren(...connectionConditions(source.value));
      const previous=target.value, candidates=graph.nodes.filter(item=>item.id!==source.value);
      target.replaceChildren(...candidates.map(item=>new Option(nodeCaption(item),item.id)));
      target.value=(candidates.find(item=>item.id===previous) || candidates.find(item=>item.data.type!=='input') || candidates[0])?.id || '';
      form.querySelector('button').disabled=!target.value;choices();
    })();
    form.onsubmit=connectNodes;manual.append(form);section.append(manual);
  }

  function nodeCaption(item) {
    const label=item.data.label;
    return graph.nodes.some(other=>other.id!==item.id && other.data.label===label)?label+'（'+item.id+'）':label;
  }
  function connectionConditions(source) {
    const options=nodeById(source)?.data.type==='tool'?workflowCatalog?.conditions || EDGE_CONDITIONS:EDGE_CONDITIONS;
    return Object.entries(options).map(([key,name])=>new Option(name,key));
  }
  function connectionRow(host,edge,id,variables) {
    const target=nodeById(id), row=text(host,'div','','desktop-flow-connection');
    row.dataset.connectionId=edge.id;
    const label=target?nodeCaption(target):id;
    const jump=makeButton('',()=>focusDownstream(id));
    jump.className='workflow-next-node';jump.disabled=!target;jump.title=label;
    jump.append(NodeUI.icon(target?.data.type));text(jump,'span',label);row.append(jump);
    if(!variables) {
      const condition=document.createElement('select');
      const path=[edge.source,edge.target].map(key=>nodeById(key)?.data.label || key).join(' → ');
      condition.setAttribute('aria-label','连线条件 '+path);
      condition.append(...connectionConditions(edge.source));
      condition.value=edge.condition;
      condition.onchange=()=>commit({edges:graph.edges.map(item=>item.id===edge.id?{...item,condition:condition.value}:item)},'连线条件已更新');
      row.append(condition);
    }
    if(variables)text(row,'small',(edge.output || 'value')+' → '+(edge.input || 'value'));
    const remove=makeButton('×',()=>removeConnection(edge.id));
    remove.setAttribute('aria-label','删除与 '+label+' 的连线');row.append(remove);
  }

  function focusReference(id) {
    if(showingRun() || !nodeById(id))return false;
    inspectorTab='config';
    focusDownstream(id);
    fitCanvas(id);
    return true;
  }
  function focusDownstream(id) {
    const node=nodeById(id);
    if(!node)return;
    selectNode(id,true);
    $('desktop-node-config').querySelector('[name="label"]')?.focus({preventScroll:true});
  }
  function nodeSection(host,title) {
    const section=text(host,'section','','workflow-node-section');text(section,'h4',title);return section;
  }
  function editForm(host,node) {
    const form=document.createElement('form');form.className='desktop-flow-form';form.id='workflow-node-editor';
    form.innerHTML='<label>节点名称 <span class="workflow-required" aria-hidden="true">*</span><input name="label" required maxlength="80"></label>';
    host.append(form);
    const description=$('desktop-node-description');
    description.value=nodeDrafts.get(node.id)?.detail ?? node.data.detail ?? '';
    return form;
  }
  function editorActions(form) {
    const feedback=text(form,'p','','warn workflow-node-feedback');feedback.setAttribute('role','status');
    const actions=text(form,'div','','desktop-flow-actions workflow-node-save');
    const save=makeButton('保存节点');save.type='submit';save.className='btn primary';actions.append(save);
    const help=text(actions,'small','应用到当前画布，保存流程后才会形成版本。','hint');
    help.id='workflow-node-apply-hint';save.setAttribute('aria-describedby',help.id);
    $('desktop-node-description').oninput=()=>form.oninput?.();
    form.addEventListener('input',event=>{
      if(event.target.validity?.valid && !event.target.matches('[data-reference],[data-model-validation],[data-path-error]'))event.target.removeAttribute('aria-invalid');
      if(feedback.hidden || feedback.textContent && !form.querySelector('[aria-invalid="true"]:not(:disabled)')) {
        feedback.textContent='';
        feedback.hidden=false;
      }
      put('desktop-node-heading',form.elements.label.value || '未命名节点');
    });
    form.addEventListener('invalid',event=>{
      revealField(event.target,event.target.validationMessage);
      feedback.hidden=false;
      feedback.textContent='请检查标记的必填项和参数。';
    },true);
    return feedback;
  }
  function revealField(field, message) {
    if(!field)return;
    const parents=[];
    for(let parent=field.parentElement;parent;parent=parent.parentElement)parents.unshift(parent);
    for(const parent of parents){
      if(parent.matches('details'))parent.open=true;
      if(parent.isConnected && parent.hasAttribute('popover') && parent.showPopover && !parent.matches(':popover-open'))parent.showPopover();
    }
    field.setAttribute('aria-invalid','true');
    const note=field.closest('.workflow-llm-param')?.querySelector('.workflow-param-note');
    if(note && message)note.textContent=message;
    const label=note?null:field.closest('.workflow-transform-editor') || field.closest('label');
    if(label && message) {
      let error=label.querySelector('.workflow-field-error');
      if(!error)error=text(label,'small','','warn workflow-field-error');
      error.textContent=message;error.id ||= 'workflow-field-error-'+crypto.randomUUID();
      const refs=(field.getAttribute('aria-describedby') || '').split(/\s+/).filter(id=>id && id!==error.id);
      field.setAttribute('aria-describedby',[...refs,error.id].join(' '));
      field.addEventListener('input',()=>{
        error.remove();field.removeAttribute('aria-invalid');
        if(refs.length)field.setAttribute('aria-describedby',refs.join(' '));else field.removeAttribute('aria-describedby');
      },{once:true});
    }else field.addEventListener('input',()=>field.removeAttribute('aria-invalid'),{once:true});
    field.focus({preventScroll:true});
    field.scrollIntoView({block:'nearest',inline:'nearest'});
    if(message)NodeUI.locateText(field,message);
  }

  function showFieldError(form,field,message) {
    revealField(field,message);
    const feedback=form.querySelector('.workflow-node-feedback');
    feedback.textContent=message;
    feedback.hidden=[...form.querySelectorAll('.workflow-field-error')].some(el=>el.textContent===message && el.getClientRects().length);
  }

  async function modelDraft(model,description,format) {
    const scope=AnalysisMode.capture();
    const start='draft_start', generate='draft_model', output='draft_output';
    const schema=format==='json';
    const label=schema?'Schema':'提示词';
    const instructions=(schema?'Return a Draft 2020-12 JSON Schema object with an object root. Use only type, description, '+
      'properties, required, items, enum and additionalProperties.':
      'Rewrite the supplied prompt for clarity. Preserve its language, intended task and all variable placeholders. Return only the rewritten prompt.')+
      '\n{{draft_start.message}}';
    const draft={version:2,nodes:[
      {id:start,data:{type:'input',label:label+'需求',enabled:true,config:{fields:[]}}},
      {id:generate,data:{type:'llm',label:'生成'+label+'草稿',enabled:true,
        config:{...(model?{model}:{}),template:instructions,format,retry:{count:0,interval_ms:0,backoff:1}}}},
      {id:output,data:{type:'output',label:label+'结果',enabled:true,config:{source:generate+'.value',format}}}
    ],edges:[{source:start,target:generate},{source:generate,target:output}]};
    const created=await api('tasks','POST',{message:description,parameters:{},model_id:AnalysisMode.read('model'),
      workflow:{mode:'custom',key:crypto.randomUUID(),graph:draft}},undefined,scope);
    const until=Date.now()+125000;
    let task=created;
    while(['submitted','working'].includes(task.status.state) && Date.now()<until && AnalysisMode.current(scope)) {
      await new Promise(resolve=>setTimeout(resolve,450));
      if (!AnalysisMode.current(scope)) break;
      task=await api('tasks/'+encodeURIComponent(created.id),'GET',undefined,undefined,scope);
    }
    const result=task.artifacts?.[0]?.parts?.[0]?.data?.workflow_outputs?.[0]?.value;
    if(task.status.state!=='completed' || (schema?result?.type!=='object':typeof result!=='string' || !result.trim()))
      throw Error(task.metadata?.error?.message || '模型未生成有效的'+label+'草稿。');
    return result;
  }

  function forecastAgentService() {
    const id=settings?.agents?.main?.endpoint_id;
    return id && (endpoints.find(item=>item.id===id) || {name:'主 Agent 服务不可用',enabled:false});
  }
  function workflowModels(prediction=false) {
    const selectedModel=AnalysisMode.read('model',professional), mainModel=settings?.agents?.main?.model_id;
    return {items:window.ModelDirectory?.workflowItems() || safeProfiles(),state:consoleConfigState,inherited:selectedModel || mainModel || settings?.default_model_id,
      externalAgent:prediction?forecastAgentService():null,
      sharedNodes:id=>graph.nodes.filter(item=>item.id!==selected && item.data.config?.shared_model===id)
        .map(item=>({id:item.id,label:item.data.label,config:item.data.config,dirty:nodeDrafts.has(item.id)})),
      effort:$('task-effort')?.value || settings?.default_reasoning_effort,
      roleTemperature:settings?.agents?.main?.temperature,globalTemperature:settings?.global_temperature,
      source:selectedModel?'运行入口选择':mainModel?'主角色模型':'工作区默认模型',
      schemaDraft:(model,description)=>modelDraft(model,description,'json'),
      promptDraft:(model,description)=>modelDraft(model,description,'text'),
      manage:id=>{
        window.ConsoleNavigation.navigate('settings',{panel:'models',focus:true});
        const profile=safeProfiles().find(item=>item.id===id);
        if(!profile || !$('model-form')?.checkVisibility() || window.DesktopSettings?.saving('model'))return;
        if($('model-form').hasAttribute('data-model-draft')){
          notice('已保留模型表单的未保存修改。保存后可在列表中编辑「'+profile.name+'」。');
          return;
        }
        editModel(profile);
        $('model-form').querySelector('.desktop-model-advanced').open=true;
        $('model-supported').focus();
      },
      retry:()=>refreshConsole().catch(error=>notice(error.message,true))};
  }
  function compactEditor(form,saved) {
    form.classList.add('workflow-llm-form');
    if(saved)form.dataset.dirty='';
    const label=form.elements.label;
    label.closest('label').classList.add('workflow-llm-rename');
    $('desktop-node-heading').onclick=()=>{
      label.closest('label').classList.add('editing');
      label.focus();
    };
  }
  function modelSections(form,saved) {
    const model=nodeSection(form,'模型');
    form.prepend(model);
    compactEditor(form,saved);
    const parameters=text(model,'div','','workflow-llm-parameters');
    parameters.popover='auto';
    return {model,modelParameters:text(parameters,'div','','workflow-llm-parameter-body')};
  }
  function agentSections(form,sections,typed,toolSource) {
    form.classList.add('workflow-agent-form');
    sections.strategy=nodeSection(form,'AGENT 策略');
    form.prepend(sections.strategy);
    for(const [key,title] of Object.entries({allowed:'允许的工具',tools:'工具列表',instruction:'',context:'上下文',
      query:'',files:'当前轮文件',iterations:'最大迭代次数',output:'',failure:'异常处理'})) {
      sections[key]=nodeSection(form,title);sections[key].dataset.agentSection=key;
    }
    for(const section of [sections.strategy,sections.model,sections.tools,sections.iterations])
      text(section.querySelector('h4'),'span',' *','workflow-required');
    const outputs=text(sections.output,'details','','workflow-agent-output-types');
    text(outputs,'summary','输出变量');
    sections.output=outputs;
    for(const [key,type] of Object.entries(typed)) {
      const row=text(outputs,'div','','workflow-agent-output-row');
      text(row,'code',key);text(row,'small',NodeUI.types[type] || type);
    }
    if(toolSource) {
      sections.toolSource=text(sections.tools,'details','','workflow-agent-tool-arguments');
      text(sections.toolSource,'summary','调用参数');
    }
  }
  function forecastAgentEditor(host,node) {
    const form=editForm(host,node), saved=nodeDrafts.get(node.id), label=form.elements.label;
    label.value=saved?.label ?? node.data.label;
    const cfg={...(saved?.config || node.data.config),failurePolicy:saved?.failurePolicy || node.data.failurePolicy || 'stop'};
    if(saved && !saved.config)for(const key of ['model','instruction','tools'])if(Object.hasOwn(saved,key))cfg[key]=saved[key];
    const sections=modelSections(form,saved);
    agentSections(form,sections,{analysis:'预测分析结果'},false);
    const models=workflowModels(true), readers=NodeUI.modelSettings(sections.model,sections.modelParameters,null,cfg,models);
    const refs=Object.entries({subject:'预测标的',direction:'预测方向',goal:'本轮分析目标',facts:'已校验事实',constraints:'本轮约束'})
      .map(([key,label])=>({ref:'request.'+key,label}));
    NodeUI.agentFeatures(sections,cfg,refs,models,readers,true);
    const fields=draft=>Object.fromEntries(Object.entries(readers).map(([key,get])=>[key,get(draft)])
      .filter(([key,value])=>value!==undefined && (key!=='strategy' || value!=='fixed' || cfg.strategy)));
    const details=()=>({label:label.value,detail:$('desktop-node-description').value,failurePolicy:form.elements.failurePolicy.value});
    const feedback=editorActions(form);
    form.oninput=()=>{
      rememberEditor(node,{...details(),config:fields(true)});
      form.dataset.dirty='';
      feedback.textContent='';
    };
    form.onsubmit=event=>{
      event.preventDefault();
      try {
        const data={...node.data,...details(),config:fields(false),enabled:true};
        data.label=data.label.trim();data.detail=data.detail.trim();
        if(!data.label){feedback.textContent='请填写节点名称。';return;}
        document.activeElement?.blur();
        const change=WorkflowModelControls.save(form,graph.nodes,{...node,data});
        commit({nodes:change.nodes},change.message,node.id);
      } catch(error) {showFieldError(form,error.field,error.message);}
    };
  }
  function variableEditor(host,node) {
    const form=editForm(host,node);form.noValidate=true;
    const saved=nodeDrafts.get(node.id), original=node.data.config;
    const fields=form.elements;
    fields.label.value=saved?.label ?? node.data.label;
    const kind=node.data.type;
    const agent=kind==='analysis', classifier=kind==='classifier', logic=kind==='branch', modelNode=['llm','analysis','classifier'].includes(kind);
    const human=kind==='human', report=kind==='output' && Array.isArray((saved?.config || original).fields);
    const transform=['template','code'].includes(kind);
    const dataNode=NodeUI.variableEditors.includes(kind);
    const repeat=NodeUI.repeatKinds.includes(kind);
    const requestNode=NodeUI.requestKinds.includes(kind);
    const listNode=kind==='list';
    const sections=modelNode?modelSections(form,saved):{};
    const knowledge=NodeUI.knowledgeKinds.includes(kind), hasSource=Object.hasOwn(NodeUI.sourceTypes,kind);
    const inputs=hasSource && !agent && !classifier && !logic && !knowledge && !report && !transform && !dataNode && !repeat && !requestNode && !listNode?nodeSection(form,'输入'):null;
    if(logic) {
      compactEditor(form,saved);
      form.classList.add('workflow-branch-form');
    }
    if(knowledge){compactEditor(form,saved);form.classList.add('workflow-knowledge-form');}
    if(human || kind==='output'){compactEditor(form,saved);form.classList.add('workflow-review-form');}
    if(transform){compactEditor(form,saved);form.classList.add('workflow-transform-form');}
    if(dataNode){compactEditor(form,saved);form.classList.add('workflow-data-form');}
    if(repeat){compactEditor(form,saved);form.classList.add('workflow-repeat-form');}
    if(requestNode){compactEditor(form,saved);form.classList.add('workflow-request-form');}
    if(listNode){compactEditor(form,saved);form.classList.add('workflow-list-form');}
    if(kind==='llm') {
      sections.prompt=nodeSection(form,'有序消息');
      sections.prompt.classList.add('workflow-llm-prompt');
      sections.context=nodeSection(form,'变量与上下文');
      sections.vision=nodeSection(form,'视觉');
      sections.output=nodeSection(form,'输出变量');
      sections.reasoning=nodeSection(form,'启用推理标签分离');
      sections.retry=nodeSection(form,'失败时重试');
      sections.failure=nodeSection(form,'异常处理');
    }
    if(agent) {
      const typed=NodeUI.outputs({...node,data:{...node.data,config:{...original,...saved?.config,strategy:'fixed'}}},true);
      agentSections(form,sections,typed,hasSource);
    }
    if(classifier) {
      form.classList.add('workflow-classifier-form');
      text(sections.model.querySelector('h4'),'span',' *','workflow-required');
      sections.input=nodeSection(form,'输入变量');
      text(sections.input.querySelector('h4'),'span',' *','workflow-required');
      sections.vision=nodeSection(form,'视觉');
      sections.cases=nodeSection(form,'分类');
      text(sections.cases.querySelector('h4'),'span',' *','workflow-required');
      sections.advanced=text(nodeSection(form,''),'details','','workflow-classifier-details');
      text(sections.advanced,'summary','高级设置');
      const output=text(nodeSection(form,''),'details','','workflow-classifier-details');
      text(output,'summary','输出变量');
      output.append(terms(Object.entries(NodeUI.outputs(node,true)).map(([name,type])=>[name,NodeUI.types[type] || type])));
    }
    const settingTitles={input:'输入',output:'返回设置',answer:'回复',template:'模板转换',extract:'提取设置',
      aggregate:'汇合设置',assign:'赋值设置',human:'处理设置',iteration:'迭代设置',
      loop:'循环设置',code:'代码执行',http:'请求设置',tool:'工具绑定'};
    const parameters=transform?text(form,'div','','workflow-transform-settings'):human || report?text(form,'div','','workflow-review-settings'):
      knowledge?text(form,'div','','workflow-knowledge-settings'):logic?text(form,'div','','workflow-branch-settings'):
      requestNode || listNode?text(form,'div','',listNode?'workflow-list-settings':'workflow-request-settings'):
      dataNode || repeat?text(form,'div','','workflow-data-settings'):modelNode?sections.modelParameters:nodeSection(form,settingTitles[kind] || '参数');
    const configured=saved?.config || original;
    const models=workflowModels();
    const structure=(next,description,changeActions)=>{
      if(human){
        const config={...original,actions:changeActions(original.actions || []),channel:original.channel || next.channel};
        const candidate={...node,data:{...node.data,config}}, ports=new Set(NodeUI.ports(candidate,true).map(item=>item.id));
        const removed=graph.edges.filter(edge=>edge.source===node.id && !ports.has(edge.output || 'value'));
        if(removed.length && !confirm('移除操作会断开 '+removed.length+' 条连线。可以撤销此操作。继续吗？'))return false;
        const draft={label:fields.label.value,detail:fields.detail.value,config:next};
        commit({...graph,nodes:graph.nodes.map(item=>item.id===node.id?candidate:item),edges:graph.edges.filter(edge=>!removed.includes(edge))},
          description,node.id,draft);
        return true;
      }
      const ports=new Set([...next.cases.map(item=>item.id),...(next.fallback?['default']:[])]);
      const removed=graph.edges.filter(edge=>edge.source===node.id && !ports.has(edge.output || 'value'));
      if(removed.length && !confirm(`移除分支会断开 ${removed.length} 条连线。可以撤销此操作。继续吗？`))return;
      const draft=nodeDrafts.has(node.id)?{label:fields.label.value,detail:fields.detail.value,config:next}:null;
      const config={...original,fallback:next.fallback,cases:next.cases.map(item=>
        original?.cases?.find(previous=>previous.id===item.id) || {id:item.id,label:item.label,logic:'and',conditions:[]})};
      commit({...graph,nodes:graph.nodes.map(item=>item.id===node.id?{...item,data:{...item.data,config}}:item),
        edges:graph.edges.filter(edge=>!removed.includes(edge))},description,node.id,draft);
    };
    const config=NodeUI.settings(parameters,node,graph,configured,{inputs:sections.toolSource || inputs || parameters,sections,models,drafts:nodeDrafts,
      previousActions:()=>[savedGraph,...history,...redoHistory].flatMap(snapshot=>{
        const actions=snapshot?.nodes?.find(item=>item.id===node.id)?.data?.config?.actions;
        return Array.isArray(actions)?actions.map(action=>action?.id):[];
      }),
      knowledgeAccess:{context:knowledgeContext,setScope:setKnowledgeScope},
      options:workflowCatalog?.nodes[kind]?.options,structure,importBody:raw=>{
        const {version,nodes,edges}=normalizeGraph(safeLegacy(raw),{historical:true});
        if(raw.version!==2 || !NodeUI.isVariable({nodes}))throw Error('请选择第 2 版通用变量流程');
        return {version,nodes,edges};
      }});
    const feedback=editorActions(form);
    form.oninput=()=>{
      rememberEditor(node,{label:fields.label.value,detail:fields.detail.value,config:config(true)});
      form.dataset.dirty='';
      feedback.textContent='';
    };
    form.onsubmit=event=>{
      event.preventDefault();
      try {
        const data={...node.data,label:fields.label.value.trim(),detail:fields.detail.value.trim(),config:config(false)};
        const literal=GraphEdit.literalIssue(data.config);
        if(literal){feedback.textContent=literal+' · '+literalWarning;return;}
        if(!data.label){feedback.textContent='请填写节点名称。';return;}
        const updated={...node,data};
        const available=NodeUI.ports(updated,true).map(port=>port.id);
        const inputs=NodeUI.inputPorts(updated,true).map(port=>port.id);
        const oldOutputs=NodeUI.outputs(node,true), outputs=NodeUI.outputs(updated,true);
        const affected=graph.edges.filter(edge=>edge.source===node.id && (!available.includes(edge.output||'value') ||
          edge.field && !Object.hasOwn(outputs,edge.field)) ||
          edge.target===node.id && edge.input && !inputs.includes(edge.input));
        const changes=new Map(Object.keys(oldOutputs).filter(key=>oldOutputs[key]!==outputs[key])
          .map(key=>[node.id+'.'+key,outputs[key]]));
        const incompatible=graph.edges.filter(edge=>{
          if(affected.includes(edge) || (edge.source!==node.id && edge.target!==node.id))return false;
          const from=nodeById(edge.source),to=nodeById(edge.target), output=edge.output || 'value',input=edge.input || 'value';
          return draftCompatibility(from,to,output,input,true,edge.field) &&
            !draftCompatibility(from.id===node.id?updated:from,to.id===node.id?updated:to,output,input,true,edge.field);
        });
        const readers=graph.nodes.filter(item=>item.id!==node.id).flatMap(item=>{
          const refs=new Set([item.data.config,nodeDrafts.get(item.id)?.config].flatMap(config=>{
            const affected=NodeUI.references(config).filter(ref=>changes.has(ref) && !NodeUI.acceptsReference(item,config,ref,changes.get(ref)));
            if(kind==='input' && item.data.type==='assign')for(const row of config?.assignments || (config?[config]:[])){
              if(row.scope==='conversation' && !data.config.session_variables?.some(field=>field.name===row.name && field.type===row.value_type))
                affected.push('会话变量 '+row.name);
            }
            return affected;
          }));
          return refs.size?[`${item.data.label} · ${[...refs].join('、')}`]:[];
        });
        const impactedEdges=[...affected,...incompatible];
        if(impactedEdges.length || readers.length) {
          const links=impactedEdges.map(edge=>`${nodeById(edge.source)?.data.label || edge.source}.${edge.field || edge.output || 'value'} → ${nodeById(edge.target)?.data.label || edge.target}.${edge.input || 'value'}`);
          if(modelNode || requestNode || listNode || kind==='tool' || incompatible.length) {
            feedback.textContent=['请先调整受影响的连线或引用',...links,...readers].join(' · ');
            return;
          }
          const warning=['受影响的连线和引用',
            ...(affected.length?[`保存将移除 ${affected.length} 条连线。`]:[]),...links,...readers,'此修改可撤销。继续吗？'];
          if(!confirm(warning.join('\n')))return;
        }
        document.activeElement?.blur();
        const change=WorkflowModelControls.save(form,graph.nodes,updated);
        commit({nodes:change.nodes,edges:graph.edges.filter(edge=>!affected.includes(edge))},
          affected.length?`节点已更新，移除 ${affected.length} 条连线`:change.message,node.id);
      } catch (error) {showFieldError(form,error.field,error.message);}
    };
    const result=Object.entries(NodeUI.outputs({...node,data:{...node.data,config:saved?.config||original}},true));
    if(kind==='llm')NodeUI.llmOutputList(sections.output,result,configured);
    else if(knowledge){
      const output=text(nodeSection(host,''),'details','','workflow-knowledge-output');
      text(output,'summary','输出变量');
      output.append(terms([['result','Array[Object]'],['  text','命中文本'],['  filename','文档标题'],['  metadata','文档元数据'],
        ['  citation_id','引用标识'],['  library_id','知识库标识'],['  source_version','来源版本'],['hits','同 result（兼容出口）']]));
    }
    else if(!agent && !classifier && !logic && !listNode && !['output','code','iteration'].includes(kind)) {
      const fields=text(nodeSection(host,''),'details','','workflow-node-output-fields');
      text(fields,'summary','输出变量');
      const values=text(fields,'div','');
      fields.open=kind==='document';
      const inspect=cfg=>{
        const result=Object.entries(NodeUI.outputs({...node,data:{...node.data,config:cfg}},true))
          .filter(([name])=>kind==='template'?name==='output':kind==='document'?name==='text':kind==='aggregate'?name!=='value':true);
        fields.hidden=!result.length;
        values.replaceChildren(terms(result.map(([name,type])=>[name,kind==='document' && type==='list'?'文本列表':NodeUI.types[type] || type])));
      };
      inspect(configured);
      form.addEventListener('input',()=>inspect(nodeDrafts.get(node.id)?.config || original));
    }
  }

  let databaseFiles;
  let databaseScan={scope:'common',directory:''};
  function databaseForm(form,fields,database) {
    if (!database) return ()=>{};
    for (const [name,choices,fallback] of [['source',database.sources,'tasks'],['query',database.queries,database.defaults.query],
      ['scope',database.scopes,database.defaults.scope]]) {
      for (const [key,label] of Object.entries(choices || {})) form.elements[name].add(new Option(label,key));
      form.elements[name].value=fields[name] ?? fallback;
    }
    for (const name of ['path','table','symbol_column']) form.elements[name].value=fields[name] ?? '';
    form.elements.limit.max=database.max_results;
    form.elements.limit.value=fields.limit ?? database.defaults.limit;
    form.elements.include_fact.checked=fields.include_fact ?? database.defaults.include_fact;
    const tables=form.querySelector('#workflow-database-tables'), status=form.querySelector('[data-database-status]');
    const button=form.querySelector('[data-database-inspect]');
    const picker=form.querySelector('[data-database-files]'), refresh=form.querySelector('[data-database-refresh]');
    const scanStatus=form.querySelector('[data-database-scan-status]');
    const scope=form.querySelector('[data-scan-scope]'), folder=form.querySelector('[data-scan-folder]');
    scope.value=databaseScan.scope;
    folder.value=databaseScan.directory;
    const showFolder=()=>{folder.closest('label').hidden=scope.value!=='directory';};
    scope.onchange=showFolder;
    showFolder();
    let requested=false;
    async function scan(force=false) {
      const selection={scope:scope.value,directory:folder.value.trim()};
      if (force && selection.scope==='directory' && !selection.directory) {
        scanStatus.textContent='请先填写本机目录的绝对路径';
        return;
      }
      requested=true;
      refresh.disabled=true;
      scanStatus.textContent='正在查找 SQLite 文件…';
      if (force || !databaseFiles) {
        databaseScan=selection;
        const loading=selection.scope==='common'?api('workflows/database/discover'):
          api('workflows/database/discover','POST',selection);
        const cached=loading.catch(error=>{if(databaseFiles===cached)databaseFiles=null;throw error;});
        databaseFiles=cached;
      }
      try {
        const request=databaseFiles, data=await request;
        if(!form.isConnected || request!==databaseFiles)return;
        picker.replaceChildren(new Option('选择已发现的文件',''));
        for (const file of data.files) picker.add(new Option(`${file.name} · ${file.path}`,file.path));
        picker.value=form.elements.path.value;
        if (!picker.value) picker.selectedIndex=0;
        const count=data.files.length?`发现 ${data.files.length} 个文件`:'当前范围暂无候选文件';
        scanStatus.textContent=count+(data.truncated?'，结果部分显示，可缩小到指定目录':'');
      } catch(error) {scanStatus.textContent=error.message;}
      finally {refresh.disabled=false;}
    }
    refresh.onclick=()=>scan(true);
    picker.onchange=()=>{
      if (!picker.value || picker.value===form.elements.path.value) return;
      form.elements.path.value=picker.value;
      form.elements.path.dispatchEvent(new Event('input',{bubbles:true}));
      button.click();
    };
    form.elements.path.addEventListener('input',()=>{
      tables.replaceChildren();status.textContent='';form.elements.table.value='';form.elements.symbol_column.value='';
      picker.value=form.elements.path.value;
      if (!picker.value) picker.selectedIndex=0;
    });
    button.onclick=async()=>{
      const path=form.elements.path.value.trim();
      if (!path) {status.textContent='请先填写 SQLite 文件路径';return;}
      button.disabled=true;status.textContent='正在读取数据表…';
      try {
        const result=await api('workflows/database/inspect','POST',{path});
        if (!form.isConnected || form.elements.path.value.trim()!==path || form.elements.source.value!=='sqlite') return;
        tables.replaceChildren(...result.tables.map(name=>new Option(name,name)));
        status.textContent=result.tables.length ? `连接成功，找到 ${result.tables.length}${result.has_more?'+':''} 张表。可在数据表字段中选择。` : '连接成功，暂无可查询的表';
      } catch(error) {
        if (form.elements.path.value.trim()===path) status.textContent=error.message;
      } finally {button.disabled=false;}
    };
    return ()=>{if(!requested) scan();};
  }

  async function fillMcpTools(form, force=false) {
    const list=form.querySelector('#workflow-mcp-tools');
    const refresh=form.querySelector('[data-reload-mcp]'), status=form.querySelector('[data-mcp-status]');
    if((list.dataset.requested && !force) || refresh.disabled) return;
    list.dataset.requested='true';
    refresh.disabled=true;
    status.textContent='正在读取主 Agent 的只读工具…';
    try{
      const data=await window.ToolsCenter.loadMcpChoices(), {bindings}=data;
      if(!form.isConnected)return;
      list.replaceChildren(...Object.entries(bindings).filter(([id])=>data.definitions?.[id]?.context!==false)
        .map(([id,label])=>new Option(label,id)));
      form.workflowBinding.load(data);
    }catch(error){
      if(form.isConnected){
        list.replaceChildren();
        status.textContent='工具读取失败，可刷新重试。'+error.message;
      }
    }finally{
      refresh.disabled=false;
    }
  }

  function legacyInfo(host,node){
    const previous=text(host,'details','','workflow-connect-manual');
    previous.dataset.legacyInfo='';
    text(previous,'summary','旧版配置');
    const {legacy,modelVersion}=node.data;
    previous.append(terms([['模型版本',modelVersion ?? legacy?.modelVersion],['原配置',legacy]]));
  }
  function legacyEditor(host,node) {
    const current=node.data, edit=nodeDrafts.get(node.id);
    const form=editForm(host,node), section=nodeSection(form,'兼容信息');
    form.elements.label.value=edit?.label ?? current.label;
    text(section,'p','此旧卡没有可用执行器。请核对旧版配置，手动选择节点类型，再配置新节点。旧步骤标识仅用于回看。','hint');
    section.append(terms([['原类型',current.type],['节点标识',node.id],
      ['模型版本',current.modelVersion],['原条件',current.legacy?.condition]]));
    legacyInfo(section,node);
    const label=text(form,'label','节点类型'), picker=text(label,'select','');
    picker.name='type';
    picker.add(new Option('保留当前旧卡 · '+current.type,current.type));
    const choices=()=>window.WorkflowNodeUpgrade.legacyChoices(graph,workflowCatalog?.nodes);
    for(const kind of choices())picker.add(new Option(nodeTypeLabel(kind),kind));
    if(edit?.type && choices().includes(edit.type))picker.value=edit.type;
    const hint=text(form,'p','','hint');
    const feedback=editorActions(form);
    const fields=()=>({label:form.elements.label.value,detail:form.elements.detail.value,type:picker.value});
    const update=()=>{
      hint.textContent=picker.value===current.type?'保留为草稿，可稍后处理。':
        '保留节点 ID、位置和兼容连线。原参数仅供核对，请按新类型重新配置。';
      form.querySelector('[type=submit]').textContent=picker.value===current.type?'保存节点':'检查并替换';
    };
    form.oninput=()=>{update();rememberEditor(node,fields());};
    update();
    form.onsubmit=event=>{
      event.preventDefault();
      if(showingRun() || node!==nodeById(selected) || !form.isConnected)return;
      const change=fields();
      change.label=change.label.trim();change.detail=change.detail.trim();
      if(!change.label){feedback.textContent='请填写节点名称。';form.elements.label.focus();return;}
      if(change.type===current.type){
        const next={...node,data:{...current,...change}};
        commit({nodes:graph.nodes.map(item=>item===node?next:item)},'已保留旧卡，尚不可运行',node.id);
      }else if(choices().includes(change.type))replaceNode({id:node.id,graph,change},change.type);
      else feedback.textContent='此类型不适用于当前流程，请重新选择。';
    };
  }
  function nodeEditor(host,node) {
    const kind=node.data.type, panel=Object.hasOwn(PREDICTION_PANELS,kind)?PREDICTION_PANELS[kind]:null;
    const spec=workflowCatalog?.nodes[kind];
    const form=editForm(host,node), saved=nodeDrafts.get(node.id);
    if(panel){
      form.classList.add('workflow-llm-form');
      if(saved)form.dataset.dirty='';
    }
    const params=nodeSection(form,panel?.[0] || '参数');
    if(panel?.[1])text(params,'p',panel[1],'hint');
    if(panel)WorkflowPrediction.panel(kind,params,currentTestInput(),settings?.mail,{terms,text});
    if(kind==='input')params.append(makeButton('编辑流程输入',()=>openPredictionInput()));
    if(kind==='validation')params.append(makeButton('检查输入资料',()=>openPredictionInput()));
    if(kind==='forecast')params.append(makeButton('设置本轮归档口径',()=>openPredictionInput(false,'basis')));
    if(kind==='chart')params.append(makeButton('核对本轮序列',()=>openPredictionInput(false,'observed')));
    const controls=text(params,'div','','workflow-prediction-fields');
    controls.innerHTML=(panel?'<input type="hidden" name="type">':'<label>节点类型<select name="type"></select></label>')+
      '<label data-node-config="binding">授权 MCP 工具<input name="binding" list="workflow-mcp-tools" maxlength="193" placeholder="留空继承主 Agent 已授权工具"></label>'+
      '<datalist id="workflow-mcp-tools"></datalist>'+
      '<div data-node-config="binding"><p role="status" class="hint" data-mcp-status></p><button type="button" data-reload-mcp>刷新工具</button></div>'+
      '<label data-node-config="tool">选择工具<select name="tool" required></select></label>'+
      '<p data-node-config="tool" data-tool-detail class="hint"></p>'+
      '<label data-node-config="tool" class="desktop-flow-check"><input name="required" type="checkbox"> 缺少所需数据时触发失败策略</label>'+
      '<label data-node-config="model">分析模型<select name="model"></select></label>'+
      '<label data-node-config="renderer">渲染插件<select name="renderer"></select></label>'+
      '<label data-node-config="database">数据来源<select name="source" required></select></label>'+
      '<p data-node-config="database" class="workflow-database-scope hint"></p>'+
      '<label data-node-config="tasks">查询类型<select name="query" required></select></label>'+
      '<label data-node-config="tasks">标的范围<select name="scope" required></select></label>'+
      '<label data-node-config="sqlite">已发现的数据库<select data-database-files><option value="">选择已发现的文件</option></select></label>'+
      '<label data-node-config="sqlite">扫描范围<select data-scan-scope><option value="common">常用位置</option>'+
      '<option value="directory">指定目录</option><option value="disks">本机磁盘</option></select></label>'+
      '<label data-node-config="sqlite">目录绝对路径<input data-scan-folder maxlength="1024" placeholder="例如 D:\\data"></label>'+
      '<div data-node-config="sqlite"><button type="button" data-database-refresh>重新扫描</button><p role="status" data-database-scan-status></p></div>'+
      '<label data-node-config="sqlite">SQLite 文件绝对路径<input name="path" maxlength="1024" required></label>'+
      '<div data-node-config="sqlite"><button type="button" data-database-inspect>测试连接</button><p role="status" data-database-status></p></div>'+
      '<label data-node-config="sqlite">数据表<input name="table" list="workflow-database-tables" maxlength="128" required></label>'+
      '<datalist id="workflow-database-tables"></datalist>'+
      '<label data-node-config="sqlite">标的列（可选）<input name="symbol_column" maxlength="128" placeholder="例如 symbol"></label>'+
      '<label data-node-config="database">返回条数<input name="limit" type="number" min="1" step="1" required></label>'+
      '<label data-node-config="database" class="desktop-flow-check"><input name="include_fact" type="checkbox"> 将返回条数作为事实传给下游</label>';
    PredictionReview.configure(controls);
    form.querySelector('[data-reload-mcp]').onclick=()=>fillMcpTools(form,true);
    const policy=nodeSection(form,'执行策略');
    policy.innerHTML='<label>失败处理<select name="failurePolicy"><option value="stop">停止流程</option></select></label>'+
      '<label class="desktop-flow-check"><input name="enabled" type="checkbox"> 启用此节点</label>';
    const fields={...node.data,...node.data.config,...saved};
    form.elements.review_seconds.value=fields.review_seconds || '';
    if(panel) {
      const metadata=text(form,'details','','workflow-connect-manual');
      text(metadata,'summary','节点设置');
      metadata.append(form.elements.label.closest('label'),policy);
    }
    const tools=workflowCatalog?.nodes.tool?.options||{};
    for(const [id,entry] of Object.entries(tools)) form.elements.tool.add(new Option(entry.label,id));
    if(fields.tool && !Object.hasOwn(tools,fields.tool))form.elements.tool.add(new Option('工具已不可用',fields.tool));
    if(fields.tool) form.elements.tool.value=fields.tool;
    form.elements.required.checked=fields.required===true;
    if(!panel) {
      const types=Object.fromEntries(Object.entries(TYPE_LABEL).map(([id,label])=>[id,NodeUI.label(id)||label]));
      if(!Object.hasOwn(types,kind))types[kind]=`${kind}（草稿）`;
      for(const [id,label] of Object.entries(types)) form.elements.type.add(new Option(label,id));
    }
    form.elements.model.add(new Option('继承主 Agent',''));
    for(const model of safeProfiles()) if(model.enabled) form.elements.model.add(new Option(model.name,model.id));
    if(fields.model && ![...form.elements.model.options].some(option=>option.value===fields.model)) form.elements.model.add(new Option('模型已停用或不可用',fields.model));
    const scanDatabases=databaseForm(form,fields,workflowCatalog?.nodes.database?.options);
    for(const key of ['label','type','detail','binding','model']) form.elements[key].value=fields[key]||'';
    if(kind==='retrieval'||!panel)form.workflowBinding=WorkflowToolFields.retrieval(form,fields.contracts);
    let rendererKind;
    const sync=()=>{
      const nodeType=form.elements.type.value, renderer=form.elements.renderer;
      if(nodeType!==rendererKind){
        rendererKind=nodeType;
        const options=workflowCatalog?.nodes[nodeType]?.options;
        const allowSkip=workflowCatalog?.nodes[nodeType]?.allow_skip;
        const allowDegrade=['analysis','merge','retrieval'].includes(nodeType);
        const failure=form.elements.failurePolicy;
        failure.replaceChildren(new Option('停止流程','stop'));
        if(allowSkip)failure.add(new Option('跳过失败步骤','skip'));
        if(allowDegrade)failure.add(new Option('降级继续','degrade'));
        if(nodeType===kind && [...failure.options].some(option=>option.value===fields.failurePolicy))failure.value=fields.failurePolicy;
        form.elements.enabled.checked=(!allowSkip && !!workflowCatalog?.nodes[nodeType]) || fields.enabled!==false;
        policy.hidden=Boolean(panel && !allowSkip && !allowDegrade);
        renderer.replaceChildren(new Option('采用系统默认',''));
        if(['chart','report'].includes(nodeType)){
          for(const [value,label] of Object.entries(options||{}))renderer.add(new Option(label,value));
          if(nodeType===fields.type && fields.renderer){
            if(!Object.hasOwn(options||{},fields.renderer))renderer.add(new Option('插件不可用，请重新选择',fields.renderer));
            renderer.value=fields.renderer;
          }
        }
      }
      controls.hidden=Boolean(panel && ['input','validation','forecast','knowledge'].includes(nodeType));
      for(const label of form.querySelectorAll('[data-node-config]')) {
        const key=label.dataset.nodeConfig;
        const type=form.elements.type.value;
        const source=form.elements.source.value;
        const visible={database:type==='database',tasks:type==='database'&&source==='tasks',
          sqlite:type==='database'&&source==='sqlite',binding:type==='retrieval',tool:type==='tool',model:['analysis','merge'].includes(type),
          review:type==='delivery',renderer:['chart','report'].includes(type)};
        label.hidden=!visible[key] || (label.contains(form.querySelector('[data-scan-folder]')) &&
          form.querySelector('[data-scan-scope]').value!=='directory');
        const control=label.querySelector('input,select,textarea');
        if(control) control.disabled=label.hidden;
      }
      if(nodeType==='database') {
        const local=form.elements.source.value==='sqlite';
        form.querySelector('.workflow-database-scope').textContent=local?
          '只读查询授权的本机 SQLite 文件，仅返回计数。填写标的列后按当前标的过滤，留空则统计全表。':
          '只读查询当前用户在本模式下可访问的已完成任务。可筛选已归档预测，结果限于所选标的范围。';
        if(local)scanDatabases();
      }
      if(form.elements.type.value==='retrieval') fillMcpTools(form);
      const spec=tools[form.elements.tool.value];
      form.querySelector('[data-tool-detail]').textContent=spec?`${spec.detail}。拦截情形：${spec.requirement}。`:'';
    };
    editorActions(form);
    sync();form.oninput=()=>{
      sync();
      rememberEditor(node,{...Object.fromEntries(new FormData(form)),contracts:form.workflowBinding?.read().contracts,enabled:form.elements.enabled.checked,
        include_fact:form.elements.include_fact.checked,required:form.elements.required.checked});
      if(panel)form.dataset.dirty='';
    };
    form.onsubmit=editNode;
    if(panel && (spec?.input || spec?.output))nodeSection(host,'端口').append(terms([
      ['输入',PREDICTION_PORTS[spec.input]],['输出',PREDICTION_PORTS[spec.output]],
    ]));
    else if(spec?.output)nodeSection(host,'输出变量').append(terms([['数据类型',spec.output]]));
  }

  let inspectedGraph, inspectedCatalog, inspectedSurface, inspectedSettings, inspectedModel, inspectedRecord, runtimeStamp;
  function renderInspector() {
    const host=$('desktop-workflow-inspector');
    if (!host) return;
    const id=selected, node=nodeById(id), config=$('desktop-node-config');
    const spec=workflowCatalog?.nodes[node?.data.type];
    const description=$('desktop-node-description');
    const runId=showingRun()?shownTask()?.id:null;
    const model=AnalysisMode.read('model',professional);
    const changed=host.dataset.node!==id || inspectedGraph!==graph || inspectedCatalog!==workflowCatalog ||
      inspectedSurface!==workSurface || inspectedSettings!==settings || inspectedModel!==model || inspectedRecord!==runId;
    put('desktop-node-state',node?statusText(id):'');
    updateInspectorTabs();
    if(changed) {
      const switching=host.dataset.node!==id || inspectedSurface!==workSurface;
      const variables=NodeUI.isVariable(graph), agent=node?.data.type==='analysis';
      const typed=showingRun()?NodeUI.isVariable(shownGraph()):variables;
      const prediction=!typed && Object.hasOwn(PREDICTION_PANELS,node?.data.type);
      const classifier=typed && node?.data.type==='classifier', logic=typed && node?.data.type==='branch';
      const knowledge=typed && NodeUI.knowledgeKinds.includes(node?.data.type);
      const dataNode=typed && NodeUI.variableEditors.includes(node?.data.type);
      const repeat=typed && NodeUI.repeatKinds.includes(node?.data.type);
      const requestNode=typed && NodeUI.requestKinds.includes(node?.data.type);
      const review=typed && (dataNode || repeat || requestNode || ['human','output','template','code','list'].includes(node?.data.type));
      Object.assign(host.dataset,{node:id,kind:node?.data.type || '',variant:agent?'agent':classifier?'classifier':logic?'branch':knowledge?'knowledge':repeat?'repeat':dataNode?'data':requestNode?'request':review?node.data.type:prediction?'prediction':''});
      inspectedGraph=graph;inspectedCatalog=workflowCatalog;inspectedSurface=workSurface;inspectedSettings=settings;inspectedRecord=runId;
      inspectedModel=model;
      put('desktop-node-heading',(!showingRun() && nodeDrafts.get(id)?.label) || node?.data.label || '节点详情');
      $('desktop-node-heading').onclick=null;
      const entry=NodeUI.entryKind(node?.data.config);
      put('desktop-node-type',node?.data.type==='review' && showingRun()?WorkflowPrediction.roleName(node.data.actualKey):
        entry==='manual'?WorkflowLinks.toolType(node?.data)||nodeTypeLabel(node?.data.type):NodeUI.entryNames[entry]);
      $('desktop-node-type').title=spec?.detail || '';
      $('desktop-node-heading').title=node?.data.label || '';
      $('desktop-node-icon').replaceChildren(...(node?[NodeUI.icon(node.data.type,agent)]:[]));
      const compactModel=node?.data.type==='llm' || agent || classifier || logic || knowledge || review, extras=$('desktop-node-llm-actions'), actions=$('desktop-node-actions');
      actions.hidden=!node || showingRun() && !compactModel;
      const menu=extras.querySelector('details');
      menu.open=false;extras.hidden=!compactModel;
      const actionsHost=compactModel?menu.querySelector('div'):actions;
      const blocked=debugReason(node);
      host.querySelectorAll('[data-branch-action]').forEach(item=>item.remove());
      if((logic || knowledge || review || prediction && node.data.type!=='input') && !showingRun()){
        if(!prediction){
          const run=makeButton('运行此步骤',()=>{menu.open=false;$('desktop-node-test').click();});
          run.disabled=Boolean(blocked);run.title=blocked;
          run.dataset.branchAction='';actionsHost.append(run);
        }
        const replace=makeButton(prediction?'⇄':'更换节点',()=>{menu.open=false;openLibrary();replacement={id:node.id,graph};refreshLibrary();});
        if(prediction)replace.title=replace.ariaLabel='更换节点';
        replace.dataset.branchAction='';actionsHost.append(replace);
      }
      actionsHost.append($('desktop-node-copy'),$('desktop-node-delete'));
      $('desktop-node-copy').disabled=$('desktop-node-delete').disabled=Boolean(compactModel && showingRun());
      const needsVariables=!variables && NodeUI.variableTypes.includes(node?.data.type);
      $('desktop-node-test').disabled=$('desktop-node-test').hidden=Boolean(blocked);
      $('desktop-node-test').title=blocked || '单测所选节点';
      $('desktop-node-test').classList.toggle('workflow-output-test',review && node.data.type==='output');
      $('desktop-node-test').onclick=()=>{if(readyToSave())openDebug(node);};
      $('desktop-node-copy').onclick=()=>duplicateNode(node);
      description.readOnly=showingRun();description.hidden=!node;
      description.value=node?.data.detail || '';description.oninput=null;
      host.style.setProperty('--node-accent',NodeUI.appearance.get(node?.data.type)?.color || 'var(--accent)');
      config.replaceChildren();
      if(!node) text(config,'p','选择画布上的节点以配置。','hint');
      else if(!showingRun()) {
        const kind=node.data.type;
        const editableVariables=variables && (spec?.variables ??
          (NodeUI.variableTypes.includes(kind) || ['input','analysis','knowledge','tool'].includes(kind)));
        if(!classifier && !logic && !knowledge && !review)nodeSection(config,'').id='workflow-node-issues';
        if(needsVariables)text(config,'p','此类型保留在草稿中。请在通用变量流程中配置和运行，或替换为预测分析节点。','hint');
        if(blocked && spec && !needsVariables)text(config,'p',blocked,'hint').dataset.debugReason='';
        if(retiredType(kind))legacyEditor(config,node);
        else {
          if(editableVariables)variableEditor(config,node);
          else if(agent)forecastAgentEditor(config,node);
          else nodeEditor(config,node);
          if(node.data.legacy || node.data.modelVersion)legacyInfo(config,node);
        }
        if(node.data.type==='input' && (entry!=='manual' || definition?.mode==='custom' && !definition.builtin)) {
          const controls=nodeSection(config,'触发管理');
          for(const kind of ['schedule','webhook','integration'])if(entry===kind || definition?.mode==='custom') {
            controls.append(makeButton(NodeUI.entryNames[kind]+'设置',()=>openTrigger(kind)));
          }
        }
        connectionEditor(config,node);
        if(classifier || logic || knowledge || review)nodeSection(config,'').id='workflow-node-issues';
      }
      const help=$('desktop-node-help');
      help.hidden=!node;
      if(node) WorkflowNodeGuide.bind(help,node.data,typed,showingRun(),config.querySelector('[data-workflow-entry]'));
      if(switching)config.scrollTop=0;
    }
    if(showingRun() || inspectorTab==='runtime')renderNodeRuntime(node);
    else markIssues();
  }

  function nodeEvents(record,node) {
    if(!node)return [];
    const workflow=record.value?.metadata?.workflow;
    const step=workflow?.mode==='system'?(node.data.actualKey || Object.keys(STEP_TO_KEY).find(key=>STEP_TO_KEY[key]===node.id)):node.id;
    return record.events.filter(event=>event.step===step);
  }
  function toolAttempts(events,state) {
    const rows=[], pending=new Map();
    for(const event of events){
      if(event.kind!=='tool')continue;
      const id=JSON.stringify([event.step,event.transport,event.provider,event.tool || event.label,event.method,event.attempt]);
      const starts=pending.get(id) || [];
      if(event.status==='running'){
        starts.push(rows.length);
        pending.set(id,starts);
      }else if(starts.length){
        rows[starts.shift()]=event;
        continue;
      }
      rows.push(event);
    }
    if(!['submitted','working','running'].includes(state))for(const starts of pending.values()){
      for(const index of starts)rows[index]={...rows[index],status:state==='canceled'?'canceled':'未记录结束状态'};
    }
    return rows;
  }
  function showRouteChecks(host,node,evaluation,branch){
    const selected=evaluation?.selected ?? branch?.selected?.[0], cases=node.data.config?.cases || [];
    let checks=evaluation?.checks || [], skipped=evaluation?.skipped_cases || [];
    if(!evaluation && branch?.strategy==='keyword' && selected){
      const last=selected==='default'?cases.length:cases.findIndex(item=>item.id===selected);
      if(last<0)return;
      checks=cases.slice(0,last+1).map(item=>({case:item.id,label:item.label,matched:item.id===selected}));
      skipped=cases.slice(last+1).map(item=>item.id);
    }
    if(!checks.length && !selected)return;
    const panel=nodeSection(host,'出口判定');
    panel.classList.add('workflow-route-trace');
    const caption=id=>cases.find(item=>item.id===id)?.label || id;
    for(const entry of checks){
      const line=text(panel,'div',(entry.label || caption(entry.case))+' · '+(entry.matched?'命中':'未命中'));
      line.dataset.routeCheck=entry.case;line.dataset.matched=String(entry.matched);
      if(entry.conditions){
        const tests=entry.conditions.map(test=>'条件 '+test.condition+(test.matched?' 满足':' 不满足'));
        text(line,'small',[(entry.logic || 'and').toUpperCase(),...tests,
          ...(entry.skipped_conditions?['未检查 '+entry.skipped_conditions+' 项']:[])].join(' · '));
      }
    }
    for(const id of skipped){
      text(panel,'div',caption(id)+' · 前序出口已命中，未检查','hint').dataset.routeSkipped=id;
    }
    if(selected && !checks.some(entry=>entry.case===selected)){
      const line=text(panel,'div',selected==='default'?'默认出口 · 已采用':caption(selected)+' · 已选中');
      line.dataset.routeCheck=selected;line.dataset.matched='true';
    }
  }
  function agentRunData(host,title,value,highlight=false) {
    const section=text(host,'details','','workflow-agent-run-data');
    section.open=true;
    const header=text(section,'summary',title);
    let content=JSON.stringify(value,null,2);
    if(typeof value==='string') {
      try {content=JSON.stringify(JSON.parse(value),null,2);}
      catch (_) {content=value;}
    }
    const copy=makeButton('▢',event=>{
      event.preventDefault();navigator.clipboard.writeText(content).catch(()=>{});
    });
    copy.setAttribute('aria-label','复制'+title);
    const expand=makeButton('⤢',event=>{
      event.preventDefault();
      const dialog=text(document.body,'dialog','','plugin-dialog workflow-agent-run-dialog');
      const heading=text(dialog,'div','','workflow-llm-section-title');
      text(heading,'h3',title);
      heading.append(makeButton('关闭',()=>dialog.close()));
      text(dialog,'pre',content);
      dialog.onclose=()=>dialog.remove();
      dialog.showModal();
    });
    expand.setAttribute('aria-label','展开'+title);
    header.append(expand,copy);
    const pre=text(section,'pre',highlight?'':content,highlight?'workflow-classifier-json':'');
    if(highlight)for(const line of content.split('\n')) {
      const row=text(pre,'span','','workflow-classifier-json-line');
      let start=0;
      for(const token of line.matchAll(/"(?:\\.|[^"\\])*"|\b(?:true|false|null)\b|-?\b\d+(?:\.\d+)?\b/g)) {
        row.append(line.slice(start,token.index));
        const after=token.index+token[0].length;
        const kind=token[0].startsWith('"')?(line.slice(after).trimStart().startsWith(':')?'key':'string'):'literal';
        text(row,'span',token[0],'json-'+kind);
        start=after;
      }
      row.append(line.slice(start));
    }
  }
  function aggregateDetails(host,event) {
    if(event?.selected)return agentRunData(host,'各组命中来源',event.selected,true);
    if(!Array.isArray(event?.sources))return;
    const section=nodeSection(host,'本轮聚合来源');
    section.classList.add('workflow-aggregate-receipt');
    const mode={exclusive:'互斥汇合',list:'列表收集',object:'命名对象'}[event.mode];
    const status={hit:'已命中',inactive:'连线未激活',omitted:'未命中，已省略',null:'未命中，保留 null'};
    text(section,'p',mode+' · '+(event.binding==='port'?'按端口连线':'按配置来源'),'hint');
    section.append(terms(event.sources.map(({name,source,status:state},index)=>[name || '来源 '+(index+1),source+' · '+status[state]])));
  }

  function assignmentDetails(host,events,record) {
    const operations={overwrite:'覆盖',reset:'恢复默认值',set:'设置固定值',append:'追加列表'};
    const rules=events.findLast(event=>event.kind==='workflow_assign')?.rules;
    if(rules?.length){
      const section=nodeSection(host,'本轮赋值顺序');
      section.classList.add('workflow-assignment-receipt');
      section.append(terms(rules.map(({name,scope,type,operation,source},index)=>[
        (index+1)+' · '+name,[scope==='run'?'本轮新变量':'流程对话',NodeUI.types[type] || type,
          operations[operation],source].filter(Boolean).join(' · ')])));
    }
    const sessionEvents=events.filter(event=>event.kind==='workflow_session');
    for(const event of new Map(sessionEvents.map(event=>[event.name || '',event])).values()){
      const initial=sessionEvents.find(row=>row.name===event.name && ['staged','temporary'].includes(row.status));
      const replacement=event.status==='staged' && record.events.find(row=>row.kind==='workflow_session' &&
        row.name===event.name && row.previous_step===event.step);
      const pending=['submitted','working','input-required'].includes(record.value.status.state);
      const status={read:'已读取会话快照',temporary:'临时运行',committed:'已提交',rejected:'提交失败',
        staged:replacement?'后续节点已更新 · '+replacement.step:pending?'等待提交':'本轮未提交此值'}[event.status];
      const prior=initial?.previous_step?'暂存自 '+initial.previous_step:
        initial?.revision!=null?'入口快照 v'+initial.revision:initial?.status==='temporary'?'临时快照':null;
      const version=event.status==='committed'?'v'+event.revision:event.revision;
      nodeSection(host,'会话变量').append(terms([['变量',event.name || event.names],['赋值前',prior],
        ['操作',operations[event.operation]],['状态',status],['会话版本',version],['错误',event.code]]));
    }
  }

  function renderNodeRuntime(node) {
    const host=$('desktop-node-runtime');
    const archive=showingRun(), value=shownTask();
    const latest=lastRun?.node===node?.id && lastRun?.kind===node?.data.type?lastRun:null;
    const record=archive && value?{value,events:archived?archivedEvents:runtime.events}:latest?.record;
    const stamp=[archive,canvasVisible(),definition?.revision,node?.id,record?.value?.id,record?.value?.status?.state,record?.events.at(-1)?.seq,!record&&latest?.pending,latest?.error].join('|');
    const variant=$('desktop-workflow-inspector').dataset.variant;
    const modelRun=['agent','classifier'].includes(variant);
    const logicRun=variant==='branch', knowledgeRun=variant==='knowledge', reviewRun=['human','output','template','code','data','repeat','request','list'].includes(variant);
    const compactRun=modelRun || logicRun || knowledgeRun || reviewRun;
    const taskStatus=record?.value.status.state;
    const events=record?nodeEvents(record,node):[];
    const step=events.findLast(event=>event.kind==='step');
    const output=events.findLast(event=>event.kind==='node_result');
    const handled=events.findLast(event=>['agent_failure','workflow_http_failure'].includes(event.kind));
    // A failure policy can arrive before its exit and result in separate polls.
    const resolvingFailure=handled && !output && isActiveRun(record.value) && NodeUI.isVariable(record.value.metadata?.workflow?.graph || shownGraph());
    const reported=archive && node?statusFor(node.id):output?.status || step?.status;
    const state=resolvingFailure?'running':
      ['running','needs_input'].includes(reported) && ['failed','canceled'].includes(taskStatus)?taskStatus:reported;
    put('desktop-node-state',node?STATUS_LABEL[state] || statusText(node.id):'');
    if(stamp===runtimeStamp)return;
    if(host.dataset.node!==node?.id)host.scrollTop=0;
    host.dataset.node=node?.id || '';
    runtimeStamp=stamp;
    host.replaceChildren();
    if(!record) {
      if((compactRun || node?.data.type==='llm') && !latest?.pending && !latest?.error && !archive) {
        const placeholder=text(host,'div','','workflow-llm-run-empty');
        text(placeholder,'span','◷');
        text(placeholder,'p','上次运行的结果将显示在这里');
        if(!$('desktop-node-test').hidden)placeholder.append(makeButton('▷ 运行此节点',()=>$('desktop-node-test').click()));
        return;
      }
      text(host,'p',latest?.error || (latest?.pending?'正在读取节点运行记录…':node?'此节点尚无运行记录。':'选择节点查看运行详情。'),'hint');
      if(latest?.error)host.append(makeButton('重新读取',()=>loadLastRun({refresh:true})));
      return;
    }
    const workflow=record.value.metadata?.workflow;
    const info=archive && node ? runtimeFor(node.id):{};
    const version=workflow?.flow?.revision || workflow?.version;
    const previous=!archive && definition?.revision && workflow?.flow?.id===definition.id &&
      workflow.flow.revision && workflow.flow.revision!==definition.revision;
    if(previous){
      const notice=text(host,'p','上次运行来自版本 '+version.slice(0,8)+'，当前编辑版本 '+definition.revision.slice(0,8)+'。以下为历史结果。','hint');
      notice.dataset.previousRevision=version;
      notice.setAttribute('role','status');
    }
    const problem=state==='failed' && taskStatus==='failed'?record.value.metadata?.error:null;
    const failure=problem?[problem.message,problem.code].filter(Boolean).join(' · '):null;
    const input=events.find(event=>event.input_summary!=null)?.input_summary ?? info.input;
    const result=output?.summary ?? info.output;
    const usedModel=events.findLast(event=>event.kind==='model' && event.model_id);
    const search=events.findLast(event=>event.kind==='knowledge_search');
    const showSources=(citations,status)=>{
      const sources=nodeSection(host,'知识库来源');
      if(status)text(sources,'p',status,'hint');
      const reference=window.KnowledgeUI.taskReference(record.value);
      for(const hit of citations) {
        const entry=text(sources,'div','','source-excerpt');
        text(entry,'p',hit.filename,'hint');
        window.KnowledgeUI.renderCitation(entry,hit,reference);
      }
    };
    if (canvasVisible()) {
      const scope=AnalysisMode.capture(), runId=record.value.id;
      const current=()=>AnalysisMode.current(scope) && canvasVisible() && selected===node?.id && showingRun()===archive &&
        (showingRun()?shownTask()?.id:lastRun?.record?.value?.id)===runId;
      if (archive) {
        const actions=document.createElement('div');
        actions.className='actions';
        const failed=WorkflowDiagnostics.failure(record.value,record.events,shownGraph().nodes);
        if(failed && failed.id===node?.id) {
          text(host,'strong',failed.title);
          text(host,'p',failed.hint,'hint');
          if(definition?.id && definition.id===workflow?.flow?.id &&
              graph.nodes.some(item=>item.id===node.id && item.data.type===node.data.type)) {
            actions.append(makeButton('在编辑画布检查',()=>{
              if(!current() || !host.isConnected || !showingRun())return;
              clearArchive();workSurface='edit';restoreEditorView();
              selectedEdge=null;inspectorTab='config';deriveRuntime(task);updateWorkspaceTabs();
              focusDownstream(node.id);setMessage('正在编辑 · '+nodeById(node.id).data.label);
            }));
          }
        }
        actions.append(makeButton('查看任务详情',()=>{if(current())window.DesktopRecords.inspectRun(record.value);}));
        const data=record.value.artifacts?.[0]?.parts?.[0]?.data;
        if(data?.workflow_replies?.length || data?.workflow_outputs?.length)
          actions.append(makeButton('查看流程输出',()=>{if(current())window.WorkflowChat.showOutputs(data);}));
        if (data?.analysis)
          actions.append(makeButton('查看分析报告',()=>window.WorkflowChat.showTaskReport(runId,scope,current)));
        else if(isActiveRun(record.value) && shownGraph().nodes.some(item=>
          item.data.type==='report' && statusFor(item.id)==='completed')){
          const pending=text(actions,'span','报告步骤已完成，正在等待任务回执。','hint');
          pending.setAttribute('role','status');pending.dataset.waitingForReport='';
        }
        for (const button of actions.querySelectorAll('button')) button.className='btn tiny';
        host.append(actions);
      }
      if(node?.data.type==='tool' && node.data.config?.binding) ToolTrace.render(host,{
        node,record,events,scope,current,loadRun,flow:definition?.id,ids:read(nodeRunKey()),graph,
        locate:archive?id=>{selectNode(id,true);fitCanvas(id);}:id=>showRun(record.value,record.events,{nodeId:id}),
        edit:debug=>{
          if(archive){clearArchive();workSurface='edit';restoreEditorView();deriveRuntime(task);updateWorkspaceTabs();}
          focusReference(node.id);
          if(debug && readyToSave() && !$('desktop-node-test').hidden)$('desktop-node-test').click();
        }
      });
      if(!previous)NodeUI.humanAction(host,record.value,events,values=>{
        if(!current() || !host.isConnected) throw Error('请重新打开本次运行后确认。');
        return api('tasks/'+encodeURIComponent(runId)+'/continue','POST',values,undefined,scope);
      },scope);
    }
    if(compactRun) {
      const final=events.findLast(event=>event.kind==='agent_iteration' && event.action==='final');
      const attempt=events.findLast(event=>event.kind==='model_attempt' && event.usage);
      const usage=(final?.usage || attempt?.usage)?.total_tokens;
      const duration=step?.duration_ms ?? info.duration;
      const resolved=handled && ['completed','degraded'].includes(state);
      const banner=text(host,'div','','workflow-agent-run-banner');
      banner.dataset.state=resolved?'handled':state || '';
      banner.classList.toggle('workflow-branch-run-banner',!modelRun);
      for(const [title,value] of [['状态',resolved?{branch:'异常出口',default:'默认值',degrade:'降级继续'}[handled.policy]:
        ({completed:'SUCCESS',failed:'FAIL',canceled:'CANCELED',running:'RUNNING',skipped:'SKIPPED'})[state] || (STATUS_LABEL[state] || '未执行')],
        [variant==='human'?'处理用时（不含等待）':'运行时间',duration==null?'—':(duration/1000).toFixed(3)+'s'],
        ...(modelRun && (variant!=='classifier' || usedModel || events.some(event=>event.kind==='classifier_request'))?
          [['总 TOKEN 数',usage==null?'未返回':usage+' Tokens']]:[])]) {
        const item=text(banner,'div','');
        text(item,'small',title);text(item,'strong',String(value));
      }
      if(reviewRun) {
        agentRunData(host,'输入',input ?? {},true);
        const document=events.findLast(event=>event.kind==='workflow_document');
        if(document){
          if(document.extracted_bytes){
            const section=nodeSection(host,'提取记录');
            section.classList.add('workflow-document-receipt');
            text(section,'p',document.files.length?
              `${document.encoding} · 每份上限 ${document.per_file_limit} 字节 · 以下为读取量 / 解析后总量`:'本次文件列表为空。','hint');
            section.append(terms(document.files.map((file,index)=>{
              const total=document.extracted_bytes[index];
              const status=file.bytes===0?'未提取到正文':total>file.bytes?'已截断':'完整读取';
              return [file.name,`${file.bytes} / ${total} 字节 · ${status}`];
            })));
          }else agentRunData(host,'提取记录',{files:document.files},true);
        }
        aggregateDetails(host,events.findLast(event=>event.kind==='workflow_aggregate'));
        const list=events.findLast(event=>event.kind==='workflow_list');
        if(list){
          const {kind,seq,timestamp,step,...details}=list;
          agentRunData(host,'列表处理',details,true);
        }
        if(variant==='code'){
          const attempts=events.filter(event=>event.kind==='workflow_code_attempt').map(({attempt,status,code})=>({attempt,status,code}));
          agentRunData(host,'数据处理',{attempts,selected:events.findLast(event=>event.kind==='workflow_code_exit')?.selected},true);
        }
        if(variant==='request' && node.data.type==='extract'){
          const extraction=events.findLast(event=>event.kind==='extraction');
          const invalid=events.findLast(event=>event.kind==='extraction_invalid');
          const attachments=events.findLast(event=>event.kind==='model_attachments');
          const memory=events.findLast(event=>event.kind==='model_memory');
          agentRunData(host,'提取记录',{model:usedModel?.model_name,source:usedModel?.model_source,
            parameters:usedModel?.parameters,response_mode:usedModel?.response_mode,usage:attempt?.usage,files:attachments?.files,turns:memory?.turns,
            extracted:extraction?.extracted,defaulted:extraction?.defaulted,missing:extraction?.missing,invalid:extraction?.invalid,
            reason:invalid?.reason},true);
        }
        if(variant==='request' && node.data.type==='http'){
          const attempts=events.filter(event=>event.kind==='tool' && event.transport==='http' && event.status!=='running')
            .map(({label,method,attempt,status,code,duration_ms})=>({label,method,attempt,status,code,duration_ms}));
          agentRunData(host,'请求记录',{attempts,selected:events.findLast(event=>event.kind==='workflow_http_exit')?.selected,code:handled?.code},true);
        }
        if(variant==='human'){
          const pending=events.findLast(event=>event.status==='needs_input');
          const decision=events.findLast(event=>event.kind==='branch' && event.strategy==='human');
          agentRunData(host,'数据处理',{actions:pending?.actions?.map(item=>item.id),wait_seconds:pending?.wait_seconds,
            selected:decision?.selected?.[0]},true);
        }
      } else if(knowledgeRun) {
        if(search) {
          const citations=search.citations || [];
          showSources(citations,window.WorkflowKnowledge.status(search));
          window.WorkflowKnowledge.trace(host,search);
        }
        agentRunData(host,'输入',input ?? {},true);
        agentRunData(host,'数据处理',search?{libraries:search.libraries,preset:search.preset,filters:search.filters,as_of:search.as_of,
          cutoff_at:search.cutoff_at,elapsed_ms:search.elapsed_ms,status:search.status,top_k:search.limit,
          score_threshold:search.score_threshold,min_similarity:search.min_similarity,candidate_limit:search.candidate_limit,
          rerank:search.rerank,citations:search.citations,failure:search.failure}:{},true);
      } else if(logicRun) {
        const evaluation=events.findLast(event=>event.kind==='branch_evaluation');
        const previous=events.findLast(event=>event.kind==='branch');
        agentRunData(host,'输入',input ?? {},true);
        showRouteChecks(host,node,evaluation,previous);
        agentRunData(host,'数据处理',{checks:evaluation?.checks,skipped_cases:evaluation?.skipped_cases,
          selected:evaluation?.selected ?? previous?.selected},true);
      } else if(variant==='classifier') {
        const receipt=events.findLast(event=>event.kind==='classifier_request');
        const branch=events.findLast(event=>event.kind==='branch');
        const attachments=events.findLast(event=>event.kind==='model_attachments');
        agentRunData(host,'输入',{input,source:receipt?.source,input_length:receipt?.input_length,model_name:usedModel?.model_name},true);
        showRouteChecks(host,node,null,branch);
        agentRunData(host,'数据处理',{strategy:branch?.strategy || node.data.config?.strategy || 'keyword',
          response_mode:usedModel?.response_mode,cases:receipt?.cases,selected:branch?.selected,files:attachments?.files},true);
      } else {
        const setup=events.findLast(event=>event.kind==='agent_strategy');
        if(setup)host.append(terms([
          ['实际策略',NodeUI.agentStrategies[setup.strategy] || setup.strategy],
          ['轮数上限',setup.strategy==='fixed'?1:setup.max_iterations ?? '未知'],
          ['开始时剩余工具次数',setup.remaining_tool_calls ?? '未知'],
        ]));
        const processing=events.filter(event=>['agent_iteration','agent_failure','model_exit'].includes(event.kind))
          .map(({iteration,action,tool,policy,code,reason,selected,tools_used,usage})=>
            ({iteration,action,tool,policy,code,reason,selected,tools_used,usage}));
        agentRunData(host,'输入',input ?? (setup?{strategy:setup.strategy,query_size:setup.query_size,tools:setup.tools}:{}));
        agentRunData(host,'数据处理',processing);
      }
      if(result==null && !failure && ['running','waiting','needs_input','skipped','canceled'].includes(state)) {
        const hint={skipped:'本次未执行',canceled:'已取消，未产生输出',needs_input:'等待人工处理'};
        text(nodeSection(host,'输出'),'p',hint[state] || '等待节点输出','hint');
      } else agentRunData(host,'输出',result ?? (failure?{error:failure}:{}),variant!=='agent');
    }
    const tools=toolAttempts(events,taskStatus);
    const specialized=WorkflowPrediction.receipt(host,{
      node,workflow,events,tools,input,result,data:record.value.artifacts?.[0]?.parts?.[0]?.data,state,
      typed:NodeUI.isVariable(workflow?.graph || shownGraph()),
    },{text,terms,nodeSection});
    const summary=nodeSection(host,'执行摘要');
    if(node?.data.type==='answer'){
      const replies=record.events.filter(event=>event.kind==='workflow_reply');
      const order=replies.findIndex(event=>event.step===node.id);
      const status=workflow?.debug?'调试预览 · 未发送正式回复':order>=0?'第 '+(order+1)+' 条回复 · 已生成回复事件':
        state==='skipped'?'此路径未执行':state==='failed'?'本步失败 · 未发送':'未记录回复事件';
      text(summary,'p',status,'hint').dataset.replyStatus='';
    }
    const trigger=workflow?.flow?.trigger;
    summary.append(terms([['流程版本',version || '旧任务 · 无快照版本'],['节点状态',STATUS_LABEL[state] || '未执行'],
      ['运行入口',NodeUI.triggerLabel(trigger) || (workflow?.debug?'单节点调试':
        workflow?.flow && workflow.flow.entry!=='canvas'?'流程对话':'画布整图运行')],
      ['计划时刻',trigger?.scheduled_at? scheduleTimestamp.format(new Date(trigger.scheduled_at)):null],
      ['事件 ID',trigger?.event_id],
      ['来源仓库',trigger?.event?.repository],['GitHub 事件',NodeUI.githubEvents[trigger?.event?.type]],
      ['分支',trigger?.event?.branch],['标签',trigger?.event?.tag],
      ['耗时',(step?.duration_ms ?? info.duration)==null?null:(step?.duration_ms ?? info.duration)+' ms'],
      ['来源',node?.data.type==='review'?WorkflowPrediction.roleName(node.data.actualKey):info.source || step?.source],
      ['错误码',state==='canceled'?null:problem?.code || step?.code],
      state==='canceled'?['中止原因','任务已取消']:['错误或跳过原因',output?.reason || step?.reason || problem?.message || info.failure],
      ['运行时间',workflow?.started_at || record.value.status.timestamp]]));
    if(node?.data.type==='database' && Number.isInteger(result?.row_count)){
      const section=nodeSection(host,'只读查询结果'), n=result.row_count;
      section.classList.add('workflow-database-receipt');
      const options=workflowCatalog?.nodes.database?.options;
      section.append(terms([['来源',result.table?'本机 SQLite 文件':'项目任务库'],
        ['范围',result.table || options?.queries?.[result.query]],['标的',result.subject || (result.table?'全表':'全部可访问标的')],
        ['返回条数',n===0?'0 条 · 无匹配记录':n+' 条'+(result.has_more?' · 已达上限，另有更多匹配记录':'')],
        ['查询时刻',result.queried_at]]));
    }
    if(input!=null && !compactRun && !specialized)nodeSection(host,output?.tool_trace?'可用变量':'输入摘要').append(terms([['输入',input]]));
    if(usedModel)nodeSection(host,'实际模型').append(terms([
      ['模型',usedModel.model_name],['供应商 / 模型',usedModel.provider+' / '+usedModel.model],
      ['模型来源',{node:'节点指定',shared:'共享模型配置',fallback:'备用模型',entry:'运行入口选择',main:'主角色模型',workspace:'工作区默认模型'}[usedModel.model_source]],
      ['配置 ID',usedModel.model_id],['生效参数',usedModel.parameters],['流式',usedModel.stream?'启用':null],['响应模式',
        {text:'文本',native_schema:'供应商原生 Schema',native_json:'供应商原生 JSON 对象',prompt_json:'提示词约束 JSON 和本地解析',tool_calling:'原生工具调用'}[usedModel.response_mode]]]));
    const modelFailure=events.findLast(event=>['model_failure','agent_failure'].includes(event.kind));
    const exit=events.findLast(event=>event.kind==='model_exit');
    if(usedModel || modelFailure || exit) {
      const attempts=events.filter(event=>event.kind==='model_attempt');
      const files=events.findLast(event=>event.kind==='model_attachments');
      const memory=events.findLast(event=>event.kind==='model_memory');
      const usage=events.findLast(event=>event.kind==='agent_iteration' && event.action==='final')?.usage ||
        attempts.findLast(event=>event.usage)?.usage;
      nodeSection(host,'模型调用记录').append(terms([
        ['生成的会话标题',attempts.find(event=>event.generated_title)?.generated_title],
        ['服务端联网用量',attempts.some(event=>event.server_tool_use)?attempts.filter(event=>event.server_tool_use)
          .map(({server_tool_use:counts})=>'搜索 '+(counts.tool_search||0)+' 次 · 读页 '+(counts.tool_fetch||0)+' 次 · 图片搜索 '+(counts.tool_image_search||0)+' 次'):null],
        ['实际用量',usage || (usedModel?'供应商未返回':'未调用供应商')],['预算预留（USD）',events.filter(event=>event.kind==='model').reduce((sum,event)=>sum+(event.reserved_usd || 0),0)],
        ['尝试',attempts.map(event=>[event.attempt, event.status, event.code, event.duration_ms==null?'':event.duration_ms+' ms'].filter(Boolean).join(' · '))],
        ['错误处理',modelFailure?[modelFailure.policy,modelFailure.code,modelFailure.reason].join(' · '):null],
        ['实际出口',exit?.selected],['发送附件',files?.files],['读取记忆轮数',memory?.turns]]));
      const current=usedModel?events.slice(events.lastIndexOf(usedModel)+1).filter(event=>event.kind==='model_delta'):[];
      if(current.length)nodeSection(host,'流式响应').append(terms(['text','reasoning_content'].map(channel=>
        [channel,current.filter(event=>event.channel===channel).map(event=>event.delta).join('')])));
    }
    const usedAgent=events.findLast(event=>event.kind==='agent_endpoint');
    if(usedAgent)nodeSection(host,'实际 Agent 服务').append(terms([['服务',usedAgent.agent_name],['配置 ID',usedAgent.agent_id]]));
    const context=events.findLast(event=>event.kind==='model_context');
    if(context)nodeSection(host,'知识上下文').append(terms([['来源变量',context.source],['引用',context.citations],
      ['已排除',context.discarded ? `${context.discarded} 段来源已停用或不可访问` : null]]));
    if(context?.citations?.length)showSources(context.citations);
    if(search && !knowledgeRun)nodeSection(host,'多库检索记录').append(terms([
      ['截止日期',search.as_of],['检索库',search.libraries.map(item=>
        `${item.name} · ${({auto:'自动',lexical:'词法'})[item.retrieval] || item.retrieval} · ${item.candidates} 段`)],
      ['引用',search.citations]]));
    if(result!=null && !compactRun && !specialized) {
      const section=nodeSection(host,'输出摘要');
      if(node?.data.type==='tool' && node.data.config?.binding) {
        ToolMapping.output(section,result);
        host.querySelector('.tt-panel')?.after(section);
      }
      else section.append(terms([['输出',result]]));
    }
    const branch=events.findLast(event=>event.kind==='branch');
    if(branch?.selected?.length)nodeSection(host,'实际出口').append(terms([
      ['分类方式',{model:'模型分类',keyword:'关键词匹配'}[branch.strategy]],['命中',branch.selected]]));
    const extraction=events.findLast(event=>event.kind==='extraction');
    if(extraction)nodeSection(host,'字段提取').append(terms([
      ['提取方式',{json:'JSON 解析',model:'模型提取'}[extraction.strategy]],['已提取',extraction.extracted],
      ['使用默认值',extraction.defaulted],['待补齐',extraction.missing],['校验失败',extraction.invalid],
      ['未声明字段',extraction.unexpected || null]]));
    assignmentDetails(host,events,record);
    const rounds=events.filter(event=>event.kind==='workflow_subgraph_round').sort((a,b)=>a.index-b.index);
    const stopped=events.findLast(event=>event.kind==='workflow_subgraph_stop');
    if(rounds.length || stopped){
      const section=nodeSection(host,'子流程执行');
      if(stopped)section.append(terms([['终止原因',{condition:'已满足停止条件',limit:'已达最大轮数',break:'子流程请求退出'}[stopped.reason]],['实际轮数',stopped.rounds]]));
      for(const round of rounds){
        const details=text(section,'details','');
        details.dataset.roundIndex=String(round.index);
        details.open=round.status==='failed';
        text(details,'summary',`${round.mode==='iteration'?'第 '+(round.index+1)+' 项':'第 '+(round.index+1)+' 轮'} · ${STATUS_LABEL[round.status] || round.status} · ${round.duration_ms==null?'用时未知':round.duration_ms+' ms'}`);
        const steps=(round.nodes || []).map(node=>{
          const exit={value:'正常出口',default:'使用默认值',error:'异常出口'}[node.exit];
          const attempts=node.attempts?.map(({attempt,status,code})=>
            [`第 ${attempt} 次`,STATUS_LABEL[status] || status,code].filter(Boolean).join(' ')) || [];
          return [node.label,STATUS_LABEL[node.status],node.duration_ms!=null?node.duration_ms+' ms':'',node.selected?.join('、'),exit,...attempts].filter(Boolean).join(' · ');
        });
        const local=round.mode==='iteration'?'item':'state', counter=local==='item'?'index':'round';
        const summary=round.input_summary?.[local], describe=summary?.protected?'已保护':summary?
          [NodeUI.types[summary.type] || summary.type,summary.size==null?'':'长度 '+summary.size].filter(Boolean).join(' · '):'旧记录未采集';
        const result=round.output?.protected?'已保护':round.output===null?'null':round.output;
        details.append(terms([['输入 · '+local,describe],[counter,round.input_summary?.[counter] ?? round.index],
          ['结果',result],[round.status==='canceled'?'中止节点':'错误节点',round.child_node],['错误字段',round.child_field],
          round.status==='canceled'?['中止原因','任务已取消']:['错误',round.reason || round.code],
          ['节点',steps]]));
      }
    }
    const receipts=events.map(WorkflowToolFields.receipt).filter(Boolean);
    if(receipts.length)agentRunData(host,node?.data.type==='analysis'?'Agent 回执':'工具回执',receipts,true);
    if(tools.length && !(specialized && node.data.type==='retrieval')){
      const section=nodeSection(host,'工具调用');
      section.classList.add('workflow-tool-attempts');
      section.append(terms(tools.map(event=>[
        ({http:'HTTP 请求',mcp:'MCP 工具'}[event.transport] || '工具')+(event.attempt?' · 第 '+event.attempt+' 次':''),
        NodeUI.toolEvent(event)])));
    }
    if(archive) {
      const resultData=record.value.artifacts?.[0]?.parts?.[0]?.data;
      const outputs=[...(resultData?.workflow_replies || []),...(resultData?.workflow_outputs || [])];
      if(outputs.length) {
        const details=document.createElement('details');
        details.open=['output','answer'].includes(node?.data.type);
        text(details,'summary','流程输出');
        details.append(terms(outputs.map(item=>[item.label,item.value])));host.append(details);
      }
      if(archived)host.append(runRecordAction(record.value.id, ['submitted','working'].includes(taskStatus)));
    } else host.append(makeButton('查看此运行',()=>showRun(record.value,record.events,{nodeId:node.id})));
  }

  function runRecordAction(id,running) {
    return makeButton(running?'取消此运行':'删除此运行记录',async()=>{
      const scope=AnalysisMode.capture();
      if(!running && !confirm('删除此运行的记录与结果？'))return;
      try {
        if(running) {
          await api('tasks/'+id+'/cancel','POST',{},undefined,scope);
          if(AnalysisMode.current(scope) && archivedId===id)scheduleArchive(0);
        } else {
          await api('tasks/'+id,'DELETE',undefined,undefined,scope);
          if(AnalysisMode.current(scope) && archivedId===id) {
            clearArchive();persistUI();update();
          }
          await window.Workbench?.removedTask(id,scope);
        }
      } catch(error){if(AnalysisMode.current(scope))explainError(error);}
    });
  }

  function inputState(request) {
    const {input, prediction, issues, deadline} = AnalysisInput.inspect(request);
    const issue = issues[0];
    const result = {prediction, deadline, facts:input?.context?.facts?.length || 0};
    if (!issue) return {...result, state:'ready', label:prediction.subject, detail:'主要资料已填写，发送时会再次校验资料、归档和授权。'};
    const field = issue.field.id;
    if (field==='p-subject') return {state:'empty', label:'填写分析资料', detail:''};
    const labels = {'p-model-version':'补充模型版本', 'p-direction-up':'补充预测方向',
      'p-horizon-value':'核对预测周期', 'p-valid-until':'更新过期预测', 'p-confidence':'核对置信度',
      'task-data':'核对原始资料', 'task-recipient':'核对收件地址'};
    return {...result, state:field==='p-valid-until'?'expired':'invalid', target:issue.field,
      label:labels[field] || '核对客观事实', detail:issue.message};
  }
  function openData() {
    if (AnalysisMode.active() !== 'standard') return;
    origin = document.activeElement?.getClientRects?.().length ? document.activeElement : $('analysis-data-open');
    $('prediction-editor').open = true;
    AnalysisInput.locate(inputState().target || $('p-subject'));
  }
  function openResult(event) {
    const task = window.Workbench?.result();
    if (!task) return;
    window.AnalysisInput.open(['submitted', 'working'].includes(task.status.state) ? 'progress' : 'report');
    origin = event.currentTarget;
    $('analysis-tab-' + pane).focus();
  }
  function chooseModel() { origin = document.activeElement; if (ordinaryModelIssue() || safeProfiles().some(item => item.enabled && item.id === AnalysisMode.model())) window.ComposerControls.openModels(); else { window.ConsoleNavigation.navigate('settings',{panel:'models'}); $('model-name').focus(); } }
  async function sample() {
    if (sampling) return;
    sampling = true; update();
    try { await $('try-sample').onclick(); } finally { sampling = false; update(); }
  }

  function runtimeSet(id,status,patch={}) {
    if(status && STATUS_LABEL[status]) runtime.states.set(id,status);
    const values=Object.fromEntries(Object.entries(patch).filter(([,value])=>value!==undefined && value!==null));
    runtime.details.set(id,{...runtimeFor(id),...values});
  }
  function applyEvent(event) {
    if (!event || AnalysisMode.active() !== professional) return;
    if (!runtime.events.some(item=>item.seq && item.seq===event.seq)) runtime.events.push(event);

  }
  function deriveRuntime(nextTask) {
    const id=nextTask?.id||null;
    if (id!==runtime.taskId) {runtime.taskId=id;runtime.events=[];}
    runtime.states.clear();runtime.details.clear();
    if (!showingRun()) {
      const state=inputState(currentTestInput());
      runtimeSet('prediction',state.state==='ready'?'completed':'needs_input',{source:state.prediction?.model_version,
        output:state.prediction?.confidence==null?'上游未提供置信度':`上游置信度 ${state.prediction.confidence}`,failure:state.state==='ready'?'':state.detail});
      return;
    }
    const current=shownTask(), events=archived?archivedEvents:runtime.events;
    const custom=current?.metadata?.workflow?.mode==='custom';
    const plan=events.filter(event=>event.kind==='plan').at(-1)?.steps || [];
    const planned=new Set(plan.map(step=>step.id));
    const status=current?.status?.state;
    for(const node of shownGraph().nodes) runtimeSet(node.id, !custom && plan.length && !planned.has(node.data.actualKey) && node.id!=='prediction'
      ?'skipped':status==='working'||status==='submitted'?'waiting':'idle');
    for(const event of events) {
      const id=custom?event.step:CHILDREN[event.step]?'child-'+event.step:STEP_TO_KEY[event.step];
      if(!id) continue;
      if(event.kind==='step' || event.kind==='node_result') runtimeSet(id,event.status,{source:event.source||event.label,input:event.input_summary,
        output:event.summary,parents:event.active_parents,failure:event.code||event.reason,duration:event.duration_ms,attempts:event.attempts,retries:event.retries});
      if(event.kind==='branch') runtimeSet(id,null,{branch:event.selected});
      if(event.kind==='model_exit' && typeof event.selected==='string')runtimeSet(id,null,{branch:[event.selected]});
      if(event.kind==='tool') runtimeSet(id,null,{attempts:event.attempt||1,failure:event.code});
      if(event.kind==='adjustment' && (event.code||event.step==='main')) runtimeSet(id,'degraded',{failure:event.label});
    }
    if(status==='canceled'||status==='failed') for(const node of shownGraph().nodes) {
      if(['running','needs_input'].includes(statusFor(node.id))) runtimeSet(node.id,status,{failure:current.metadata?.error?.code||'任务已取消'});
    }
    const result=current?.artifacts?.[0]?.parts?.[0]?.data;
    if(result?.analysis && !custom && !events.length) runtimeSet('report','completed',{source:'历史报告产物'});
    if(result?.mail && !custom)runtimeSet('delivery',WorkflowPrediction.deliveryState(result.mail.status),
      {output:runtimeFor('delivery').output ?? {mail_status:result.mail.status}});
    if(result?.analysis?.charts && !custom) runtimeSet('charts',null,{output:`${result.analysis.charts.length} 个报告图表`});
  }

  function graphSubmission(key,debug=null) {
    const draft=debug?customCopy():graph;
    const blocked=blockedLiteral(draft,[]);
    if(blocked)throw Error(blocked);
    return {mode:draft.mode,key,...(draft.mode==='custom'?{graph:safeGraph({version:draft.version,nodes:draft.nodes,edges:draft.edges})}:{}),...(debug?{debug}:{})};
  }
  function runVariableCanvas() {
    if (document.querySelector('[data-workflow-run-form][open]')) return;
    const snapshot=canvasSnapshot(), scope=AnalysisMode.capture(), runKey=nodeRunKey(), receiptKey=canvasKey('submitted-run');
    const start=snapshot.graph.nodes.find(node=>node.data.type==='input');
    const saved=definition?.fields && !dirty ? definition : null;
    const draftKey=canvasKey('run-input'), draft=read(draftKey) || {};
    const dialog=document.createElement('dialog');
    dialog.className='plugin-dialog workflow-run-dialog';dialog.dataset.workflowRunForm='';
    dialog.innerHTML='<form><h3>运行流程</h3><label>需求<textarea name="message" rows="3" maxlength="4000"></textarea></label>'+
      '<div data-workflow-run-fields></div><label data-workflow-run-knowledge>资料范围<select name="knowledge"><option value="local">本机资料</option><option value="private">私有资料</option></select></label>'+
      '<div class="actions"><button type="submit" class="btn primary">开始运行</button><button type="button" class="btn" data-close>关闭</button></div><p role="status"></p></form>';
    const form=dialog.querySelector('form'), fields=form.querySelector('[data-workflow-run-fields]'), status=form.querySelector('[role=status]');
    form.elements.message.value=draft.message || '';
    const knowledge=form.elements.knowledge;
    knowledge.value=knowledgeScope();
    knowledge.closest('label').hidden=!NodeUI.needsLibrary(snapshot.graph);
    const values={...draft.values};
    const inputs=NodeUI.runFields(fields,start.data.config.fields,values,{
      showPrefill:true, context:()=>({...scope,knowledgeScope:knowledge.value,knowledgeLibrary:'default'}),
      changed:(name,value)=>{values[name]=value;persist();}
    });
    knowledge.onchange=()=>{inputs.resetConsent();setKnowledgeScope(knowledge.value);inputs.loadFiles(true);};
    form.elements.message.oninput=inputs.resetConsent;
    function persist() {
      write(draftKey,{message:form.elements.message.value,values},scope);
    }
    form.oninput=persist;
    dialog.querySelector('[data-close]').onclick=()=>dialog.close();
    dialog.onclose=()=>dialog.remove();
    let signature, key;
    form.onsubmit=async event=>{
      event.preventDefault();
      const submit=form.querySelector('[type=submit]');
      if(submit.disabled)return;
      submit.disabled=true;
      const ownsCanvas=()=>AnalysisMode.current(scope) && graph===snapshot.source && definition===snapshot.definition && canvasVisible();
      try {
        if (!dialog.open || !ownsCanvas()) return;
        const parameters=inputs.read();
        inputs.resetConsent();
        const choices={model_id:AnalysisMode.read('model'),...(AnalysisMode.read('tools')?{tools:AnalysisMode.tools()}: {})};
        const request={message:form.elements.message.value.trim(),parameters,...choices};
        const next=JSON.stringify([request,knowledge.value]);
        if(next!==signature){signature=next;key=crypto.randomUUID();}
        const endpoint=saved?'workflows/definitions/'+encodeURIComponent(saved.id)+'/runs':'tasks';
        const payload=saved?{...request,key,revision:saved.revision,conversation:false}:{...request,workflow:{mode:'custom',key,graph:snapshot.graph}};
        status.textContent='正在提交…';
        const context={...scope,knowledgeScope:knowledge.value};
        const submission=Symbol();
        submissions.set(receiptKey,submission);
        const created=await api(endpoint,'POST',payload,undefined,context);
        if (!AnalysisMode.sameOwner(scope) || taskMode(created)!==professional) return;
        rememberRun(created.id,runKey,scope);
        if (submissions.get(receiptKey)!==submission) return;
        submissions.delete(receiptKey);
        if (!ownsCanvas()) { queueSubmittedRun(created.id,receiptKey,scope); return; }
        dialog.close();
        showRun(created,[]);
        setMessage('本次结果与进度见右侧面板');
        requestAnimationFrame(()=>{if(ownsCanvas() && archivedId===created.id)fitCanvas();});
        scheduleArchive(0);
      } catch(error){
        status.textContent=error.message;
        if(ownsCanvas()) {
          const field=error.issues?.find(issue=>issue.node===start.id && issue.code!=='INVALID_WORKFLOW')?.field;
          if(!field || !inputs.issueAt(field)) {
            if(error.issues?.length){persist();dialog.close();}
            explainError(error);
          }
        }
      }
      finally{submit.disabled=false;}
    };
    document.body.append(dialog);dialog.showModal();inputs.loadFiles();
  }
  function predictionSources(form,scope,current,navigation,snapshot,initial) {
    const {request,reviewNotify,reviewTo}=form.elements;
    const status=form.querySelector('[role=status]');
    const panel=document.createElement('section');
    panel.className='prediction-sources';
    panel.innerHTML=`<div class="actions"><button type="button" class="btn tiny" data-history>选择已有预测</button>
      <button type="button" class="btn tiny" data-basis>设置复盘口径</button>
      <button type="button" class="btn tiny" data-material>编辑事实与序列</button>
      <label class="btn tiny">导入 JSON<input type="file" accept=".json,application/json" aria-label="导入预测 JSON"></label></div>
      <label hidden>最近完成且仍有效的专业预测<select></select></label>
      <div class="basis-summary" hidden></div>
      <details><summary>观察区间与复盘口径</summary>
        <p class="hint">预测周期由 prediction.horizon 指定。chart_data.series 中的 observed 是观测值，backtest 是历史预测，forecast 是本轮预测。仅比较同一时点的可比值。</p>
        <p class="hint">提供 evaluation_definition 时会归档预测。请核对目标时间 target_at、时区 timezone、指标 metric、单位 unit、平盘阈值 flat_tolerance 和含来源的基准 reference。缺少实测数据时不计算准确率。</p>
      </details>`;
    navigation.anchor.before(panel);
    const select=panel.querySelector('select'),load=panel.querySelector('button'),file=panel.querySelector('input');
    const summary=panel.querySelector('.basis-summary');
    const updateSummary=()=>PredictionCalendar.summarize(summary,request.value);
    request.addEventListener('input',updateSummary);
    updateSummary();
    let rows=[],generation=0;
    const valid=ticket=>ticket===generation && form.closest('dialog')?.open && current();
    function replace(data,editing=false) {
      if(!data || Array.isArray(data) || typeof data!=='object')throw Error('需要预测或任务 JSON 对象');
      const next=data.prediction_id?{prediction:data}:{...data};
      if(!next.prediction)throw Error('资料中缺少 prediction');
      for(const key of ['notify','recipient','recipients','workflow'])delete next[key];
      if(!editing)for(const key of ['conversation_id','tools','model_id','knowledge_to_model'])delete next[key];
      if(reviewNotify){reviewNotify.checked=false;reviewTo.value='';reviewNotify.onchange();}
      request.value=JSON.stringify(next,null,2);
      navigation.reset();
      updateSummary();
      status.textContent=(next.prediction.synthetic?'合成数据 · ':'')+(editing?'已校验并应用资料。':'已载入预测。')+'请核对资料并重新确认本轮授权。';
      request.focus();
    }
    panel.querySelector('[data-material]').onclick=()=>{
      ++generation;
      navigation.reset();
      try{
        PredictionMaterial.open(request,{current,initial:initial==='observed'?initial:'facts',replace:data=>replace(data,true),
          validate:(data,signal)=>WorkflowPrediction.validateMaterial(data,snapshot.graph,scope,signal)});
      }catch(error){
        status.textContent=error instanceof SyntaxError?'请检查预测输入 JSON 格式。':error.message;
        status.scrollIntoView({block:'nearest'});
      }
    };
    panel.querySelector('[data-basis]').onclick=()=>{
      ++generation;
      try{PredictionBasis(request,replace,current,scope);}
      catch(error){status.textContent=error instanceof SyntaxError?'请检查预测输入 JSON 格式。':error.message;}
    };
    load.onclick=async()=>{
      const ticket=++generation;
      select.parentElement.hidden=true;
      status.textContent='正在读取当前身份的预测…';
      try{
        const data=await api('workflows/predictions','GET',undefined,AbortSignal.timeout(10000),scope);
        if(!valid(ticket))return;
        rows=data.items;
        select.replaceChildren(new Option('请选择，仅载入预测，不沿用授权',''));
        rows.forEach(({prediction:p,task_id:id},i)=>select.add(new Option(
          [p.subject,p.synthetic?'合成数据':'上游预测',new Date(p.generated_at).toLocaleString(),id.slice(0,8)].join(' · '),i)));
        select.parentElement.hidden=!rows.length;
        status.textContent=rows.length?'选择记录将替换当前输入。':'近 30 条已完成记录中没有有效预测。可粘贴或导入 JSON。';
        if(rows.length)select.focus();
      }catch(error){if(valid(ticket))status.textContent=error.message;}
    };
    select.onchange=()=>{
      if(current() && select.value!=='')replace({prediction:rows[Number(select.value)].prediction});
    };
    file.onchange=async()=>{
      const source=file.files[0];
      if(!source)return;
      const ticket=++generation, initial=request.value;
      file.value='';
      select.parentElement.hidden=true;
      try{
        if(source.size>1024*1024)throw Error('请选择 1 MiB 以内的 JSON 文件。');
        const data=JSON.parse(await source.text());
        if(valid(ticket) && request.value===initial)replace(data);
      }catch(error){if(valid(ticket))status.textContent=error instanceof SyntaxError?'无法解析 JSON 文件。':error.message;}
    };
    return replace;
  }

  function openPredictionInput(run = false,initial) {
    if (!canvasVisible() || document.querySelector('[data-workflow-prediction-input][open]')) return;
    const snapshot=canvasSnapshot(), scope=AnalysisMode.capture();
    const inputKey=canvasKey('prediction-input'), receiptKey=canvasKey('submitted-run'), runKey=nodeRunKey();
    const dialog=document.createElement('dialog');
    dialog.className='plugin-dialog workflow-run-dialog';
    dialog.dataset.workflowPredictionInput='';
    dialog.setAttribute('aria-labelledby','canvas-prediction-input-title');
    dialog.innerHTML=`<form><h3 id="canvas-prediction-input-title">${run?'运行预测流程':'预测流程输入'}</h3>
      <p class="hint">选择已有预测，或粘贴、导入上游预测或任务 JSON。事实与图表序列可逐条编辑。</p>
      <label>预测输入 JSON<textarea name="request" rows="12" required autofocus></textarea></label>
      <div class="actions"><button type="submit" class="btn primary">${run?'开始运行':'保存输入'}</button>
      <button type="button" class="btn" data-preflight>校验资料</button>
      <button type="button" class="btn" data-sample>载入合成示例</button>
      <button type="button" class="btn" data-close>关闭</button></div><p role="status"></p></form>`;
    const form=dialog.querySelector('form'), field=form.elements.request, status=form.querySelector('[role=status]');
    const submit=form.querySelector('[type=submit]');
    const delivery=snapshot.graph.nodes.find(n=>n.data.type==='delivery' && n.data.enabled!==false);
    const mail=run && WorkflowPrediction.authorizeDelivery(form,delivery,settings?.mail?.transport);
    field.value=JSON.stringify(currentTestInput(),null,2);
    dialog.querySelector('[data-sample]').onclick=()=>{
      replaceInput(window.sample());
    };
    dialog.querySelector('[data-close]').onclick=()=>dialog.close();
    dialog.onclose=()=>dialog.remove();
    const ownsCanvas=()=>AnalysisMode.current(scope) && graph===snapshot.source && definition===snapshot.definition && canvasVisible();
    const navigation=WorkflowPrediction.inputNavigation(form,field);
    const replaceInput=predictionSources(form,scope,ownsCanvas,navigation,snapshot,initial);
    const inputProblem=error=>{
      status.textContent=error instanceof SyntaxError?'预测输入 JSON 无法解析，请检查格式':
        error.name==='TimeoutError'?'校验超时，资料已保留，请重试。':error.message;
      if(error.field && !document.querySelector('[data-prediction-basis][open]')){
        status.textContent='';
        if(/^(prediction\.horizon\.(unit|value)|evaluation_definition\..+)$/.test(error.field)){
          try { PredictionBasis(field,replaceInput,ownsCanvas,scope,error); }
          catch { navigation.show(error); }
        }else navigation.show(error);
      }
    };
    const clearPreview=WorkflowPrediction.preflight(form,field,navigation,snapshot.graph,scope,ownsCanvas,inputProblem);
    let signature, key, newConversation;
    form.onsubmit=async event=>{
      event.preventDefault();
      if (submit.disabled || !dialog.open || !ownsCanvas()) return;
      clearPreview();
      const submitted=field.value;
      try {
        const parsed=JSON.parse(submitted);
        if (!parsed || typeof parsed!=='object' || Array.isArray(parsed)) throw Error('预测输入需要使用 JSON 对象');
        const input=parsed.schema_version==='1' && parsed.prediction_id ? {prediction:parsed} : parsed;
        if (!input.prediction && !input.conversation_id) throw Error('请提供预测或可续用预测的专业会话');
        const saved=WorkflowPrediction.withoutDelivery(input);
        if(Object.hasOwn(input,'notify') && typeof input.notify!=='boolean')throw Error('notify 只能是布尔值。');
        const request={...saved,notify:input.notify===true};
        if(mail)mail(request);
        write(inputKey,saved,scope);
        if (!run) {
          dialog.close();
          inspectedGraph=null;
          deriveRuntime(task);renderCanvas();renderInspector();
          setMessage('预测流程输入已保存。邮件授权仅在本轮运行时填写。');
          return;
        }
        const next=JSON.stringify(request);
        if (next!==signature) {signature=next;key=crypto.randomUUID();newConversation=null;}
        submit.disabled=true;
        status.textContent='正在提交…';
        const workflow=graphSubmission(key), submission=Symbol();
        if (!request.conversation_id) {
          newConversation ||= (await api('conversations','POST',{},undefined,scope)).id;
          if (!dialog.open || !ownsCanvas()) return;
          request.conversation_id=newConversation;
        }
        submissions.set(receiptKey,submission);
        const created=await api('tasks','POST',{...request,workflow},undefined,scope);
        if (!AnalysisMode.sameOwner(scope) || taskMode(created)!==professional) return;
        rememberRun(created.id,runKey,scope);
        if (submissions.get(receiptKey)!==submission) return;
        submissions.delete(receiptKey);
        if (!ownsCanvas()) {queueSubmittedRun(created.id,receiptKey,scope);return;}
        dialog.close();
        showRun(created,[]);
        setMessage('本次结果与进度见运行记录');
        scheduleArchive(0);
      } catch(error) {
        if (!dialog.open || !ownsCanvas() || field.value!==submitted) return;
        inputProblem(error);
        if(run && !error.field)explainError(error);
      } finally { submit.disabled=false; }
    };
    document.body.append(dialog);
    dialog.showModal();
    if(initial && JSON.parse(field.value).prediction)
      form.querySelector(initial==='basis'?'[data-basis]':'[data-material]').click();
  }
  function workflowPayload(request) {
    if(AnalysisMode.active()!==professional) return {};
    if(pendingIssues().length){showIssues();throw Error('请提交节点参数后再运行');}
    const serialized=JSON.stringify([request,graph,request.knowledge_query && window.KnowledgeUI?.taskScope()]);
    if(submitBody!==serialized){submitBody=serialized;submitKey=crypto.randomUUID();}
    return {workflow:graphSubmission(submitKey)};
  }
  function acceptWorkflow(value) {
    if(!value?.metadata?.workflow || AnalysisMode.active() !== professional || !focus) return;
    submitBody=null;submitKey=null;clearArchive();
    task=value;enterRunSurface();deriveRuntime(value);updateWorkspaceTabs();renderCanvas();renderInspector();persistUI();
    rememberRun(value.id,nodeRunKey());
  }

  function currentTestInput() {
    const saved=AnalysisMode.active()===professional && read(canvasKey('prediction-input'));
    if (saved) return WorkflowPrediction.withoutDelivery(saved);
    let input;
    try { input=JSON.parse($('task-data').value); } catch (_) { input={}; }
    const cid=$('conversation-id').value, question=$('conversation-message').value;
    return {...WorkflowPrediction.withoutDelivery(input),...(cid?{conversation_id:cid}:{}),...(question?{message:question}:{}),...window.KnowledgeUI?.selection(),
      model_id:AnalysisMode.read('model'), ...(AnalysisMode.read('tools') ? {tools:AnalysisMode.tools()} : {}), notify:false};
  }
  function explainError(error, fieldName) {
    if(error.issues?.length) {
      setMessage(error.message);checkedGraph=graph;diagnostics=error.issues;markIssues();showIssues();return;
    }
    const message=error.message||String(error);
    setMessage(message);
    const id=message.split(' · ').map(part=>part.trim()).find(part=>nodeById(part));
    if(!id || showingRun())return;
    inspectorTab='config';selectNode(id,true);
    const form=$('workflow-node-editor');
    if(!form)return;
    const field=[...form.querySelectorAll('[data-reference],textarea,input,select')].find(item=>
      item.value && /[\w-]+\.[\w-]+/.test(item.value) && (item.matches('[data-reference]') && message.includes(item.value) ||
        NodeUI.references({template:item.value}).some(ref=>message.includes(ref))));
    const groups=[[/HTTP.{0,5}(目标|凭据)/,'[data-config-key="target"]'],[/等待时限/,'[data-config-key="wait_seconds"]'],
      [/人工介入说明/,'[data-config-key="prompt"]'],[/停止条件/,'[data-config-key="until"]'],[/计算表达式/,'[data-config-key="expression"]'],
      [/次数上限/,'[data-config-key="limit"]'],[/HTTP 超时/,'[data-config-key="timeout"]'],
      [/工具|授权|契约/,'[name="binding"],[data-config-key="binding"],[data-config-key="tools"],[name="tool"]'],[/模型/,'[data-config-key="model"],[name="model"]'],
      [/提示词|模板|变量格式/,'[data-config-key="template"]'],[/比较值|关键词|条件无效/,'[data-config-key="match"]'],
      [/出口/,'[data-config-key="cases"]'],[/默认值/,'[data-config-key="default"]'],[/变量名/,'[data-config-key="name"],[data-config-key="fields"]'],
      [/字段/,'[data-config-key="fields"]'],[/上游变量|来源/,'[data-reference]'],[/检索条数/,'[data-config-key="limit"]'],
      [/结束索引/,'[data-config-key="end"]'],[/索引/,'[data-config-key="start"]'],[/输出格式|JSON 输出/,'[data-config-key="format"]']];
    const selector=groups.find(([pattern])=>pattern.test(message))?.[1];
    const pathField=fieldName && (form.querySelector('[data-field-path="'+CSS.escape(fieldName)+'"]') ||
      form.querySelector('[data-node-config]:not([hidden]) [name="'+CSS.escape(fieldName)+'"]:not(:disabled)') ||
      fieldName.endsWith('.template') && form.querySelector('[data-field-path="'+CSS.escape(fieldName.slice(0,-8)+'source')+'"]'));
    const messageIndex=fieldName?.match(/^messages\.(\d+)$/)?.[1];
    const fieldKey=fieldName && (messageIndex===undefined?form.querySelector('[data-config-key="'+CSS.escape(fieldName)+'"]'):
      form.querySelectorAll('[data-config-key="messages"]')[Number(messageIndex)]);
    const namedField=fieldName && [...form.querySelectorAll('[data-config-key="fields"]')].find(item=>item.value===fieldName);
    const namedCase=[...form.querySelectorAll('.workflow-config-row')].find(row=>message.split(' · ').slice(1,-1).includes(row.querySelector('[data-config-key="cases"]')?.value));
    const matchingField=selector && [...form.querySelectorAll(selector)].find(item=>!item.disabled && !item.closest('[hidden]'));
    showFieldError(form,pathField || (namedField && selector && namedField.closest('details')?.querySelector(selector)) ||
      namedField || fieldKey || (namedCase && selector && namedCase.querySelector(selector)) || field || matchingField,message);
  }
  async function previewWorkflow() {
    if(!canvasVisible() || showingRun())return;
    const scope=AnalysisMode.capture(), source=graph, id=++previewRequest;
    const matching=()=>id===previewRequest && AnalysisMode.current(scope) && graph===source && canvasVisible() && !showingRun();
    try {
      const variables=NodeUI.isVariable(graph), data=variables ? {model_id:AnalysisMode.read('model'),
        ...(AnalysisMode.read('tools') ? {tools:AnalysisMode.tools()} : {})} : currentTestInput();
      const request=variables || data.prediction || data.conversation_id ? data : undefined;
      const result=await api('workflows/preview','POST',{workflow:graphSubmission(crypto.randomUUID()),request},undefined,scope);
      if (!matching()) return;
      const list=result.nodes.map(node=>`${nodeById(node.id)?.data.label||node.id} · ${{ready:'可运行',skip:'跳过',blocked:'受阻',conditional:'待条件'}[node.state]}${node.reason?'（'+node.reason+'）':''}`);
      setMessage('校验通过 · '+result.version.slice(0,8));
      const dialog=document.createElement('dialog');dialog.className='plugin-dialog workflow-run-dialog';
      const heading=document.createElement('h3');heading.textContent='运行前计划';
      dialog.append(heading,terms(list.map(value=>['节点',value])),makeButton('关闭',()=>dialog.close()));
      dialog.onclose=()=>dialog.remove();document.body.append(dialog);dialog.showModal();
    } catch(error){if (matching()) explainError(error);}
  }
  const isActiveRun=value=>['submitted','working'].includes(value?.status.state);
  async function loadRun(id, scope, previousEvents=[], frozen=null) {
    const path='tasks/'+encodeURIComponent(id);
    const events=[];
    let after=previousEvents.at(-1)?.seq ?? 0;
    while (AnalysisMode.current(scope)) {
      const page=await api(path+'/events?after='+after+(frozen?'':'&snapshot=1'),'GET',undefined,undefined,scope);
      if(!AnalysisMode.current(scope))break;
      events.push(...page.events);
      if(page.events.length<100){
        // An older console may ignore the snapshot query parameter.
        const value=frozen || page.task || await api(path,'GET',undefined,undefined,scope);
        if(value.id!==id || taskMode(value)!==professional)throw Error('运行记录与当前流程不符');
        return {value,events:events.length?previousEvents.concat(events):previousEvents};
      }
      after=page.events.at(-1).seq;
    }
    throw Error('已切换工作区，原运行记录未载入');
  }
  function rememberRun(id,key,scope = professional) {
    write(key,[id,...(read(key,scope)||[]).filter(value=>value!==id)].slice(0,24),scope);
  }
  function queueSubmittedRun(id,key,scope,nodeId) {
    write(key,{id,nodeId},scope);
    if (canvasVisible() && canvasKey('submitted-run')===key) resumeWorkspace();
  }
  async function loadLastRun({refresh=false} = {}) {
    const node=nodeById(selected);
    if (!node || showingRun() || !inspectorOpen || inspectorTab!=='runtime' || AnalysisMode.active()!==professional) return;
    const flow=definition?.id, key=nodeRunKey(), scope=AnalysisMode.capture();
    if (!refresh && lastRun?.pending && lastRun.node===node.id && lastRun.kind===node.data.type && lastRun.key===key) return;
    clearTimeout(lastRunTimer);
    const request=++lastRunRequest;
    const matching=()=>request===lastRunRequest && selected===node.id && nodeById(selected)?.data.type===node.data.type &&
      nodeRunKey()===key && AnalysisMode.current(scope) && !showingRun() && inspectorTab==='runtime' && inspectorOpen;
    const context={node:node.id,kind:node.data.type,key};
    const previous=lastRun?.node===node.id && lastRun.kind===node.data.type && lastRun.key===key?lastRun.record:null;
    lastRun={...context,pending:true,record:previous};
    renderNodeRuntime(node);
    const readRecord=id=>loadRun(id,scope,previous?.value.id===id?previous.events:undefined);
    function showRecord(record) {
      lastRun={...context,record};renderNodeRuntime(node);
      if(isActiveRun(record?.value))lastRunTimer=setTimeout(async()=>{
        if(!matching())return;
        try {
          const updated=await loadRun(record.value.id,scope,record.events);
          if(matching())showRecord(updated);
        } catch(error) {
          if(matching()){lastRun={...context,error:error.message};renderNodeRuntime(node);}
        }
      },900);
    }
    try {
      const query=new URLSearchParams({node:node.id,kind:node.data.type});
      const page=flow?await api('workflows/definitions/'+encodeURIComponent(flow)+'/runs?'+query,'GET',undefined,undefined,scope):null;
      if(!matching())return;
      const saved=page?.items[0] && await readRecord(page.items[0].id);
      let local;
      for(const id of read(key) || []) {
        if (!matching()) return;
        try {
          const candidate=saved?.value.id===id?saved:await readRecord(id), workflow=candidate.value.metadata?.workflow;
          if(candidate.value.id===id && workflow?.graph?.nodes.some(item=>item.id===node.id && item.data.type===node.data.type) &&
              nodeEvents(candidate,node).some(event=>['step','node_result'].includes(event.kind) &&
                ['running','needs_input','completed','degraded','failed','canceled'].includes(event.status))) { local=candidate;break; }
        } catch(error) {if(!/NOT_FOUND|FORBIDDEN/.test(error.message))throw error;}
      }
      if(!matching())return;
      const created=record=>record?.value.metadata?.workflow?.started_at || record?.value.status?.timestamp || '';
      showRecord(created(local)>created(saved)?local:saved || local);
    } catch(error) {
      if(matching()){lastRun={...context,error:error.message};renderNodeRuntime(node);}
    } finally {
      if(request===lastRunRequest && lastRun?.pending)lastRun.pending=false;
    }
  }
  function openTaskRun(value) {
    if (AnalysisMode.active() !== professional || taskMode(value) !== professional || !value.metadata?.workflow) return;
    window.ConsoleNavigation.navigate('workflow-canvas');
    return openRecordedRun(null,value.id);
  }
  async function openRecordedRun(flowId,id) {
    const scope=AnalysisMode.capture(), request=++recordRequest, source=graph;
    const matches=()=>request===recordRequest && AnalysisMode.current(scope) && canvasVisible() &&
      (flowId ? definition?.id===flowId : graph===source);
    try {
      const key=encodeURIComponent(id);
      const linked=flowId
        ? (await api('workflows/definitions/'+encodeURIComponent(flowId)+'/runs/'+key,'GET',undefined,undefined,scope)).task
        : null;
      if(!matches() || flowId && (linked?.id!==id || !linked.metadata?.workflow))return;
      const {value,events}=await loadRun(id,scope,[],linked && !isActiveRun(linked)?linked:null);
      if(!value.metadata?.workflow)return;
      if(matches()) {
        showRun(value,events);
        requestAnimationFrame(()=>{if(matches() && archivedId===id)fitCanvas();});
      }
    } catch(error){if(matches()) explainError(error);}
  }
  let archiveTimer;
  function clearArchive() {
    clearTimeout(archiveTimer);
    archived = archivedId = null; archivedEvents = [];
  }
  function showRun(value,events,{restore = false,nodeId} = {}) {
    const mail=events.findLast(event=>event.kind==='step' && event.status==='needs_input' && event.dialog);
    const openMail=mail && value.status.state==='working' &&
      !events.some(event=>event.seq>mail.seq && event.kind==='step' && event.step===mail.step) &&
      (!restore || !archivedEvents.some(event=>event.request_id===mail.request_id));
    enterRunSurface();archived=value;archivedId=value.id;archivedEvents=events;
    if (!restore) {
      const failed=WorkflowDiagnostics.failure(value,events,shownGraph().nodes);
      if(failed && !nodeId){selectedEdge=null;inspectorTab='runtime';}
      selected=(nodeId && nodeById(nodeId) ? nodeId : failed?.id || value.metadata?.workflow?.debug) || shownGraph().nodes[0]?.id || '';
      showCanvasPanel('inspector',true);
    }
    if(openMail){selected=mail.step;selectedEdge=null;inspectorTab='runtime';showCanvasPanel('inspector',true);}
    deriveRuntime(task);updateWorkspaceTabs();renderCanvas();renderInspector();persistUI();
    if (isActiveRun(value)) scheduleArchive();
    else clearTimeout(archiveTimer);
  }
  function scheduleArchive(delay = 700) {
    clearTimeout(archiveTimer);
    const id = archivedId, scope = AnalysisMode.capture();
    if (!id || !canvasVisible() || workSurface !== 'run') return;
    const poll = setTimeout(async () => {
      const matching=()=>poll===archiveTimer && AnalysisMode.current(scope) && canvasVisible() && archivedId===id && workSurface==='run';
      if(!matching())return;
      try {
        const run = await loadRun(id,scope,archivedEvents);
        if(!matching())return;
        if(run.events!==archivedEvents || run.value.status.timestamp!==archived?.status.timestamp ||
          run.value.status.state!==archived?.status.state)showRun(run.value,run.events,{restore:true});
        else if(isActiveRun(run.value))scheduleArchive();
      } catch (error) {
        if(!matching())return;
        if (/NOT_FOUND|FORBIDDEN/.test(error.message)) { clearArchive(); persistUI(); }
        else scheduleArchive(2500);
      }
    }, delay);
    archiveTimer=poll;
  }
  async function chooseRun() {
    const scope = AnalysisMode.capture();
    let selectedRun;
    const endpoint=definition?.id?'workflows/definitions/'+encodeURIComponent(definition.id)+'/runs':'workflows/runs';
    const dialog=document.createElement('dialog');dialog.className='plugin-dialog workflow-run-dialog';
    const heading=document.createElement('h3');heading.textContent='运行记录';dialog.append(heading);
    const list=document.createElement('div');list.className='workflow-run-list';
    let cursor=null;
    const next=makeButton('加载更早记录',()=>read());
    async function read() {
      next.disabled=true;
      try {
        const data=await api(endpoint+(cursor?'?before='+cursor:''), 'GET', undefined, undefined, scope);
        if (!AnalysisMode.current(scope) || !dialog.open) return;
        for(const item of data.items) {
          list.append(makeButton(`${NodeUI.triggerLabel(item.trigger) || (item.debug?'单节点调试':item.summary||item.subject||'任务')} · ${item.status.state} · ${item.version?.slice(0,8)||'旧任务'} · ${item.status.timestamp}`,async()=>{
            selectedRun=item.id;
            try {
              const run=await loadRun(item.id,scope);
              if (selectedRun===item.id && AnalysisMode.current(scope) && dialog.open) { dialog.close(); showRun(run.value,run.events); }
            } catch(error){if (selectedRun===item.id && AnalysisMode.current(scope) && dialog.open) explainError(error);}
          }));
        }
        if(!list.childElementCount) list.textContent='暂无运行记录';
        cursor=data.next_before;next.hidden=!cursor;
      } catch(error){list.append(document.createTextNode(error.message));}
      finally{next.disabled=false;}
    }
    dialog.append(list,next,makeButton('关闭',()=>dialog.close()));
    dialog.onclose=()=>dialog.remove();document.body.append(dialog);dialog.showModal();await read();
  }

  function workflowLibrary() {
    const dialog=document.createElement('dialog');dialog.className='plugin-dialog workflow-run-dialog';
    const title=document.createElement('h3');title.textContent='自定义流程';
    const form=document.createElement('form');
    form.innerHTML='<label>流程名称<input name="label" maxlength="50" required></label><button type="submit">另存当前流程</button><p role="status"></p>';
    const list=document.createElement('div');list.className='workflow-run-list';
    const records = read('workflow-library') || [];
    for(const entry of records) {
      list.append(makeButton(entry.label,()=>{
        if (dirty && !confirm('打开其他流程会替换当前草稿。继续吗？')) return;
        try {
          replaceGraph(normalizeGraph({...entry.graph,mode:'custom'}),'已打开本机流程，可撤销');
          dialog.close();
        } catch(error){form.querySelector('[role=status]').textContent=error.message;}
      }));
    }
    form.onsubmit=event=>{
      event.preventDefault();
      const label=form.elements.label.value.trim();
      if (!label) return;
      try {
        const saved={label,graph:safeGraph(customCopy())};
        if(!write('workflow-library',[saved,...records.filter(entry=>entry.label!==label)].slice(0,20)))throw Error('本机存储不可用');
        dialog.close();setMessage('已另存自定义流程 '+label);
      } catch(error){form.querySelector('[role=status]').textContent='无法保存流程 · '+error.message;}
    };
    dialog.append(title,list,form,makeButton('关闭',()=>dialog.close()));dialog.onclose=()=>dialog.remove();
    document.body.append(dialog);dialog.showModal();
  }
  function debugReason(node) {
    if(!node || showingRun() || !graph.nodes.includes(node))return '请回到当前草稿选择节点。';
    const kind=node.data.type, entry=NodeUI.entryKind(NodeUI.startConfig(graph));
    if(node.data.enabled===false)return '节点已停用，请启用后再调试。';
    if(kind==='forecast')return '单步调试会跳过预测归档。请在整图运行时核对归档条件。';
    if(kind==='delivery')return '单步调试会跳过邮件投递。请在整图运行时核对交付设置。';
    if(entry!=='manual')return NodeUI.entryNames[entry]+'流程请使用入口的触发测试。';
    if(!NodeUI.isVariable(graph) && NodeUI.variableTypes.includes(kind))return '请在通用变量流程中调试此节点。';
    if(!workflowCatalog)return '正在读取节点目录。';
    return workflowCatalog.nodes[kind]?.testable?'':'此节点不支持单步调试';
  }
  function debugScope(host,node) {
    // Match the server's ancestor_graph. Branch selection is evaluated at run time.
    const ids=new Set([node.id]);
    for(const id of ids)for(const edge of graph.edges)if(edge.target===id)ids.add(edge.source);
    const nodes=graph.nodes.filter(item=>ids.has(item.id)), access=new Set();
    for(const {data} of nodes){
      if(data.enabled===false)continue;
      const kind=data.type;
      if(['analysis','merge','llm'].includes(kind) || ['classifier','extract'].includes(kind) && data.config?.strategy==='model')
        access.add('模型');
      if(['analysis','retrieval','tool'].includes(kind))access.add('工具');
      if(kind==='http')access.add('HTTP 服务');
    }
    const prior=nodes.filter(item=>item!==node);
    text(host,'div',prior.length?'按分支条件执行上游，再调试当前节点。':'此节点没有上游。');
    if(prior.length){
      const list=text(host,'details','');
      text(list,'summary','检查 '+prior.length+' 个上游节点');
      for(const {id,data} of prior){
        const skipped=data.enabled===false || ['forecast','delivery'].includes(data.type);
        text(list,'div',data.label+'（'+id+'）'+(skipped?' · 跳过':'')).dataset.upstream=id;
      }
    }
    text(host,'div','使用当前草稿和下方输入，跳过归档和邮件投递。'+
      (access.size?'可能实际调用已授权的'+[...access].join('、')+'，请先确认配置。':''));
  }
  function editDebugInput(dialog,request,scope,fields,status){
    let raw;
    try{raw=JSON.parse(request.value);}catch(_){}
    if(!raw || typeof raw!=='object' || Array.isArray(raw) ||
       raw.parameters!==undefined && (!raw.parameters || typeof raw.parameters!=='object' || Array.isArray(raw.parameters))){
      status.textContent='请先修正测试任务 JSON，任务和 parameters 都应为对象。';request.focus();return;
    }
    status.textContent='';
    const sheet=document.createElement('dialog');
    sheet.className='plugin-dialog workflow-run-dialog';sheet.dataset.debugInput='';
    sheet.setAttribute('aria-label','填写测试输入');
    sheet.innerHTML='<form><h3>填写测试输入</h3><p class="hint">使用入口字段生成 parameters。应用后可核对测试任务，此处不会执行节点。</p>'+
      '<label>测试消息<textarea data-debug-message rows="2"></textarea></label><div data-workflow-run-fields></div>'+
      '<div class="actions"><button type="submit" class="btn primary">应用输入</button>'+
      '<button type="button" class="btn" data-dismiss>取消</button></div><p role="status"></p></form>';
    const message=sheet.querySelector('[data-debug-message]'), original=graph;
    message.value=typeof raw.message==='string'?raw.message:'';
    const inputs=NodeUI.runFields(sheet.querySelector('[data-workflow-run-fields]'),fields,{...raw.parameters},
      {context:()=>scope,showPrefill:true,idPrefix:'debug-input-'});
    sheet.addEventListener('input',()=>{sheet.querySelector('[role=status]').textContent='';});
    message.oninput=inputs.resetConsent;
    sheet.querySelector('[data-dismiss]').onclick=()=>sheet.close();
    sheet.addEventListener('submit',event=>{
      event.preventDefault();
      if(!dialog.open || !sheet.open || graph!==original || !AnalysisMode.current(scope))return;
      try{
        const parameters=inputs.read();
        request.value=JSON.stringify({...raw,message:message.value,parameters},null,2);
        request.dispatchEvent(new Event('input',{bubbles:true}));
        sheet.close();
      }catch(error){sheet.querySelector('[role=status]').textContent=error.message;}
    });
    sheet.onclose=()=>sheet.remove();
    dialog.append(sheet);sheet.showModal();inputs.loadFiles();
  }
  function openDebug(node) {
    if(debugDialog?.open) return;
    const reason=debugReason(node);
    if(reason){setMessage(reason);return;}
    const scope = NodeUI.isVariable(graph) ? knowledgeContext() : AnalysisMode.capture();
    const dialog=document.createElement('dialog');debugDialog=dialog;dialog.className='plugin-dialog workflow-run-dialog';
    dialog.innerHTML='<form><h3></h3><div class="hint" data-debug-scope></div>'+
      '<label>测试任务 JSON<textarea name="request" rows="10" required></textarea></label>'+
      '<button type="submit" class="btn primary">运行节点测试</button><button type="button" class="btn" data-close>关闭</button><p role="status"></p></form>';
    const form=dialog.querySelector('form'), status=dialog.querySelector('[role=status]');
    dialog.querySelector('h3').textContent='单节点调试 · '+node.data.label;
    dialog.setAttribute('aria-label',dialog.querySelector('h3').textContent);
    debugScope(form.querySelector('[data-debug-scope]'),node);
    const declared=graph.nodes.find(item=>item.data.type==='input')?.data.config.fields;
    const required=Array.isArray(declared)?declared.filter(field=>field?.required && !Object.hasOwn(field,'default')):[];
    if(required.length)form.querySelector('.hint').append(' 必填参数：'+required.map(field=>`${field.label || field.name} (${field.name})`).join('、'));
    try {form.elements.request.value=JSON.stringify(NodeUI.isVariable(graph) ?
      {message:'',parameters:{},model_id:AnalysisMode.read('model')} : currentTestInput(),null,2);
    } catch(_){form.elements.request.value='{}';}
    const inputKey = canvasKey('debug-input.' + node.id), runKey=nodeRunKey(), debugGraph=graph, receiptKey=canvasKey('submitted-run');
    const tool=node.data.type==='tool' && NodeUI.isVariable(graph);
    if(!tool || node.data.config.arguments){
      form.elements.request.value = read(inputKey) ?? form.elements.request.value;
      form.elements.request.oninput=()=>{
        if(!form.querySelector('[type=submit]').disabled)status.textContent='';
        write(inputKey,form.elements.request.value,scope);
      };
    }
    const readTool=tool && ToolMapping.debug(form,node,()=>canvasSnapshot().graph,scope);
    debugNode = node.id;
    let currentId=null, frozenKey=null, previous=null;
    const ownsDebug=()=>AnalysisMode.current(scope) && dialog.open && graph===debugGraph && archivedId===currentId && showingRun();
    const cancel=makeButton('取消调试',async()=>{
      try {if(currentId) await api(`tasks/${currentId}/cancel`,'POST',{},undefined,scope);} catch(error){status.textContent=error.message;}
    });
    cancel.className='btn';cancel.disabled=cancel.hidden=true;
    const actions=document.createElement('div');actions.className='actions';
    actions.append(form.querySelector('[type=submit]'),cancel,form.querySelector('[data-close]'));
    status.before(actions);
    const edit=!tool && Array.isArray(declared) && makeButton('填写测试输入',()=>{
      if(graph===debugGraph && AnalysisMode.current(scope))editDebugInput(dialog,form.elements.request,scope,declared,status);
    });
    if(edit){
      edit.className='btn';form.elements.request.closest('label').before(edit);
    }
    dialog.querySelector('[data-close]').onclick=()=>dialog.close();
    form.onsubmit=async event=>{
      event.preventDefault();const submit=form.querySelector('[type=submit]');
      if(submit.disabled)return;
      submit.disabled=true;
      try {
        if(graph!==debugGraph || !AnalysisMode.current(scope) || !dialog.open || !canvasVisible())
          throw Error('画布或工作区已切换，请重新打开单节点调试。');
        const reason=debugReason(node);
        if(reason)throw Error(reason);
        if(edit)edit.disabled=true;
        const raw=tool?readTool():JSON.parse(form.elements.request.value);
        if(tool && AnalysisMode.read('tools'))raw.tools=AnalysisMode.tools();
        const text=tool?JSON.stringify(raw):form.elements.request.value;
        if(previous!==text){previous=text;frozenKey=crypto.randomUUID();}
        const submission=Symbol();
        submissions.set(receiptKey,submission);
        const created=await api('tasks','POST',{...raw,workflow:graphSubmission(frozenKey,node.id)},undefined,scope);
        if (!AnalysisMode.sameOwner(scope) || taskMode(created)!==professional) return;
        rememberRun(created.id,runKey,scope);
        if (submissions.get(receiptKey)!==submission) return;
        submissions.delete(receiptKey);
        if(graph!==debugGraph || !AnalysisMode.current(scope) || !dialog.open || !canvasVisible()) {
          queueSubmittedRun(created.id,receiptKey,scope,node.id);
          return;
        }
        clearArchive();
        currentId=archivedId=created.id;enterRunSurface();debugNode=null;persistUI();
        cancel.disabled=cancel.hidden=false;status.textContent='调试执行中';
        let record=await loadRun(currentId,scope);
        while (ownsDebug() && ['submitted','working'].includes(record.value.status.state)) {
          const waiting=record.events.findLast(event=>event.kind==='step' && event.status==='needs_input');
          if(waiting && !record.events.some(event=>event.seq>waiting.seq && event.kind==='step' && event.step===waiting.step)) {
            dialog.close();showRun(record.value,record.events,{nodeId:waiting.step});return;
          }
          await new Promise(resolve=>setTimeout(resolve,400));
          if(ownsDebug())record=await loadRun(currentId,scope,record.events);
        }
        if(ownsDebug()){dialog.close();showRun(record.value,record.events);}
      } catch(error){
        status.textContent=error instanceof SyntaxError?'请检查测试任务 JSON 格式。':error.message;
      } finally{
        submit.disabled=false;cancel.disabled=cancel.hidden=true;
        if(edit)edit.disabled=false;
      }
    };
    dialog.onclose=()=>{
      dialog.querySelector('dialog[open]')?.close();
      if(!tool)write(inputKey, form.elements.request.value,scope);
      if (AnalysisMode.current(scope) && debugDialog===dialog && graph===debugGraph) debugNode=null;
      if (currentId && archivedId===currentId && AnalysisMode.active() === professional && !archived) scheduleArchive(0);
      dialog.remove();
    };document.body.append(dialog);dialog.showModal();
  }
  function updateWorkspaceTabs() {
    for(const button of focus.querySelectorAll('[data-workflow-surface]')) button.setAttribute('aria-pressed',String(button.dataset.workflowSurface===workSurface));
    focus.dataset.workflowSurface=workSurface;
    const revision=archived?.metadata?.workflow?.flow?.revision;
    put('desktop-workflow-message',archived && showingRun()
      ? '运行记录 · 只读' + (revision ? ' · ' + revision.slice(0,10) : '') : message);
    for(const button of focus.querySelectorAll('[data-workflow-action]')) button.hidden=showingRun();
    syncCanvasPanels();
  }
  function showCanvasPanel(panel, open) {
    if (panel==='library') {
      libraryOpen=open;
      if(open&&narrowCanvas.matches)inspectorOpen=false;
    } else {
      inspectorOpen=open;
      if(open&&narrowCanvas.matches)libraryOpen=false;
    }
    syncCanvasPanels();if(workspaceLoaded)persistUI();
  }
  function syncCanvasPanels() {
    const library=Boolean(libraryOpen || selectingPort)&&!showingRun();
    focus.querySelector('.desktop-flow-palette').hidden=!library;
    $('desktop-workflow-inspector').hidden=!inspectorOpen;
    $('workflow-library-toggle').disabled=showingRun();
    $('workflow-library-toggle').setAttribute('aria-expanded',String(library));
    $('workflow-inspector-toggle').setAttribute('aria-expanded',String(inspectorOpen));
    focus.classList.toggle('inspector-open',inspectorOpen);
    canvasUI?.sync();
  }
  function updateInspectorTabs() {
    const current=showingRun()?'runtime':inspectorTab;
    for(const button of focus.querySelectorAll('[data-node-view]')) {
      const view=button.dataset.nodeView;
      button.disabled=showingRun()&&view==='config';
      button.setAttribute('aria-pressed',String(view===current));
      button.setAttribute('aria-selected',String(view===current));
      button.tabIndex=view===current?0:-1;
      $(`desktop-node-${view}`).hidden=view!==current;
    }
  }
  function layoutWorkspace(toolbar, palette) {
    const host=$('desktop-workflow-inspector');
    host.innerHTML=`<header class="workflow-node-heading">
      <div class="workflow-node-title-row"><span id="desktop-node-icon"></span><div class="workflow-node-title"><h3 id="desktop-node-heading"></h3><small id="desktop-node-type"></small></div>
        <div class="workflow-node-heading-actions" id="desktop-node-actions">
          <button type="button" id="desktop-node-test" aria-label="单测所选节点" title="单测所选节点"><span class="sr-only">单测所选节点</span></button>
          <span id="desktop-node-llm-actions" hidden>
            <details><summary aria-label="更多操作" title="更多操作">···</summary><div></div></details>
          </span>
          <button type="button" id="desktop-node-copy" aria-label="复制节点" title="复制节点">⧉</button>
          <button type="button" id="desktop-node-delete" aria-label="删除节点" title="删除节点">⌫</button>
        </div><button type="button" id="desktop-node-close" aria-label="关闭节点配置" title="关闭节点配置">×</button>
      </div>
      <textarea id="desktop-node-description" name="detail" form="workflow-node-editor" maxlength="400" rows="2" aria-label="节点描述" placeholder="添加描述…"></textarea>
      </header><div class="workflow-node-tabs">
        <div class="actions" role="tablist" aria-label="节点详情视图">
          <button type="button" id="workflow-node-config-tab" data-node-view="config" role="tab" aria-controls="desktop-node-config">设置</button>
          <button type="button" id="workflow-node-runtime-tab" data-node-view="runtime" role="tab" aria-controls="desktop-node-runtime">上次运行</button>
        </div>
        <small id="desktop-node-state" role="status"></small>
        <a id="desktop-node-help" href="#overview/nodes" hidden>节点说明</a>
      </div><section id="desktop-node-config" class="workflow-node-body" role="tabpanel" aria-labelledby="workflow-node-config-tab"></section>
      <section id="desktop-node-runtime" class="workflow-node-body" role="tabpanel" aria-labelledby="workflow-node-runtime-tab" tabindex="0"></section>`;
    function closeInspector() {
      showCanvasPanel('inspector',false);clearTimeout(lastRunTimer);
      const target=narrowCanvas.matches?$('workflow-inspector-toggle'):nodeElement(selected);
      (target || $('workflow-inspector-toggle')).focus({preventScroll:true});
    }
    $('desktop-node-close').onclick=closeInspector;
    $('desktop-node-delete').onclick=()=>removeNode();
    for(const button of host.querySelectorAll('[data-node-view]')) button.onclick=()=>{
      inspectorTab=button.dataset.nodeView;renderInspector();persistUI();
      if(inspectorTab==='runtime')loadLastRun();
      else clearTimeout(lastRunTimer);
    };
    host.onkeydown=event=>{
      if(event.key==='Escape'){
        if(event.defaultPrevented || event.target.closest('[popover]') || host.querySelector(':popover-open'))return;
        event.stopPropagation();closeInspector();return;
      }
      if(!event.target.matches('[data-node-view]') || !['ArrowLeft','ArrowRight','Home','End'].includes(event.key))return;
      event.preventDefault();
      const tabs=[...host.querySelectorAll('[data-node-view]:not(:disabled)')];
      const next=tabs[event.key==='Home'?0:event.key==='End'?tabs.length-1:(tabs.indexOf(event.target)+1)%tabs.length];
      next.focus();next.click();
    };
    const rail=document.createElement('div');rail.className='workflow-canvas-rail';
    palette.id='workflow-node-library';
    document.addEventListener('pointerdown',event=>{
      if((selectingPort || replacement) && !palette.contains(event.target) && !event.target.closest('.desktop-flow-port, [data-edge-insert], #workflow-library-toggle')) {
        closeNodePicker();
      }
    });
    for(const [id,label,target,panel] of [['workflow-library-toggle','节点库',palette.id,'library'],['workflow-inspector-toggle','详情',host.id,'inspector']]) {
      const button=makeButton(label,()=>{
        const open=button.getAttribute('aria-expanded')!=='true';
        if(panel==='library'){
          if(open){openLibrary();pickerPlacement=centerCanvas();}
          else {closeNodePicker();showCanvasPanel(panel,false);}
          return;
        }
        showCanvasPanel(panel,open);refreshLibrary();
        if(panel==='inspector' && inspectorOpen){
          if(desktop.matches && selected)keepCardVisible(selected);
          loadLastRun();
        }
      });
      button.id=id;button.setAttribute('aria-controls',target);rail.append(button);
    }
    const redoButton=makeButton('重做',redo);redoButton.id='desktop-workflow-redo';
    rail.append($('desktop-workflow-undo'),redoButton);
    const add=toolbar.querySelector('[data-workflow-action="add"]');
    add.textContent='添加节点';add.onclick=()=>openLibrary();
    const blank=makeButton('添加节点',()=>openLibrary());
    blank.id='workflow-canvas-empty';blank.className='btn primary';blank.hidden=true;
    $('desktop-workflow-canvas').append(blank);
    const viewport=toolbar.querySelector('.desktop-flow-viewport-tools');
    focus.append(rail,viewport);
    rail.setAttribute('role','toolbar');rail.setAttribute('aria-label','画布工具栏');
    CanvasUI.decorate($('workflow-inspector-toggle'),'◫','详情');
    CanvasUI.decorate($('desktop-workflow-undo'),'↶','撤销','Ctrl/Cmd + Z');
    CanvasUI.decorate(redoButton,'↷','重做','Ctrl/Cmd + Shift + Z');
    const board=$('desktop-workflow-canvas');
    // Replace temporary anchors after opening a graph from a hidden directory view.
    new ResizeObserver(()=>{
      if(measureWhenVisible && board.clientWidth)renderEdges(true);
    }).observe(board);
    canvasUI=CanvasUI.install({board,rail,panel:host,button:makeButton,
      data:()=>showingRun()?null:graph,node:nodeById,selected:()=>nodeById(selected),
      owner:()=>JSON.stringify([AnalysisMode.capture().key,canvasKey('workflow')]),
      inspectGraph:shownGraph, source:()=>showingRun()?shownTask()?.id:graph,
      execution:id=>showingRun()?STATUS_LABEL[statusFor(id)] || '暂无状态':'',
      editable:()=>AnalysisMode.active()===professional && !showingRun() && board.getClientRects().length,
      commit,message:setMessage,copy:copiedNodes,duplicate:duplicateNode,remove:removeNode,removeEdge:removeConnection,run:runWorkflow,undo,redo,
      fit:fitCanvas,arrange:arrangeNodes,typeLabel:nodeTypeLabel,export:exportWorkflow,add:openLibrary,select:id=>selectNode(id),
      world:event=>worldPoint(canvasPoint(board,event)),
      screen:point=>{const rect=board.getBoundingClientRect();return {x:rect.left+canvasPan.x+point.x*canvasZoom,y:rect.top+canvasPan.y+point.y*canvasZoom};},
      center:centerCanvas,
      canvasFocus:()=>board.focus({preventScroll:true}),
      annotationFocus:()=>{if(!desktop.matches && inspectorOpen)showCanvasPanel('inspector',false);},
      boxSelect:ids=>{selected=ids[0] || '';selectedEdge=null;renderCanvas();renderInspector();persistUI();},
      panning:()=>canvasUI?.panning(),
      debugReason,
      debug:node=>{if(readyToSave())openDebug(node);},
      replace:(node,point)=>{openLibrary();replacement={id:node.id,point,graph};refreshLibrary();}});
    narrowCanvas.addEventListener('change',event=>{if(event.matches&&inspectorOpen&&libraryOpen)showCanvasPanel('library',false);});
    const menu=document.createElement('details');menu.className='workflow-file-menu';
    const summary=document.createElement('summary');summary.textContent='流程管理';
    const actions=document.createElement('div');actions.className='workflow-file-actions';
    actions.append(...toolbar.querySelectorAll('[data-workflow-action="copy"], [data-workflow-action="restore"], [data-workflow-action="import"], [data-workflow-action="export"], .workflow-library-action'));
    actions.addEventListener('click',()=>{menu.open=false;});
    menu.append(summary,actions);toolbar.append(menu);
    const modes=document.createElement('div');modes.className='workflow-surface-switch';modes.setAttribute('role','group');modes.setAttribute('aria-label','工作流视图');
    modes.append(...toolbar.querySelectorAll('[data-workflow-surface]'));
    const status=focus.querySelector('.desktop-flow-toolbar-status');
    status.querySelector('strong').textContent='流程画布';status.after(modes);
  }
  function openLibrary(position=null) {
    closeNodePicker();
    pickerPlacement=position;
    showCanvasPanel('library',true);
    refreshLibrary();
    if(!position && selected && desktop.matches)keepCardVisible(selected);
    focus.querySelector('.desktop-flow-palette input').focus({preventScroll:true});
  }
  function centerCanvas() {
    const board=$('desktop-workflow-canvas');
    return worldPoint({x:board.clientWidth/2-100,y:board.clientHeight/2-48});
  }
  function openNodePicker(source,anchor,point) {
    const palette=$('workflow-node-library');
    if(!palette || showingRun())return;
    pickerPlacement=replacement=null;
    const rect=anchor.getBoundingClientRect();
    selectingPort={...source,anchor,point:point || {x:rect.right,y:rect.top+rect.height/2}};
    palette.querySelector('input').value='';
    syncCanvasPanels();refreshLibrary();
    palette.scrollTop=0;
    palette.querySelector('input').focus({preventScroll:true});
  }
  function closeNodePicker(restoreFocus=false) {
    if(!selectingPort && !replacement && !pickerPlacement)return;
    const anchor=selectingPort?.anchor;
    if(replacement)libraryOpen=false;
    selectingPort=replacement=pickerPlacement=null;
    const palette=$('workflow-node-library');
    if(!palette)return;
    palette.querySelector('input').value='';
    syncCanvasPanels();refreshLibrary();
    if(restoreFocus)(anchor?.isConnected?anchor:$('workflow-library-toggle'))?.focus({preventScroll:true});
  }
  function positionNodePicker(palette,point) {
    const layout=palette.offsetParent?.getBoundingClientRect();
    if(!layout)return;
    const canvas=$('desktop-workflow-canvas').getBoundingClientRect();
    const width=Math.min(242,layout.width-16);
    const left=Math.max(layout.left+8,Math.min(point.x+10,layout.right-width-8));
    const top=Math.max(canvas.top+7,Math.min(point.y+12,layout.bottom-250));
    palette.style.setProperty('--workflow-picker-left',`${left-layout.left}px`);
    palette.style.setProperty('--workflow-picker-top',`${top-layout.top}px`);
    palette.style.setProperty('--workflow-picker-height',`${Math.min(390,layout.bottom-top-8)}px`);
  }
  const variableDraft = () => NodeUI.isVariable(graph) || !graph.nodes.length ||
    (!graph.nodes.some(node=>node.data.type==='input') && graph.nodes.some(node=>NodeUI.variableTypes.includes(node.data.type)));
  function switchCanvasContract(variables) {
    if(useDefinition(null,{empty:variables})) {
      showCanvasPanel('library',true);
      setMessage(`已打开${NodeUI.flowName(variables)}，原画布草稿已保留。`);
    }
  }
  function pickNode(kind) {
    if(replacement){replaceNode(replacement,kind);return;}
    const position=pickerPlacement;
    if (!variableDraft() && NodeUI.variableTypes.includes(kind)) {
      const origin=definition;
      if (!useDefinition(null,{empty:true}))return;
      addNode(kind,{},null,position);
      setMessage(`已在变量画布添加 ${NodeUI.label(kind)}，${origin?.name || '分析流程'}草稿已保留`);
      return;
    }
    addNode(kind,{},selectingPort,position);
  }
  const libraryGroups=new Map();
  function refreshLibrary() {
    const palette=focus?.querySelector('.desktop-flow-palette');
    if(!palette?.querySelector('input'))return;
    const query=palette.querySelector('input').value.trim().toLocaleLowerCase(), source=selectingPort && nodeById(selectingPort.id);
    const insertion=selectingPort?.edge && graph.edges.find(edge=>edge.id===selectingPort.edge);
    const context=source && (!selectingPort.edge || insertion);
    palette.toggleAttribute('data-context',Boolean(context || replacement));
    if(context || replacement) {
      palette.setAttribute('role','dialog');
      palette.setAttribute('aria-label',replacement?'更改节点':insertion?'插入节点':'添加下游节点');
      positionNodePicker(palette,(replacement || selectingPort).point);
    } else {
      palette.removeAttribute('role');palette.setAttribute('aria-label','节点库');
    }
    for(const edge of focus.querySelectorAll('.workflow-edge-group[data-picking]'))edge.removeAttribute('data-picking');
    if(insertion)focus.querySelector('[data-edge-insert="'+CSS.escape(insertion.id)+'"]')?.parentElement.setAttribute('data-picking','');
    palette.querySelector('.eyebrow').textContent=replacement?'更改节点':context?(insertion?'插入节点':'添加下游节点'):'节点库';
    const changingEntry=Boolean(replacement && nodeById(replacement.id)?.data.type==='input');
    const variables=variableDraft();
    put('workflow-canvas-contract',NodeUI.flowName(showingRun()?NodeUI.isVariable(shownGraph()):variables));
    const alternate=palette.querySelector('[data-workflow-other-contract]');
    alternate.hidden=Boolean(context || replacement || !workflowCatalog);
    alternate.textContent=variables?'打开预测分析模板':'打开通用变量草稿';
    alternate.onclick=()=>switchCanvasContract(!variables);
    let count=0, mismatch=false;
    const recommendedGroup=palette.querySelector('[data-workflow-recommended]');
    const field=source && NodeUI.edgeField(source,{output:selectingPort.port});
    const actual=source && variables && NodeUI.outputs(source,true)[field];
    const typeLabel=NodeUI.types[actual] || actual;
    for(const [group,buttons] of libraryGroups) {
      for(const [index,button] of buttons.entries()) {
        const kind=button.dataset.nodeType, spec=workflowCatalog?.nodes[kind];
        const label=variables && kind==='tool'?'只读工具':button.dataset.label;
        button.querySelector('span:not(.workflow-node-glyph)').textContent=label;
        mismatch ||= Boolean(workflowCatalog && !spec);
        const separate = !variables && NodeUI.variableTypes.includes(kind);
        const analysisOnly=variables && spec && !spec.variables;
        const automaticReply=kind==='answer' && NodeUI.entryKind(NodeUI.startConfig(graph))!=='manual';
        const base=kind==='input' ? !graph.nodes.some(node=>node.data.type==='input') : variables ? spec?.variables : true;
        const bridge={id:'',data:{type:kind,config:insertion && variables?NodeUI.defaults(kind):{}}};
        const fits=!insertion || insertionOptions(bridge,insertion,variables).length;
        const allowed=replacement?Boolean(!changingEntry && base && spec && !separate && !automaticReply && kind!==nodeById(replacement.id)?.data.type):
          Boolean(graph.nodes.length<24 && (!source || graph.edges.length<64) && base && spec && fits && !automaticReply &&
            (!source || compatible(source,kind,selectingPort.port,variables)));
        button.hidden=!workflowCatalog || !GraphEdit.matches(query,kind,label,spec) || Boolean((source || replacement) && !allowed && !query);
        button.disabled=!allowed;
        const badge=button.querySelector('small');
        const inputLabel={request:'预测任务',context:'已校验的预测与事实',analysis:'主分析或汇总结果',report:'已生成的分析报告'}[spec?.input];
        const reason=!spec?'版本不一致':kind==='input'&&!base?'入口已存在':
          analysisOnly?`分析流程 · 需要${inputLabel || '预测分析上游数据'}`:automaticReply?'需要手动入口':
          graph.nodes.length>=24?'达到节点上限':source && graph.edges.length>=64?'达到连线上限':'端口不兼容';
        const attachment=['file','file_list'].includes(actual), file=kind==='document' && attachment;
        const textTarget=actual==='text' && ['llm','template','answer'].includes(kind);
        const recommended=allowed && actual && !insertion && (file || !attachment && kind!=='document' &&
          (kind==='output' || textTarget || NodeUI.sourceTypes[kind]===actual && actual!=='any'));
        // Keep one button per node type so the tab order, shortcuts and
        // displayed order agree, including after cancelling a port choice.
        if(recommended && button.parentElement!==recommendedGroup)recommendedGroup.append(button);
        if(!recommended && button.parentElement!==group){
          group.insertBefore(button,buttons.slice(index+1).find(other=>other.parentElement===group) || null);
        }
        button.toggleAttribute('data-recommended',Boolean(recommended));
        badge.hidden=allowed&&!separate&&!recommended;
        badge.textContent=recommended?(file?'绑定':'可用')+typeLabel:allowed?'通用变量流程':reason;
        button.toggleAttribute('data-analysis-only',Boolean(analysisOnly));
        const variable=(variables && !analysisOnly) || separate;
        const detail=(variable && spec?.variable_detail) || spec?.detail;
        const usage=variable?'通用变量流程':'预测分析流程';
        const link=!allowed?reason:separate?'打开变量草稿，保留当前画布':insertion?'可接入这条连线':
          recommended?(file?'自动绑定':'可引用')+' '+field+'（'+typeLabel+'）'+(file?'':'，请配置变量'):
          context && variables?'先连接执行顺序，再设置输入':!variable && inputLabel?'需要'+inputLabel:'';
        button.title=[usage,detail,link].filter(Boolean).join(' · ');
        button.setAttribute('aria-description',button.title);
        if(query && detail)button.dataset.purpose=detail;
        else delete button.dataset.purpose;
        if(!button.hidden)count++;
      }
      group.hidden=!group.querySelector('[data-node-type]:not([hidden])');
    }
    recommendedGroup.hidden=!recommendedGroup.querySelector('[data-node-type]:not([hidden])');
    if(!recommendedGroup.hidden)recommendedGroup.querySelector('h4').textContent=
      '匹配'+typeLabel+(['file','file_list'].includes(actual)?' · 自动绑定':' · 添加后配置变量');
    const triggerGroup=palette.querySelector('[data-workflow-trigger-group]');
    triggerGroup.replaceChildren();
    triggerGroup.hidden=Boolean(source || replacement && !changingEntry || !workflowCatalog?.triggers);
    if(!triggerGroup.hidden) {
      const matches=Object.entries(workflowCatalog.triggers).filter(([kind,trigger])=>GraphEdit.matches(query,kind,trigger.label,trigger));
      triggerGroup.hidden=!matches.length;
      if(matches.length)text(triggerGroup,'h4','自动触发器');
      const entry=nodeById(replacement?.id);
      const entryKind=NodeUI.entryKind(entry?.data.config);
      if(changingEntry && entryKind!=='manual' && GraphEdit.matches(query,'input','用户输入')) {
        triggerGroup.append(makeButton('用户输入',()=>changeEntry('manual')));
        triggerGroup.hidden=false;
        count++;
      }
      for(const [kind,trigger] of matches) {
        const row=text(triggerGroup,'div','','workflow-trigger-status');
        const canChoose=variables && (changingEntry ? entryKind!==kind : !graph.nodes.some(node=>node.data.type==='input'));
        if(trigger.available && canChoose) {
          row.append(makeButton(trigger.label,()=>changeEntry(kind)));
          text(row,'small',trigger.reason);
        } else {
          text(row,'strong',trigger.label);
          text(row,'small',trigger.available?'在变量流程的唯一入口中配置':('暂不可用 · '+trigger.reason));
        }
        count++;
      }
    }
    const note=palette.querySelector('[role=status]');
    const outlet=source && NodeUI.ports(source,variables).find(port=>port.id===selectingPort.port);
    const location=insertion ? source.data.label+' → '+nodeById(insertion.target)?.data.label :
      [source?.data.label,outlet?.label].filter(Boolean).join(' · ');
    palette.querySelector('[data-catalog-retry]').hidden=catalogLoading || !(catalogFailed || mismatch);
    note.textContent=catalogLoading?'正在读取节点目录…':catalogFailed?'节点目录读取失败，可重试。':
      mismatch?'控制台前后端版本不一致。更新后端后重新读取目录。':changingEntry?
      `每条流程只使用一个入口。当前入口连接 ${graph.edges.filter(edge=>edge.source===replacement.id || edge.target===replacement.id).length} 条线。`:
      replacement?(count?'选择新的节点类型':'没有匹配的节点'):
      graph.nodes.length>=24 ? '已达到 24 个节点的上限' : source && graph.edges.length>=64 ? '已达到 64 条连线的上限' :
      source ? (count ? location : '没有匹配的兼容节点，请调整搜索') :
      !count ? '没有匹配的节点，试试其他关键词' : variables ? '' : '选择通用变量节点可打开对应草稿。';
  }
  function loadWorkflowCatalog() {
    if(catalogLoading)return catalogLoading;
    catalogLoading=(async()=>{
      try {
        const data=await window.ToolsCenter.loadWorkflowCatalog();
        if(!data?.nodes || !Array.isArray(data.system?.nodes))throw Error('节点目录格式无效');
        workflowCatalog=data;systemTemplate=data.system;catalogFailed=false;
        if(graph.mode==='system' && !dirty){
          graph=savedGraph=defaultGraph();
          scheduleFirstFit();
        }
        renderCanvas();renderInspector();
      } catch(error) {
        catalogFailed=true;setMessage('节点目录读取失败 · '+error.message);
      } finally {
        catalogLoading=false;refreshLibrary();
      }
    })();
    refreshLibrary();
    return catalogLoading;
  }
  async function runWorkflow() {
    if(!canvasVisible() || showingRun())return;
    canvasUI?.flush();
    const trigger=NodeUI.entryKind(NodeUI.startConfig(graph));
    if(trigger!=='manual'){openTrigger(trigger);return;}
    if(!await checkWorkflow({requireClean:true}))return;
    if(!graph.nodes.length){setMessage('先添加节点并连接到输出节点');openLibrary();return;}
    if(!variableDraft()){openPredictionInput(true);return;}
    if(!NodeUI.isVariable(graph)){setMessage('请先添加用户输入节点');openLibrary();return;}
    runVariableCanvas();
  }
  async function openTrigger(kind) {
    if(showingRun() || !canvasVisible())return;
    if(!definition || definition.mode!=='custom' || dirty || nodeDrafts.size) {
      setMessage('请先保存当前流程版本，再管理触发入口。');return;
    }
    const flow=definition, scope=AnalysisMode.capture(), path='workflows/definitions/'+encodeURIComponent(flow.id)+'/'+kind;
    const dialog=document.createElement('dialog');
    dialog.className='plugin-dialog workflow-run-dialog';
    dialog.setAttribute('data-workflow-'+kind,'');
    text(dialog,'h3',NodeUI.entryNames[kind]+'设置');
    const details=text(dialog,'div',''), status=text(dialog,'p','正在读取触发状态…','hint');
    status.setAttribute('role','status');
    const actions=text(dialog,'div','','actions');
    actions.append(makeButton('关闭',()=>dialog.close()));
    const isCurrent=()=>dialog.open && AnalysisMode.current(scope) && definition?.id===flow.id && definition?.revision===flow.revision;
    const entry=NodeUI.startConfig(flow.graph)?.[kind];
    const tested=new Map();
    const signed=kind!=='schedule', github=kind==='integration';
    const currentEvent=github && entry?(entry.event || 'push'):null;
    let testInput;
    if(signed && entry) {
      const label=text(dialog,'label','测试事件 JSON');
      testInput=text(label,'textarea','');
      testInput.rows=5;
      let sample={message:'',parameters:{}};
      if(github) {
        const repository={id:1,full_name:entry.repository};
        sample=currentEvent==='release'?
          {repository,action:'published',release:{id:1,tag_name:'v1.0.0',name:'发布样例',draft:false,prerelease:false,published_at:new Date().toISOString()}}:
          {repository,ref:'refs/heads/'+(entry.branch||'main'),before:'0'.repeat(40),after:'1'.repeat(40),created:false,deleted:false,forced:false};
      }
      testInput.value=JSON.stringify(sample,null,2);
      dialog.insertBefore(label,actions);
    }
    const show=data=>{
      if(!isCurrent())return;
      const formatted=value=>value?scheduleTimestamp.format(new Date(value))+' 北京时间':null;
      const descriptions={submitted:'已提交',missed:'已错过',failed:'触发失败'};
      details.replaceChildren(terms([
        ['当前版本入口',NodeUI.entryNames[NodeUI.entryKind(NodeUI.startConfig(flow.graph))]],
        ['当前版本仓库',github && entry?.repository!==data.repository?entry?.repository:null],
        ['当前版本事件',currentEvent!==data.event?NodeUI.githubEvents[currentEvent]:null],
        ['当前版本计划',!signed && entry?`每日 ${entry.time} · ${entry.timezone}`:null],
        ['状态',data.enabled?'已启用':'已停用'],['启用版本',data.enabled?data.revision?.slice(0,10):null],
        ['回调地址',data.path?new URL(data.path,location.origin).href:null],
        ['订阅仓库',data.repository],['订阅事件',NodeUI.githubEvents[data.event]],
        ['订阅分支',data.event==='push'?(data.branch||'所有分支'):null],
        ['预发布',data.event==='release'?(data.include_prereleases?'包含':'仅正式版本'):null],
        ['GitHub 投递',github&&data.enabled?(data.verified_at?'已收到 '+formatted(data.verified_at):'等待 GitHub 投递'):null],
        ['下一次执行',formatted(data.next_at)],['最近触发',formatted(data.last_at)],
        ['最近结果',descriptions[data.last_status]],['失败原因',data.last_error]
      ]));
      if(data.secret) {
        const label=text(details,'label','签名密钥（仅本次显示）');
        const secret=document.createElement('input');
        secret.readOnly=true;secret.value=data.secret;secret.dataset.webhookSecret='';label.append(secret);
      }
      for(const button of actions.querySelectorAll('[data-schedule-action]'))button.remove();
      const action=(label,handler)=>{
        const button=makeButton(label,async()=>{
          if(!isCurrent())return;
          for(const item of actions.querySelectorAll('[data-schedule-action]'))item.disabled=true;
          status.textContent='';
          try {await handler();}
          catch(error) {
            if(isCurrent()) {
              status.textContent=error.message;
              for(const item of actions.querySelectorAll('[data-schedule-action]'))item.disabled=false;
            }
          }
        });
        button.dataset.scheduleAction='';actions.prepend(button);
      };
      const set=async enabled=>show(await api(path,'PUT',{enabled,revision:flow.revision},undefined,scope));
      if(data.enabled)action('停用',()=>set(false));
      if(entry && (!data.enabled || data.revision!==flow.revision))action('启用当前版本',()=>set(true));
      if(signed && data.path)action('轮换密钥',async()=>show(await api(path+'/rotate','POST',{revision:flow.revision},undefined,scope)));
      if(github && data.enabled)action('刷新订阅状态',async()=>show(await api(path,'GET',undefined,undefined,scope)));
      if(data.last_task)action('查看最近运行',async()=>{
        dialog.close();await openRecordedRun(flow.id,data.last_task);
      });
      if(entry)action('测试触发',async()=>{
        const payload=signed?JSON.parse(testInput.value):undefined, signature=JSON.stringify(payload);
        const key=tested.get(signature)||crypto.randomUUID();
        tested.set(signature,key);
        const body={key,revision:flow.revision,payload};
        const task=await api(path+'/test','POST',body,undefined,scope);
        if(isCurrent()){dialog.close();await openRecordedRun(flow.id,task.id);}
      });
      status.textContent='';
    };
    dialog.onclose=()=>dialog.remove();
    document.body.append(dialog);dialog.showModal();
    try {show(await api(path,'GET',undefined,undefined,scope));}
    catch(error){if(isCurrent())status.textContent=error.message;}
  }
  function workflowControls() {
    const toolbar=focus.querySelector('.desktop-flow-toolbar-actions');
    text(toolbar.parentElement.querySelector('.desktop-flow-toolbar-status'),'span','','hint').id='workflow-canvas-contract';
    for (const [key,label] of [['edit','编辑'],['debug','调试'],['run','运行记录']]) {
      const button=makeButton(label,()=>{
        if(key==='run'){chooseRun();return;}
        clearArchive();workSurface=key;restoreEditorView();
        if(!nodeById(selected)) selected=graph.nodes[0]?.id||'';
        deriveRuntime(task);updateWorkspaceTabs();renderCanvas();renderInspector();persistUI();loadLastRun();
      });
      button.dataset.workflowSurface=key;toolbar.insertBefore(button,toolbar.querySelector('[data-workflow-action]'));
    }
    const copy=makeButton('复制系统模板',()=>{
      replaceGraph(customCopy(defaultGraph()),'模板副本可编辑并执行，可撤销');
    });
    copy.dataset.workflowAction='copy';
    const draftButton=(name,action)=>{
      const button=makeButton(name,()=>{if(!showingRun() && canvasVisible())action();});
      button.dataset.workflowAction='draft';
      return button;
    };
    const library=draftButton('自定义流程',workflowLibrary);library.className='workflow-library-action';
    const saveToChat=draftButton('保存为可选流程',()=>window.WorkflowChat?.saveCanvas(canvasSnapshot()));
    saveToChat.className='workflow-library-action';
    const backToDirectory=makeButton('返回流程列表',()=>window.WorkflowChat?.showDirectory());
    backToDirectory.className='workflow-library-action';
    const validate=()=>checkWorkflow({show:true}), indicator=$('desktop-workflow-validation');
    toolbar.prepend(draftButton('校验流程',validate),draftButton('校验计划',previewWorkflow),copy,library,saveToChat,backToDirectory);
    indicator.dataset.workflowAction='draft';
    indicator.onclick=validate;
    indicator.setAttribute('role','button');indicator.tabIndex=0;
    indicator.onkeydown=event=>{if(['Enter',' '].includes(event.key)){event.preventDefault();validate();}};
    const run=draftButton('运行流程',runWorkflow);run.className='workflow-run-primary';toolbar.prepend(run);
    const palette=focus.querySelector('.desktop-flow-palette'), search=document.createElement('input');
    const pickerHeading=document.createElement('div');pickerHeading.className='workflow-picker-heading';
    const title=palette.querySelector('.eyebrow');
    title.replaceWith(pickerHeading);
    search.type='search';search.placeholder='搜索节点';search.setAttribute('aria-label','搜索节点库');
    pickerHeading.append(title,search);
    const hint=text(pickerHeading,'p','','hint');hint.setAttribute('role','status');
    const retry=makeButton('重新读取节点目录',loadWorkflowCatalog);
    retry.dataset.catalogRetry='';retry.hidden=true;pickerHeading.append(retry);
    const alternate=makeButton('打开预测分析模板');
    alternate.dataset.workflowOtherContract='';alternate.hidden=true;pickerHeading.append(alternate);
    const recommended=text(palette,'section','');
    recommended.dataset.workflowRecommended='';recommended.hidden=true;text(recommended,'h4','');
    libraryGroups.clear();
    for(const [label,,types] of NodeUI.groups) {
      const group=document.createElement('section');
      text(group,'h4',label);
      for(const [kind,name] of types) {
        const item=makeButton('',()=>pickNode(kind));item.dataset.nodeType=kind;item.dataset.label=name;
        item.append(NodeUI.icon(kind));text(item,'span',name);text(item,'small','不可用');
        group.append(item);
      }
      libraryGroups.set(group,[...group.querySelectorAll('[data-node-type]')]);
      palette.append(group);
    }
    const triggers=document.createElement('section');
    triggers.dataset.workflowTriggerGroup='';triggers.hidden=true;
    palette.append(triggers);
    search.oninput=()=>{refreshLibrary();palette.scrollTop=0;};
    palette.onkeydown=event=>{
      if(event.key==='Escape') {
        if(selectingPort || replacement)closeNodePicker(true);
        else {showCanvasPanel('library',false);$('workflow-library-toggle').focus();}
        return;
      }
      if(!['ArrowDown','ArrowUp','Enter'].includes(event.key))return;
      const rows=[...palette.querySelectorAll('[data-node-type]:not([hidden]):not(:disabled),[data-workflow-trigger-group]:not([hidden]) button:not(:disabled)')];
      if(!rows.length)return;
      if(event.key==='Enter') {
        if(event.target===search){event.preventDefault();rows[0].click();}
        return;
      }
      const index=rows.indexOf(event.target), delta=event.key==='ArrowDown'?1:-1;
      event.preventDefault();rows[(index<0?(delta>0?0:rows.length-1):(index+delta+rows.length)%rows.length)].focus();
    };
    layoutWorkspace(toolbar,palette);
    updateWorkspaceTabs();
    loadWorkflowCatalog();
  }

  function saveCanvasViewport() {
    hasViewport = true;
    write(canvasKey('canvas-pan'), canvasPan);
    write(canvasKey('canvas-zoom'), canvasZoom);
  }

  function applyCanvasViewport() {
    const canvas = $('desktop-workflow-canvas');
    if (!canvas) return;
    const {x, y} = canvasPan;
    $('desktop-workflow-surface').style.transform = `translate(${x}px, ${y}px) scale(${canvasZoom})`;
    $('desktop-workflow-edge-paths').setAttribute('transform', `translate(${x} ${y}) scale(${canvasZoom})`);
    const scaledSpacing = GRID_SPACING * canvasZoom;
    // Keep every second, fourth, etc. grid line at very small scales so the visible dots stay aligned.
    const spacing = scaledSpacing * 2 ** Math.max(0, Math.ceil(Math.log2(8 / scaledSpacing)));
    canvas.style.setProperty('--desktop-grid-spacing', `${spacing}px`);
    canvas.style.setProperty('--desktop-grid-dot', `${Math.max(.55, .7 * canvasZoom)}px`);
    canvas.style.setProperty('--desktop-grid-x', `${x % spacing - spacing / 2}px`);
    canvas.style.setProperty('--desktop-grid-y', `${y % spacing - spacing / 2}px`);
    canvas.style.setProperty('--workflow-port-size',Math.min(38,24/canvasZoom)+'px');
    put('desktop-workflow-zoom', canvasZoom < .01 ? '<1%' : `${Math.round(canvasZoom * 100)}%`);
    positionEdgeInsertButtons($('desktop-workflow-edge-paths'));
    canvasUI?.sync();
  }

  const fittedViews=new WeakMap();
  function scheduleFirstFit() {
    // A catalogue or hash navigation may have loaded the template while the
    // board was hidden. Measure only after the destination becomes visible.
    if(hasViewport || !graph.nodes.length || showingRun())return;
    const source=graph;
    requestAnimationFrame(()=>{
      if(source===graph && !hasViewport && !showingRun() && canvasVisible())fitCanvas();
    });
  }
  function keepCardVisible(id) {
    // A click can precede the first frame scheduled by useDefinition.
    // Fit the revision before a selection-induced pan becomes its saved view.
    // An upgraded copy is dirty before the first frame, even without a user edit.
    if(!hasViewport && (definition || graph.mode==='system') && !showingRun() && desktop.matches){
      fitCanvas();return;
    }
    const card=nodeElement(id)?.getBoundingClientRect();
    const board=$('desktop-workflow-canvas')?.getBoundingClientRect();
    if(!card || !board?.width)return;
    const palette=focus.querySelector('.desktop-flow-palette').getBoundingClientRect();
    const rail=focus.querySelector('.workflow-canvas-rail').getBoundingClientRect();
    const inspector=$('desktop-workflow-inspector').getBoundingClientRect();
    const composer=$('analysis-composer').getBoundingClientRect();
    // The inspector width depends on the node. Honour an explicit whole-graph
    // fit until the graph changes or the user pans/zooms (new pan object).
    const fit=fittedViews.get(shownGraph());
    if(fit?.pan===canvasPan && desktop.matches){
      const left=Math.max(board.left,rail.right,palette.right)-board.left;
      const right=Math.min(board.right,inspector.width?inspector.left:board.right)-board.left;
      if(left>fit.left || right<fit.right)fitCanvas();
      return;
    }
    const left=Math.max(board.left,rail.right,palette.right)+24;
    const top=Math.max(board.top,focus.querySelector('.desktop-flow-toolbar').getBoundingClientRect().bottom)+20;
    const right=Math.min(inspector.width?inspector.left:board.right,board.right)-24;
    if(right-left<Math.min(card.width,150))return;
    const bottom=Math.min(composer.top>top+100?composer.top:board.bottom,board.bottom)-20;
    const shift=(a,b,min,max)=>b-a>=max-min?min-a:Math.max(min-a,Math.min(0,max-b));
    const dx=shift(card.left,card.right,left,right), dy=shift(card.top,card.bottom,top,bottom);
    if(Math.abs(dx)<1 && Math.abs(dy)<1)return;
    canvasPan={x:canvasPan.x+dx,y:canvasPan.y+dy};
    applyCanvasViewport();saveCanvasViewport();
  }
  function fitCanvas(reference) {
    const canvas = $('desktop-workflow-canvas');
    const view=typeof reference==='string'?nodeById(reference):null;
    const {nodes,canvas:details}=view?{nodes:[view]}:shownGraph();
    const markers=[...(details?.notes || []),...(details?.comments || [])];
    if (!canvas.clientWidth || !canvas.clientHeight || !(nodes.length || markers.length)) return;
    if(measureWhenVisible)renderEdges(true);
    let left = Infinity, top = Infinity, right = -Infinity, bottom = -Infinity;
    for (const node of nodes) {
      const {x, y} = node.position, element = nodeElement(node.id);
      left = Math.min(left, x);
      top = Math.min(top, y);
      right = Math.max(right, x + (element?.offsetWidth || 208));
      bottom = Math.max(bottom, y + (element?.offsetHeight || 126));
    }
    for(const {x,y,width=28,height=28} of markers){
      left=Math.min(left,x);top=Math.min(top,y);right=Math.max(right,x+width);bottom=Math.max(bottom,y+height);
    }
    const rect = canvas.getBoundingClientRect();
    const inspectorLeft = $('desktop-workflow-inspector').getBoundingClientRect().left - rect.left;
    const toolbarBottom = focus.querySelector('.desktop-flow-toolbar').getBoundingClientRect().bottom - rect.top;
    const composerTop = $('analysis-composer').getBoundingClientRect().top - rect.top;
    const palette=focus.querySelector('.desktop-flow-palette').getBoundingClientRect();
    const rail=focus.querySelector('.workflow-canvas-rail').getBoundingClientRect();
    const viewLeft = Math.max(20,Math.max(desktop.matches?palette.right:0,rail.right)-rect.left+12);
    const viewTop = Math.max(20, toolbarBottom + 16);
    const viewRight = desktop.matches && inspectorLeft > 120 ? inspectorLeft - 16 : canvas.clientWidth - 20;
    const viewBottom = composerTop > viewTop + 100 ? composerTop - 16 : canvas.clientHeight - 20;
    if(!view && shownGraph().edges.length){
      const lines=$('desktop-workflow-edge-paths').getBBox();
      if(lines.width || lines.height){
        left=Math.min(left,lines.x-6);right=Math.max(right,lines.x+lines.width+6);
        top=Math.min(top,lines.y-6);bottom=Math.max(bottom,lines.y+lines.height+6);
      }
    }
    const width = right - left, height = bottom - top;
    canvasZoom = Math.min(1, (viewRight - viewLeft) / width, (viewBottom - viewTop) / height);
    if (!(canvasZoom > 0)) canvasZoom = Math.min(1, canvas.clientWidth / width, canvas.clientHeight / height);
    canvasPan = {
      x: (viewLeft + viewRight) / 2 - (left + width / 2) * canvasZoom,
      y: (viewTop + viewBottom) / 2 - (top + height / 2) * canvasZoom
    };
    if(!view)fittedViews.set(shownGraph(),{pan:canvasPan,
      left:Math.max(rect.left,rail.right,palette.right)-rect.left,
      right:inspectorLeft>120?inspectorLeft:rect.width});
    applyCanvasViewport();
    saveCanvasViewport();
  }

  function worldPoint({x, y}) {
    return {x: (x - canvasPan.x) / canvasZoom, y: (y - canvasPan.y) / canvasZoom};
  }

  function canvasPoint(canvas, event) {
    const rect = canvas.getBoundingClientRect();
    return {x: event.clientX - rect.left, y: event.clientY - rect.top};
  }

  function canvasZoomBy(factor, point) {
    const canvas = $('desktop-workflow-canvas');
    const anchor = point ?? {x: canvas.clientWidth / 2, y: canvas.clientHeight / 2};
    const world = worldPoint(anchor);
    canvasZoom = Math.max(Math.min(.05, canvasZoom), Math.min(1.6, canvasZoom * factor));
    canvasPan = {x: anchor.x - world.x * canvasZoom, y: anchor.y - world.y * canvasZoom};
    applyCanvasViewport();
    saveCanvasViewport();
  }

  function installCanvasInteractions() {
    const canvas = $('desktop-workflow-canvas');
    installEdgeDragging(canvas);
    const edgeSpeed = (position, size) => {
      const margin = 36;
      if (position < margin) return Math.min(1, (margin - position) / margin) * 14;
      if (position > size - margin) return -Math.min(1, (position - size + margin) / margin) * 14;
      return 0;
    };
    const updateDrag = () => {
      if(graph!==canvasDrag.source || showingRun())return;
      const {ids,position,origin}=canvasDrag;
      const world = worldPoint(position);
      canvasDrag.preview=shiftedPositions(ids,world.x-origin.x,world.y-origin.y);
      for(const [id,point] of canvasDrag.preview)drawNodePosition(nodeElement(id),point);
      renderEdges(canvasDrag.preview);
    };
    const panAtEdge = timestamp => {
      canvasDrag.frame = null;
      const {position, lastFrame} = canvasDrag;
      const step = lastFrame === null ? 1 : Math.min(2, (timestamp - lastFrame) / (1000 / 60));
      canvasDrag.lastFrame = timestamp;
      const width = canvas.clientWidth, height = canvas.clientHeight;
      if (!width || !height) return;
      const x = edgeSpeed(position.x, width), y = edgeSpeed(position.y, height);
      if (!x && !y) {
        canvasDrag.lastFrame = null;
        return;
      }
      canvasPan = {x: canvasPan.x + x * step, y: canvasPan.y + y * step};
      applyCanvasViewport();
      updateDrag();
      canvasDrag.frame = requestAnimationFrame(panAtEdge);
    };
    canvas.addEventListener('pointerdown', event => {
      const forcePan=canvasUI?.panning();
      if(event.button!==0 || canvasDrag || edgeDrag || event.target.closest('.canvas-note-tools,.canvas-context-menu,.canvas-comment-panel') ||
          !forcePan && event.target.closest('[data-edge-id],[data-edge-hit],[data-edge-insert],button,.canvas-note') ||
          forcePan && event.target.closest('textarea,input,select,button'))return;
      const element = !forcePan && event.target.closest('.desktop-flow-node');
      if (element && showingRun()) {selectNode(element.dataset.workflowNode,true);return;}
      const node = element && nodeById(element.dataset.workflowNode);
      const start = canvasPoint(canvas, event);
      const clearOnClick=!node&&!forcePan&&!showingRun();
      const box=clearOnClick&&(event.shiftKey||canvasUI?.boxSelecting());
      canvasDrag = {pointerId:event.pointerId,id:node?.id,box,clearOnClick,start,pan:canvasPan,preview:null,frame:null,lastFrame:null};
      if (node) {
        canvasDrag.source=graph;
        canvasDrag.origin=worldPoint(start);
        canvasDrag.ids=selectionFor(node.id);
      } else canvas.classList.add(box?'selecting-box':'panning');
      canvas.focus({preventScroll:true});
      canvas.setPointerCapture(event.pointerId);
      event.preventDefault();
    });
    canvas.addEventListener('pointermove', event => {
      if (event.pointerId !== canvasDrag?.pointerId) return;
      const position = canvasPoint(canvas, event), {id, start, pan} = canvasDrag;
      const dx = position.x - start.x, dy = position.y - start.y;
      if(canvasDrag.box){canvasUI?.marquee(start,position);return;}
      if (!id) {
        if(!canvasDrag.moved && Math.hypot(dx,dy)<3)return;
        canvasDrag.moved=true;
        canvasPan = {x: pan.x + dx, y: pan.y + dy};
        applyCanvasViewport();
        return;
      }
      if (!canvasDrag.preview && Math.hypot(dx, dy) < 3) return;
      canvasDrag.position = position;
      nodeElement(id)?.classList.add('dragging');
      updateDrag();
      if (canvasDrag.frame === null) canvasDrag.frame = requestAnimationFrame(panAtEdge);
    });
    const finish = event => {
      if (event.pointerId !== canvasDrag?.pointerId) return;
      const {id, box, clearOnClick, start, moved, preview, frame, source} = canvasDrag;
      canvasDrag = null;
      if (frame !== null) cancelAnimationFrame(frame);
      canvas.classList.remove('panning','selecting-box');
      if(box)canvasUI?.marquee(start,event.type==='pointerup'?canvasPoint(canvas,event):start,true);
      else if(moved)canvasUI?.ignoreClick();
      else if(clearOnClick && event.type==='pointerup')canvasUI?.clearSelection();
      if (id && event.type === 'pointerup' && graph===source && !showingRun()) {
        if (preview) moveNodes(id, preview);
        else selectNode(id, true);
      } else if (id && preview) renderCanvas();
      saveCanvasViewport();
    };
    for (const event of ['pointerup', 'pointercancel', 'lostpointercapture']) canvas.addEventListener(event, finish);
    canvas.addEventListener('wheel', event => {
      if (!event.deltaY) return;
      event.preventDefault();
      if (!canvasDrag && !edgeDrag) canvasZoomBy(event.deltaY < 0 ? 1.12 : 1 / 1.12, canvasPoint(canvas, event));
    }, {passive: false});
  }
  function moveComposer(inCanvas) {
    const dock = $('analysis-composer');
    if (!dock || !focus) return;
    if (!composerParent) composerParent = {parent: dock.parentElement, next: dock.nextSibling};
    if (inCanvas && dock.parentElement !== focus) { focus.append(dock); dock.classList.add('desktop-canvas-composer'); }
    if (!inCanvas && dock.parentElement === focus) { composerParent.parent.insertBefore(dock, composerParent.next && composerParent.next.parentElement === composerParent.parent ? composerParent.next : null); dock.classList.remove('desktop-canvas-composer'); }
  }
  function closeDialogs() {
    ++recordRequest;
    invalidateEditorRequests();
    const dialogs='dialog[open]:is(.workflow-run-dialog,.workflow-llm-prompt-preview,.workflow-knowledge-dialog,'+
      '.workflow-repeat-dialog,.report-page-preview,.workflow-mail-dialog,.workflow-chat-dialog[aria-label="分析报告"])';
    for(const dialog of document.querySelectorAll(dialogs))dialog.close();
    if(CSS.supports('selector(:popover-open)')){
      for(const popup of focus?.querySelectorAll(':popover-open') || [])popup.hidePopover();
    }
    runtimeStamp=null;
  }
  function resumeWorkspace() {
    if (!focus || !workspaceLoaded || !canvasVisible()) return;
    const key=canvasKey('submitted-run'), queued=read(key);
    if (queued) {
      write(key,null);
      clearArchive(); enterRunSurface(); archivedId=queued.id; debugNode=null;
      selected=queued.nodeId || selected;
      inspectorOpen=true; inspectorTab='runtime';
      persistUI();
    }
    setMessage(message || '选择节点查看详情。');
    updateWorkspaceTabs();renderInspector();
    scheduleFirstFit();
    if(!archived || isActiveRun(archived))scheduleArchive(0);
    if(inspectorTab==='runtime'&&!showingRun())loadLastRun();
    if (debugNode && workSurface === 'debug' && !debugDialog?.open) {
      const node = nodeById(debugNode);
      if (node) openDebug(node);
    }
  }

  function setMode(value, options) {
    const target = value === 'focus' ? professional : value === 'legacy' ? 'legacy' : 'standard';
    if (AnalysisMode.active() === professional && target !== professional) {
      canvasUI?.reset();
      persistDraft(); persistUI(); clearTimeout(archiveTimer);clearTimeout(lastRunTimer);
      closeNodePicker();
      ++lastRunRequest;++recordRequest;
      if(lastRun)lastRun.pending=false;
    }
    mode = value;
    for (const node of modeSwitch?.children || []) node.setAttribute('aria-pressed', String(node.dataset.desktopMode === mode));
    if (root && desktop.matches) {
      const canvas = mode === 'focus';
      document.body.classList.toggle('desktop-focus-view', canvas);
      document.body.classList.toggle('dify-professional-view', canvas);
      office.querySelector('.office-stage').inert = canvas;
      if (office.querySelector('.market-wall')) office.querySelector('.market-wall').inert = canvas;
      moveComposer(canvas);
      for (const button of root.querySelectorAll('[data-desktop-mode]')) button.setAttribute('aria-pressed', String(button.dataset.desktopMode === mode));
      window.AnalysisInput.resize();
      if (canvas) applyCanvasViewport();
    }
    if (workspaceLoaded && target !== 'legacy') AnalysisMode.write('active-mode', target, 'shared');
    const switching = window.Workbench?.switchMode(target, options);
    window.WorkflowChat?.syncView();
    window.ConsoleNavigation?.modeChanged();
    if (!options?.boot) resumeWorkspace();
    return switching;
  }
  function panel(value) { pane = value; if (!root) return; if (document.activeElement instanceof HTMLElement && !document.activeElement.closest('#report-inspector') && document.activeElement !== document.body) origin = document.activeElement; inspectorTitle.textContent = {input: '分析资料', progress: '工作进度', report: '报告与证据'}[pane]; }
  function returnFocus() { if (!root) return; const candidates = [origin, $('analysis-data-open'), $('desktop-data')]; candidates.find(target => target?.isConnected && target.getClientRects().length)?.focus(); }
  function historyPanel(open = $('analysis-composer').classList.contains('desktop-history-open')) { if (!root) return; const count = $('conversation-turns').childElementCount, expanded = Boolean(open && count); $('desktop-history').hidden = !count; put('desktop-history', `会话记录 · ${count} 轮`); $('desktop-history').setAttribute('aria-expanded', String(expanded)); $('analysis-composer').classList.toggle('desktop-history-open', expanded); }

  function update() {
    if (!root) return;
    const waiting = selectionFeedback?.state === 'loading';
    const retry = selectionFeedback?.retry;
    const input = inputState();
    const model = safeProfiles().find(item => item.enabled && item.id === AnalysisMode.model());
    const prediction = input.prediction;
    const until = input.deadline || 0;
    if (until !== expiresAt) {
      clearTimeout(expiry);
      expiresAt = until;
      if (until > Date.now()) expiry = setTimeout(() => { expiresAt = 0; update(); }, Math.min(until - Date.now() + 50, 2147483647));
    }
    const viewTask = window.Workbench?.result();
    const configPending = !viewTask && consoleConfigState === 'loading';
    const configFailed = !viewTask && consoleConfigState === 'failed';
    const state = viewTask?.status.state;
    const active = ['submitted', 'working'].includes(state);
    const result = viewTask?.artifacts?.[0]?.parts?.[0]?.data;
    const failed = state === 'failed', canceled = state === 'canceled';
    historyPanel();
    const outcome = active ? (state === 'submitted' ? '已提交，等待执行。' : '分析正在运行。')
      : failed ? '上一轮分析失败。' : canceled ? '上一轮任务已取消。'
      : result?.analysis?.status === 'degraded' ? '上一轮分析已降级，报告可查看。'
      : result ? '上一轮报告已生成。' : viewTask ? '本任务没有可读取的报告。' : '';
    let feedbackText = outcome || ordinaryModelIssue()?.message || (!model ? '先选择模型，或准备离线示例。' : input.detail || '请填写本轮分析资料。');
    if (active && disconnected) feedbackText = '进度读取中断，任务可能仍在运行。';
    if (configPending) feedbackText = '正在读取运行配置…';
    if (configFailed) feedbackText = '运行配置读取失败，请重试。';
    put('desktop-feedback-text', waiting ? '正在切换会话…' : selectionFeedback?.message || feedbackText);
    feedback.dataset.state = retry || failed || (active && disconnected) || ['invalid', 'expired'].includes(input.state) ? 'invalid' : active ? 'working' : 'normal';
    put('desktop-feedback-action', retry ? '重新读取会话' : active ? '查看进度' : failed ? '查看原因' : result ? '查看报告' : viewTask ? '查看结果' : configFailed ? '重新读取配置' : !model ? '选择模型' : '分析资料');
    $('desktop-feedback-action').disabled = waiting || configPending;
    $('desktop-feedback-action').onclick = retry || (viewTask ? openResult : configFailed ? () => refreshConsole().catch(error => notice(error.message, true)) : !model ? chooseModel : openData);
    $('desktop-sample').disabled = sampling || waiting || Boolean(retry);
    $('desktop-sample').hidden = Boolean(viewTask) || mode !== 'hall';
    if (!desktop.matches && mode !== 'focus') return;
    deriveRuntime(task);
    updateDefinitionVisual();
    put('desktop-title', definition?.name || (prediction?.subject ? `${prediction.subject} · 专业分析` : '专业分析工作流'));
    put('desktop-subtitle', failed ? '任务失败，画布保留真实失败节点和修正入口。' : active && disconnected ? '进度暂未更新，任务可能仍在服务端执行。' : active ? '正在读取真实任务事件，节点状态会随事件更新。' : '可编辑流程结构，提交时仍使用现有分析任务接口。');
    for (const id of ['desktop-model', 'desktop-data']) $(id).disabled = false;
    put('desktop-model-value', model?.name || '选择模型');
    $('desktop-model').dataset.state = model ? 'ready' : 'empty';
    $('desktop-model').title = model ? `工作台默认模型：${model.name}` : '先添加或选择一个默认模型。';
    put('desktop-data-value', input.label);
    $('desktop-data').dataset.state = input.state;
    $('desktop-data').title = input.detail;
    $('desktop-result').disabled = !viewTask;
    put('desktop-result-value', active ? '查看工作进度' : failed ? '查看失败原因' : canceled ? '查看已取消任务' : result ? '查看报告与证据' : '等待分析报告');
    $('desktop-result').dataset.state = failed ? 'invalid' : result ? 'ready' : active ? 'working' : 'empty';
    put('desktop-focus-title', prediction?.subject || '准备你的第一份分析');
    put('desktop-focus-copy', prediction ? input.detail : '导入上游预测，或填写标的与周期。画布会把真实任务链路映射为可核对的节点。');
    put('desktop-summary-model', model ? `${model.name}${model.provider === 'mock' ? ' · 离线模拟' : ''}` : '尚未选择默认模型');
    put('desktop-summary-prediction', prediction ? `${horizonText(prediction.horizon)} · ${prediction.synthetic ? '合成数据' : '上游声明数据'}` : '尚未提供预测');
    put('desktop-summary-facts', input.facts ? `${input.facts} 条来源声明` : '本轮未附新增事实');
    put('desktop-summary-mail', $('task-notify').checked ? '本轮启用邮件 · 仍需核对授权收件人' : '仅分析 · 本轮不发送邮件');
    renderCanvas();
    renderInspector();
  }

  function install() { if (!root) { root = document.createElement('section'); root.id = 'desktop-workflow'; root.setAttribute('aria-label', '分析流程'); root.innerHTML = `<div class="desktop-workflow-heading"><div><h1 id="desktop-title"></h1><p id="desktop-subtitle"></p></div></div><div class="desktop-workflow-actions"><button type="button" id="desktop-model"><span class="desktop-step">1 · 模型</span><strong id="desktop-model-value"></strong></button><button type="button" id="desktop-data"><span class="desktop-step">2 · 资料</span><strong id="desktop-data-value"></strong></button><button type="button" id="desktop-result"><span class="desktop-step">3 · 结果</span><strong id="desktop-result-value"></strong></button></div>`; focus = document.createElement('section'); focus.id = 'desktop-focus'; focus.setAttribute('aria-label', '可编辑分析工作流'); focus.innerHTML = `<div class="desktop-focus-intro"><p class="eyebrow">本轮分析工作流</p><h2 id="desktop-focus-title"></h2><p id="desktop-focus-copy"></p><div class="desktop-focus-actions"><button type="button" id="desktop-sample" class="btn">准备离线示例</button></div><p class="hint desktop-sample-note">离线示例会将默认模型设为 Mock 并填入 synthetic 资料，准备后仍需手动发送。</p></div><div class="desktop-flow-toolbar"><div class="desktop-flow-toolbar-status"><strong>可视化流程</strong><span id="desktop-workflow-message" role="status" aria-live="polite">选择节点查看详情。</span></div><div class="desktop-flow-toolbar-actions"><span id="desktop-workflow-validation"></span><button type="button" data-workflow-action="add">新增节点</button><button type="button" data-workflow-action="undo" id="desktop-workflow-undo">撤销</button><button type="button" data-workflow-action="save" id="desktop-workflow-save">保存流程</button><button type="button" data-workflow-action="restore">恢复默认</button><button type="button" data-workflow-action="import">导入</button><button type="button" data-workflow-action="export">导出</button><div class="desktop-flow-viewport-tools" role="group" aria-label="画布视图控制"><button type="button" data-viewport-action="zoom-out" aria-label="缩小画布">−</button><span id="desktop-workflow-zoom">72%</span><button type="button" data-viewport-action="zoom-in" aria-label="放大画布">+</button><button type="button" data-viewport-action="fit" aria-label="适配画布">适配</button></div><input id="desktop-workflow-file" type="file" accept="application/json,.json" hidden></div></div><div class="desktop-flow-layout"><div class="desktop-flow-canvas" id="desktop-workflow-canvas" role="application" aria-label="分析工作流画布"><svg id="desktop-workflow-edges" aria-label="工作流连线"><defs><marker id="desktop-flow-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M 0 0 L 10 5 L 0 10 z" fill="currentColor"/></marker></defs><g id="desktop-workflow-edge-paths"></g></svg><div class="desktop-flow-surface" id="desktop-workflow-surface"><div id="desktop-workflow-nodes"></div></div></div><aside class="desktop-flow-inspector" id="desktop-workflow-inspector" aria-label="节点详情"></aside></div><dl class="desktop-summary"><div><dt>分析模型</dt><dd id="desktop-summary-model"></dd></div><div><dt>预测周期</dt><dd id="desktop-summary-prediction"></dd></div><div><dt>客观事实</dt><dd id="desktop-summary-facts"></dd></div><div><dt>本轮通知</dt><dd id="desktop-summary-mail"></dd></div></dl>`; const intro = focus.querySelector('.desktop-focus-intro'); if (intro) intro.hidden = true; const summary = focus.querySelector('.desktop-summary'); if (summary) summary.hidden = true; feedback = document.createElement('div'); feedback.id = 'desktop-feedback'; feedback.innerHTML = '<span id="desktop-feedback-text" role="status" aria-live="polite"></span><button type="button" id="desktop-feedback-action"></button><button type="button" id="desktop-history" aria-controls="conversation-thread" aria-expanded="false" hidden></button>'; office.prepend(root, focus); if (!focus.querySelector('.desktop-flow-palette')) { const palette = document.createElement('aside'); palette.className = 'desktop-flow-palette'; palette.setAttribute('aria-label', '节点库'); const heading = document.createElement('p'); heading.className = 'eyebrow'; heading.textContent = '节点库'; palette.append(heading); focus.querySelector('.desktop-flow-layout')?.prepend(palette); } feedback.insertBefore($('desktop-sample'), feedback.lastElementChild); $('analysis-composer').prepend(feedback); $('desktop-data').onclick = openData; $('desktop-model').onclick = chooseModel; $('desktop-result').onclick = openResult; $('desktop-sample').onclick = sample; $('desktop-history').onclick = () => historyPanel(!$('analysis-composer').classList.contains('desktop-history-open')); root.querySelectorAll('[data-desktop-mode]').forEach(button => { button.onclick = () => setMode(button.dataset.desktopMode); }); focus.querySelectorAll('[data-workflow-action]').forEach(button => { button.onclick = () => ({add: addNode, undo, save: saveWorkflow, restore: restoreDefault, import: () => $('desktop-workflow-file').click(), export: exportWorkflow}[button.dataset.workflowAction])(); }); focus.querySelectorAll('[data-viewport-action]').forEach(button => { button.onclick = () => button.dataset.viewportAction === 'fit' ? fitCanvas() : canvasZoomBy(button.dataset.viewportAction === 'zoom-in' ? 1.15 : 1 / 1.15); }); installCanvasInteractions(); workflowControls(); $('desktop-workflow-file').addEventListener('change', importWorkflow); $('report-close').addEventListener('click', returnFocus); new MutationObserver(() => historyPanel()).observe($('conversation-turns'), {childList: true}); document.addEventListener('pointerdown', event => { if (desktop.matches && !event.target.closest?.('[data-desktop-mode]') && !$('analysis-composer').contains(event.target)) historyPanel(false); }); $('task-form').addEventListener('submit', () => historyPanel(false));  const toolbar = focus.querySelector('.desktop-flow-toolbar'); const resize = new ResizeObserver(() => { focus.style.setProperty('--desktop-flow-toolbar-height', toolbar.offsetHeight + 'px'); if (!desktop.matches) return; const height = root.offsetHeight + 'px'; if (office.style.getPropertyValue('--desktop-workflow-height') !== height) { office.style.setProperty('--desktop-workflow-height', height); document.documentElement.style.setProperty('--desktop-workflow-height', height); window.AnalysisInput.layout(); } renderEdges(); }); resize.observe(root); resize.observe(toolbar); window.addEventListener('pagehide', () => { if (workspaceLoaded) { persistDraft(); persistUI(); } }); } root.hidden = !desktop.matches; focus.hidden = false;
    if (!desktop.matches) {
      moveComposer(false);
      document.body.classList.remove('desktop-focus-view','dify-professional-view');
      office.querySelector('.office-stage').inert = false;
      office.querySelector('.market-wall')?.removeAttribute('inert');
      inspectorTitle.textContent = originalTitle;
    }
    document.body.classList.toggle('desktop-workbench',desktop.matches);
    setMode(mode); panel(pane); update();
  }
  desktop.addEventListener('change', install); new MutationObserver(update).observe(document.body, {attributes: true, attributeFilter: ['data-view']}); document.addEventListener('visibilitychange', () => { if (!document.hidden) update(); }); window.addEventListener('focus', update); install();
  function clearRuntime() {
    task = null; disconnected = false; runtime.taskId = null; runtime.events=[];
    runtime.states.clear(); runtime.details.clear(); update();
  }
  return {update, panel, setMode, restoreWorkspace, saveIdentityState, resumeWorkspace, closeDialogs, clearRuntime, historyOpen: historyPanel,
    focusReference, useDefinition, savedDefinition, canvasSnapshot, openRecordedRun, openTaskRun, fitCanvas, knowledgeScope, legacyDefinitions() {
      const current=read('workflow'), library=read('workflow-library') || [];
      return [...library, ...(current?.mode==='custom' ? [{label:'本机已保存流程', graph:current, key:'saved-canvas'}] : [])];
    },
    addBuiltinTool, applyWorkflowTool, variableDraft, useRenderer, ensureToolCatalog:()=>workflowCatalog || loadWorkflowCatalog(),
    checkWorkflow, showWorkflowIssues:showIssues, workflowPayload, acceptWorkflow,
    queueWorkflow:queueSubmittedRun, submissionPosition:()=>canvasKey('submitted-run'), explainError, mode: () => mode,
    modelCatalogChanged() { inspectedSettings=undefined;update();checkedGraph=null;scheduleValidation(); },
    observeProgressTask(value) { if (AnalysisMode.active() === professional && taskMode(value) === professional) { task=value;deriveRuntime(task); } },
    observe(value) { if (AnalysisMode.active() === professional && taskMode(value) === professional) task=value; update(); },
    event: applyEvent, connectionLost(value) { disconnected = value; update(); }, selectionState(value) { selectionFeedback = value; update(); }};

})();
