/* gstack /browse with the disposable --stock-fixture. Market closes are synthetic. */
(() => {
  if(location.hostname!=='127.0.0.1' || location.port!=='20197')throw Error('Use the disposable tool-fields fixture');
  const state=window.workflowToolFieldsQA={stage:'starting',checks:[],fixture:'synthetic'};
  const wait=async (read,message)=>{
    for(let index=0;index<300;index++){
      const result=read();
      if(result)return result;
      await new Promise(resolve=>setTimeout(resolve,80));
    }
    throw Error(message);
  };
  const assert=(ok,why)=>{if(!ok)throw Error(why);};
  const button=(root,label)=>[...root.querySelectorAll('button')].find(b=>!b.disabled && b.textContent.trim()===label);
  const click=(root,label)=>{const b=button(root,label);assert(b,'Missing '+label);b.click();};
  const set=(field,value)=>{
    assert(field,'Expected field '+value);field.value=value;
    assert(field.value===value,'Option not found '+value);
    field.dispatchEvent(new Event('input',{bubbles:true}));
  };
  const graph=()=>DesktopWorkbench.canvasSnapshot().graph;
  const config=()=>$('desktop-node-config');
  const runtime=()=>$('desktop-node-runtime');
  const card=node=>document.querySelector('[data-workflow-node="'+node.id+'"]');
  const edit=()=>document.querySelector('[data-workflow-surface=edit]').click();
  const shot=async stage=>{
    state.stage=stage;
    await wait(()=>window.workflowToolFieldsContinue===stage,'No screenshot '+stage);
  };
  const binding='stock:daily_bars', title='合成日线字段回归';
  const choice=()=>document.querySelector('dialog.workflow-tool-target[open] [data-tool-target=flow]');
  const field=name=>config().querySelector('[data-config-key="'+name+'"]');
  const selectMarket=async()=>{
    ConsoleNavigation.navigate('tools');
    const market=await wait(()=>document.querySelector('#tools-resource-grid [data-binding="stock:daily_bars"]'),'Market card missing');
    click(market,'加入工作流');
    return wait(choice,'No target choice');
  };
  (async()=>{
    await wait(()=>memoryKey && window.WorkflowChat && window.DesktopWorkbench,'Console boot');
    const before=JSON.stringify(graph());
    const flow=await selectMarket();
    const local=[...flow.options].find(item=>item.textContent==='本机通用画布');
    assert(local,'Missing variable canvas');
    set(flow,local.value);
    await shot('target');
    click(flow.closest('dialog'),'应用到草稿');
    const mapped=await wait(()=>config()?.querySelector('[data-argument=symbol]'),'No symbol input');
    const start=graph().nodes.find(node=>node.data.type==='input');
    const tool=graph().nodes.find(node=>node.data.type==='tool');
    assert(before!==JSON.stringify(graph()) && start && tool && graph().edges.some(edge=>edge.source===start.id && edge.target===tool.id),'Missing tool edge');
    assert(field('binding').value===binding && tool.data.config.contracts[binding],'Missing explicit contract');
    set(field('arguments.symbol'),'source');
    set(mapped.querySelector('[data-reference]'),start.id+'.message');
    set(field('arguments.chart'),'value');
    set(config().querySelector('[data-argument=chart] select:not([data-config-key])'),'false');
    set(field('timeout'),'12');
    click(config(),'添加返回字段');
    const projected=field('outputs.0').closest('.wf-tool-field');
    set(field('outputs.0'),'close');
    set(projected.querySelector('input[placeholder]'),'closes..1');
    click(config(),'保存节点');
    assert(projected.querySelector('input[aria-invalid=true]') && !graph().nodes.find(node=>node.id===tool.id).data.config.outputs,
      'Invalid path was accepted');
    set(projected.querySelector('input[placeholder]'),'closes.1.1');
    set(projected.querySelector('select'),'number');
    const picker=[...config().querySelectorAll('select')].find(field=>field.options[0]?.text.includes('选择字段或手动添加'));
    const listed=[...picker.options].find(option=>option.text.startsWith('as_of '));
    set(picker,listed.value);
    assert(field('outputs.1').value==='as_of','No schema-based output selector');
    state.checks.push('directory, target, typed parameters, invalid path rejected, output from schema');
    await shot('mapping');
    click(config(),'保存节点');
    const cfg=graph().nodes.find(node=>node.id===tool.id).data.config;
    assert(cfg.arguments.symbol.source===start.id+'.message' && cfg.arguments.chart.value===false && cfg.timeout===12,'Source or false lost');
    assert(JSON.stringify(cfg.outputs[0].path)==='["closes",1,1]','Structured output lost');
    const output=card(tool).querySelector('.out[data-port="close"]');
    assert(output,'Missing close port');output.click();
    $('workflow-node-library').querySelector('[data-node-type=output]').click();
    config().querySelector('[aria-label="添加输出变量"]').click();
    set(config().querySelector('[aria-label="输出变量名"]'),'price');
    config().querySelector('[aria-label="选择输出变量来源"]').click();
    const close=document.querySelector('.workflow-knowledge-popup:popover-open [data-ref="'+tool.id+'.close"]');
    assert(close,'Missing output reference');close.click();
    click(config(),'保存节点');
    const out=graph().nodes.find(node=>node.data.type==='output');
    assert(out.data.config.fields[0].source===tool.id+'.close','Downstream field lost');
    card(tool).click();
    await wait(()=>field('arguments.symbol') && config(),'Form not restored');
    assert(field('arguments.chart').value==='value','Chart mapping lost');
    set(config().querySelector('[name=label]'),'合成行情工具草稿');
    const draft=JSON.stringify(DesktopWorkbench.canvasSnapshot().edits);
    const again=await selectMarket();
    click(again.closest('dialog'),'关闭');
    ConsoleNavigation.navigate('workflow-canvas');
    assert(JSON.stringify(DesktopWorkbench.canvasSnapshot().edits)===draft,'Unsaved field changed');
    await wait(()=>field('arguments.symbol'),'Mapping lost after return');
    click(config(),'保存节点');
    assert(await DesktopWorkbench.checkWorkflow(),'Workflow validation failed');
    state.checks.push('typed port, downstream binding, draft preserved');
    $('desktop-node-test').click();
    const debug=await wait(()=>document.querySelector('dialog.workflow-run-dialog[open] form'),'Debug unavailable');
    set(debug.elements.request,JSON.stringify({message:'600519.SH',parameters:{}}));
    click(debug,'预览请求');
    await wait(()=>debug.querySelector('.tm-preview')?.textContent.includes('契约参数'),'参数来源错误');
    const preview=debug.querySelector('.tm-preview pre')?.textContent;
    assert(preview && JSON.parse(preview).chart===false && JSON.parse(preview).symbol==='600519.SH','预览丢失参数');
    debug.requestSubmit();
    debug.requestSubmit();
    await wait(()=>runtime()?.textContent.includes('1490'),'Debug did not return close');
    state.checks.push('single node');
    await shot('debug');
    edit();
    $('desktop-workflow-save').click();
    const save=await wait(()=>document.querySelector('dialog.workflow-chat-dialog[open] form'),'Save unavailable');
    set(save.elements.name,title);save.requestSubmit();
    const saved=await wait(()=>[...document.querySelectorAll('.wfcat-card')].find(item=>item.textContent.includes(title)),'Saved flow missing');
    if(!saved.closest('.workflow-catalog').hidden)saved.click();
    await wait(()=>card(tool)?.getClientRects().length,'Saved flow not open');
    assert(graph().nodes.find(node=>node.id===tool.id).data.config.contracts[binding]===cfg.contracts[binding],'Changed contract');
    click($('desktop-focus'),'运行流程');
    const run=await wait(()=>document.querySelector('[data-workflow-run-form][open] form'),'No run dialog');
    set(run.elements.message,'600519.SH');run.requestSubmit();
    await wait(()=>document.querySelector('[data-workflow-surface=run][aria-pressed=true]'),'No run view');
    card(out).click();
    await wait(()=>runtime()?.textContent.includes('price') && runtime().textContent.includes('1490'),'No projected price in output');
    state.output=runtime().innerText.slice(-600);
    state.checks.push('save, full run, synthetic close consumed');
    await shot('result');
    card(tool).click();
    const trace=await wait(()=>runtime()?.querySelector('.tt-panel'),'参数追踪不可见');
    assert(trace.textContent.includes('固定值') && trace.textContent.includes(start.id+'.message') &&
      !trace.querySelector('.tt-sample'),'逐字段追踪泄露参数或遗漏类型');
    await shot('trace');
    edit();
    const legacy='fixture:count_tokens';
    const old={version:2,mode:'custom',nodes:[
      {id:'start',data:{type:'input',label:'输入',config:{fields:[]}}},
      {id:'old',data:{type:'tool',label:'旧绑定',config:{binding:legacy,contracts:{[legacy]:'a'.repeat(64)}}}},
    ],edges:[{source:'start',target:'old'}]};
    assert(DesktopWorkbench.useDefinition({id:'legacy-fixture',name:'合成失效工具',revision:'old',graph:old,mode:'custom'}),'Legacy flow unavailable');
    card({id:'old'}).click();
    await wait(()=>field('binding')?.selectedOptions[0]?.text.startsWith('授权已失效'),'Unavailable binding lost');
    assert(graph().nodes.find(node=>node.id==='old').data.config.contracts[legacy]==='a'.repeat(64),'Tool name containing tokens lost its pin');
    state.checks.push('unavailable binding and contract retained');
    state.stage='passed';
  })().catch(error=>Object.assign(state,{stage:'failed',message:error.message,stack:error.stack,
    inspector:config()?.innerText.slice(0,600),runtime:runtime()?.innerText.slice(0,600),
    dialog:document.querySelector('dialog[open]')?.innerText.slice(0,500),notice:$('desktop-workflow-message')?.innerText}));
  return 'tool-fields started';
})()
