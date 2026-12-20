// Verify exact edge semantics and remapping with the same modules used by the editor.
const assert=require('node:assert/strict');
const {readFileSync}=require('node:fs');
const {join}=require('node:path');
const vm=require('node:vm');
const {webcrypto:crypto}=require('node:crypto');
const window={};
for(const file of ['workflow-node-ui','workflow-node-upgrade','workflow-graph-edit']){
  const path=join(__dirname,'../src/stock_predict_mailer/control/web/modules/'+file+'.js');
  vm.runInNewContext(readFileSync(path,'utf8'),{window,crypto,structuredClone});
}
const edit=window.WorkflowGraphEdit, ui=window.WorkflowNodeUI;
const node=(id,type,config,x=10,y=5)=>({id,position:{x,y},data:{label:'同名',type,config}});
const start=node('start','input',{fields:[{name:'value',type:'number'},{name:'symbol',type:'text'}]});
{
  const upgrade=window.WorkflowNodeUpgrade;
  const cases=[{id:'notice',label:'公告',description:'原说明',match:'公告,变更'}];
  const cfg={source:'start.message',cases,fallback:true};
  const origin={version:2,nodes:[start,node('route','classifier',cfg)],edges:[{source:'start',target:'route'}]};
  const original=JSON.stringify(origin);
  const migrated=upgrade.graph(origin);
  const route=migrated.nodes[1].data.config;
  assert.equal(route.strategy,'keyword','未写策略的旧分类器不能自动改为外部模型');
  assert.deepEqual(route.cases,cases);
  const originalCase=cases[0];
  const converted=upgrade.asModelClass(originalCase);
  assert.equal(converted.description,'原说明\n参考关键词：公告,变更');
  assert.equal(converted.id,'notice');
  assert.equal(Object.hasOwn(converted,'match'),false);
  for(const match of ['阅'.repeat(240),'{{start.symbol}}','   ']){
    assert.equal(upgrade.asModelClass({...originalCase,match}).description,'原说明');
  }
  assert.equal(upgrade.asModelClass({...originalCase,...converted}).description,converted.description);
  assert.equal(upgrade.asModelClass({...originalCase,description:'很'.repeat(199)}).description,'很'.repeat(199));
  assert.equal(upgrade.needsUpgrade(migrated),false);
  assert.equal(JSON.stringify(origin),original);
  assert.equal(ui.defaults('classifier').strategy,'model');
  for(const strategy of ['keyword','model']){
    const declared={...origin,nodes:[start,node('route','classifier',{...cfg,strategy})]};
    assert.equal(upgrade.needsUpgrade(declared),false);
  }
}
const end=node('end','output',{format:'json',fields:[{name:'ticker',type:'text',required:true},{name:'score',type:'number'}]},501);
const old={id:'a',source:'start',target:'end',output:'value',input:'ticker'};
{
  const types=ui.groups.flatMap(([, ,group])=>group.map(([key])=>key));
  const both=['input','knowledge','analysis','delivery','tool'];
  const registry=Object.fromEntries(types.map(key=>[key,{variables:both.includes(key)||ui.variableTypes.includes(key)}]));
  registry.retired={variables:true};
  const choices=(entry,options=registry)=>Array.from(window.WorkflowNodeUpgrade.legacyChoices(
    {nodes:[entry,node('custom','custom',{})],edges:[]},options));
  const variable=choices(start), prediction=choices(node('entry','input',{}));
  assert.equal(variable.length,24);assert.equal(prediction.length,11);
  assert.deepEqual(variable.filter(key=>prediction.includes(key)).sort(),both.slice(1).sort());
  assert.ok(variable.includes('trained_prediction')&&variable.includes('template')&&!variable.includes('forecast'));
  assert.ok(prediction.includes('validation')&&!prediction.includes('trained_prediction'));
  assert.ok(!variable.includes('input')&&!prediction.includes('input')&&!variable.includes('retired'));
  for(const trigger of ['webhook','schedule','integration']){
    const automated=choices(node('entry','input',{fields:[],[trigger]:{}}));
    assert.ok(!automated.includes('answer'));
    assert.deepEqual(automated,variable.filter(key=>key!=='answer'));
  }
  assert.deepEqual(choices(start,null),[]);
  assert.deepEqual(choices(start,Object.create(registry)),[]);
}
{
  const {editorGraph}=window.WorkflowNodeUpgrade;
  const graph={nodes:[start,node('prior','template',{template:'safe'})],edges:[]};
  const prior={legacy:{type:'trained',config:{lookback:0}},modelVersion:'old',type:'model',config:{model:'blocked'}};
  const item={graph,legacy_nodes:{prior,removed:prior}};
  const snapshot=JSON.stringify(item);
  const result=editorGraph(item);
  assert.equal(result.nodes.length,2);
  const data=result.nodes[1].data;
  assert.equal(data.type,'template');assert.equal(data.config.template,'safe');
  assert.equal(data.modelVersion,'old');assert.equal(data.legacy.config.lookback,0);
  data.legacy.config.lookback=10;
  assert.equal(JSON.stringify(item),snapshot);
  assert.equal(editorGraph({graph}),graph);
}
assert.equal(ui.edgeField(start,old),'message');
assert.equal(edit.wireField(start,'value','score'),'value');
assert.equal(edit.wireField(start,'value','ticker',old),undefined);
assert.equal(edit.wireField(start,'value','value'),undefined);
assert.equal(edit.wireField(start,'message','ticker'),undefined);
assert.equal(edit.wireField(start,'value','score',{...old,input:'score',field:'value'}),'value');
assert.equal(edit.valid(start,end,{...old,field:'value'}),false);
assert.equal(edit.valid(start,end,old),true);
assert.equal(edit.valid(start,end,{...old,input:'score',field:'value'}),true);
assert.equal(edit.valid(start,end,{...old,output:'symbol',input:'score',field:'value'}),false);
const approval=node('review','human',{fields:[{name:'remark',type:'text'}],actions:[{id:'ok'}]});
assert.equal(edit.valid(approval,end,{output:'timeout',field:'remark',input:'ticker'}),false);
assert.equal(edit.valid(approval,end,{output:'ok',field:'remark',input:'ticker'}),true);
const portEdge={...old,output:'symbol'};
const middle=node('middle','template',ui.defaults('template'),251);
const plans=edit.insertions(start,middle,end,portEdge);
assert.equal(plans.length,1);
const inserted=edit.insert({nodes:[start,end],edges:[portEdge]},portEdge,middle,plans[0]);
assert.equal(inserted.edges[0].target,'middle');
assert.equal(inserted.edges[0].input,undefined);
assert.equal(inserted.edges[0].field,undefined);
assert.equal(inserted.nodes.at(-1).data.config.bindings[0].source,'start.symbol');
assert.equal(inserted.edges[1].input,'ticker');
assert.equal(inserted.edges[1].source,'middle');
assert.equal(inserted.edges[1].target,'end');
assert.equal(middle.data.config.bindings[0].source,'');
assert.equal(edit.insertions(start,middle,end,{...old,input:'score',field:'value'}).length,0);
const fork=node('fork','branch',{cases:[{id:'up'},{id:'down'}],fallback:true});
assert.deepEqual(Array.from(edit.insertions(start,fork,end,{...old,input:'value'}),x=>x.output),['up','down','default']);
const model=node('model','llm',{messages:[{role:'user',content:'{{middle.output}} {{start.symbol}}'},
  {role:'user',content:'{{ vars["middle.value"] }}',mode:'jinja2'}]},450);
