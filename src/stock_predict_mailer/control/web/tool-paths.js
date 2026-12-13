/* Paths are relative to a single upstream variable. Never evaluate a JS expression. */
window.ToolPaths = (() => {
  const types={string:'文本',object:'对象',number:'数值',integer:'整数',boolean:'布尔',array:'数组',null:'空值'};
  const typeLabel=item=>item.types.map(kind=>types[kind] || kind).join('/') || '类型未知';
  function pathError(raw,kind) {
    if(!raw)return '';
    const parts=raw.match(/[A-Za-z_\u4e00-\u9fff][A-Za-z0-9_\u4e00-\u9fff-]{0,63}|\[(?:0|[1-9][0-9]{0,3})\]/g) || [];
    if(parts.map((part,i)=>i && part[0]!=='['?'.'+part:part).join('')!==raw)
      return '路径格式无效。示例 facts[0].id，索引为 0 至 9999。';
    if(raw.length>200 || parts.length>8)return '路径最多 8 层、200 个字符。';
    if(kind==='list' && raw[0]!=='[')return '列表路径请从数组序号开始，例如 [0].id。';
    if(kind==='object' && raw[0]==='[')return '对象路径请从字段名开始。';
    if(parts.some(part=>['constructor','prototype','__proto__'].includes(part)))return '该字段受保护。';
    return '';
  }
  function mount({row,field,initial,refs,graph,control,load,scope}) {
    const host=document.createElement('div');
    host.className='tm-path';
    row.append(host);
    const choices=control(host,'输出字段','select','');
    const path=control(host,'字段路径（可选）','input',initial.path);
    path.placeholder='留空传整个变量';
    path.spellcheck=false;
    path.maxLength=200;
    const hint=document.createElement('small');
    hint.role='status';
    host.append(hint);
    const missing=control(host,'字段缺失时','select',initial.missing || 'error',
      {error:'报错并停止',omit:'省略此参数',null:'传入 null'});
    let options=[], notice='', sequence=0;
    const read=()=>{
      const value=path.value.trim();
      return value?{path:value,...(missing.value==='error'?{}:{missing:missing.value})}:{};
    };
    function sync() {
      const raw=path.value.trim();
      const issue=pathError(raw,refs.find(item=>item.ref===field.value)?.type);
      path.setAttribute('aria-invalid',String(Boolean(issue)));
      path.dataset.pathError=issue;
      const selected=options.find(item=>item.path===raw.replace(/\[\d+\]/g,'[0]'));
      choices.value=options.some(item=>item.path===raw)?raw:'';
      missing.parentElement.hidden=!raw;
      hint.classList.toggle('tm-error',Boolean(issue));
      hint.textContent=issue || (selected?'声明类型 · '+typeLabel(selected)+'。':notice)+
        (raw.includes('[')?'数组从 0 开始，可修改序号。':'');
    }
    async function update(clear) {
      const id=++sequence;
      if(clear){delete path.dataset.pathError;path.removeAttribute('aria-invalid');path.value='';missing.value='error';}
      const ref=refs.find(item=>item.ref===field.value);
      host.hidden=!path.value && !['object','list','any'].includes(ref?.type);
      if(host.hidden)return;
      options=[];
      choices.parentElement.hidden=true;
      const example=ref?.type==='list'?'[0].id':'facts[0].id';
      const manual='可手填路径，例如 '+example+'。';
      notice=manual;
      sync();
      if(ref?.kind!=='tool' || !ref.ref.endsWith('.value'))return;
      const binding=graph.nodes.find(node=>node.id===ref.ref.split('.')[0])?.data.config.binding;
      if(!binding)return;
      const valid=()=>sequence===id && row.isConnected && AnalysisMode.current(scope);
      try {
        const info=await load({binding},scope);
        if(!valid())return;
        options=info.paths || [];
        if(options.length) {
          choices.replaceChildren(new Option('选择字段填入路径',''),
            ...options.map(item=>new Option(item.path+' · '+typeLabel(item),item.path)));
          choices.parentElement.hidden=false;
          notice='可选择字段，也可手填路径。';
        } else notice=(info.notice || '暂无可选字段。')+manual;
      } catch(error) {
        if(!valid())return;
        notice=error.message+' '+manual;
      }
      sync();
    }
    choices.oninput=()=>{path.value=choices.value;sync();};
    path.oninput=sync;
    field.addEventListener('input',()=>update(true));
    update(false);
    return read;
  }
  function describe(group,graph,target) {
    const seen=new Set(), tools=[];
    function visit(id) {
      if(seen.has(id))return;
      seen.add(id);
      for(const edge of graph.edges)if(edge.target===id)visit(edge.source);
      const data=graph.nodes.find(item=>item.id===id)?.data;
      if(data?.type==='tool' && data.enabled!==false)tools.push(data.label || id);
    }
    visit(target);
    if(tools.length<2)return;
    const line=document.createElement('p');
    line.className='tm-chain';
    line.textContent='涉及 '+tools.length+' 个工具节点 · '+tools.join('、')+'。实际调用取决于分支和权限。';
    group.append(line);
  }
  return {mount,describe,pathError};
})();
