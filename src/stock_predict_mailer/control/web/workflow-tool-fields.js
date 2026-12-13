/* Professional tool contracts, argument mappings and draft-safe destinations. */
window.WorkflowToolFields = (() => {
  const node = (host, tag, value='', cls='') => {
    const item=document.createElement(tag);
    item.className=cls;
    item.textContent=value;
    host.append(item);
    return item;
  };
  const button=(host,title,action)=>{
    const item=node(host,'button',title,'btn tiny');
    item.type='button';item.onclick=action;
    return item;
  };
  const change=host=>host.dispatchEvent(new Event('input',{bubbles:true}));
  const fail=(field,message)=>{throw Object.assign(Error(message),{field});};
  const row=(host, title, options, value='')=>{
    const field=node(node(host,'label',title),options?'select':'input');
    if(options)field.append(...Object.entries(options).map(([id,name])=>new Option(name,id)));
    field.value=value;
    return field;
  };
  const types={string:'text',number:'number',integer:'number',boolean:'boolean',object:'object',array:'list',file:'file'};
  const outputTypes={text:'文本',number:'数值',boolean:'布尔',object:'对象',list:'列表',any:'任意 JSON'};
  const pathText=path=>Array.isArray(path)?JSON.stringify(path):path || '';
  function parsePath(field,draft,optional=false) {
    const raw=field.value.trim();
    if(optional && !raw)return;
    let path;
    try{
      path=raw.startsWith('[')?JSON.parse(raw):raw.split('.').map(key=>/^(?:0|[1-9]\d*)$/.test(key)?Number(key):key);
      if(Array.isArray(path) && path.length && path.length<=8 && path.every(key=>typeof key==='string'?
        key.length && key.length<=128:Number.isInteger(key)&&key>=0&&key<=10000))return path;
    }catch(_) { /* Preserve an unfinished path while editing. */ }
    if(draft)return raw;
    fail(field,'请填写 1 至 8 层路径，例如 closes.0.1 或 ["closes",0,1]。');
  }
  function schemaInfo(host,definition) {
    if(!definition)return;
    if(definition.reason)node(host,'small',definition.reason,'warn');
    if(definition.description)node(host,'p',definition.description,'hint');
    const details=node(host,'details');
    node(details,'summary','输入与返回结构');
    for(const [key,title] of [['input_schema','参数'],['output_schema','结果']]) {
      node(details,'strong',title);
      node(details,'pre',definition[key]?JSON.stringify(definition[key],null,2):'工具未声明，运行后查看结果。');
    }
  }
  function bindingInfo(host,id,definition,pins,onChange) {
    const previous=pins[id], latest=definition?.contract;
    if(!latest || !id)return;
    const title=previous && previous!==latest?'契约已变更，重新绑定后再运行。':previous?'已锁定当前契约':'旧绑定未锁定契约';
    node(host,'small',title+' · '+String(previous||latest).slice(0,10),previous && previous!==latest?'warn':'hint');
    if(previous!==latest)button(host,previous?'确认使用当前契约':'锁定当前契约',()=>{
      pins[id]=latest;onChange();
    });
  }
  function expectedNonText(type){
    return typeof type==='string' && type!=='string' && Object.hasOwn(types,type);
  }
  function argument(host,key,schema,required,saved,refs,helpers) {
    const {refField,templateField}=helpers;
    const group=node(host,'div','','wf-tool-field');
    group.dataset.argument=key;
    const type=schema.type, choices=Array.isArray(schema.enum)?schema.enum:type==='boolean'?[true,false]:null;
    node(group,'strong',key+(required?' *':'')+' · '+(Array.isArray(type)?type.join(' / '):type||'JSON'));
    if(schema.description)node(group,'small',schema.description,'hint');
    const credential=/^(?:api[_-]?key|authorization|password|secret|cookie|private[_-]?key|(?:access[_-]?|refresh[_-]?)?token)$/i.test(key);
    if(credential)node(group,'small','凭据请在服务授权中管理，不能写入节点。','warn');
    const def=Object.hasOwn(schema,'default') && !credential;
    if(def)node(group,'small','声明的默认值 '+JSON.stringify(schema.default),'hint');
    const mode=row(group,'取值方式',{'':'不传入',value:'固定值',source:'上游变量',
      ...(!expectedNonText(type) || saved?.template!==undefined?{template:'文本模板'}:{})},
      saved?.source!==undefined?'source':saved?.template!==undefined?'template':saved?'value':required?'source':'');
    mode.dataset.configKey='arguments.'+key;
    if(credential){
      for(const option of mode.options)if(['value','template'].includes(option.value))option.disabled=true;
      mode.value=required?'source':'';
    }
    const val=credential?undefined:saved && Object.hasOwn(saved,'value')?saved.value:schema.default;
    const literal=node(group,'div');
    const initial=credential?'':saved?.editing ?? (type==='string' && !choices?val:JSON.stringify(val)) ?? '';
    const field=choices?row(literal,'选择值',{'':'请选择',...Object.fromEntries(choices.map(x=>[JSON.stringify(x),JSON.stringify(x)]))},initial):
      type==='string'?row(literal,'固定文本',null,initial):node(node(literal,'label',type==='number'||type==='integer'?'数值':'JSON 值'),'textarea');
    field.value=initial;
    if(choices && initial && !field.value) {
      field.add(new Option('原值已失效 · '+initial,initial));
      field.value=initial;
    }
    if(field.tagName==='TEXTAREA')field.rows=['number','integer'].includes(type)?1:3;
    const source=node(group,'div');
    const expected=types[type];
    const ref=refField(source,'选择上游字段',refs,saved?.source,expected?[expected,'object','list']:undefined);
    const path=row(source,'子路径（可留空）',null,pathText(saved?.path));
    path.placeholder='例如 data.0.close';
    const template=node(group,'div');
    const prompt=templateField(template,'文本模板',saved?.template,refs);
    const sync=()=>{
      literal.hidden=mode.value!=='value';
      source.hidden=mode.value!=='source';
      template.hidden=mode.value!=='template';
    };
    mode.oninput=sync;sync();
    return draft=>{
      const target=mode.value==='value'?field:mode.value==='template'?prompt:null;
      if(target && (credential || /\bBearer\s+\S+|"(?:api[_-]?key|authorization|password|secret|cookie|private[_-]?key|(?:access[_-]?|refresh[_-]?)?token)"\s*:/i.test(target.value))){
        if(draft)return;
        fail(target,'请在服务中配置凭据，不要把密钥写入工作流。');
      }
      if(mode.value==='source'){
        if(!draft && (!ref.value||ref.hasAttribute('aria-invalid')))fail(ref,key+' 需要有效的上游字段。');
        const parts=parsePath(path,draft,true);
        return {source:ref.value,...(parts!==undefined?{path:parts}:{})};
      }
      if(mode.value==='template')return {template:prompt.value};
      if(mode.value==='value'){
        if(type==='string' && !choices)return {value:field.value};
        try{
          const value=JSON.parse(field.value);
          if(!draft && (type==='integer' && !Number.isSafeInteger(value) || type==='number' && !Number.isFinite(value) ||
            type==='array' && !Array.isArray(value) || type==='object' && (!value || typeof value!=='object'||Array.isArray(value))))
            fail(field,key+' 需要 '+type+' 类型的值。');
          return {value};
        }catch(error){
          if(error.field)throw error;
          if(draft)return {editing:field.value};
          fail(field,key+' 需要有效的 JSON 值。');
        }
      }
      if(!draft && required)fail(mode,key+' 是必填参数。');
    };
  }
  function declaredFields(schema){
    const fields=[];
    function visit(spec,path){
      if(!spec || fields.length>=100 || path.length>8)return;
      const type=types[spec.type] || 'any';
      if(path.length)fields.push({path,type:Object.hasOwn(outputTypes,type)?type:'any'});
      for(const [key,child] of Object.entries(spec.properties || {}))visit(child,[...path,key]);
      if(spec.items)visit(spec.items,[...path,0]);
      if(Array.isArray(spec.prefixItems))spec.prefixItems.forEach((item,index)=>visit(item,[...path,index]));
    }
    visit(schema,[]);
    return fields;
  }
  function projections(host,initial) {
    const area=node(host,'div','','wf-tool-fields');
    node(area,'strong','返回字段');
    node(area,'p','value 保留完整对象。添加具名字段，供下游单独选取。','hint');
    const list=node(area,'div','','wf-tool-fields'), rows=new Map();
    const picker=row(area,'从返回结构添加',{});
    let declared=[];
    picker.oninput=()=>{
      const selected=declared[picker.value];
      if(selected && rows.size<16){
        insert({...selected,name:selected.path.length===1?selected.path[0]:''}).focus();
        picker.value='';
      }
    };
    const limits=()=>{
      picker.disabled=add.disabled=rows.size>=16;
      let index=0;
      for(const {name} of rows.values())name.dataset.configKey='outputs.'+index++;
    };
    const add=button(area,'添加返回字段',()=>{insert({}).focus();change(area);});
    function insert(item){
      const group=node(list,'div','','wf-tool-field');
      const name=row(group,'输出变量名',null,item.name);
      name.maxLength=40;name.dataset.configKey='outputs';
      const path=row(group,'返回路径',null,pathText(item.path));
      path.placeholder='例如 closes.0.1';
      const type=row(group,'变量类型',outputTypes,item.type || 'any');
      button(group,'移除字段',()=>{rows.delete(group);group.remove();limits();change(area);});
      rows.set(group,{name,path,type});limits();
      return name;
    }
    for(const item of Array.isArray(initial)?initial:[])if(item)insert(item);
    function load(schema){
      declared=declaredFields(schema);
      picker.replaceChildren(new Option('选择字段或手动添加',''),...declared.map(({path,type},i)=>
        new Option(path.join('.')+' · '+outputTypes[type],i)));
      picker.parentElement.hidden=!declared.length;
    }
    load();
    return {load,read:draft=>{
      const used=new Set(['value','error','__proto__','prototype','constructor']);
      return Array.from(rows.values(),({name,path,type})=>{
        const id=name.value.trim();
        if(!draft && (used.has(id) || !/^[A-Za-z_]\w{0,39}$/.test(id)))
          fail(name,'请填写唯一变量名，以字母或下划线开头，保留 value 和 error。');
        used.add(id);
        return {name:id,type:type.value,path:parsePath(path,draft)};
      });
    }};
  }
  function settings(host,cfg,refs,linked,helpers) {
    const section=node(host,'div','','wf-tool-fields');
    const binding=row(section,'授权工具',{'':'请选择'});
    binding.dataset.configKey='binding';
    if(cfg.binding)binding.add(new Option(cfg.binding,cfg.binding,true,true));
    const status=node(section,'p','','hint');status.role='status';
    const refresh=button(section,'刷新工具',load);
    const info=node(section,'div','','wf-tool-fields');
    node(section,'small','请在服务配置中保存凭据。节点参数会保存在草稿中。','hint');
    const how=row(section,'参数来源',{mapped:'逐项设置',source:'整对象或连线'},linked || cfg.source?'source':'mapped');
    const source=helpers.refField(section,'对象变量（可留空）',refs,cfg.source,'object');
    source.dataset.configKey='source';
    const mapped=node(section,'div','','wf-tool-fields');
    const outputs=projections(section,cfg.outputs);
    const timeout=row(section,'超时秒数（留空继承服务）',null,cfg.timeout);
    timeout.type='number';timeout.min='1';timeout.max='30';timeout.dataset.configKey='timeout';
    const retry=row(section,'失败重试',{'0':'不重试','1':'重试 1 次','2':'重试 2 次'},cfg.retry || 0);
    retry.dataset.configKey='retry';
    const failure=row(section,'失败处理',{stop:'停止流程',branch:'转到 error 分支'},cfg.on_error?.mode || 'stop');
    failure.dataset.configKey='on_error';
    const pins={...cfg.contracts};
    let definitions={}, choices={}, readers, previous=binding.value;
    const stash=new Map([[previous,cfg.arguments||{}]]);
    const read=draft=>readers ? Object.fromEntries(readers.map(([key,get])=>[key,get(draft)]).filter(([,v])=>v!==undefined)):stash.get(previous)||{};
    const sync=()=>{mapped.hidden=how.value!=='mapped';source.parentElement.hidden=!mapped.hidden;};
    how.oninput=sync;sync();
    function render(){
      const id=binding.value, spec=definitions[id], schema=spec?.input_schema;
      const available=Object.hasOwn(choices,id) && spec?.available!==false;
      info.replaceChildren();
      status.textContent=!id?'请选择已授权的只读工具。':available?'已授权 · '+choices[id]:'授权已失效 · '+(spec?.reason || id);
      if(id)node(info,'small',id,'hint');
      if(available)bindingInfo(info,id,spec,pins,()=>{render();change(section);});
      schemaInfo(info,spec);
      outputs.load(spec?.output_schema);
      if(readers)stash.set(previous,read(true));
      previous=id;
      const values=stash.get(id)||{}, properties=schema?.properties||{};
      const names=[...new Set([...Object.keys(properties),...Object.keys(values)])];
      mapped.replaceChildren();
      readers=names.map(key=>[key,argument(mapped,key,properties[key]||{},schema?.required?.includes(key),values[key],refs,helpers)]);
      if(id && !names.length)node(mapped,'p','未声明参数。可切换为整对象输入。','hint');
    }
    binding.oninput=()=>{
      const id=binding.value;
      if(definitions[id]?.contract)pins[id]=definitions[id].contract;
      render();
    };
    async function load(){
      refresh.disabled=true;status.textContent='正在读取工具…';
      try {
        const result=await window.ToolsCenter.loadMcpChoices();
        if(!section.isConnected)return;
        choices={...result.bindings,...result.agent_tools};definitions=result.definitions||{};
        const id=binding.value;
        binding.replaceChildren(new Option('请选择',''),...Object.entries(choices).map(([key,label])=>new Option(label,key)));
        if(id && !Object.hasOwn(choices,id))binding.add(new Option('授权已失效 · '+id,id));
        binding.value=id;render();
      }catch(error){status.textContent='读取失败，可刷新重试。'+error.message;}
      finally{refresh.disabled=false;}
    }
    load();
    return draft=>{
      const id=binding.value;
      if(!draft){
        if(!id || !Object.hasOwn(choices,id))fail(binding,'请刷新并选择有效工具。');
        if(linked && how.value==='mapped')fail(how,'已连接参数对象，请先移除 source 连线再逐项设置。');
        if(!timeout.validity.valid)fail(timeout,'超时应为 1 至 30 秒的整数。');
        if(pins[id] && pins[id]!==definitions[id]?.contract)fail(binding,'契约已变更，请核对参数并确认绑定。');
      }
      const result={binding:id};
      if(how.value==='source')result.source=source.value;
      else result.arguments=read(draft);
      const fields=outputs.read(draft);
      if(fields.length)result.outputs=fields;
      if(pins[id])result.contracts={[id]:pins[id]};
      if(timeout.value)result.timeout=Number(timeout.value);
      if(retry.value!=='0')result.retry=Number(retry.value);
      if(failure.value==='branch')result.on_error={mode:'branch'};
      return result;
    };
  }
  function retrieval(form,initial) {
    const field=form.elements.binding, pins={...initial};
    const host=node(form.querySelector('div[data-node-config=binding]'),'div','','wf-tool-fields');
    let definitions={},bindings={};
    const refresh=()=>{
      const id=field.value;
      host.replaceChildren();
      const status=form.querySelector('[data-mcp-status]');
      if(!id){status.textContent='留空时继承本次可用的主 Agent 工具。';return;}
      status.textContent=bindings[id]?(definitions[id]?.context===false?'不支持预测上下文，请改用通用工具节点。':'已授权 · '+bindings[id]):
        '授权已失效 · '+(definitions[id]?.reason||id);
      if(bindings[id])bindingInfo(host,id,definitions[id],pins,()=>{refresh();change(form);});
      schemaInfo(host,definitions[id]);
    };
    field.oninput=()=>{
      const id=field.value;
      if(definitions[id]?.contract && bindings[id])pins[id]=definitions[id].contract;
      refresh();
    };
    return {
      load(data){definitions=data.definitions||{};bindings=data.bindings;refresh();},
      read(){const id=field.value;return id && pins[id]?{contracts:{[id]:pins[id]}}:{};},
    };
  }
  function receipt(event){
    const {kind,iteration,tool,provider,status,duration_ms,input_keys,output_keys,code,evidence_ids,tools_used,usage,reserved_usd}=event;
    if(kind==='node_result' && event.retries!=null)return {'重试次数':event.retries};
    if(kind==='workflow_tool_input')return {'工具':tool,'参数类型':event.fields};
    if(kind==='agent_strategy')return {'策略':event.strategy,'可调用工具':event.tools,'模型':event.model_id,
      '迭代上限':event.max_iterations,'剩余调用次数':event.remaining_tool_calls};
    if(kind==='tool' && (input_keys||output_keys))return {'服务':provider,'工具':tool,'状态':status,
      '输入字段':input_keys,'返回字段':output_keys,'重试':event.retry_count,'耗时毫秒':duration_ms};
    if(kind==='agent_tool')return {'顺序':event.order,'重试':event.retry_count,'轮次':iteration,'服务':provider,'调用':tool,'状态':status,'耗时毫秒':duration_ms,
      '输入字段':input_keys,'返回字段':output_keys,'错误':code};
    if(kind==='agent_evidence')return {'已验证证据':evidence_ids};
    if(kind==='agent_iteration' && event.action==='final')return {'实际工具':tools_used,'用量':usage,'预算预留（美元）':reserved_usd};
  }
  function destination(snapshot,resource,bindings,variable,definition) {
    const {kind,id}=resource;
    const mcp=kind==='mcp';
    if((variable && !mcp) || (!variable && mcp && !Object.hasOwn(bindings,id)))return [];
    const type=mcp?variable?'tool':'retrieval':kind==='builtin'?'tool':kind;
    const items=[];
    const support=type!=='retrieval' || definition?.context!==false;
    if(support && snapshot.graph.nodes.length<24)items.push({type,label:'新增'+(variable?'工具':WorkflowNodeUI.label(type))+'节点'});
    const edits=new Map(snapshot.edits);
    for(const item of snapshot.graph.nodes){
      if(edits.has(item.id))continue;
      const cfg=item.data.config||{}, target=item.data.type;
      if((support && target===type) || mcp && target==='analysis' && !cfg.tools?.includes(id)){
        const old=target==='analysis'?'':mcp?cfg.binding:cfg.tool || cfg.renderer;
        const previous=old && cfg.contracts?.[old];
        items.push({type:target,node:item.id,old,previous,label:(target==='analysis'?'加入 ':'绑定 ')+item.data.label+(old?' · 当前 '+old:'')});
      }
    }
    return items;
  }
  function configFor(original,kind,id,type,contract) {
    if(kind==='builtin')return {...original,tool:id};
    if(kind!=='mcp')return {...original,renderer:id};
    const lock=contract?{[id]:contract}:{};
    if(type==='analysis'){
      const cfg={...original,tools:[...(original.tools||[]),id]};
      if(contract)cfg.contracts={...cfg.contracts,...lock};
      return cfg;
    }
    const cfg={...original,binding:id};
    if(contract)cfg.contracts=lock;else delete cfg.contracts;
    return cfg;
  }
  async function choose(resource,dialog,endpoint){
    const {id,label,kind}=resource, mcp=kind==='mcp';
    const workbench=window.DesktopWorkbench, scope=AnalysisMode.capture();
    const {layer,body}=dialog('加入工作流');
    layer.classList.add('workflow-tool-target');
    node(body,'strong',label || id);
    const status=node(body,'p','正在核对流程和授权…','hint');status.role='status';
    const choices=node(body,'div','','wf-tool-fields');
    const retry=button(body,'重新读取',load);
    const current=()=>layer.open && AnalysisMode.current(scope);
    async function load(){
      retry.hidden=true;choices.replaceChildren();
      try{
        const [catalog,tools,spec]=await Promise.all([
          api(endpoint,'GET',undefined,AbortSignal.timeout(10000),{...scope,mode:'professional'}),
          mcp?ToolsCenter.loadMcpChoices():{},ToolsCenter.loadWorkflowCatalog(),
        ]);
        if(!current())return;
        const def=tools.definitions?.[id], authorized={...tools.bindings,...tools.agent_tools};
        if(mcp?(!Object.hasOwn(authorized,id) || def?.available===false || !def?.contract):!Object.hasOwn(spec.nodes[kind==='builtin'?'tool':kind]?.options||{},id))
          throw Error(def?.reason || '当前授权不可用，请在工具中心核对服务和主 Agent 权限。');
        const initial=workbench.canvasSnapshot();
        const flows=[];
        const include=(name,snapshot,variable,open)=>{
          const items=destination(snapshot,resource,tools.bindings,variable,def);
          if(items.length)flows.push({name,items,open});
        };
        include('当前画布 · '+(initial.definition?.name||'本机草稿'),initial,workbench.variableDraft(),null);
        function other(definition,empty=false){
          const key=definition?'.'+definition.id+'.'+definition.revision:empty?'.blank':'';
          const read=name=>AnalysisMode.read(name+key,'professional');
          const saved=read('workflow-draft');
          const graph=saved?.graph || read('workflow') || definition?.graph || {nodes:[]};
          const name=definition?definition.name+' · '+definition.revision.slice(0,8):empty?'本机通用画布':'本机预测画布';
          include(name,{graph,edits:saved?.fields || definition?.draft_edits||[]},
            graph.nodes.length?WorkflowNodeUI.isVariable(graph):empty,{definition,empty});
        }
        if(mcp && (initial.definition || !workbench.variableDraft()))other(null,true);
        if(initial.definition || workbench.variableDraft())other(null);
        for(const item of catalog.items)if(!initial.definition || initial.definition.id!==item.id || initial.definition.revision!==item.revision)other(item);
        if(!flows.length)throw Error('暂无可用的目标流程。请先在专业模式添加节点或保存表单。');
        const flow=row(choices,'目标流程',Object.fromEntries(flows.map((item,i)=>[i,item.name])),'0');
        flow.dataset.toolTarget='flow';
        const target=row(choices,'目标节点',{});
        target.dataset.toolTarget='node';
        const apply=button(choices,'应用到草稿',()=>{
          if(!current())return;
          const {items,open}=flows[flow.value], item=items[target.value];
          if(item.old===id && item.previous && item.previous!==def?.contract &&
            !confirm('已保存的工具契约与当前版本不同。确认绑定到当前版本并检查参数吗？'))return;
          if(item.old && item.old!==id && !confirm('将替换绑定 '+item.old+'。已有参数和连线会保留，请重新核对。继续吗？'))return;
          if(workbench.canvasSnapshot().source!==initial.source){
            status.textContent='当前画布已变化，请重新读取。';retry.hidden=false;return;
          }
          layer.close();
          window.ConsoleNavigation.navigate('workflow-canvas');
          if(!AnalysisMode.sameOwner(scope) || location.hash!=='#workflow-canvas')return;
          if(open && !workbench.useDefinition(open.definition,{empty:open.empty})){
            notice('未能打开目标流程，请在画布重试。',true);return;
          }
          const now=workbench.canvasSnapshot();
          const valid=destination(now,resource,tools.bindings,workbench.variableDraft(),def)
            .some(x=>x.type===item.type && x.node===item.node && x.old===item.old && x.previous===item.previous);
          if(!valid){notice('目标草稿已变化，请保存节点后重新选择。',true);return;}
          workbench.applyWorkflowTool(item,resource,def?.contract);
        });
        apply.className='btn primary';
        flow.oninput=()=>{
          target.replaceChildren(...flows[flow.value].items.map((item,i)=>new Option(item.label,String(i))));
        };
        flow.oninput();
        status.textContent='仅修改草稿。未保存表单的节点暂不可选。请核对参数、连线，再保存流程。';
        flow.focus();
      }catch(error){if(current()){status.textContent=error.message;retry.hidden=false;}}
    }
    await load();
  }
  return {settings,choose,retrieval,receipt,configFor,bindingInfo,schemaInfo};
})();
