// Target revision navigation must remain bounded even on incomplete cyclic drafts.
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const {join} = require('node:path');
const vm = require('node:vm');
const window = {};
vm.runInNewContext(readFileSync(join(__dirname,
  '../src/stock_predict_mailer/control/web/modules/workflow-revision-paths.js'),'utf8'),{window});
const nodes = ['source','a','b','join','end','disabled'].map(id=>({id,data:{label:['a','b'].includes(id)?'同名':id}}));
const graph = {nodes,edges:[
  ['source','a'],['source','b'],['a','b'],['b','a'],['a','join'],['b','join'],['join','end'],
  ['source','disabled'],['disabled','end'],['source','end'],['source','end'],['a','source'],
  ['source','missing'],['b','b']
].map(([source,target])=>({source,target}))};
const original = JSON.stringify(graph);
const links = graph.edges.map((edge,index)=>[7,8,12].includes(index)?null:'plain');
const {path,names,incoming} = window.WorkflowRevisionRoutes(graph,links);
const show = steps=>Array.from(steps,step=>step.key);
assert.deepEqual(show(path('source','end')),['source','end']);
assert.deepEqual(Array.from(path('source','end')[0].choices,edge=>edge.index),[9,10,0,1]);
assert.equal(path('source','end',[10])[0].edge.index,10);
assert.equal(incoming.get('end').length,3);
assert.equal(names.get('a'),'同名 (a)');
assert.equal(names.get('b'),'同名 (b)');
assert.deepEqual(show(path('end','end')),['end']);
assert.equal(path('source','disabled').length,0);
const branch = path('source','end',[0,2,3]);
assert.deepEqual(show(branch),['source','a','b','join','end']);
assert.deepEqual(Array.from(branch[2].choices,edge=>edge.index),[5]);
assert.deepEqual(show(path('source','end',[1])),['source','b','join','end']);
assert.equal(JSON.stringify(graph),original);

// 23 hops with two parallel exits at every step yield millions of possible combinations.
const chain = {nodes:[],edges:[]};
for (let i=0;i<24;i++) {
  chain.nodes.push({id:String(i),data:{}});
  if (i) for (let j=0;j<2;j++) chain.edges.push({source:String(i-1),target:String(i)});
}
const dense = window.WorkflowRevisionRoutes(chain,chain.edges.map(()=>'classifier'));
const result = dense.path('0','23',Array.from({length:23},(_,i)=>2*i+1));
assert.equal(result.length,24);
result.slice(0,-1).forEach(({edge,choices},i)=>{
  assert.equal(edge.index,2*i+1);
  assert.equal(choices.length,2);
});
console.log('Revision paths passed: shortest, parallel, duplicate labels, blocked links, cycles and 23 forks.');
