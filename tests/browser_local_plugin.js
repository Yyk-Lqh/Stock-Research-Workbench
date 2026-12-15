/* 临时工作区的声明全生命周期，无网络下载。 */
(async()=>{
  if(location.origin!=='http://127.0.0.1:19542')throw Error('仅使用插件测试夹具');
  const state=window.localPluginQA={stage:'starting'};
  const wait=async(check,message)=>{
    for(let i=0;i<200;i++){
      const result=check();
      if(result)return result;
      await new Promise(r=>setTimeout(r,70));
    }
    throw Error(message);
  };
  const shot=async name=>{state.stage=name;await wait(()=>window.localPluginContinue===name,name);};
  const action=name=>document.querySelector('#tools-resource-grid [data-declaration="'+name+'"]');
  const item=()=>action('disable')?.closest('[data-resource-id]') || action('enable')?.closest('[data-resource-id]');
  async function change(button,format){
    button.click();
    const form=await wait(()=>document.querySelector('dialog[open] [name=manifest]')?.form,'清单表单');
    if(format)form.elements.manifest.value=JSON.stringify({id:'export_example',api_version:1,kind:'exporter',label:'合成数据导出',export:{format}});
    form.requestSubmit();
    await wait(()=>form.querySelector('[type=submit]').textContent.startsWith('确认'),'没有预检结果');
    if(format==='csv')await shot('preview');
    form.requestSubmit();
    await wait(()=>!form.isConnected,'变更没有保存');
  }
  try{
    await wait(()=>memoryKey && consoleConfigState==='ready','初始化');
    document.querySelector('[data-tools-action=plugin]').click();
    await change(await wait(()=>document.querySelector('dialog[open] [data-declaration=local]'),'导入入口'),'json');
    await wait(()=>item()?.textContent.includes('本地声明'),'插件未进入目录');
    const search=document.querySelector('[data-tools-search]');
    search.value='合成数据导出';search.dispatchEvent(new Event('input'));
    await shot('installed');
    await change(action('local'),'csv');
    if(!action('rollback')||!item().textContent.includes('csv'))throw Error('升级未生效');
    await shot('updated');
    await change(action('disable'));
    if(!action('enable')||!item().textContent.includes('已停用'))throw Error('停用未生效');
    await change(action('rollback'));
    if(action('rollback')||!action('enable')||!item().textContent.includes('json'))throw Error('回退丢失停用状态');
    await change(action('enable'));
    if(!action('disable')||search.value!=='合成数据导出')throw Error('启用或筛选条件丢失');
    await shot('restored');
    state.stage='passed';
  }catch(error){state.stage='failed';state.error=error.stack;state.note=document.querySelector('dialog[open] [role=status]')?.innerText;}
})();
