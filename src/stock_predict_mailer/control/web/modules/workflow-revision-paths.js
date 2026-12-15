/* Work only with the immutable target revision. Never mount the live canvas. */
window.WorkflowRevisionRoutes = (graph,links) => {
  const nodes = new Map(graph.nodes.map(node=>[node.id,node.data]));
  const names = new Map(), incoming = new Map(), outgoing = new Map();
  const labels = graph.nodes.map(node=>node.data.label?.trim() || node.id);
  graph.nodes.forEach(({id},i)=>{
    const label = labels[i];
    names.set(id,labels.indexOf(label)===labels.lastIndexOf(label) ? label : label+' ('+id+')');
    incoming.set(id,[]);
    outgoing.set(id,[]);
  });
  graph.edges.forEach(({source,target,output,condition},index)=>{
    if (!links[index] || !nodes.has(source) || !nodes.has(target)) return;
    const edge = {source,target,output,condition,index,kind:links[index]};
    incoming.get(target).push(edge);
    outgoing.get(source).push(edge);
  });

  // Search backwards after excluding the prefix. Each offered exit can still reach the target.
  function exits(current,end,visited) {
    const queue = [end], distance = new Map([[end,0]]);
    for (const key of queue) {
      for (const {source} of incoming.get(key)) {
        if (distance.has(source) || visited.has(source)) continue;
        distance.set(source,distance.get(key)+1);
        queue.push(source);
      }
    }
    return outgoing.get(current).filter(edge=>distance.has(edge.target))
      .sort((a,b)=>distance.get(a.target)-distance.get(b.target) || a.index-b.index);
  }
  function path(start,end,prefix=[]) {
    const steps = [], visited = new Set();
    let key = start;
    while (key!==end) {
      visited.add(key);
      const choices = exits(key,end,visited);
      if (!choices.length) return [];
      const edge = choices.find(item=>item.index===prefix[steps.length]) || choices[0];
      steps.push({key,choices,edge});
      key = edge.target;
    }
    return [...steps,{key}];
  }
  return {nodes,names,incoming,outgoing,path};
};

window.WorkflowRevisionPaths = ({routes,target,evidence,revision,mk,button}) => {
  const {nodes,names,incoming,outgoing,path} = routes;
  const details = mk('details','revision-path');
  const end = target.node;
  const sources = target.causes.map(cause=>cause.source);
  const summary = text(details,'summary',sources.length ? '查看路径' : '查看目标节点');
  summary.setAttribute('aria-label',summary.textContent+' · '+names.get(end));
  const kinds = {branch:'条件分支',classifier:'分类',human:'人工选择',error:'异常分流',condition:'条件',unknown:'待核对'};
  const conditions = new Map(Object.entries({has_facts:'有已校验事实',no_facts:'没有已校验事实',notify:'启用邮件通知',
    no_notify:'未启用邮件通知',tool_ready:'工具检查通过',tool_not_ready:'工具未就绪'}));
  function gate(edge) {
    const {kind,source,condition,output,index} = edge;
    const parallel = outgoing.get(source).some(other=>other!==edge && other.target===edge.target);
    const number = '连线 '+(index+1);
    if (kind==='plain') return parallel ? number : '';
    if (kind==='condition' && conditions.has(condition))
      return conditions.get(condition)+(parallel ? ' · '+number : '');
    const config = nodes.get(source).config;
    const rows = kind==='human' ? config?.actions : config?.cases;
    const item = Array.isArray(rows) && rows.find(row=>row?.id===output);
    const caption = typeof item?.label==='string' && item.label.trim();
    return [kinds[kind],caption,(!caption || parallel) && number].filter(Boolean).join(' · ');
  }
  function picker(parent,title,options,chosen,change) {
    const select = mk('select');
    select.setAttribute('aria-label',title);
    for (const [value,label] of options) select.add(new Option(label,String(value)));
    select.value = String(chosen);
    select.onchange = ()=>change(select.value);
    parent.append(select);
  }
  details.ontoggle = ()=>{
    if (!details.open || details.children.length>1) return;
    let start = sources[0] || end;
    if (sources.length>1) picker(details,'选择变化来源',sources.map(id=>[id,'变化源 · '+names.get(id)]),start,id=>{
      start = id;
      draw([]);
    });
    const chain = mk('div'), insight = mk('section','revision-node');
    insight.setAttribute('aria-label','目标版本节点定位');
    insight.tabIndex = -1;
    details.append(chain,insight);
    function locate(key,focus) {
      insight.replaceChildren();
      for (const item of chain.querySelectorAll('button')) {
        const active = item.dataset.node===key;
        item.classList.toggle('primary',active);
        item.setAttribute('aria-pressed',String(active));
      }
      text(insight,'strong',names.get(key));
      text(insight,'div','目标版本 '+revision.slice(0,8)+' · 节点 '+key+
        (nodes.get(key).enabled===false ? ' · 已停用，传递上游状态' : ''),'hint');
      evidence.mark(insight,key,{inspector:true});
      for (const [title,edges,field] of [['入线',incoming.get(key),'source'],['出线',outgoing.get(key),'target']]) {
        const line = mk('div','revision-heading');
        text(line,'span',title+' '+edges.length);
        for (const edge of edges) {
          const next = edge[field];
          const label = [names.get(next),gate(edge)].filter(Boolean).join(' · ');
          line.append(button(label,()=>locate(next,true)));
        }
        insight.append(line);
      }
      if (focus) {
        insight.focus({preventScroll:true});
        insight.scrollIntoView({block:'nearest'});
      }
    }
    function draw(prefix,refocus) {
      const steps = path(start,end,prefix);
      chain.replaceChildren();
      if (!steps.length) text(chain,'p','路径不完整，请检查目标版本连线。','hint');
      steps.forEach(({key,choices,edge},i)=>{
        const line = mk('div','revision-heading');
        const role = key===end ? '待复核' : key===start ? '变化源' : '经过';
        text(line,'span',role);
        const label = names.get(key)+(nodes.get(key).enabled===false ? ' · 已停用' : '');
        const control = button(label,()=>locate(key,true));
        control.dataset.node = key;
        line.append(control);
        evidence.mark(line,key,{edge});
        chain.append(line);
        if (!edge) return;
        const fork = mk('div');
        if (choices.length===1) text(fork,'span','↓ '+gate(edge));
        else picker(fork,'选择 '+names.get(key)+' 的出口',choices.map(row=>[row.index,
          '↓ '+(gate(row) || '连线 '+(row.index+1))+' → '+names.get(row.target)]),edge.index,value=>{
          const next = steps.slice(0,i).map(step=>step.edge.index);
          draw([...next,Number(value)],i);
        });
        chain.append(fork);
        if (refocus===i) fork.querySelector('select').focus();
      });
      locate(refocus===undefined ? end : steps[refocus+1].key,false);
    }
    draw([]);
  };
  return details;
};
