/* Shared by workflow LLMs, both Agent editors, model classifiers and extractors. */
window.WorkflowModelControls = (() => {
  const names = {
    temperature:'温度', max_tokens:'最大标记', max_completion_tokens:'最大标记', top_p:'Top P',
    enable_thinking:'思考模式', reasoning_effort:'思考强度', enable_search:'联网搜索',
    enable_read_url:'读取链接', safety_check:'内容安全检查', enable_title:'生成会话标题',
    frequency_penalty:'频率惩罚', presence_penalty:'存在惩罚', stop:'停止序列'
  };
  const efforts = ['none','minimal','low','medium','high','xhigh','max'];
  const notify = field => field.dispatchEvent(new Event('input',{bubbles:true}));
  const lines = raw => raw.split('\n').filter(Boolean);
  const tokenKey = key => key.startsWith('max_');
  const boolKey = key => key.startsWith('enable_');
  const nativeOnly = ['enable_read_url','enable_title','safety_check'];
  const privateKeys = ['enable_search',...nativeOnly];
  const propagation = new WeakMap();
  // Only generation parameters are reusable. Never extend a node's network access.
  const common = params=>Object.fromEntries(Object.keys(names).filter(key=>!privateKeys.includes(key) &&
    params?.[key]!==undefined).map(key=>[key,params[key]]));
  const same = (a,b)=>JSON.stringify(common(a))===JSON.stringify(common(b));

  function save(form,nodes,updated) {
    const config=updated.data.config;
    const targets=config.shared_model && propagation.get(form)?.(config);
    const message=targets?.size?'已同步 '+targets.size+' 个节点的生成参数，可撤销。':'节点配置已更新';
    return {message,nodes:nodes.map(item=>{
      if(item.id===updated.id)return updated;
      if(!targets?.has(item.id))return item;
      const next={...item.data.config};
      const parameters=structuredClone(common(config.parameters));
      for(const key of privateKeys)if(next.parameters?.[key]!==undefined)parameters[key]=next.parameters[key];
      if(Object.keys(parameters).length)next.parameters=parameters;
      else delete next.parameters;
      return {...item,data:{...item.data,config:next}};
    })};
  }

  function button(parent, label, run) {
    const item = text(parent,'button',label);
    item.type='button';item.onclick=run;
    return item;
  }

  function mount(host, output, cfg, catalog, {element,control,checkbox}) {
    const form = host.closest('form');
    const summary = text(host,'div','','workflow-param-summary');
    const count = text(summary,'strong','参数');
    const reset = button(summary,'恢复继承',()=>{
      for(const item of fields.values())item.clear();
      notify(reset);
    });
    reset.title='仅清除本节点的生成参数覆盖，保留模型、提示词和输出格式';
    const info = text(host,'p','','hint workflow-param-info');
    info.role='status';
    const fields = new Map();
    let formatSync,nativeMode=false;
    for(const [key,label] of Object.entries(names)) {
      const row = text(host,'div','','workflow-llm-param');
      row.dataset.parameter=key;
      const saved = cfg.parameters?.[key];
      const toggle = checkbox(row,label,saved!==undefined);
      toggle.setAttribute('aria-label','覆盖 · '+label);
      const boolean = boolKey(key), stop = key==='stop';
      const choices = boolean?{true:'开启',false:'关闭'}:
        key==='reasoning_effort'?Object.fromEntries(efforts.map(name=>[name,name])):
        key==='safety_check'?{low:'默认 · low',high:'加强 · high'}:null;
      const numeric = !choices && !stop;
      row.classList.toggle('numeric',numeric);
      row.classList.toggle('multiline',stop);
      const field = control(row,'',choices?'select':stop?'textarea':'input',
        stop && Array.isArray(saved)?saved.join('\n'):saved,choices);
      field.dataset.configKey='parameters.'+key;
      field.dataset.modelValidation='';
      field.setAttribute('aria-label',label);
      let slider, pair;
      if(numeric) {
        field.type='number';field.step=tokenKey(key)?'1':'any';
        slider=element('input');slider.type='range';slider.step=tokenKey(key)?'1':'0.01';
        slider.setAttribute('aria-label',label+'滑块');
        row.insertBefore(slider,field.parentElement);
        slider.oninput=event=>{
          event.stopPropagation();
          field.value=slider.value;notify(field);
        };
      } else if(boolean) {
        field.parentElement.hidden=true;
        const group = text(row,'div','','workflow-llm-boolean');
        group.role='group';group.setAttribute('aria-label',label);
        pair = ['true','false'].map(value=>{
          const option=button(group,value==='true'?'True':'False',()=>{
            field.value=value;notify(field);
          });
          option.setAttribute('aria-label',label+(value==='true'?' · 开启':' · 关闭'));
          return {value,option};
        });
      } else if(stop) {
        field.rows=2;
        text(row,'small','每行一项，最多 4 项，每项不超过 128 字。','hint');
      }
      const note=text(row,'small','','hint workflow-param-note');
      note.id='model-note-'+crypto.randomUUID();
      for(const el of [toggle,field,slider].filter(Boolean))el.setAttribute('aria-describedby',note.id);
      const item={key,row,field,toggle,numeric,slider,pair,note,stop,boolean,
        clear(){toggle.checked=false;field.value='';},
        set(value){toggle.checked=true;field.value=String(value);},
        value(){
          if(!toggle.checked)return undefined;
          if(boolean)return field.value==='true';
          return stop?lines(field.value):field.value;
        }};
      fields.set(key,item);
      field.addEventListener('input',()=>{toggle.checked=true;alignMode(item);});
      toggle.addEventListener('input',()=>{
        if(!toggle.checked){item.clear();return;}
        const fallback=boolean?true:key==='safety_check'?'high':item.inherited;
        item.set(fallback??'');alignMode(item);
        if(stop)field.focus();
      });
      if(key==='reasoning_effort')addFormat();
    }
    const webFix=button(fields.get('enable_read_url').row,'关闭思考，保留搜索和链接读取',()=>{
      const field=fields.get('enable_thinking').field;
      field.value='false';notify(field);
      fields.get('enable_read_url').pair[0].option.focus();
    });
    webFix.className='workflow-param-web-fix';
    const problems=text(host,'div','','workflow-param-problems');
    const clearInvalid=button(problems,'取消冲突的覆盖',()=>{
      for(const item of fields.values())if(item.invalid)item.clear();
      notify(clearInvalid);
    });
    const limits=text(host,'p','','hint workflow-param-limits');
    const sharing=text(host,'div','','workflow-param-share');
    const from=element('select');from.setAttribute('aria-label','共享参数来源');sharing.append(from);
    const adopt=button(sharing,'沿用所选节点的生成参数',()=>{
      const peer=peers.find(item=>item.id===from.value);
      if(!peer)return;
      const values=common(peer.config.parameters);
      for(const [key,item] of fields)if(!privateKeys.includes(key)){
        if(Object.hasOwn(values,key))item.set(item.stop?values[key].join('\n'):values[key]);
        else item.clear();
      }
      notify(adopt);
    });
    const shareNote=text(sharing,'small','','hint');
    const spread=checkbox(sharing,'保存节点时同步生成参数',false);
    spread.dataset.shareOverrides='';
    let peers=[],group,targets=new Set();
    from.oninput=event=>{event.stopPropagation();refreshSharing();};
    function refreshSharing() {
      const peer=peers.find(item=>item.id===from.value);
      if(!peer)return;
      const params=Object.fromEntries([...fields].map(([key,item])=>[key,
        item.numeric && item.toggle.checked?Number(item.field.value):item.value()]));
      adopt.hidden=same(params,peer.config.parameters);
      const affected=peers.filter(item=>!same(params,item.config.parameters));
      const blocked=affected.find(item=>item.dirty);
      targets=new Set(affected.map(item=>item.id));
      spread.parentElement.hidden=Boolean(blocked) || !targets.size;
      if(spread.parentElement.hidden)spread.checked=false;
      shareNote.textContent=(blocked?'「'+blocked.label+'」有草稿，请先保存该节点。':
        targets.size?'可同步到 '+affected.map(item=>item.label+'（'+item.id+'）').join('、')+'。':'生成参数已一致。')+
        '联网、读取链接、安全检查、标题、提示词和输出格式各自保留。';
    }
    function syncSharing(id){
      peers=id?catalog.sharedNodes?.(id) || []:[];
      sharing.hidden=!peers.length;
      const next=JSON.stringify([id,...peers.map(item=>item.id)]);
      if(next!==group){
        group=next;spread.checked=false;
        from.replaceChildren(...peers.map(item=>new Option(item.label+' · '+item.id,item.id)));
      }
      refreshSharing();
    }
    propagation.set(form,config=>{
      if(!spread.checked || sharing.hidden)return;
      const current=catalog.sharedNodes(config.shared_model);
      const p=config.parameters || {};
      for(const id of targets){
        const item=current.find(node=>node.id===id);
        if(!item || item.dirty)throw Object.assign(Error('共享节点或草稿已变化，请重新核对。'),{field:spread});
        const remote=item.config.parameters || {};
        const controlled=remote.enable_search || remote.enable_read_url || remote.enable_title || remote.safety_check==='high';
        if(nativeMode && (controlled && ['stop','temperature','top_p'].some(key=>key in p) ||
          item.config.inference==='tools' && (p.enable_thinking || p.reasoning_effort && p.reasoning_effort!=='none' || p.top_p!=null) ||
          remote.enable_search && remote.enable_read_url && !(p.enable_thinking===false || p.reasoning_effort==='none')))
          throw Object.assign(Error('与「'+item.label+'」的联网、审核或提取方式冲突，请关闭同步。'),{field:spread});
      }
      return targets;
    });
    function addFormat() {
      const format = output?.querySelector('[data-config-key=format]');
      if(!format) {
        text(host,'p','回复格式 · 此节点按固定 JSON 结构交付结果。','hint workflow-param-contract');
        return;
      }
      const named=output.querySelector('input[type=checkbox]');
      const row=text(host,'div','','workflow-llm-param');
      row.dataset.parameter='format';
      const enabled=checkbox(row,'回复格式',format.value==='json');
      enabled.setAttribute('aria-label','使用 JSON 回复');
      const select=control(row,'','select',format.value,{text:'文本',json:'JSON'});
      select.setAttribute('aria-label','回复格式');
      const note=text(row,'small','','hint');
      const change=mode=>{
        if(mode==='text' && named?.checked){
          named.checked=false;notify(named);
        }
        format.value=mode;notify(format);
      };
      enabled.oninput=event=>{event.stopPropagation();change(enabled.checked?'json':'text');};
      select.oninput=event=>{event.stopPropagation();change(select.value);};
      formatSync=()=>{
        enabled.checked=named?.checked || format.value==='json';
        select.value=enabled.checked?'json':'text';
        note.textContent=named?.checked?'切换为文本将取消 JSON 字段校验。':'';
      };
    }

    function alignMode(item) {
      if(!nativeMode)return;
      const mode=fields.get('enable_thinking'),effort=fields.get('reasoning_effort');
      if(item===effort){
        if(mode.toggle.checked)mode.set(effort.value()!=='none');
        return;
      }
      // Sampling controls advertise a mode change before the user edits them.
      const target=item===mode?mode.value():item.thinkingTarget;
      if(target===undefined)return;
      if(item!==mode)mode.set(target);
      if(effort.toggle.checked && (effort.value()==='none')===target)effort.clear();
    }

    function sync(profile,{service,issue,shared,source}) {
      formatSync?.();
      const rule=profile?.workflow_rules;
      const supports=new Set(rule?.parameters || profile?.supported_parameters || []);
      const native=Boolean(rule), flash=rule?.adapter==='deepseek-flash';
      nativeMode=native;
      const value=name=>fields.get(name).value();
      const defaults=profile?.parameters || {};
      const mapped=profile?.reasoning_effort_map?.[catalog.effort];
      const rawEffort=defaults.reasoning_effort ?? mapped;
      const effort=native?({minimal:'low',medium:'high',xhigh:'high'}[rawEffort] || rawEffort || 'high'):rawEffort;
      const forced=native && form.querySelector('[data-config-key=inference]')?.value==='tools';
      const thinking=value('enable_thinking') ?? (value('reasoning_effort')!=null?value('reasoning_effort')!=='none':
        forced?false:defaults.enable_thinking ?? effort!=='none');
      const web=value('enable_search') || value('enable_read_url');
      const webConflict=flash && !forced && thinking && value('enable_search') && value('enable_read_url');
      webFix.hidden=!webConflict;
      const managed=native && (web || value('enable_title') || value('safety_check')==='high');
      host.toggleAttribute('data-managed',Boolean(managed));
      const completion=supports.has('max_completion_tokens') && (value('max_completion_tokens')!=null ||
        !supports.has('max_tokens') || value('max_tokens')==null && Object.hasOwn(defaults,'max_completion_tokens'));
      const activeToken=completion?'max_completion_tokens':'max_tokens';
      const defaultTemp=native && !profile.supported_parameters?.includes('temperature')?1:catalog.globalTemperature ?? 0.7;
      const inherited={
        temperature:catalog.roleTemperature ?? defaults.temperature ?? defaultTemp,
        max_tokens:defaults.max_tokens ?? defaults.max_completion_tokens ?? 512,
        max_completion_tokens:defaults.max_completion_tokens ?? defaults.max_tokens ?? 512,
        top_p:defaults.top_p ?? 1, frequency_penalty:defaults.frequency_penalty ?? 0,
        presence_penalty:defaults.presence_penalty ?? 0, stop:defaults.stop?.join('\n') || '',
        enable_thinking:native?thinking:defaults.enable_thinking ?? false,
        reasoning_effort:native?thinking?(effort==='none'?'high':effort):'none':effort ?? 'medium',
        enable_search:false,enable_read_url:false,enable_title:false,safety_check:'low'
      };
      const hints=[];
      if(profile && native) {
        if(managed)hints.push('联网、加强检查或生成标题时，服务端接管温度、Top P 和停止序列。JSON 在本地校验。');
        if(web)hints.push('模型可按需联网，可能增加用量。');
        if(value('enable_title'))hints.push('标题显示在「上次运行」，保留原会话名。');
        if(forced)hints.push('指定提取工具时关闭思考和联网。需要这些功能请切换为提示词提取。');
      } else if(profile) {
        const missing=Object.keys(names).filter(key=>!supports.has(key)&&!nativeOnly.includes(key)&&!tokenKey(key));
        if(missing.length)hints.push('档案未声明'+missing.map(key=>names[key]).join('、')+'。可在「管理模型」核对供应商支持的参数。');
      }
      if(shared)hints.push('此画布引用同一模型档案。默认只修改本节点。');
      limits.textContent=hints.join(' ');
      limits.hidden=!hints.length;
      info.textContent=service?'外部 Agent 自管参数。选择工作区模型可单独设置。':issue ||
        (shared?'共享模型配置':source)+' · 调节即覆盖，关闭开关恢复继承。'+
        (native?' DeepSeek 已停用频率和存在惩罚。':'');
      let overrides=0, errors=0;
      for(const item of fields.values()) {
        const {key,row,field,toggle,numeric,slider,stop,pair,note}=item;
        const active=toggle.checked, token=tokenKey(key);
        if(active)overrides++;
        const supported=supports.has(key) && (native || !nativeOnly.includes(key)) && (!token || key===activeToken);
        const sampling=['temperature','top_p','stop'].includes(key);
        const hiddenByMode=(managed && sampling) || forced && (['enable_search','enable_read_url','enable_thinking',
          'reasoning_effort','safety_check'].includes(key) || flash && key==='top_p');
        row.hidden=!active && (!supported || hiddenByMode);
        item.inherited=inherited[key];
        item.thinkingTarget=undefined;
        if(native && !managed && !forced) {
          if(key==='temperature' && thinking)item.thinkingTarget=false;
          if(key==='top_p' && thinking!==flash)item.thinkingTarget=flash;
        }
        let invalid='', hint='';
        if(active && !supported)invalid='当前模型不支持'+(token?' '+key+' ':'此覆盖')+'。请关闭覆盖或切换模型。';
        else if(active && managed && sampling)invalid='此参数已由服务端接管。请取消覆盖或关闭冲突功能。';
        else if(active && forced && ((key==='enable_thinking' || key==='enable_search' || key==='enable_read_url') && value(key) ||
          key==='reasoning_effort' && value(key)!=='none' || key==='safety_check' && value(key)==='high' || flash && key==='top_p'))
          invalid='指定提取工具时不可用，请取消覆盖或切换提取方式。';
        else if(key==='enable_read_url' && webConflict)
          invalid='思考模式下搜索会跳过链接读取。请关闭搜索或思考模式。';
        else if(active && native && key==='reasoning_effort' && (value(key)==='none')===thinking)
          invalid='强度与思考模式冲突。请选择匹配的强度或关闭覆盖。';
        else if(item.thinkingTarget!==undefined) {
          const mode=item.thinkingTarget?'开启':'关闭';
          if(active)invalid='此覆盖需要'+mode+'思考模式，或取消该覆盖。';
          else hint='调节此项会'+mode+'思考模式。';
        }
        if(key==='reasoning_effort') {
          for(const option of field.options)option.hidden=option.disabled=Boolean(rule && !rule.efforts.includes(option.value));
          if(active && field.selectedOptions[0]?.disabled)invalid='此模型未提供该强度，请重新选择。';
        }
        if(key==='enable_search' && native && !active)hint='开启后允许服务端按需搜索。';
        if(key==='enable_read_url' && !active)hint='开启后允许服务端读取消息中的链接。';
        if(numeric) {
          field.min=token?1:key==='temperature'?(profile?.temperature_min ?? 0):
            key.endsWith('_penalty')?-2:rule?.top_p_min ?? 0;
          field.max=token?32768:key==='temperature'?(profile?.temperature_max ?? 2):key.endsWith('_penalty')?2:1;
          const openMin=key==='top_p' && native && !flash;
          slider.min=openMin?'0.01':field.min;slider.max=field.max;
          item.inherited=Math.max(Number(slider.min),Math.min(Number(slider.max),item.inherited));
          field.placeholder=String(item.inherited);
          slider.value=active && field.value!==''?field.value:field.placeholder;
          const span=Number(slider.max)-Number(slider.min);
          slider.style.setProperty('--llm-range',(span?(Number(slider.value)-Number(slider.min))/span*100:0)+'%');
          if(active && (!field.value || !Number.isFinite(Number(field.value)) || !field.validity.valid))
            invalid ||= '允许范围 '+field.min+' 至 '+field.max+(token?'，请填写整数':'');
          if(active && openMin && Number(field.value)===0)invalid ||= 'Top P 应大于 0 且不超过 1。';
        } else if(stop) {
          field.placeholder=item.inherited || '例如 END';
          const stops=lines(field.value);
          if(active && (!stops.length || stops.length>4 || stops.some(line=>[...line].length>128)))
            invalid ||= '请输入 1 至 4 项有效的停止序列。';
        } else {
          if(!active)field.value=String(item.inherited);
          if(active && !field.value)invalid ||= '请选择有效值。';
          if(pair)for(const {value,option} of pair)option.setAttribute('aria-pressed',String(value===field.value));
        }
        const unavailable=active && !supported;
        field.disabled=unavailable;
        if(slider)slider.disabled=unavailable;
        if(pair)for(const {option} of pair)option.disabled=unavailable;
        item.invalid=invalid;
        if(invalid)errors++;
        row.toggleAttribute('data-invalid',Boolean(invalid));
        if(invalid)field.setAttribute('aria-invalid','true');
        else field.removeAttribute('aria-invalid');
        if(invalid && (unavailable || pair))toggle.setAttribute('aria-invalid','true');
        else toggle.removeAttribute('aria-invalid');
        note.textContent=invalid || hint;
      }
      count.textContent='参数 · 已覆盖 '+overrides+' 项'+(errors?'，'+errors+' 项需修正':'');
      reset.hidden=!overrides;problems.hidden=!errors;
      clearInvalid.textContent='取消 '+errors+' 项无效覆盖';
      syncSharing(shared && profile?.id);
      return managed;
    }

    function read(draft) {
      const params={};
      for(const {key,field,toggle,numeric,invalid,pair,value} of fields.values()) {
        if(!toggle.checked)continue;
        if(!draft && invalid)throw Object.assign(Error(invalid),{field:pair || field.disabled?toggle:field});
        params[key]=numeric && !draft?Number(field.value):value();
      }
      return Object.keys(params).length?params:undefined;
    }
    return {sync,read};
  }
  return {mount,save};
})();
