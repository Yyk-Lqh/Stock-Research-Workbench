// Pure comparison of the saved graph, current canvas and pending form values.
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const {join} = require('node:path');
const vm = require('node:vm');
const source = join(__dirname,'../src/stock_predict_mailer/control/web/modules/workflow-binding-preview.js');
const window = {};
vm.runInNewContext(readFileSync(source,'utf8'),{window});
const {compare} = window.WorkflowBindingPreview;
const node = (id,type,config,enabled=true)=>({id,data:{type,config,enabled,label:id}});
const saved = {nodes:[
  node('reader','retrieval',{binding:'a:old'}),
  node('model','analysis',{tools:['a:old','b:next','c:kept'],disabled_tools:['b:next']}),
  node('gone','tool',{binding:'stock:daily_bars'}),
  node('off','tool',{binding:'a:hidden'},false)
]};
const current = {nodes:[
  node('reader','retrieval',{binding:'a:old'}),
  node('model','analysis',{tools:['a:old','b:next','c:kept']}),
  node('temporary','tool',{binding:'x:new'}),
  node('invalid','tool',{binding:'INVALID SECRET'}),
  node('render','report',{binding:'a:hidden'})
]};
const edits = new Map([
  ['reader',{binding:'b:next',detail:'SECRET'}],
  ['model',{config:{tools:['a:old','b:next','c:kept','c:kept'],disabled_tools:['a:old'],instruction:'SECRET'}}],
  ['temporary',{config:{binding:'',arguments:{token:'SECRET'}}}],
  ['gone',{config:{binding:'z:orphan'}}]
]);
const snapshot = ()=>JSON.stringify([saved,current,[...edits]]);
const initial = snapshot();
const rows = compare(saved,current,edits);
assert.equal(snapshot(),initial);
assert(!JSON.stringify(rows).includes('SECRET'));
assert.deepEqual(Array.from(rows, row=>[row.id,row.binding,row.change,Array.from(row.states,Number).join('')]),[
  ['reader','a:old','解除','110'],['reader','b:next','新增','001'],
  ['model','a:old','解除','110'],['model','c:kept','保留','111'],['model','b:next','新增','011'],
  ['temporary','x:new','仅画布','010'],['gone','stock:daily_bars','解除','100']
]);
assert.equal(compare(saved,saved,new Map([['reader',{enabled:false}]]))[0].change,'解除');
console.log('Binding preview passed: saved, canvas, pending, deleted, disabled, deduplicated and private fields.');
