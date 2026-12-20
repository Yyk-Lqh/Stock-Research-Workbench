/* gstack browse. Use a fresh browser draft to check catalog version and insertion. */
window.checkWorkflowCatalog = async ({stale=false}={}) => {
  const wait=async (check,message)=>{
    for(let i=0;i<120;i++){
      const value=check();if(value)return value;
      await new Promise(resolve=>setTimeout(resolve,70));
    }
    throw Error(message);
  };
  const assert=(condition,message)=>{if(!condition)throw Error(message);};
  await wait(()=>window.DesktopWorkbench&&$('workflow-canvas-nav'),'Console did not initialize');
  DesktopWorkbench.setMode('focus');$('workflow-canvas-nav').click();
  await wait(()=>$('wfcat-new')&&!$('wfcat-new').closest('.workflow-catalog').hidden,'Directory did not open');
  $('wfcat-new').click();
  const entry=await wait(()=>$('workflow-canvas-empty')&&!$('workflow-canvas-empty').hidden&&$('workflow-canvas-empty'),'New canvas did not open');
  entry.click();
  const library=$('workflow-node-library');
  const status=()=>library.querySelector('[role=status]').textContent;
  const row=kind=>library.querySelector(`[data-node-type="${kind}"]`);
  const retry=library.querySelector('[data-catalog-retry]');
  await wait(()=>!row('input').hidden&&!row('input').disabled,'Catalog did not return the existing user input node');
  if(stale){
    assert(row('llm').disabled && row('llm').textContent.includes('版本不一致'),'Unregistered node was not marked as a version mismatch');
    assert(status().includes('前后端版本不一致')&&!retry.hidden,'Version mismatch should show retry');
    const original=window.fetch;
    try {
      window.fetch=(path,...args)=>path==='/api/workflows/catalog'?Promise.reject(Error('模拟断线')):original(path,...args);
      retry.click();await wait(()=>status().includes('读取失败')&&!retry.hidden,'Network failure should offer retry');
      window.fetch=original;
      retry.click();await wait(()=>status().includes('版本不一致'),'Retry did not read the authoritative catalog');
    } finally { window.fetch=original; }
    return {staleCatalogExplained:true,retryWorks:true};
  }
  const catalog=await api('workflows/catalog');
  const paletteTypes=WorkflowNodeUI.groups.flatMap(([, ,items])=>items.map(([kind])=>kind)).sort();
  const registered=Object.keys(catalog.nodes).sort();
  assert(JSON.stringify(paletteTypes)===JSON.stringify(registered),'The browser palette and API node types differ');
  assert(Object.keys(catalog.triggers).sort().join(',')==='integration,schedule,webhook','Unexpected automatic entry modes');
  const search=library.querySelector('input[type="search"]');
  const filter=query=>{
    search.value=query;search.dispatchEvent(new Event('input',{bubbles:true}));
  };
  const aliases={
    input:'User Input',llm:'large language model',analysis:'智能体',classifier:'Question Classifier',
    knowledge:'知识库 RAG', 'knowledge-retrieval-v2':'multi knowledge retrieval',answer:'direct reply',output:'end',
    human:'human in the loop',branch:'IF/ELSE',iteration:'for each',loop:'while',template:'Jinja2',
    aggregate:'variable aggregator',assign:'Variable Assigner',code:'Python',extract:'parameter extractor',
    document:'doc-extractor',list:'array filter',http:'HTTP Request',tool:'只读 MCP',
    industry:'industry revenue',market_breadth:'market breadth',trained_prediction:'trained prediction',
    validation:'data validation',forecast:'预测存档',retrieval:'MCP context',merge:'汇总复核',chart:'可视化',
    report:'研究报告',database:'SQL 查询',delivery:'email delivery'
  };
  assert(registered.length===Object.keys(aliases).length,'新增节点缺少检索验收');
  for(const kind of registered){
    const spec=catalog.nodes[kind];
    for(const query of [kind,WorkflowNodeUI.label(kind),aliases[kind]]){
      filter(query);
      assert(row(kind).checkVisibility(),kind+' 无法通过 '+query+' 找到');
    }
    const description=row(kind).getAttribute('aria-description');
    assert(description?.includes(spec.variable_detail||spec.detail)&&description.includes(spec.variables?'变量流程':'分析流程'),
      kind+' 用途、流程或前提不完整');
  }
  for(const [kind,alias] of [['schedule','daily schedule'],['webhook','回调'],['integration','GitHub release']]){
    filter(alias);
    const group=library.querySelector('[data-workflow-trigger-group]');
    assert(group.checkVisibility()&&group.innerText.includes(catalog.triggers[kind].label),'入口搜索失败 '+kind);
    search.focus();
    search.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowDown',bubbles:true,cancelable:true}));
    assert(group.contains(document.activeElement)&&document.activeElement.textContent===catalog.triggers[kind].label,'入口键盘焦点错误 '+kind);
  }
  filter('if');
  assert(!row('branch').hidden&&row('classifier').hidden,'分类器不应因英文单词中包含 if 而抢占首项');
  filter('');
  const variableTypes=registered.filter(kind=>kind!=='input' && catalog.nodes[kind].variables);
  row('input').click();
  let capacityChecks=0;
  for(const kind of variableTypes){
    // Exercise every registered type while retaining the per-flow limit.
    if(DesktopWorkbench.canvasSnapshot().graph.nodes.length===24){
      assert(row(kind).disabled,'Node limit did not disable insertion');
      $('desktop-workflow-undo').click();
      assert(DesktopWorkbench.canvasSnapshot().graph.nodes.length===23,'Undo did not free a node slot');
      capacityChecks++;
    }
    if(library.hidden)$('workflow-library-toggle').click();
    const button=row(kind);
    assert(!button.hidden&&!button.disabled,`${kind} is not available`);
    button.click();
    const node=DesktopWorkbench.canvasSnapshot().graph.nodes.find(item=>item.data.type===kind);
    assert(node&&document.querySelector(`[data-workflow-node="${node.id}"]`),`${kind} was not added to the canvas`);
  }
  assert(!library.textContent.includes('待接入')&&retry.hidden,'Unexpected disconnected catalog state');
  return {nodesAdded:variableTypes.length,nodesRegistered:registered.length,capacityChecks,registered:true,queries:registered.length*3+4};
};
