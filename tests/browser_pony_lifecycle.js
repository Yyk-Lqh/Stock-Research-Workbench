/* gstack /browse on the disposable browser_console_fixture.py with Mock only. */
(async () => {
  const office = window.PonyOffice, checks = [];
  const assert = (ok, message) => { if (!ok) throw Error(message); };
  const wait = async (fn, reason) => { for(let i=0;i<240;i++) { if(fn()) return; await new Promise(r=>setTimeout(r,100)); } throw Error('timeout: ' + reason); };
  const $ = id => document.getElementById(id);
  assert(['127.0.0.1','localhost'].includes(location.hostname), 'Use a disposable local ordinary workspace');
  if (AnalysisMode.active() !== 'standard') DesktopWorkbench.setMode('hall');
  showView('analysis');
  await wait(()=>AnalysisMode.active()==='standard' && consoleConfigState==='ready' && !$('try-sample').disabled, 'initial configuration');
  const previous = $('conversation-id').value;
  $('new-analysis').click();
  await wait(()=>$('conversation-id').value && $('conversation-id').value!==previous && !$('new-analysis').disabled, 'new conversation');
  $('try-sample').click();
  await wait(()=>!$('try-sample').disabled && $('task-data').value.includes('console-mock'), 'synthetic prediction');
  assert(profiles.some(p=>p.id===AnalysisMode.model() && p.provider==='mock' && p.enabled), 'Only an enabled Mock profile is allowed');
  $('task-notify').checked = false;
  $('conversation-message').value = '核对合成资料的风险和限制。';
  $('conversation-message').dispatchEvent(new Event('input',{bubbles:true}));
  const main = document.querySelector('[data-pony="main"]');
  const reduced = matchMedia('(prefers-reduced-motion: reduce)').matches;
  let confirmations = 0;
  const observer = new MutationObserver(() => { if (main.dataset.gesture === 'confirm') confirmations++; });
  observer.observe(main, {attributes:true, attributeFilter:['data-gesture']});
  const priorTaskId=office.snapshot().taskId;
  try {
    $('task-form').requestSubmit();
    await wait(()=>office.snapshot().taskId!==priorTaskId && /^[0-9a-f]{32}$/.test(office.snapshot().taskId||''), 'task id');
    await wait(()=>['completed','failed','canceled'].includes(office.snapshot().taskState), 'backend terminal state');
    assert(office.snapshot().taskState==='completed','real Mock backend task completed');
    if (!reduced) {
      await wait(()=>confirmations>0, 'new standard task confirmation');
      await wait(()=>main.dataset.gesture!=='confirm', 'end of confirmation');
    }
    const result = JSON.parse($('task-output').textContent);
    assert(result.id===office.snapshot().taskId, 'rendered report must be the submitted backend task');
    office.sync(result, null);
    await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
    assert(confirmations===(reduced ? 0 : 1), 'polling a terminal task cannot trigger another confirmation');
    checks.push({confirmations,reduced});
  } finally {
    observer.disconnect();
  }
  const actual = office.snapshot();
  assert(actual.actors.some(a=>a.taskId===actual.taskId),'real task identity bound to actor');
  checks.push({realBackend:actual.taskId,state:actual.taskState});
  const saved = JSON.parse($('task-output').textContent);
  for (const state of ['failed','canceled','completed']) {
    office.reset(actual.taskId, false, true);
    if (state==='completed') office.disconnected();
    office.sync({...saved,status:{state}}, []);
    await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
    assert(main.dataset.gesture!=='confirm', state + ' failure, cancel or reconnect must not trigger a receipt');
  }
  checks.push('failure, cancellation and reconnection suppress confirmation');
  office.reset('visual-fixture',false);
  assert([...document.querySelectorAll('.office-chart-screen')].every(node=>!node.hasAttribute('href')),'new task clears the previous task chart');
  office.sync({id:'visual-fixture',status:{state:'working'}},[
    {seq:1,kind:'plan',finalized:false,steps:[{id:'validate',label:'校验数据'}]},
    {seq:2,kind:'step',step:'validate',status:'completed',label:'数据校验完成'},
    {seq:3,kind:'step',step:'main',status:'running',label:'主分析执行中'},
    {seq:4,kind:'step',step:'risk',status:'running',child_id:'fixture-child',label:'风险分析'}
  ]);
  let snap=office.snapshot();
  assert(snap.actors.find(a=>a.id==='risk').childId==='fixture-child','child identity');
  assert(snap.actors.find(a=>a.id==='main').screen==='task','immediate task display');
  const progressText=role=>document.querySelector(`.office-screen[data-office-role="${role}"]`).textContent;
  assert(!progressText('main').includes('%'),'no percentage before the backend finalizes its plan');
  office.sync({id:'visual-fixture',status:{state:'working'}},[
    {seq:5,kind:'plan',finalized:true,steps:[
      {id:'validate',label:'校验数据'},{id:'main',label:'主分析'},{id:'charts',label:'生成图表'},
      {id:'report',label:'保存报告'},{id:'prediction',label:'预测分析'},{id:'risk',label:'风险分析'},
      {id:'advice',label:'建议生成'},{id:'merge',label:'汇总子 Agent'}
    ]}
  ]);
  assert(progressText('main').includes('1/8')&&progressText('main').includes('13%'),'global progress uses the finalized backend plan');
  assert(progressText('risk').includes('0/1')&&progressText('risk').includes('0%'),'child monitor shows its own planned step');
  const mainNote=()=>document.querySelector('.office-role-state[data-office-role="main"] small').textContent;
  assert(mainNote()==='等待 风险分析 返回','the lead reflects an active child');
  office.sync({id:'visual-fixture',status:{state:'working'}},[
    {seq:6,kind:'step',step:'prediction',status:'running',child_id:'fixture-prediction'},
    {seq:7,kind:'step',step:'risk',status:'completed',label:'风险分析已完成'}
  ]);
  assert(mainNote()==='等待 预测分析 返回','one child returning preserves the other wait');
  office.sync({id:'visual-fixture',status:{state:'working'}},[
    {seq:8,kind:'step',step:'prediction',status:'completed',label:'预测分析已完成'}
  ]);
  assert(mainNote()==='子 Agent 已返回 · 汇总结果','all returned children switch the lead to summary');
  office.sync({id:'visual-fixture',status:{state:'working'}},[
    {seq:9,kind:'step',step:'risk',status:'running',child_id:'fixture-risk-retry'},
    {seq:10,kind:'step',step:'advice',status:'running',child_id:'fixture-advice'}
  ]);
  office.sync({id:'visual-fixture',status:{state:'working'}},[
    {seq:11,kind:'step',step:'risk',status:'failed',label:'风险分析失败'}
  ]);
  assert(mainNote()==='等待 建议生成 返回 · 风险分析失败','child failure remains visible while another child runs');
  office.sync({id:'visual-fixture',status:{state:'working'}},[
    {seq:12,kind:'step',step:'advice',status:'completed',label:'建议已完成'}
  ]);
  assert(mainNote()==='风险分析失败 · 主 Agent 继续','child failure survives the remaining child completion');
  office.disconnected();
  assert(office.snapshot().actors.find(a=>a.id==='main').screen==='disconnected','connection feedback');
  assert(document.querySelectorAll('.office-screen[data-mode="disconnected"]').length>=1,'actual disconnected screen updates immediately');
  office.sync({id:'visual-fixture',status:{state:'failed'}},[]);
  assert(office.snapshot().actors.find(a=>a.id==='main').screen==='result','failure feedback');
  checks.push('injected slow-task, child identity, connection loss, failure');
  office.reset();
  snap=office.snapshot();
  assert(snap.actors.filter(a=>a.present).every(a=>a.screen!=='off'),'resident displays stay assigned');
  const mail = document.querySelector('.office-screen[data-office-role="mail"]');
  assert(mail.getAttribute('visibility')===(reduced ? 'visible' : 'hidden'), 'mail sleep and reduced motion control monitor power');
  checks.push('idle residency and mail sleep');
  document.body.dataset.ponyCheck=JSON.stringify(checks);
  return JSON.stringify(checks);
})().catch(error => { document.body.dataset.ponyCheck = JSON.stringify({error:error.stack}); throw error; });
