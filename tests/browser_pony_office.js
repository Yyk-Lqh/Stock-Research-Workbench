/* gstack /browse on a disposable fixture. These injected events must never count as live work. */
(async () => {
  const office = window.PonyOffice;
  const assert = (ok, message) => { if (!ok) throw Error(message); };
  assert(['127.0.0.1','localhost'].includes(location.hostname), 'Use the disposable browser fixture');
  if (AnalysisMode.active() !== 'standard') DesktopWorkbench.setMode('hall');
  showView('analysis');
  await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
  assert(AnalysisMode.active() === 'standard', 'Use the ordinary analysis fixture');
  window.DesktopPoll.stop();
  const reduced = matchMedia('(prefers-reduced-motion: reduce)').matches;
  const people = Object.fromEntries(PonyFloor.roles.map(({id,name}) => [id,name]));
  const character = id => document.querySelector(`[data-pony="${id}"]`);
  const actor = id => office.snapshot().actors.find(a => a.id === id);
  const screen = id => document.querySelector(`.office-screen[data-office-role="${id}"]`);
  const checkScreens = () => {
    for (const a of office.snapshot().actors.filter(item => item.id !== 'assistant')) {
      const display = screen(a.id);
      assert(display.dataset.mode === a.screen, a.id + ' has stale monitor content');
      const active = !['sleep','off'].includes(a.screen);
      assert(display.getAttribute('visibility') === (active ? 'visible' : 'hidden'), a.id + ' has wrong monitor power');
    }
  };
  const nextFrame = () => new Promise(resolve => requestAnimationFrame(resolve));
  const noReceipt = async reason => {
    await nextFrame(); await nextFrame();
    assert(character('main').dataset.gesture !== 'confirm' && character('main').dataset.expression !== 'success', reason);
  };

  office.reset('visual-fixture', false);
  assert(document.querySelectorAll('.office-stage [data-pony]').length === 7, 'seven unique avatars');
  const reception = document.querySelector('.hall-reception');
  assert(reception.querySelector('.office-desk-name').textContent === '资料接待' &&
    reception.getAttribute('aria-label') === '资料接待，打开分析资料', 'Reception label');
  const legend = Array.from(document.querySelectorAll('.office-legend button'), button => button.textContent);
  for (const [id,name] of Object.entries(people)) {
    const node = character(id);
    const label = node.getAttribute('aria-label');
    assert(label.startsWith(name + '，') && node.querySelector('title').textContent === label, id + ' incorrect role label');
    assert(legend.includes(name) && document.querySelector(`.office-role-state[data-office-role="${id}"] strong`).textContent === name, id + ' incorrect role list');
    assert(node.getAttribute('tabindex') === (actor(id).present ? '0' : '-1'), id + ' has incorrect focus visibility');
  }
  assert(actor('main').screen !== 'off', 'resident main monitor must be on');
  if (!reduced) assert(actor('mail').screen === 'sleep', 'idle mail should be asleep with a dark screen');
  checkScreens();
  const task = {id:'visual-fixture', status:{state:'working'}};
  office.sync(task, [
    {seq:1,kind:'step',step:'main',status:'running',label:'模拟验收：主分析执行中'},
    {seq:2,kind:'step',step:'risk',status:'running',label:'模拟验收：风险角色进场'},
    {seq:3,kind:'step',step:'mail',status:'running',label:'模拟验收：唤醒邮件投递员'}
  ]);
  checkScreens();
  for (const id of ['main','mail','risk']) assert(actor(id).screen === 'task', id + ' must display its current task immediately');
  assert(character('mail').dataset.mood === '专注工作', 'a task immediately wakes the mail agent');
  const until = performance.now() + 14000;
  while (performance.now() < until && character('risk').dataset.portalState !== 'threshold') await nextFrame();
  const moving = actor('risk');
  assert(moving.present && moving.pose === 'walking', 'summoned role must walk to the desk');
  assert(character('risk').parentNode.getAttribute('clip-path') === 'url(#pony-portal-clip)', 'threshold must use the door mask');
  checkScreens();

  office.sync(task, [{seq:4,kind:'step',step:'risk',status:'completed',label:'模拟验收：子任务完成'}]);
  await noReceipt('a child completion must not confirm the parent');
  office.sync({id:'visual-fixture',status:{state:'completed'}}, []);
  await noReceipt('injected task must not confirm');
  assert(actor('main').screen === 'result' && actor('mail').screen === 'result', 'completion feedback keeps both resident monitors lit');
  checkScreens();
  office.reset('history-fixture', true);
  office.sync({id:'history-fixture',status:{state:'completed'}}, [
    {seq:1,kind:'step',step:'risk',status:'running',label:'历史运行'},
    {seq:2,kind:'step',step:'risk',status:'completed',label:'历史完成'}
  ]);
  await noReceipt('history must not confirm');
  assert(office.snapshot().actors.filter(a => a.present).length === 3, 'history must not replay entrance');
  checkScreens();
  // With gstack /browse, run __officeViewport() after each viewport change.
  // Exercise 760 → 761 → 760 and a desktop cold start followed by 390 px.
  const recipient = document.getElementById('task-recipient');
  const notify = document.getElementById('task-notify');
  const original = [recipient.value,notify.checked];
  let edits = 0;
  for (const node of [recipient,notify]) node.addEventListener('change', () => edits++);
  const framePair = async () => { await nextFrame(); await nextFrame(); };
  const hit = node => {
    const box = node.getBoundingClientRect();
    for (const y of [.5,.3,.65]) for (const x of [.5,.35,.65]) {
      const target = document.elementFromPoint(box.left+x*box.width,box.top+y*box.height);
      if (target && node.contains(target)) return target;
    }
    throw Error('Cannot hit ' + (node.id || node.dataset.pony) + ' at ' + innerWidth + 'px');
  };
  const press = node => hit(node).dispatchEvent(new MouseEvent('click',{bubbles:true,cancelable:true}));
  window.__officeViewport = async () => {
    const wide = matchMedia('(min-width:761px)').matches;
    const mail = character('mail'), assistant = character('assistant'), greet = document.getElementById('office-greet');
    assert(office.snapshot().taskId === 'history-fixture', 'Viewport changed the selected task');
    assert(document.documentElement.scrollWidth <= innerWidth+1, 'Page overflows horizontally');
    assert(!edits && recipient.value === original[0] && notify.checked === original[1], 'Resize edited delivery settings');
    assert(document.querySelectorAll('#mail-recipients-dialog').length <= 1, 'Duplicate recipient editor');
    if (!wide && !window.MailRecipients) assert(!recipient.multiple, 'Narrow boot changed email validation');
    const action = wide ? '管理收件人' : '查看工作进度';
    assert(mail.getAttribute('aria-label').includes(action) && mail.querySelector('title').textContent.includes(action), 'Stale mail action label');
    Workbench.inspector(false);
    await framePair();
    mail.scrollIntoView({behavior:'instant',block:'nearest',inline:'center'});
    await framePair();
    press(mail);
    await framePair();
    const dialog = document.getElementById('mail-recipients-dialog');
    if (wide) {
      assert(dialog?.open && recipient.multiple, 'Desktop mail click must open recipient management');
      document.getElementById('mail-recipients-cancel').click();
    } else {
      assert(!dialog?.open && !document.getElementById('analysis-pane-progress').hidden && !document.getElementById('report-inspector').hidden, 'Mobile mail click must show progress');
      Workbench.inspector(false);
    }
    await framePair();
    if (wide) assert(greet.parentNode.hidden, 'Desktop greeting button should be hidden');
    else {
      press(greet);
      await framePair();
      assert(greet.parentNode.querySelector('[role="status"]').textContent === people.assistant + '向你问好。', 'Mobile greeting is missing');
    }
    press(assistant);
    await framePair();
    assert(!document.getElementById('analysis-pane-input').hidden && !document.getElementById('report-inspector').hidden, 'Assistant must open analysis inputs');
    Workbench.inspector(false);
    assert(office.snapshot().taskId === 'history-fixture' && !edits, 'Click changed the active task or edited delivery');
    return JSON.stringify({width:innerWidth,mail:action,assistant:'分析资料',greeting:!wide,edits});
  };
  document.body.dataset.ponyCheck = 'seven roles, sleep, wake, screens, entry, child, completion, history passed';
})().catch(error=>{document.body.dataset.ponyCheck=error.message;});
