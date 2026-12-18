/* gstack /browse. Real loopback requests against the disposable mock model. */
(() => {
  if (location.origin !== 'http://127.0.0.1:19578') throw Error('Use the disposable comparison fixture');
  const state = window.comparisonQA = {stage:'running', checks:[], seeded:[], posts:0, reports:[]};
  const wait = async (fn, label) => {
    const end = Date.now()+45000;
    do {
      const value = await fn();
      if (value) return value;
      await new Promise(resolve => setTimeout(resolve, 80));
    } while (Date.now()<end);
    throw Error(label+' / '+$('comparison-status').textContent);
  };
  const assert = (pass, message) => { if (!pass) throw Error(message); };
  const shot = async stage => {
    state.stage = stage;
    await wait(() => window.comparisonContinue === stage, stage);
  };
  const original = window.fetch;
  let fail = false, hold, release;
  window.fetch = async (path, options) => {
    if (path==='/api/tasks' && options?.method==='POST') state.posts++;
    if (String(path).endsWith('/report')) {
      state.reports.push(path);
      return original(path,options);
    }
    if (String(path).startsWith('/api/tasks/compare?')) {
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
  const history=$('recent-dialog'), dialog=$('comparison-dialog'), table=$('comparison-table');
  const pick=id=>[...$('recent-list').querySelectorAll('[data-compare]')].find(el=>el.dataset.compare===id);
  const shown=()=>dialog.open && !$('comparison-data').hidden && table.rows.length>=9;
  (async () => {
    await wait(()=>memoryKey && consoleConfigState==='ready' && document.body.dataset.view==='reports' &&
      AnalysisMode.active()==='standard' && !$('reports-list').inert,'initialize');
    const scope=AnalysisMode.capture();
    const request=(path,method='GET',body)=>api(path,method,body,undefined,scope);
    const create=async ()=>(await request('conversations','POST',{})).id;
    async function seed(subject, cid) {
      const prediction={...sample().prediction, subject, direction:state.seeded.length ? 'down' : 'up',
        horizon:{unit:'trading_days',value:state.seeded.length ? 10 : 5},
        model_version:state.seeded.length ? 'fixture-v2' : 'fixture-v1', prediction_id:'console-test-'+state.seeded.length};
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
    for (let i=0;i<7;i++) await seed(i===0?'SH600519':'600519.SH',cid);
    const first=state.seeded[0], last=state.seeded.at(-1);
    $('reports-refresh').click();
    const link=await wait(()=>document.querySelector('.report-history-link'),'report-center entry');
    link.click();
    await wait(()=>history.open && pick(last) && !$('recent-list').inert,'first page');
    assert(!pick(first),'page limit was not applied');
    pick(last).click();
    assert(pick(last).getAttribute('aria-pressed')==='true','first selection');
    pick(last).click();
    assert(pick(last).getAttribute('aria-pressed')==='false','cancel selection');
    pick(last).click();
    $('recent-more').click();
    await wait(()=>pick(first) && !$('recent-list').inert,'next page');
    assert(pick(first).textContent==='与此对比','cross-page selection');
    fail=true;
    pick(first).focus();
    pick(first).click();
    await wait(()=>!$('comparison-retry').hidden,'retry 503');
    $('comparison-retry').click();
    await wait(shown,'pair');
    const row=label=>[...table.rows].find(r=>r.cells[0].textContent===label);
    assert(row('预测方向').cells[1].textContent==='下跌' && row('预测方向').cells[2].textContent==='上涨','order');
    assert(row('预测周期').classList.contains('different') && $('comparison-status').textContent.includes('预测周期不同'),'warning');
    await shot('comparison-light');
    applyTheme('dark',{animate:false});
    await shot('comparison-dark');
    applyTheme('light',{animate:false});
    $('comparison-swap').click();
    assert(row('预测方向').cells[1].textContent==='上涨','swap');
    table.querySelector('button').click();
    const frame=await wait(()=>document.querySelector('iframe.wfchat-report'),'preview');
    assert(frame.hasAttribute('sandbox') && state.reports.at(-1).includes(first),'preview swapped report');
    frame.closest('dialog').close();
    $('comparison-close').click();
    assert(!dialog.open && !table.rows.length && history.open && document.activeElement===pick(first),'focus restored');
    state.checks.push('history across pages, deselect, retry 503, mismatch, swap, original preview and focus');
    await request('tasks/'+first,'DELETE');
    pick(first).click();
    await wait(()=>dialog.open && $('comparison-status').textContent.includes('已删除'),'stale task');
    assert(!table.rows.length && $('comparison-retry').hidden,'private data retained');
    $('comparison-close').click();
    $('recent-refresh').click();
    await wait(()=>!$('recent-list').inert && !pick(first) && pick(last),'refresh');
    assert(pick(last).textContent==='选作对比','refresh retained selection');
    pick(last).click();
    hold=true;
    pick(state.seeded[1]).click();
    await wait(()=>release,'held response');
    const other=await request('memory/access','POST',{});
    await useMemoryKey(other.key,{owner:other.owner});
    release();
    await new Promise(resolve=>setTimeout(resolve,180));
    assert(!dialog.open && !history.open && !table.rows.length && !$('recent-list').childElementCount &&
      !$('comparison-title').textContent.includes('600519') && state.posts===7,'identity isolation or resubmission');
    state.checks.push('deleted report, refresh clears selection, delayed owner change, no new submissions');
    state.stage='passed';
  })().catch(error=>{ state.stage='failed';state.error=String(error);state.stack=error.stack; });
})();
