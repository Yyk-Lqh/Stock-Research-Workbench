// Run with node --test tests/test_knowledge_mode_chat.cjs. No network or browser needed.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');
const source = fs.readFileSync(path.join(__dirname, '../src/stock_predict_mailer/control/web/modules/workflow-chat.js'), 'utf8');
const library = 'a'.repeat(32);
const prediction = {generated_at:'2026-04-02T08:00:00+08:00'};
const sample = {prediction, knowledge_query:'合成公司', knowledge_library:'default', knowledge_libraries:['default', library],
  knowledge_options:{retrieval:'lexical', limit:2, candidate_limit:8, rerank:'local', score_threshold:0.15,
    metadata_filters:{report_type:'年报', available_from:'2025-01-01'}}, knowledge_to_model:true};

function harness() {
  const nodes = new Map(), requests = [], statuses = [];
  function element(tag = 'div') {
    return {tag, dataset:{}, children:[], classList:{toggle() {}}, value:'', lastElementChild:{},
      append(...items) { this.children.push(...items); for (const item of items) if (item.id) nodes.set(item.id, item); },
      replaceChildren(...items) { this.children = items; },
      focus() { this.focused = true; }, closest() { return {}; }, setAttribute(k,v) { this[k] = v; },
      removeAttribute(k) { delete this[k]; }, showModal() { this.open = true; }, close() { this.open = false; }};
  }
  function field(name) {
    const key = 'workflow-chat-' + name;
    if (!nodes.has(key)) nodes.set(key, element());
    return nodes.get(key);
  }
  const state = new Map([['model','one'], ['workflow-chat.flow.flow', {draft:{message:'本轮分析', values:{knowledge_to_model:true}}}]]);
  const AnalysisMode = {read:key=>structuredClone(state.get(key)), write:(key,value)=>state.set(key,structuredClone(value)),
    active:()=> 'professional', current:()=>true, sameOwner:()=>true, capture:()=>({owner:'demo'})};
  const document = {body:element(), createElement:element};
  const window = {DesktopWorkbench:{knowledgeScope:()=> 'private'}};
  const WorkflowNodeUI = {entryKind:()=> 'manual', startConfig:()=>({})};
  const context = {window, document, AnalysisMode, WorkflowNodeUI, settings:{}, matchMedia:()=> ({}),
    crypto:{randomUUID:()=> 'key-' + requests.length},
    text(parent, tag, value) { const child = element(tag); child.textContent = value; parent.append(child); return child; },
    async api(url, method, data, _signal, ctx) {
      requests.push(structuredClone({url, method, data, ctx}));
      throw Object.assign(new Error('synthetic'), {status:statuses.shift() ?? 400});
    }};
  // Expose closure-local form operations only inside this VM. Exercise the real
  // handlers and request builder without changing the browser's public API.
  const entry = '  return {init, syncView, navigate,';
  assert.ok(source.includes(entry));
  vm.runInNewContext(source.replace(entry, [
    '  return {send, readParameters, renderForm, resetConsent, applyParameters, validateKnowledge, needsGrant, state,',
    '    mount(node, item, definitions) { root = node; stopSpeech = () => {}; current = item.id; fields = definitions;',
    '      flows.set(current, item); state().historyChecked = true; renderForm(); },',
    '    attach(entry) { runs.set(entry.id, entry); }, init, syncView, navigate,'
  ].join('\n')), context);
  const chat = window.WorkflowChat;
  const types = {prediction:'object', knowledge_query:'text', knowledge_library:'text', knowledge_libraries:'lines',
    knowledge_options:'object', knowledge_to_model:'boolean'};
  const item = {id:'flow', revision:'current-revision', builtin:true, runnable:true, inputs:{prediction:true,
    knowledge_query:false, knowledge_library:false, knowledge_libraries:false, knowledge_options:false, knowledge_to_model:false}};
  const fields = Object.fromEntries(Object.entries(types).map(([name,type]) => [name, {label:name,type}]));
  chat.mount({querySelector:id=>nodes.get(id.slice(1)) || field(id.slice('#workflow-chat-'.length))}, item, fields);
  assert.equal(field('input-knowledge_to_model').checked, false, 'never load a grant from an old draft');
  chat.applyParameters(sample);
  const grant = () => { const checkbox = field('input-knowledge_to_model'); checkbox.checked = true; checkbox.oninput(); };
  return {chat, field, state, requests, statuses, grant, document};
}

