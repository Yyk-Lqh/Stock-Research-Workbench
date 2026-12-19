/* gstack /browse, synthetic data on the isolated analysis fixture only. */
(() => {
  if (location.origin!=='http://127.0.0.1:19585') throw Error('Use the disposable check fixture');
  const state=window.checkQA={stage:'running',checks:[],writes:[],reads:[],times:[]};
  const dialog=$('check-dialog'), list=$('check-list'), data=$('task-data'), again=$('check-again');
  const assert=(ok,label)=>{ if (!ok) throw Error(label+' / '+$('check-summary').textContent+' / '+list.textContent); };
  const wait=async (test,label)=>{
    const start=performance.now();
    do {
      const result=await test();
      if (result) return result;
      await new Promise(resolve=>setTimeout(resolve,60));
    } while (performance.now()-start<45000);
    assert(false,label);
  };
  const edit=(id,value)=>{
    $(id).value=value;
    $(id).dispatchEvent(new Event('input',{bubbles:true}));
  };
  const close=()=>$('check-close').click();
  const ready=()=>dialog.open && !again.disabled;
  const check=async()=>{
    const start=performance.now();
    $('analysis-check-open').click();
    if (!ready()) await new Promise((resolve,reject)=>{
      const observer=new MutationObserver(()=>{
        if (ready()) {clearTimeout(timeout); observer.disconnect();resolve();}
      });
      const timeout=setTimeout(()=>{observer.disconnect();reject(Error('ready'));},12000);
      observer.observe(again,{attributes:true,attributeFilter:['disabled']});
    });
    state.times.push(+(performance.now()-start).toFixed(2));
  };
  const shot=async stage=>{
    state.stage=stage;
    await wait(()=>window.checkContinue===stage,stage);
  };
  const row=term=>[...list.children].find(item=>item.textContent.includes(term));
  const fix=term=>row(term).querySelector('button').click();
  const market='stock:market_context';
  const original=window.fetch;
  let guard=false, fail=false, hold=false, release;
  window.fetch=async (path,opts)=>{
    if (guard && opts?.method && opts.method!=='GET') state.writes.push(path);
    if (guard && path==='/api/memory/tools') {
      state.reads.push(path);
      if (fail) { fail=false; return new Response('{}',{status:503}); }
      if (hold) {
        const response=await original(path,opts);
        await new Promise(resolve=>{release=resolve;});
        return response;
      }
    }
    return original(path,opts);
  };
  (async()=>{
    await wait(()=>memoryKey && consoleConfigState==='ready' && document.body.dataset.view==='analysis','boot');
    if (AnalysisMode.active()==='professional') {
      AnalysisCheck.open();
      assert(!dialog.open,'professional mode isolation');
    }
    ConsoleNavigation.navigate('analysis',{analysisMode:'standard'});
    await wait(()=>AnalysisMode.active()==='standard' && !$('composer-tools').hidden,'ordinary mode');
    await Workbench.newAnalysis();
    $('load-mock').click();
    edit('conversation-message','核对本轮预测的限制');
    const cid=$('conversation-id').value;
    guard=true;
    edit('p-horizon-value','0');
    assert($('analysis-data-status').dataset.state==='review','invalid horizon marked ready');
    assert($('desktop-feedback-text').textContent.includes('周期须为'),'desktop status inconsistent');
    edit('p-model-version','');
    $('analysis-data-open').click();
    assert($('composer-check').checkVisibility(),'composer entry');
    $('composer-check').click();
    await wait(ready,'initial check');
    assert(row('周期须为') && row('模型版本') && !state.reads.length,'multiple local errors');
    fix('周期须为');
    assert(!dialog.open && document.activeElement.id==='p-horizon-value','focus horizon');
    edit('p-horizon-value','5');
    edit('p-model-version','mock-v1');
    const previous=data.value;
    edit('task-data','null');
    await check();
    fix('JSON');
    assert(document.activeElement===data && data.value==='null','invalid input preserved');
    edit('task-data',previous);
    $('evaluation-enabled').click();
    const definition=data.value;
    await check();
    assert(row('预测归档')?.dataset.level==='blocked' && data.value===definition,'archive validation mutated draft');
    close();
    $('evaluation-enabled').click();
    const source=document.querySelector('[data-fact-field="source"]');
    source.value='';
    source.dispatchEvent(new Event('input',{bubbles:true}));
    await check();
    fix('第 1 条事实');
    assert(document.activeElement===source,'fact source focus');
    source.value='合成样本';
    source.dispatchEvent(new Event('input',{bubbles:true}));
    const valid=data.value;
    const expired=JSON.parse(valid);
    expired.prediction.valid_until=new Date(Date.now()-1000).toISOString();
    edit('task-data',JSON.stringify(expired));
    await check();
    assert(row('已过期')?.dataset.level==='blocked','expired prediction');
    close();
    edit('task-data',valid);
    const sampleData=JSON.parse(valid);
    const prior=new Date(Date.now()-25*3600000).toISOString();
    const mismatched={...sampleData.context,subject:'OTHER.SZ'};
    edit('task-data',JSON.stringify({...sampleData,context:mismatched}));
    await check();
    assert(row('事实标的')?.dataset.level==='blocked','context subject');
    close();
    const oldFacts=sampleData.context.facts.map(f=>({...f,observed_at:prior}));
    edit('task-data',JSON.stringify({...sampleData,context:{...sampleData.context,facts:oldFacts}}));
    await check();
    assert(row('观测时间已超过')?.dataset.level==='blocked','stale fact');
    close();
    edit('task-data',JSON.stringify({prediction:{...sampleData.prediction,generated_at:prior}}));
    await check();
    assert(row('超过 24 小时') && row('客观事实').dataset.level==='optional','stale prediction, optional facts');
    close();
    const near={...sampleData.prediction,valid_until:new Date(Date.now()+1200).toISOString()};
    edit('task-data',JSON.stringify({prediction:near}));
    await check();
    assert(!list.querySelector('[data-level="blocked"]') && row('本轮工具').dataset.level==='optional','optional tools');
    await wait(()=>row('已过期'),'expiry with the dialog open');
    close();
    AnalysisInput.restorePrediction(sampleData.prediction);
    edit('task-data','{}');
    await check();
    assert(row('沿用会话预测') && row('本轮未新增事实'),'inherited prediction');
    close();
    edit('task-data',valid);
    $('task-notify').checked=true;
    $('task-recipient').value='invalid';
    await check();
    assert(row('收件地址')?.dataset.level==='blocked','address validation');
    close();
    $('task-notify').checked=false;
    $('task-recipient').value='';
    state.checks.push('24-hour limit, optional facts and tools, expiration while open, inherited inputs and mail');
    const saved=AnalysisMode.read('model');
    AnalysisMode.write('model','removed-model');
    await check();
    assert(row('分析模型')?.dataset.level==='blocked','deleted model');
    fix('分析模型');
    assert($('composer-popover').checkVisibility(),'model handoff');
    ComposerControls.close();
    AnalysisMode.write('model',saved);
    state.checks.push('multiple errors, first input, bad JSON, archive, missing source, expiry, model removed');
    guard=false;
    const scope=AnalysisMode.capture();
    const install=method=>api('memory/tools/'+encodeURIComponent(market),method,undefined,undefined,scope);
    await install('PUT');
    edit('p-subject','600519.SH');
    $('composer-tools').click();
    const field=await wait(()=>document.querySelector('[data-analysis-tool="stock:market_context"]:not(:disabled)'),'market tool');
    field.click();
    ComposerControls.close();
    const before=data.value;
    guard=true;
    await check();
    assert(row('来源授权有效') && !list.querySelector('[data-level="blocked"]'),'market confirmation');
    close();
    guard=false;
    await install('DELETE');
    await install('PUT');
    guard=true;
    fail=true;
    await check();
    assert(row('目录读取失败')?.dataset.level==='unknown','unavailable catalog');
    again.click();
    await wait(ready,'retry catalog');
    assert(row('重新授权')?.dataset.level==='blocked','old revision');
    assert($('conversation-id').value===cid && data.value===before && $('conversation-message').value==='核对本轮预测的限制'
      && ComposerControls.toolSnapshot().join()===market && !state.writes.length,'check changed draft');
    await wait(()=>$('notice').hidden,'notice hidden');
    applyTheme('light',{animate:false});
    await shot('check-light');
    applyTheme('dark',{animate:false});
    await shot('check-dark');
    state.checks.push('fresh market revision, read failure, retry, install revision mismatch, no writes');
    fix('重新授权');
    assert($('composer-popover').checkVisibility(),'tool handoff');
    ComposerControls.close();
    AnalysisInput.open('input');
    hold=true;
    $('analysis-check-open').click();
    await wait(()=>release,'held response');
    guard=false;
    const peer=await api('memory/access','POST',{},undefined,scope);
    await useMemoryKey(peer.key,{owner:peer.owner});
    release();
    await new Promise(resolve=>setTimeout(resolve,120));
    assert(!dialog.open && !list.childElementCount && !$('check-summary').textContent,'stale identity');
    state.checks.push('identity reset while catalog was in flight');
    state.stage='passed';
  })().catch(error=>{state.error=String(error);state.stack=error.stack;state.stage='failed';});
})();
