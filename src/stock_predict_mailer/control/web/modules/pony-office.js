/* Articulated SVG office; backend state is never inferred from animation. */
window.PonyOffice = (() => {
  const {Floor, roles} = PonyFloor, floor = new Floor(), childProgress = new PonyChildren.Tracker(), taskProgress = new PonyTaskProgress.Tracker();
  const NS = 'http://www.w3.org/2000/svg';
  let taskId = null, replay = true, seen = new Set(), active = false, connected = true, taskState = 'idle', selected = 'main';
  let awaitingCompletion = false;
  let greetingStart = null, greetAfter = 0;
  let lastFrame = 0, raf = 0, lastUI = 0, terminalFeedback = '';
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  const desktop = matchMedia('(min-width: 761px)');
  let rendering = false, suspended = false;
  const sceneVisible = () => active && !suspended && !document.hidden && AnalysisMode.active() === 'standard' &&
    !document.body.classList.contains('desktop-focus-view') && !document.body.classList.contains('desktop-report-reading');
  const greetingAvailable = () => connected && sceneVisible() && !['submitted', 'working'].includes(taskState);
  const identity = role => `${role.name} · ${WhaleArt.profiles[role.id].name}`;
  const descriptionFor = role => {
    const action = role.id === 'assistant' ? '打开分析资料' :
      role.id === 'mail' && desktop.matches ? '管理收件人' : '查看工作进度';
    return `${identity(role)}，${action}`;
  };
  function attr(node, name, value) {
    if (node.getAttribute(name) === value) return;
    if (value == null) node.removeAttribute(name);
    else node.setAttribute(name, value);
  }
  function label(node, value) {
    if (node.textContent !== value) node.textContent = value;
  }
  const el = (name, attrs = {}, markup = '') => {
    const node = document.createElementNS(NS, name);
    for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
    if (markup) node.innerHTML = markup;
    return node;
  };
  const office = document.createElement('section'); office.className = 'pony-office'; office.setAttribute('aria-label', '鲸鱼娘证券分析大厅');
  const hallMode=PonyFloor.hall;let hall=null;
  if(hallMode){office.classList.add('securities-hall');document.body.classList.add('securities-hall-view');}
  office.innerHTML = `<div class="office-heading"><div><span class="eyebrow">AGENT OFFICE</span><h2>鲸鱼娘证券分析大厅</h2></div><span id="office-live" class="hint">等待分析任务</span></div><div class="office-mobile-tabs"><button type="button" id="office-show-room" aria-pressed="true">分析大厅</button><button type="button" id="office-show-output" aria-pressed="false">进度与报告</button></div><div class="office-stage"></div><div class="office-legend" aria-label="角色选择"></div><p class="office-footnote">发饰和领结区分职责 · 游戏为空闲活动 · 点击工位查看真实进度</p>`;
  const greetingPanel = document.createElement('div');
  greetingPanel.className = 'office-greeting';
  greetingPanel.hidden = true;
  greetingPanel.innerHTML = '<button id="office-greet" type="button" class="btn" aria-label="向分析助理打招呼">打招呼</button><p class="hint" role="status"></p>';
  const stage = office.querySelector('.office-stage');
  stage.before(greetingPanel);
  const greetingStatus = greetingPanel.querySelector('[role="status"]');
  greetingPanel.querySelector('button').onclick = () => greetAssistant({reveal: true});
  $('analysis-title').textContent = '分析工作台';
  $('analysis-title').closest('.page-head').after(office);
  $('workbench-intro').classList.add('office-welcome');
  const svg = el('svg', {viewBox: '-65 0 1025 700', role: 'group', 'aria-label': '六个分析工位，七位鲸鱼娘。选择角色可查看工作进度、分析资料或邮件设置。'});
  if(hallMode)svg.setAttribute('viewBox','-125 0 1180 700');
  svg.innerHTML = `<defs>
    <filter id="pony-shadow" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="5"/></filter>
    <linearGradient id="pony-desk" x2="0" y2="1"><stop stop-color="#fff"/><stop offset="1" stop-color="#eceeed"/></linearGradient>
    <linearGradient id="pony-chair" x2="1" y2="1"><stop stop-color="#fdfdfb"/><stop offset="1" stop-color="#d8ddde"/></linearGradient>
    <radialGradient id="pony-daylight" cx=".2" cy=".12" r="1"><stop stop-color="#fff"/><stop offset="1" stop-color="#e9eceb"/></radialGradient>
    <clipPath id="pony-screen-clip"><rect x="-48" y="-116" width="96" height="58" rx="2"/></clipPath>
    <clipPath id="pony-portal-clip" clipPathUnits="userSpaceOnUse"><path d="M8 436H74V552H8ZM80 0H960V620H80Z"/></clipPath>
    </defs><rect x="-65" width="1025" height="700" rx="12" class="office-floor"/>
    <path d="M64 580H910" class="office-floor-line"/><text x="76" y="603" class="office-floor-caption">预测 · 证据 · 分析 · 交付</text>`;
  const door = el('g', {transform: `translate(0 ${PonyDoor.frame.y})`}, '<ellipse cx="40" cy="128" rx="46" ry="7" fill="#58636b" opacity=".12"/><rect x="1" y="0" width="79" height="128" rx="4" class="office-door-frame"/><rect x="8" y="6" width="66" height="116" rx="1" fill="#6e7d84"/><g id="office-door-leaf" class="office-door-leaf"><path class="office-door-panel" fill="#e4e8e6"/><path class="office-door-inset" fill="#f5f6f2" stroke="#cbd2d0"/><g class="office-door-handle" data-door-side="outside"><circle r="2.5" fill="#b1996a"/><path d="M0 0H7" stroke="#9b8256" stroke-width="2.3" stroke-linecap="round"/></g><g class="office-door-handle" data-door-side="inside"><circle r="2.5" fill="#b1996a"/><path d="M0 0H-7" stroke="#9b8256" stroke-width="2.3" stroke-linecap="round"/></g></g><text x="40" y="147" text-anchor="middle" class="office-floor-caption">出入口</text>');
  svg.append(door);
  const world = el('g'); svg.append(world); stage.append(svg);
  const frontDoor=el('g',{transform:`translate(0 ${PonyDoor.frame.y})`,'pointer-events':'none',display:'none'},'<use class="office-door-front-leaf" href="#office-door-leaf"/><path d="M1 0H80V128H1ZM8 6V122H74V6Z" fill="#aeb9c3" fill-rule="evenodd"/>');
  svg.append(frontDoor);
  const doorPanel = door.querySelector('.office-door-panel'), doorInset = door.querySelector('.office-door-inset');
  const handles = door.querySelectorAll('.office-door-handle'), aperture = svg.querySelector('#pony-portal-clip path');
  const seats = new Map(), layers = [];
  let lastScreen = -1;
  function greetAssistant({reveal = false} = {}) {
    const now = performance.now() / 1000;
    const assistant = floor.actors.find(actor => actor.id === 'assistant');
    if (!greetingAvailable() || !WhaleRig.greetingGesture(assistant, 0)) {
      if (reveal) greetingStatus.textContent = '助理暂时忙，请稍后再试。';
      return;
    }
    if (reveal) {
      seats.get(assistant.id).character.scrollIntoView({block:'nearest', inline:'center', behavior:'instant'});
      label(greetingStatus, `${WhaleArt.profiles.assistant.name}向你问好。`);
    }
    if (reduced.matches || now < greetAfter) return;
    greetingStart = now;
    greetAfter = now + 3;
  }
  function assistantGreeting(actor, now) {
    if (actor.id !== 'assistant' || greetingStart === null) return null;
    const gesture = greetingAvailable() ? WhaleRig.greetingGesture(actor, now - greetingStart, reduced.matches) : null;
    if (!gesture) greetingStart = null;
    return gesture;
  }
  function choose(id) {
    selected = id;
    if(id==='mail'&&desktop.matches&&window.MailRecipients){window.MailRecipients.open();return;}
    if (id === 'assistant') { window.AnalysisInput?.open('input'); return; }
    for (const [key, seat] of seats) attr(seat.button, 'aria-pressed', String(key === id));
    if (window.AnalysisInput) window.AnalysisInput.open('progress');
    else window.Workbench.inspector(true);
    $('office-roles').querySelector(`[data-office-role="${id}"]`)?.scrollIntoView({block: 'nearest'});
    renderUI();
  }
  for (const role of roles) {
    const description = descriptionFor(role);
    const desk = el('g', {transform: `translate(${role.x} ${role.y})`, 'data-office-desk':role.id}, `
      <g class="office-table" transform="scale(${PonyFloor.furniture.scaleX} ${PonyFloor.furniture.scaleY})">
      <ellipse cx="3" cy="68" rx="112" ry="18" fill="#58616a" opacity=".12" filter="url(#pony-shadow)"/>
      <path d="M-99-25L-95 64H-88L-85-25M85-25L89 64H96L101-25" fill="#c9d0d1"/>
      <path d="M-96 60H-88V65H-96M89 60H97V65H89" fill="#9da9ac"/>
      <path d="M57-13H98V55H57Z" fill="#e2e6e5"/><path d="M57-13L64-18H101L98 55H94V-9Z" fill="#f4f5f2"/>
      <path d="M60 11H94M60 33H94" stroke="#c8d0ce"/><path d="M73 0H82M73 22H82" stroke="#acb7b6" stroke-width="2" stroke-linecap="round"/>
      <path d="M-110 1H110V10H-110Z" fill="#d6dddb"/><path d="M-98-53H98L110 1H-110Z" fill="url(#pony-desk)" stroke="#e3e7e5"/>
      <path d="M-108 2H108" stroke="#fff" stroke-width="1.5"/>
      </g><ellipse cx="0" cy="-25" rx="28" ry="5" fill="#a9b5b8" opacity=".15"/>
      <path d="M-6-55H6L9-27H-9Z" fill="#c2cbcd"/><path d="M-21-28H21L27-23H-27Z" fill="#d4dbdc" stroke="#bbc6c9" stroke-width=".6"/>
      <rect x="35" y="-13" width="28" height="20" rx="4" fill="#dce3e3" stroke="#cdd5d5" stroke-width=".6"/>
      <g class="office-keyboard"><path d="M-22-10H19L23 4H-26Z" fill="#c6d1d5" stroke="#a6b5bc" stroke-width=".7"/>
      <path d="M-19-7H17M-20.5-3.5H18.5M-22 0H20.5M-19-8.4-20.6 1.2M-12-8.4-13 1.2M-5-8.4V1.2M2-8.4V1.2M8.6-8.4 9.6 1.2M14.6-8.4 15.6 1.2" stroke="#f8faf8" stroke-width="1.3"/><path d="M-11 2.2H5" stroke="#fdfefb" stroke-width="2"/></g>
      <g class="office-mouse"><ellipse cx="23.5" cy="2" rx="6.2" ry="4.5" fill="#abb9bf"/><ellipse cx="23.5" cy="1" rx="5.6" ry="3.9" fill="#f6f7f3"/><path d="M23.5-2.9V1M19 1H28" stroke="#b8c4c8" stroke-width=".7"/><path d="M23.5-2.9V-1" stroke="#73868e" stroke-width="1.4"/></g>
      <rect x="-54" y="-122" width="108" height="71" rx="5" fill="#c3ced0"/>
      <rect x="-52" y="-121" width="104" height="68" rx="4" fill="#f7f8f5"/>
      <rect x="-48" y="-116" width="96" height="58" rx="2" fill="#283339" class="office-monitor"/>
      <g class="office-screen" clip-path="url(#pony-screen-clip)" visibility="hidden"></g>
      <image class="office-chart-screen" x="18" y="-103" width="28" height="17" clip-path="url(#pony-screen-clip)" visibility="hidden"/>
      <circle class="office-monitor-light" cx="0" cy="-54.5" r="1" fill="#93b8a0"/>
      <ellipse cx="0" cy="87" rx="29" ry="7" fill="#74828a" opacity=".13"/>
      <path d="M0 63V92M0 91L-23 103M0 91L23 103M0 91V105" stroke="#aebbbf" stroke-width="4" stroke-linecap="round"/>
      <circle cx="-23" cy="104" r="3" fill="#76898e"/><circle cx="23" cy="104" r="3" fill="#76898e"/><circle cx="0" cy="106" r="3" fill="#76898e"/>
      <path d="M-27 37Q0 28 27 37L29 54Q0 65-29 54Z" fill="url(#pony-chair)" stroke="#c5cfcf" stroke-width=".7"/>
      <text x="0" y="-141" text-anchor="middle" class="office-desk-name"><tspan font-weight="600">${WhaleArt.profiles[role.id].name}</tspan> · ${role.name}</text><circle cx="-69" cy="-146" r="4.5" fill="${role.color}"/>`);
    world.append(desk);
    if(hallMode&&role.station){
      const aux=el('g',{'class':'hall-aux-screen',transform:'translate(-82 -47)'},'<path d="M10 20V28H2H22" stroke="#9daeb2" fill="none"/><rect width="24" height="24" rx="2" fill="#9cabb0"/><rect class="office-monitor" x="1" y="1" width="22" height="21" rx="1" fill="#10232f"/><text x="3" y="9" fill="#9adbe8" font-size="4.5">状态</text><text class="hall-aux-value" x="3" y="17" fill="#d5e5ea" font-size="4.5">待命</text>');desk.append(aux);
      desk.setAttribute('role','button');desk.setAttribute('tabindex','0');desk.setAttribute('aria-label',description);
      desk.addEventListener('click',()=>choose(role.id));desk.addEventListener('keydown',event=>{if(['Enter',' '].includes(event.key)){event.preventDefault();choose(role.id);}});
      const plate=el('g',{'class':'hall-seat-plate',transform:'translate(-54 18)'},`<rect width="108" height="15" rx="2" fill="#f1f5f5"/><circle cx="7" cy="7.5" r="2" fill="${role.color}"/><text x="15" y="10" font-size="6.5" fill="#51636b">${role.name}</text><text class="hall-seat-state" x="101" y="10" text-anchor="end" font-size="5.5" fill="#667b85">待命</text>`);desk.append(plate);
    }
    // A low, curved back leaves the waist ribbon and the folded tail at the chair side in view.
    const chair=el('g',{transform:`translate(${role.x} ${role.y})`,'data-office-chair':role.id},'<path d="M-26 53Q0 49 26 53L29 74Q30 79 24 80Q0 85-24 80Q-30 79-29 74Z" fill="url(#pony-chair)" stroke="#cbd4d3" stroke-width=".8"/><path d="M-24 56Q0 52 24 56" stroke="#fff" stroke-width="1.5" fill="none"/><path d="M-27 78Q0 86 27 78" stroke="#b9c5c5" stroke-width="1.2" fill="none"/>');
    world.append(chair);
    if (!role.station) desk.setAttribute('display', 'none');
    if (!role.station) chair.setAttribute('display','none');
    const character = el('g', {role: 'button', tabindex: '0', 'aria-label': description, 'data-pony': role.id},
      WhaleRig.markup(role, roles.indexOf(role)));
    character.querySelector('title').textContent = description;
    character.addEventListener('click', () => choose(role.id));
    character.addEventListener('keydown', event => { if (['Enter', ' '].includes(event.key)) { event.preventDefault(); choose(role.id); } });
    if (role.id === 'assistant') {
      character.addEventListener('pointerenter', event => { if (event.pointerType === 'mouse') greetAssistant(); });
      character.addEventListener('focus', () => { if (character.matches(':focus-visible')) greetAssistant(); });
    }
    const avatar=el('g',{'data-pony-portal':role.id});avatar.append(character);world.append(avatar);
    const layer = {node:avatar, depth:role.y + PonyFloor.furniture.seat};
    layers.push({node:desk, depth:role.y + 25}, {node:chair, depth:role.y + 79}, layer);
    const screen = desk.querySelector('.office-screen');
    screen.dataset.officeRole=role.id;
    const screenTitle = el('title'); desk.prepend(screenTitle);
    const chart=desk.querySelector('.office-chart-screen');
    if(hallMode&&role.id==='charts'){for(const [key,value]of Object.entries({x:-44,y:-104,width:88,height:36}))chart.setAttribute(key,value);}
    const button = document.createElement('button'); button.type = 'button'; button.className = 'office-role-button';
    button.textContent = identity(role); button.style.setProperty('--role-color', role.color); button.setAttribute('aria-pressed', 'false'); button.onclick = () => choose(role.id);
    office.querySelector('.office-legend').append(button);
    seats.set(role.id, {
      layer, character, button, desk, rig:WhaleRig.bind(character), screen, screenTitle, chart,
      monitor:desk.querySelector('.office-monitor'), mouse:desk.querySelector('.office-mouse'),
      status:desk.querySelectorAll('.hall-aux-value, .hall-seat-state')
    });
  }
  {
    const assistant=roles.find(r=>r.id==='assistant');
    const stand=hallMode?'<ellipse cx="0" cy="12" rx="34" ry="7" fill="#708286" opacity=".1"/><path d="M-28-22H28V10H-28Z" fill="#e1e9e9"/><path d="M-32-24H32V-19H-32Z" fill="#fdfefd"/>':'';
    const reception=el('g',{transform:`translate(${assistant.x} ${assistant.y+PonyFloor.furniture.seat})`,class:'hall-reception',role:'button',tabindex:'0','aria-label':`${WhaleArt.profiles.assistant.name} · 资料接待，打开分析资料`},
      stand+`<text x="0" y="${hallMode?34:26}" text-anchor="middle" class="office-desk-name"><tspan font-weight="600">${WhaleArt.profiles.assistant.name}</tspan> · 资料接待</text><circle cx="-69" cy="${hallMode?29:20}" r="4.5" fill="${assistant.color}"/>`);
    reception.addEventListener('click',()=>choose('assistant'));reception.addEventListener('keydown',event=>{if(['Enter',' '].includes(event.key))choose('assistant');});svg.insertBefore(reception,world);
    if(hallMode)hall=PonyHall.mount(office,choose);
  }
  const screenFeed = hall?.data || new PonyHallData.Feed();
  if (!hall) PonyMarketFeed.attach({
    snapshot: snapshot => { try { screenFeed.receive(snapshot); } catch { screenFeed.disconnect(); } },
    stale: snapshot => { try { if (snapshot) screenFeed.receive(snapshot); screenFeed.stale(); } catch { screenFeed.disconnect(); } },
    down: () => screenFeed.disconnect(),
  });
  const portal = document.createElement('div'); portal.className = 'sidebar-office-door';
  portal.innerHTML = '<span class="sidebar-door-art" aria-hidden="true"><i></i></span><span>协作通道<small>子 Agent 由此进出</small></span>';
  office.querySelector('.office-heading').append(portal);
  const progress = document.createElement('section'); progress.id = 'office-progress'; progress.className = 'office-progress';
  progress.innerHTML = '<h3>工作进度</h3><p id="office-task-state" role="status">等待分析任务</p><p id="office-connection" class="error-text" hidden>连接中断，正在恢复；暂不显示新的工作进展。</p><div id="office-roles"></div>';
  $('inspector-content').prepend(progress);
  for (const id of ['runviz', 'effective-effort']) progress.append($(id));
  progress.append(document.querySelector('.execution-details'), $('analysis-preview'), $('chart-preview'));
  $('report-inspector').querySelector('h2').textContent = '工作进度与产出';
  const captions = {idle: '待命', pending: '等待执行', running: '执行中', completed: '已完成', failed: '失败', canceled: '已取消', uncertain: '结果未知', simulated: '模拟投递', submitted: '已提交服务器', retry: '等待重试', not_requested: '未请求通知'};
  const actions = {walking:'前往工位 / 返回', waiting:'等待通行', turning:'调整朝向', sitting:'正在落座', rising:'正在离座', opening:'正在开门', 'door-handle':'正在开门', 'door-close':'正在关门', idle:'观察环境'};
  // Keep the same buttons (and keyboard focus) through motion and task updates.
  for (const role of roles) {
    const row = document.createElement('button');
    row.type = 'button'; row.className = 'office-role-state'; row.dataset.officeRole = role.id;
    row.style.setProperty('--role-color', role.color);
    const name = document.createElement('strong'), state = document.createElement('span'), note = document.createElement('small');
    name.textContent = identity(role);
    row.append(name, state, note);
    row.onclick = () => {
      if (role.id === 'assistant') window.AnalysisInput?.open('input');
      selected = role.id;
      renderUI();
    };
    $('office-roles').append(row);
    seats.get(role.id).progress = {row, state, note};
  }
  function renderUI() {
    label($('office-live'), taskId ? `${TASK_STATE[taskState] || taskState} · ${taskId.slice(0, 8)}` : '等待分析任务');
    label($('office-task-state'), taskId ? `${TASK_STATE[taskState] || taskState} · 已运行 ${$('runviz-elapsed').textContent}` : '尚无运行任务，分析团队正在待命。');
    if ($('office-connection').hidden !== connected) $('office-connection').hidden = connected;
    for (const actor of floor.actors) {
      const {row, state, note} = seats.get(actor.id).progress;
      row.classList.toggle('selected', selected === actor.id);
      const motion = actor.present && actions[actor.pose];
      label(state, (captions[actor.state] || actor.state) + (motion ? ' · ' + motion : ''));
      label(note, actor.state === 'running' || floor.time < actor.feedbackUntil ? actor.last || '' :
        !actor.present ? '离室 · 场景来访不会启动模型' : actor.pose !== 'seated' ? '大厅活动 · 未启动模型' :
        actor.sleeping ? '打瞌睡 · 显示器休眠' : '空闲 · ' + PonyScreen.activities[actor.activity]);
    }
  }
  function reset(id = null, restoring = true, animateCompletion = false) {
    taskId = id; seen = new Set(); taskState = id ? 'submitted' : 'idle'; connected = true; floor.reset();
    // A selected history item also starts polling, but its past steps should
    // restore seated staff without staging another journey through the door.
    replay = restoring || (!!id && id === currentTask && !animateCompletion);
    // Only the ordinary form's newly accepted backend task opts into a receipt.
    awaitingCompletion = animateCompletion && !restoring && !!id && id === currentTask && AnalysisMode.active() === 'standard';
    greetingStart = null;
    greetingStatus.textContent = '';
    for (const actor of floor.actors) actor.activity = PonyScreen.activityFor(actor);
    childProgress.reset(); taskProgress.reset();
    terminalFeedback='';hall?.reset();
    seats.get('charts').output = null;
    visibility(true);
    renderUI();
  }
  function sync(task, events = []) {
    if (task.id !== taskId) reset(task.id, true);
    taskState = task.status.state; connected = true;
    let newEvents = false;
    for (const event of events || []) {
      if (seen.has(event.seq)) continue; seen.add(event.seq);
      newEvents = true;
      const progress=taskProgress.update(event), mainActor=floor.actors.find(a=>a.id==='main');
      mainActor.completedSteps=progress.completed; mainActor.totalSteps=progress.total; mainActor.progressPercent=progress.percent;
      for(const actor of floor.actors)if(actor.id!=='main'){
        const roleProgress=progress.byRole[actor.id];
        actor.completedSteps=roleProgress?.completed||0; actor.totalSteps=roleProgress?.total??null; actor.progressPercent=roleProgress?.percent??null;
      }
      const id = ['prediction', 'risk', 'advice', 'charts', 'mail'].includes(event.step) ? event.step : 'main';
      if (event.kind === 'step') {
        const actor = floor.actors.find(a => a.id === id);
        const state = event.status === 'running' ? 'running' : event.status;
        actor.taskId = task.id; actor.taskLabel = task.metadata?.request?.subject || task.input?.subject || 'Agent 任务';
        if (event.child_id) actor.childId = event.child_id;
        if (state === 'running' && !actor.startedAt) actor.startedAt = event.timestamp;
        if (replay) { actor.state = state; actor.last = event.label; if (state === 'running') { actor.present = true; actor.pose = 'seated'; } }
        else floor.set(id, state, event.label);
      }
      if (event.kind === 'tool' || event.kind === 'adjustment') {
        const actor = floor.actors.find(a => a.id === id);
        actor.last = event.label || actor.last;
        if (event.kind === 'tool' && event.status === 'running') floor.set(id, 'running', '调用工具 · ' + event.label);
      }
      if (event.kind === 'step' && ['prediction','risk','advice'].includes(id)) {
        const main = floor.actors.find(a => a.id === 'main');
        main.taskId = task.id;
        const progress=childProgress.update(id,event.child_id,event.status);
        if (progress && (event.status==='running' || main.state==='running')) floor.set('main','running',progress.message);
      }
      if (event.kind === 'mail') floor.set('mail', event.status, event.label);
      if (event.kind === 'chart' && event.svg) {
        seats.get('charts').output = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(event.svg);
      }
    }
    // A terminal snapshot can arrive before the last page of step events.
    // Reconcile the final state after each new page, but confirm only once.
    if (['completed', 'failed', 'canceled'].includes(taskState) && (newEvents || terminalFeedback!==task.id+taskState)) {
      floor.finish(taskState);
      floor.set('main',taskState,taskState==='completed'?'分析任务已完成':taskState==='failed'?'分析任务失败':'分析任务已取消');
      if (awaitingCompletion && taskState === 'completed' && task.id === currentTask && topLevel(task) &&
          taskMode(task) === 'standard' && !reduced.matches && sceneVisible()) {
        const main = floor.actors.find(actor => actor.id === 'main');
        if (main.present && main.pose === 'seated') main.completionAt = floor.time;
      }
      awaitingCompletion = false;
      terminalFeedback=task.id+taskState;
    }
    if (replay) for (const actor of floor.actors) if (!actor.resident && actor.state !== 'running') { actor.present = false; actor.pose = 'absent'; }
    if (events && events.length < 100) replay = false;
    hall?.sync(task,events||[],floor.actors);
    draw(true); renderUI();
  }
  function paintMonitor(seat, actor, clock, market) {
    const {screen, chart, monitor, screenTitle} = seat;
    const display = PonyScreen.render(actor, floor.time, connected, clock, market);
    if (actor.id === 'charts' && seat.renderedOutput !== seat.output) {
      attr(chart, 'href', seat.output);
      seat.renderedOutput = seat.output;
    }
    const chartActive = actor.id === 'charts' && seat.output &&
      (hall ? ['task','result'].includes(display.mode) : display.mode === 'task' && actor.pose === 'seated');
    if (hall && hall.data.task && ['task','disconnected','result'].includes(display.mode)) {
      let lines = hall.screen(actor, display.mode);
      if (display.mode === 'task' && actor.id !== 'main' && actor.id !== 'charts' &&
          actor.totalSteps > 0 && Number.isFinite(actor.progressPercent)) {
        lines += `<text x="5" y="55" fill="#9ee7cc" font-size="5">进度 ${actor.completedSteps}/${actor.totalSteps} · ${actor.progressPercent}%</text>`;
      }
      if (chartActive) lines = '<text x="5" y="9" fill="#9adbe8" font-size="7">图表生成 · 任务产出</text><text x="5" y="55" fill="#cbdce5" font-size="5">完整图表与数据来源见报告</text>';
      display.markup = `<g transform="translate(-48 -116)"><rect width="96" height="58" rx="2" fill="#10232f"/>${lines}</g>`;
    }
    attr(screen, 'visibility', ['off','sleep'].includes(display.mode) ? 'hidden' : 'visible');
    attr(chart, 'visibility', chartActive ? 'visible' : 'hidden');
    attr(screen, 'data-mode', display.mode);
    if (seat.sleeping !== actor.sleeping) {
      seat.sleeping = actor.sleeping;
      monitor.style.fill = actor.sleeping ? '#080808' : '';
    }
    label(screenTitle, identity(actor) + ' · ' + display.title);
    if (seat.markup !== display.markup) {
      screen.innerHTML = display.markup;
      seat.markup = display.markup;
    }
    for (const node of seat.status) label(node, captions[actor.state] || actor.state);
  }

  function paintCharacter(seat, actor, motion, now) {
    const {character, rig, mouse} = seat;
    const mode = PonyScreen.state(actor, floor.time, connected);
    // A stationary reduced-motion pose has no clock-based channels. Still
    // update on a task, disconnect, move, restored actor or screen change.
    const still = reduced.matches && !actor.doorAction && (actor.pose === 'idle' || actor.pose === 'seated');
    const key = still ? [actor.pose, actor.state, mode, actor.x, actor.y, actor.deskX, actor.deskY].join('|') : null;
    if (still && rig.actor === actor && seat.still === key) return;
    seat.still = key;
    const transition = Math.min(1, (motion?.elapsed || 0) / (actor.pose === 'rising' ? .55 : .7));
    const sit = WhaleRig.smooth(actor.pose === 'seated' ? 1 : actor.pose === 'sitting' ? transition : actor.pose === 'rising' ? 1-transition : 0);
    const origin = WhaleRig.origin(actor);
    attr(character, 'transform', `translate(${origin.x.toFixed(3)} ${origin.y.toFixed(3)}) scale(${WhaleRig.scale})`);
    const pose = WhaleRig.render(rig, actor, floor.time, sit, origin, mode, reduced.matches, assistantGreeting(actor, now));
    const {left, right, operation} = pose.joints;
    actor.sleeping = actor.pose === 'seated' && actor.state === 'idle' && pose.face.sleep > .5;
    if (sit === 1 && !operation.rightBusy && operation.input && operation.mouse === 1) {
      // Keep the mouse where the hand left it during typing or a gesture.
      const dx = operation.mouseX, dy = operation.mouseY + (operation.click ? .35 : 0);
      attr(mouse, 'transform', dx || dy ? `translate(${dx.toFixed(3)} ${dy.toFixed(3)})` : null);
    }
    attr(mouse, 'data-click', operation.click ? 'true' : null);
    const working = mode === 'task' && actor.pose === 'seated';
    attr(character, 'data-operation', actor.pose === 'seated' ? operation.label : actor.pose);
    attr(character, 'data-left-busy', String(!!operation.leftBusy));
    attr(character, 'data-right-busy', String(!!operation.rightBusy));
    attr(character, 'data-gesture', pose.gesture || '');
    attr(character, 'data-expression', pose.face.name);
    attr(character, 'data-mood', actor.sleeping ? '打瞌睡' : working ? '专注工作' : actor.pose === 'seated' ? '放松' : '观察环境');
    attr(character, 'data-contacts', JSON.stringify({left:left.hand, right:right.hand, origin, sit}));
  }

  let lastDoor = null;
  function paintDoor(passing) {
    attr(frontDoor, 'display', passing ? 'inline' : 'none');
    const action = floor.actors.find(actor => actor.doorAction)?.doorAction;
    const side = action?.side || (floor.doorDirection === 'enter' ? 'outside' : 'inside');
    const pressed = !!action?.pressed;
    if (lastDoor && lastDoor.open === floor.door && lastDoor.side === side && lastDoor.pressed === pressed) return;
    lastDoor = {open:floor.door, side, pressed};
    const geometry = PonyDoor.geometry(floor.door);
    const polygon = points => points.map(([x,y], i) => {
      const p = geometry.project(x,y);
      return `${i ? 'L' : 'M'}${p.x} ${p.y}`;
    }).join('') + 'Z';
    attr(doorPanel, 'd', polygon([[8,6],[74,6],[74,122],[8,122]]));
    attr(doorInset, 'd', polygon([[14,14],[68,14],[68,60],[14,60]]));
    for (const handle of handles) {
      const p = geometry.handle(handle.dataset.doorSide);
      attr(handle, 'transform', `translate(${p.x-PonyDoor.frame.x} ${p.y-PonyDoor.frame.y}) rotate(${pressed ? -12 : 0})`);
      attr(handle, 'opacity', handle.dataset.doorSide === side ? '1' : '0');
    }
    attr(portal, 'data-open', String(floor.door > .2));
  }

  function draw(force = false) {
    if (!sceneVisible()) return;
    const refresh = force || floor.time - lastScreen > .16 || lastScreen > floor.time;
    if (refresh) lastScreen = floor.time;
    const now = performance.now() / 1000;
    let clock, market, passing = false, reorder = force;
    for (const actor of floor.actors) {
      const seat = seats.get(actor.id);
      const {character, layer} = seat;
      const motion = floor.motion(actor.id), view = PonyDoor.portal(actor, motion, floor.door);
      passing ||= view.clipped;
      if (layer.depth !== actor.y) { layer.depth = actor.y; reorder = true; }
      attr(layer.node, 'clip-path', view.clipped ? 'url(#pony-portal-clip)' : null);
      attr(character, 'display', view.visible ? 'inline' : 'none');
      attr(character, 'tabindex', view.visible ? '0' : '-1');
      attr(character, 'aria-hidden', String(!view.visible));
      attr(character, 'data-portal-state', view.state);
      attr(character, 'data-door-phase', actor.doorAction?.phase ?? null);
      attr(character, 'data-door-side', actor.doorAction?.side ?? null);
      if (actor.present) paintCharacter(seat, actor, motion, now);
      // Read the new sleep state before refreshing the screen. Never wait for
      // the next display interval to blank a monitor or wake it for a task.
      if (actor.station && (refresh || seat.screen.dataset.mode !== PonyScreen.state(actor, floor.time, connected))) {
        clock ??= new Date();
        market ??= {snapshot:screenFeed.market, status:screenFeed.status(), palette:office.dataset.marketPalette};
        if (actor.state === 'running' && actor.startedAt && connected) {
          const start = Date.parse(actor.startedAt);
          if (Number.isFinite(start)) actor.elapsed = Math.max(0, (clock.getTime() - start) / 1000);
        }
        paintMonitor(seat, actor, clock, market);
      }
    }
    if (reorder) layers.sort((a,b) => a.depth - b.depth).forEach(({node}, index) => {
      if (world.children[index] !== node) world.insertBefore(node, world.children[index] || null);
    });
    paintDoor(passing);
  }
  let layoutQueued = false, framed = false;
  function frame(now) {
    raf = 0;
    if (!sceneVisible()) { visibility(); return; }
    const dt = lastFrame ? Math.min((now - lastFrame) / 1000, .05) : 0;
    lastFrame = now;
    if (layoutQueued) layout();
    if (connected && dt > 0) {
      floor.tick(dt, reduced.matches, true);
      for (const actor of floor.actors) {
        if (!actor.present || !actor.station || !['seated','sitting','rising'].includes(actor.pose)) continue;
        if (reduced.matches) { actor.deviceBlend = 0; continue; }
        if (actor.pose === 'seated' && actor.state !== 'running' &&
            (actor.id !== 'mail' || WhaleRig.expression(actor, floor.time, 'idle').sleep < .05)) {
          actor.idleClock = (actor.idleClock || 0) + dt;
          actor.activity = PonyScreen.activityFor(actor);
        }
        const mode = PonyScreen.state(actor, floor.time, connected);
        const target = WhaleRig.operation({...actor, deviceBlend:undefined}, floor.time, mode, reduced.matches).mouse;
        const value = actor.deviceBlend ?? target, delta = target-value;
        actor.deviceBlend = value + Math.sign(delta) * Math.min(Math.abs(delta), dt * 1.25);
      }
      draw();
    }
    hall?.tick(now);
    if (now - lastUI > 450) { renderUI(); lastUI = now; }
    raf = requestAnimationFrame(frame);
  }
  function layout() {
    layoutQueued = false;
    if (!sceneVisible() || document.body.dataset.view !== 'analysis') return;
    let matrix = svg.getScreenCTM();
    if (!matrix || matrix.a <= 0 || matrix.d <= 0) return;
    // Center the two left columns on narrow phones on first entry. Preserve
    // subsequent manual pans and the assistant greeting's explicit reveal.
    if (!framed && !hallMode && stage.scrollWidth>stage.clientWidth) {
      framed = true;
      if (!stage.scrollLeft) {
        const [first,second]=[...new Set(roles.filter(role=>role.station).map(role=>role.x))].sort((a,b)=>a-b);
        const focus=(first+second)/2;
        stage.scrollLeft=Math.max(0,matrix.e+focus*matrix.a-stage.getBoundingClientRect().left-stage.clientWidth/2);
        matrix=svg.getScreenCTM() || matrix;
      }
    }
    const left = desktop.matches ? 16 : 12, bottom = desktop.matches ? 20 : 8;
    const edge = $('analysis-composer')?.getBoundingClientRect().bottom || innerHeight - bottom;
    const frame = PonyDoor.frame;
    floor.relocateDoor((office.getBoundingClientRect().left + left - matrix.e) / matrix.a,
      (edge - matrix.f) / matrix.d - frame.height);
    const transform = `translate(${frame.x} ${frame.y})`;
    attr(door, 'transform', transform);
    attr(frontDoor, 'transform', transform);
    const boundary = frame.x + frame.width, right = Math.max(1055, frame.insideX + frame.bodyHalfWidth);
    attr(aperture, 'd', `M${frame.x+frame.left} ${frame.top}H${frame.x+frame.right}V${frame.bottom}H${frame.x+frame.left}ZM${boundary} 0H${right}V${Math.max(700,frame.y+frame.height)}H${boundary}Z`);
    const gutter = left + (115+56) * matrix.a + 16 + 'px', root = document.documentElement;
    if (root.style.getPropertyValue('--door-gutter') !== gutter) root.style.setProperty('--door-gutter', gutter);
  }
  // Standard and narrow views share one render loop. DesktopPoll retains sole
  // ownership of task refreshes on visibilitychange and BFCache restoration.
  function visibility(refresh = false) {
    const visible = sceneVisible();
    const hideGreeting = desktop.matches || !visible || !$('report-inspector').hidden;
    if (greetingPanel.hidden !== hideGreeting) greetingPanel.hidden = hideGreeting;
    if (rendering === visible && !refresh) return;
    rendering = visible;
    lastFrame = 0;
    if (!visible) {
      if (raf) cancelAnimationFrame(raf);
      raf = 0;
      greetingStart = null;
      return;
    }
    queueMicrotask(layout);
    draw(true);
    hall?.tick(performance.now(), true);
    if (!raf) raf = requestAnimationFrame(frame);
  }
  function view(name) {
    active = name === 'analysis';
    visibility(true);
  }
  function cancelReceipt() {
    awaitingCompletion = false;
    delete floor.actors.find(actor => actor.id === 'main').completionAt;
  }
  function disconnected() {
    connected = false;
    greetingStart = null;
    cancelReceipt();
    hall?.disconnected();
    draw(true);
    renderUI();
  }
  stage.addEventListener('scroll', () => { layoutQueued = true; }, {passive:true});
  new MutationObserver(() => visibility()).observe(document.body, {attributes:true, attributeFilter:['class','data-view']});
  desktop.addEventListener('change', () => queueMicrotask(() => {
    const {character, desk} = seats.get('mail');
    const description = descriptionFor(roles.find(role => role.id === 'mail'));
    attr(character, 'aria-label', description);
    label(character.querySelector('title'), description);
    if (desk.hasAttribute('role')) attr(desk, 'aria-label', description);
    visibility(true);
  }));
  reduced.addEventListener('change', () => {
    if (reduced.matches) { greetingStart = null; cancelReceipt(); }
    visibility(true);
  });
  document.addEventListener('visibilitychange', () => visibility());
  $('office-show-output').onclick = () => window.Workbench.inspector(true);
  $('office-show-room').onclick = () => window.Workbench.inspector(false);
  window.addEventListener('pagehide', () => { suspended = true; cancelReceipt(); visibility(); });
  window.addEventListener('pageshow', () => { suspended = false; visibility(); });
  window.addEventListener('focus', () => draw(true));
  window.addEventListener('offline', () => {
    if (taskId && ['submitted','working'].includes(taskState)) disconnected();
    else { cancelReceipt(); draw(true); }
  });
  reset(); view(document.body.dataset.view || 'analysis');
  return {reset, sync, view, layout, hall, disconnected, snapshot: () => ({
    taskId, taskState, door:floor.door, actors:floor.actors.map(a => ({
      id:a.id, present:a.present, pose:a.pose, state:a.state, x:a.x, y:a.y,
      screen:PonyScreen.state(a, floor.time, connected), taskId:a.taskId, childId:a.childId, activity:a.activity
    }))
  })};
})();