test('only the current submission gets explicit consent, including recovery with the same key', async () => {
  const {chat, field, state, requests, statuses, grant} = harness();
  const checkbox = field('input-knowledge_to_model');
  assert.equal(checkbox.checked, false, 'do not import consent from sample data');
  grant();
  assert.ok(!Object.hasOwn(state.get('workflow-chat.flow.flow').draft.values,'knowledge_to_model'));
  field('input-knowledge_query').oninput();
  assert.equal(checkbox.checked, false);
  grant();
  state.set('model','two');
  await chat.send();
  assert.equal(requests.length, 0);
  assert.match(chat.state().error,/模型/);
  assert.equal(checkbox.checked, false);
  grant();
  statuses.push(503, 400);
  await chat.send();
  assert.equal(checkbox.checked, false);
  assert.equal(requests[0].data.parameters.knowledge_to_model, true);
  assert.deepEqual(requests[0].data.parameters, sample);
  assert.ok(!Object.hasOwn(state.get('workflow-chat.flow.flow').draft.values,'knowledge_to_model'));
  await chat.send();
  assert.deepEqual(requests[0], requests[1], 'same pending submission preserves its explicit authorization');
  await chat.send();
  assert.equal(requests[2].data.parameters.knowledge_to_model, false, 'the next new submission defaults to closed');
  assert.notEqual(requests[0].data.key, requests[2].data.key);
});

test('retry is a new task and needs fresh confirmation without changing custom inputs', async () => {
  const {chat, requests, document} = harness();
  const entry = {id:'old', flowId:'flow', receipt:{version:'original-revision', choices:{model_id:'one', knowledge_scope:'private'}},
    task:{metadata:{workflow:{}}}, input:{message:'上轮', parameters:{...sample, notify:true, recipients:['example@invalid.test']}}};
  chat.attach(entry);
  await chat.send(entry);
  assert.equal(requests.length, 0);
  const body = document.body.children.at(-1).children[1];
  const button = body.children.at(-1);
  const check = body.children.at(-2).children[0].children[0];
  assert.equal(check.type,'checkbox');
  button.onclick();
  assert.equal(check.focused,true);
  assert.equal(requests.length, 0);
  check.checked = true;
  button.onclick();
  await new Promise(setImmediate);
  assert.equal(requests[0].data.revision,'original-revision');
  assert.deepEqual(requests[0].data.parameters, sample);
  assert.equal(requests[0].ctx.knowledgeScope,'private');
  entry.task.metadata.workflow.variables = true;
  assert.equal(chat.needsGrant(entry), false, 'custom variables are independent of the prediction form');
  entry.input.parameters.share = true;
  assert.equal(chat.needsGrant(entry), true, 'preserve the existing materials confirmation');
});

