/* gstack /browse。真实页面配置转换节点，仅在隔离的合成会话中运行。 */
(() => {
  if(location.origin!=='http://127.0.0.1:20433')throw Error('仅供本机转换节点验收');
  const marker='workflow-transform-roundtrip', saved=JSON.parse(sessionStorage.getItem(marker)||'null');
  const qa=window.workflowNodeTransformQA={stage:'starting',checks:saved?.checks||[],runs:saved?.runs||[],previews:saved?.previews||[]};
  const title='本轮筛选与会话累计';
  const labels={start:'输入评分',filter:'保留非负项',calc:'计算首项',render:'生成摘要',write:'更新本轮与会话',merge:'按类型汇合',out:'返回筛选结果'};
  const keys=Object.keys(labels);
  const assert=(value,why)=>{if(!value)throw Error(why);};
  const check=(value,why)=>{assert(value,why);qa.checks.push(why);};
  const eq=(a,b)=>a===b||!!a&&!!b&&typeof a==='object'&&typeof b==='object'&&Array.isArray(a)===Array.isArray(b)&&
    Object.keys(a).length===Object.keys(b).length&&Object.keys(a).every(k=>Object.hasOwn(b,k)&&eq(a[k],b[k]));
  const one=(selector,host=document)=>host.querySelector(selector);
  const all=(selector,host=document)=>[...host.querySelectorAll(selector)];
  const panel=()=>$('desktop-node-config'), runtime=()=>$('desktop-node-runtime'), canvas=()=>$('desktop-workflow-canvas');
  const control=(label,host=panel())=>one('[aria-label="'+label+'"]',host);
  const button=(host,label)=>all('button',host).find(el=>el.textContent.trim()===label&&el.checkVisibility()&&!el.disabled);
  const card=id=>one('[data-workflow-node="'+id+'"]',canvas());
  const snap=()=>DesktopWorkbench.canvasSnapshot(), graph=()=>snap().graph;
  const config=(id,doc=graph())=>doc.nodes.find(item=>item.id===id).data.config;
  const item=()=>all('.wfcat-card').find(row=>one('h3',row)?.textContent===title&&row.checkVisibility());
  const chat=id=>$('workflow-chat-'+id);
  const get=endpoint=>api(endpoint,'GET',undefined,undefined,{...AnalysisMode.capture(),mode:'professional'});
  const path=flow=>'workflows/definitions/'+flow.id+'/runs';
  const history=async flow=>(await get(path(flow))).items;
  const events=async id=>(await get('tasks/'+id+'/events?after=0')).events;
  async function wait(get,why){
    for(let i=0;i<285;i++){
      const value=get();if(value)return value;
      await new Promise(resolve=>setTimeout(resolve,60));
    }
    throw Error(why);
  }
  async function shot(name){
    qa.stage=name;
    await wait(()=>window.workflowNodeTransformContinue===name,'等待截图超时 '+name);
  }
  function reveal(el){
    assert(el,'缺少控件');
    for(let box=el.parentElement.closest('details');box;box=box.parentElement.closest('details'))
      if(!box.open)one('summary',box).click();
    el.scrollIntoView({block:'nearest',behavior:'instant'});
    assert(el.checkVisibility()&&!el.disabled,'控件不可用 '+(el.ariaLabel||el.textContent));
    return el;
  }
  function press(host,label){
    const el=button(host,label);
    assert(el,'找不到按钮 '+label);reveal(el).click();
  }
  function set(el,value){
    reveal(el);el.value=value;
    assert(el.value===value,'控件拒绝输入 '+value);
    el.dispatchEvent(new Event('input',{bubbles:true}));
    if(el.tagName==='SELECT')el.dispatchEvent(new Event('change',{bubbles:true}));
  }
  function toggle(el,checked){
    if(reveal(el).checked!==checked)el.click();
    assert(el.checked===checked,'复选框未切换 '+el.ariaLabel);
  }
  async function directory(){
    $('workflow-canvas-nav').click();
    await wait(()=>$('wfcat-new')?.checkVisibility(),'无法打开目录');
  }
  async function edit(id){
    const surface=one('[data-workflow-surface=edit]');
    if(surface.ariaPressed!=='true')surface.click();
    card(id).click();$('workflow-node-config-tab').click();
    await wait(()=>$('desktop-workflow-inspector').dataset.node===id&&panel().checkVisibility(),'无法配置 '+labels[id]);
  }
  const controlKey=(key,root=panel())=>one('[data-config-key="'+key+'"]',root);
  const field=(label,root=panel())=>all('label',root).find(box=>[...box.childNodes].some(node=>
    node.nodeType===Node.TEXT_NODE&&node.textContent.trim()===label))?.querySelector('input,select,textarea');
  const apply=()=>press(panel(),'保存节点');
  const rowControls=()=>all('.workflow-data-rule',panel());
  const named=(name,type,source,fallback)=>({name,type,required:fallback===undefined,
    ...(source?{source}:{}),...(fallback===undefined?{}:{default:fallback})});
  const outputs=[named('selected','list','filter.result'),named('head','number','filter.first_record',-17),
    named('tail','number','filter.last_record',-19),named('previous','boolean','start.last'),
    named('updated','object','merge.value')];
  const pipeline={item_type:'number',filter:{field:'value',operator:'ge',value:0},
    sort:{field:'value',order:'asc'},selection:{mode:'top',count:3}};
  const program=['def main(numbers: list) -> dict:','    first = numbers[0] if numbers else 0',
    '    positive = first > 0','    return {','        "leading": first,','        "positive": positive,',
    '        "retained": numbers','    }'].join('\n');
  const returns=[named('leading','number'),named('positive','boolean'),named('retained','list')];
  const inputPins=[{name:'numbers',source:'filter.result'}];
  const templatePins=[{name:'kept',source:'calc.retained'},{name:'flag',source:'calc.positive'}];
  const direct='{{ vars["start.message"] }}';
  const template=direct+' · {{ vars["start.message"] | e }}\n'+
    '{% if kept %}{% for n in kept %}[{{ n }}]{% endfor %}{% else %}无匹配{% endif %} {{ flag | workflow_json }}';
  const writes=[
    {scope:'conversation',name:'queue',value_type:'list',operation:'append',source:'calc.retained'},
    {scope:'conversation',name:'last',value_type:'boolean',operation:'overwrite',source:'calc.positive'},
    {scope:'run',name:'latest',value_type:'number',operation:'overwrite',source:'calc.leading'}
  ];
  const groups=[
    {name:'history',type:'list',sources:['write.queue']},
    {name:'signal',type:'boolean',sources:['write.last']},
    {name:'score',type:'number',sources:['write.latest']},
    {name:'note',type:'text',sources:['render.output']}
  ];
  function configured(doc){
    return eq(config('filter',doc),{source:'start.scores',pipeline})&&
      eq(config('calc',doc),{bindings:inputPins,program,fields:returns})&&
      eq(config('render',doc),{bindings:templatePins,mode:'jinja2',template})&&
      eq(config('write',doc).assignments,writes)&&eq(config('merge',doc),{mode:'groups',groups})&&
      eq(config('out',doc).fields,outputs)&&doc.edges.length===keys.length-1&&keys.slice(1).every((to,i)=>
        doc.edges.some(e=>e.source===keys[i]&&e.target===to));
  }
  async function seed(){
    await directory();$('wfcat-new').click();
    await wait(()=>$('desktop-workflow-save')?.checkVisibility(),'新建流程没有打开');
    const node=(id,type,x,y,config=WorkflowNodeUI.defaults(type))=>({id,position:{x,y},data:{type,label:labels[id],config}});
    const fixture={version:2,mode:'custom',nodes:[
      node('start','input',20,100,{fields:[named('scores','list'),{name:'reserve',type:'number',required:false}],session_variables:[
        {name:'queue',type:'list',default:[99]},{name:'last',type:'boolean',default:true}]}),
      node('filter','list',315,100),node('calc','code',610,100),node('render','template',905,100),
      node('write','assign',1200,100),node('merge','aggregate',1495,100),
      node('out','output',1790,100,{format:'json',fields:outputs})
    ],edges:keys.slice(1).map((target,i)=>({source:keys[i],target}))};
    const transfer=new DataTransfer(), file=$('desktop-workflow-file');
    transfer.items.add(new File([JSON.stringify(fixture)],title+'.json',{type:'application/json'}));
    file.files=transfer.files;file.dispatchEvent(new Event('change',{bubbles:true}));
    await wait(()=>card('out')?.checkVisibility(),'转换流程导入失败');
    if(!$('workflow-node-library').hidden)$('workflow-library-toggle').click();
    DesktopWorkbench.fitCanvas();
  }
  function pick(anchor,ref,blocked){
    reveal(anchor).click();
    const popup=one('.workflow-knowledge-popup:popover-open');
    assert(popup,'未打开变量选择器 '+ref);
    const option=value=>one('[data-ref="'+value+'"]',popup);
    assert(!blocked||!option(blocked),'不兼容的来源可选 '+blocked);
    assert(option(ref),'找不到来源 '+ref);
    reveal(option(ref)).click();
  }
  async function listEditor(){
    await edit('filter');
    set(control('上游列表'),'start.scores');set(controlKey('pipeline.item_type'),'number');
    toggle(control('过滤条件'),true);set(controlKey('pipeline.filter.operator'),'ge');
    set(controlKey('pipeline.filter.value'),'0');
    toggle(control('排序'),true);reveal(one('[data-list-order=asc]',panel())).click();
    toggle(control('取前 N 项'),true);set(field('项数'),'3');
    apply();
    check(eq(config('filter'),{source:'start.scores',pipeline}),'列表固定比较值 0、升序和取前 3 同时保存');
    reveal(one('.workflow-list-outputs summary',panel())).click();
    await shot('list-settings');
  }
  const bindingRows=()=>all('.workflow-review-row',panel()).filter(row=>control('输入变量名',row));
  function bind(pins){
    pins.forEach(({name,source},i)=>{
      if(!bindingRows()[i])reveal(control('添加输入变量')).click();
      const row=bindingRows()[i];
      set(control('输入变量名',row),name);
      pick(control('选择输入变量来源',row),source);
    });
  }
  async function codeEditor(){
    await edit('calc');
    set(controlKey('program'),program);reveal(control('从 main 同步输入变量')).click();
    check(bindingRows().length===1&&control('输入变量名').value==='numbers','从 main 签名同步唯一的列表输入');
    bind(inputPins);
    returns.forEach(({name,type},i)=>{
      const fields=()=>all('.workflow-code-field',panel());
      if(!fields()[i])reveal(control('添加代码输出变量')).click();
      set(control('代码输出变量名',fields()[i]),name);
      set(control('代码输出变量类型',fields()[i]),type);
    });
    apply();
    check(eq(config('calc'),{program,bindings:inputPins,fields:returns}),'代码绑定真实列表并声明数值、布尔、列表三种输出');
    reveal(controlKey('program'));await shot('code-settings');
    await edit('render');
    bind(templatePins);
    const area=controlKey('template');
    set(area,template.slice(direct.length));area.setSelectionRange(0,0);
    pick(control('插入上游变量'),'start.message');
    assert(area.value===template,'插入入口直接引用时改写了模板原文');
    apply();
    check(eq(config('render'),{template,mode:'jinja2',bindings:templatePins}),'模板从代码和入口分别取值并保存条件、循环和 JSON 布尔格式');
    await shot('template-settings');
  }
  async function assignmentEditor(){
    await edit('write');
    for(const [i,rule] of writes.entries()){
      reveal(control('添加赋值规则')).click();
      const row=rowControls()[i];
      set(field('赋值作用域',row),rule.scope);
      if(rule.scope==='conversation')set(field('目标会话变量',row),rule.name);
      else{
        set(field('目标变量名',row),rule.name);
        set(field('目标类型',row),rule.value_type);
      }
      const operation=field('赋值操作',row);
      assert(one('[value=append]',operation).disabled===(i!==0),'仅会话列表允许追加');
      set(operation,rule.operation);
      if(i===2){
        apply();
        const target=control('上游变量',row);
        check(document.activeElement===target&&target.getAttribute('aria-invalid')==='true'&&
          target.dataset.fieldPath==='assignments.2.source'&&!config('write').assignments.length,
          '第三条赋值缺少来源，焦点定位原行且不会部分应用');
        await shot('assignment-missing');
      }
      pick(control('搜索上游变量',row),rule.source,i===0?'calc.positive':'calc.retained');
    }
    const original=rowControls();
    reveal(control('上移第 3 条赋值规则',original[2])).click();
    check(rowControls()[1]===original[2]&&control('上游变量',original[2]).value===writes[2].source&&
      control('上游变量',original[2]).dataset.fieldPath==='assignments.1.source'&&
      control('上游变量',original[1]).dataset.fieldPath==='assignments.2.source',
      '上移保持控件与参数，诊断路径跟随新位置');
    reveal(control('下移第 2 条赋值规则',original[2])).click();
    assert(rowControls().every((row,i)=>row===original[i]),'下移后原顺序没有恢复');
    apply();
    check(eq(config('write').assignments,writes),'按序保存会话列表追加、布尔覆盖和本轮数值覆盖，来源按类型过滤');
    check(card('write').textContent.includes('本轮 1 · 会话 2')&&one('.workflow-card-inlet',card('write')).textContent.includes('仅依赖')&&
      !one('.workflow-card-inlet',card('write')).textContent.includes('*'),'已明确绑定的首条赋值只保留依赖，卡片区分本轮和会话');
    await shot('assignment-settings');
  }
  async function groupEditor(){
    await edit('merge');
    toggle(controlKey('groups'),true);
    for(const [i,spec] of groups.entries()){
      if(i)press(panel(),'添加聚合组');
      const row=rowControls()[i];
      set(field('分组输出名',row),spec.name);set(field('分组类型',row),spec.type);
      press(row,'添加分组变量');
      pick(control('搜索分组来源',row),spec.sources[0],i?'write.queue':'write.latest');
    }
    apply();
    check(eq(config('merge'),{mode:'groups',groups})&&configured(graph()),'四组来源按类型筛选，输出同时接收组对象和列表首尾项');
    await shot('group-settings');
  }
  async function validate(problem,severity='error'){
    press($('desktop-focus'),'校验流程');
    const issue=await wait(()=>one('dialog.workflow-issues[open]'),'流程校验没有返回');
    const errors=all('.desktop-flow-issue[data-severity=error]',issue);
    if(!problem){
      assert(!errors.length&&issue.textContent.includes('校验通过'),'校验失败 '+issue.textContent);
      press(issue,'关闭');return;
    }
    const action=all('.desktop-flow-issue[data-severity="'+severity+'"]',issue).find(el=>el.textContent.includes(problem));
    assert(action,'未诊断出 '+problem+' · '+issue.textContent);
    if(severity==='warning'){
      assert(!errors.length,'空首项只应警告，不应阻断正常输入');
      await shot('optional-record');
    }
    reveal(action).click();
    await wait(()=>!issue.open,'未定位到原字段');
  }
  async function invalidEditor(id,key,valid,broken,detail){
    await edit(id);
    set(controlKey(key),broken);apply();
    assert(config(id)[key]===broken,'未写入待校验配置 '+key);
    const errors=[];
    const capture=event=>errors.push(event.message);
    window.addEventListener('error',capture);
    try{await validate(detail);}finally{window.removeEventListener('error',capture);}
    const editor=controlKey(key);
    check($('desktop-workflow-inspector').dataset.node===id&&document.activeElement===editor&&
      editor.getAttribute('aria-invalid')==='true'&&editor.value===broken,labels[id]+'原文保留，校验定位到 '+key+' · '+detail);
    const selected=editor.value.slice(editor.selectionStart,editor.selectionEnd);
    check(all('.workflow-field-error,.workflow-node-feedback',panel()).filter(el=>el.checkVisibility()&&
      el.textContent.includes(detail)).length===1,'错误仅显示在定位的编辑器旁 · '+detail);
    if(id==='calc')check(selected.trim()==='positive = unknown > 0','诊断自动选中原代码第 3 行的内容');
    else{
      check(selected==='missing_flag','诊断精确选中模板未绑定变量');
      const overlay=one('.workflow-transform-highlight',editor.parentElement);
      qa.location={offset:editor.selectionStart,horizontal:editor.scrollLeft,highlight:overlay.scrollLeft,
        width:editor.clientWidth,content:editor.scrollWidth,errors};
    }
    await shot(key+'-issue');
    set(editor,valid);apply();
    check(configured(graph()),labels[id]+'修复后不丢命名字段与绑定');
  }
  async function diagnostics(){
    await invalidEditor('calc','program',program,program.replace('first > 0','unknown > 0'),'第 3 行');
    await invalidEditor('render','template',template,template.replace('flag |','missing_flag |'),'missing_flag');
    await edit('merge');
    const score=rowControls()[2];
    press(score,'添加分组变量');
    pick(all('button[aria-label="搜索分组来源"]',score)[1],'calc.leading');
    apply();
    assert(eq(config('merge').groups[2].sources,['write.latest','calc.leading']),'未写入同路冲突来源');
    await validate('同时收到多个来源');
    const row=rowControls()[2];
    check($('desktop-workflow-inspector').dataset.node==='merge'&&
      (row.getAttribute('aria-invalid')==='true'||one('[aria-invalid=true]',row)),'同一条路径存在两个数值来源时定位第三组');
    await shot('ambiguous-group');
    reveal(all('button[aria-label="移除分组变量"]',row)[1]).click();apply();
    check(configured(graph()),'移除发生冲突的第二个候选后仍保留其余三组');
    const use=ref=>{pick(control('搜索分组来源',rowControls()[2]),ref);apply();};
    use('start.reserve');
    await validate('没有必定产生的值');
    check($('desktop-workflow-inspector').dataset.node==='merge'&&
      control('分组来源',rowControls()[2]).value==='start.reserve','仅使用无默认值的可选输入时阻止空来源汇合');
    use('filter.first_record');
    await validate('filter.first_record','warning');
    check($('desktop-workflow-inspector').dataset.node==='merge'&&
      control('分组来源',rowControls()[2]).value==='filter.first_record','首项可能为空时展示来源警告并定位汇合组');
    use('write.latest');
    assert(configured(graph()),'恢复带兜底值的上游后仍有错误');
    await validate();
  }
  async function save(){
    $('desktop-workflow-save').click();
    const form=await wait(()=>one('dialog.workflow-chat-dialog[open] form'),'未打开保存流程弹窗');
    set(form.elements.name,title);press(form,'保存流程版本');
    await wait(()=>item()&&button(item(),'在对话中使用'),'未保存可运行版本');
    const {id,revision}=snap().definition;
    assert(id&&revision,'缺少版本标识');
    return {id,revision};
  }
  async function reopen(flow){
    await directory();(await wait(item,'目录缺少转换流程')).click();
    await wait(()=>card('out')?.checkVisibility()&&snap().definition?.id===flow.id,'已保存的图未打开');
    check(snap().definition.revision===flow.revision&&configured(graph()),'刷新后从目录重开同一版本，五类节点配置与绑定一致');
    await edit('calc');
    check(controlKey('program').value===program&&control('输入变量名').value==='numbers'&&
      eq(all('[aria-label="代码输出变量名"]',panel()).map(el=>el.value),returns.map(f=>f.name)),'代码编辑器和输出字段按原顺序回填');
    await edit('write');
    check(eq(rowControls().map(row=>control('上游变量',row).value),writes.map(rule=>rule.source))&&
      eq(rowControls().map(row=>field('赋值操作',row).value),writes.map(rule=>rule.operation)),'批量赋值重开后未交换目标来源或操作');
    await edit('merge');
    check(eq(rowControls().map(row=>control('分组来源',row).value),groups.map(g=>g.sources[0])),'聚合器重开仍保留四种类型的来源');
    await shot('saved-settings');
  }
  const rounds=[
    {message:'重复值 <em>A</em> & B',scores:[6,0,-2,2,0,7],selected:[0,0,2],before:true,history:[99,0,0,2],version:1},
    {message:'全部滤除',scores:[-2,-3],selected:[],before:false,history:[99,0,0,2],version:2},
    {message:'正数与重复项',scores:[5,4,4],selected:[4,4,5],before:false,history:[99,0,0,2,4,4,5],version:3},
    {message:'混合类型',scores:[3,false,8],failure:true},
    {message:'空列表',scores:[],selected:[],before:true,history:[99,0,0,2,4,4,5],version:4}
  ];
  function expected(round){
    const {message,selected,before,history}=round;
    const score=selected[0]??0, signal=score>0;
    const items=selected.length?selected.map(n=>'['+n+']').join(''):'无匹配';
    const escaped=message.replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;');
    const note=message+' · '+escaped+'\n'+items+' '+signal;
    return {selected,head:selected[0]??-17,tail:selected.at(-1)??-19,previous:before,updated:{history,signal,score,note}};
  }
  // 仅观察指定本机接口的请求正文和应答，不改写响应，也不保留请求头。
  async function posted(endpoint,action){
    const original=window.fetch, exchanges=[];
    window.fetch=async(url,options)=>{
      const response=await original(url,options);
      if(url==='/api/'+endpoint&&options?.method==='POST'){
        exchanges.push({ok:response.ok,request:JSON.parse(options.body),response:await response.clone().json()});
      }
      return response;
    };
    try{await action();return exchanges;}finally{window.fetch=original;}
  }
  async function preview(flow){
    await edit('render');
    const snapshot=snap();
    reveal(control('预览模板')).click();
    const dialog=await wait(()=>one('dialog.workflow-template-preview[open]'),'模板预览未打开');
    const calls=await posted('workflows/template/preview',()=>sample(dialog));
    const packet=(round,text=round.message)=>({template,bindings:{kept:round.selected,flag:expected(round).updated.signal},
      variables:{'start.message':text}});
    check(eq(calls.map(c=>c.request),[packet(rounds[0]),packet(rounds[0],'&'.repeat(2000)),packet(rounds[1])])&&
      eq(calls.map(c=>c.ok),[true,false,true])&&eq(calls.filter(c=>c.ok).map(c=>c.response.value),qa.previews),
      '服务端预览只收到当前模板和显式样例，非法 JSON 在本地拦截，实际回执与页面一致');
    const current=snap();
    check(eq(snapshot.graph,current.graph)&&eq(snapshot.edits,current.edits)&&current.definition.revision===flow.revision&&
      !(await history(flow)).length,'预览不写入草稿、版本或历史记录');
  }
  async function sample(dialog){
    const example=name=>one('[data-preview-name="'+name+'"]',dialog);
    const message=one('[data-preview-ref="start.message"]',dialog);
    check(eq(all('[data-preview-name]',dialog).map(el=>el.dataset.previewName),['kept','flag'])&&
      all('[data-preview-ref]',dialog).length===1&&message,'预览按两个本地别名和一个入口直接引用列出样本');
    set(example('kept'),'[');set(example('flag'),'false');set(message,JSON.stringify('测试'));
    press(dialog,'生成预览');
    const error=await wait(()=>one('[role=alert]',dialog)?.textContent,'未提示错误 JSON');
    check(/JSON|格式/.test(error)&&!one('output',dialog)?.textContent,'示例 JSON 错误时不给出伪预览');
    for(const [i,round] of rounds.slice(0,2).entries()){
      const {note,signal}=expected(round).updated;
      set(example('kept'),JSON.stringify(round.selected));set(example('flag'),JSON.stringify(signal));
      set(message,JSON.stringify(round.message));
      press(dialog,'生成预览');
      const output=await wait(()=>one('output',dialog)?.textContent===note&&one('output',dialog),'预览结果与样本不一致');
      check(!output.children.length&&!one('[role=alert]',dialog)?.textContent&&output.checkVisibility(),
        round.message+' · 预览输出纯文本并清除已修复的错误');
      qa.previews.push(output.textContent);
      await shot(i?'preview-empty':'preview-values');
      if(!i){
        set(message,JSON.stringify('&'.repeat(2000)));press(dialog,'生成预览');
        await wait(()=>one('[role=alert]',dialog)?.textContent.includes('12 KB'),'输出超过 12 KB 未提示');
        check(!one('output',dialog)?.textContent,'较小样本转义后超限清除旧结果，不展示半段文本');
      }
    }
    press(dialog,'关闭');
    await wait(()=>!dialog.open,'预览弹窗未关闭');
  }
  async function debug(flow){
    await edit('write');reveal($('desktop-node-test')).click();
    const form=await wait(()=>one('dialog.workflow-run-dialog[open] form'),'赋值调试没有打开');
    set(form.elements.request,JSON.stringify({message:'调试独立输入',parameters:{scores:[12]}}));
    const submissions=await posted('tasks',async()=>{
      press(form,'运行节点测试');
      await wait(()=>!form.isConnected&&card('write')?.dataset.status==='completed','调试未完成');
    });
    assert(submissions.length===1&&submissions[0].ok,'单步须且仅须创建一个调试任务');
    const id=submissions[0].response.id;
    const logs=await events(id), task=await get('tasks/'+id);
    const data=task.artifacts[0].parts[0].data;
    const staged=logs.filter(e=>e.kind==='workflow_session'&&e.step==='write');
    check(data.workflow_debug===true&&data.node==='write'&&data.summary['write.latest']===12&&
      ['write.queue','write.last'].every(key=>data.summary[key]==='（会话变量）')&&
      eq(staged.map(e=>[e.name,e.operation,e.status]),[['queue','append','temporary'],['last','overwrite','temporary']])&&
      !logs.some(e=>e.step==='merge'||e.step==='out')&&(await history(flow)).length===1,
      '单步赋值仅临时计算，不产生正式提交，敏感别名沿用脱敏规则');
    await wait(()=>runtime().textContent.includes('临时运行'),'调试没有标注临时运行');
    all('h4',runtime()).find(el=>el.textContent==='会话变量').scrollIntoView({block:'center',behavior:'instant'});
    qa.debug={status:task.status.state,temporary:staged.length};
    await shot('temporary-assignment');
  }
  const article=id=>one('.wfchat-run[data-run="'+id+'"]',chat('messages'));
  const resultBox=host=>host&&one('.wfchat-output pre',host);
  async function openChat(){
    await directory();
    press(await wait(item,'缺少转换流程'),'在对话中使用');
    await wait(()=>chat('choose').textContent===title&&chat('form').checkVisibility()&&!chat('send').disabled,'转换流程对话未就绪');
  }
  async function inspect(flow,id,round,record=false){
    const {task,input,version}=await get(path(flow)+'/'+id), logs=await events(id);
    const observe=(ok,why)=>record?check(ok,round.message+' · '+why):assert(ok,why);
    const results=logs.filter(e=>e.kind==='node_result'), result=id=>results.find(e=>e.step===id)?.summary;
    const evidence=(kind,id)=>logs.find(e=>e.kind===kind&&e.step===id);
    const incoming=id=>logs.find(e=>e.kind==='step'&&e.step===id&&e.input_summary)?.input_summary;
    const writesInLog=logs.filter(e=>e.kind==='workflow_session'&&e.step==='write');
    assert(configured(task.metadata.workflow.graph)&&version===flow.revision&&input.message===round.message&&
      eq(input.parameters,{scores:round.scores}),'运行图、版本或入口值异常');
    const data=task.artifacts?.[0]?.parts?.[0]?.data;
    if(round.failure){
      const error=evidence('node_result','filter');
      observe(task.status.state==='failed'&&task.metadata.error.code==='WORKFLOW_VALUE'&&error?.field==='source'&&
        error.reason.includes('第 2 项')&&error.status==='failed','布尔值不能当数值，精确指出列表第 2 项');
      observe(eq(results.map(e=>e.step),['start','filter'])&&!data?.workflow_outputs&&!writesInLog.length,
        '失败不执行代码、不提交会话、不产生旧输出');
      return {logs,data};
    }
    const list=evidence('workflow_list','filter'), {selected,version:revision}=round;
    const value=expected(round), {score,signal,note}=value.updated, mask='（会话变量）';
    const calculated={leading:score,positive:signal,retained:selected};
    const sample=rounds.indexOf(round);
    const attempted=logs.filter(e=>e.kind==='workflow_code_attempt'&&e.step==='calc');
    assert(task.status.state==='completed'&&eq(results.map(e=>e.step),keys),'流程未按七张卡片顺序完成');
    observe(list.input_count===round.scores.length&&list.filtered_count===round.scores.filter(n=>n>=0).length&&
      list.output_count===selected.length&&eq(result('filter'),{value:selected,result:selected,
        first_record:selected[0]??null,last_record:selected.at(-1)??null})&&eq(incoming('calc')['filter.result'],selected),
      '列表统计、重复项、首尾与代码实际输入一致');
    observe(attempted.length===1&&attempted[0].status==='completed'&&evidence('workflow_code_exit','calc').selected==='value'&&
      eq(result('calc'),{...calculated,value:calculated})&&eq(incoming('render')['calc.retained'],selected)&&
      incoming('render')['calc.positive']===signal&&result('render').value===note&&result('render').output===note,
      '受限代码只执行一次，模板从命名列表和布尔值渲染正确内容');
    if(sample<2)observe(qa.previews[sample]===result('render').value,'正式渲染结果与编辑器预览逐字相同');
    const updates=writes.slice(0,2).map(rule=>[rule.name,rule.operation]);
    observe(eq(evidence('workflow_assign','write')?.rules,writes.map(({value_type,...rule})=>({...rule,type:value_type}))),
      '赋值明细依次记录目标、来源、操作和类型，不附加会话值');
    observe(eq(writesInLog.map(e=>[e.name,e.operation,e.status,e.revision]),[
      ...updates.map(row=>[...row,'staged',revision-1]),...updates.map(row=>[...row,'committed',revision])])&&
      eq(result('write'),{queue:mask,last:mask,latest:score}),'两条会话规则按序一次提交，本轮值不入库且保留类型');
    const selectedRefs=Object.fromEntries(groups.map(group=>[group.name,group.sources[0]]));
    observe(eq(evidence('workflow_aggregate','merge').selected,selectedRefs)&&incoming('merge')['write.latest']===score&&
      incoming('merge')['write.queue']===mask&&incoming('merge')['write.last']===mask&&
      eq(result('merge'),{value:mask,history:mask,signal:mask,score,note})&&result('out').value===mask,
      '四组命中来源可追溯，含会话值的中间摘要与别名均脱敏');
    observe(data.workflow_outputs.length===1&&!data.workflow_replies&&data.workflow_outputs[0].node==='out'&&
      eq(data.workflow_outputs[0].value,value),'最终接口保留类型、原会话值和本轮覆盖追加结果');
    return {logs,data};
  }
  async function send(flow,index){
    const round=rounds[index], before=all('.wfchat-run',chat('messages')).map(row=>row.dataset.run);
    assert(before.length===index,'原对话数量与已提交轮次不符');
    await wait(()=>!chat('send').disabled,'工作流无法继续提交');
    set(chat('message'),round.message);set(one('[name=scores]',chat('parameters')),JSON.stringify(round.scores));
    chat('form').requestSubmit();
    const row=await wait(()=>{
      const row=all('.wfchat-run',chat('messages')).find(row=>!before.includes(row.dataset.run));
      return row&&one('.wfchat-run-actions',row)&&row;
    },'没有终态回执 '+round.message);
    const rows=await history(flow), id=row.dataset.run;
    assert(rows.length===index+1&&rows[0].id===id,'正式执行状态与记录不一致');
    const {logs}=await inspect(flow,id,round,true);
    if(round.failure){
      check(!resultBox(row)&&button(row,'定位失败节点')&&row.textContent.includes('第 2 项'),'错误轮无返回，提供精确跳转入口');
    }else{
      const box=await wait(()=>resultBox(row),'对话没有结构化结果');
      check(eq(JSON.parse(box.textContent),expected(round))&&!box.children.length,round.message+' · 对话结果与完整接口相同且按文本展示');
      reveal(box);box.scrollTop=box.scrollHeight;
      assert(box.scrollTop+box.clientHeight>=box.scrollHeight-1,'无法滚动到返回数据中的四组内容');
    }
    qa.runs.push({status:round.failure?'failed':'completed',inputs:round.scores.length,events:logs.length,
      retained:round.selected?.length??null,committed:round.version??null});
    await shot(['zero-false','filtered-empty','retained','invalid-list','empty-input'][index]);
    return id;
  }
  async function view(logs,id,signs,stage){
    card(id).click();$('workflow-node-runtime-tab').click();
    await wait(()=>runtime().dataset.node===id&&signs.every(word=>runtime().textContent.includes(word)),'回放缺少 '+labels[id]+' 运行证据');
    reveal(control('展开输出',runtime())).click();
    const dialog=await wait(()=>one('dialog.workflow-agent-run-dialog[open]'),'无法展开 '+labels[id]+' 的输出');
    const record=logs.find(e=>e.kind==='node_result'&&e.step===id);
    check(eq(JSON.parse(one('pre',dialog).textContent),record.summary),'回放弹窗与原始脱敏回执一致 · '+labels[id]);
    press(dialog,'关闭');
    if(id==='write')all('h4',runtime()).find(el=>el.textContent==='会话变量').scrollIntoView({block:'center',behavior:'instant'});
    else control('展开输出',runtime()).scrollIntoView({block:'center',behavior:'instant'});
    if(stage)await shot(stage);
  }
  async function replay(flow,id,index){
    const round=rounds[index], before=await inspect(flow,id,round);
    const row=await wait(()=>article(id)&&one('.wfchat-run-actions',article(id))&&article(id),'旧对话未恢复');
    if(round.failure){
      press(row,'定位失败节点');
      await wait(()=>card('filter')?.dataset.status==='failed'&&runtime().dataset.node==='filter','未跳转到列表失败节点');
      check(runtime().textContent.includes('第 2 项'),'运行记录保留具体类型错误与原始项位置');
      await shot('failure-location');
    }else{
      press(row,'在画布查看本次运行');
      await wait(()=>keys.every(key=>card(key)?.dataset.status==='completed'),'没有恢复七个节点状态');
      await view(before.logs,'filter',['列表处理','first_record','last_record'],'list-proof');
      await view(before.logs,'calc',['数据处理','leading','positive','retained'],'code-proof');
      await view(before.logs,'render',expected(round).updated.note.split('\n'),'template-proof');
      await view(before.logs,'write',['会话变量','追加列表','覆盖','已提交','会话版本','本轮赋值顺序',
        '入口快照 v'+(round.version-1),'本轮新变量','calc.leading'],'assign-proof');
      check(all('.workflow-assignment-receipt dt',runtime()).every((dt,i)=>dt.textContent.endsWith(writes[i].name))&&
        all('.workflow-assignment-receipt dd',runtime()).length===3,'赋值顺序回放包含三条来源和作用域');
      await view(before.logs,'merge',['各组命中来源','write.latest','write.queue','write.last','render.output'],'group-proof');
      const titles=all('.workflow-data-card-row',card('merge')).map(el=>el.title).join('、');
      check(groups.every(g=>titles.includes('命中 · '+g.name+' ← '+g.sources[0]))&&!titles.includes(round.message),
        '分组回放卡按本次事件标明四条来源，不显示会话内容');
    }
    check(eq(before,await inspect(flow,id,round)),'重放'+round.message+'不新增提交或重算旧结果');
  }
  (async()=>{
    await DesktopWorkbench.setMode('focus');
    if(!saved){
      await seed();await listEditor();await codeEditor();await assignmentEditor();await groupEditor();await diagnostics();
      const flow=await save();
      await directory();(await wait(item,'缺少已保存的流程')).click();
      await wait(()=>card('render')?.checkVisibility(),'获取已保存模板失败');
      await preview(flow);
      await openChat();
      const id=await send(flow,0);
      sessionStorage.setItem(marker,JSON.stringify({flow,id,checks:qa.checks,runs:qa.runs,previews:qa.previews,location:qa.location}));
      qa.stage='reload';return;
    }
    const {flow,id}=saved;
    qa.location=saved.location;
    await reopen(flow);await debug(flow);await openChat();await replay(flow,id,0);
    await openChat();await send(flow,1);await send(flow,2);
    const failed=await send(flow,3);await replay(flow,failed,3);
    await openChat();await send(flow,4);
    check((await history(flow)).length===rounds.length&&article(id)&&
      eq(JSON.parse(resultBox(article(id)).textContent),expected(rounds[0])),'失败修复后会话连续且首轮结果不被后续值覆盖');
    await inspect(flow,id,rounds[0]);
    check(!qa.location.errors.length&&qa.location.horizontal>0&&Math.abs(qa.location.highlight-qa.location.horizontal)<=1,
      '模板诊断自动横滚到错误位置且高亮层同步，无页面异常');
    sessionStorage.removeItem(marker);qa.stage='passed';
  })().catch(error=>Object.assign(qa,{phase:qa.stage,stage:'failed',message:error.message,stack:error.stack,
    status:$('desktop-workflow-message')?.textContent,feedback:one('.workflow-node-feedback',panel())?.textContent,
    selected:$('desktop-workflow-inspector')?.dataset.node,detail:runtime()?.textContent.slice(-330)}));
  return '开始验证列表、代码、模板、赋值与聚合';
})();
