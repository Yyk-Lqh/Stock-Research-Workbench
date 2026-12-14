/* 逐页验证同一工作区在桌面及窄屏下的可见性和页面宽度。 */
(async () => {
  if(location.origin!=='http://127.0.0.1:19625') throw Error('需要视口测试夹具');
  const state=window.viewportsQA={stage:'starting'};
  const wait=async check=>{
    const end=performance.now()+55000;
    while(!check()){
      if(performance.now()>end)throw Error('等待超时 '+state.stage);
      await new Promise(resolve=>setTimeout(resolve,80));
    }
  };
  const capture=async(name,selector)=>{
    await wait(()=>document.querySelector(selector)?.offsetWidth);
    window.measureViewport=async()=>{
      await new Promise(resolve=>setTimeout(resolve,210));
      const rect=document.querySelector(selector)?.getBoundingClientRect();
      return JSON.stringify({width:innerWidth,height:innerHeight,overflow:document.documentElement.scrollWidth-innerWidth,
        visible:Boolean(rect?.width && rect.left<innerWidth && rect.right>0),rect});
    };
    state.stage=name;
    await wait(()=>window.viewportsContinue===name);
  };
  try{
    await wait(()=>memoryKey && consoleConfigState==='ready');
    ConsoleNavigation.navigate('overview');
    await capture('overview','[data-view-pane="overview"]');
    ConsoleNavigation.navigate('analysis',{analysisMode:'standard'});
    await capture('analysis','#analysis-composer');
    ConsoleNavigation.navigate('tools');
    await wait(()=>$('tools-resource-grid').childElementCount && $('tools-resource-grid').getAttribute('aria-busy')==='false');
    await capture('directory','#tools-resource-grid');
    $('history-toggle').click();
    await capture('history','#tool-history');
    ConsoleNavigation.navigate('analysis',{analysisMode:'professional'});
    DesktopWorkbench.setMode('focus');
    await capture('professional','[data-view-pane="analysis"]');
    const flow=await api('workflows/definitions/stock-forecast-review');
    DesktopWorkbench.useDefinition(flow);
    WorkflowChat.showCanvas();
    await capture('canvas','[data-workflow-node]');
    document.querySelector('[data-workflow-node]').click();
    $('workflow-node-config-tab').click();
    await capture('node','#workflow-node-editor');
    ConsoleNavigation.navigate('settings');
    await capture('settings','[data-view-pane="settings"]');
    state.stage='passed';
  }catch(error){state.stage='failed'; state.error=error.stack;}
})();