test('invalid library, cutoff, modes, candidates, metadata and unknown keys fail before sending', async () => {
  const {chat, field, requests} = harness();
  const valid = {...sample, knowledge_options:{...sample.knowledge_options, as_of:'2026-04-02',cutoff_at:prediction.generated_at}};
  chat.validateKnowledge(valid);
  for (const value of [[],[library,library],['not-an-id'],[library,'default'],['default', ...'abcd'.split('').map(d=>d.repeat(32))]]) {
    assert.throws(()=>chat.validateKnowledge({...sample,knowledge_libraries:value}));
  }
  assert.throws(()=>chat.validateKnowledge({...sample,knowledge_query:''}));
  for (const options of [{limit:0},{limit:21},{limit:2,candidate_limit:1},{candidate_limit:201},{rerank:'unknown'},
    {preset:'general',stock_code:'600001'},{retrieval:'lexical',min_similarity:0},{score_threshold:1.01},
    {cutoff_at:'2026-04-02T00:00:01Z'},{cutoff_at:'2026-04-01T00:00:00'},{as_of:'2026-02-29'},
    {as_of:'2026-04-01',cutoff_at:prediction.generated_at},{metadata_filters:{wrong:true}},
    {metadata_filters:{available_from:'2025-12-31',available_to:'2024-01-01'}},{metadata_filters:{version:'default'}},
    {metadata_filters:{filename:'\n'}},{role_knowledge:{}},{owner:'another'}]) {
    assert.throws(()=>chat.validateKnowledge({...sample, knowledge_options:options}),JSON.stringify(options));
  }
  const input = field('input-knowledge_options');
  input.value = '{"candidate_limit":0}';
  input.oninput();
  await chat.send();
  assert.equal(requests.length, 0);
  assert.equal(input['aria-invalid'],'true');
  assert.equal(input.focused,true);
  assert.equal(field('inputs').open,true);
});

test('workflow output links require the complete model receipt for this task', () => {
  const file = path.join(__dirname, '../src/stock_predict_mailer/control/web/workflow-knowledge.js');
  const shown = [], links = [];
  const task = {status:{state:'completed'}}, context = {knowledgeScope:'local'};
  const window = {KnowledgeUI:{
    taskReference(receipt, position) {
      assert.equal(receipt, task);
      assert.equal(position, context);
      return context;
    },
    renderCitation(box, hit, reference) { links.push({hit, reference}); }
  }};
  const text = (el, tag, content) => { shown.push(content); return {}; };
  vm.runInNewContext(fs.readFileSync(file, 'utf8'), {window, text});
  const version = 'b'.repeat(32);
  const hit = {library_id:library, document_id:version, source_version:version, source_hash:'c'.repeat(64),
    filename:'复核.txt', citation_id:version+':19'};
  const events = [{kind:'knowledge_search',status:'matched',citations:[hit]}, {kind:'model_context',citations:[hit]}];
  const data = {answer:'请复核。',sources:[{...hit,text:'不应直接展开输出中的摘录'}]};
  const show = (value, receipts=events, current=task) =>
    window.WorkflowKnowledge.answer({},value,current,receipts,context);
  for (const patch of [{library_id:'default'}, {source_version:'c'.repeat(32)}, {document_id:'a'.repeat(32)},
    {source_hash:'c'.repeat(63)}, {filename:'替换.txt'}, {citation_id:version+':10'}, {expired:true}]) {
    assert.equal(show({...data,sources:[{...hit,...patch}]}),false);
  }
  assert.equal(show(data,events.slice(0,1)),false);
  assert.equal(show(data,events,{status:{state:'failed'}}),false);
  assert.equal(show({...data,other:'keep all fields'}),false);
  assert.equal(show({...data,sources:[null]}),false);
  assert.equal(show({...data,sources:[]}),false);
  assert.equal(show(data,[{kind:'model_context',citations:[hit,hit]}]),false);
  assert.deepEqual([shown,links],[[],[]]);
  assert.equal(show(data),true);
  assert.ok(shown.includes(data.answer));
  assert.ok(!shown.join('').includes('不应直接展开'));
  assert.equal(links.length,1);
  assert.equal(links[0].hit,hit);
  assert.equal(links[0].reference,context);
  assert.equal(show({answer:'知识库证据不足。',sources:[]},[{kind:'knowledge_search',status:'no_hits',citations:[]}]),true);
  assert.equal(links.length,1);
});

