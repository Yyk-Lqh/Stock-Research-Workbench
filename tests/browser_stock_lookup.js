/* gstack /browse. Real loopback requests against the disposable mock model. */
(() => {
  if (location.origin !== 'http://127.0.0.1:19577') throw Error('Use the disposable stock lookup fixture');
  const state = window.lookupQA = {stage:'running', checks:[], seeded:[], posts:0, reports:[]};
  const wait = async (fn, label) => {
    const end = Date.now()+45000;
    do {
      const value = await fn();
      if (value) return value;
      await new Promise(resolve => setTimeout(resolve, 80));
    } while (Date.now()<end);
    throw Error(label+' / '+$('lookup-status').textContent);
  };
  const assert = (pass, message) => { if (!pass) throw Error(message); };
  const shot = async stage => {
    state.stage = stage;
    await wait(() => window.lookupContinue === stage, stage);
  };
  const original = window.fetch;
  let fail = false, hold, release;
  window.fetch = async (path, options) => {
    if (path==='/api/tasks' && options?.method==='POST') state.posts++;
    if (String(path).endsWith('/report')) {
      state.reports.push(path);
      return original(path,options);
    }
    if (String(path).startsWith('/api/tasks/stock?')) {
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
  const dialog=$('lookup-dialog'), code=$('lookup-code'), form=$('lookup-form'), result=$('lookup-result');
  const status=()=> $('lookup-status').textContent;
  function query(value,market) {
    code.value=value;
    code.dispatchEvent(new Event('input',{bubbles:true}));
    if (market) {
      $('lookup-market').value=market;
      $('lookup-market').dispatchEvent(new Event('change',{bubbles:true}));
    }
    form.requestSubmit();
  }
  const found = symbol=>wait(()=>!result.hidden && $('lookup-symbol').textContent===symbol, 'query '+symbol);
  const open=async()=>{
    if (innerWidth<=640) {
      $('sidebar-toggle').click();
      await wait(()=>$('lookup-open').checkVisibility() && !$('sidebar').inert,'mobile drawer');
      state.checks.push('opened lookup via narrow drawer');
    }
    $('lookup-open').click();
    await wait(()=>dialog.open && !$('main-content').inert,'open quick lookup');
    assert(document.activeElement===code,'missing initial focus');
  };
  (async () => {
    await wait(()=>memoryKey && consoleConfigState==='ready','initialize');
    ConsoleNavigation.navigate('analysis',{analysisMode:'standard'});
    await wait(() => AnalysisMode.active()==='standard' &&
      !$('lookup-open').hidden && !$('task-form').inert,'standard route');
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
    const cid=await create();
    await seed('SH600519',cid);
    const latest=await seed('600519.SH',cid);
    const draft=await Workbench.newAnalysis();
    $('conversation-message').value='保留这份草稿';
    $('conversation-message').dispatchEvent(new Event('input',{bubbles:true}));
    $('p-subject').value='000001.SZ';
    $('p-subject').dispatchEvent(new Event('input',{bubbles:true}));
    const before=$('task-data').value;
    await open();
    query('ABC');
    assert(status().includes('格式有误'),'invalid symbol');
    query('000001');
    assert(status().includes('请选择') && result.hidden && document.activeElement===$('lookup-market'),'market was guessed');
    query('000001','SZ');
    await found('000001.SZ');
    assert($('lookup-preview').hidden && $('lookup-history').hidden,'no reports');
    await shot('lookup-empty');
    await request('memory/watchlist','PUT',{symbol:'830001.BJ',revision:0,action:'add'});
    $('lookup-watch').click();
    await wait(()=>status().includes('重新查询') && result.hidden, 'stale revision');
    fail=true;
    query('SH600519');
    await wait(()=>status().includes('查询失败'),'simulated 503');
    query('sh600519');
    await found('600519.SH');
    assert($('lookup-summary').textContent.includes('2 份'),'exact count');
    $('lookup-watch').click();
    await wait(()=>status().includes('已加入自选'),'explicit save');
    await shot('lookup-found');
    applyTheme('dark',{animate:false});
    assert(document.documentElement.dataset.theme==='dark','dark theme');
    await shot('lookup-dark');
    applyTheme('light',{animate:false});
    $('lookup-preview').click();
    const frame=await wait(()=>document.querySelector('iframe.wfchat-report'),'latest preview');
    assert(state.reports.at(-1).includes(latest) && frame.hasAttribute('sandbox'),'wrong latest');
    frame.closest('dialog').close();
    $('lookup-history').click();
    await wait(()=>$('recent-list').childElementCount===2,'both reports');
    $('recent-close').click();
    assert(dialog.open && $('task-data').value===before && state.posts===2,'query changed draft or created task');
    state.checks.push('market selection, empty, 409 and 503 recovery, add, exact history and preview');
    const write=Storage.prototype.setItem;
    try {
      Storage.prototype.setItem=function(key,value){
        if (String(key).includes('.draft.')) throw Error('quota');
        return write.call(this,key,value);
      };
      $('conversation-message').value='草稿保护';
      $('lookup-history').click();
      const blocked=await wait(()=>[...$('recent-list').querySelectorAll('button')].find(b=>b.textContent==='继续分析'),'resume from history');
      blocked.click();
      await wait(()=>$('recent-status').textContent.includes('无法保存原草稿'),'storage guard for resume');
      $('recent-close').click();
      $('lookup-new').click();
      await wait(()=>status().includes('无法保存原草稿'),'storage guard');
      assert($('conversation-id').value===draft && $('task-data').value===before,'lost draft');
    } finally { Storage.prototype.setItem=write; }
    $('lookup-new').click();
    await wait(()=>!dialog.open && $('p-subject').value==='600519.SH','new analysis');
    const saved=AnalysisMode.read(draftKey(draft));
    assert(saved.message==='草稿保护' && saved.data===before && $('conversation-id').value!==draft,'original draft lost');
    assert(!$('conversation-message').value && !$('task-notify').checked &&
      !ComposerControls.toolSnapshot().some(item=>String(item).startsWith('stock:')) &&
      JSON.parse($('task-data').value).prediction.subject==='600519.SH' && state.posts===2,'unexpected carryover');
    state.checks.push('storage failure kept draft, new conversation prefilled without tasks or notification');
    await open();
    hold=true;
    query('SZ000001');
    await wait(()=>release,'delayed request');
    query('600519.SH');
    await found('600519.SH');
    release();
    await new Promise(resolve=>setTimeout(resolve,180));
    assert($('lookup-symbol').textContent==='600519.SH' && $('lookup-watch').disabled,'late symbol leaked');
    $('lookup-history').click();
    const resume=await wait(()=>[...$('recent-list').querySelectorAll('button')].find(b=>b.textContent==='继续分析'),'resume button');
    resume.click();
    await wait(()=>!dialog.open && !$('recent-dialog').open && Workbench.result()?.id===latest,'resume original');
    await open();
    hold=true;
    release=null;
    query('SH600519');
    await wait(()=>release,'delayed owner request');
    const other=await request('memory/access','POST',{});
    await useMemoryKey(other.key,{owner:other.owner});
    release();
    await new Promise(resolve=>setTimeout(resolve,180));
    assert(!dialog.open && !code.value && !$('lookup-symbol').textContent && result.hidden,'stale owner');
    ConsoleNavigation.navigate('analysis',{analysisMode:'professional'});
    await wait(()=>$('lookup-open').hidden,'professional isolation');
    assert(state.posts===2,'unexpected task submission');
    state.checks.push('late query ignored, history resume, identity change, professional isolation');
    state.stage='passed';
  })().catch(error=>{ state.stage='failed';state.error=String(error);state.stack=error.stack; });
})();
