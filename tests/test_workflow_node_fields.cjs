// 在 Node 中核对变量候选、端口、草稿影响和预览。无需浏览器或模型服务。
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const {join} = require('node:path');
const vm = require('node:vm');
const window = {};
class Element {
  constructor(tagName){this.tagName=tagName;this.dataset={};this.children=[];}
  append(...children){
    for(const child of children)if(typeof child==='object')child.parentElement=this;
    this.children.push(...children);
  }
  setAttribute(key,value){this[key]=value;}
  addEventListener(){}
}
const document={createElement:tag=>new Element(tag),createTextNode:value=>value};
const text=(host,tag,caption)=>{
  const field=new Element(tag);field.textContent=caption;host.append(field);
  return field;
};
class Option {
  constructor(label,value){this.label=label;this.value=value;}
}
const source = join(__dirname,'../src/stock_predict_mailer/control/web/modules/workflow-node-ui.js');
vm.runInNewContext(readFileSync(source,'utf8'),{window,TextEncoder,document,Option,text});
const ui = window.WorkflowNodeUI;
const node = (id,type,config,label=id) => ({id,data:{label,type,config}});
const wire = (source,target,output='value',input='value') => ({source,target,output,input});
const ports = (type,cfg) => Array.from(ui.inputPorts(node('item',type,cfg),true),port=>port.id);
// A result key called "selected" is not a routing event. Keep explicit parents
// and port choices separate, especially on parallel paths to the same join.
const routed=(type,config,output,branch,summary,parents)=>ui.edgeUsed(
  node('source',type,config),output,{branch,output:summary},parents);
assert.equal(routed('template',{},'value',null,{selected:'other'},['source']),true);
assert.equal(routed('template',{},'value',null,null,['other']),false);
assert.equal(routed('template',{},'value',null,null,[]),false);
assert.equal(routed('template',{},'value'),true);
const branches={cases:[{id:'a'},{id:'b'}],fallback:true};
assert.equal(routed('branch',branches,'b',['a'],{selected:'b'}),false);
assert.equal(routed('classifier',branches,'b',null,{selected:'a'}),false);
assert.equal(routed('classifier',branches,'default',['default']),true);
const formActions={actions:[{id:'ok'},{id:'reject'}],fields:[{name:'note'}]};
assert.equal(routed('human',formActions,'note',['ok']),true);
assert.equal(routed('human',formActions,'reject',['ok']),false);
assert.equal(routed('human',formActions,'note',['timeout']),false);
assert.equal(routed('human',formActions,'timeout',['timeout']),true);
for(const [type,port] of [['llm','_llm_error'],['analysis','_agent_error']]){
  const cfg={fields:[{name:'error',type:'text'}],on_error:{mode:'branch'}};
  assert.equal(routed(type,cfg,'error',['value']),true);
  assert.equal(routed(type,cfg,port,['value']),false);
  assert.equal(routed(type,cfg,port,[port]),true);
  assert.equal(routed(type,cfg,'error',[port]),false);
}
for(const type of ['http','code','tool']){
  const cfg={on_error:{mode:'branch'}};
  assert.equal(routed(type,cfg,'value',['error']),false);
  assert.equal(routed(type,cfg,'error',['error']),true);
  assert.equal(routed(type,cfg,'other',['value']),true);
}
for(const [config,expected] of [[{},'预测数据'],[{fields:[]},'message'],[{fields:[],webhook:{}},'Webhook']]){
  const entry=node('start','input',config);
  assert.ok(ui.summary(entry,{nodes:[entry]}).join(' ').includes(expected),expected+' 入口摘要与流程不符');
}
assert.deepEqual(ports('tool',{arguments:{}}),['value']);
assert.deepEqual(ports('tool',{bindings:[]}),['value']);
assert.deepEqual(ports('tool',{binding:'local:test'}),['value','source']);
for(const mode of ['groups','exclusive','list']){
  const input=ui.inputPorts(node('a','aggregate',{mode}),true).find(port=>port.id==='sources');
  assert.equal(input.required,mode!=='groups');
}

