/* gstack /browse. Real loopback requests against the disposable mock model. */
(() => {
  if (location.origin !== 'http://127.0.0.1:19575') throw Error('Use the disposable recent research fixture');
  const state = window.recentQA = {stage:'running', checks:[], seeded:[], posts:0, reports:[]};
  const wait = async (fn, label) => {
    const end = Date.now()+25000;
    do {
      const value = await fn();
      if (value) return value;
      await new Promise(resolve => setTimeout(resolve, 80));
    } while (Date.now()<end);
    throw Error(label+' / '+$('recent-status').textContent);
  };
  const assert = (pass, message) => { if (!pass) throw Error(message); };
  const shot = async stage => {
    state.stage = stage;
    await wait(() => window.recentContinue === stage, stage);
  };
  const dialog = $('recent-dialog'), list = $('recent-list');
  const rows = () => [...list.children];
  const get = (id, label) => [...list.querySelectorAll('button')].find(el =>
    el.textContent===label && el.parentElement.parentElement.dataset.researchId===id);
  const original = window.fetch;
  let fail = false, hold, release;
  window.fetch = async (path, options) => {
    if (path==='/api/tasks' && options?.method==='POST') state.posts++;
    if (String(path).endsWith('/report')) state.reports.push(path);
    if (String(path).startsWith('/api/tasks/research?')) {
      if (fail) {
        fail = false;
        return new Response('{"error":{"message":"fixture unavailable"}}',{status:503});
      }
      if (hold) {
        const response = await original(path, options);
        hold = false;
        await new Promise(resolve => { release=resolve; });
        return response;
      }
    }
    return original(path, options);
  };
  const open = async () => {
    AnalysisInput.open('input');
    await wait(() => $('recent-open').checkVisibility() && !$('recent-open').disabled, 'recent entry');
    $('recent-open').click();
    await wait(() => dialog.open && !list.inert, 'list available');
  };
  (async () => {
    await wait(() => memoryKey && consoleConfigState==='ready','initialize');
    ConsoleNavigation.navigate('analysis',{analysisMode:'standard'});
    await wait(() => AnalysisMode.active()==='standard' && !$('task-form').inert, 'standard mode');
    await Workbench.newAnalysis();
    const scope=AnalysisMode.capture(), draft=$('conversation-id').value;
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
    await open();
    assert($('recent-status').textContent.includes('还没有'),'empty list');
    $('recent-close').click();
    for (let i=1;i<=6;i++) await seed('00000'+i+'.SZ', await create());
    const cid=await create();
    const first=await seed('sh600519', cid);
    const second=await seed('600519.SH', cid);
    $('conversation-message').value='保留这份草稿';
    $('conversation-message').dispatchEvent(new Event('input',{bubbles:true}));
    await request('memory/watchlist','PUT',{revision:0,action:'add',symbol:'600519.SH'});
    $('watch-open').click();
    const shortcut=await wait(()=>document.querySelector('[aria-label="查看历史报告 600519.SH"]'),'watchlist history');
    shortcut.click();
    await wait(()=>dialog.open && !list.inert && rows().length===2,'watchlist subject results');
    assert(get(first,'查看报告') && get(second,'查看报告') && $('recent-back').hidden,'history mixed subjects');
    $('recent-close').click();
    assert($('watch-dialog').open,'closing history lost the watchlist');
    $('watch-close').click();
    state.checks.push('watchlist opens only its own reports and retains the draft');
    await open();
    assert(rows().length===6 && get(second,'全部报告') && !$('recent-more').hidden, 'grouped first page');
    const source = await request('tasks/'+second+'/analysis');
    const expected = source.status==='degraded' ? '分析降级' : '分析正常';
    assert(rows()[0].textContent.includes(source.prediction.model_version) && rows()[0].textContent.includes(expected),
      'synthetic report provenance and status');
    await shot('recent-list');
    fail=true;
    $('recent-more').click();
    await wait(()=>!list.inert && $('recent-status').textContent.includes('读取失败'),'retry offered');
    assert(rows().length===6,'failure discarded loaded rows');
    $('recent-more').click();
    await wait(()=>rows().length===7 && $('recent-more').hidden,'second page');
    get(second,'全部报告').click();
    await wait(()=>rows().length===2 && !list.inert,'history');
    assert(!get(first,'继续分析') && get(second,'继续分析'),'latest turn check');
    await shot('recent-history');
    get(first,'查看报告').click();
    const frame=await wait(()=>document.querySelector('.wfchat-report'),'report frame');
    assert(frame.srcdoc.toUpperCase().includes('SH600519') && frame.hasAttribute('sandbox'),'saved report');
    await shot('recent-report');
    frame.closest('dialog').close();
    $('recent-back').click();
    assert(rows().length===7 && $('conversation-message').value==='保留这份草稿' &&
      $('conversation-id').value===draft && state.posts===8,'preview changed the draft or issued tasks');
    state.checks.push('empty, grouped, more with retry, history, read-only report and draft retention');
    const newest=await seed('600519.SH',cid);
    get(second,'继续分析').click();
    await wait(()=>$('recent-status').textContent.includes('原会话已有变更'),'outdated continuation rejected');
    $('recent-refresh').click();
    await wait(()=>!list.inert && get(newest,'继续分析'),'refreshed latest');
    $('recent-close').click();
    $('watch-open').click();
    const again=await wait(()=>document.querySelector('[aria-label="查看历史报告 600519.SH"]'),'return to watchlist');
    again.click();
    await wait(()=>dialog.open && !list.inert && get(newest,'继续分析'),'latest from watchlist');
    get(newest,'继续分析').click();
    await wait(()=>!dialog.open && $('conversation-id').value===cid && Workbench.result()?.id===newest &&
      document.activeElement===$('conversation-message'),'original conversation resumed');
    assert(!$('watch-dialog').open && state.posts===9 && !$('task-notify').checked,'unexpected submission or email');
    state.checks.push('stale continuation blocked, latest conversation resumed without submission');
    await open();
    hold=true;
    $('recent-refresh').click();
    await wait(()=>release,'delayed response');
    const next=await request('memory/access','POST',{});
    await useMemoryKey(next.key,{owner:next.owner});
    release();
    await new Promise(resolve=>setTimeout(resolve,180));
    assert(!dialog.open && !list.childElementCount && !$('recent-status').textContent,'other owner saw old data');
    state.checks.push('stale response discarded after identity change');
    state.stage='passed';
  })().catch(error=>{ state.stage='failed';state.error=String(error);state.stack=error.stack; });
})();
