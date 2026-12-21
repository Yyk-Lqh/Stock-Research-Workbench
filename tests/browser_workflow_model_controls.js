/* gstack /browse only. The disposable server replaces provider I/O with assertions. */
(async()=>{
  const state=window.modelControlsQA={stage:'starting',width:innerWidth,checks:0,scenes:[],errors:[]};
  const assert=(condition,label)=>{if(!condition)throw Error(label);state.checks++;};
  const wait=async(read,label)=>{
    for(let n=0;n<240;n++){
      const result=read();if(result)return result;
      await new Promise(resolve=>setTimeout(resolve,45));
    }
    throw Error(label);
  };
  const shot=async name=>{
    state.stage=name;
    await wait(()=>window.modelControlsContinue===name,'Screenshot '+name);
    state.stage='running';
  };
  const form=()=>$('desktop-node-config');
  const panel=()=>form().querySelector('.workflow-llm-parameters');
  const body=()=>panel().querySelector('.workflow-llm-parameter-body');
  const field=name=>form().querySelector('[data-config-key="'+name+'"]');
  const row=key=>panel().querySelector('[data-parameter="'+key+'"]');
  const toggle=key=>row(key).querySelector('input[type=checkbox]');
  const value=key=>field('parameters.'+key);
  const card=id=>document.querySelector('[data-workflow-node="'+id+'"]');
  const graph=()=>DesktopWorkbench.canvasSnapshot().graph;
  const config=()=>graph().nodes.find(item=>item.id==='item').data.config;
  const visible=el=>Boolean(el?.checkVisibility() && el.getBoundingClientRect().width);
  function hit(el,label){
    assert(visible(el)&&!el.disabled,label+'不可用');
    el.scrollIntoView({behavior:'instant',block:'center',inline:'center'});
    const r=el.getBoundingClientRect(),x=r.left+r.width/2,y=r.top+r.height/2;
    const target=document.elementFromPoint(x,y);
    assert(x>0 && x<innerWidth && y>0 && y<innerHeight && el.contains(target),
      label+'被遮挡 '+target?.tagName+' '+target?.className+' '+Math.round(x)+','+Math.round(y));
    return el;
  }
  function set(el,v,label){
    hit(el,label);el.value=String(v);
    assert(el.value===String(v),label+' 无法输入 '+v);
    el.dispatchEvent(new Event('input',{bubbles:true}));
    el.dispatchEvent(new Event('change',{bubbles:true}));
  }
  const click=(el,label)=>hit(el,label).click();
  const bool=(key,v)=>click(row(key).querySelectorAll('.workflow-llm-boolean button')[v?0:1],key+' '+v);
  const show=async()=>{
    click(form().querySelector('[data-llm-parameters]'),'打开参数');
    await wait(()=>panel().matches(':popover-open'),'参数没有打开');
    const rect=panel().getBoundingClientRect();
    assert(rect.left>=0&&rect.right<=innerWidth+1&&rect.top>=0&&rect.bottom<=innerHeight+1&&
      panel().scrollWidth<=panel().clientWidth+1 && body().scrollWidth<=body().clientWidth+1,'面板超出视口');
  };
  const close=async()=>{
    click(panel().querySelector('[aria-label="关闭模型设置"]'),'关闭参数');
    await wait(()=>!panel().matches(':popover-open'),'参数面板仍可见');
  };
  const makeNode=(id,type,x,config)=>({id,position:{x,y:155},data:{type,label:WorkflowNodeUI.label(type),config}});
  let sequence=0;
  async function open(kind,sharedId){
    state.current=kind;
    const forecast=kind==='prediction', type=forecast?'analysis':kind;
    const cfg=forecast?{strategy:'react',tools:[]}:WorkflowNodeUI.defaults(type);
    if(type==='llm')cfg.messages[0].content='读取 {{start.message}}';
    if(kind==='analysis')Object.assign(cfg,{template:'处理 {{start.message}}',strategy:'react'});
    if(type==='classifier'){
      cfg.source='start.message';
      cfg.cases.forEach((item,i)=>item.description=i?'其他':'提问');
    }
    if(type==='extract')Object.assign(cfg,{source:'start.message',fields:[{name:'symbol',description:'简称',type:'text',required:true}]});
    const nodes=[makeNode('start','input',35,forecast?{}:{fields:[]}),makeNode('item',type,330,cfg)];
    const edges=[{source:'start',target:'item',output:'value',condition:'always'}];
    if(sharedId){
      for(const [id,x] of [['peer',610],['independent',900]]){
        const binding=id==='peer'?{shared_model:sharedId}:{model:sharedId};
        nodes.push(makeNode(id,'llm',x,{...binding,format:'json',messages:[{role:'user',mode:'plain',content:'独立内容'}],
          parameters:{max_tokens:170,enable_search:false,enable_title:false,safety_check:'low'}}));
        edges.push({source:'start',target:id,output:'value',condition:'always'});
      }
    }
    if(kind==='analysis'){
      nodes.push(makeNode('answer','answer',640,{template:'{{item.text}}'}));
      edges.push({source:'item',target:'answer',output:'value',condition:'always'});
    }
    assert(DesktopWorkbench.useDefinition({id:'parameters-'+kind+'-'+(++sequence),name:'参数核对',mode:'custom',revision:'test',
      graph:{version:2,nodes,edges}}),'未能打开 '+kind);
    WorkflowChat.showCanvas();
    await wait(()=>visible(card('item')),'找不到节点 '+kind);
    card('item').click();$('workflow-node-config-tab').click();
    await wait(()=>visible(form().querySelector('[data-llm-parameters]')),'缺少模型入口 '+kind);
    await show();
    await wait(()=>visible(toggle('enable_thinking')),'旧版模型缺少动态参数');
  }
  async function save(){
    await close();
    saveInline();
  }
  function saveInline(){
    const save=[...form().querySelectorAll('button')].find(el=>el.textContent==='保存节点');
    click(save,'保存节点');
    assert(!form().querySelector('form[data-dirty]'),'节点未保存 '+form().querySelector('.workflow-node-feedback')?.textContent);
  }
  async function verify(kind,native,generic){
    await open(kind);
    assert(!visible(toggle('frequency_penalty'))&&!visible(toggle('presence_penalty')),'已弃用参数仍显示开关');
    if(kind==='analysis'){
      body().scrollTop=0;await shot('model-settings');
      const slider=hit(row('max_tokens').querySelector('input[type=range]'),'最大标记滑块');
      assert(getComputedStyle(slider).backgroundImage.includes('gradient'),'滑块轨道不可见');
      slider.focus();await shot('keyboard-slider');
      assert(value('max_tokens').value==='513' && toggle('max_tokens').checked,'滑块键盘调节无效');
      click(toggle('max_tokens'),'还原模型默认值');
    }
    click(toggle('max_tokens'),'覆盖最大标记');
    assert(value('max_tokens').value==='512','误用最小值代替模型默认值');
    set(value('max_tokens'),200,'编辑最大标记');
    const temp=row('temperature').querySelector('input[type=range]');
    set(temp,0.35,'温度滑块');
    assert(toggle('temperature').checked&&value('temperature').value==='0.35'&&
      toggle('enable_thinking').checked&&value('enable_thinking').value==='false','调节温度未切换到非思考');
    set(value('temperature'),0,'零温度');
    assert(temp.value==='0','数值未同步到温度滑块');
    click(toggle('temperature'),'恢复温度');
    bool('enable_thinking',true);
    set(value('top_p'),0.98,'核采样');
    assert(row('top_p').querySelector('input[type=range]').value==='0.98','Top P 滑块不同步');
    set(value('reasoning_effort'),'none','通过强度关闭思考');
    assert(value('enable_thinking').value==='false','无思考强度未与思考按钮联动');
    set(value('reasoning_effort'),'low','思考强度');
    assert(value('enable_thinking').value==='true','已开启的思考强度仍显示关闭');
    set(value('stop'),'END'+'\n'+'结束','停止序列');
    assert(toggle('stop').checked,'停止序列没有生效');
    if(kind==='analysis'){body().scrollTop=0;await shot('sampling');}
    bool('enable_search',true);
    assert(value('stop').getAttribute('aria-invalid')==='true' && value('top_p').getAttribute('aria-invalid')==='true',
      '开启联网未标出冲突');
    click(panel().querySelector('.workflow-param-problems button'),'清除冲突');
    assert(!toggle('stop').checked&&!toggle('top_p').checked&&value('max_tokens').value==='200','清除冲突误删其他覆盖');
    bool('enable_read_url',true);
    assert(value('enable_read_url').getAttribute('aria-invalid')==='true','未识别思考搜索会跳过读链');
    if(kind==='analysis')await shot('read-conflict');
    click(row('enable_read_url').querySelector('.workflow-param-web-fix'),'保留搜索和读链');
    assert(value('enable_thinking').value==='false' && !toggle('reasoning_effort').checked &&
      !row('enable_read_url').hasAttribute('data-invalid'),'读链冲突仍存在');
    bool('enable_title',true);
    set(value('safety_check'),'high','安全检查');
    const reply=row('format');
    if(['llm','analysis'].includes(kind)){
      click(toggle('format'),'开启 JSON');
      assert(field('format').value==='json'&&reply.querySelector('select').value==='json','未同步 JSON 输出');
      set(reply.querySelector('select'),'text','切回文本');
      assert(!toggle('format').checked&&field('format').value==='text','未同步文本输出');
    } else assert(!reply&&visible(panel().querySelector('.workflow-param-contract')),'固定输出仍有无效开关');
    click(field('shared_model'),'共享继承模型');
    assert(field('model').value===native.id,'未绑定实际模型');
    if(kind==='analysis'){body().scrollTop=body().scrollHeight;await shot('extensions');}
    await save();
    const saved=config(), p=saved.parameters;
    assert(saved.shared_model===native.id && !saved.model && p?.max_tokens===200 && p.enable_thinking===false &&
      !('reasoning_effort' in p) && p.enable_search===true && p.enable_read_url===true && p.safety_check==='high' &&
      p.enable_title===true && Object.keys(p).length===6,'配置没有按类型持久化 '+JSON.stringify(p));
    card('start').click();card('item').click();$('workflow-node-config-tab').click();await show();
    assert(value('max_tokens').value==='200' && field('shared_model').checked &&
      row('enable_title').querySelector('button').ariaPressed==='true','重开时配置丢失');
    const picker=panel().querySelector('[aria-label="模型设置中的模型"]');
    set(picker,generic.id,'切换到通用模型');
    assert(field('model').value===generic.id && value('enable_title').getAttribute('aria-invalid')==='true','旧参数未标错');
    if(kind==='analysis'){
      await close();
      click([...form().querySelectorAll('button')].find(el=>el.textContent==='保存节点'),'拦截旧参数');
      await wait(()=>panel().matches(':popover-open'),'错误未定位回参数面板');
      assert(config().shared_model===native.id && visible(document.activeElement) && panel().contains(document.activeElement),
        '无效参数修改了已保存模型或未进入错误项');
      assert(!panel().querySelector('.desktop-flow-check .workflow-field-error'),'冲突说明重复挤进开关标签');
    }
    set(picker,native.id,'切回原模型');
    assert(value('enable_title').getAttribute('aria-invalid')!=='true' && value('max_tokens').value==='200','切回时参数丢失');
    await save();
    state.scenes.push(kind);
  }

  async function debugAgent(){
    const debug=$('desktop-node-test');
    click(debug,'单节点运行');
    const dialog=await wait(()=>document.querySelector('dialog.workflow-run-dialog[open] form'),'未打开单节点调试');
    set(dialog.elements.request,JSON.stringify({message:'合成核对',parameters:{}}),'调试请求');
    dialog.requestSubmit();
    const runtime=$('desktop-node-runtime');
    await wait(()=>runtime.textContent.includes('合成标题回执'),'未收到模拟服务核对回执');
    assert(runtime.textContent.includes('合成参数已逐项核对') && runtime.textContent.includes('搜索 2 次')&&
      runtime.textContent.includes('读页 1 次'),'未展示服务端用量或运行结果');
    await shot('receipt');
    document.querySelector('[data-workflow-surface=edit]').click();
    await wait(()=>visible(card('item')),'未回到编辑');
  }
  async function genericModel(generic){
    state.current='generic';
    await show();
    set(panel().querySelector('[aria-label="模型设置中的模型"]'),generic.id,'使用通用模型');
    click(panel().querySelector('.workflow-param-summary button'),'恢复继承');
    assert(!visible(toggle('enable_title')) && !visible(toggle('enable_read_url')) &&
      !visible(toggle('safety_check')) && !visible(toggle('max_tokens')),'通用模型暴露了供应商专用参数');
    click(toggle('max_completion_tokens'),'最大标记别名');
    assert(value('max_completion_tokens').value==='768','未继承 completion 上限');
    set(value('temperature'),0,'温度');
    set(row('frequency_penalty').querySelector('input[type=range]'),-0.25,'频率惩罚');
    set(value('presence_penalty'),0.3,'存在惩罚');
    bool('enable_thinking',false);bool('enable_search',false);
    set(value('stop'),'a\nb\nc\nd\ne','多余停止序列');
    assert(value('stop').getAttribute('aria-invalid')==='true','漏检停止序列数量');
    set(value('stop'),'a\nb\n\nc','修正停止序列');
    await shot('generic');
    await save();
    const p=config().parameters;
    assert(p.max_completion_tokens===768&&p.temperature===0&&p.frequency_penalty===-0.25&&p.presence_penalty===0.3&&
      p.enable_thinking===false&&p.enable_search===false&&p.stop.join('|')==='a|b|c','通用参数失真');
  }
  async function manageModel(native){
    state.current='manage';
    await show();
    set(value('max_tokens'),321,'暂存未保存的上限');
    click(panel().querySelector('.workflow-llm-model-actions button'),'管理模型');
    await wait(()=>visible($('model-form')) && !panel()?.matches(':popover-open'),'管理模型未关闭参数窗口并进入设置');
    assert($('model-id').value===native.id && visible($('model-supported')),'未打开当前模型的参数声明');
    set($('model-name'),'只存在表单的修改','设置页草稿');
    ConsoleNavigation.navigate('workflow-canvas');
    await wait(()=>visible(form().querySelector('[data-llm-parameters]')),'返回画布后没有模型入口');
    await show();
    assert(value('max_tokens').value==='321','查看管理页后上限草稿丢失');
    click(panel().querySelector('.workflow-llm-model-actions button'),'再次管理模型');
    await wait(()=>visible($('model-form')),'第二次管理模型未打开');
    assert($('model-name').value==='只存在表单的修改','管理入口覆盖未保存的档案');
    ConsoleNavigation.navigate('workflow-canvas');
    await wait(()=>visible(form().querySelector('[data-llm-parameters]')),'返回画布失败');
  }
  async function shareParameters(native){
    await open('llm',native.id);
    state.current='sharing';
    const peer=(id='peer')=>graph().nodes.find(item=>item.id===id).data.config;
    const sync=()=>panel().querySelector('[data-share-overrides]');
    const share=()=>panel().querySelector('.workflow-param-share');
    const peers=()=>share().querySelector('select');
    assert(!visible(share()),'未共享的节点显示了同步操作');
    click(field('shared_model'),'开启跨节点共享');
    assert(visible(share()) && peers().options.length===1 && peers().value==='peer','共享范围包含未绑定的节点');
    click(share().querySelector('button'),'沿用已共享参数');
    assert(value('max_tokens').value==='170' && !toggle('enable_search').checked && field('format').value==='text',
      '未正确复用参数或覆盖了本节点的独立配置');
    set(value('max_tokens'),220,'只改本节点');
    assert(!sync().checked,'默认勾选了同步');
    await save();
    assert(peer().parameters.max_tokens===170 && config().parameters.max_tokens===220,'未勾选同步却改变了另一节点');
    await show();set(value('max_tokens'),333,'待同步的上限');bool('enable_search',true);
    click(sync(),'同步到另一个共享节点');
    await shot('shared-parameters');
    await save();
    assert(config().parameters.max_tokens===333 && peer().parameters.max_tokens===333 &&
      peer('independent').parameters.max_tokens===170,'跨节点同步范围不正确');
    assert(peer().format==='json' && peer().messages[0].content==='独立内容' &&
      peer().parameters.enable_search===false && peer().parameters.enable_title===false &&
      peer().parameters.safety_check==='low' && config().parameters.enable_search===true,'同步修改了独立选项');
    card('peer').click();$('workflow-node-config-tab').click();await show();
    assert(value('max_tokens').value==='333' && value('enable_search').value==='false','重开共享节点后参数未生效');
    await close();
    const rows=()=>[...form().querySelectorAll('.workflow-llm-messages .workflow-config-row')];
    const action=(i,name)=>[...rows()[i].querySelectorAll('button')].find(el=>el.textContent===name);
    assert(action(0,'上移').disabled && action(0,'下移').disabled,'单行仍显示可排序');
    click([...form().querySelectorAll('button')].find(el=>el.textContent==='添加消息'),'添加第二条消息');
    assert(action(0,'上移').disabled && !action(0,'下移').disabled && action(1,'下移').disabled,'排序边界失效');
    click(action(1,'上移'),'消息上移');
    assert(rows()[1].querySelector('textarea').value==='独立内容' && action(0,'上移').disabled,'上移后的排序与按钮状态不对应');
    card('item').click();$('workflow-node-config-tab').click();await show();set(value('max_tokens'),444,'测试对方存在未保存的草稿');
    assert(!visible(sync()) && share().textContent.includes('有草稿'),'同步仍可覆盖其他节点的未保存草稿');
    await close();
    $('desktop-workflow-undo').click();
    assert(config().parameters.max_tokens===220 && peer().parameters.max_tokens===170,'撤销没有同时还原两个节点');
  }
  async function capabilities(native){
    const capable=ModelDirectory.workflowItems().find(item=>item.model==='fixture-multimodal');
    const choice=id=>[...field('model').options].find(item=>item.value===id);
    await open('analysis');
    await close();
    const strategy=label=>{
      click(form().querySelector('.workflow-agent-strategy-button'),'打开策略列表');
      const options=form().querySelectorAll('.workflow-agent-strategy-picker button');
      click([...options].find(el=>el.textContent.includes(label)),label);
    };
    strategy('FunctionCalling');
    assert(choice(native.id).disabled && !choice(capable.id).disabled,'策略未重新筛选工具调用能力');
    strategy('ReAct');
    assert(!choice(native.id).disabled,'改回 ReAct 仍无法选择原模型');
    const slider=form().querySelector('[aria-label="最大迭代次数滑块"]');
    set(slider,5,'迭代次数');
    assert(field('max_iterations').value==='5','迭代次数滑块未同步数值');
    saveInline();
    assert(config().max_iterations===5,'迭代次数未保存');
    await open('llm');
    set(panel().querySelector('[aria-label="模型设置中的模型"]'),capable.id,'切换到支持视觉和流式的模型');
    await close();
    click(field('vision'),'视觉');
    assert(choice(native.id).disabled && visible(form().querySelector('[data-field-path="vision.source"]')),
      '视觉开关未显示文件选择或未同步模型能力');
    click(field('vision'),'关闭视觉');
    assert(!choice(native.id).disabled,'视觉关闭后原模型仍不允许选择');
    const more=field('stream').closest('details');
    if(!more.open)click(more.querySelector('summary'),'更多输出选项');
    click(field('stream'),'流式显示');
    assert(choice(native.id).disabled,'流式开关未更新模型能力要求');
    click(field('stream'),'取消流式显示');
    click(field('structured'),'结构化输出');
    await show();
    assert(toggle('format').checked,'结构化输出与回复格式不一致');
    click(toggle('format'),'恢复文本');
    assert(!field('structured').checked && field('format').value==='text','回复格式没有关闭结构化输出');
    await close();
    click(field('retry'),'启用失败重试');
    set(form().querySelector('[data-field-path="retry.count"]'),2,'重试次数');
    saveInline();
    assert(config().retry.count===2 && config().model===capable.id,'重试或模型未保存');
  }
  try {
    assert(location.origin==='http://127.0.0.1:19927','Disposable model fixture required');
    window.addEventListener('error',e=>state.errors.push(e.message));
    window.addEventListener('unhandledrejection',e=>state.errors.push(String(e.reason)));
    const heading=await wait(()=>visible($('guide-node-branch-title')) && AnalysisMode.capture().owner && $('guide-node-branch-title'),'启动失败');
    const native=await wait(()=>ModelDirectory.workflowItems().find(p=>p.workflow_rules?.adapter==='deepseek-flash'),'未加载供应商规则');
    const generic=ModelDirectory.workflowItems().find(p=>p.provider==='mock');
    assert(native.supported_parameters.length===2 && generic,'测试档案不匹配');
    if(innerWidth<760)applyTheme('dark',false);
    heading.closest('article').querySelector('[data-guide-canvas]').click();
    await wait(()=>location.hash==='#workflow-canvas' && AnalysisMode.active()==='professional','打开画布失败');
    await DesktopWorkbench.ensureToolCatalog();
    for(const kind of ['analysis','prediction','classifier','extract','llm']){
      await verify(kind,native,generic);
      if(kind==='analysis')await debugAgent();
    }
    await manageModel(native);
    await genericModel(generic);
    await capabilities(native);
    await shareParameters(native);
    assert(!state.errors.length,state.errors.join(', '));state.stage='passed';
  } catch(error) {
    state.error=error.stack;
    state.feedback=form()?.querySelector('.workflow-node-feedback')?.textContent;
    state.runtime=$('desktop-node-runtime')?.textContent.slice(-500);
    state.stage='failed';
  }
})();