const copied=node('copy','output',{fields:[{name:'sale',source:'model.value'},{name:'market',template:'{{middle.value}}'}]},680);
const graph={nodes:[start,middle,model,copied],edges:[{...old,target:'middle'},{id:'e1',source:'middle',target:'model'},
  {id:'e2',source:'model',target:'copy',condition:'always'}]};
const snapshot=JSON.stringify(graph);
const bundle=edit.duplicate(graph,['middle','model','copy'],{x:50,y:100});
assert.equal(bundle.nodes.length,3);assert.equal(bundle.edges.length,2);
const [a,b,c]=bundle.nodes;
assert.equal(b.data.config.messages[0].content,'{{'+a.id+'.output}} {{start.symbol}}');
assert.equal(b.data.config.messages[1].content,'{{ vars["'+a.id+'.value"] }}');
assert.equal(c.data.config.fields[0].source,b.id+'.value');
assert.equal(c.data.config.fields[1].template,'{{'+a.id+'.value}}');
assert.equal(a.position.x,50);assert.equal(c.position.x,479);
assert.equal(bundle.edges[0].source,a.id);assert.notEqual(bundle.edges[0].id,'e1');
assert.equal(bundle.edges[1].target,c.id);
assert.equal(JSON.stringify(graph),snapshot);
assert.throws(()=>edit.duplicate(graph,['start','middle']),/入口/);
for(const [kind,keys] of Object.entries({industry:['target','period','classification','samples'],
    market_breadth:['universe','previous','session','basis','quotes']})){
  const scalar=node('legacy','code',{source:'start.symbol',expression:'value',value_type:'text'});
  const metrics=node('metrics',kind,Object.fromEntries(keys.map(k=>[k,'legacy.value'])));
  const basis={version:2,nodes:[start,scalar,metrics],edges:[]};
  const fixed=window.WorkflowNodeUpgrade.graph(basis);
  for(const key of keys)assert.equal(fixed.nodes[2].data.config[key],'legacy.result');
  assert.equal(basis.nodes[2].data.config[keys[0]],'legacy.value');
}
for(const [query,type] of [['if','branch'],['行业','industry'],['market_breadth','market_breadth'],['检索','knowledge'],['大语言模型','llm']]){
  assert.ok(edit.matches(query,type,ui.label(type),{}));
}
assert.equal(edit.matches('industry','branch',ui.label('branch'),{}),false);
assert.equal(edit.literalIssue({fields:[{default:{environment:'test',headers:{score:1},token_count:9,score:0}}]}),'');
for(const item of [{default:{headers:{Authorization:'private'}}},{defaultRaw:'{"x-api-key":"private"'},
  {defaultRaw:'{"api\\u005fkey":"private"}'},{default:['Bearer private']},{name:'access_token',default:'private'}])
  assert.equal(edit.literalIssue({fields:[item]}),'fields.0.default');
assert.equal(edit.literalIssue({fields:[{defaultRaw:'{"environment":'}]}),'');
const selected=[{x:0,y:50,width:210,height:72},{x:340,y:60,width:208,height:356}];
const occupied=[...selected,{x:340,y:454,width:208,height:136}];
assert.deepEqual({...edit.copyOrigin(selected,selected)},{x:0,y:448});
assert.deepEqual({...edit.copyOrigin(selected,occupied,{x:0,y:130})},{x:0,y:612});
assert.deepEqual({...edit.copyOrigin(selected,occupied,{x:710,y:130})},{x:710,y:130});
assert.equal(edit.copyOrigin(selected,[{x:0,y:19950,width:210,height:90}],{x:0,y:19950}).y,19846);
console.log('端口语义、插入、复制和行业与市场旧图映射通过');
