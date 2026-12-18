/* gstack /browse, disposable local providers only. */
(() => {
  if (location.origin !== 'http://127.0.0.1:19583') throw Error('Use the market settings fixture');
  const state = window.sourcesQA = {stage:'running',checks:[],snapshots:0,posts:0};
  const wait = async (test,label) => {
    const end=Date.now()+32000;
    do {
      if (test()) return;
      await new Promise(resolve=>setTimeout(resolve,70));
    } while(Date.now()<end);
    throw Error(label+' / '+location.hash+' / '+$('sources-status').textContent+' / '+$('sources-detail').textContent);
  };
  const assert=(ok,label)=>{ if (!ok) throw Error(label); };
  const shot=async stage=>{
    state.stage=stage;
    await wait(()=>window.sourcesContinue===stage,stage);
  };
  const dialog=$('sources-dialog'), toggle=$('sources-auto'), clear=$('sources-clear');
  const market='stock:market_context', other='stock:price_performance';
  const field=id=>document.querySelector('[data-analysis-tool="'+id+'"]');
  const home=async()=>{
    ConsoleNavigation.navigate('home');
    await wait(()=>$('home-sources').checkVisibility() && AnalysisMode.active()==='standard','ordinary home');
  };
  const open=async()=>{
    $('home-sources').focus();
    $('home-sources').click();
    await wait(()=>dialog.open && !$('sources-refresh').disabled,'load configuration');
  };
  const close=()=>$('sources-close').click();
  const edit=value=>{
    $('p-subject').value=value;
    $('p-subject').dispatchEvent(new Event('input',{bubbles:true}));
  };
  let fail=false, hold=false, release;
  const original=window.fetch;
  window.fetch=async(path,options)=>{
    if (path==='/api/market/snapshot') state.snapshots++;
    if (path==='/api/tasks' && options?.method==='POST') state.posts++;
    if (path==='/api/memory/tools' && options?.method==='GET') {
      if (fail) {fail=false;return new Response('{}',{status:503});}
      if (hold) {
        hold=false;
        const result=await original(path,options);
        await new Promise(resolve=>{release=resolve;});
        return result;
      }
    }
    return original(path,options);
  };
  (async()=>{
    await wait(()=>memoryKey && consoleConfigState==='ready' && document.body.dataset.view==='home','boot');
    await open();
    assert($('sources-list').textContent.includes('腾讯行情') && $('sources-list').textContent.includes('历史收盘价'),'source capability');
    assert(!state.snapshots && !performance.getEntriesByType('resource').some(r=>r.name.endsWith('/api/market/snapshot')),'quote while on home');
    if (!sessionStorage.getItem('sources-paused')) {
      assert(toggle.checked && clear.hidden && $('sources-detail').textContent.includes('管理金融工具'),'new owner');
      toggle.click();
      assert(!toggle.checked && $('home-feed').textContent.includes('暂停'),'pause');
      sessionStorage.setItem('sources-paused','1');
      state.stage='reload';
      return;
    }
    sessionStorage.removeItem('sources-paused');
    assert(!toggle.checked,'saved preference');
    fail=true;
    $('sources-refresh').click();
    await wait(()=>!$('sources-refresh').disabled && $('sources-status').dataset.failed==='true','503');
    assert(!$('sources-list').childElementCount,'stale catalog');
    $('sources-refresh').click();
    await wait(()=>!$('sources-refresh').disabled && $('sources-list').childElementCount===1,'retry');
    close();
    assert(document.activeElement===$('home-sources'),'focus restore');
    state.checks.push('pause persisted after reload, catalog failure and retry, restored focus');
    await open();
    $('sources-tools').click();
    await wait(()=>location.hash==='#tools' && document.querySelector('[data-tools-tab="finance"]').getAttribute('aria-selected')==='true','financial tools');
    const scope=AnalysisMode.capture();
    const change=(id,method)=>api('memory/tools/'+encodeURIComponent(id),method,undefined,undefined,scope);
    await change(market,'PUT');
    await change(other,'PUT');
    await home();
    await open();
    $('sources-review').click();
    await wait(()=>location.hash==='#analysis' && field(market),'tool picker');
    ComposerControls.close();
    await Workbench.newAnalysis();
    $('load-mock').click();
    edit('600519.SH');
    const before=$('task-data').value;
    $('composer-tools').click();
    await wait(()=>field(market) && !field(market).disabled && field(other),'installed choices');
    field(other).click();
    field(market).click();
    ComposerControls.close();
    const request={};
    ComposerControls.applyTools(request);
    assert(request.market_subject==='600519.SH' && request.market_revision.length===64,'version in request');
    await home();
    await open();
    const granted=()=>$('sources-grant').dataset.active==='true';
    assert(granted() && !clear.hidden && !state.snapshots,'paused hall independent of one-round grant');
    await wait(()=>$('notice').hidden,'sample notice');
    await shot('sources-light');
    applyTheme('dark',{animate:false});
    await shot('sources-dark');
    applyTheme('light',{animate:false});
    await change(market,'DELETE');
    await change(market,'PUT');
    $('sources-refresh').click();
    await wait(()=>!$('sources-refresh').disabled && !granted(),'new version');
    assert(!clear.hidden && $('home-consent').textContent.includes('重新授权'),'no implicit renewal');
    let rejected=false;
    try {ComposerControls.applyTools({});} catch (_) {rejected=true;}
    assert(rejected,'stale submission');
    $('sources-review').click();
    await wait(()=>!$('composer-popover').hidden && field(market) && !field(market).disabled,'reconfirm');
    field(market).click();
    ComposerControls.close();
    await home();
    await open();
    assert(granted(),'explicit renewal');
    clear.click();
    assert(!granted() && clear.hidden && ComposerControls.toolSnapshot().join()===other &&
      $('task-data').value===before,'targeted withdrawal');
    const after={market_revision:request.market_revision};
    ComposerControls.applyTools(after);
    assert(!after.market_revision && !after.market_subject,'withdrawn version in payload');
    state.checks.push('version-bound consent, reinstall, renewal, selective removal preserves other tools and raw input');
    toggle.click();
    assert(toggle.checked && !state.snapshots,'no immediate quote on home');
    close();
    $('home-return').click();
    await wait(()=>state.snapshots>0,'resume hall');
    const count=state.snapshots;
    window.dispatchEvent(new Event('offline'));
    await PonyMarketFeed.pull();
    assert(state.snapshots===count && PonyMarketFeed.current().status==='down','offline pause');
    window.dispatchEvent(new Event('online'));
    await wait(()=>state.snapshots===count+1,'reconnect on workbench');
    await home();
    await open();
    const write=Storage.prototype.setItem;
    try {
      Storage.prototype.setItem=function(key,value){
        if (key.endsWith('.hall-auto-refresh')) throw Error('storage unavailable');
        return write.call(this,key,value);
      };
      toggle.click();
      assert(toggle.checked && $('sources-feedback').textContent.includes('无法保存'),'failed write was shown as saved');
    } finally {Storage.prototype.setItem=write;}
    toggle.click();
    hold=true;
    $('sources-refresh').click();
    await wait(()=>release,'delayed load');
    const next=await api('memory/access','POST',{},undefined,scope);
    await useMemoryKey(next.key,{owner:next.owner});
    release();
    await new Promise(resolve=>setTimeout(resolve,180));
    assert(!dialog.open && !$('sources-list').childElementCount,'late old catalog');
    await home();
    await open();
    assert(toggle.checked && clear.hidden && !granted() && $('sources-detail').textContent.includes('管理金融工具'),'new identity isolated');
    assert(!state.posts,'implicit task');
    state.checks.push('resume only in workbench, offline recovery, storage failure, late response ignored, independent owner preference and tools');
    state.stage='passed';
  })().catch(error=>{state.stage='failed';state.error=String(error);state.stack=error.stack;});
})();