const sourcePort=(kind,cfg)=>ui.inputPorts(node('a',kind,cfg),true)[1];
assert.equal(sourcePort('assign',{assignments:[{operation:'set',value:0,value_type:'number'}]}).required,false);
assert.equal(sourcePort('assign',{assignments:[{operation:'append',value_type:'list'}]}).required,true);
assert.equal(sourcePort('list',{source:'a.items'}).required,false);
assert.equal(sourcePort('aggregate',{mode:'exclusive',sources:['a.score']}).required,false);
assert.equal(sourcePort('document',{source:'a.notes',source_mode:'variable'}).label,'仅依赖');
const collector=node('a','aggregate',{mode:'exclusive',sources:['up.old'],value_type:'number'});
const graphWithWire={nodes:[collector,node('up','input',{})],edges:[wire('up','a','score','sources')]};
assert.deepEqual([...ui.dataCard(collector,graphWithWire)],['互斥 · 数值 · 1 条连线','up.score']);
const candidates=['first.score','second.score','last.score'];
const mergeNode=node('join','aggregate',{...collector.data.config,sources:candidates});
const onlyLast={mode:'exclusive',sources:candidates.map((source,i)=>({source,status:i===2?'hit':'omitted'}))};
assert.deepEqual([...ui.dataCard(mergeNode,graphWithWire,onlyLast)],['互斥 · 数值 · 3 个来源','命中 · last.score']);
assert.deepEqual([...ui.dataCard(mergeNode,graphWithWire,{})],['互斥 · 数值 · 3 个来源','未记录命中来源']);
assert.deepEqual([...ui.dataCard(mergeNode,graphWithWire)],['互斥 · 数值 · 3 个来源',...candidates]);
const emptyList=node('all','aggregate',{mode:'list',sources:candidates});
const emptyRows={sources:candidates.map((source,i)=>({source,status:['null','omitted','inactive'][i]}))};
assert.deepEqual([...ui.dataCard(emptyList,graphWithWire,emptyRows)],['列表 · 3 个来源','本轮未命中']);
const objectNode=node('map','aggregate',{mode:'object',entries:[{name:'score',source:'up.score'}]});
assert.deepEqual([...ui.dataCard(objectNode,graphWithWire,{sources:[{name:'score',source:'up.score',status:'hit'}]})],
  ['对象 · 1 个来源','命中 · score ← up.score']);
const groupedNode=node('pair','aggregate',{mode:'groups',groups:[{name:'key',type:'text',sources:['a.t','b.t']}]});
assert.deepEqual([...ui.dataCard(groupedNode,graphWithWire,{selected:{key:'b.t'}})],['命中 · key ← b.t']);
const reviewer=node('review','human',{actions:[{id:'allow',label:'接受'}],fields:[{name:'comment',type:'text'}]});
const first=node('left','llm',{format:'text'},'研究'), second=node('right','llm',{format:'text'},'研究');
const result=node('result','output',{fields:[]});
const graph={nodes:[first,second,reviewer,result],edges:[wire('review','result','timeout'),wire('left','result'),wire('right','result')]};
const choices=()=>ui.upstream(graph,'result');
const ids=()=>Array.from(choices(),item=>item.ref);
assert(!ids().includes('review.comment'));
assert(ids().includes('review.__action_id'));
const a=choices().find(item=>item.ref==='left.text'), b=choices().find(item=>item.ref==='right.text');
assert.notEqual(a.label,b.label);
assert(a.label.includes('left') && b.label.includes('right'));
graph.edges[0].output='allow';
assert(ids().includes('review.comment'));
graph.edges.push(wire('review','result','timeout'));
assert(ids().includes('review.comment'));

// 命名字段与模型内置端口重名时，变量选择器展示后端分配的端口。
const aliased=node('typed','llm',{format:'json',schema:{type:'object'},on_error:{mode:'branch'},
  fields:[{name:'text',type:'number'},{name:'structured',type:'boolean'},{name:'error',type:'text'}]});
const namedOutputs=ui.outputs(aliased,true);
assert.equal(namedOutputs.text,'number');
assert.equal(namedOutputs._llm_text,'text');
assert.equal(namedOutputs.structured,'boolean');
assert.equal(namedOutputs._llm_structured,'object');
const branch={nodes:[aliased,result],edges:[wire('typed','result','_llm_error')]};
assert.deepEqual(Array.from(ui.upstream(branch,'result'),item=>item.ref),['typed._llm_error']);
branch.edges[0].output='value';
assert(ui.upstream(branch,'result').some(item=>item.ref==='typed.error'));
assert(!ui.upstream(branch,'result').some(item=>item.ref==='typed._llm_error'));

// 同一节点的命名值在本分支、互斥合流和并行汇合处有不同的可用范围。
const origin=node('origin','input',{fields:[{name:'flag',type:'boolean',required:false,default:false}]});
const fork=node('fork','branch',{cases:[{id:'buy',label:'行情'}],fallback:true});
const both=node('both','aggregate',{mode:'exclusive',value_type:'text'});
const scopedGraph={nodes:[origin,fork,first,second,both,result,node('orphan','template',{})],
  edges:[wire('origin','fork'),wire('fork','left','buy'),wire('fork','right','default'),
    wire('left','both'),wire('right','both'),wire('both','result'),wire('orphan','result')]};
