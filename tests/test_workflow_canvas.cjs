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
const {templateLayout,edgeRouter}=window.WorkflowCanvasUI;
const item={id:'system',graph:{nodes:[0,1,2,3,3,2,1,0].map((x,i)=>({id:String(i),position:{x:36+x*248,y:i>=4?392:160}}))}};
const original=JSON.stringify(item);
assert.equal(templateLayout(item).nodes[4].position.x,36);
assert.equal(JSON.stringify(item),original);
assert.strictEqual(templateLayout({...item,id:'user-copy'}),item.graph);
item.graph.nodes[2].position.y=170;
assert.strictEqual(templateLayout(item),item.graph);
const boxes=['in','block','out'].map((id,i)=>({id,left:i*280,right:i*280+208,top:0,bottom:104}));
const route=edgeRouter(boxes);
assert.equal(route({id:'in',x:208,y:52},{id:'block',x:280,y:52}),null);
const middle=route({id:'in',x:208,y:52},{id:'out',x:560,y:52});
assert.match(middle,/^M 208 52 L 223 52 Q .* L 560 52$/);
assert.match(middle,/ (-24|128) /);
const back=route({id:'out',x:768,y:52},{id:'in',x:0,y:52});
assert.match(back,/^M 768 52 L .* Q .* L 0 52$/);
const track=d=>Number(d.match(/Q \S+ (-?\d+) \S+ \1 L \S+ \1 /)[1]);
assert.deepEqual([track(middle),track(back)].sort((a,b)=>a-b),[-24,128]);
console.log('模板布局、旧版坐标及连线路径隔离通过');
