/* Link saved references to the editor. Only the normal canvas save can publish edits. */
window.WorkflowLinks = (() => {
  function add(host, tag, label, cls) {
    const el = document.createElement(tag);
    el.textContent = label;
    if (cls) el.className = cls;
    host.append(el);
    return el;
  }
  function button(host, label, click, cls='btn tiny') {
    const el = add(host,'button',label,cls);
    el.type = 'button';
    el.onclick = click;
    return el;
  }

  function references(host, flow, context) {
    const {data, change} = context;
    const latest = flow.origins.includes('current');
    if (!latest) add(host,'p','触发器固定的历史版本，仅供查看。','hint');
    for (const node of flow.nodes) {
      const line = add(host,'div','','wl-ref');
      const ref = {agent:'Agent 候选',direct:'直接绑定'}[node.reference];
      const info = add(line,'div',ref ? node.label + ' · ' + ref : node.label);
      for (const name of node.uses) {
        const check = node.compatibility?.[name];
        if (check) {
          const line = add(info,'p',name + ' · ' + (!data.enabled ? '服务已停用' : check.message),
            check.status==='matched'?'pd-ok':'pd-warning');
          line.dataset.contractState=check.status;
          continue;
        }
        const tool = data.tools?.find(item=>item.name===name);
        const explicit = data.kind==='mcp' && !['邮件配置','按主 Agent 授权动态选择'].includes(name);
        const warning = !explicit ? '' : !data.enabled ? '服务已停用' :
          !tool ? '工具已移除' : tool.effect!=='read' ? '缺少只读授权' : !tool.main ? '主 Agent 未获授权' : '';
        add(info,'p',name + (explicit ? ' · ' + (warning || '已授权只读') : ''),warning?'pd-warning':'hint');
      }
      if (latest && !change) {
        button(line,'定位节点',event=>locate(event.currentTarget,flow,node,context));
      }
    }
  }

  async function locate(trigger, flow, node, {scope, visible, dialog, status}) {
    if (!visible() || trigger.disabled) return;
    trigger.disabled = true;
    status.textContent = '正在核对保存版本…';
    try {
      const saved = await api('workflows/definitions/'+encodeURIComponent(flow.id),'GET',undefined,
        AbortSignal.timeout(10000),{...scope,mode:'professional'});
      if (!visible()) return;
      if (saved.id!==flow.id || saved.revision!==flow.revision || !saved.graph.nodes.some(item=>item.id===node.id))
        throw Error('保存版已变化，请重新检查引用。');
      dialog.close();
      for (const layer of document.querySelectorAll('dialog.plugin-workspace[open],dialog[aria-labelledby="plugin-title-hall"][open],dialog.workflow-issues[open]'))
        layer.close();
      ConsoleNavigation.navigate('workflow-canvas');
      const editor = window.DesktopWorkbench;
      if (!AnalysisMode.sameOwner(scope) || !editor.useDefinition(saved)) {
        notice('画布暂时无法打开，请重试。',true);
        return;
      }
      if (!editor.focusReference(node.id)) {
        notice('本机草稿中找不到该节点，已保留草稿。',true);
        return;
      }
      await editor.checkWorkflow({show:true});
    } catch (error) {
      if (visible()) status.textContent = error.message;
      else if (AnalysisMode.sameOwner(scope)) notice(error.message,true);
    } finally { trigger.disabled = false; }
  }

  function dependencies(dialog, rows, editor) {
    const blocked = rows.filter(row=>row.status==='blocked').length;
    add(dialog,'h4','工具依赖 · '+rows.length+' 项'+(blocked?' · '+blocked+' 项受阻':''));
    add(dialog,'p','按当前工作区和本轮选择检查。点击条目定位节点。','hint');
    for (const row of rows) {
      const node = editor.nodeById(row.node);
      if (!node) continue;
      const link = button(dialog,[node.data.label,row.name,row.message].join(' · '),()=>{
        dialog.close();
        editor.focus(row.node);
      },'btn desktop-flow-issue');
      link.dataset.dependency = row.status;
      link.dataset.severity = row.status==='blocked'?'error':row.status;
      if (row.renderer) button(dialog,'插件详情',()=>PluginDetails.open('plugin',row.renderer));
      if (!row.binding) continue;
      const actions = add(dialog,'div','','wl-actions');
      button(actions,'服务详情',()=>ToolsCenter.service({id:row.binding.split(':')[0]}));
      if (row.status==='blocked' && row.current_contract && replacement(node.data,row.binding,row.binding))
        button(actions,'重新绑定',()=>choose(dialog,actions,node,row,editor,true));
      button(actions,'替换工具',()=>choose(dialog,actions,node,row,editor));
    }
    button(dialog,'重新检查授权',()=>{dialog.close();editor.check({show:true});},'btn');
  }

  const replacement = (...args)=>WorkflowBindingPreview.replacement(...args);

  async function choose(dialog, actions, node, row, editor, rebind=false) {
    dialog.querySelector('.wl-choice')?.remove();
    const box = add(actions,'section','','wl-choice');
    const scope = AnalysisMode.capture();
    const active = () => dialog.open && box.isConnected && AnalysisMode.current(scope);
    const editable = () => editor.current(editor.graph) && !editor.pending(row.node);
    const read = () => api('workflows/tools/mcp','GET',undefined,AbortSignal.timeout(8000),scope);
    add(box,'strong',node.data.label+' · '+row.name);
    const status = add(box,'p','正在读取主 Agent 的只读授权…','hint');
    status.role = 'status';
    const stale = '请先提交节点参数，再重新检查授权。';
    box.scrollIntoView({block:'nearest'});
    if (!editable()) {status.textContent = stale; return;}
    try {
      const {bindings:choices} = await read();
      if (!active()) return;
      const entries = Object.entries(choices).filter(([id])=>(id===row.binding)===rebind && replacement(node.data,row.binding,id));
      if (!entries.length) {
        status.textContent = '没有可替换的只读工具。已排除节点中已有或停用的工具，请核对服务和主 Agent 授权。';
        return;
      }
      status.textContent = rebind ? '保留工具、参数与连线。确认后仅更新本机草稿的契约指纹，可撤销。' : '保留原参数和连线，请核对新工具的输入输出。仅修改本机草稿，可撤销，保存后才会生成新版本。';
      if (node.data.config.allowed_tools) add(box,'p','请同步核对上游传入的工具 ID 列表。','pd-warning');
      const select = add(box,'select','');
      select.setAttribute('aria-label','替换为只读工具');
      select.add(new Option('选择已授权的只读工具',''));
      for (const [id,label] of entries) select.add(new Option(label+' · '+id.split(':')[0].slice(0,8),id));
      const panel = add(box,'div','','wl-check');
      panel.setAttribute('aria-live','polite');
      let request = 0, reviewed;
      const inspect = after=>api('workflows/tools/replacement','POST',{
        ...WorkflowBindingPreview.request(editor.snapshot(),rebind),node:row.node,before:row.binding,after
      },AbortSignal.timeout(8000),scope);
      const apply = button(box,'应用并重新校验',async()=>{
        const id = select.value;
        if (!id || !active() || !reviewed || reviewed.id!==id) return;
        select.disabled = apply.disabled = true;
        try {
          const {bindings:latest, definitions} = await read();
          if (!active()) return;
          if (!editable()) throw Error(stale);
          const fresh = await inspect(id);
          if (!active()) return;
          if (!editable() || id!==select.value || fresh.revision!==reviewed.revision || fresh.errors.length)
            throw Error('参数来源或工具契约已变化，请重新选择。');
          const config = replacement(node.data,row.binding,id);
          if (!config || !Object.hasOwn(latest,id) || latest[id]!==choices[id])
            throw Error('工具或授权已变化，请重新选择。');
          const contract = definitions?.[id]?.contract;
          if (!contract || rebind && (contract!==row.current_contract || contract!==fresh.current_contract))
            throw Error('工具契约已变化，请重新检查授权。');
          config.contracts = {...config.contracts, [id]:contract};
          if (!rebind) delete config.contracts[row.binding];
          const nodes = editor.graph.nodes.map(item=>item.id===row.node ? {...item,data:{...item.data,config}} : item);
          dialog.close();
          editor.focus(row.node);
          editor.replace(nodes,rebind);
          await editor.check({show:true});
        } catch (error) {
          if (active()) {
            reviewed = null;
            select.value = '';
            panel.replaceChildren();
            add(panel,'p',error.message,'wl-error');
          }
        } finally { select.disabled = false; }
      },'btn tiny primary');
      apply.disabled = true;
      select.onchange = async()=>{
        const ticket = ++request, id = select.value;
        reviewed = null;
        apply.disabled = true;
        panel.replaceChildren();
        if (!id) return;
        const valid = ()=>active() && ticket===request && select.value===id;
        panel.textContent = '正在检查本地契约…';
        try {
          const info = await inspect(id);
          if (!valid()) return;
          if (!editable()) throw Error(stale);
          const blocked = info.errors.length>0;
          panel.replaceChildren();
          if (rebind && info.current_contract!==row.current_contract) throw Error('契约已变化，请重新检查授权。');
          add(panel,'strong',(rebind?'当前契约 · '+row.current_contract.slice(0,12)+' · ':'候选工具 · ')+(blocked?'存在冲突，暂不能替换':info.warnings.length?'需要核对':'未发现静态冲突'));
          add(panel,'p','参数来源 · '+info.source);
          WorkflowBindingPreview.fields(panel,info);
          add(panel,'p','下游引用 · '+(info.downstream.join('、')||'未发现'));
          for (const issue of info.errors) add(panel,'p',issue,'wl-error');
          for (const note of info.warnings) add(panel,'p',note,'hint');
          if (!blocked) {
            reviewed = {id,revision:info.revision};
            apply.disabled = false;
          }
          if (rebind) {
            box.tabIndex = -1;
            box.focus({preventScroll:true});
            box.scrollIntoView({block:'start'});
          } else panel.scrollIntoView({block:'nearest'});
        } catch (error) {
          if (!valid()) return;
          panel.replaceChildren();
          add(panel,'p','检查失败。'+error.message,'wl-error');
          button(panel,'重试检查',()=>select.onchange());
        }
      };
      button(box,'取消',()=>box.remove());
      box.scrollIntoView({block:'nearest'});
      if (rebind) {
        select.hidden = true;
        select.value = row.binding;
        select.onchange();
      } else select.focus({preventScroll:true});
    } catch (error) { if (active()) status.textContent = error.message; }
  }
  function toolType(data) {
    const binding = data?.config?.binding;
    if (data?.type!=='tool' || !binding) return '';
    return binding==='stock:daily_bars' ? '行情插件' : 'MCP 工具';
  }
  function toolName(binding, historical=false) {
    if (binding==='stock:daily_bars') return '行情插件 · 沪深日线';
    if (typeof binding!=='string' || !binding.includes(':')) return '待配置 · 授权工具';
    const [id,name] = binding.split(':');
    const service = historical ? null : servers.find(item=>item.id===id);
    return (service?.name || 'MCP '+id.slice(0,8))+' · '+name;
  }
  return {references,dependencies,toolType,toolName};
})();
