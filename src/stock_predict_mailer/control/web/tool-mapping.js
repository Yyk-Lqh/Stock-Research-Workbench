/* Tool editing and non-executing previews for the variable workflow canvas. */
window.ToolMapping = (() => {
  function add(parent, tag, caption='', cls='') {
    const element = document.createElement(tag);
    element.textContent = caption;
    if (cls) element.className = cls;
    parent.append(element);
    return element;
  }
  function button(parent, caption, run) {
    const el = add(parent,'button',caption,'btn tiny');
    el.type = 'button';
    el.onclick = run;
    return el;
  }
  function inspect(body, scope) {
    return api('workflows/tools/arguments','POST',body,AbortSignal.timeout(10000),scope);
  }
  function editor({host,inputs,node,graph,cfg,refs,control,refField}) {
    const scope = AnalysisMode.capture();
    const wired = graph.edges.some(edge=>edge.target===node.id && edge.input==='source');
    const mode = control(inputs,'参数方式','select',Array.isArray(cfg.bindings)?'mapped':'object',
      {object:'整对象',mapped:'逐项映射'});
    mode.dataset.configKey='argumentMode';
    const object = add(inputs,'div','','tm-object');
    const source = refField(object,'参数对象（可留空）',refs,cfg.source,'object');
    source.dataset.configKey='source';
    source.disabled=wired;
    add(object,'p',wired?'已连接参数对象端口。切换为逐项映射前请移除此连线。':'留空时传入空对象 {}。','hint');
    if(wired) mode.options[1].disabled=true;
    const list = add(inputs,'div','','tm-map');
    const rows = add(list,'div');
    const tools = add(list,'div','','tm-buttons');
    const plus = button(tools,'添加参数',()=>append('','',true));
    const required = button(tools,'填入必填项',()=>{
      const existing = new Set(entries().map(item=>item.name));
      for (const field of fields) {
        if (field.required && !existing.has(field.name) && validName(field.name)) append(field.name,'',false);
      }
      changed();
    });
    const note = add(list,'p','','hint');
    const select = control(host,'授权工具','select','',{'':'请选择'});
    select.dataset.configKey='binding';
    if (cfg.binding) select.add(new Option(WorkflowLinks.toolName(cfg.binding),cfg.binding,true,true));
    const status = add(host,'p','','hint');
    status.role='status';
    const schema = add(host,'div','','tm-schema');
    const pinInfo = add(host,'div');
    const pins = {...cfg.contracts};
    let definitions = {};
    const refresh = button(host,'刷新工具',load);
    const recovery=ToolRecovery.editor(host,cfg,select,control);
    let fields=[], sequence=0;
    const validName = value=>/^[A-Za-z_][A-Za-z0-9_]{0,39}$/.test(value);
    const changed = ()=>mode.dispatchEvent(new Event('input',{bubbles:true}));
    const entries = ()=>Array.from(rows.children,row=>({
      name:row.querySelector('input').value.trim(),source:row.querySelector('select').value,...row.readPath()
    }));
    function sync() {
      object.hidden=mode.value!=='object';
      list.hidden=!object.hidden;
      plus.disabled=rows.children.length>=12;
      const names=entries().map(item=>item.name);
      const missing=fields.filter(item=>item.required && !names.includes(item.name));
      required.disabled=plus.disabled || !missing.some(item=>validName(item.name));
      note.textContent=missing.length?'待映射的必填项 · '+missing.map(item=>item.name).join('、'):'最多 12 项，参数名与工具声明保持一致。';
    }
    function append(name,ref,notify,initial={}) {
      if(rows.children.length>=12)return;
      const row=add(rows,'div','','tm-row');
      const input=control(row,'参数名','input',name);
      input.placeholder='例如 subject';
      input.maxLength=40;
      const remove=button(row,'移除',()=>{row.remove();changed();});
      remove.setAttribute('aria-label','移除参数 '+(name||''));
      input.oninput=sync;
      const field=refField(row,'上游变量',refs,ref);
      field.setAttribute('aria-label','上游变量');
      row.readPath=ToolPaths.mount({row,field,initial,refs,graph,control,load:inspect,scope});
      if(notify){changed();input.focus();}
    }
    for(const item of cfg.bindings||[])append(item.name,item.source,false,item);
    mode.addEventListener('input',sync);
    sync();
    async function describe() {
      const ticket=++sequence, binding=select.value;
      const valid=()=>ticket===sequence && select.isConnected && AnalysisMode.current(scope);
      fields=[];schema.replaceChildren();pinInfo.replaceChildren();sync();
      WorkflowToolFields.bindingInfo(pinInfo,binding,definitions[binding],pins,()=>{describe();changed();});
      if(!binding){status.textContent='请选择已授权的只读工具。';return;}
      status.textContent='正在读取本地参数说明…';
      try {
        const data=await inspect({binding},scope);
        if(!valid())return;
        fields=data.inputs;
        status.textContent=data.notice || (fields.length?'本地参数说明':'未声明可展示的输入字段。');
        for(const field of fields) {
          const line=add(schema,'div');
          add(line,'code',field.name);
          add(line,'span',(field.types.join('/')||'JSON')+' · '+(field.required?'必填':'可选'));
        }
        sync();
      } catch(error){if(valid())status.textContent=error.message;}
    }
    async function load() {
      const ticket=++sequence;
      refresh.disabled=true;
      status.textContent='正在读取授权工具…';
      try {
        const {bindings,agent_tools,definitions:catalog}=await ToolsCenter.loadMcpChoices();
        if(ticket!==sequence || !select.isConnected || !AnalysisMode.current(scope))return;
        definitions=catalog || {};
        const available={...bindings,...agent_tools}, selected=select.value;
        select.replaceChildren(new Option('请选择',''),...Object.entries(available).map(([id,label])=>new Option(label,id)));
        if(selected && !Object.hasOwn(available,selected)){
          select.add(new Option('授权已失效 · '+WorkflowLinks.toolName(selected),selected));
        }
        select.value=selected;
        await describe();
      } catch(error){if(ticket===sequence)status.textContent='工具读取失败。'+error.message;}
      finally{refresh.disabled=false;}
    }
    select.oninput=describe;
    load();
    return draft=>{
      const binding=select.value;
      const pin=pins[binding];
      if(!draft && pin && pin!==definitions[binding]?.contract)throw Error('契约已变更，请核对参数并确认绑定。');
      const base={binding,...(pin?{contracts:{[binding]:pin}}:{})};
      if(mode.value==='object')return {...base,...recovery(draft),...(source.value?{source:source.value}:{})};
      const bindings=entries();
      if(!draft){
        const badPath=rows.querySelector('.tm-path input[data-path-error]:not([data-path-error=""])');
        if(badPath){badPath.focus();throw Error(badPath.dataset.pathError);}
        if(wired)throw Error('请先移除参数对象连线。');
        if(!bindings.length)throw Error('请至少映射一个参数。');
        if(bindings.some(item=>!validName(item.name)||!item.source))throw Error('请填写有效的参数名并选择上游变量。');
        if(new Set(bindings.map(item=>item.name)).size!==bindings.length)throw Error('参数名不能重复。');
      }
      return {...base,bindings,...recovery(draft)};
    };
  }

  function output(host,value) {
    const body=typeof value==='string'?value:JSON.stringify(value,null,2);
    const pre=add(host,'pre',body,'tm-json');
    if(body.length>250){
      const toggle=button(host,'展开摘要',()=>{
        const open=pre.classList.toggle('tm-expanded');
        toggle.textContent=open?'收起摘要':'展开摘要';
        toggle.setAttribute('aria-expanded',String(open));
      });
      toggle.setAttribute('aria-expanded','false');
    }
    if(body.includes('…'))add(host,'small','长内容已节选。','hint');
    pre.tabIndex=0;
    pre.setAttribute('aria-label','JSON 摘要');
  }
  function requestEditor(form,graph,field) {
    const specs=graph.nodes.find(item=>item.data.type==='input')?.data.config.fields || [];
    const json=()=>{
      const data=JSON.parse(field.value);
      if (!data || typeof data!=='object' || Array.isArray(data)) throw Error('测试任务应为 JSON 对象。');
      return data;
    };
    if(specs.some(item=>['file','file_list'].includes(item.type)))return json;
    const label=field.closest('label');
    const host=document.createElement('section');
    host.className='tm-test';
    label.before(host);
    const panel=add(host,'div');
    const status=add(host,'div','','tm-error');
    status.role='status';
    let visual=false, original, message, inputs;
    function read(){
      return visual?{...original,message:message.value,parameters:inputs.read()}:json();
    }
    const toggle=button(host,'编辑 JSON',()=>{
      try{
        if(visual){
          if(panel.dataset.changed)field.value=JSON.stringify(read(),null,2);
          visual=false;panel.hidden=false;panel.replaceChildren();
          field.disabled=false;label.hidden=false;
          toggle.textContent='按字段填写';
        }else draw();
        status.textContent='';
        field.dispatchEvent(new Event('input',{bubbles:true}));
      }catch(error){status.textContent=error.message;}
    });
    function draw(){
      original=json();
      const parameters=original.parameters??{};
      if(typeof parameters!=='object' || Array.isArray(parameters) ||
          Object.keys(parameters).some(key=>!specs.some(spec=>spec.name===key && !spec.prefill)))
        throw Error('参数不符合字段定义，请继续编辑 JSON。');
      message=add(add(panel,'label','测试需求'),'input');
      message.placeholder='输入本轮问题（可选）';
      message.value=original.message??'';
      inputs=WorkflowNodeUI.runFields(panel,specs,parameters,{showPrefill:true,idPrefix:'tm-test-'});
      for(const input of panel.querySelectorAll('[name]'))input.removeAttribute('name');
      delete panel.dataset.changed;
      panel.oninput=()=>{panel.dataset.changed='true';};
      field.disabled=true;label.hidden=true;visual=true;
      toggle.textContent='编辑 JSON';
    }
    draw();
    return read;
  }
  function debug(form,node,snapshot,scope) {
    const binding=node.data.config.binding;
    form.querySelector('[type=submit]').className='btn primary';
    form.querySelector('[data-close]').className='btn';
    const group=document.createElement('section');
    group.className='tm-preview';
    form.querySelector('[type=submit]').before(group);
    add(group,'strong',WorkflowLinks.toolName(binding));
    add(group,'p','预览只读取本地输入，不执行上游或工具。运行节点测试会执行实际调用。','hint');
    ToolPaths.describe(group,snapshot(),node.id);
    const policy=node.data.config.recovery;
    if(policy)add(group,'p','仅运行至当前节点。'+(policy.retries?'临时故障最多重试 '+policy.retries+' 次。':'')+
      '测试备用工具或人工处理分支请运行完整流程。','hint');
    const action=button(group,'预览请求',check);
    const result=add(group,'div');
    result.role='status';
    const field=form.elements.request;
    field.spellcheck=false;
    const read=node.data.config.arguments?()=>JSON.parse(field.value):requestEditor(form,snapshot(),field);
    let ticket=0;
    form.addEventListener('input',()=>{
      ticket++;result.replaceChildren();action.disabled=false;
    });
    async function check() {
      const id=++ticket, text=field.value;
      const valid=()=>id===ticket && text===field.value && form.closest('dialog')?.open && AnalysisMode.current(scope);
      action.disabled=true;
      result.textContent='正在检查参数…';
      try {
        const raw=read();
        const request={message:raw.message,parameters:raw.parameters,tools:AnalysisMode.read('tools')?AnalysisMode.tools():raw.tools};
        const info=await inspect({binding,graph:snapshot(),node:node.id,request},scope);
        if(!valid())return;
        result.replaceChildren();
        add(result,'p','参数来源 · '+info.source);
        if(info.arguments!==null)output(result,info.arguments);
        if(info.notice)add(result,'p',info.notice,'hint');
        for(const item of info.errors)add(result,'p',item,'tm-error');
        for(const item of info.warnings)add(result,'p',item,'hint');
        if(!info.errors.length && !info.pending.length)add(result,'p','请求摘要已生成，敏感字段按名称隐藏。','hint');
      } catch(error){
        if(valid())result.textContent=error instanceof SyntaxError?'测试任务需要有效的 JSON。':error.message;
      } finally {if(id===ticket)action.disabled=false;}
    }
    return read;
  }
  return {editor,debug,output};
})();