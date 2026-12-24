/* Run using gstack browse eval; results in document.body.dataset.ponyContacts. */
(async()=>{
  const assert=(ok,label)=>{if(!ok)throw Error(label);};
  assert(location.hostname==='127.0.0.1'&&location.port==='8768','Use the disposable browser fixture');
  if(AnalysisMode.active()!=='standard') DesktopWorkbench.setMode('hall');
  showView('analysis');
  await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));
  DesktopPoll.stop();
  assert(AnalysisMode.active()==='standard'&&!matchMedia('(prefers-reduced-motion: reduce)').matches,'Use ordinary mode with motion');
  delete document.body.dataset.ponyContacts;
  const office=window.PonyOffice;
  const inside=(point,box,pad=2)=>point.x>=box.left-pad&&point.x<=box.right+pad&&point.y>=box.top-pad&&point.y<=box.bottom+pad;
  const project=(node,x=0,y=0)=>new DOMPoint(x,y).matrixTransform(node.getScreenCTM());
  const distance=(a,b)=>Math.hypot(a.x-b.x,a.y-b.y);
  const stations=new Map();
  for(const screen of document.querySelectorAll('.office-stage .office-screen[data-office-role]')){
    const id=screen.dataset.officeRole;
    if(id==='assistant')continue;
    const desk=screen.parentNode,character=document.querySelector(`[data-pony="${id}"]`);
    const hand=side=>character.querySelector(`.whale-arm-${side} .whale-hand`);
    stations.set(id,{character,keyboard:desk.querySelector('.office-keyboard'),mouse:desk.querySelector('.office-mouse'),
      left:hand('left'),right:hand('right'),back:character.querySelector('.whale-back')});
  }
  assert(stations.size===6,'All six computer stations are required');
  const task={id:'device-contact-check',status:{state:'working'}};
  const typed=new Set(),pointed=new Set(),facing=new Set();
  let keyboard=0,rightKeys=0,mouse=0,clicks=0,idle=0,working=0,asleep=0,maxNodes=0,minNodes=Infinity,maxError=0;
  let leftTaps=0,rightTaps=0;
  office.reset();
  for(let i=0;i<220;i++){
    if(i===70){
      // Restore a running task to seat all six roles. Only the normal task
      // adapter drives this test, and the renderer supplies every hand pose.
      office.reset(task.id,true);
      office.sync(task,[...stations.keys()].map((step,index)=>({seq:index+1,kind:'step',step,status:'running',label:'输入设备接触验收'})));
    }
    const snap=office.snapshot();
    for(const a of snap.actors.filter(a=>a.present&&a.pose==='seated'&&a.id!=='assistant')){
      const station=stations.get(a.id),{character,left,right,back}=station;
      const {operation,leftBusy,rightBusy,mood,contacts}=character.dataset;
      if(mood==='打瞌睡'){
        assert(a.screen==='sleep'&&operation==='观察屏幕',a.id+' sleeping at an active device');
        asleep++;continue;
      }
      const {sit}=JSON.parse(contacts);
      assert(sit===1&&back&&character.querySelector('.whale-head'),a.id+' missing seated head');
      if(back.getAttribute('display')!=='none'&&Number(back.getAttribute('opacity'))>.9)facing.add(a.id);
      if(i>=70)assert(a.taskId===task.id&&a.state==='running'&&a.screen==='task',a.id+' missing restored task');
      if(leftBusy==='false'){
        assert(inside(project(left),station.keyboard.getBoundingClientRect()),a.id+' left palm lost the keyboard during '+operation);
        keyboard++;
        if(i>=70)working++;else idle++;
      }
      if(station.mouse.dataset.click==='true'){
        assert(rightBusy==='false'&&operation==='操作鼠标',a.id+' clicked before reaching the mouse');
        clicks++;
      }
      if(rightBusy==='true')continue;
      const point=project(right);
      if(operation==='交替输入'){
        assert(inside(point,station.keyboard.getBoundingClientRect()),a.id+' right palm lost the keyboard');
        if(i>=70&&leftBusy==='false'){
          // Map the actual palms back into desk units. A still image would pass
          // a bounding-box check, but cannot alternate the two strokes.
          const inverse=station.keyboard.getScreenCTM().inverse();
          const l=project(left).matrixTransform(inverse),r=point.matrixTransform(inverse);
          assert(Math.abs(l.x-WhaleMotion.desk.keyboard.left.x)<.1&&Math.abs(r.x-WhaleMotion.desk.keyboard.right.x)<.1,a.id+' slipped sideways on the keyboard');
          const keyY=WhaleMotion.desk.keyboard.left.y;
          assert(Math.min(l.y,r.y)>keyY-1.1&&Math.abs(Math.max(l.y,r.y)-keyY)<.1,a.id+' lifted both hands or missed a key');
          if(l.y < keyY-.4)leftTaps++;
          if(r.y < keyY-.4)rightTaps++;
        }
        rightKeys++;if(i>=70)typed.add(a.id);
      }else if(operation==='操作鼠标'){
        assert(inside(point,station.mouse.getBoundingClientRect()),a.id+' right palm lost the mouse');
        const error=distance(point,project(station.mouse,WhaleMotion.desk.mouse.x,WhaleMotion.desk.mouse.y));
        maxError=Math.max(maxError,error);mouse++;
        assert(error<.1,a.id+' palm and mouse center differ by '+error+'px');
        if(i>=70)pointed.add(a.id);
      }
    }
    const count=document.querySelectorAll('.pony-office *').length;
    maxNodes=Math.max(maxNodes,count);minNodes=Math.min(minNodes,count);
    await new Promise(r=>setTimeout(r,100));
  }
  assert(keyboard>20&&rightKeys>20&&mouse>5&&clicks>0&&idle&&working&&asleep,'Missing device, idle, sleep or task coverage');
  assert(leftTaps>5&&rightTaps>5,'Missing alternate keyboard strokes');
  assert(facing.size===6&&typed.size===6&&pointed.size===6,'Each stationed character must face the monitor, type and reach the mouse');
  const result={keyboardSamples:keyboard,rightKeySamples:rightKeys,leftTaps,rightTaps,mouseSamples:mouse,clicks,maxError,idle,working,asleep,DOMNodes:[minNodes,maxNodes],note:'Live SVG screen coordinates during idle and task actions'};
  document.body.dataset.ponyContacts=JSON.stringify(result);
})().catch(error=>{document.body.dataset.ponyContacts=JSON.stringify({error:error.message});});
