/* gstack /browse。两种主题共用同一次合成运行，回放不再提交。 */
(() => {
  if(location.origin!=='http://127.0.0.1:20439')throw Error('仅供隔离视口夹具');
  const find=(selector,host=document)=>host.querySelector(selector);
  const card=id=>find('[data-workflow-node="'+id+'"]');
  const delay=ms=>new Promise(resolve=>setTimeout(resolve,ms));
  const wait=async(fn,msg)=>{
    for(let i=0;i<160;i++){
      const value=await fn();if(value)return value;
      await delay(55);
    }
    throw Error(msg);
  };
  const panels=()=>$('desktop-workflow-inspector'), library=()=>$('workflow-node-library');
  const box=el=>el.getBoundingClientRect();
  const visible=el=>el?.checkVisibility()&&box(el).width>0;
  function hit(el){
    if(!visible(el))return false;
    const b=box(el);
    return el.contains(document.elementFromPoint(b.left+b.width/2,b.top+b.height/2));
  }
  const create=(id,type,label,x,y,config)=>({id,position:{x,y},data:{type,label,config}});
  const edge=(source,target,output='value')=>({source,target,output,condition:'always'});
  const label='研究对象和本期公开资料的对照范围与口径说明';
  let model, task;
  const faults=[];
  window.addEventListener('error',e=>faults.push(e.message));
  window.addEventListener('unhandledrejection',e=>faults.push(String(e.reason)));
  function fixture(kind){
    const start=create('start','input',label,50,115,{fields:[
      {name:'symbol',type:'text',label:'证券代码',required:true},
      {name:'dates',type:'list',label:'报告日期',required:false}
    ]});
    const config={
      template:{template:'核对 {{start.symbol}}'},
      llm:{format:'text',model:model.id,messages:[{role:'user',mode:'plain',content:'根据 {{start.symbol}} 核对公告和研究问题。\n{{start.message}}'}]},
      branch:{source:'start.message',fallback:true,cases:[{id:'report',label:'公告与报告',logic:'or',conditions:[
        {operation:'contains',match:'公告'},{operation:'contains',match:'财报'}]}]},
      iteration:{...WorkflowNodeUI.defaults('iteration'),source:'start.dates'}
    }[kind];
    const middle=create('middle',kind,WorkflowNodeUI.label(kind),340,115,config);
    const end=create('end','output','研究输出',640,65,kind==='branch'?{format:'text',template:'输出公告'}:
      {format:kind==='iteration'?'json':'text',source:'middle.value'});
    const graph={version:2,nodes:[start,middle,end],edges:[edge('start','middle'),edge('middle','end',kind==='branch'?'report':'value')]};
    if(kind==='branch'){
      graph.nodes.push(create('other','output','默认路径',640,290,{format:'text',template:'其他资料'}));
      graph.edges.push(edge('middle','other','default'));
    }
    return graph;
  }
  window.startNodeViews=async()=>{
    await wait(()=>memoryKey&&window.DesktopWorkbench&&$('workflow-canvas-nav'),'控制台未加载');
    model=await api('models','POST',{provider:'mock',name:'调试用合成模型'});
    await refreshConsole();
    await DesktopWorkbench.setMode('focus');
    $('workflow-canvas-nav').click();
    await wait(()=>visible($('wfcat-new')),'未打开工作流目录');
    await DesktopWorkbench.ensureToolCatalog();
    const scope=AnalysisMode.capture();
    const created=await api('tasks','POST',{message:'核对公告',parameters:{symbol:'TEST.SYN'},
      workflow:{key:crypto.randomUUID(),mode:'custom',graph:fixture('template')}},undefined,scope);
    task=await wait(async()=>{
      const result=await api('tasks/'+created.id,'GET',undefined,undefined,scope);
      if(result.status.state==='failed')throw Error('视口合成任务执行失败');
      return result.status.state==='completed'&&result;
    },'视口合成任务执行超时');
    if(task.artifacts[0].parts[0].data.workflow_outputs[0].value!=='核对 TEST.SYN')throw Error('任务输出不符');
    return {task:task.id,state:task.status.state};
  };
  window.checkNodeView=async(stage,theme)=>{
    const issues=[];
    const verify=(passed,msg)=>{if(!passed)issues.push(msg);};
    const click=(el,name)=>{if(!hit(el)||el.disabled)throw Error(name+' 未命中');el.click();};
    const root=document.documentElement;
    DesktopWorkbench.closeDialogs();
    if(root.dataset.theme!==theme)$('theme-toggle').click();
    await wait(()=>root.dataset.theme===theme,'主题未切换');
    const kind=['branch','iteration','llm'].includes(stage)?stage:'template';
    const id='node-views-'+theme+'-'+innerWidth+'-'+stage;
    if(!DesktopWorkbench.useDefinition({id,revision:'viewport',mode:'custom',name:'研究资料复核',graph:fixture(kind)}))
      throw Error('未打开测试图');
    WorkflowChat.showCanvas();await delay(110);
    const header=$('desktop-node-close'), toggle=$('workflow-library-toggle');
    if(!visible(card('start')))throw Error('画布不可见');
    if(visible(panels()))click(header,'关闭详情');
    if(visible(library()))click(toggle,'关闭节点库');
    DesktopWorkbench.fitCanvas();await delay(50);
    const geo=window.checkWorkflowGeometry('适配画布',{fit:true});
    const rail=box(find('.workflow-canvas-rail'));
    verify(box(card('start')).left>=rail.right,'工具栏遮挡了入口卡片');
    for(const edge of DesktopWorkbench.canvasSnapshot().graph.edges){
      const line=find('path[data-source="'+edge.source+'"][data-target="'+edge.target+'"]');
      for(const [id,side,name,t] of [[edge.source,'out',edge.output,0],[edge.target,'in',edge.input,line.getTotalLength()]]){
        const port=box(find('.desktop-flow-port.'+side+'[data-port="'+(name||'value')+'"]',card(id)));
        const p=line.getPointAtLength(t).matrixTransform(line.getScreenCTM());
        verify(Math.hypot(p.x-port.left-port.width/2,p.y-port.top-port.height/2)<1.2,id+' 端口偏移');
      }
    }
    const inspect=async id=>{
      click(card(id),'选择 '+id);
      await wait(()=>visible(panels())&&panels().dataset.node===id,'未显示详情');
      verify(hit(header),'返回按钮不可达');
      verify(hit($('workflow-node-config-tab'))&&hit($('workflow-node-runtime-tab')),'无法切换详情视图');
    };
    let host=$('desktop-workflow-canvas');
    if(stage==='library'){
      click(toggle,'打开节点库');host=library();
      if(innerWidth>760){
        verify(hit(card('start'))&&box(card('start')).left>=box(host).right,'节点库遮挡入口');
        window.checkWorkflowGeometry('展开节点库后',{fit:true});
      }
      const search=find('input[type=search]',host);
      verify(hit(search),'搜索框不可达');
      search.value='IF/ELSE';search.dispatchEvent(new Event('input',{bubbles:true}));
      verify(hit(find('[data-node-type=branch]',host)),'分支搜索结果被遮挡');
      search.value='';search.dispatchEvent(new Event('input',{bubbles:true}));
    }else if(stage==='runtime'){
      await DesktopWorkbench.openRecordedRun(null,task.id);
      if(visible(panels())){
        click(header,'关闭回放详情');
        DesktopWorkbench.fitCanvas();
      }
      click(card('middle'),'查看执行节点');
      host=$('desktop-node-runtime');
      await wait(()=>visible(host)&&host.innerText.includes('TEST.SYN'),'实际任务输出未显示');
      verify(hit(header),'回放详情无法关闭');
      verify(!hit($('desktop-node-test')),'只读快照出现调试按钮');
    }else if(stage!=='canvas'){
      await inspect(stage==='input'?'start':'middle');
      host=$('desktop-node-config');
      if(stage==='debug'){
        click($('desktop-node-test'),'调试节点');
        host=find('dialog.workflow-run-dialog[open]');
        verify(hit(find('[data-close]',host))&&hit(find('[type=submit]',host)),'调试操作不可达');
      }else{
        const manual=find('.workflow-connect-manual',host);
        if(manual){
          manual.open=true;
          verify(host.scrollWidth<=host.clientWidth+1,'手动连接横向溢出');
          manual.open=false;
        }
        if(stage==='llm'){
          const role=find('[aria-label="消息角色"]',host);
          role.scrollIntoView({block:'center',behavior:'instant'});
          verify(box(role).width>=54&&hit(role),'消息角色被压缩或遮挡');
        }
        const controls=[...host.querySelectorAll('input,button,select,textarea')].filter(el=>visible(el)&&!el.disabled);
        for(const element of [controls[0],controls.at(-1)]){
          element?.scrollIntoView({block:'nearest',behavior:'instant'});
          verify(hit(element),'首末控件不可达 '+(element?.ariaLabel||element?.name||element?.innerText));
        }
        host.scrollTop=0;
        if(innerWidth>760){
          verify(hit(card(stage==='input'?'start':'middle')),'详情遮挡选中节点');
          window.checkWorkflowGeometry('展开详情后',{fit:true});
        }
      }
    }else{
      verify(hit(card('start'))&&hit(card('middle'))&&hit(card('end')),'卡片中心不可点击');
      verify(hit(toggle),'无法打开节点库');
    }
    await delay(65);
    const rect=box(host);
    verify(visible(host)&&rect.left>=-1&&rect.right<=innerWidth+1&&rect.top>=-1&&rect.bottom<=innerHeight+1,'工作区越界');
    verify(root.scrollWidth<=innerWidth+1,'页面横向溢出');
    if(stage!=='canvas')verify(host.scrollWidth<=host.clientWidth+1,'面板横向溢出');
    return {stage,theme,width:innerWidth,height:innerHeight,issues:[...issues,...faults],geo,rect:rect.toJSON(),
      content:[host.clientWidth,host.scrollWidth,host.clientHeight,host.scrollHeight]};
  };
})();
'节点视口检查就绪';
