/* One cached, articulated SVG per occupant. All timing comes from the office clock. */
globalThis.WhaleRig = (() => {
  const {profiles}=WhaleArt;
  const {smooth,arms,legs,scale,handReach}=WhaleMotion;
  const {expression,idleGesture,completionGesture,greetingGesture}=WhaleExpression;
  const pi=Math.PI, rad=pi/180;
  const limit=(x,lo,hi)=>Math.max(lo,Math.min(hi,x));
  const mix=(a,b,t)=>a+(b-a)*t;
  const turn=a=>Math.atan2(Math.sin(a),Math.cos(a));
  const sides=['left','right'];
  const n=v=>Math.round(v*1000)/1000;
  const xy=p=>`${n(p.x)} ${n(p.y)}`;
  const move=(x,y)=>`translate(${n(x)} ${n(y)})`;
  const rotate=(a,x=0,y=0)=>`rotate(${n(a)} ${x} ${y})`;
  const size=(x,y=1)=>`scale(${n(x)} ${n(y)})`;
  function bind(element) {
    const parts=Object.create(null);
    for(const node of element.querySelectorAll('[data-part]')) {
      const key=node.dataset.part+(node.dataset.side?'-'+node.dataset.side:'');
      parts[key]=node;
    }
    return {parts,cache:Object.create(null),root:element};
  }
  function set(r,key,attr,value) {
    const id=key+':'+attr;
    if(r.cache[id]===value)return;
    r.parts[key].setAttribute(attr,value);
    r.cache[id]=value;
  }
  const tf=(r,key,value)=>set(r,key,'transform',value);
  const path=(r,key,d)=>set(r,key,'d',d);
  const show=(r,key,visible)=>set(r,key,'display',visible?'inline':'none');

  // Time-based critically damped and underdamped channels. The two hair springs
  // are in series, so tips and ribbons continue moving after a turn or a stop.
  function spring(state,key,target,hz,damping=.78) {
    const band=state.channels[key]??={v:0,x:target};
    const w=hz*2*pi;
    for(let i=0;i<state.steps;i++){
      band.v+=(w*w*(target-band.x)-2*damping*w*band.v)*state.step;
      band.x+=band.v*state.step;
    }
    return band.x;
  }
  function heading(actor) {
    if(actor.doorAction) return actor.doorAction.side==='inside'?-pi/2:pi/2;
    if(['sitting','seated','rising'].includes(actor.pose))return pi;
    if(actor.pose==='turning')return actor.heading===-1 && actor.speed===0 && actor.x<PonyDoor.frame.insideX+25?-pi/2:pi;
    if(actor.pose==='idle')return 0;
    if(actor.dx||actor.dy)return Math.atan2(actor.dx,actor.dy);
    return actor.facing==='back'?pi:actor.facing==='front'?0:(actor.heading||1)*pi/2;
  }
  function sample(state,actor,time,sit,mode,reduced=false,greeting=null) {
    const target=heading(actor), moving=actor.pose==='walking', action=actor.doorAction;
    const live=time-state.time;
    // The floor replaces actor objects when resetting or loading history.
    const reset=state.actor!==actor || reduced || live<0 || live>.25 || !state.channels;
    if(reset) {
      state.actor=actor;state.yaw=target;state.turnTarget=target;state.channels={};
      state.gesture=null;
      state.release=null;
      state.elbows=null;
    }
    state.steps=Math.max(1,Math.ceil(live*120)||1);
    state.step=reset?0:live/state.steps;
    if(reset)state.steps=0;
    state.time=time;
    const seed=actor.seed||0, clock=reduced?0:time, phase=actor.phase||0;
    const p=profiles[actor.id];
    const priority=completionGesture(actor,time,reduced) || greeting;
    let gesture=priority || idleGesture(actor,time,reduced);
    // A gesture whose beginning was preempted while working, walking or
    // greeting is over. Do not resume it at full extension halfway through.
    if(!reset && !priority && gesture && gesture.age>live+.06 &&
       (state.gesture?.trigger || gesture.name!==state.gesture?.name))gesture=null;
    // Floor state, display and eyes respond on this frame. Let a raised palm
    // return to the new goal over the first 220 ms of an interrupted gesture.
    const sameCue=other=>gesture && gesture.name===other?.name && gesture.trigger===other?.trigger;
    if(action || sameCue(state.release?.from))state.release=null;
    else if(state.gesture?.weight>.01 && !sameCue(state.gesture)) {
      // Face contacts return through the widest elbow arc, so give them a
      // few more frames to fold back onto the keys without a visible whip.
      const face=['think','rub','yawn'].includes(state.gesture?.name);
      const duration=gesture?.trigger==='greeting' ? .27 : face ? .25 : .22;
      state.release={start:time,from:state.gesture,duration};
    }
    state.gesture=gesture;
    let releaseGesture=null;
    if(state.release) {
      const {start,from,duration}=state.release, f=(time-start)/duration;
      if(f>=1)state.release=null;
      else releaseGesture={...from,weight:from.weight*(1-smooth(f))};
    }
    const face=expression(actor,time,mode,reduced,gesture);
    const weight=gesture?.weight||0;
    const happy=['wave','confirm'].includes(gesture?.name)?weight:0;
    const stroll=moving&&!reduced && actor.speed>0;
    const walk=limit(spring(state,'walk',stroll?smooth(actor.speed/65):0,6.8,.98),0,1);
    const swing=walk*Math.cos(phase);
    // Keep the target continuous through ±π. The skull leads the torso and feet.
    state.turnTarget+=turn(target-state.turnTarget);
    const yaw=spring(state,'yaw',state.turnTarget,3,.94);
    const twist=turn(state.turnTarget-yaw);
    const look=face.look;
    const scan=gesture?.name==='look'?weight*Math.sin(gesture.age*2.02):0;
    let glance=scan*.58+look*.108;
    if(sit>0) {
      const at=(clock+seed*5.7)%17.2;
      // Turn more slowly under the weight of the high ponytail.
      const extra=p.style==='high'?.58:0;
      const peek=smooth((at-9.12)/(1.61+extra))*smooth((14-at)/(1.7+extra));
      glance-=sit*(reduced?0:peek*(seed%2?1:-1)*1.53);
      if(weight && ['think','rub','yawn','confirm','hair'].includes(gesture.name))glance=mix(glance,-1.86,weight);
      glance=mix(glance,-.22,face.sleep);
    }
    const headYaw=spring(state,'head',state.turnTarget+glance,5.9,.91);
    const tilt=spring(state,'tilt',face.tilt+(action?action.look*actor.heading*4:0)+swing*1.13+scan*3,3.4);
    const asleep=limit(spring(state,'sleep',face.sleep,4.1,.78),0,1);
    const sway=reduced?0:Math.sin(clock*(1.7+seed*.06)+seed*2.13);
    const bob=walk*(.73*Math.cos(phase*2)-.28*Math.sin(phase*2));
    const bend=Math.sin(sit*pi);
    const working=actor.state==='running' && sit>0 && !reduced;
    const leanIn=actor.id==='prediction' ? 1.7 : actor.id==='charts' ? .85 : .38;
    const lean=spring(state,'lean',working?sit*Math.max(0,leanIn*(1+.29*sway)+Math.min(face.nod,0)*.65):0,2.8);
    const x=walk*Math.cos(yaw)*swing*.72+happy*1.2+sway*.31+sit*scan*1.5;
    const y=bob+.42*face.breath+.8*bend+asleep*1.3-lean*.53;
    const headX=x+Math.sin(headYaw)*1.15+1.7*scan+asleep*3+lean*look*.68;
    const drop=7*sit+face.breath*.42+bob*.56+bend*2.45-lean;
    const headY=spring(state,'drop',drop+face.nod,4.1);
    const body={x,y,yaw,walk,swing,headX,headY,headYaw,tilt,look,sleep:asleep,releaseGesture,elbows:state.elbows};
    // Cap trailing angles so tendrils never pass through a closed door or chair.
    const drift=limit(-twist*8-3.1*Math.sin(yaw)*walk+tilt*.32,-9,9);
    const mid=spring(state,'mid',drift+sway*.83+swing*1.35,2.9,.69);
    const tip=spring(state,'tip',mid+.83*sway,2.25,.62);
    const skirt=spring(state,'skirt',drift*.42+swing*2.3+sway*.36,3.2,.73);
    const ribbon=spring(state,'ribbon',skirt*1.35+.6*mid,2.6,.61);
    const fin=spring(state,'fin',asleep*12-happy*15+sway*1.8+swing*2,3.5,.64);
    const sprout=spring(state,'sprout',limit(-tilt*.8+drift,-13,13)+asleep*28+sway*3,2.6,.56);
    const tailBeat=reduced?0:Math.sin(clock*2.6*p.beat+seed*2.73);
    const tail=spring(state,'tail',-Math.sin(yaw)*walk*3+drift*.5+tailBeat*1.85+swing*2.8,2.8,.68);
    const across=limit(Math.sin(yaw),0,1);
    const direction=limit(spring(state,'direction',1-2*mix(across,smooth(across),.28),3.15,.85),-1,1);
    const lift=spring(state,'lift',tailBeat*2+happy*5.8-5*asleep+swing*2.5+2*bend,2.22,.71);
    const fluke=spring(state,'fluke',-lift*2.6+tail*1.45,2.04,.56);
    const secondary={mid,tip,skirt,ribbon,fin,sprout,tail,lift,fluke,direction};
    state.yaw=yaw;
    return {body,secondary,face,gesture,sit,reduced,moving,profile:p};
  }

  function alpha(r,key,v) {
    show(r,key,v>.002);
    if(v>.002)set(r,key,'opacity',n(v));
  }
  // The visible eye is clipped to the two moving lids. Its glint and pupil
  // track the gaze independently, inside a second mask beneath the lash.
  function paintEye(r,side,p,f,s,c,profile,frontX,frontScale) {
    const dir=side==='right'?1:-1, far=s*dir>0;
    const width=far?smooth((c-.23)/.49):1;
    show(r,'eye-'+side,width>.01);
    if(width<=.01)return;
    const [x,y]=WhaleArt.pivot(p.front+'/'+side+'Eye');
    const xx=mix(frontX+x*frontScale,s*14.6,profile);
    const open=limit(f.blink,0,1.15),blink=1-Math.min(1,open);
    const angle=p.id==='assistant'?-10*(1-profile):0;
    tf(r,'eye-'+side,move(xx,mix(y,-75.7,profile))+rotate(angle*blink)+size(width*mix(frontScale,1,profile)));
    const top=n(.6-8.6*open-2.3*f.arc*blink), bottom=n(1+7.5*open-2.3*f.arc*blink);
    path(r,'lid-'+side,`M-11 ${top}H11V${bottom}H-11Z`);
    alpha(r,'open-'+side,(1-profile)*smooth(open/.72));
    alpha(r,'profile-eye-'+side,profile*smooth(open/.72));
    tf(r,'profile-eye-'+side,size(s>0?-1:1));
    show(r,'iris-'+side,open>.06);
    tf(r,'iris-'+side,move(f.look*.94,f.lookY*.65)+size(f.pupil,f.pupil));
    const dy=n(.9-5.8*open), arch=n(dy-3.6*f.arc*blink-1.9*open);
    path(r,'lash-'+side,`M-6 ${dy}Q0 ${arch-1.3} 6 ${dy-.45}L5.4 ${dy+.81}Q0 ${arch+.6}-5.2 ${dy+.32}Z`);
    alpha(r,'lash-'+side,smooth(blink/.41));
    tf(r,'brow-'+side,move(0,-7+f.brow)+rotate(-dir*24*f.brow));
    alpha(r,'brow-'+side,Math.min(1,Math.abs(f.brow)*1.5));
  }

  function paintFace(r,p,f,s,c,profile,visible){
    alpha(r,'face',visible);
    show(r,'eyes',visible>.002);
    if(visible<=.002)return;
    const fx=9.5*s, sx=1-.25*s*s;
    const sign=s>0?-1:1;
    alpha(r,'portrait',1-profile);
    tf(r,'portrait',move(fx,0)+size(sx));
    alpha(r,'profile',profile);
    tf(r,'profile',move(6*s,0)+size(sign));
    tf(r,'cheeks',move(fx,0)+size(sx));
    alpha(r,'cheeks',Math.max(0,f.blush-.55));
    for(const side of sides)paintEye(r,side,p,f,s,c,profile,fx,sx);
    const [x,y]=WhaleArt.pivot(p.front+'/mouth');
    const rest=({main:'neutral',advice:'smile',assistant:'smile',risk:'thinking',prediction:'neutral',charts:'neutral',mail:'neutral'})[p.id];
    const natural=f.name===rest || (p.id==='assistant' && ['welcome','laugh'].includes(f.name));
    const full=natural?1:0;
    tf(r,'mouth',move(mix(fx+x*sx,s*19,profile),mix(y,-67.1,profile))+size(1-.3*profile));
    alpha(r,'rest-lips',full*(1-profile));
    alpha(r,'side-lips',full*profile);
    const smile=n(f.smile*2.5), open=n(f.open*6.7), w=n(1.25+Math.abs(f.smile)*1.8+f.open*1.6);
    path(r,'lips',`M${-w} 0Q0 ${smile-open*.33} ${w} 0C${w} ${open+smile*.71} ${-w} ${open+smile*.71} ${-w} 0Z`);
    path(r,'lip-light',open>1?`M${-.68*w} ${.57*open}Q0 ${open*.24} ${.68*w} ${open*.57}Q0 ${open+smile*.4} ${-.68*w} ${.57*open}Z`:'');
    show(r,'lips',!natural);show(r,'lip-light',!natural&&open>1);
  }

  function paintHair(r,pose){
    const {body,profile:p,face,sit,secondary:u}=pose;
    const {headX:x,headY:y,headYaw,tilt}=body;
    const id=p.id, mail=id==='mail', sleep=mail?body.sleep:0;
    const s=Math.sin(headYaw),c=Math.cos(headYaw), k=Math.abs(s);
    const side=smooth((k-.745)/.221), back=smooth((-.125-c)/.41);
    const ht=move(x,y+(id==='assistant'?1.75:0))+rotate(tilt,0,-61);
    const sign=s>0?-1:1;
    tf(r,'head',ht);
    // The long ponytail travels on the hair plane. The near fin sits
    // above its outer strand when looking over the right shoulder.
    if(p.style==='high'){
      tf(r,'near-clip',ht);
      alpha(r,'near-clip',back*smooth(s/.45));
    }
    // Keep an opaque skull under the hair while changing to the desk pose.
    alpha(r,'cap',1-smooth((sleep-.55)/.45));
    tf(r,'cap',move(-1.7*s,-80-3.8*back)+size(1-.026*k,1-.038*k-.08*back)+move(0,80));
    alpha(r,'back',back*(1-sleep));
    tf(r,'back',move(-5*s,0)+size(1-.025*k*k));
    paintFace(r,p,face,s,c,side,(1-back)*(1-sleep));
    if(sleep>.99)for(const key of sides)show(r,'iris-'+key,false);
    const sproutX=mix(id==='assistant'?-4:0,-3,back);
    tf(r,'sprout',move(mix(sproutX,6,sleep),mix(id==='main'?-114.2:-113.3,-108,sleep))+
      rotate(u.sprout)+size(1-2*smooth((.5-c)/1.5),1+Number(id==='assistant')*.26));
    const tied=['waves','curl','ribbon'].includes(p.style);
    for(const key of sides){
      const dir=key==='right'?1:-1, far=dir*s>0;
      const a=far?1-smooth((k-.42)/.49):1;
      alpha(r,'fin-'+key,a*(1-sleep));
      const dist=tied?28.8:24.4;
      const dx=dir*dist*(1-k*k)-s*8.2;
      const dy=mix(tied?-83.5:-79,-85,k*k);
      tf(r,'fin-'+key,move(dx,dy)+size(dir*a,1)+rotate(u.fin));
      alpha(r,'front-fin-'+key,1-side);
      alpha(r,'near-fin-'+key,side);
      tf(r,'clasp-'+key,move(tied?0:1.9,tied?0:2.9));
    }
    if(id!=='main'){
      const [px,py]=mail?[21,-88]:WhaleArt.pivot(id+'/pin');
      // Portrait ink includes the temple ornament. Reveal the separate
      // side view only as the painted one turns away.
      const emerge=mail?1:side;
      tf(r,'pin',move(px*c-14*s,py-3*side)+rotate(-4*s));
      alpha(r,'pin',emerge*(1-back)*(1-sleep));
      tf(r,'pin-stud',move(0,mail?0:3.3));
    }
    const hair=ht+move(0,-82)+size(1-.085*sit,1-.097*sit)+move(0,82);
    tf(r,'hair',hair);
    const profileLength=smooth((k-.22)/.78);
    alpha(r,'front-length',(1-smooth((k-.74)/.21))*(1-back)*(1-sleep));
    tf(r,'front-length',move(-s*12,0)+size(1-.51*profileLength));
    alpha(r,'side-length',smooth((k-.69)/.296)*(1-back)*(1-sleep));
    tf(r,'side-length',move(6*s,0)+size(sign*(.32+.56*profileLength),1)+rotate(u.mid*.55,15,-90));
    alpha(r,'back-length',back*(1-sleep));
    tf(r,'back-length',move(-5*s,-1)+rotate(u.mid*.42,0,-75));
    for(const key of sides){
      const dir=key==='right'?1:-1;
      tf(r,'length-'+key,rotate(u.mid*.46+u.tip*.51,dir*18,-72));
      tf(r,'stream-'+key,rotate(u.tip,dir*20,-64));
    }
    if(mail){
      alpha(r,'pillow',smooth((sleep-.22)/.54));
      alpha(r,'nap-length',smooth((sleep-.22)/.54));
      tf(r,'pillow',move(-4,-11));
      tf(r,'nap-length',move(-4,-11));
      alpha(r,'blue-bow',1-sleep);
      tf(r,'blue-bow',move(21*c-22*s,-46)+rotate(u.ribbon));
    }
    tf(r,'style',hair);
    const distinct=['high','braid','bun','curl'].includes(p.style);
    const cross=id==='assistant'?1:1-back;
    alpha(r,'tied-front',distinct?cross:0);
    const flip=id==='assistant'?c:1;
    tf(r,'tied-front',move(-(id==='risk' || (id==='prediction' && s>0)?19:9)*s,0)+size(flip*(1-.38*k),1)+rotate(u.tip,18,id==='risk'?-66:-104));
    // The high ponytail spans most of the head. Let it follow the
    // whole turn from profile to three-quarter rear, lagging the fringe.
    const queue=id==='prediction'?smooth((-.13-c)/.74):back;
    alpha(r,'tied-back',mail?sleep:queue);
    tf(r,'tied-back',mail?move(-4,-11):move(-5*s,0)+
      rotate(u.tip*.44,-12,id==='risk'?-61:-109));
  }

  // The open palm sprite points up in its own frame, with its fingertips
  // 10.94 units from the pivot. Scale it to the fist's breadth and slide it
  // back so its tip lands on handReach, the distance the fist already reaches.
  const palmScale=.4, palmBack=10.94*palmScale-handReach;

  // Closed, tapered sleeve around the projected joint chain. The cuff stays
  // normal to the wrist and covers the seam at the base of the palm.
  function sleeve(a) {
    const {shoulder:p,elbow:q,hand:h}=a;
    // A folded joint can project almost onto the previous bone. Fall back to
    // the shoulder-to-palm axis so the rounded caps never collapse to a spike.
    const axis={x:h.x-p.x,y:h.y-p.y};
    const span=Math.hypot(axis.x,axis.y)||1;
    const fallback={x:axis.x/span,y:axis.y/span};
    const uv=(a,b)=>{
      const dx=b.x-a.x,dy=b.y-a.y,d=Math.hypot(dx,dy);
      return d<.05?fallback:{x:dx/d,y:dy/d};
    };
    const v=uv(p,q), w=uv(q,h);
    const normal=d=>({x:-d.y,y:d.x});
    const b=normal(v), c=normal(w);
    const offset=(o,d,a)=>`${n(o.x+d.x*a)} ${n(o.y+d.y*a)}`;
    const wrist={x:h.x-4*w.x,y:h.y-4*w.y};
    // Overlapping rounded pieces keep the cloth closed when the projected
    // forearm doubles back across the upper arm (chin rest and eye rub).
    const half=(a,b)=>({x:(a.x+b.x)*.5,y:(a.y+b.y)*.5});
    const upper=half(p,q), lower=half(q,wrist);
    const outline=`M${offset(p,b,5.1)}Q${offset(upper,b,6.1)} ${offset(q,b,5.35)}`+
      `A5.35 5.35 0 0 0 ${offset(q,b,-5.35)}Q${offset(upper,b,-6.2)} ${offset(p,b,-5.1)}`+
      `Q${offset(p,v,-8.6)} ${offset(p,b,5.1)}Z`;
    const forearm=`M${offset(q,c,5.31)}Q${offset(lower,c,5.45)} ${offset(wrist,c,4.29)}`+
      `L${offset(wrist,c,-4.29)}Q${offset(lower,c,-5.65)} ${offset(q,c,-5.31)}A5.31 5.31 0 0 0 ${offset(q,c,5.31)}Z`;
    const seam=`M${offset(q,c,4.65)}Q${offset(q,w,-3.1)} ${offset(q,c,.12)}`;
    return {outline,forearm,seam,angle:Math.atan2(-w.x,w.y)/rad};
  }
  function paintArm(r,side,arm,gesture,op) {
    const {outline,forearm,seam,angle}=sleeve(arm);
    const point=move(arm.hand.x,arm.hand.y);
    path(r,'sleeve-'+side,outline);
    path(r,'forearm-'+side,forearm);
    path(r,'fold-'+side,seam);
    const {shoulder,elbow}=arm;
    const dx=elbow.x-shoulder.x,dy=elbow.y-shoulder.y;
    tf(r,'cloth-'+side,move(shoulder.x,shoulder.y)+rotate(Math.atan2(-dx,dy)/rad)+size(.96,Math.hypot(dx,dy)/18));
    const stroke=side==='left' ? -op.leftLift : op.rightLift;
    const wristAngle=angle+stroke*8;
    tf(r,'cuff-'+side,point+rotate(wristAngle));
    // An open palm reads the wave, the big stretch and the receipt thank-you;
    // all other arm poses keep the relaxed little fist.
    const waving=gesture?.name==='wave'&&side==='left';
    const opening=waving || (gesture?.name==='stretch'&&gesture.weight>.56) || (gesture?.name==='confirm'&&side==='right'&&gesture.weight>.4);
    const palm=opening && gesture.weight>.56;
    const rotation=waving ? Math.sin(limit((gesture.age-.31)/.79,0,1)*4*pi)*19 :
      gesture?.name==='stretch' ? (side==='left'?-1:1)*6*Math.sin(gesture.age*2.3) :
      gesture?.name==='confirm'&&palm ? 5*Math.sin(gesture.age*4.2) :
      side==='right' && !op.rightBusy ? op.mouseX*7 : 0;
    show(r,'palm-'+side,palm);show(r,'fist-'+side,!palm);
    // Both hand sprites put their tip exactly WhaleMotion.handReach beyond the
    // wrist, along the forearm. The fist already reaches that far; the open
    // palm is authored pointing up, so it is flipped onto the forearm, scaled
    // to the fist's breadth and slid back until its fingertips land on the
    // same spot. Shoulder-to-fingertip therefore stays constant in every pose.
    const handAngle=(palm?wristAngle+180:wristAngle)+rotation*.46;
    tf(r,'hand-'+side,point+rotate(handAngle)+(palm?` translate(0 ${palmBack}) scale(${palmScale})`:''));
  }
  function paintLeg(r,side,leg,width,s,c) {
    const {hip,knee,ankle,foot,angle}=leg;
    const profile=smooth((Math.abs(s)-.735)/.22);
    alpha(r,'front-shoe-'+side,c>0?1-profile:0);
    alpha(r,'rear-shoe-'+side,c<=0?1-profile:0);
    alpha(r,'side-shoe-'+side,profile);
    tf(r,'side-shoe-'+side,size(s>0?-1:1));
    const chain=`M${xy(hip)}L${xy(knee)}L${xy(ankle)}`;
    path(r,'calf-'+side,chain);
    path(r,'stocking-'+side,chain);
    tf(r,'shoe-'+side,move(foot.x,foot.y)+rotate(angle)+size(width));
  }
  function paintTail(r,pose,s) {
    const {body,secondary:u,profile:p,sit}=pose;
    const d=u.direction;
    const rootX=body.x-s*11;
    const rootY=body.y-38+7*sit;
    const x=n(d*(32+sit*6-1*s*s)+u.tail*.62);
    const y=n(-16.5-6*sit-u.lift+5*(1-d*d)-(p.style==='high'?2:0)+(p.style==='ribbon'?1.8:0));
    // The projection can cross the centerline. Bend the stalk, keeping its
    // base ten units wide even when the flukes point straight downstage.
    const arc=limit((x-rootX)/23,-1,1);
    const end=2.35*(2*smooth(Math.abs(arc)/.65)-1);
    const curve=sign=>{
      const low=y+Math.abs(arc)*10+4.7*arc*sign;
      return [`${n(rootX-5*sign)} ${n(rootY)}`,`${n(rootX-4*sign)} ${n(low-1)}`,
        `${n(x*.82-s*3+sign*1.7)} ${n(low+1)}`,`${n(x+end*sign)} ${n(y+arc*sign)}`];
    };
    const a=curve(1),b=curve(-1),g=curve(.56);
    path(r,'stem',`M${a[0]}C${a[1]} ${a[2]} ${a[3]}L${b[3]}C${b[2]} ${b[1]} ${b[0]}Z`);
    path(r,'tail-gloss',`M${g[0]}C${g[1]} ${g[2]} ${g[3]}`);
    const roll=u.fluke+(d-1)*28;
    tf(r,'fluke',move(x,y)+rotate(roll)+size(p.fluke*(1-sit*.17),p.fluke));
  }

  function paint(r,pose,joints,feet) {
    const {body,face,secondary:u,gesture,sit,profile:p}=pose;
    const {x,y,yaw}=body;
    const s=Math.sin(yaw), c=Math.cos(yaw);
    const sideView=s*s;
    const scaleX=1-.09*sideView;
    const dy=y+7*sit;
    const dress=move(x,dy)+size(scaleX);
    tf(r,'body',dress);
    tf(r,'skirt',move(0,-43)+rotate(u.skirt)+size(1+.16*sit,1-.17*sit)+move(0,43));
    const profile=smooth((Math.abs(s)-.735)/.22);
    alpha(r,'blouse',c<0?1:0);
    alpha(r,'neck',smooth((c+.3)/.5));
    alpha(r,'hem-back',c<0?1-profile:0);
    alpha(r,'hem-front',c>=0?1-profile:0);
    alpha(r,'hem-side',profile);
    tf(r,'hem-side',size(s>0?-1:1));
    alpha(r,'bib',smooth((c+.55)/.55));
    tf(r,'bib',dress+move(s*9,0)+size(1-.32*sideView));
    alpha(r,'wings',smooth((c-.23)/.46));
    tf(r,'wings',dress+rotate(u.ribbon,0,-42));
    const sash=1-smooth((c-.12)/.51);
    alpha(r,'sash',sash);
    tf(r,'sash',move(x-19*s,-44+dy)+rotate(u.ribbon)+size(.98-.27*sideView,1-.23*sideView));
    paintHair(r,pose);
    paintTail(r,pose,s);
    for(const side of sides){
      paintLeg(r,side,feet[side],1+.06*sideView,s,c);
      paintArm(r,side,joints[side],gesture||body.releaseGesture,joints.operation);
    }
    show(r,'sleep',face.sleep>.12);
    if(face.sleep>.12) {
      tf(r,'sleep',move(32,-89+face.breath*1.2));
      set(r,'sleep','opacity',n(face.sleep));
    }
    // Depth changes only when a limb crosses a plane. Reparent the existing
    // groups; never clone a second figure or animate by reflecting its root.
    const rear=c<-.2;
    const near=s>0?'left':'right',far=near==='left'?'right':'left';
    const order=[];
    const backHair=rear;
    if(!backHair)order.push('hair');
    if(!rear)order.push('tail','fluke');
    const styleBehind=['high','curl','bun','ribbon'].includes(p.style)&&Math.cos(body.headYaw)>-.16;
    order.push('wings');
    if(styleBehind)order.push('style');
    order.push('leg-'+far,'leg-'+near);
    const armsBack=rear||sit>.18;
    if(armsBack || sideView>.36)order.push('arm-'+far);
    if(armsBack)order.push('arm-'+near);
    order.push('body');
    if(!armsBack && sideView<=.36)order.push('arm-'+far);
    if(!armsBack)order.push('arm-'+near);
    order.push('bib');
    if(backHair)order.push('hair');
    if(rear)order.push('tail','fluke');
    const braid=p.style==='braid';
    if(braid)order.push('style');
    order.push('head');
    if(!styleBehind&&!braid)order.push('style');
    if(p.style==='high')order.push('near-clip');
    if(rear)order.push('sash');
    else order.splice(order.indexOf('body')+1,0,'sash');
    const raise=side=>{const key='arm-'+side;order.splice(order.indexOf(key),1);order.push(key);};
    for(const cue of [body.releaseGesture,gesture]) {
      if(!cue || cue.weight<.16 || ['look','nod'].includes(cue.name))continue;
      const hand=cue.name;
      if(['wave','stretch','apron'].includes(hand))raise('left');
      if(hand!=='wave')raise('right');
    }
    order.push('sleep');
    const signature=order.join('|');
    if(r.order!==signature){
      const root=r.parts.rig;
      order.forEach((k,i)=>{if(root.children[i]!==r.parts[k])root.insertBefore(r.parts[k],root.children[i]||null);});
      r.order=signature;
    }
  }

  function render(rig,actor,time,sit,origin,mode,reduced=false,greeting=null) {
    const pose=sample(rig,actor,time,sit,mode,reduced,greeting);
    const joints=arms(actor,origin,sit,time,mode,reduced,pose.gesture,pose.body);
    // Remember where each elbow was, so the next frame keeps the same side.
    rig.elbows={left:joints.left.elbow,right:joints.right.elbow};
    const feet=legs(actor,sit,reduced,pose.body);
    paint(rig,pose,joints,feet);
    const lean=(origin.x-actor.x)/scale;
    tf(rig,'ground',move(-lean,0)+size(1-.24*sit));
    return {face:pose.face,body:pose.body,feet,joints,gesture:pose.gesture?.trigger||pose.gesture?.name};
  }

  return {...WhaleMotion,...WhaleExpression,markup:WhaleArt.markup,bind,sample,sleeve,paint,render};
})();
