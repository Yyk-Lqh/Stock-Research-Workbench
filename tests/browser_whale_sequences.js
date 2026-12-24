/* gstack /browse only. Load browser_whale_gallery.js and browser_whale_performance.js
 * first. Step the office's existing rAF callback in a disposable ordinary view,
 * retain copies of selected SVG layers and show them via WhaleSequence.show().
 * No edits to production globals survive a capture. Does not submit a task. */
(() => {
  if(!['127.0.0.1','localhost'].includes(location.hostname)||!['8768','18948'].includes(location.port))
    throw Error('Requires an isolated console.');
  if(AnalysisMode.active()!=='standard'||!PonyFloor.hall)throw Error('Open a desktop hall first');
  const {sheet,text,svg}=WhaleGallery;
  const stage=document.querySelector('.office-stage > svg');
  const doors=stage.querySelector('.office-door-panel').parentElement.parentElement;
  const frontDoor=stage.querySelector('.office-door-front-leaf').parentElement;
  let serial=0;
  const images=new Map();
  const assert=(value,msg)=>{if(!value)throw Error(msg)};
  const visible=id=>stage.querySelector(`[data-pony-portal="${id}"]`);
  const desktop=(kind,id)=>stage.querySelector(`[data-office-${kind}="${id}"]`);
  const getBox=(a,mode)=>{
    if(mode==='door')return [PonyDoor.frame.x-9,PonyDoor.frame.y-9,195,151];
    if(mode==='hands')return [a.deskX-67,a.deskY-39,135,102];
    if(mode==='mouse')return [a.deskX+11,a.deskY-20,58,47];
    if(mode==='face')return [a.x-56,a.y-120,112,130];
    return [a.deskX-96,a.deskY-132,192,244];
  };
  function save(key,label,a,mode='desk'){
    if(images.has(key))return;
    const panel=svg('svg',{viewBox:getBox(a,mode).join(' ')});
    const clone=e=>panel.append(e.cloneNode(true));
    const actor=visible(a.id),desk=desktop('desk',a.id),chair=desktop('chair',a.id);
    clone(stage.querySelector('defs'));
    if(mode==='door'){
      clone(doors);clone(actor);clone(frontDoor);
      panel.querySelector('.office-door-frame').setAttribute('fill','#aeb9c3');
      panel.querySelector('.office-floor-caption')?.remove();
    }else if(mode==='face')clone(actor);
    else for(const n of actor.parentElement.children)if(n===desk||n===actor||n===chair)clone(n);
    // Omit cropped desk labels at the edge of the two close-ups. The full
    // chair, door and work panels keep all the original scene layers.
    if(mode==='hands'||mode==='mouse'){
      panel.querySelector('.hall-seat-plate')?.remove();
      panel.querySelector('.hall-aux-screen')?.remove();
    }
    const prefix=`seq${serial++}-`;
    // Give clips and gradient references their own scope in the contact sheet.
    for(const node of panel.querySelectorAll('[id]'))node.id=prefix+node.id;
    for(const node of panel.querySelectorAll('[fill],[filter],[clip-path],[href]')){
      for(const key of ['fill','filter','clip-path','href']){
        const value=node.getAttribute(key);
        if(value?.startsWith('url(#'))node.setAttribute(key,value.replace('url(#','url(#'+prefix));
        else if(key==='href' && value?.startsWith('#'))node.setAttribute(key,'#'+prefix+value.slice(1));
      }
    }
    images.set(key,{panel,label});
  }
  function capture() {
    images.clear();
    const tick=PonyFloor.Floor.prototype.tick, request=window.requestAnimationFrame;
    const task={id:'whale-motion-study',metadata:{mode:'standard',request:{subject:'隔离验收',notify:false}},status:{state:'working'}};
    const event=(seq,step,status)=>({seq,kind:'step',label:'动作验收 · 模拟任务',step,status});
    let floor,play,stamp=performance.now(),frameCount=0;
    // Keep non-office callbacks on their original clock.
    PonyOffice.view('paused');
    window.requestAnimationFrame=cb=>{
      if(cb.name==='frame' && String(cb).includes('floor.tick')){play=cb;return 0}
      return request.call(window,cb);
    };
    PonyFloor.Floor.prototype.tick=function(dt,reduced){
      floor=this;
      return tick.call(this,dt,reduced,false);
    };
    const advance=()=>{
      assert(play,'Missing office frame');
      const current=play;play=null;
      current(stamp+=1000/60);
      frameCount++;
    };
    const start=()=>{
      PonyOffice.view('analysis');
      advance();advance();
    };
    try{
      PonyOffice.reset(task.id,false);
      PonyOffice.sync(task,[event(1,'prediction','running')]);
      start();
      const a=floor.actors.find(a=>a.id==='prediction');
      let slept=0,worked=0,returned=false,strideAt,walkStart;
      for(let i=0;i<6000;i++){
        const job=floor.motion(a.id), act=a.doorAction;
        if(strideAt==null && job?.stage==='walk' && !job.exit && a.speed>80 && Math.abs(a.dx)>.98 &&
           !a.trace?.ahead.length && !a.trace?.past.length && Math.cos(a.phase)>.98){
          strideAt=a.phase;walkStart=floor.time;
        }
        if(strideAt!=null && !images.has('walk6')){
          for(let k=0;k<7;k++)if(a.phase-strideAt>=k*Math.PI/3)
            save('walk'+k,`青漪   ${(floor.time-walkStart).toFixed(2)} s`,a,'face');
        }
        if(act?.side==='inside'){
          const elapsed=job.doorAction.elapsed, closing=act.closing;
          const keys=closing?[.72,1.27,1.96,2.5,3.2]:[.1,.81,1.17,1.87,2.45];
          const names=closing?['转向门把','握住','拉回门扇','合拢','松手']:['停稳','伸手','握住','推开门扇','开到位'];
          keys.forEach((t,k)=>{
            if(elapsed>=t)save((closing?'close':'open')+k,`${names[k]}   ${t.toFixed(2)} s`,a,'door');
          });
        }
        if(job?.exit && ['walk','cross'].includes(job.stage) && floor.door===1){
          const offset=a.x-PonyDoor.frame.x;
          [104,81,52,29,2].forEach((x,k)=>{
            if(offset<=x)save('pass'+k,['离开把手','贴近门框','门槛内','穿过门槛','走出大厅'][k],a,'door');
          });
        }
        if(a.pose==='sitting'||a.pose==='rising'){
          const sit=a.pose==='sitting', at=job.elapsed, length=sit?.7:.55;
          [0,.22,.47,.72,.95].forEach((f,k)=>{
            if(at>=f*length)save((sit?'sit':'rise')+k,`${sit?'落座':'起身'}   ${at.toFixed(2)} s`,a);
          });
        }
        if(a.pose==='seated'){
          if(++worked===45)PonyOffice.sync(task,[event(2,a.id,'completed')]);
        }else if(worked && !a.present){returned=true;break;}
        advance();
      }
      assert(returned,'visitor did not return');
      PonyOffice.reset(task.id,true);
      start();
      const m=floor.actors.find(a=>a.id==='mail');
      // Intervals 20–24 are yawn and rub, 26–28 is full sleep.
      floor.time=47+19.9-m.seed*9.13;
      const mailTimes=[20.1,21.07,22.9,24.42,25.65,26.45];
      while(floor.time+m.seed*9.13-47<27) {
        const t=floor.time+m.seed*9.13-47;
        mailTimes.forEach((at,i)=>{
          if(t>=at)save('sleep'+i,['放松','哈欠','揉眼','垂头','息屏','睡着'][i],m);
        });
        if(m.sleeping)slept++;
        advance();
      }
      assert(slept>0,'missing sleep interval');
      PonyOffice.sync(task,[event(1,'mail','running')]);
      for(let i=0;i<=66;i++){
        const k=[0,4,7,11,21,65].indexOf(i);
        if(k>=0)save('wake'+k,`唤醒   ${(i/60).toFixed(2)} s`,m);
        advance();
      }
      WhaleBench.seat();
      start();
      const prediction=floor.actors.find(a=>a.id==='prediction'),charts=floor.actors.find(a=>a.id==='charts');
      for(let i=0;i<=650;i++){
        const t=floor.time;
        const keys=[.219,.338,.457,.576,.695];
        keys.forEach((at,k)=>{if(t>=at)save('type'+k,`青漪    ${t.toFixed(2)} s`,prediction,'hands')});
        [7.65,8.11,8.37,8.65,8.91].forEach((at,k)=>{
          if(t>=at)save('mouse'+k,`澄波    ${t.toFixed(2)} s`,charts,'hands');
        });
        [7.65,8.11,8.37,8.65,8.91].forEach((at,k)=>{
          if(t>=at)save('detail'+k,['键盘右区','抬起手腕','向右移动','接近鼠标','手掌贴合'][k],charts,'mouse');
        });
        advance();
      }
      // Use a pointer event and the office's actual 1.45 s greeting envelope.
      // Align its monotonic time with the manual frame clock, then restore it.
      const original=Object.getOwnPropertyDescriptor(performance,'now');
      try {
        Object.defineProperty(performance,'now',{configurable:true,value:()=>stamp});
        PonyOffice.reset();
        start();
        const helper=floor.actors.find(a=>a.id==='assistant');
        const button=visible(helper.id).querySelector('[data-pony]');
        button.dispatchEvent(new PointerEvent('pointerenter',{pointerType:'mouse'}));
        for(let i=0;i<=88;i++){
          if(i)advance();
          const k=[0,15,25,36,48,60,88].indexOf(i);
          if(i===36)assert(button.dataset.gesture==='greeting' && button.dataset.expression==='laugh','no greeting');
          if(k>=0)save('wave'+k,`泡芙   ${(i/60).toFixed(2)} s`,helper,'face');
        }
      } finally {
        if(original)Object.defineProperty(performance,'now',original);
        else delete performance.now;
      }
      const lead=floor.actors.find(a=>a.id==='main');
      for(let j=0;j<6000;j++){
        if(WhaleRig.idleGesture(lead,j/60)?.name==='think'){floor.time=(j-2)/60;break;}
      }
      for(let i=0;i<=166;i++){
        advance();
        const k=[0,20,37,72,120,141,166].indexOf(i);
        if(k>=0)save('think'+k,`澜汐   ${(i/60).toFixed(2)} s`,lead,'hands');
      }
      assert(images.size===73,`Incomplete samples ${[...images.keys()]}`);
      return {frameCount,slept,snapshots:images.size};
    }finally{
      PonyOffice.view('paused');
      window.requestAnimationFrame=request;
      PonyFloor.Floor.prototype.tick=tick;
      PonyOffice.reset();
      PonyOffice.view('analysis');
    }
  }
  const pages={
    movement:['连续动作','泡芙挥手、青漪行走与澜汐托腮   ·   60 Hz 采样',['wave','walk','think'],7],
    door:['青漪  /  出入口','室内开门、过门与进门后关门   ·   60 Hz 采样',['open','pass','close'],5],
    chair:['青漪  /  落座与起身','工位与椅背的实际遮挡   ·   60 Hz 采样',['sit','rise'],5],
    mail:['眠蓝  /  休息与唤醒','空闲、息屏、接收模拟任务与恢复输入',['sleep','wake'],6],
    devices:['键盘与鼠标','交替敲击、切换设备与右手局部   ·   60 Hz 采样',['type','mouse','detail'],5]
  };
  function show(page){
    const [title,subtitle,rows,columns]=pages[page];
    const frame=sheet(title,subtitle,1680,960);
    const w=1660/columns,h=890/rows.length;
    rows.forEach((prefix,j)=>{
      for(let i=0;i<columns;i++){
        const key=prefix+i;
        assert(images.has(key),'Missing '+key);
        const {panel,label}=images.get(key);
        const x=10+w*i,y=68+h*j;
        const copy=panel.cloneNode(true);
        for(const [k,v] of Object.entries({x:x+6,y:y+2,width:w-12,height:h-48}))copy.setAttribute(k,v);
        frame.append(copy);
        text(frame,label,x+w/2,y+h-20,17);
      }
    });
    return page;
  }
  window.WhaleSequence={capture,show};
})();
