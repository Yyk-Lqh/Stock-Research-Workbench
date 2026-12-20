/* Typed editing uses the same field, route and graph identities as v2 execution. */
window.WorkflowGraphEdit=(()=>{
  const ui=window.WorkflowNodeUI;
  const literalNames=new Set(['default','defaultRaw','value','valueRaw','editing']);
  const credentialNames=new Set(['apikey','authorization','cookie','setcookie','password','secret','clientsecret',
    'token','accesstoken','refreshtoken','privatekey']);
  const secretName=key=>{
    const name=String(key).toLowerCase().replace(/[^a-z]/g,'');
    return credentialNames.has(name) || /(apikey|accesstoken|refreshtoken|clientsecret|password)$/.test(name);
  };
  function secretContent(value,raw=false){
    if(Array.isArray(value))return value.some(item=>secretContent(item,raw));
    if(value && typeof value==='object')
      return Object.entries(value).some(([name,item])=>secretName(name) || secretContent(item,raw));
    if(typeof value!=='string')return false;
    if(/\bBearer\s+\S+/i.test(value))return true;
    if(raw){
      try{return secretContent(JSON.parse(value));}
      catch(_){return Array.from(value.matchAll(/"([^"\\]{1,100})"\s*:/g)).some(match=>secretName(match[1]));}
    }
    return false;
  }
  function literalIssue(object,path=''){
    if(!object || typeof object!=='object')return '';
    for(const [name,item] of Object.entries(object)){
      if(literalNames.has(name)){
        if(secretName(object.name) || secretContent(item,['defaultRaw','valueRaw','editing'].includes(name)))
          return path+name.replace(/Raw$/,'');
      }else if(item && typeof item==='object'){
        const issue=literalIssue(item,path+name+'.');
        if(issue)return issue;
      }
    }
    return '';
  }
  const labels={
    input:'开始 手动 入口 start user input',
    schedule:'每日 时间 定时器 daily schedule timer',webhook:'回调 外部请求 webhook trigger',
    integration:'集成 仓库 推送 发布 github push release trigger',
    llm:'大语言模型 大模型 文本生成 提示词 large language model prompt',analysis:'智能体 代理 agent 主分析',
    classifier:'分类 意图 路由 question classifier',branch:'if else elif ifelse 条件 判断 分支',
    human:'人工 介入 审批 等待 超时 human input in the loop approval',iteration:'遍历 并行 迭代 foreach for each',
    loop:'状态循环 while',aggregate:'汇合 合并 聚合 variable aggregator',
    document:'文件 文档 提取 doc extractor file',extract:'提取字段 参数提取 parameter extractor',
    answer:'回答 回复 answer direct reply',output:'终点 结束 返回 end',assign:'变量赋值 variable assigner',
    code:'受限代码 Python main',template:'模板 Jinja2',knowledge:'知识库 查询 检索 RAG knowledge retrieval',
    'knowledge-retrieval-v2':'知识库 多库 召回 合并 检索 multi RAG',industry:'行业 同业 样本 营业收入 revenue peers',
    market_breadth:'市场宽度 上涨 下跌 覆盖率',trained_prediction:'已训练模型 评分 推理 预测 inference score',
    list:'列表 数组 排序 筛选 list operator array filter sort',tool:'只读 工具 plugin 插件 MCP',database:'查询 SQL 数据库 SQLite',
    validation:'数据校验 资料检查 data validation',forecast:'预测存档 冻结 归档 archive',merge:'汇总复核 结果合并 review',
    chart:'可视化 折线图 柱状图 图表',report:'研究报告 研报 报告渲染 HTML',delivery:'邮件 交付 通知 email',
    retrieval:'检索 MCP 上下文 context',http:'HTTP API 请求 request'
  };
  function matches(query,kind,label,spec) {
    if(!query)return true;
    const normalize=s=>s.normalize('NFKC').toLowerCase().replace(/[-_/\s]+/g,' ').trim();
    const words=[kind,label,labels[kind],spec?.label,spec?.detail,spec?.variable_detail]
      .filter(Boolean).map(normalize).join(' ');
    return normalize(query).split(' ').every(word=>word==='if'?kind==='branch':words.includes(word));
  }
  // Legacy input.value is the user's message. A new data binding to a declared
  // "value" must be explicit. Moving an existing data edge preserves its meaning.
  function wireField(from,output,input,existing) {
    if(existing?.source===from.id && (existing.output || 'value')===output &&
        (existing.field || (existing.input || 'value')!=='value'))return existing.field;
    if(from.data.type==='input' && output==='value' && input!=='value' &&
        Object.hasOwn(ui.outputs(from,true),'value'))return 'value';
  }
  function valid(from,to,edge) {
    const output=edge.output || 'value', input=edge.input || 'value';
    if(!from || !to || from.id===to.id || to.data.type==='input' || !ui.ports(from,true).some(p=>p.id===output))return false;
    const kind=from.data.type, cfg=from.data.config || {}, fields=ui.outputs(from,true);
    const field=ui.edgeField(from,edge), actual=fields[field];
    if(edge.field){
      if(!Object.hasOwn(fields,field))return false;
      if(kind==='human' && cfg.actions){
        if(output==='timeout' && cfg.fields?.some(item=>item?.name===field))return false;
      }else if(!ui.branched(kind) && output!=='value' && output!==field)return false;
      if(cfg.on_error?.mode==='branch' && output==='value' && !ui.upstream({nodes:[from,to],edges:[
        {...edge,source:from.id,target:to.id}]},to.id).some(item=>item.ref===from.id+'.'+field))return false;
    }
    if(input==='value')return true;
    const port=ui.inputPorts(to,true).find(item=>item.id===input);
    if(!port)return false;
    const expected=port.itemType || (port.type==='list' && input!=='source'?'any':port.type);
    return ui.typeMatches(actual,expected,to.data.type);
  }
  function insertions(from,middle,to,edge) {
    if(!from || !to || !edge)return [];
    const outlets=ui.ports(middle,true);
    const kind=middle.data.type, cfg=middle.data.config;
    if((edge.input || 'value')==='value'){
      const routing=ui.branched(kind) || kind==='human' && cfg.actions || kind==='tool' && cfg.recovery;
      const choices=outlets.filter(port=>routing?ui.branched(kind) || port.route:port.id==='value');
      return choices.map(port=>({input:'value',output:port.id,label:port.label}));
    }
    const field=ui.edgeField(from,edge), ref=from.id+'.'+field;
    const sourceType=ui.outputs(from,true)[field];
    if(!sourceType)return [];
    const inlets=ui.inputPorts(middle,true).filter(port=>port.id!=='value' && valid(from,middle,{...edge,input:port.id}));
    // Only the default template is a transparent mapping. A detached code
    // program, model or branching policy needs explicit configuration.
    if(kind==='template' && cfg.mode==='jinja2' && cfg.bindings?.length===1 && !cfg.bindings[0].source)
      inlets.push({id:'value',label:'模板参数 '+cfg.bindings[0].name,ref});
    const choices=[];
    for(const before of inlets)for(const after of outlets){
      if(kind==='template' && after.id==='output' || kind==='aggregate' && after.id==='output')continue;
      if(!valid(middle,to,{input:edge.input,output:after.id}))continue;
      choices.push({input:before.id,ref:before.ref,output:after.id,label:before.label+' → '+after.label});
    }
    return choices;
  }
  function insert(graph,edge,node,plan) {
    if(!plan || !graph.edges.includes(edge))throw Error('连线已变化，请重新选择插入位置。');
    const next=structuredClone(node);
    if(plan.ref)next.data.config.bindings[0].source=plan.ref;
    const before={...edge,target:next.id};
    if(plan.input!=='value')before.input=plan.input;
    else {
      delete before.input;
      if(plan.ref)delete before.field;
    }
    const after={id:crypto.randomUUID(),source:next.id,target:edge.target,output:plan.output,condition:'always'};
    if(edge.input && edge.input!=='value')after.input=edge.input;
    return {nodes:[...graph.nodes,next],edges:[...graph.edges.map(item=>item===edge?before:item),after]};
  }
  function copyOrigin(source,occupied,point) {
    const left=Math.min(...source.map(n=>n.x)), top=Math.min(...source.map(n=>n.y));
    const x=point?.x ?? left;
    const boxes=source.map(n=>({...n,x:n.x-left+x,y:n.y-top}));
    const gap=32, y0=point?.y ?? Math.max(...source.map(n=>n.y+n.height))+gap;
    const blocks=[];
    for(const box of boxes)for(const other of occupied){
      if(box.x+box.width+gap<=other.x || other.x+other.width+gap<=box.x)continue;
      blocks.push([other.y-box.y-box.height-gap,other.y+other.height+gap-box.y]);
    }
    let y=y0;
    for(const [min,max] of blocks.sort((a,b)=>a[0]-b[0]))if(y>min && y<max)y=max;
    if(boxes.some(box=>y+box.y>20000)){
      y=y0;
      for(const [min,max] of blocks.sort((a,b)=>b[1]-a[1]))if(y>min && y<max)y=min;
    }
    return {x,y};
  }
  function duplicate(graph,ids,origin) {
    const selected=new Set(ids), source=graph.nodes.filter(n=>selected.has(n.id));
    if(!source.length || source.length!==selected.size)throw Error('所选节点已更改，请重新框选。');
    if(source.some(n=>n.data.type==='input'))throw Error('每张图只允许一个入口，请取消选择入口节点。');
    const map=new Map(source.map(n=>[n.id,crypto.randomUUID()]));
    const x=Math.min(...source.map(n=>n.position.x)), y=Math.min(...source.map(n=>n.position.y));
    const start=origin || {x,y:Math.max(...source.map(n=>n.position.y))+180};
    const nodes=source.map(n=>{
      const data=structuredClone(n.data);
      const aliases=new Map();
      for(const ref of ui.references(data.config)){
        if(typeof ref!=='string')continue;
        const key=ref.split('.')[0];
        if(map.has(key))aliases.set(ref,map.get(key)+ref.slice(key.length));
      }
      data.config=window.WorkflowNodeUpgrade.rewriteReferences(data.config || {},aliases,data.type);
      data.label=data.label.slice(0,77)+' 副本';
      return {id:map.get(n.id),data,position:{x:n.position.x-x+start.x,y:n.position.y-y+start.y}};
    });
    const edges=graph.edges.filter(e=>map.has(e.source) && map.has(e.target))
      .map(e=>({...e,id:crypto.randomUUID(),source:map.get(e.source),target:map.get(e.target)}));
    if(nodes.some(n=>Object.values(n.position).some(v=>!Number.isFinite(v) || Math.abs(v)>20000)))
      throw Error('复制位置超出画布范围，请移动到画布中间。');
    return {nodes,edges};
  }
  return {matches,wireField,valid,insertions,insert,copyOrigin,duplicate,secretName,secretContent,literalIssue};
})();
