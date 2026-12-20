// 分支汇合取最长路径，同一列按原顺序摆放，位置计算不改写输入图。
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const {join} = require('node:path');
const vm = require('node:vm');
const window = {};
vm.runInNewContext(readFileSync(join(__dirname,
  '../src/stock_predict_mailer/control/web/modules/workflow-canvas-ui.js'),'utf8'),{window});
const {layout} = window.WorkflowCanvasUI;
const nodes=['end','start','first','second','other','branch'].map(id=>({id,position:{x:4,y:5},data:{label:'同名'}}));
const edges=[['start','first'],['start','second'],['start','second'],['first','branch'],['branch','end'],['second','end']]
  .map(([source,target])=>({source,target}));
const before=JSON.stringify({nodes,edges});
const measure=id=>({width:id==='first'?430:220,height:id==='first'?380:130});
const arranged=layout({nodes,edges},measure);
const position=id=>arranged.find(node=>node.id===id).position;
assert.equal(JSON.stringify({nodes,edges}),before);
assert.equal(JSON.stringify(arranged.map(node=>node.id)),JSON.stringify(nodes.map(node=>node.id)));
assert.equal(position('second').x,position('first').x);
assert.ok(position('second').y>position('first').y+380);
assert.ok(position('branch').x>position('first').x+430);
assert.ok(position('end').x>position('branch').x+220);
assert.equal(position('start').x,position('other').x);
assert.equal(JSON.stringify(layout({nodes:arranged,edges},measure)),JSON.stringify(arranged));
for(const source of ['end','start','missing']){
  assert.equal(layout({nodes,edges:[...edges,{source,target:'start'}]},measure),null);
}
assert.equal(layout({nodes:[...nodes,nodes[0]],edges},measure),null);
const {initialLayout}=window.WorkflowCanvasUI;
const stacked={nodes:nodes.map(n=>({...n,position:{x:60,y:80}})),edges};
const raw=JSON.stringify(stacked), view=initialLayout(stacked);
assert.equal(JSON.stringify(stacked),raw);
assert.strictEqual(initialLayout(view),view);
assert.equal(new Set(view.nodes.map(n=>JSON.stringify(n.position))).size,nodes.length);
assert.deepEqual(view.edges,edges);
const cycle=initialLayout({...stacked,edges:[...edges,{source:'end',target:'start'}]});
assert.equal(cycle.edges.length,edges.length+1);
assert.equal(new Set(cycle.nodes.map(n=>JSON.stringify(n.position))).size,nodes.length);
console.log('画布排布与无效草稿保护通过');
