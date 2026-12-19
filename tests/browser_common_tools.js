/* gstack /browse. Only the isolated fixture can seed these ordinary analysis records. */
(() => {
  if (location.origin !== 'http://127.0.0.1:19584') throw Error('Use the disposable common tools fixture');
  const state = window.commonQA = {stage:'running',tasks:[],checks:[],reads:[],writes:[]};
  const dialog=$('common-dialog'), list=$('common-list'), search=$('common-search');
  const perf='stock:price_performance', avg='stock:price_averages', vol='stock:price_volatility';
  const assert=(ok,label)=>{if (!ok) throw Error(label);};
  const wait=async(test,label)=>{
    const end=Date.now()+38000;
    do {
      const result=await test();
      if (result) return result;
      await new Promise(resolve=>setTimeout(resolve,65));
    } while (Date.now()<end);
    throw Error(label+' / '+location.hash+' / '+$('common-status').textContent+' / '+$('common-errors').textContent);
  };
  const shot=async stage=>{
    state.stage=stage;
    await wait(()=>window.commonContinue===stage,stage);
  };
  const filter=order=>document.querySelector('[data-common-order="'+order+'"]').click();
  const row=id=>list.querySelector('[data-common-tool="'+id+'"]');
  const first=()=>list.querySelector('[data-common-tool]')?.dataset.commonTool;
  const ready=()=>dialog.open && !$('common-refresh').disabled;
  const open=async()=>{
    $('home-tools').focus();
    $('home-tools').click();
    await wait(ready,'common tools loaded');
  };
  const refresh=async()=>{
    $('common-refresh').click();
    await wait(ready,'refresh');
  };
  const home=async()=>{
    ConsoleNavigation.navigate('home');
    await wait(()=>document.body.dataset.view==='home' && $('home-tools').checkVisibility(),'home');
  };
  const input=value=>{
    search.value=value;
    search.dispatchEvent(new Event('input',{bubbles:true}));
  };
  let fail,hold,release,guard=false,duplicate=false,large=false;
  const original=window.fetch;
  window.fetch=async(path,options)=>{
    if (guard) {
      if (options?.method && options.method!=='GET') state.writes.push(path);
      if (String(path).startsWith('/api/memory/tools')) state.reads.push(path);
    }
    const key=path==='/api/memory/tools'?'catalog':path==='/api/memory/tools/history?view=usage'?'usage':
      String(path).startsWith('/api/memory/tools/history?binding=')?'detail':'';
    if (key && fail===key) {
      fail=null;
      return new Response('{}',{status:503});
    }
    const response=await original(path,options);
    if (key && hold===key) {
      hold=null;
      await new Promise(resolve=>{release=resolve;});
    }
    if (large && key==='catalog') {
      const body=await response.json();
      for (let index=0;index<9;index++) body.tools.push({kind:'mcp-tool',name:'合成只读项目 '+index,
        id:'a'.repeat(32)+':test_'+index,source:'模拟来源',installed:true,available:false,reason:'契约待复核'});
      return Response.json(body);
    }
    if (duplicate && key==='catalog') {
      const body=await response.json();
      body.tools.find(t=>t.id===vol).name=body.tools.find(t=>t.id===perf).name;
      return Response.json(body);
    }
    return response;
  };
  (async()=>{
    await wait(()=>memoryKey && consoleConfigState==='ready' && $('home-tools').checkVisibility(),'home initialized');
    assert(!performance.getEntriesByType('resource').some(r=>r.name.includes('/api/memory/tools/history?view=usage')),'eager usage');
    await open();
    assert(!list.childElementCount && $('common-status').textContent.includes('暂无调用'),'empty state');
    filter('installed');
    assert(!list.childElementCount,'new owner tools');
    $('common-close').click();
    assert(document.activeElement===$('home-tools'),'restore focus');
    const scope=AnalysisMode.capture();
    const request=(path,method='GET',body)=>api(path,method,body,undefined,scope);
    for (const id of [perf,avg,vol]) await request('memory/tools/'+encodeURIComponent(id),'PUT');
    for (const id of [perf,perf,avg]) {
      const cid=(await request('conversations','POST',{})).id;
      const prediction={...sample().prediction,prediction_id:'common-'+state.tasks.length,subject:'600519.SH'};
      const task=await request('tasks','POST',{prediction,conversation_id:cid,tool_selection:'installed',tools:[id],message:'合成工具验收'});
      state.tasks.push(task.id);
      await wait(async()=>{
        const result=await request('tasks/'+task.id);
        assert(!['failed','canceled'].includes(result.status.state),'fixture task failed');
        return result.status.state==='completed';
      },'finish local analysis');
    }
    await request('memory/tools/'+encodeURIComponent(avg),'DELETE');
    const cid=await Workbench.newAnalysis();
    $('conversation-message').value='保留本轮草稿';
    $('conversation-message').dispatchEvent(new Event('input',{bubbles:true}));
    $('p-subject').value='000001.SZ';
    $('p-subject').dispatchEvent(new Event('input',{bubbles:true}));
    const before=$('task-data').value;
    $('composer-tools').click();
    const selected=await wait(()=>document.querySelector('[data-analysis-tool="'+vol+'"]'),'volatility field');
    selected.click();
    ComposerControls.close();
    await home();
    guard=true;
    await open();
    assert(first()===avg && !row(vol) && row(avg).textContent.includes('未安装'),'recent and removed tool');
    row(avg).click();
    await wait(()=>list.querySelector('.common-history > div'),'uninstalled history');
    assert(!list.querySelector('.common-detail button'),'uninstalled tool is actionable');
    filter('count');
    assert(first()===perf && row(perf).textContent.includes('2 次'),'rank by frequency');
    fail='detail';
    row(perf).click();
    const retry=await wait(()=>list.querySelector('.common-history button'),'retry detail');
    retry.click();
    await wait(()=>list.querySelectorAll('.common-history > div').length===2,'recent attempts');
    assert(state.reads.length===5 && !state.writes.length,'unexpected requests');
    state.checks.push('empty, latest, frequency, removed history, retry exact detail without writes');
    await shot('common-light');
    applyTheme('dark',{animate:false});
    await shot('common-dark');
    applyTheme('light',{animate:false});
    filter('installed');
    assert(!row(avg) && row(vol) && row(perf),'installed filter');
    input('不存在的测试项目');
    assert(!list.childElementCount,'non-match');
    input('波动');
    assert(list.childElementCount===1 && first()===vol,'name search');
    input('');
    large=true;
    await refresh();
    assert(list.childElementCount===8 && !$('common-more').hidden,'bounded list');
    $('common-more').click();
    assert(list.childElementCount===11 && $('common-more').hidden && document.activeElement===list.children[8].firstChild,'append and focus');
    const blocked=list.lastChild;
    blocked.firstChild.click();
    assert(blocked.textContent.includes('暂不可用') && blocked.textContent.includes('契约待复核'),'missing permission reason');
    large=false;
    fail='usage';
    await refresh();
    assert(row(vol) && $('common-errors').textContent.includes('统计'),'installed fallback');
    const prior=state.reads.length;
    $('common-errors').querySelector('button').click();
    await wait(ready,'retry usage');
    assert(state.reads.length===prior+1 && state.reads.at(-1).endsWith('view=usage'),'single retry');
    fail='catalog';
    await refresh();
    assert(row(perf).textContent.includes('待核对'),'failed catalog not marked');
    duplicate=true;
    $('common-errors').querySelector('button').click();
    await wait(ready,'retry directory');
    row(perf).click();
    assert(!state.writes.length,'read-only view changed draft');
    list.querySelector('.common-detail button').click();
    await wait(()=>!dialog.open && location.hash==='#analysis' && document.querySelector('[data-analysis-tool="'+perf+'"]'),'locate exact tool');
    const fields=()=>$('composer-popover').querySelectorAll('[data-analysis-tool]');
    assert(fields().length===1 && !fields()[0].checked,'same name ambiguity or selected automatically');
    const query=$('composer-popover').querySelector('input[type="search"]');
    query.value='';
    query.dispatchEvent(new Event('input',{bubbles:true}));
    await wait(()=>fields().length===2,'clear exact filter');
    assert($('conversation-id').value===cid && $('task-data').value===before && $('conversation-message').value==='保留本轮草稿'
      && ComposerControls.toolSnapshot().join()===vol && !state.writes.length,'changed previous draft');
    duplicate=false;
    ComposerControls.close();
    state.checks.push('independent retries, bounded list, focus, review reason, search, same-name exact handoff, draft preserved');
    await home();
    await open();
    hold='detail';
    row(perf).click();
    await wait(()=>release,'late history');
    row(avg).click();
    await wait(()=>list.querySelector('.common-history > div'),'new history');
    release();
    await new Promise(resolve=>setTimeout(resolve,150));
    assert(list.querySelectorAll('.common-history > div').length===1,'wrong binding after late result');
    assert(!state.writes.length,'implicit task or grant');
    guard=false;
    release=null;
    hold='usage';
    $('common-refresh').click();
    await wait(()=>release,'delayed usage');
    const peer=await request('memory/access','POST',{});
    await useMemoryKey(peer.key,{owner:peer.owner});
    release();
    await new Promise(resolve=>setTimeout(resolve,150));
    assert(!dialog.open && !list.childElementCount && !search.value,'old identity retained');
    await home();
    await open();
    assert(!list.childElementCount && !$('common-errors').textContent,'new identity received history');
    $('common-return').click();
    await wait(()=>!dialog.open && location.hash==='#analysis','back to analysis');
    state.checks.push('late detail, identity reset, return to workbench');
    state.stage='passed';
  })().catch(error=>{state.error=String(error);state.stack=error.stack;state.stage='failed';});
})();
