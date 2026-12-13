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
    assert(panel().querySelectorAll('.pd-flow').length===2 && panel().textContent.includes('获取行情背景'),'incomplete impact');
    assert(!modal().textContent.includes('mock_services'),'command leaked');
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
    window.pluginDetailQA={stage:'passed',history:AnalysisMode.active()};
  })().catch(error=>{window.pluginDetailQA={stage:'failed',error:error.stack};}).finally(()=>{window.fetch=raw;});
})()