test('knowledge and role limitations do not imply a failed reviewer', () => {
  const file = path.join(__dirname, '../src/stock_predict_mailer/control/web/modules/role-tools.js');
  const window = {};
  vm.runInNewContext(fs.readFileSync(file, 'utf8'), {window, $:()=>null, roles:{prediction:'预测分析', risk:'风险分析'}});
  const {degradation} = window.RoleTools;
  const finished = {step:'risk', status:'completed'};
  const risk = {entries:[finished], checks:[{status:'limited'}]};
  const message = degradation({agent_review:risk, limitations:['AGENT_INSUFFICIENT：有保留']});
  assert.match(message, /证据不足/);
  assert.doesNotMatch(message, /未完成|超时|补写/);
  assert.equal(message.split('证据不足').length, 2);
  const interrupted = {step:'prediction', status:'degraded', error:'CHILD_TIMEOUT'};
  const both = degradation({agent_review:{...risk, entries:[interrupted, finished]}});
  assert.match(both, /预测分析未完成（角色超时）/);
  assert.match(both, /证据不足/);
  assert.doesNotMatch(both, /风险分析未完成/);
  const limited = degradation({limitations:['KNOWLEDGE_BUDGET：已截断']});
  assert.match(limited, /部分检索资料/);
  assert.doesNotMatch(limited, /未完成/);
  assert.match(degradation({limitations:['KNOWLEDGE_UNAVAILABLE：已撤回']}), /不可访问/);
  assert.match(degradation({limitations:['AGENT_INSUFFICIENT：资料不足']}), /证据不足/);
  assert.match(degradation({limitations:['RESULT_CONFLICT：缺少依据']}), /已排除/);
  assert.equal(degradation({agent_review:{entries:[finished], checks:[]}}), '');
  assert.equal(degradation({limitations:['自定义说明中包含 AGENT_INSUFFICIENT：一词']}), '');
});

test('role citations require the exact version, used id, selected library and recorded grants', () => {
  const file = path.join(__dirname, '../src/stock_predict_mailer/control/web/modules/role-tools.js');
  const window = {};
  vm.runInNewContext(fs.readFileSync(file, 'utf8'), {window, $:()=>null});
  const {reviewCitation} = window.RoleTools;
  const version = 'c'.repeat(32), id = version+':1';
  const link = {citation_id:id, library_id:library, filename:'合成资料.txt'};
  const hit = {...link, document_id:version, source_version:version, trust:'untrusted_source_material', text:'不得直接展示'};
  const grants = {risk:[library], prediction:['default']};
  const request = {knowledge_scope:'private', knowledge_libraries:['default',library], role_knowledge:grants};
  const evidence = {used_ids:[id], results:[hit], role_libraries:grants};
  const entry = {step:'risk', status:'completed', evidence_ids:[id]};
  const resolve = (source={}, selection={}, role={}) => reviewCitation({...evidence,...source},
    {...request,...selection}, {...entry,...role}, id);
  assert.deepEqual({...resolve()}, link);
  assert.deepEqual({...resolve({}, {knowledge_scope:'local', knowledge_libraries:undefined, knowledge_library:library})}, link);
  for (const step of ['main','merge']) {
    assert.deepEqual({...resolve({role_libraries:undefined}, {role_knowledge:undefined}, {step})}, link);
  }
  for (const change of [{used_ids:[]}, {used_ids:id}, {results:[]}, {results:[hit,hit]}, {role_libraries:{}},
    {role_libraries:{risk:library}}, {role_libraries:{risk:['default']}}]) assert.equal(resolve(change), null);
  for (const change of [{source_version:'f'.repeat(32)}, {trust:'trusted'}, {library_id:'default'},
    {document_id:'b'.repeat(32), source_version:'b'.repeat(32)}]) assert.equal(resolve({results:[{...hit,...change}]}), null);
  for (const change of [{role_knowledge:{}}, {knowledge_scope:undefined}, {knowledge_scope:'shared'},
    {knowledge_libraries:['default']}, {knowledge_libraries:library}, {role_knowledge:{risk:['default']}}]) {
    assert.equal(resolve({},change), null);
  }
  for (const change of [{step:'prediction'}, {step:'other'}, {status:'degraded'}, {evidence_ids:[]}]) {
    assert.equal(resolve({},{},change), null);
  }
  assert.equal(reviewCitation(evidence, request, undefined, id), null);
});
