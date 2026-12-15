/* gstack /browse only. Uses the temporary, simulated MCP console. */
(() => {
  if (location.origin !== 'http://127.0.0.1:19540') throw Error('Use the plugin details fixture');
  const wait = async (read, label) => {
    for (let index=0; index<240; index++) {
      const result = await read();
      if (result) return result;
      await new Promise(resolve=>setTimeout(resolve,60));
    }
    throw Error('Timeout ' + label);
  };
  const assert = (value, reason) => { if (!value) throw Error(reason); };
  const press = (host, name) => {
    const button = [...host.querySelectorAll('button')].find(item=>item.textContent.trim()===name && !item.disabled);
    assert(button, 'missing '+name);
    button.click();
  };
  const stage = async name => {
    window.pluginDetailQA = {stage:name};
    await wait(()=>window.pluginDetailContinue===name,'capture '+name);
  };
  const modal = () => document.querySelector('dialog.pd-dialog[open]');
  const panel = () => modal()?.querySelector('.pd-refs');
  const tab = key => document.querySelector('[data-tools-tab="'+key+'"]').click();
  const node = (id, type, label, config) => ({id,data:{type,label,config}});
  const raw = window.fetch;
  window.pluginDetailQA={stage:'starting'};
  (async()=>{
    await wait(()=>memoryKey && consoleConfigState==='ready','identity');
    applyTheme('light',false);
    const profile = (await api('mcp')).find(item=>item.name==='演示资料');
    const service = () => document.querySelector('[data-service="'+profile.id+'"]');
    const graph = {version:2,nodes:[
      node('start','input','输入资料',{fields:[{name:'args',type:'object',required:true}]}),
      node('lookup','tool','获取行情背景',{binding:profile.id+':get_context',source:'start.args'}),
      node('out','output','研究资料',{source:'lookup.value',format:'json'})],
      edges:[{source:'start',target:'lookup'},{source:'lookup',target:'out'}]};
    const submit = (path,body)=>api('workflows/definitions'+path,'POST',body,undefined,{...AnalysisMode.capture(),mode:'professional'});
    const flow=await submit('',{name:'每日行情复核',graph});
    await submit('',{name:'周报来源检查',graph});
    const task=await submit('/'+flow.id+'/runs',{revision:flow.revision,key:crypto.randomUUID(),parameters:{args:{subject:'FIXTURE.SZ'}},message:'检查行情'});
    await wait(async()=> (await api('tasks/'+task.id,'GET',undefined,undefined,{...AnalysisMode.capture(),mode:'professional'})).status.state==='completed','mock run');
    ConsoleNavigation.navigate('tools');
    await wait(()=>service() && $('tools-resource-grid').getAttribute('aria-busy')==='false','directory');
    tab('plugin');
    const renderer=document.querySelector('[data-resource-id="report_html"]');
    press(renderer,'插件详情');
    await wait(panel,'plugin');
    assert(modal().textContent.includes('接口版本') && modal().textContent.includes('依赖就绪'),'no plugin diagnosis');
    await stage('plugin');
    press(modal(),'关闭');
    tab('mcp');
    let fail=true;
    window.fetch=(url,options)=>{
      if(fail && String(url).includes('/workflows/impact/mcp/')) {
        fail=false;
        return Response.json({error:{message:'暂不可用'}},{status:503});
      }
      return raw(url,options);
    };
    press(service(),'停用');
    await wait(()=>modal()?.textContent.includes('读取失败'),'read failure');
    assert(!modal().textContent.includes('确认停用'),'blind switch');
    press(modal(),'重新检查');
    await wait(panel,'impact');
    assert(modal().textContent.includes('get_context 的角色引用'),'缺少具体工具角色');
    assert(panel().querySelectorAll('.pd-flow').length===2 && panel().textContent.includes('获取行情背景'),'incomplete impact');
    assert(!modal().textContent.includes('mock_services'),'command leaked');
    assert(panel().querySelectorAll('[data-contract-state=matched]').length===2,'missing reviewed binding state');
    await stage('impact');
    press(modal(),'关闭');
    assert((await api('mcp/'+profile.id)).enabled,'cancel mutated state');
    press(service(),'服务详情');
    await wait(()=>panel()?.textContent.includes('每日行情复核'),'details');
    if (AnalysisMode.active()==='professional') await wait(()=>modal().querySelector('.pd-record'),'history');
    await stage('service');
    press(modal(),'关闭');
    press(service(),'停用');
    await wait(panel,'second check');
    press(modal(),'确认停用');
    await wait(()=>!modal() && service()?.querySelector('.tools-resource-status')?.textContent==='已停用','disabled');
    press(service(),'服务详情');
    const target = () => [...(panel()?.querySelectorAll('.pd-flow') || [])].find(row=>row.textContent.includes(flow.name));
    await wait(target,'disabled reference');
    assert(target().textContent.includes('服务已停用'),'missing blocked status');
    await stage('linked-flow');
    const latest = () => api('workflows/definitions/'+flow.id,'GET',undefined,undefined,{...AnalysisMode.capture(),mode:'professional'});
    const original = await latest();
    window.fetch=(url,options)=>String(url).endsWith('/definitions/'+flow.id)?
      Response.json({...original,revision:'superseded'}):raw(url,options);
    press(target(),'定位节点');
    await wait(()=>modal()?.textContent.includes('保存版已变化'),'stale revision');
    window.fetch=raw;
    press(target(),'定位节点');
    const issues=()=>document.querySelector('dialog.workflow-issues[open]');
    const state=()=>DesktopWorkbench.canvasSnapshot();
    const lookup=snapshot=>snapshot.graph.nodes.find(item=>item.id==='lookup').data.config;
    await wait(()=>issues()?.querySelector('[data-dependency="blocked"]'),'blocked dependency');
    assert(state().definition.id===flow.id,'wrong flow opened');
    press(issues(),'服务详情');
    await wait(target,'return from canvas to service');
    const link=await wait(()=>modal()?.querySelector('[data-call]'),'disabled service historical call');
    link.click();
    const location=await wait(()=>document.querySelector('dialog.workflow-call-location[open] .revision-node')
      ?.closest('dialog'),'historical call in disabled service');
    assert(location.textContent.includes('获取行情背景 (lookup)') && location.textContent.includes(task.id.slice(0,8)) &&
      !location.textContent.includes('FIXTURE.SZ'),'Wrong call or exposed parameters');
    press(location,'关闭');
    assert(modal() && target() && state().definition.id===flow.id,'Lost service details or editor');
    press(modal(),'关闭');
    press(issues(),'替换工具');
    const choice=()=>issues()?.querySelector('.wl-choice select');
    await wait(choice,'readonly alternatives');
    assert(choice().options.length===2 && choice().options[1].textContent.includes('备用资料'),'invalid alternatives');
    const alternative=choice().options[1].value;
    const pick=()=>{
      choice().value=alternative;
      choice().dispatchEvent(new Event('change'));
    };
    const previewURL=url=>String(url).endsWith('/workflows/tools/replacement');
    const reviewed=()=>issues()?.querySelector('.wl-choice .primary:not(:disabled)');
    const review=async()=>{pick();await wait(reviewed,'reviewed contract');};
    let release;
    window.fetch=(url,options)=>previewURL(url)?new Promise(resolve=>{release=resolve;}):raw(url,options);
    pick();
    await wait(()=>release,'pending inspection');
    assert(!reviewed(),'preview did not lock apply');
    choice().value='';
    choice().dispatchEvent(new Event('change'));
    release(Response.json({errors:['过时的检查结果'],warnings:[],inputs:[],outputs:[],downstream:[]}));
    await new Promise(resolve=>setTimeout(resolve,100));
    assert(!issues().textContent.includes('过时的检查结果') && !reviewed(),'out-of-order preview');
    window.fetch=(url,options)=>previewURL(url)?Response.json({error:{message:'暂不可用'}},{status:503}):raw(url,options);
    pick();
    await wait(()=>issues().textContent.includes('重试检查'),'retry preview');
    assert(!reviewed(),'failed check did not lock apply');
    window.fetch=raw;
    press(issues(),'重试检查');
    await wait(reviewed,'successful retry');
    const details=issues().querySelector('.wl-check').textContent;
    assert(['start.args','研究资料','subject','必填','facts','运行时'].every(text=>details.includes(text)),'missing contract details');
    await stage('replace-tool');
    window.fetch=async(url,options)=>{
      const response=await raw(url,options);
      return previewURL(url)?Response.json({...await response.json(),revision:'changed'}):response;
    };
    press(issues(),'应用并重新校验');
    await wait(()=>issues()?.textContent.includes('契约已变化'),'changed contract');
    assert(!reviewed() && lookup(state()).binding===profile.id+':get_context','stale contract applied');
    window.fetch=raw;
    await review();
    window.fetch=(url,options)=>String(url).endsWith('/workflows/tools/mcp')?Response.json({bindings:{}}):raw(url,options);
    press(issues(),'应用并重新校验');
    await wait(()=>issues()?.textContent.includes('授权已变化'),'revoked during review');
    assert(lookup(state()).binding===profile.id+':get_context','stale choice changed draft');
    window.fetch=raw;
    press(issues(),'替换工具');
    await wait(choice,'restored alternatives');
    await review();
    press(issues(),'应用并重新校验');
    await wait(()=>issues()?.querySelector('[data-dependency="ready"]'),'revalidated dependency');
    assert(issues().textContent.includes('备用资料') && issues().textContent.includes('校验通过'),'unexpected validation');
    assert((await latest()).revision===flow.revision,'implicit save');
    const diff = issues().querySelector('.binding-preview');
    assert(diff?.querySelector('[data-change="解除"] code')?.textContent===profile.id+':get_context' &&
      diff.querySelector('[data-change="新增"] code')?.textContent===alternative,'incorrect saved binding delta');
    await stage('revalidated');
    press(issues(),'关闭');
    assert(lookup(state()).binding===alternative && lookup(state()).source==='start.args','lost parameters');
    const card=id=>document.querySelector('[data-workflow-node="'+id+'"]').getBoundingClientRect();
    const selected=card('lookup');
    assert(selected.left>300 && selected.right<$('desktop-workflow-inspector').getBoundingClientRect().left &&
      card('start').right<selected.left && card('out').left>selected.right,'located node obscured');
    const cardText=document.querySelector('[data-workflow-node="lookup"]').textContent;
    assert(cardText.includes('MCP 工具') && cardText.includes('备用资料 · get_context'),'wrong tool label');
    await stage('located');
    $('desktop-workflow-undo').click();
    assert(lookup(state()).binding===profile.id+':get_context','undo failed');
    $('desktop-workflow-redo').click();
    assert(lookup(state()).binding===alternative,'redo failed');
    $('desktop-workflow-save').click();
    const saved=await wait(async()=>{const item=await latest();return item.revision!==flow.revision && item;},'save new revision');
    assert(!saved.draft && lookup(saved).binding===alternative && saved.graph.edges.length===2,'invalid saved replacement');
    const rerun=await submit('/'+flow.id+'/runs',{revision:saved.revision,key:crypto.randomUUID(),
      parameters:{args:{subject:'FIXTURE.SZ'}},message:'验证备用资料'});
    await wait(async()=> (await api('tasks/'+rerun.id,'GET',undefined,undefined,AnalysisMode.capture())).status.state==='completed','replacement execution');
    const standard=await api('memory/tools/history?source=mcp');
    assert(!standard.items.some(row=>[task.id,rerun.id].includes(row.task)),'professional history leaked into standard mode');
    const history=await api('memory/tools/history?source=mcp','GET',undefined,undefined,AnalysisMode.capture());
    assert(history.items.some(row=>row.task===rerun.id && row.binding===alternative && row.status==='completed') &&
      history.items.some(row=>row.task===task.id && row.binding===profile.id+':get_context'),'execution history mismatch');
    const stale=structuredClone(saved.graph);
    lookup({graph:stale}).contracts={[alternative]:'a'.repeat(64)};
    const draft=await submit('',{name:'旧版契约校验',graph:stale,draft:true});
    assert(draft.draft,'missing outdated draft');
    const backup=()=>document.querySelector('[data-service="'+alternative.split(':')[0]+'"]');
    ConsoleNavigation.navigate('tools');
    await wait(backup,'backup directory');
    tab('mcp');
    press(backup(),'服务详情');
    const staleReference=await wait(()=>panel()?.querySelector('[data-contract-state=changed]')?.closest('.pd-flow'),'stale reference');
    assert(staleReference.textContent.includes('旧版契约校验') && panel().textContent.includes('1 个版本需要重新绑定') &&
      panel().querySelector('[data-contract-state=matched]') && !panel().textContent.includes('a'.repeat(32)),'missing version-specific contract status');
    await stage('upgrade-impact');
    press(staleReference,'定位节点');
    await wait(()=>issues()?.querySelector('[data-change="契约失配"]'),'locate mismatched workflow');
    const mismatch=issues()?.querySelector('[data-change="契约失配"]');
    assert(mismatch?.textContent.includes('工作区') && mismatch.textContent.includes('aaaaaaaaaaaa') &&
      !mismatch.textContent.includes('a'.repeat(64)),'missing contract change or exposed raw fingerprint');
    await stage('contract-drift');
    press(mismatch,'定位节点');
    await wait(()=>!issues(),'locate mismatched binding');
    const oldPin='a'.repeat(64);
    const currentPin=()=>lookup(state()).contracts[alternative];
    assert(currentPin()===oldPin,'locating changed the pin');
    await DesktopWorkbench.checkWorkflow({show:true});
    const rebind=async()=>{
      press(issues(),'重新绑定');
      await wait(reviewed,'review current contract');
      assert(issues().querySelector('.wl-check').textContent.includes('旧版指纹'),'missing schema history warning');
    };
    await rebind();
    press(issues().querySelector('.wl-choice'),'取消');
    assert(currentPin()===oldPin,'cancel changed the pin');
    await rebind();
    window.fetch=async(url,options)=>{
      const response=await raw(url,options);
      return previewURL(url)?Response.json({...await response.json(),revision:'changed'}):response;
    };
    press(issues(),'应用并重新校验');
    await wait(()=>issues()?.querySelector('.wl-error')?.textContent.includes('已变化'),'rebind race');
    window.fetch=raw;
    assert(currentPin()===oldPin,'stale contract applied during rebind');
    await rebind();
    await stage('contract-rebind');
    press(issues(),'应用并重新校验');
    await wait(()=>issues()?.querySelector('[data-dependency="ready"]'),'rebind validation');
    const newPin=currentPin();
    assert(newPin!==oldPin && /^[0-9a-f]{64}$/.test(newPin) && lookup(state()).binding===alternative &&
      lookup(state()).source==='start.args' && state().graph.edges.length===2 &&
      issues().querySelector('[data-change="契约变更"]'),'rebind lost parameters or pin');
    press(issues(),'关闭');
    const draftRead=()=>api('workflows/definitions/'+draft.id,'GET',undefined,undefined,AnalysisMode.capture());
    assert((await draftRead()).revision===draft.revision,'rebind saved without permission');
    $('desktop-workflow-undo').click();
    assert(currentPin()===oldPin,'rebind undo');
    $('desktop-workflow-redo').click();
    assert(currentPin()===newPin,'rebind redo');
    $('desktop-workflow-save').click();
    const repaired=await wait(async()=>{const item=await draftRead();return item.revision!==draft.revision && item;},'save rebind');
    assert(!repaired.draft && lookup(repaired).contracts[alternative]===newPin,'old contract persisted');
    const retry=await submit('/'+draft.id+'/runs',{revision:repaired.revision,key:crypto.randomUUID(),
      parameters:{args:{subject:'FIXTURE.SZ'}},message:'重新绑定后验证'});
    await wait(async()=> (await api('tasks/'+retry.id,'GET',undefined,undefined,AnalysisMode.capture())).status.state==='completed','rebound execution');
    const reboundTask=retry.id;
    ConsoleNavigation.navigate('tools');
    await wait(()=>service() && !modal(),'return to tools');
    tab('mcp');
    press(backup(),'服务详情');
    await wait(()=>panel()?.querySelectorAll('[data-contract-state=matched]').length===2,'both versions reviewed');
    assert(!panel().querySelector('[data-contract-state=changed]'),'rebound version still marked stale');
    press(modal(),'关闭');
    press(service(),'服务详情');
    await wait(panel,'post-save references');
    assert(!target() && panel().textContent.includes('周报来源检查'),'wrong references changed');
    press(panel(),'定位节点');
    await wait(()=>issues()?.querySelector('[data-dependency="blocked"]'),'second workflow');
    press(issues(),'关闭');
    const label = $('desktop-node-config').querySelector('[name="label"]');
    label.value='待提交的节点标题';
    label.dispatchEvent(new Event('input',{bubbles:true}));
    await DesktopWorkbench.checkWorkflow({show:true});
    assert(issues().querySelector('[data-change="依赖受阻"] code')?.textContent===profile.id+':get_context',
      'revoked authorization shown as unchanged');
    press(issues(),'替换工具');
    assert(!choice() && issues().textContent.includes('请先提交节点参数'),'pending node not protected');
    press(issues(),'关闭');
    assert(label.value==='待提交的节点标题','pending field lost');
    const pending = $('desktop-node-config').querySelector('[data-config-key="binding"]');
    await wait(()=>[...pending.options].some(opt=>opt.value===alternative),'alternative binding available');
    pending.value=alternative;
    pending.dispatchEvent(new Event('input',{bubbles:true}));
    const snapshot=JSON.stringify(state().edits);
    await DesktopWorkbench.checkWorkflow({show:true});
    const preview=issues().querySelector('.binding-preview');
    assert(preview?.querySelector('[data-change="新增"] code')?.textContent===alternative &&
      preview.querySelector('[data-change="解除"] code')?.textContent===profile.id+':get_context','unsaved binding delta');
    assert(!preview.textContent.includes('start.args') && !preview.textContent.includes('待提交的节点标题'),'raw fields leaked');
    await stage('draft-bindings');
    press(preview.querySelector('[data-change="新增"]'),'定位节点');
    await wait(()=>!issues(),'return to pending node');
    assert(snapshot===JSON.stringify(state().edits) &&
      $('desktop-node-config').querySelector('[data-config-key="binding"]').value===alternative &&
      lookup(state()).binding===profile.id+':get_context','preview wrote pending fields');
    ConsoleNavigation.navigate('tools');
    await wait(service,'back to service directory');
    tab('mcp');
    press(service(),'删除');
    await wait(panel,'delete review');
    assert([...modal().querySelectorAll('button')].find(button=>button.textContent==='确认删除').disabled,'role link ignored');
    press(modal(),'关闭');
    press(service(),'启用');
    await wait(panel,'enable review');
    press(modal(),'确认启用');
    await wait(()=>!modal() && service()?.querySelector('.tools-resource-status')?.textContent==='已启用','restored');
    const created = await api('mcp','POST',{name:'临时服务',url:'http://127.0.0.1:9/mcp',allowed_tools:[],effects:{}});
    await ToolsCenter.refresh();
    const added=()=>document.querySelector('[data-service="'+created.id+'"]');
    press(added(),'删除');
    await wait(panel,'deletion');
    await api('mcp/'+created.id,'PUT',{...created,name:'已更新的服务'});
    press(modal(),'确认删除');
    await wait(()=>modal()?.textContent.includes('配置已有变化'),'stale delete was accepted');
    press(modal(),'重新检查');
    await wait(()=>panel() && modal().textContent.includes('已更新的服务'),'re-read configuration');
    press(modal(),'确认删除');
    await wait(()=>!modal() && !added(),'reviewed service was not removed');
    const model=(await api('models')).find(item=>item.name==='deepseek-v4-flash');
    const before=profile.id+':get_context';
    const agentFlow=async (name,disabled)=>submit('',{name,graph:{version:2,nodes:[
      node('start','input','问题',{fields:[]}),
      node('agent','analysis','资料核对',{model:model.id,strategy:'react',max_iterations:2,
        template:'{{start.message}}',format:'text',tools:[disabled,before],disabled_tools:[disabled]}),
      node('out','output','答复',{source:'agent.text',format:'json'})],
      edges:[{source:'start',target:'agent',output:'value'},{source:'agent',target:'out',output:'text'}]}});
    const disabledFlow=await agentFlow('保留停用项',alternative);
    const second=await agentFlow('Agent 工具复核','stock:daily_bars');
    const inspectAgent=async definition=>{
      press(service(),'服务详情');
      const entry=await wait(()=>[...(panel()?.querySelectorAll('.pd-flow')||[])].find(el=>el.textContent.includes(definition.name)),'Agent reference');
      press(entry,'定位节点');
      await wait(()=>issues()?.querySelector('[data-dependency="ready"]'),'agent validation');
      press(issues(),'替换工具');
    };
    await inspectAgent(disabledFlow);
    await wait(()=>issues()?.textContent.includes('没有可替换'),'disabled tool must not be a replacement');
    assert(!choice(),'disabled agent tool offered');
    press(issues(),'关闭');
    ConsoleNavigation.navigate('tools');
    await wait(service,'agent service');
    tab('mcp');
    // A background canvas validation may start while the locate dialog is loading.
    let overlap=false;
    window.fetch=async(url,options)=>{
      if (!overlap && String(url).endsWith('/workflows/validate') && JSON.parse(options.body).include_dependencies) {
        overlap=true;
        await DesktopWorkbench.checkWorkflow();
      }
      return raw(url,options);
    };
    await inspectAgent(second);
    window.fetch=raw;
    assert(overlap,'missing overlapping validation');
    await wait(choice,'agent alternatives');
    await review();
    assert(issues().querySelector('.wl-check').textContent.includes('模型动态生成'),'static check on model arguments');
    press(issues(),'应用并重新校验');
    await wait(()=>issues()?.querySelector('[data-dependency="ready"]')?.textContent.includes('备用资料') &&
      issues().textContent.includes('校验通过'),'Agent revalidation');
    const agentConfig=state().graph.nodes.find(node=>node.id==='agent').data.config;
    assert(JSON.stringify(agentConfig.tools)===JSON.stringify(['stock:daily_bars',alternative]) &&
      JSON.stringify(agentConfig.disabled_tools)==='["stock:daily_bars"]' && agentConfig.strategy==='react' &&
      agentConfig.max_iterations===2 && agentConfig.model===model.id,'Agent tool order, permissions, or behavior changed');
    await stage('agent-revalidated');
    press(issues(),'关闭');
    const empty=structuredClone(graph);
    delete lookup({graph:empty}).source;
    const missing=await submit('',{name:'空参数检查',graph:empty,draft:true});
    ConsoleNavigation.navigate('tools');
    await wait(service,'back for empty arguments');
    tab('mcp');
    await inspectAgent(missing);
    await wait(choice,'empty source alternatives');
    pick();
    await wait(()=>issues()?.textContent.includes('缺少必填参数'),'required field blocked');
    assert(!reviewed() && lookup(state()).binding===before,'invalid draft applied');
    await stage('contract-blocked');
    press(issues(),'关闭');
    window.pluginDetailQA={stage:'passed',history:AnalysisMode.active(),callLocation:true,contracts:true,verifiedImpact:true,originalTask:task.id,reboundTask,agentReplacement:true,replacementRun:true,undo:true,pendingProtected:true};
  })().catch(error=>{window.pluginDetailQA={stage:'failed',error:error.stack};}).finally(()=>{window.fetch=raw;});
})()
