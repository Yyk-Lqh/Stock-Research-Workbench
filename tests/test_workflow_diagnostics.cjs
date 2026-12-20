const assert = require('node:assert/strict');
const test = require('node:test');
global.window = {};
require('../src/stock_predict_mailer/control/web/workflow-diagnostics.js');
const {failure, revisionChanges, compare} = window.WorkflowDiagnostics;
const node = {id:'n', data:{type:'tool', label:'检查资料', config:{}}};
const task = {status:{state:'failed'}, metadata:{workflow:{graph:{nodes:[node]}}}};
const failed = {step:'n', seq:5, kind:'step', status:'failed', code:'PERMISSION_DENIED'};

test('only diagnose unambiguous terminal node failures', () => {
  assert.equal(failure(task, []), null);
  assert.equal(failure(task, [{...failed, kind:'tool'}]), null);
  assert.equal(failure(task, [{...failed, step:'unknown'}]), null);
  assert.equal(failure(task, [failed], [node, node]), null);
  assert.equal(failure(task, [failed, {...failed, step:'m'}]), null);
  for (const state of ['canceled','completed','working'])
    assert.equal(failure({...task,status:{state}}, [failed]), null);
  for (const status of ['degraded','completed','skipped','running'])
    assert.equal(failure(task, [{...failed, seq:6, kind:'node_result', status},failed]), null);
});

test('sort by event sequence and only report recorded attempts for this step', () => {
  const result = failure(task, [failed, {...failed, seq:1, status:'running'},
    {step:'n', kind:'tool', seq:3, attempt:2}, {step:'m', kind:'model_attempt', seq:4, attempt:10}].values());
  assert.equal(result.id, 'n');
  assert.match(result.title, /第 2 次尝试/);
  assert.match(result.hint, /工作区授权/);
  assert.doesNotMatch(failure(task, [failed]).title, /尝试/);
  assert.equal(failure(task, [failed], [{id:'child-n', data:{actualKey:'n'}}]).id, 'child-n');
});

test('revision comparisons report categories without configuration keys or values', () => {
  const version = config => ({graph:{nodes:[{...node, data:{...node.data, config}}], edges:[]}});
  const change = revisionChanges(version({}), version({binding:'secret-tool',template:'secret-text',
    on_error:'secret-handler',retry:{count:7},model:'secret-model',privateKey:'secret-token'})).join();
  for (const label of ['工具与授权绑定','提示词与模板','异常处理','重试与超时','模型与参数'])
    assert.ok(change.includes(label));
  assert.doesNotMatch(change, /secret|privateKey|count|7/);
  assert.deepEqual(revisionChanges(version({a:1,b:2}), version({b:2,a:1})), []);
});

test('ignore a stale revision list before loading protected versions', async () => {
  global.document = {createElement:() => ({})};
  const urls = [];
  const read = async url => { urls.push(url); return {items:[{revision:'next'}]}; };
  await compare({append() {}}, 'revisions', 'old', read, () => false);
  assert.deepEqual(urls, ['revisions']);
});
