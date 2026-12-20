// 定位的是用户提交的原文，索引从 0 开始，不能用第一次出现的同名字段代替。
const assert=require('node:assert/strict');
const fs=require('node:fs'), vm=require('node:vm'), path=require('node:path');
const window={};
vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../src/stock_predict_mailer/control/web/modules/workflow-prediction.js'),'utf8'),{window});
const {locate}=window.WorkflowPrediction;
function check(raw,field,want,exact=true){
  const span=locate(raw,field);
  assert.equal(span.exact,exact,field);
  assert.equal(raw.slice(span.start,span.end),want,field);
}
const complex=' \n {"prediction":{"value":-1.34e-8},"note":"事实 { ] \\"value\\" ",\n'+
  '"context":{"facts":[{"value":1,"source":"first"},{"source":"核验 📄","v\\u0061lue":false},null]}}';
check(complex,'prediction.value','-1.34e-8');
check(complex,'context.facts.1.value','false');
check(complex,'context.facts.1.source','"核验 📄"');
check(complex,'context.facts.0','{"value":1,"source":"first"}');
check(complex,'context.facts.0.observed_at','{',false);
check(complex,'context.facts.2','null');
check(complex,'context.facts.3','[',false);
check('{"prediction_id":"id","generated_at":"t","value":0}','prediction.value','0');
check('{"facts":[],"context":{"facts":[]}}','context.facts','[]');
check('{"prediction":null}','prediction.horizon','null',false);
for(const status of ['submitted','simulated','sent'])assert.equal(window.WorkflowPrediction.deliveryState(status),'completed');
for(const status of ['uncertain','failed','partial','not_due',null])assert.equal(window.WorkflowPrediction.deliveryState(status),'degraded');
const old={prediction:{value:0,synthetic:true},context:null,notify:true,recipient:'private',recipients:['private']};
assert.equal(JSON.stringify(window.WorkflowPrediction.withoutDelivery(old)),'{"prediction":{"value":0,"synthetic":true},"context":null}');
assert.equal(old.notify,true);
assert.throws(()=>window.WorkflowPrediction.authorizeDelivery({},null)(old),/交付节点/);
const names=['prediction','evidence','forecast','knowledge','context','main','merge','charts','report','delivery'];
const roles={risk:'风险',advice:'建议',prediction:'预测'};
for(let count=0;count<=3;count++){
  const view={nodes:names.map(id=>({id})),edges:[]};
  const members=Object.keys(roles).slice(0,count);
  window.WorkflowPrediction.runLayout(view,['main',...members,...members,'merge'].map(id=>({id})),roles);
  assert.equal(view.nodes.length,10+count);
  assert.equal(view.edges.length,count?8+count*2:9);
  const edge=(a,b)=>view.edges.some(row=>row.source===a && row.target===b);
  assert.equal(edge('main','merge'),count===0);
  for(const member of members){
    assert.ok(edge('main','child-'+member) && edge('child-'+member,'merge'));
    assert.ok(!members.some(peer=>edge('child-'+peer,'child-'+member)));
  }
  assert.equal(new Set(view.nodes.map(n=>JSON.stringify(n.position))).size,view.nodes.length);
}
const legacy={nodes:[{id:'previous'}],edges:[]};
window.WorkflowPrediction.runLayout(legacy,[{id:'risk'}],roles);
assert.deepEqual(legacy,{nodes:[{id:'previous'}],edges:[]});
console.log('预测资料原文定位、转义键、重复字段、缺失及空值通过');
