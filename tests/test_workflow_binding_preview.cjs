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
const first='a'.repeat(64), second='a'.repeat(63)+'b';
const version=hash=>({binding:'a:old',contracts:{'a:old':hash}});
const pinned=hash=>({nodes:[node('reader','tool',version(hash))]});
const delta=(live,edit,workspace)=>compare(pinned(first),pinned(live),new Map(edit?[['reader',edit]]:[]),
  [{node:'reader',kind:'mcp',binding:'a:old',current_contract:workspace}])[0];
const blocked=[{node:'reader',binding:'a:old',status:'blocked'}];
assert.equal(compare(pinned(first),pinned(first),new Map(),blocked)[0].change,'依赖受阻');
assert.equal(compare(pinned(first),pinned(first),new Map([['reader',{enabled:false}]]),blocked)[0].change,'解除');
assert.equal(delta(first,null,second).change,'契约失配');
assert.equal(delta(first,null,first).change,'保留');
assert.equal(delta(second,null,second).change,'契约变更');
assert.equal(delta(second,{config:version(first)}).change,'契约变更');
assert.equal(delta(first,{config:{binding:'a:old'}}).pins[2],'');
assert.equal(delta(first,{contracts:version(second).contracts}).change,'契约变更');
assert(!JSON.stringify(delta('SECRET',version('SECRET'),'SECRET')).includes('SECRET'));
const {replacement}=window.WorkflowBindingPreview;
const agent={type:'analysis',config:{tools:['a:old','b:next'],contracts:{'a:old':first,'b:next':second}}};
assert.deepEqual(replacement(agent,'a:old','a:old').tools,agent.config.tools);
assert.equal(replacement(agent,'a:old','b:next'),null);
assert.equal(replacement({...agent,enabled:false},'a:old','a:old'),null);
assert.equal(replacement(saved.nodes[0].data,'a:old','a:old'),null);
assert.equal(replacement(pinned(first).nodes[0].data,'a:old','a:old').contracts['a:old'],first);
const {request}=window.WorkflowBindingPreview;
const view={graph:saved,definition:{id:'flow',revision:first,description:'SECRET'},edits};
assert.equal(JSON.stringify(request(view,false)),JSON.stringify({graph:saved}));
assert.equal(JSON.stringify(request(view,true)),JSON.stringify({graph:saved,rebind:true,baseline:{id:'flow',revision:first}}));
assert.equal(request({graph:saved},true).baseline,undefined);
assert.equal(request({...view,definition:{...view.definition,builtin:true}},true).baseline,undefined);
console.log('Binding preview passed: saved, canvas, pending, deleted, disabled, deduplicated and private fields.');
