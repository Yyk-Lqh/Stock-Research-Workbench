/* 与主分支使用同一个隔离夹具，不提交任务。 */
(async () => {
  if (location.origin !== 'http://127.0.0.1:19624') throw Error('需要隔离的性能测试端口');
  const state = window.metricsQA = {stage:'starting'};
  const wait = async check => {
    const deadline = performance.now()+8000;
    while (!check()) {
      if (performance.now()>deadline) throw Error('等待超时 '+check);
      await new Promise(r=>requestAnimationFrame(r));
    }
    await new Promise(r=>requestAnimationFrame(r));
  };
  try {
    await wait(()=>memoryKey && consoleConfigState==='ready');
    const resources=performance.getEntriesByType('resource');
    state.load=Math.round(performance.getEntriesByType('navigation')[0].loadEventEnd);
    state.resources=resources.length;
    state.api=resources.filter(r=>r.name.startsWith(location.origin+'/api/')).length;
    state.js=resources.filter(r=>r.initiatorType==='script').reduce((a,r)=>a+r.decodedBodySize,0);
    state.css=resources.filter(r=>r.name.includes('.css')).reduce((a,r)=>a+r.decodedBodySize,0);
    let start=performance.now();
    ConsoleNavigation.navigate('tools');
    const grid=$('tools-resource-grid');
    await wait(()=>grid.childElementCount && grid.getAttribute('aria-busy')==='false');
    state.directory=Math.round(performance.now()-start);
    start=performance.now();
    $('history-toggle').click();
    const note=$('tool-history').querySelector('[role=status]');
    await wait(()=>note.textContent && !note.textContent.includes('正在'));
    if(note.textContent.includes('失败'))throw Error(note.textContent);
    state.history=Math.round(performance.now()-start);
    ConsoleNavigation.navigate('analysis',{analysisMode:'professional'});
    DesktopWorkbench.setMode('focus');
    const flow=await api('workflows/definitions/stock-forecast-review');
    start=performance.now();
    DesktopWorkbench.useDefinition(flow);
    WorkflowChat.showCanvas();
    const card=()=>document.querySelector('[data-workflow-node]');
    await wait(()=>card()?.offsetWidth);
    state.canvas=Math.round(performance.now()-start);
    start=performance.now();
    card().click();
    $('workflow-node-config-tab').click();
    await wait(()=>$('workflow-node-editor')?.offsetWidth);
    state.node=Math.round(performance.now()-start);
    state.stage='passed';
  } catch(error){state.stage='failed'; state.error=error.stack;}
})();