const scoped=(ref,target='result')=>ui.upstream(scopedGraph,target).find(item=>item.ref===ref);
assert.equal(scoped('orphan.value'),undefined);
assert.equal(scoped('right.text','left'),undefined);
assert.equal(scoped('left.text','both').partial,true);
assert.equal(scoped('left.text').partial,true);
assert.equal(scoped('left.text').when,'行情');
assert.equal(scoped('both.value').partial,false);
assert.equal(scoped('fork.label').partial,false);
assert.equal(scoped('origin.flag').hasDefault,true);
assert(!scoped('origin.flag').label.includes('false'));
assert.equal(scoped('origin.flag').optional,true);
scopedGraph.edges.push(wire('origin','result'));
assert.equal(scoped('fork.label').partial,false); // 与无条件路径并行，两个出口均覆盖
scopedGraph.edges.pop();
scopedGraph.edges.splice(4,1);
assert.equal(scoped('left.text').partial,false);
assert.equal(scoped('right.text'),undefined);
scopedGraph.edges.push(wire('origin','result'));
assert.equal(scoped('left.text').partial,true);
assert.equal(scoped('fork.label').partial,true);
assert.equal(scoped('origin.message').partial,false);
assert.equal(choices().find(item=>item.ref==='review.comment').partial,true);
assert.equal(choices().find(item=>item.ref==='review.__action_id').partial,false);
branch.edges.push(wire('typed','result','_llm_error'));
assert.equal(ui.upstream(branch,'result').find(item=>item.ref==='typed.error').partial,true);
assert.equal(ui.upstream(branch,'result').find(item=>item.ref==='typed._llm_error').when,'异常');
assert.deepEqual(Array.from(ui.upstream({nodes:[origin,first,result],edges:[wire('left','result'),wire('result','left')]},'result')),[]);

for(const [type,names] of Object.entries({
  industry:['target','period','classification','samples'],
  market_breadth:['universe','previous','session','basis','quotes']
})){
  const config=Object.fromEntries(names.map(name=>[name,'entry.'+name]));
  assert.deepEqual(Array.from(ui.references(config)).sort(),Object.values(config).sort());
  for(const ref of Object.values(config)){
    const accepts=kind=>ui.acceptsReference(node('data',type,config),config,ref,kind);
    assert(accepts('text') && !accepts('number') && !accepts('object') && !accepts(undefined));
  }
}
assert.deepEqual(Array.from(ui.references({target:'service.query',source:'entry.body'})),['entry.body']);

const entry=node('entry','input',{fields:[{name:'symbol',type:'text'}]});
const model=node('main','llm',{messages:[{role:'user',content:'证券 {{entry.symbol}}'}]});
const sink=node('sink','output',{fields:[{name:'code',source:'entry.symbol',type:'text'}]});
const flow={nodes:[entry,model,sink],edges:[wire('entry','main'),wire('entry','sink','symbol','code')]};
const drafts=new Map([['main',{config:{messages:[{mode:'jinja2',content:'{{ vars["entry.topic"] }}'}]}}]]);
const original=JSON.stringify([flow,[...drafts]]);
const usage=ui.fieldUsage(flow,entry,'symbol',drafts).join('\n');
assert(usage.includes('main') && usage.includes('messages.0'));
assert(usage.includes('sink') && usage.includes('fields.0.source') && usage.includes('code'));
assert(ui.fieldUsage(flow,entry,'topic',drafts).join('').includes('main'));
assert.equal(ui.fieldUsage(flow,entry,'other',drafts).length,0);
assert.equal(JSON.stringify([flow,[...drafts]]),original);

// 预览只构造表单。没有身份、文件 API 或运行事件时也不会尝试取数或提交。
const preview=new Element('div');
const specs=[
  {name:'count',type:'number',required:true,defaultRaw:'0'},
  {name:'open',type:'boolean',prefill:true,defaultRaw:'false'},
  {name:'policy',type:'object',defaultRaw:'{}'},
  {name:'items',type:'list',defaultRaw:'[]'},
  {name:'files',type:'file_list'},
  {name:'required',type:'text',required:true},
  {name:'invalid',type:'object',defaultRaw:'{'}
];
const before=JSON.stringify(specs);
ui.runFields(preview,specs,{},{preview:'manual',showPrefill:true});
const controls=preview.children.map(row=>row.children.find(child=>child.dataset?.previewField));
assert.deepEqual(controls.map(input=>input.dataset.previewField),specs.map(spec=>spec.name));
assert(controls.every(input=>input.disabled && !input.name));
assert.deepEqual(controls.slice(0,4).map(input=>input.value),['0','false','{}','[]']);
const status=index=>preview.children[index].children.at(-1).textContent;
assert.match(status(1),/隐藏/);
assert.match(status(4),/文件/);
assert.match(status(5),/待填写/);
assert.match(status(6),/JSON/);
assert.equal(JSON.stringify(specs),before);
const scheduled=new Element('div');
ui.runFields(scheduled,[specs[5],{...specs[5],prefill:true}],{},{preview:'schedule',showPrefill:true});
assert.match(scheduled.children[0].children.at(-1).textContent,/自动入口/);
assert.match(scheduled.children[1].children.at(-1).textContent,/隐藏预填/);

const actual=specs.slice(0,4).map(({defaultRaw,...item})=>({...item,default:JSON.parse(defaultRaw)}));
const run=new Element('div');
const form=ui.runFields(run,actual,{});
assert.equal(run.children.length,3);
assert.deepEqual(JSON.parse(JSON.stringify(form.read())),{count:0,policy:{},items:[]});
const debug=ui.runFields(new Element('div'),actual.map(item=>({...item,prefill:false})),{});
assert.deepEqual(JSON.parse(JSON.stringify(debug.read())),{count:0,open:false,policy:{},items:[]});
console.log('节点端口、引用范围、字段影响与入口预览通过');
