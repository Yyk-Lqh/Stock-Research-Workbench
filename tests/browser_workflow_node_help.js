/* gstack /browse · Open the real inspector for each node on a disposable, local graph. */
(async () => {
  const state = window.workflowNodeHelpQA = {stage:'starting', width:innerWidth, opened:[], faults:[]};
  const check = (ok, label) => { if (!ok) throw Error(label + ' · ' + location.hash); };
  const visible = el => el?.checkVisibility() && el.getBoundingClientRect().width > 0;
  const frame = () => new Promise(resolve => requestAnimationFrame(resolve));
  async function wait(test, label) {
    for (let i = 0; i < 200; i++) {
      if (test()) return;
      await new Promise(resolve => setTimeout(resolve, 40));
    }
    check(false, label);
  }
  async function shot(name) {
    state.stage = name;
    await wait(() => window.workflowNodeHelpContinue === name, 'Screenshot ' + name);
    state.stage = 'running';
  }
  const focus = key => $('guide-node-' + key + '-title');
  const config = () => $('desktop-node-config');
  const panel = () => $('desktop-workflow-inspector');
  const snapshot = () => {
    const {edits, graph, definition} = DesktopWorkbench.canvasSnapshot();
    return JSON.stringify({edits, graph, definition});
  };
  const card = (id, type, x, config) => ({id, position:{x,y:125},
    data:{type, label:WorkflowNodeUI.label(type) || type, config}});
  const change = (field, value) => {
    field.value = value;
    field.dispatchEvent(new Event('input', {bubbles:true}));
    field.dispatchEvent(new Event('change', {bubbles:true}));
  };
  async function open(type, variable) {
    const id = (variable ? 'variable-' : 'prediction-') + type;
    const nodes = [card('start','input',40,variable ? {fields:[]} : {})];
    if (type !== 'input') nodes.push(card('item', type, 340, variable ? WorkflowNodeUI.defaults(type) : {}));
    const graph = {version:2, nodes, edges:[]};
    check(DesktopWorkbench.useDefinition({id,revision:'help',mode:'custom',name:'使用指引核对',graph}), 'Open ' + id);
    WorkflowChat.showCanvas();
    const target = nodes.at(-1).id;
    const el = document.querySelector('[data-workflow-node="' + target + '"]');
    check(visible(el), 'Missing card ' + id);
    el.click();
    await wait(() => visible(panel()) && panel().dataset.node === target, 'Inspector ' + id);
    await frame();
  }
  async function read(key, back = false) {
    const link = $('desktop-node-help'), selected = panel().dataset.node;
    const heading = focus(key), route = document.querySelector('[data-guide-node="' + key + '"],[data-guide-variant="' + key + '"]').querySelector('a');
    check(visible(link) && !link.target && link.textContent.trim() === '节点说明' &&
      link.href === route.href && link.hash.startsWith('#overview/') && link.origin === location.origin &&
      link.ariaLabel.includes(heading.textContent), 'Incorrect help link ' + key + ' · ' + link.href);
    const rect = link.getBoundingClientRect();
    check(rect.left >= 0 && rect.right <= innerWidth && link.contains(document.elementFromPoint(
      rect.left + rect.width/2,rect.top + rect.height/2)), 'Obstructed help link ' + key);
    const draft = snapshot(), title = $('desktop-node-heading').textContent;
    if (['branch','prediction-analysis','database'].includes(key)) await shot('help-' + key);
    link.focus();
    link.click();
    await wait(() => location.hash === route.hash && visible(heading) && document.activeElement === heading, 'Open manual ' + key);
    const page = heading.closest('article');
    check(page.dataset.guideManual === key && page.querySelectorAll('ol li').length >= 3 && !visible(panel()), 'Wrong content ' + key);
    const top = page.getBoundingClientRect().top;
    check(top >= 0 && top < innerHeight / 2 && heading.getBoundingClientRect().bottom < innerHeight, 'Manual starts below view ' + key);
    if (back) history.back();
    else page.querySelector('[data-guide-canvas]').click();
    await wait(() => location.hash === '#workflow-canvas' && visible(link) && document.activeElement === link, 'Return to node ' + key);
    check(panel().dataset.node === selected && title === $('desktop-node-heading').textContent &&
      draft === snapshot() && AnalysisMode.active() === 'professional', 'Lost draft or selection ' + key);
    state.opened.push(key);
  }
  try {
    check(location.origin === 'http://127.0.0.1:19924', 'Disposable guide fixture required');
    window.addEventListener('error', e => state.faults.push(e.message));
    window.addEventListener('unhandledrejection', e => state.faults.push(String(e.reason)));
    await wait(() => visible(focus('branch')) && AnalysisMode.capture().owner, 'Direct link');
    check(location.hash === '#overview/node-logic/branch', 'Node route on initial load');
    if (innerWidth < 760 && document.documentElement.dataset.theme !== 'dark') $('theme-toggle').click();
    focus('branch').closest('article').querySelector('[data-guide-canvas]').click();
    await wait(() => location.hash === '#workflow-canvas' && AnalysisMode.active() === 'professional', 'Open canvas');
    await DesktopWorkbench.ensureToolCatalog();
    await open('input', true);
    await read('input', true);
    for (const kind of ['schedule','webhook','integration']) {
      const mode = config().querySelector('[data-workflow-entry]');
      change(mode, kind);
      await read(kind, true);
      check(config().querySelector('[data-workflow-entry]').value === kind, 'Unapplied entry type ' + kind);
    }
    for (const [type] of WorkflowNodeUI.groups.flatMap(([, , items]) => items)) {
      if (type === 'input') continue;
      const variable = WorkflowNodeUI.variableTypes.includes(type) || ['analysis','knowledge','tool'].includes(type);
      await open(type, variable);
      if (type === 'branch') change($('desktop-node-description'), '保留本次未应用的说明');
      await read(type, type === 'branch');
      if (type === 'branch') check($('desktop-node-description').value === '保留本次未应用的说明', 'Description was lost');
    }
    for (const type of ['input','analysis','knowledge','tool']) {
      await open(type, false);
      await read('prediction-' + type);
    }
    await open('delivery', true);
    await read('variable-delivery');
    await open('model', false);
    await read('legacy');
    const editable = document.querySelectorAll('[data-guide-manual]:not([data-guide-manual^="review-"])');
    check([...editable].every(page => state.opened.includes(page.dataset.guideManual)), 'Unvisited manual');
    check(!state.faults.length, 'Browser errors ' + state.faults.join(', '));
    state.stage = 'passed';
  } catch (error) {
    state.error = error.stack;
    state.stage = 'failed';
  }
})();
