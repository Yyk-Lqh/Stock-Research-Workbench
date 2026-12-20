/* Exercise the canvas UI through gstack browse against the disposable console. */
(() => {
  if(location.origin!=='http://127.0.0.1:18806')throw Error('Use the disposable canvas fixture');
  const assert=(value,message)=>{if(!value)throw Error(message);};
  const wait=async(check,message)=>{
    for(let i=0;i<260;i++){
      const value=check();if(value)return value;
      await new Promise(resolve=>setTimeout(resolve,60));
    }
    throw Error(message);
  };
  const stage=async name=>{
    window.canvasQA={stage:name};
    await wait(()=>window.canvasContinue===name,`Screenshot gate timed out: ${name}`);
  };
  const board=()=>$('desktop-workflow-canvas'), menu=()=>board().querySelector('.canvas-context-menu');
  const card=id=>board().querySelector(`[data-workflow-node="${id}"]`);
  const graph=()=>DesktopWorkbench.canvasSnapshot().graph;
  const tool=id=>document.querySelector(`[data-canvas-tool="${id}"]`);
  const click=(host,caption)=>{
    const item=[...host.querySelectorAll('button')].find(node=>node.firstElementChild?.textContent===caption||node.textContent.trim()===caption);
    assert(item&&!item.disabled,`Missing action ${caption}`);item.click();
  };
  const center=node=>{const b=node.getBoundingClientRect();return {x:b.x+b.width/2,y:b.y+b.height/2};};
  const area=(x,y)=>{const b=board().getBoundingClientRect();return {x:b.x+b.width*x,y:b.y+b.height*y};};
  const world=({x,y})=>{
    const b=board().getBoundingClientRect();
    const transform=new DOMMatrix(getComputedStyle($('desktop-workflow-surface')).transform);
    return {x:(x-b.x-transform.e)/transform.a,y:(y-b.y-transform.f)/transform.a,zoom:transform.a};
  };
  const at=(item,position)=>Math.abs(item.x-position.x)<1&&Math.abs(item.y-position.y)<1;
  const pointer=(el,type,{x,y},options)=>el.dispatchEvent(new PointerEvent(type,{clientX:x,clientY:y,pointerId:1,button:0,bubbles:true,cancelable:true,...options}));
  const right=(el,{x,y})=>el.dispatchEvent(new MouseEvent('contextmenu',{clientX:x,clientY:y,button:2,bubbles:true,cancelable:true}));
  const keys=(element,key,options={})=>element.dispatchEvent(new KeyboardEvent('keydown',{key,bubbles:true,cancelable:true,...options}));
  function drag(el,from,to,release=el,options={}) {
    const capture=release.setPointerCapture;release.setPointerCapture=()=>{};
    try {
      pointer(el,'pointerdown',from,options);pointer(release,'pointermove',to,options);pointer(release,'pointerup',to,options);
    } finally {release.setPointerCapture=capture;}
  }
  const newNode=(kind,id,x,y,config)=>({id,position:{x,y},data:{type:kind,label:WorkflowNodeUI.label(kind),config}});
  const edge=(source,target,output='value')=>({source,target,output});
  const runDialog=()=>document.querySelector('[data-workflow-run-form][open]');
  const name='画布交互验收';
  const storage='canvas-actions-reload';
  const flowCard=()=>[...document.querySelectorAll('.wfcat-card')].find(el=>el.querySelector('h3')?.textContent===name);
  const row=caption=>click(menu(),caption);
  const body=()=>board().querySelector('.canvas-note textarea');
  const activeNote=()=>board().querySelector('[data-canvas-note][data-active]');
  const format=label=>board().querySelector(`.canvas-note-tools [aria-label="${label}"]`);
  const focus=()=>board().focus({preventScroll:true});
  async function verifyFirstVisit(){
    const visit=value=>ConsoleNavigation.navigate('workflow-'+value);
    const frame=()=>new Promise(requestAnimationFrame);
    const transform=()=>$('desktop-workflow-surface').style.transform;
    visit('catalog');
    await wait(()=>document.querySelector('.wfcat-card h3')?.checkVisibility(),'流程目录没有加载');
    await frame();await frame();
    visit('canvas');
    await wait(()=>card('prediction')?.checkVisibility()&&card('delivery'),'默认分析画布未打开');
    await frame();await frame();
    const left=document.querySelector('.desktop-flow-palette').getBoundingClientRect().right;
    const right=$('desktop-workflow-inspector').getBoundingClientRect().left;
    const rects=graph().nodes.map(node=>card(node.id).getBoundingClientRect());
    const margins=[Math.min(...rects.map(r=>r.left))-left,right-Math.max(...rects.map(r=>r.right))].map(Math.round);
    assert(rects.length===10&&left&&margins.every(gap=>gap>0),'首次打开画布被面板挡住 '+margins.join('/'));
    await stage('first-fit');
    const fitted=transform();
    document.querySelector('[data-viewport-action=zoom-out]').click();
    const manual=transform();
    assert(manual!==fitted,'缩放没有更新');
    visit('catalog');await frame();visit('canvas');await frame();await frame();
    assert(transform()===manual,'离开目录后重置了手动视口');
    sessionStorage.setItem(storage+'.margins',JSON.stringify(margins));
  }
  window.verifyCanvasNarrow=()=>{
    const canvas=board().getBoundingClientRect();
    assert(tool('note').getBoundingClientRect().height>0,'Toolbar is missing');
    right(board(),area(.994,.992));
    const rect=menu().getBoundingClientRect();
    assert(rect.right<=canvas.right+1&&rect.bottom<=canvas.bottom+1&&rect.width>0,'Menu is clipped');
    keys(document.activeElement,'Escape');
    focus();keys(board(),'F10',{shiftKey:true});
    assert(!menu().hidden && menu().contains(document.activeElement),'Keyboard did not open or focus the menu');
    const first=document.activeElement;keys(first,'ArrowDown');
    assert(document.activeElement!==first,'Arrow key did not move in the menu');
    keys(document.activeElement,'Escape');assert(menu().hidden && document.activeElement===board(),'Escape did not close the menu and return focus');
    const edge=board().querySelector('[data-edge-id]');
    edge.focus();keys(edge,'Enter');
    assert(document.activeElement.dataset.edgeId===edge.dataset.edgeId,'Redrawing the selected connection lost keyboard focus');
    tool('note').click();
    const formats=board().querySelector('.canvas-note-tools').getBoundingClientRect();
    assert(formats.width>0&&formats.right<=canvas.right+1&&formats.bottom<=canvas.bottom+1,'Annotation toolbar is clipped');
    keys(body(),'Escape');
    return {width:innerWidth,menu:true,toolbar:true,edgeFocus:true};
  };
  window.canvasQA={stage:'starting'};
  (async()=>{
    await wait(()=>memoryKey&&$('workflow-canvas-nav'),'Console did not initialize');
    const saved=sessionStorage.getItem(storage);
    DesktopWorkbench.setMode('focus');
    if(saved) {
      WorkflowChat.showDirectory();(await wait(flowCard,'Saved workflow did not load')).click();
      await wait(()=>board().querySelector('[data-canvas-note]'),'Annotation did not restore');
      assert(JSON.stringify(graph().canvas)===saved,'Annotations or comments changed after save and refresh');
      const pin=board().querySelector('[data-comment-id]');pin.click();
      assert(board().querySelector('.canvas-comment-panel').textContent.includes('确认测试范围'),'Comment did not reopen');
      click(board().querySelector('.canvas-comment-panel'),'关闭');
      const note=board().querySelector('.canvas-note-text');
      assert(note.querySelector('strong')?.textContent==='上线检查' && note.querySelector('li'),'Markdown was not rendered');
      assert(!note.querySelector('img,a[href^="javascript:"]'),'Annotation rendered unsafe markup');
      board().querySelector('[data-canvas-note]').scrollIntoView({block:'nearest'});
      right(board(),area(.28,.82));row('测试运行');
      const whole=await wait(runDialog,'Full workflow test did not show its input form');
      whole.querySelector('[name=message]').value='画布测试';
      const parameter=whole.querySelector('[name=subject]') || [...whole.querySelectorAll('input')].find(item=>item.required);
      if(parameter)parameter.value='测试标的';
      whole.querySelector('form').requestSubmit();
      await wait(()=>$('desktop-node-runtime').textContent.includes('画布测试'),'Workflow did not execute from the menu');
      document.querySelector('[data-workflow-surface="edit"]').click();
      right(card('brief'),center(card('brief')));row('运行此步骤');
      const single=await wait(()=>document.querySelector('dialog[open] [name=request]')?.closest('dialog'),'Single-node debug did not open');
      assert(single.textContent.includes('必填参数')&&single.textContent.includes('subject'),'Required debug input was not explained');
      single.querySelector('[name=request]').value=JSON.stringify({message:'单步测试',parameters:{subject:'测试标的'}});
      single.querySelector('form').requestSubmit();
      await wait(()=>$('desktop-node-runtime').textContent.includes('单步测试'),'Single-step execution result missing');
      if(single.open)single.close();
      document.querySelector('[data-workflow-surface="edit"]').click();
      const model=DesktopWorkbench.canvasSnapshot().definition, invalid=graph();
      invalid.edges.push(edge('brief','entry'));
      DesktopWorkbench.useDefinition({...model,id:'canvas-invalid',graph:invalid});WorkflowChat.showCanvas();
      focus();keys(board(),'r',{altKey:true});
      const problem=await wait(()=>document.querySelector('dialog.workflow-issues[open]'),'Invalid flow test did not show issues');
      assert(!runDialog(),'Invalid graph reached execution');
      assert(problem.querySelector('.desktop-flow-issue'),'Issue has no node or edge navigation');
      click(problem,'关闭');sessionStorage.removeItem(storage);
      const detached=graph();detached.edges.pop();
      const pending=detached.nodes.slice(0,2).map(node=>[node.id,{...node.data,label:'待修改 '+node.id}]);
      detached.nodes.push(newNode('tool','query',1150,145,{tool:'synthetic',arguments:{subject:{source:'entry.message'}}}));
      DesktopWorkbench.useDefinition({...model,id:'canvas-editors',graph:detached,draft_edits:pending});
      WorkflowChat.showCanvas();DesktopWorkbench.fitCanvas();
      const previousConfirm=window.confirm;
      try {
        window.confirm=()=>true;
        right(card('entry'),center(card('entry')));row('删除');
        assert(card('entry')&&graph().nodes.find(item=>item.id==='query').data.config.arguments.subject.source==='entry.message',
          '删除唯一入口丢失了工具变量配置');
        const first=card('entry').getBoundingClientRect(), last=card('query').getBoundingClientRect();
        drag(board(),{x:first.left-5,y:first.top-5},{x:last.right+5,y:first.bottom+5},board(),{shiftKey:true});
        assert(board().querySelectorAll('.box-selected').length===4,'未选中待删除的四个节点');
        focus();keys(board(),'Delete');
        assert(!graph().nodes.length&&!DesktopWorkbench.canvasSnapshot().edits.length,'旧表单残留在空画布中');
        $('desktop-workflow-undo').click();
        const restored=DesktopWorkbench.canvasSnapshot();
        assert(restored.graph.nodes.length===4&&restored.edits.length===2&&restored.edits.every(([id,item])=>item.label==='待修改 '+id),
          '撤销批量删除后未恢复两个独立表单');
      }finally{window.confirm=previousConfirm;}
      const routed={version:2,nodes:[
        newNode('input','entry',60,130,{fields:[]}),
        newNode('template','brief',680,130,{template:'{{entry.message}}'}),
        newNode('output','reply',370,130,{source:'brief.value',format:'text'})
      ],edges:[edge('entry','brief'),edge('brief','reply')]};
      DesktopWorkbench.useDefinition({...model,id:'canvas-routes',graph:routed,draft_edits:[]});
      WorkflowChat.showCanvas();DesktopWorkbench.fitCanvas();
      const sample=checkWorkflowGeometry('绕开中间卡片',{fit:true});
      const line=()=>board().querySelector('path[data-source="entry"][data-target="brief"]');
      const firstRoute=line().getAttribute('d');
      assert(firstRoute.includes(' Q '),'被挡住的直线没有绕行');
      const stable=card('entry'), originalLine=line(), firstButton=originalLine.parentElement.querySelector('[data-edge-insert]');
      const verifyCenter=()=>{
        const p=line(), middle=p.getPointAtLength(p.getTotalLength()/2).matrixTransform(p.getScreenCTM());
        const actual=center(p.parentElement.querySelector('[data-edge-insert]'));
        assert(Math.hypot(middle.x-actual.x,middle.y-actual.y)<1.2,'连线中点按钮与路径错位');
      };
      for(let i=0;i<10;i++){
        const id=i%2?'entry':'brief';card(id).click();
        assert(card(id).classList.contains('selected')&&$('desktop-workflow-inspector').dataset.node===id,'选中状态未同步到详情');
      }
      assert(stable===card('entry') && originalLine===line() && firstButton.isConnected,'仅切换节点时重建了卡片和连线');
      for(const deltaY of [40,-40]){
        board().dispatchEvent(new WheelEvent('wheel',{clientX:800,clientY:530,deltaY,bubbles:true,cancelable:true}));
        verifyCenter();checkWorkflowGeometry('缩放后');
      }
      DesktopWorkbench.fitCanvas();verifyCenter();
      await stage('routed');
      const grab=center(card('reply'));
      const capture=board().setPointerCapture;
      board().setPointerCapture=()=>{};
      try{
        pointer(card('reply'),'pointerdown',grab);
        for(const dy of [220,8,215,6,220]){
          pointer(board(),'pointermove',{x:grab.x,y:grab.y+dy});
          checkWorkflowGeometry('连续拖动 '+dy);verifyCenter();
          assert(line()===originalLine && line().getAttribute('d').includes(dy>100?' C ':' Q '),'连线未随遮挡位置即时恢复');
        }
        pointer(board(),'pointerup',{x:grab.x,y:grab.y+220});
      }finally{board().setPointerCapture=capture;}
      checkWorkflowGeometry('移开第三张卡片后');
      verifyCenter();
      assert(line().getAttribute('d').includes(' C '),'移开第三张卡片后未恢复直接连线');
      $('desktop-workflow-undo').click();
      checkWorkflowGeometry('撤销移动后');
      assert(line().getAttribute('d')===firstRoute,'撤销未还原原始路径 '+firstRoute+' / '+line().getAttribute('d'));
      $('desktop-workflow-redo').click();
      checkWorkflowGeometry('重做移动后');
      assert(line().getAttribute('d').includes(' C '),'重做未恢复直接连线');
      const named={version:2,nodes:[
        newNode('input','entry',60,300,{fields:[]}),
        newNode('llm','research',365,300,{format:'text',messages:[{role:'user',mode:'plain',content:'{{entry.message}}'}]}),
        newNode('output','reply',705,100,{format:'json',fields:[{name:'summary',type:'text',required:true}]})
      ],edges:[edge('entry','research'),{...edge('research','reply','text'),input:'summary'}]};
      DesktopWorkbench.useDefinition({...model,id:'canvas-named',graph:named,draft_edits:[]});
      WorkflowChat.showCanvas();DesktopWorkbench.fitCanvas();
      const namedRoute=checkWorkflowGeometry('LLM 底部命名输出到右上字段',{fit:true});
      assert(card('entry').querySelector('.workflow-card-summary')?.textContent.includes('message'),'未配置附加字段时应显示入口默认消息');
      const port=card('research').querySelector('.out[data-port="text"].connected');
      const span=board().querySelector('path[data-source="research"][data-target="reply"]');
      const start=span.getPointAtLength(0).matrixTransform(span.getScreenCTM());
      assert(port&&Math.hypot(start.x-center(port).x,start.y-center(port).y)<1,'命名输出连线没有从 text 端口引出');
      await stage('named');
      window.canvasQA={stage:'passed',reload:true,comment:true,singleRun:true,fullRun:true,blocked:true,
        multiMove:true,multiDelete:true,restoredDrafts:2,inputProtected:true,findNode:true,layout:true,sample,namedRoute,stableSelections:10,
        firstVisit:JSON.parse(sessionStorage.getItem(storage+'.margins'))};
      sessionStorage.removeItem(storage+'.margins');
      return;
    }
    await verifyFirstVisit();
    DesktopWorkbench.useDefinition(null,{empty:true});WorkflowChat.showCanvas();
    const nodes=[newNode('input','entry',70,145,{fields:[{name:'subject',type:'text',required:true}]}),
      newNode('template','brief',410,145,{template:'{{entry.message}}'}),newNode('output','reply',760,145,{source:'brief.value',format:'text'})];
    const importField=$('desktop-workflow-file'), files=new DataTransfer();
    files.items.add(new File([JSON.stringify({version:2,nodes,edges:[edge('entry','brief'),edge('brief','reply')]})],'canvas.json'));
    importField.files=files.files;importField.dispatchEvent(new Event('change',{bubbles:true}));
    await wait(()=>card('reply'),'Could not open canvas fixture');
    if(!$('desktop-workflow-inspector').hidden)$('desktop-node-close').click();
    if(!$('workflow-node-library').hidden)$('workflow-library-toggle').click();
    DesktopWorkbench.fitCanvas();
    const combined=tool('select');
    assert(tool('note').title==='添加注释' && !tool('pan') && combined.getAttribute('aria-label')==='选择与平移',
      'Selection and pan should use one toolbar control');
    await stage('rail');
    const from=area(.27,.70), to={x:from.x+53,y:from.y+40}, previous=world(from);
    drag(board(),from,to);
    assert(at(world(to),previous),'Dragging empty canvas did not pan');
    const cardPoint=center(card('entry')), position=graph().nodes[0].position;
    drag(card('entry'),cardPoint,{x:cardPoint.x+24,y:cardPoint.y+22},board());
    assert(!at(graph().nodes[0].position,position) && at(world(to),previous),'Dragging a node should move the node without panning');
    $('desktop-workflow-undo').click();
    focus();keys(board(),' ');
    const grab=center(card('entry')), target={x:grab.x-20,y:grab.y-12}, before=world(grab);
    drag(card('entry'),grab,target,board());
    board().dispatchEvent(new KeyboardEvent('keyup',{key:' ',bubbles:true}));
    assert(at(world(target),before) && at(graph().nodes[0].position,position),'Holding Space over a node should pan without moving the node');

    const box = options => {
      const cards=[card('entry'),card('brief')].map(item=>item.getBoundingClientRect());
      drag(board(),{x:cards[0].left-12,y:Math.min(...cards.map(item=>item.top))-12},
        {x:cards[1].left+15,y:Math.min(...cards.map(item=>item.bottom))-12},board(),options);
      assert(board().querySelectorAll('.box-selected').length===2,'Marquee did not select both nodes');
    };
    box({shiftKey:true});
    assert(combined.getAttribute('aria-pressed')==='false','Shift should only enable marquee for one gesture');
    drag(board(),from,from);
    assert(!board().querySelector('.box-selected'),'Clicking empty canvas should clear selection');
    combined.click();
    assert(combined.getAttribute('aria-pressed')==='true','The combined control should enable marquee without a keyboard');
    box({pointerType:'touch'});
    const baseline=graph(), original=JSON.stringify(baseline);
    const point=center(card('brief'));
    drag(card('brief'),point,{x:point.x+36,y:point.y+24},board());
    const positions=graph().nodes.map(({position},i)=>({x:position.x-baseline.nodes[i].position.x,y:position.y-baseline.nodes[i].position.y}));
    assert(positions[0].x>0&&positions[0].y>0&&at(positions[0],positions[1])&&at(positions[2],{x:0,y:0}),'框选节点未整体移动');
    keys(card('brief'),'ArrowRight',{shiftKey:true});
    assert(graph().nodes.slice(0,2).every((item,i)=>at(item.position,{x:baseline.nodes[i].position.x+positions[i].x+32,y:baseline.nodes[i].position.y+positions[i].y})),
      '方向键未同步移动选区');
    await stage('selection');
    $('desktop-workflow-undo').click();$('desktop-workflow-undo').click();
    assert(JSON.stringify(graph())===original,'整体移动未按操作次数撤销');
    box({shiftKey:true});
    const oldConfirm=window.confirm;
    try{
      let warning='';
      window.confirm=value=>{warning=value;return false;};
      focus();keys(board(),'Delete');
      assert(warning.includes('2 个节点')&&warning.includes('2 条连线')&&warning.includes('需检查变量引用')&&JSON.stringify(graph())===original,
        '取消批量删除时内容发生变化或没有影响提示');
      window.confirm=()=>true;
      tool('more').click();row('删除选中节点');
      assert(graph().nodes.length===1&&graph().nodes[0].id==='reply'&&!graph().edges.length,'删除选区未清理相关连线');
      $('desktop-workflow-undo').click();
      assert(JSON.stringify(graph())===original,'批量删除撤销未恢复全部节点和连线');
      $('desktop-workflow-redo').click();
      assert(graph().nodes.length===1&&!graph().edges.length,'批量删除重做失败');
      $('desktop-workflow-undo').click();
    }finally{window.confirm=oldConfirm;}
    keys(board(),'Escape');
    assert(combined.getAttribute('aria-pressed')==='false','Escape should restore the combined tool');
    tool('more').click();row('自动排列节点');
    assert(JSON.stringify(graph())!==original&&JSON.stringify(graph().edges)===JSON.stringify(baseline.edges),'自动排布无效或修改了连线');
    $('desktop-workflow-undo').click();
    assert(JSON.stringify(graph())===original,'自动排布未完整撤销');
    focus();keys(board(),'f',{ctrlKey:true});
    const finder=document.querySelector('dialog[open][aria-label="查找画布节点"]');
    const search=finder.querySelector('input');
    const kind=finder.querySelector('select');
    kind.value=graph().nodes.find(node=>node.id==='brief').data.type;
    kind.dispatchEvent(new Event('change'));
    assert(finder.querySelectorAll('[data-find-node]').length===graph().nodes.filter(n=>n.data.type===kind.value).length,
      '画布查找未筛选节点类型');
    search.value='BRIEF';search.dispatchEvent(new Event('input'));
    assert(finder.querySelectorAll('[data-find-node]').length===1,'画布查找未匹配节点 ID');
    keys(search,'ArrowDown');
    assert(document.activeElement.dataset.findNode==='brief','方向键没有定位查找结果');
    keys(document.activeElement,'ArrowUp');
    assert(document.activeElement===search,'没有返回查找框');
    await stage('find-node');
    keys(search,'Enter');
    assert(!finder.open&&card('brief').classList.contains('selected')&&JSON.stringify(graph())===original,'定位未选中目标或修改了草稿');
    tool('find').click();
    const another=document.querySelector('dialog.workflow-node-find[open]');
    assert(another && !another.querySelector('input').value,'查找入口没有重置关键词');
    another.close();
    DesktopWorkbench.fitCanvas();
    const blank=area(.25,.72);
    right(board(),blank);assert(!menu().hidden&&menu().textContent.includes('Alt + R')&&!menu().textContent.includes('更改节点'),'Wrong blank menu');
    await stage('blank-menu');row('添加节点');
    $('workflow-node-library').querySelector('[data-node-type="template"]').click();
    const added=graph().nodes.find(node=>!nodes.some(item=>item.id===node.id));
    assert(at(added.position,world(blank))&&$('desktop-workflow-inspector').dataset.node===added.id,'New node did not land at the open point');
    $('desktop-workflow-undo').click();
    if(!$('desktop-workflow-inspector').hidden)$('desktop-node-close').click();
    if(!$('workflow-node-library').hidden)$('workflow-library-toggle').click();
    const feedback=area(.56,.72);right(board(),feedback);row('添加评论');
    const form=board().querySelector('.canvas-comment-panel');form.querySelector('textarea').value='确认测试范围';form.requestSubmit();
    assert(at(graph().canvas.comments[0],world(feedback)),'Comment was not attached to its canvas point');
    const notePoint=area(.31,.22);right(board(),notePoint);row('添加注释');
    assert(document.activeElement===body()&&at(graph().canvas.notes[0],world(notePoint)),'Note did not open at its canvas point');
    body().value='上线检查\n资料来源\n检查输出是否对应输入';
    body().setSelectionRange(0,4);format('加粗').click();
    const offset=body().value.indexOf('资料来源');body().setSelectionRange(offset,offset+4);format('列表').click();
    format('注释背景色').value='green';format('注释背景色').dispatchEvent(new Event('change'));
    format('注释字号').value='16';format('注释字号').dispatchEvent(new Event('change'));
    const start=graph().canvas.notes[0];
    const resize=activeNote().querySelector('.canvas-note-resize'), handle=center(resize);
    drag(resize,handle,{x:handle.x+57,y:handle.y+42});
    assert(graph().canvas.notes[0].width>start.width+20,'Resizing did not persist');
    const grip=activeNote().querySelector('.canvas-note-grip'), gripPoint=center(grip);
    drag(grip,gripPoint,{x:gripPoint.x+35,y:gripPoint.y-40});
    const final=graph().canvas.notes[0];
    assert(final.x>start.x&&final.y<start.y&&final.color==='green'&&final.font===16,'Moving or styling did not persist');
    body().focus();keys(body(),'d',{ctrlKey:true});
    assert(graph().nodes.length===3,'Text shortcut affected a workflow node');
    await stage('note');
    const noteBody=body();noteBody.value+='\n补充复核事项';noteBody.dispatchEvent(new Event('input',{bubbles:true}));
    noteBody.value+=' · 第二次输入';noteBody.dispatchEvent(new Event('input',{bubbles:true}));
    focus();keys(board(),'Escape');$('desktop-workflow-undo').click();
    assert(graph().canvas.notes[0].body===final.body,'Editing session was not one undo step');
    $('desktop-workflow-redo').click();
    assert(graph().canvas.notes[0].body.includes('第二次输入'),'Redo did not restore note text');
    DesktopWorkbench.fitCanvas();
    right(card('brief'),center(card('brief')));
    assert(menu().textContent.includes('运行此步骤')&&menu().textContent.includes('更改节点')&&!menu().textContent.includes('添加注释'),'Wrong node menu');
    await stage('node-menu');row('拷贝');
    const corner=area(.992,.988);right(board(),corner);
    const bounds=menu().getBoundingClientRect(), canvas=board().getBoundingClientRect();
    assert(bounds.right<=canvas.right+1&&bounds.bottom<=canvas.bottom+1,'Menu escaped the canvas at a corner');
    row('粘贴');let clone=graph().nodes.at(-1);
    assert(clone.id!=='brief'&&at(clone.position,world(corner)),'Pasted node lost target position or independent ID');
    $('desktop-workflow-undo').click();
    focus();keys(board(),'v',{ctrlKey:true});assert(graph().nodes.length===4,'Paste shortcut did not create a node');
    $('desktop-workflow-undo').click();
    const normalizedConfig=graph().nodes.find(node=>node.id==='brief').data.config;
    right(card('brief'),center(card('brief')));row('复制');clone=graph().nodes.at(-1);
    assert(clone.id!=='brief'&&JSON.stringify(clone.data.config)===JSON.stringify(normalizedConfig),'Duplicate lost configuration');
    $('desktop-workflow-undo').click();
    const confirm=window.confirm;let affected='';
    try {
      window.confirm=message=>{affected=message;return true;};
      right(card('brief'),center(card('brief')));row('更改节点');
      $('workflow-node-library').querySelector('[data-node-type="llm"]').click();
      const replacement=graph().nodes.find(node=>node.id==='brief');
      assert(replacement.data.type==='llm'&&replacement.data.config.messages[0].role==='user'&&graph().edges.length===2,
        'Replacement did not preserve the node ID and compatible edges with the current LLM configuration');
      assert(affected.includes('无法迁移的配置')&&affected.includes('template'),'Replacement did not explain the incompatible template');
      $('desktop-workflow-undo').click();
      right(card('brief'),center(card('brief')));row('更改节点');
      $('workflow-node-library').querySelector('[data-node-type="output"]').click();
      assert(affected.includes('移除连线')&&affected.includes('brief.value'),'Replacement did not identify references and edges');
      assert(graph().edges.length===1,'Incompatible edge was kept');$('desktop-workflow-undo').click();
      right(card('brief'),center(card('brief')));row('删除');
      assert(affected.includes('需检查变量引用')&&!card('brief')&&!graph().edges.length,'Node deletion did not remove links and locate the dependent');
      $('desktop-workflow-undo').click();assert(card('brief')&&graph().edges.length===2,'Undo did not restore deleted node and links');
    } finally {window.confirm=confirm;}
    board().querySelector('.canvas-note-text').click();
    body().value+='\n<img src=x> [测试](javascript:alert)';
    keys(body(),'Escape');
    const persisted=JSON.stringify(graph().canvas);
    $('desktop-workflow-save').click();
    const dialog=await wait(()=>document.querySelector('dialog.workflow-chat-dialog[open]'),'Save dialog did not open');
    dialog.querySelector('[name=name]').value=name;dialog.querySelector('form').requestSubmit();
    await wait(flowCard,'Flow did not persist');sessionStorage.setItem(storage,persisted);
    window.canvasQA={stage:'reload'};
  })().catch(error=>{window.canvasQA={stage:'failed',message:error.message,stack:error.stack};});
})();
