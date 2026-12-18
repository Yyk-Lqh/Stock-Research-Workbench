/* gstack /browse. Real loopback requests against the disposable mock model. */
(() => {
  if (location.origin !== 'http://127.0.0.1:19579') throw Error('Use the disposable research home fixture');
  const state = window.homeQA = {stage:'running', checks:[], seeded:[], posts:0, reports:[], reads:0, watches:0, market:0};
  const wait = async (fn, label) => {
    const end = Date.now()+45000;
    do {
      const value = await fn();
      if (value) return value;
      await new Promise(resolve => setTimeout(resolve, 80));
    } while (Date.now()<end);
    throw Error(label+' / '+location.hash+' / '+$('home-error').textContent+' / '+$('lookup-status').textContent);
  };
  const assert = (pass, message) => { if (!pass) throw Error(message); };
  const shot = async stage => {
    state.stage = stage;
    await wait(() => window.homeContinue === stage, stage);
  };
  const original = window.fetch;
  let fail = false, failWatch = false, hold, release;
  window.fetch = async (path, options) => {
    if (path==='/api/tasks' && options?.method==='POST') state.posts++;
    if (String(path).endsWith('/report')) {
      state.reports.push(path);
      return original(path,options);
    }
    if (String(path).startsWith('/api/market/') && document.body.dataset.view==='home') state.market++;
    if (path==='/api/memory/watchlist' && options?.method==='GET') {
      state.watches++;
      if (failWatch) {
        failWatch=false;
        return new Response('{}',{status:503});
      }
    }
    if (path==='/api/tasks/reports?limit=5') {
      state.reads++;
      if (fail) {
        fail=false;
        return new Response('{"error":{"message":"fixture unavailable"}}',{status:503});
      }
      if (hold) {
        const response=await original(path,options);
        hold=false;
        await new Promise(resolve=>{ release=resolve; });
        return response;
      }
    }
    return original(path,options);
  };
  const reports=$('home-reports'), watch=$('home-watch'), dialog=$('lookup-dialog');
  const home=()=>document.body.dataset.view==='home' && !$('home-error').textContent;
  const ready=()=>home() && [reports,watch].every(el=>el.getAttribute('aria-busy')==='false');
  const enter=async()=>{
    document.querySelector('button[data-view="home"]').click();
    await wait(ready,'home loaded');
  };
  const found=symbol=>wait(()=>dialog.open && !$('lookup-result').hidden &&
    $('lookup-symbol').textContent===symbol,'lookup '+symbol);
  (async () => {
    await wait(()=>memoryKey && consoleConfigState==='ready' && ready(),'first mobile launch');
    assert(!$('home-guide').hidden && !$('home-add').hidden && $('home-consent').textContent==='未授权','empty state');
    const paths=performance.getEntriesByType('resource').map(entry=>new URL(entry.name).pathname);
    assert(['tasks/reports','memory/watchlist'].every(name=>paths.filter(path=>path==='/api/'+name).length===1)
      && !paths.includes('/api/market/snapshot'),'initial requests');
    if (!sessionStorage.getItem('empty-home')) {
      sessionStorage.setItem('empty-home','1');
      history.replaceState(null,'','/');
      state.stage='reload';
      return;
    }
    assert(!ResearchHome.hasWork(),'empty autosave treated as a draft');
    $('sidebar-toggle').click();
    await wait(()=>!$('sidebar').inert,'open mobile navigation');
    await enter();
    await wait(()=>document.activeElement===$('home-title') && $('sidebar').inert,'mobile focus');
    await shot('home-empty');
    $('home-guide').click();
    await wait(()=>location.hash==='#overview','guide');
    await enter();
    $('home-model').click();
    await wait(()=>location.hash==='#settings/models' && $('models').checkVisibility(),'models');
    await enter();
    $('home-market').click();
    await wait(()=>location.hash==='#analysis' && !$('composer-popover').hidden,'market controls');
    ComposerControls.close();
    await enter();
    state.checks.push('empty autosave reload, guide, model settings and market controls');
    const scope=AnalysisMode.capture();
    const request=(path,method='GET',body)=>api(path,method,body,undefined,scope);
    const create=async ()=>(await request('conversations','POST',{})).id;
    async function seed(subject, cid) {
      const prediction={...sample().prediction, subject, prediction_id:'console-test-'+state.seeded.length};
      const task=await request('tasks','POST',{conversation_id:cid,prediction,message:'合成研究 '+subject});
      state.seeded.push(task.id);
      await wait(async () => {
        const value=await request('tasks/'+task.id);
        assert(!['failed','canceled'].includes(value.status.state),JSON.stringify(value.metadata.error));
        return value.status.state==='completed';
      },'synthetic report');
      return task.id;
    }
    $('home-code').value='600519';
    $('home-search').requestSubmit();
    await wait(()=>dialog.open && document.activeElement===$('lookup-market'),'explicit market');
    $('lookup-market').value='SH';
    $('lookup-market').dispatchEvent(new Event('change',{bubbles:true}));
    $('lookup-form').requestSubmit();
    await found('600519.SH');
    $('lookup-watch').click();
    await wait(()=>watch.childElementCount===1,'inline watch update');
    $('lookup-close').click();
    $('home-manage').click();
    await wait(()=>$('watch-dialog').open && !$('watch-add').disabled,'manage watch');
    $('watch-symbol').value='000001.SZ';
    $('watch-form').requestSubmit();
    await wait(()=>watch.childElementCount===2 && !$('watch-refresh').disabled,'second watch');
    document.querySelector('[data-watch-symbol="600519.SH"]').click();
    await found('600519.SH');
    $('lookup-close').click();
    state.checks.push('ordinary startup, explicit exchange, watchlist add and lookup');
    for (const code of ['830001.BJ','000001.SZ','600519.SH']) await seed(code,await create());
    fail=true;
    $('home-refresh').click();
    await wait(()=>ready() && !$('home-reports-retry').hidden,'partial failure');
    const watches=state.watches;
    assert(watches && watch.childElementCount===2,'watch unavailable');
    $('home-reports-retry').click();
    await wait(()=>ready() && reports.childElementCount===3,'retry');
    assert(watches===state.watches && reports.firstChild.textContent.includes('600519.SH'),'retry scope');
    failWatch=true;
    $('home-refresh').click();
    await wait(()=>ready() && !$('home-watch-retry').hidden,'watch failure');
    assert(watch.childElementCount===2 && reports.childElementCount===3,'lost last successful list');
    const previous=state.reads;
    $('home-watch-retry').click();
    await wait(ready,'watch retry');
    assert(previous===state.reads && $('home-watch-retry').hidden,'watch retry scope');
    const reads=state.reads, watchReads=state.watches, start=performance.now();
    $('home-refresh').click();
    $('home-refresh').click();
    await wait(ready,'refresh settled');
    state.refreshMs=Math.round(performance.now()-start);
    assert(state.reads===reads+1 && state.watches===watchReads+1 && !state.reports.length,'duplicate or eager fetch');
    state.checks.push('503 isolated, targeted retry, coalesced refresh, no eager report preview');
    await shot('home-ready');
    applyTheme('dark',{animate:false});
    await shot('home-dark');
    applyTheme('light',{animate:false});
    reports.querySelector('button').click();
    const frame=await wait(()=>document.querySelector('iframe.wfchat-report'),'preview');
    assert(frame.hasAttribute('sandbox') && state.reports.at(-1).includes(state.seeded.at(-1)),'wrong report');
    frame.closest('dialog').close();
    $('home-all').click();
    await wait(()=>location.hash==='#reports','reports navigation');
    history.back();
    await wait(ready,'back to home');
    $('home-new').click();
    await wait(()=>document.body.dataset.view==='analysis' && !$('task-form').inert && $('conversation-id').value,'create');
    const draft=$('conversation-id').value;
    $('conversation-message').value='草稿保护';
    $('conversation-message').dispatchEvent(new Event('input',{bubbles:true}));
    $('p-subject').value='830001.BJ';
    $('p-subject').dispatchEvent(new Event('input',{bubbles:true}));
    const before=$('task-data').value;
    history.replaceState(null,'','/');
    ConsoleNavigation.restore();
    assert(location.hash==='#analysis' && ResearchHome.hasWork(),'resume priority');
    await enter();
    watch.querySelector('button').click();
    await found('000001.SZ');
    history.back();
    await wait(()=>location.hash==='#analysis' && !dialog.open,'back closes lookup');
    await enter();
    $('home-return').click();
    await wait(()=>document.body.dataset.view==='analysis','return');
    assert($('conversation-id').value===draft && $('task-data').value===before,'return changed draft');
    await enter();
    watch.querySelector('button').click();
    await found('000001.SZ');
    $('lookup-new').click();
    await wait(()=>!dialog.open && $('p-subject').value==='000001.SZ','prefill');
    const saved=AnalysisMode.read(draftKey(draft));
    assert(saved.message==='草稿保护' && saved.data===before && $('conversation-id').value!==draft &&
      !$('task-notify').checked,'lost original draft or sent notification');
    state.checks.push('sandbox preview, browser back, return to draft, new prefilled analysis');
    await enter();
    hold=true;
    $('home-refresh').click();
    await wait(()=>release,'held response');
    const other=await request('memory/access','POST',{});
    await useMemoryKey(other.key,{owner:other.owner});
    release();
    await new Promise(resolve=>setTimeout(resolve,180));
    if (!home()) await enter();
    await wait(ready,'new owner');
    assert(!reports.childElementCount && !watch.childElementCount && !$('home-code').value && !$('home-guide').hidden,'stale owner');
    assert(state.posts===3 && !state.market,'unexpected task or market request');
    state.checks.push('identity change ignored delayed list, no implicit new task or market request');
    state.stage='passed';
  })().catch(error=>{ state.stage='failed';state.error=String(error);state.stack=error.stack; });
})();
