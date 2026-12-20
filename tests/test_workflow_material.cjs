// 合成资料副本可跨组编辑。只有应用后才允许写回调用方的输入。
const assert=require('node:assert/strict');
const fs=require('node:fs'), vm=require('node:vm'), path=require('node:path');
const window={};
vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../src/stock_predict_mailer/control/web/modules/prediction-material.js'),'utf8'),
  {window,structuredClone,crypto:{randomUUID:()=> 'local-id'}});
const {draft}=window.PredictionMaterial;
const raw={prediction:{subject:'DEMO',prediction_id:'registry-run:demo',synthetic:true,value:12,value_unit:'CNY'},
  tools:['test:readonly'],message:'保留资料'};
const d=draft(raw);
assert.equal(d.rows('facts').length,0);
assert.equal(d.rows('forecast').length,0);
assert.deepEqual(JSON.parse(JSON.stringify(d.output())),raw);
d.add('facts');
const row=d.rows('facts')[0];
Object.assign(row,{value:'00012',name:'分类',unit:'类',id:'t',source:'合成',observed_at:'2026-12-19T00:00Z',available_at:'2026-12-19T01:00Z'});
d.type(row,'text');
assert.equal(d.output().context.facts[0].value,'00012');
assert.equal(d.output().context.subject,raw.prediction.subject);
assert.equal(d.output().context.schema_version,'1');
d.type(row,'number');
row.value='0';
assert.equal(d.output().context.facts[0].value,0);
for(const bad of ['',true,false,null,'-','0x20','1e309','NaN']){
  row.value=bad;
  assert.throws(()=>d.output(),err=>err.field==='context.facts.0.value');
}
row.value='-1.5e2';
d.add('forecast');
d.rows('forecast')[0].value='12';
d.rows('forecast')[0].lower='0';
d.rows('forecast')[0].upper='13';
d.series('forecast').source='输出资料';
const applied=d.output();
assert.equal(applied.chart_data.unit,'CNY');
assert.equal(applied.chart_data.series.forecast.points[0].lower,0);
assert.equal(applied.context.facts[0].value,-150);
assert.equal(applied.message,raw.message);
assert.equal(applied.prediction.prediction_id,raw.prediction.prediction_id);
assert.equal(applied.tools[0],raw.tools[0]);
assert.ok(!raw.context && !raw.chart_data);
const copy=draft(applied);
copy.rows('forecast')[0].lower=copy.rows('forecast')[0].upper='';
assert.ok(!Object.hasOwn(copy.output().chart_data.series.forecast.points[0],'lower'));
assert.equal(applied.chart_data.series.forecast.points[0].upper,13);
copy.remove('forecast',0);
copy.remove('facts',0);
assert.deepEqual(JSON.parse(JSON.stringify(copy.output())),raw);
const large=draft(raw);
for(let i=0;i<120;i++)large.add('observed');
assert.throws(()=>large.add('observed'),/120/);
assert.equal(large.rows('observed').length,120);
assert.throws(()=>draft({...raw,context:{facts:7}}),/事实/);
assert.throws(()=>draft({...raw,chart_data:{series:{observed:{points:[null]}}}}),/观测/);
const wrong=draft({...raw,context:{facts:[{value:false}]}});
assert.throws(()=>wrong.output(),e=>e.field==='context.facts.0.value');
assert.throws(()=>draft({conversation_id:'hidden'}),/预测/);
console.log('事实类型、数值边界、图表区间、容量和编辑副本隔离通过');
