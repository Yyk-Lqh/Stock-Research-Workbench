/* gstack browse eval tests/browser_whale_gallery.js on an isolated console.
 * Then use WhaleGallery.show('cast'|'turn'|'faces'|'work'|'actions').
 * These off-screen actors never submit events or change the live floor. */
(() => {
  if(!['127.0.0.1','localhost'].includes(location.hostname)||!['8768','18948'].includes(location.port))
    throw Error('Only use the disposable browser fixture.');
  const floor=new PonyFloor.Floor();
  const cast=['main','prediction','risk','advice','charts','mail','assistant'];
  const svg=(name,attrs={})=>{
    const element=document.createElementNS('http://www.w3.org/2000/svg',name);
    for(const [k,v] of Object.entries(attrs))element.setAttribute(k,v);
    return element;
  };
  const text=(parent,value,x,y,px=16,color='#2b3a63',anchor='middle',weight='normal')=>{
    const n=svg('text',{x,y,'font-size':px,'text-anchor':anchor,fill:color,'font-weight':weight,
      'font-family':'Microsoft YaHei, system-ui, sans-serif'});
    n.textContent=value; parent.append(n);
  };
  function sheet(label,subtitle,w,h) {
    document.getElementById('whale-gallery')?.remove();
    const frame=svg('svg',{id:'whale-gallery',viewBox:`0 0 ${w} ${h}`,width:w,height:h});
    Object.assign(frame.style,{position:'fixed',inset:'0',zIndex:'2147483647',background:'#f8faff',width:w+'px',height:h+'px'});
    document.body.append(frame);
    text(frame,label,34,48,29,'#1d2c52','start',700);
    text(frame,subtitle,w-35,46,17,'#537098','end');
    return frame;
  }
  const actorFor=id=>({...floor.actors.find(a=>a.id===id),x:0,y:0,phase:0,deskX:0,deskY:-70,speed:0,present:true,pose:'idle',dx:0,dy:1});
  function poseIn(frame,x,y,z,id,options={}) {
    const {angle=0,sit=0,phase=0,walk=false,time=0,face,gesture,coast=false}=options;
    const a=angle*Math.PI/180, actor=actorFor(id);
    const mode=sit?'task':'idle';
    Object.assign(actor,{pose:sit?'seated':angle||walk?'walking':'idle',dx:Math.sin(a),dy:Math.cos(a),
      speed:walk?120:0,phase,state:sit?'running':'idle'},options.actor);
    const node=svg('g',{transform:`translate(${x} ${y}) scale(${z})`});
    node.innerHTML=WhaleRig.markup(actor);
    const rig=WhaleRig.bind(node);
    const pose=WhaleRig.sample(rig,actor,time,sit,mode,!walk&&!coast,gesture);
    if(face) {
      pose.face=WhaleExpression.face(face);
      pose.body.tilt=pose.face.tilt;
      pose.body.headY=pose.face.nod;
    }
    const joints=WhaleRig.arms(actor,WhaleRig.origin(actor),sit,time,mode,!walk&&!coast,pose.gesture,pose.body);
    const legs=WhaleRig.legs(actor,sit,!walk&&!coast,pose.body);
    WhaleRig.paint(rig,pose,joints,legs);
    frame.append(node);
    return node;
  }
  function show(which,id='main') {
    let frame;
    const w=1680,h=960;
    if(which==='cast') {
      frame=sheet('鲸鱼娘证券分析大厅','角色对照   /   正面与背面',w,h);
      cast.forEach((id,i)=>{
        const p=WhaleArt.profiles[id],actor=actorFor(id);
        const x=113+i*238;
        poseIn(frame,x,392,2.25,id);
        text(frame,p.name,x,454,23,'#263868','middle','bold');
        text(frame,actor.name,x,485,16,'#5b7099');
        frame.append(svg('rect',{x:x-17,y:505,width:34,height:5,rx:2.5,fill:actor.color}));
        poseIn(frame,x,869,2.25,id,{angle:180});
      });
    }else if(which==='turn') {
      frame=sheet(WhaleArt.profiles[id].name+'   /   八向转身','头部、服装与鲸尾   ·   多视角检查',w,h);
      for(let i=0;i<8;i++){
        const angle=(i>4?i-8:i)*45,x=212+419*(i%4),y=437+446*(i>>2);
        poseIn(frame,x,y,2.84,id,{angle});
        text(frame,['正面','右前','右侧','右后','背面','左后','左侧','左前'][i],x,y+42,17);
      }
    }else if(which==='faces') {
      frame=sheet('表情与视线','眼睑、虹膜、眉弓、嘴型与脸颊',w,h);
      const faces=Object.keys(WhaleExpression.expressions);
      for(let i=0;i<15;i++) {
        const x=168+336*(i%5),y=70+292*Math.floor(i/5);
        const cut=svg('svg',{x:x-155,y,width:310,height:244,viewBox:'-49 -129 98 78'});
        frame.append(cut);
        poseIn(cut,0,0,1,cast[i%7],{face:faces[i]});
        const name=['待命','微笑','闭眼笑','惊讶','疑惑','专注','思考','皱眉','困倦','入睡','哈欠','害羞','满足','欢迎','成功'][i];
        text(frame,WhaleArt.profiles[cast[i%7]].name+' · '+name,x,y+266,18);
      }
    }else if(which==='work'){
      frame=sheet('工位与手部','六席工作坐姿   /   隔离环境模拟任务',w,h);
      if(!window.WhaleBench)throw Error('Load browser_whale_performance.js before taking the desk sheet.');
      WhaleBench.seat();
      const defs=document.querySelector('.office-stage>svg>defs').cloneNode(true);
      frame.append(defs);
      cast.slice(0,6).forEach((id,i)=>{
        const x=280+(i%3)*560,y=307+(i>2?440:0);
        const slot=svg('g',{transform:`translate(${x} ${y}) scale(1.72)`});
        frame.append(slot);
        const desk=document.querySelector(`[data-office-desk="${id}"]`).cloneNode(true);
        desk.removeAttribute('transform');
        desk.querySelectorAll('.office-desk-name,[cy="-146"]').forEach(n=>n.remove());
        desk.querySelector('.office-monitor').style.fill='#283339';
        slot.append(desk);
        poseIn(slot,0,70,.88,id,{sit:1,time:1.54,coast:true});
        const chair=document.querySelector(`[data-office-chair="${id}"]`).cloneNode(true);
        chair.removeAttribute('transform');slot.append(chair);
      });
    }else if(which==='actions') {
      frame=sheet('连续动作','泡芙挥手   /   青漪行走   /   暮汐转头',w,h);
      for(let i=0;i<7;i++) {
        const age=[0,.24,.43,.62,.83,1.02,1.45][i],x=120+i*240;
        const greeting=WhaleRig.greetingGesture(actorFor('assistant'),age);
        poseIn(frame,x,320,1.85,'assistant',{coast:true,time:age,gesture:greeting});
        text(frame,age.toFixed(2)+' s',x,350);
        poseIn(frame,x,610,1.85,'prediction',{walk:true,angle:90,phase:2*Math.PI*i/6});
        text(frame,Math.round(PonyFloor.stride*i/6*10)/10+' u',x,640);
        poseIn(frame,x,895,1.85,'risk',{angle:-30*i});
        text(frame,30*i+'°',x,925);
      }
    }else throw Error('Unknown contact sheet');
    return [which,w,h];
  }
  window.WhaleGallery={show,poseIn,sheet,svg,text};
})();
