/* Compare explicit tool bindings locally. No graph writes or authorization queries. */
window.WorkflowBindingPreview = (() => {
  function bindings(data, edit) {
    if (!data || (edit?.enabled ?? data.enabled) === false) return new Set();
    const cfg = edit?.config ?? data.config ?? {};
    const type = edit?.type ?? data.type;
    let values = [];
    if (type === 'analysis') {
      const tools = edit?.tools ?? cfg.tools;
      const disabled = Array.isArray(cfg.disabled_tools) ? cfg.disabled_tools : [];
      if (Array.isArray(tools)) values = tools.filter(id => !disabled.includes(id));
    } else if (type === 'retrieval' || type === 'tool') {
      values = [edit?.binding ?? cfg.binding];
    }
    return new Set(values.filter(value => typeof value === 'string' && /^[A-Za-z0-9_-]{1,64}:[\w.-]{1,128}$/.test(value)));
  }

  function pin(value) {
    return typeof value === 'string' && /^[0-9a-f]{64}$/.test(value) ? value : '';
  }

  function compare(saved, canvas, edits, dependencies=[]) {
    const local = new Map(dependencies.map(row=>[
      [row.node,row.kind==='market'?'stock:daily_bars':row.binding].join('/'), row
    ]));
    const index = graph => new Map(graph.nodes.map(node => [node.id, node.data]));
    const base = index(saved), current = index(canvas), rows = [];
    for (const id of new Set([...current.keys(), ...base.keys()])) {
      const data = current.get(id);
      const old = bindings(base.get(id)), live = bindings(data), proposed = bindings(data, edits.get(id));
      for (const binding of new Set([...old, ...live, ...proposed])) {
        const states = [old.has(binding), live.has(binding), proposed.has(binding)];
        const edit = edits.get(id);
        const pins = [base.get(id)?.config?.contracts, data?.config?.contracts,
          edit?.contracts ?? (edit?.config ?? data?.config)?.contracts]
          .map((table,i)=>states[i] ? pin(table?.[binding]) : '');
        const dependency = local.get([id,binding].join('/'));
        const workspace = pin(dependency?.current_contract);
        const blocked = dependency?.status === 'blocked';
        const drift = workspace && pins[1] && workspace !== pins[1];
        const changed = states[0] && states[2] && (pins[0] !== pins[2] || (states[1] && pins[1] !== pins[2]));
        let change = states[0] ? (states[2] ? '保留' : '解除') : (states[2] ? '新增' : '仅画布');
        if (change === '保留') {
          if (drift) change = '契约失配';
          else if (changed) change = '契约变更';
          else if (blocked) change = '依赖受阻';
        }
        rows.push({id, binding, states, pins, workspace, change, blocked,
          pending:edits.has(id), present:!!data, label:(data || base.get(id)).label});
      }
    }
    return rows;
  }

  function show(dialog, saved, canvas, edits, dependencies, locate) {
    const rows = compare(saved, canvas, edits, dependencies);
    if (!rows.some(row => row.pending || row.change !== '保留' || !row.states[1])) return;
    const add = (parent, tag, value) => {
      const element = document.createElement(tag);
      element.textContent = value;
      parent.append(element);
      return element;
    };
    const panel = add(dialog, 'details', '');
    panel.className = 'binding-preview';
    panel.open = true;
    const totals = ['契约失配','契约变更','依赖受阻','新增','解除','保留','仅画布'].map(kind => {
      const n = rows.filter(row => row.change === kind).length;
      return n ? kind + ' ' + n : '';
    }).filter(Boolean);
    add(panel, 'summary', '工具引用预览 · ' + totals.join(' · '));
    add(panel, 'p', '对比打开时的保存版与拟提交结果。只统计明确绑定，未提交的参数不参与本次授权校验。').className = 'hint';
    for (const row of rows) {
      const section = add(panel, 'section', '');
      section.dataset.change = row.change;
      add(section,'strong', row.change + ' · ' + (row.label || row.id) + ' · ' + WorkflowLinks.toolName(row.binding));
      add(section,'code',row.binding);
      const steps = ['保存版','当前画布','含未提交参数'];
      const versions = new Set([...row.pins,row.workspace].filter(Boolean));
      const short = pin => [...versions].some(other=>other!==pin && other.slice(0,12)===pin.slice(0,12))
        ? pin.slice(0,8)+'… #'+([...versions].indexOf(pin)+1) : pin.slice(0,12);
      const lines = steps.map((step,i)=>step+' '+(!row.states[i] ? '—' : row.pins[i] ? short(row.pins[i]) : '未锁定'));
      if (row.workspace) lines.push('工作区 '+short(row.workspace));
      if (row.blocked && !row.workspace) lines.push('当前画布依赖受阻');
      add(section,'small',lines.join('　'));
      if (row.present && locate) {
        const button = add(section,'button','定位节点');
        button.type='button';
        button.className='btn tiny';
        button.onclick=()=>locate(row.id);
      }
    }
  }
  function replacement(data, before, after) {
    const cfg = data.config;
    if (!cfg || data.enabled===false) return null;
    if (before===after) {
      if (!pin(cfg.contracts?.[before]) || !bindings(data).has(before)) return null;
      return {...cfg};
    }
    if (data.type==='analysis') {
      if (!Array.isArray(cfg.tools) || cfg.tools.filter(id=>id===before).length!==1 ||
          cfg.tools.includes(after) || cfg.disabled_tools?.includes(before) || cfg.disabled_tools?.includes(after)) return null;
      return {...cfg,tools:cfg.tools.map(id=>id===before?after:id)};
    }
    if (['tool','retrieval'].includes(data.type) && cfg.binding===before) return {...cfg,binding:after};
    return null;
  }

  function request({graph,definition}, rebind) {
    const data = {graph};
    if (rebind) {
      data.rebind = true;
      if (definition?.id && definition.revision && !definition.builtin) {
        data.baseline = {id:definition.id, revision:definition.revision};
      }
    }
    return data;
  }

  function fields(panel, info, caption='与保存版对照') {
    const add = (tag,value,host=panel) => {
      const item = document.createElement(tag);
      item.textContent = value;
      host.append(item);
      return item;
    };
    const diff = info.field_diff;
    const labels = {input:'输入',output:'输出'};
    const format = value => (value.types.join('/') || '未声明类型') + (value.required ? ' · 必填' : ' · 可选');
    if (diff) {
      const box = add('details','');
      box.open = true;
      add('summary',caption+' · 顶层字段变化 '+diff.changes.length+' 项',box);
      for (const row of diff.changes) {
        const action = !row.before ? '新增' : !row.after ? '移除' : '变更';
        const detail = [row.before,row.after].filter(Boolean).map(format).join(' → ');
        const line = add('p','',box);
        add('strong',labels[row.side]+' · '+action+' '+row.name,line);
        add('span',detail,line);
      }
      if (diff.partial.length) {
        add('p',diff.partial.map(key=>labels[key]).join('和')+'的字段记录不完整，仅列出可确认的差异。',box).className='hint';
      } else if (!diff.changes.length) {
        add('p','顶层字段一致，仍需核对嵌套结构、约束与服务配置。',box).className='hint';
      }
    }
    for (const [label,items] of [['输入',info.inputs],['输出',info.outputs]]) {
      if (!items.length) continue;
      const names = items.map(field=>field.name+' ('+(field.types.join('/')||'JSON')+(field.required?'，必填':'')+')');
      add('p',label+' · '+names.join('、')+(items.length===20?' …':''));
    }
  }
  return {compare, show, replacement, request, fields};
})();
