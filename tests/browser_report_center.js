/* gstack /browse. Real loopback requests against the disposable mock model. */
(() => {
  if (location.origin !== 'http://127.0.0.1:19576') throw Error('Use the disposable report center fixture');
  const state = window.reportsQA = {stage:'running', checks:[], seeded:[], posts:0, reports:[]};
  const wait = async (fn, label) => {
    const end = Date.now()+25000;
    do {
      const value = await fn();
      if (value) return value;
      await new Promise(resolve => setTimeout(resolve, 80));
    } while (Date.now()<end);
    throw Error(label+' / '+$('reports-status').textContent);
  };
  const assert = (pass, message) => { if (!pass) throw Error(message); };
  const shot = async stage => {
    state.stage = stage;
    await wait(() => window.reportsContinue === stage, stage);
  };
  const original = window.fetch;
  let fail = false, hold, release, savedHtml;
  window.fetch = async (path, options) => {
    if (path==='/api/tasks' && options?.method==='POST') state.posts++;
    if (String(path).endsWith('/report')) {
      state.reports.push(path);
      const response=await original(path,options);
      savedHtml=response.clone().text();
      return response;
    }
    if (String(path).startsWith('/api/tasks/reports?')) {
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
  const list=$('reports-list'), form=$('reports-form');
  const ready = n => !list.inert && list.childElementCount===n;
  const get = label => [...list.querySelectorAll('button')].find(b => b.textContent===label);
  const key='report-center-check';
  (async () => {
    await wait(() => memoryKey && consoleConfigState==='ready' && document.body.dataset.view==='reports' &&
      AnalysisMode.active()==='standard' && !list.inert && $('reports-page').textContent,'direct route');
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
    const saved=JSON.parse(sessionStorage.getItem(key));
    if (!saved) {
      assert(ready(0) && $('reports-status').textContent.includes('暂无报告'),'initial empty state');
      for (let i=0;i<11;i++) await seed('6000'+String(10+i)+'.SH',await create());
      state.cid=await create();
      state.latest=await seed('000001.SZ',state.cid);
      $('reports-refresh').click();
      await wait(()=>ready(10),'initial ten reports');
      assert(list.firstChild.dataset.reportId===state.latest && $('reports-prev').disabled,'first page');
      await shot('reports-page');
      const first=list.firstChild, date=new Date(Date.parse(first.querySelector('time').dateTime)+28800000)
        .toISOString().slice(0,10);
      $('reports-start').value='2026-12-17';
      $('reports-end').value='2026-12-16';
      form.requestSubmit();
      assert($('reports-status').textContent.includes('不能晚于'),'invalid interval accepted');
      $('reports-start').value=$('reports-end').value=date;
      $('reports-q').value='SZ000001';
      $('reports-filter').value=first.querySelector('.report-state').dataset.state;
      form.requestSubmit();
      await wait(()=>ready(1) && list.firstChild.dataset.reportId===state.latest,'three filters');
      await shot('reports-filtered');
      get('查看报告').click();
      const frame=await wait(()=>document.querySelector('.wfchat-report'),'report frame');
      assert(frame.srcdoc.includes('000001') && frame.hasAttribute('sandbox'),'preview saved report');
      const preview=frame.closest('dialog');
      const download=[...preview.querySelectorAll('button')].find(b=>b.textContent==='下载原报告');
      const click=HTMLAnchorElement.prototype.click;
      const createURL=URL.createObjectURL;
      let content, objectURL;
      try {
        URL.createObjectURL=blob=>{
          content=blob.text();
          objectURL=createURL.call(URL,blob);
          return objectURL;
        };
        HTMLAnchorElement.prototype.click=function() {
          assert(this.download==='analysis-'+state.latest+'.html' && this.href.startsWith('blob:'),'download name');
          assert(this.href===objectURL,'unexpected download URL');
        };
        download.click();
      } finally { HTMLAnchorElement.prototype.click=click; URL.createObjectURL=createURL; }
      const html=await content;
      assert(html && html===await savedHtml,'download differs from saved report');
      state.checks.push('download filename and HTML verified before filesystem handoff');
      preview.close();
      $('reports-clear').click();
      await wait(()=>ready(10) && !$('reports-q').value,'clear');
      $('reports-q').value='6000';
      form.requestSubmit();
      await wait(()=>ready(10) && list.firstChild.dataset.reportId!==state.latest,'filter codes');
      fail=true;
      $('reports-next').click();
      await wait(()=>!$('reports-retry').hidden && ready(10),'failed page retained');
      $('reports-retry').click();
      await wait(()=>ready(1) && $('reports-next').disabled,'retry page');
      assert(list.firstChild.dataset.reportId===state.seeded[0] && state.posts===12,'pagination or new tasks');
      state.checks.push('empty, 12 tasks, filters, invalid dates, preview, retry page 2');
      sessionStorage.setItem(key,JSON.stringify(state));
      state.stage='reload';
      return;
    }
    sessionStorage.removeItem(key);
    Object.assign(state,saved,{stage:'running'});
    assert(ready(1) && list.firstChild.dataset.reportId===state.seeded[0] &&
      $('reports-q').value==='6000' && $('reports-page').textContent.includes('2'),'restored page after reload');
    $('reports-prev').click();
    await wait(()=>ready(10) && $('reports-prev').disabled,'first page restored');
    $('reports-clear').click();
    await wait(()=>ready(10) && list.firstChild.dataset.reportId===state.latest,'reset');
    get('继续分析').click();
    await wait(()=>document.body.dataset.view==='analysis' && $('conversation-id').value===state.cid &&
      Workbench.result()?.id===state.latest && document.activeElement===$('conversation-message'),'resume original conversation');
    assert(state.posts===12 && !$('task-notify').checked,'extra submission or mail');
    state.checks.push('reload retained filters and cursor, resumed latest without new task');
    document.querySelector('button[data-view="reports"]').click();
    await wait(()=>ready(10),'return via rail');
    scrollTo({top:240,behavior:'instant'});
    const offset=scrollY;
    assert(offset>0,'list must scroll');
    ConsoleNavigation.navigate('analysis',{analysisMode:'professional'});
    await wait(()=>AnalysisMode.active()==='professional' && !list.childElementCount,'leave for professional');
    document.querySelector('button[data-view="reports"]').click();
    await wait(()=>AnalysisMode.active()==='standard' && ready(10) && Math.abs(scrollY-offset)<2,'restore personal page');
    state.checks.push('from professional mode back to standard reports with scroll position');
    hold=true;
    $('reports-refresh').click();
    await wait(()=>release,'delayed request');
    const other=await request('memory/access','POST',{});
    await useMemoryKey(other.key,{owner:other.owner});
    release();
    await new Promise(resolve=>setTimeout(resolve,180));
    assert(ready(0) && !$('reports-q').value && $('reports-status').textContent.includes('暂无报告'),'other owner saw old data');
    state.checks.push('stale request ignored after identity change');
    state.stage='passed';
  })().catch(error=>{ state.stage='failed';state.error=String(error);state.stack=error.stack; });
})();
