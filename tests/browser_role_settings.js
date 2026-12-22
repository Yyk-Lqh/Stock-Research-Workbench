/* Only run with the disposable console fixture. No tool or agent is invoked. */
(async () => {
  const state = window.roleSettingsQA = {stage: 'starting'};
  const el = id => document.getElementById(id);
  const check = (ok, message) => { if (!ok) throw Error(message); };
  const wait = async (test, message) => {
    for (let n = 0; n < 120; n++) {
      if (test()) return;
      await new Promise(resolve => setTimeout(resolve, 100));
    }
    throw Error(message);
  };
  const edit = (id, value) => {
    const field = el(id);
    field.value = value;
    field.dispatchEvent(new Event(field.tagName === 'SELECT' ? 'change' : 'input', {bubbles: true}));
  };
  const role = id => el('role-' + id + '-model_id').closest('.role-row');
  const box = node => node.getBoundingClientRect();
  function checkLayout() {
    const rows = ['prediction', 'risk', 'advice'].map(role);
    const wide = el('role-settings').clientWidth >= 980;
    const save = el('settings-form').querySelector('[type=submit]');
    check(document.documentElement.scrollWidth <= innerWidth + 1, 'Settings exceeded the viewport');
    check(box(save).top >= box(rows[2]).bottom - 1, 'Save button covered the last role');
    for (const row of [role('main'), ...rows]) {
      check(row.scrollWidth <= row.clientWidth + 1, 'Role content overflowed');
      check(el(row.getAttribute('aria-labelledby')) === row.querySelector('h3'), 'Missing role label');
      for (const field of row.querySelectorAll('select, input')) {
        if (!field.checkVisibility()) continue;
        check(box(field).left >= box(row).left && box(field).right <= box(row).right, 'Field left its role');
      }
    }
    if (wide) {
      const tops = rows.flatMap(row => [...row.querySelectorAll('.role-limits input')].map(input => box(input).top));
      check(tops.length === 9 && Math.max(...tops) - Math.min(...tops) < 1, 'Role limits lost alignment');
    } else {
      check(box(rows[0]).bottom <= box(rows[1]).top && box(rows[1]).bottom <= box(rows[2]).top, 'Roles overlap');
    }
  }
  try {
    await wait(() => el('role-main-tools')?.checkVisibility(), 'Role settings did not load');
    check(!el('desktop-saved-mail').checkVisibility() && !el('role-main-endpoint_id').checkVisibility(),
      'Unrelated mail or unavailable main endpoint is visible');
    const guide = document.querySelector('.role-guide');
    guide.querySelector('summary').click();
    check(guide.open && guide.querySelector('p').checkVisibility(), 'Role instructions did not open');
    guide.querySelector('summary').click();
    checkLayout();

    const model = await api('models', 'POST', {name: 'Mock-' + 'long-model-name-'.repeat(5), supported_parameters: ['max_tokens']});
    const agent = await api('agents', 'POST', {name: '外部复核', url: 'http://127.0.0.1:9/a2a'});
    const service = await api('mcp', 'POST', {name: '行情资料', url: 'http://127.0.0.1:9/mcp',
      allowed_tools: ['get_context', 'quotes'], effects: {get_context: 'read', quotes: 'read'}});
    await refresh();
    edit('role-risk-model_id', model.id);
    check(el('role-risk-temperature').disabled && role('risk').textContent.includes(model.name), 'Model preview mismatch');
    edit('limit-timeout_seconds', '9');
    edit('limit-child_timeout_seconds', '15');
    check(el('role-task-limits').textContent.includes('9 秒') && el('role-risk-timeout_seconds').placeholder.includes('9'),
      'A role inherited a longer timeout than the task');

    const binding = service.id + ':get_context', bindings = service.id + ':quotes,' + binding;
    edit('role-main-tools', bindings);
    const names = el('role-tool-names');
    check(names.checkVisibility() && names.textContent.includes(service.name), 'Tool label is missing');
    el('role-main-tools').focus();
    check(!names.checkVisibility() && el('role-main-tools').value === bindings, 'Binding is not editable');
    el('role-main-tools').blur();
    edit('role-risk-endpoint_id', agent.id);
    check(role('risk').querySelector('[data-role-binding]').disabled, 'Remote role can take a local grant');
    role('prediction').querySelectorAll('[data-role-binding]')[1].click();
    edit('role-advice-budget_usd', '0');
    renderSettings();
    check(role('risk').querySelector('.desktop-role-effective').textContent.includes(model.name) &&
      el('role-advice-timeout_seconds').placeholder.includes('9') && el('role-tool-names').textContent.includes(service.name),
      'Rebuilding the form lost the model, timeout or tool preview');
    for (const name of ['prediction', 'risk', 'advice'])
      check([...role(name).querySelectorAll('[data-role-binding]')].map(box => box.dataset.roleBinding).join() === bindings,
        'Grants moved after a selection or did not follow the main tool order');
    checkLayout();
    document.querySelector('[data-panel="limits"]').click();
    check(el('desktop-saved-mail').checkVisibility(), 'Role layout leaked to the limits page');
    edit('settings-search', '建议生成 费用上限');
    document.querySelector('[data-setting-field="role-advice-budget_usd"]').click();
    check(document.activeElement === el('role-advice-budget_usd') && el('role-advice-budget_usd').value === '0',
      'Search lost a role edit or failed to focus it');
    el('settings-form').requestSubmit();
    await wait(() => !settingsDirty && !el('settings-form').querySelector('[type=submit]').disabled, 'Settings did not save');
    const saved = await api('settings');
    check(saved.agents.main.tools.join() === bindings && saved.agents.prediction.tools[0] === binding &&
      saved.agents.risk.endpoint_id === agent.id && saved.agents.risk.model_id === model.id &&
      saved.agents.advice.budget_usd === 0 && saved.agents.advice.timeout_seconds === null,
      'Saving changed a binding, endpoint, model or inherited limit');
    checkLayout();
    edit('role-advice-budget_usd', '0.25');
    check(!el('settings-receipt').textContent && el('desktop-settings-edits').textContent.includes('未保存'),
      'A stale save receipt contradicted new role edits');
    state.stage = 'passed';
  } catch (error) {
    state.error = error.stack || String(error);
    state.stage = 'failed';
  }
})();
