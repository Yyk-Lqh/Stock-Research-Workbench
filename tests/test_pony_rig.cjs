const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const c=vm.createContext({});
for(const name of ['pony-door','pony-model','whale-motion','whale-expression','whale-textures','whale-art','whale-rig'])
  vm.runInContext(fs.readFileSync(`src/stock_predict_mailer/control/web/modules/${name}.js`,'utf8'),c);
const rig=c.WhaleRig, floor=c.PonyFloor, dist=(a,b)=>Math.hypot(a.x-b.x,a.y-b.y,(a.z||0)-(b.z||0));
const sides=['left','right'], tau=2*Math.PI, {upper:UPPER,lower:LOWER}=rig.arm;
// The drawn arm is a rigid chain: no pose may draw a longer or a shorter arm.
function verifyArm(arm,where) {
  assert.ok(Math.abs(dist(arm.shoulder,arm.elbow)-UPPER)<1e-8,`${where} keeps the drawn upper arm`);
  assert.ok(Math.abs(dist(arm.elbow,arm.hand)-LOWER)<1e-8,`${where} keeps the drawn forearm`);
  const angle=Math.acos((UPPER*UPPER+LOWER*LOWER-dist(arm.shoulder,arm.hand)**2)/(2*UPPER*LOWER))*180/Math.PI;
  assert.ok(angle>=rig.elbow.min-1e-5&&angle<=rig.elbow.max+1e-5,`${where} elbow within limits`);
  assert.ok(arm.shift<8,`${where} leans instead of stretching`);
}
let contacts=0,clicks=0,keyboard=0;
for(let seed=0;seed<7;seed++) for(const mode of ['task','贪吃蛇','扫雷','俄罗斯方块','打砖块','绘图']) {
  let previous;
  for(let i=0;i<1320;i++) {
    const id=floor.roles[seed].id;
    // Sample 22 uninterrupted seconds outside mail's sleep window. A complete
    // sleep and wake cycle is checked independently below.
    const time=i/60+(id==='mail'?3:0);
    const a={id,seed,state:mode==='task'?'running':'idle',pose:'seated',phase:i*.025,idleClock:i/60,deskX:230,deskY:160};
    const body={x:Math.sin(time)*1.4,y:Math.cos(time)*1.4,yaw:Math.PI};
    const arms=rig.arms(a,{x:230,y:230},1,time,mode,false,null,body);
    for(const side of sides) {
      const arm=arms[side];
      verifyArm(arm,`${mode} ${side}`);
      if(previous) assert.ok(dist(arm.hand,previous[side].hand)<1.4,'hands move continuously between devices');
    }
    const op=arms.operation;
    assert.ok(op.leftLift===0||op.rightLift===0,'hands alternate when typing');
    if(op.click||op.label==='操作鼠标')assert.equal(op.mouse,1,'reach is complete before operating or clicking');
    const leftWorld={x:230+arms.left.hand.x*rig.scale,y:230+arms.left.hand.y*rig.scale};
    assert.ok(Math.abs(leftWorld.x-(230+rig.desk.keyboard.left.x))<.001);
    assert.ok(leftWorld.y>=160+rig.desk.keyboard.left.y-1 && leftWorld.y<=160+rig.desk.keyboard.left.y+.01,'typing contact height');
    const w={x:230+arms.right.hand.x*rig.scale,y:230+arms.right.hand.y*rig.scale};
    if(op.mouse===0) {
      assert.ok(dist(w,{x:230+rig.desk.keyboard.right.x,y:160+rig.desk.keyboard.right.y-op.rightLift})<1e-7,'right hand presses right keyboard zone');
      keyboard++;
    }
    if(op.mouse>.999) {
      assert.ok(dist(w,{x:230+rig.desk.mouse.x,y:160+rig.desk.mouse.y})<2,'palm stays on mouse');
    }
    if(op.mouse===1) {
      assert.ok(dist(w,{x:230+rig.desk.mouse.x+op.mouseX,y:160+rig.desk.mouse.y+op.mouseY+(op.click?.35:0)})<1e-7,'palm follows the click and mouse offset');
      contacts++;
      if(op.click)clicks++;
    }
    previous=arms;
  }
}
const unreachable=rig.solve({x:0,y:0},{x:1000,y:0});
assert.equal(unreachable.reachable,false); assert.ok(dist(unreachable.shoulder,unreachable.hand)<UPPER+LOWER,'unreachable targets never stretch limb');
assert.ok(contacts>5000&&clicks>500&&keyboard>5000,'both keyboard zones and mouse actions sampled');
for(const hand of [{x:0,y:0},{x:0,y:0,z:30},{x:1e-12,y:1e-12}]){
  const joint=rig.solve({x:0,y:0},hand);
  assert.ok(Math.abs(dist(joint.shoulder,joint.elbow)-UPPER)<1e-8&&Math.abs(dist(joint.elbow,joint.hand)-LOWER)<1e-8,'degenerate target keeps a finite joint');
}
let slept=false,paused=false;
for(let i=0;i<47*60;i++) {
  const actor={id:'mail',seed:0,state:'idle',pose:'seated',phase:i/30,idleClock:i/60,dx:1,dy:0};
  const face=rig.expression(actor,i/60,'贪吃蛇');
  if(face.sleep>.9) { slept=true;assert.ok(face.blink<.11,'drowsy mail character closes her eyes'); }
  if(face.sleep>.1) {paused=true;assert.equal(rig.operation(actor,i/60,'贪吃蛇').input,false,'resting pauses typing');}
  assert.equal(rig.expression({...actor,state:'running'},i/60,'task').sleep,0,'task wakes mail immediately');
  assert.equal(rig.expression({...actor,id:'main'},i/60,'贪吃蛇').sleep,0,'other roles keep their own routine');
  const legs=rig.legs({...actor,pose:'walking'},0,false,{yaw:Math.PI/2});
  for(const side of sides) {
    const leg=legs[side];
    assert.ok(Math.abs(dist(leg.hip,leg.knee)-25)<1e-8&&Math.abs(dist(leg.knee,leg.ankle)-25)<1e-8,'thigh and shin keep their length while bending');
    assert.ok(Math.abs(dist(leg.ankle,leg.foot)-4.5)<1e-8,'shoe stays attached to ankle');
    assert.ok(leg.foot.y+4.9*Math.abs(Math.sin(leg.angle*Math.PI/180))<=.001,'shoe never goes beneath the floor');
    assert.ok(Math.abs(leg.foot.x)<20,'compact projected step envelope');
  }
  for(const pose of ['idle','walking']) {
    const arms=rig.arms({...actor,pose,deskX:230,deskY:160},{x:230,y:280},0,i/60,'screensaver',false,null,{yaw:pose==='idle'?0:Math.PI/2});
    for(const arm of [arms.left,arms.right]) {
      verifyArm(arm,pose);
      if(pose==='walking')assert.ok(Math.abs(arm.hand.x)<15.21,'swinging hand stays close in profile');
      else {
        // Front model sheet: the right palm is at (300,318) relative to
        // the sole anchor (234,434), over 427 source pixels of height.
        assert.equal(Math.abs(arm.hand.x),19.2,'standing palm rests beside the apron');
        assert.ok(Math.abs(Math.abs(arm.hand.x)-66*125/427)<.2);
        assert.equal(arm.hand.y,-34);
      }
      assert.ok(Math.abs(arm.elbow.x)<18,'relaxed elbows tuck behind the body');
    }
  }
}
assert.ok(slept&&paused,'idle lifecycle includes observable sleep and input pause');
assert.equal(rig.expression({seed:0,pose:'seated',state:'idle'},40,'贪吃蛇',true).nod,0,'reduced motion suppresses nodding');

const standing={id:'assistant',seed:6,pose:'idle',state:'idle',deskX:230,deskY:160};
const sitting={...standing,id:'main',seed:0,pose:'seated'};
const origin={x:230,y:230};
const sample=(actor,time,gesture)=>rig.arms(actor,origin,Number(actor.pose==='seated'),time,'扫雷',false,gesture);
// Exercise ownership during a real click pulse, including the release frame.
const clicking={...sitting,idleClock:.32,deviceBlend:1};
const bare=sample(clicking,.32,null), thinking={name:'think',weight:.7,age:.32};
assert.ok(bare.operation.click && bare.operation.leftLift>0,'both devices active before interruption');
for(const sleep of [.0099,.001,1e-8]){
  const awake=rig.arms(clicking,origin,1,.32,'扫雷',false,null,{sleep});
  assert.ok(awake.operation.click && !awake.operation.rightBusy);
  for(const side of sides)assert.ok(dist(awake[side].hand,bare[side].hand)<1e-9,'exact device contact after waking');
}
for(const [cue,releaseGesture] of [[thinking,null],[null,thinking]]) {
  const one=rig.arms(clicking,origin,1,.32,'扫雷',false,cue,{releaseGesture});
  assert.ok(one.operation.rightBusy && !one.operation.leftBusy && !one.operation.click);
  assert.deepEqual(one.left.hand,bare.left.hand,'free left hand keeps typing');
  assert.equal(one.operation.label,'键盘输入');
}
const occupied=sample(clicking,.32,{name:'stretch',age:.32,weight:.7}).operation;
assert.ok(occupied.leftBusy && occupied.rightBusy && !occupied.click && !occupied.input);
assert.equal(occupied.leftLift+occupied.rightLift,0,'no competing key or mouse action during a stretch');
const mail={...sitting,id:'mail',seed:3};
for(const [actor,name,left,right] of [
  [standing,'wave',true,false], [standing,'look',false,false],
  [sitting,'stretch',true,true], [sitting,'think',false,true],
  [standing,'hair',false,true], [standing,'apron',true,true], [standing,'bow',false,true],
  [mail,'rub',false,true], [mail,'yawn',false,true],
]) {
  let time=0;
  for(;time<180;time+=1/60) {
    const cue=rig.idleGesture(actor,time);
    if(cue?.name===name&&cue.weight>.99)break;
  }
  assert.ok(time<180,`${actor.id} has a ${name} cue`);
  const gesture=rig.idleGesture(actor,time);
  assert.equal(gesture.name,name);
  const animated=sample(actor,time,gesture), normal=sample(actor,time,null);
  for(const [side,moved] of [['left',left],['right',right]]) {
    assert.equal(dist(animated[side].hand,normal[side].hand)>4,moved,`${name} expected ${side} hand motion`);
    verifyArm(animated[side],name);
    if(moved)assert.equal(animated.operation[side+'Busy'],true,'gesture reserves only its intended hands');
  }
  for(const phase of Array.from({length:169},(_,i)=>time-1+i/60)) {
    const joints=sample(actor,phase,rig.idleGesture(actor,phase));
    for(const side of sides)verifyArm(joints[side],name);
  }
  assert.equal(rig.idleGesture(actor,time,true),null,'reduced motion has no idle gesture');
  assert.equal(rig.idleGesture({...actor,state:'running'},time),null,'task preempts the gesture');
  assert.equal(rig.idleGesture({...actor,pose:'walking'},time),null,'walking keeps its gait');
  assert.equal(rig.idleGesture({...actor,doorAction:{}},time),null,'door keeps control of hand contact');
}
const sequences=new Set(new floor.Floor().actors.map(a=>Array.from({length:120},(_,t)=>
  rig.idleGesture({...a,pose:a.station?'seated':'idle'},t)?.name||'-').join(',')));
assert.equal(sequences.size,7,'roles do not gesture in sync');

const finished={...sitting,state:'completed',completionAt:4};
const receipt=rig.completionGesture(finished,4.36);
const confirmation=sample(finished,4.36,receipt), neutral=sample(finished,4.36,null);
assert.equal(receipt.name,'confirm');
assert.deepEqual(confirmation.left.hand,neutral.left.hand,'confirmation keeps the left palm on the keyboard');
assert.ok(confirmation.right.hand.y<neutral.right.hand.y-3,'confirmation raises the right hand to the cheek');
assert.ok(dist(confirmation.right.shoulder,confirmation.right.hand)<30,'confirmation stays within the SD arm budget');
for(let i=0;i<103;i++) {
  const time=4+i/60;
  assert.ok(sample(finished,time,rig.completionGesture(finished,time)).right.reachable,'confirmation stays within reach');
}
for(const state of ['failed','canceled','running','idle']) {
  assert.equal(rig.completionGesture({...finished,state},4.36),null);
}
assert.equal(rig.completionGesture({...finished,completionAt:undefined},4.36),null,'history has no completion marker');
assert.equal(rig.completionGesture({...finished,id:'risk'},4.36),null,'only the lead acknowledges completion');
assert.equal(rig.completionGesture(finished,4.36,true),null,'reduced motion skips confirmation');
assert.equal(rig.completionGesture(finished,5.8),null,'confirmation does not repeat');

const assistant={...standing,id:'assistant',present:true};
const greeting=rig.greetingGesture(assistant,.6), waving=sample(assistant,.6,greeting);
assert.equal(greeting.trigger,'greeting');
assert.ok(waving.left.hand.y<-60,'assistant raises one hand');
assert.deepEqual(waving.right.hand,sample(assistant,.6,null).right.hand,'greeting keeps the other hand at rest');
assert.equal(rig.greetingGesture(assistant,0).weight,0,'greeting starts from the current resting pose');
assert.equal(rig.greetingGesture(assistant,1.45),null,'greeting finishes rather than repeating');
assert.equal(rig.greetingGesture(assistant,.6,true),null,'reduced motion skips the greeting');
for(const jointOwner of [{pose:'walking'}, {doorAction:{}}, {state:'running'}, {present:false}]) {
  assert.equal(rig.greetingGesture({...assistant,...jointOwner},.6),null);
}
const waveCenter=sample(assistant,.31,rig.greetingGesture(assistant,.31)).left.hand.x;
let highs=0,lows=0,previousX=waveCenter;
for(let i=0;i<=79;i++) {
  const age=.31+i/100, x=sample(assistant,age,rig.greetingGesture(assistant,age)).left.hand.x;
  assert.ok(x<=-23 && x>=-27,'the full-size palm waves beside the cheek');
  if(x>waveCenter&&previousX<=waveCenter)highs++;
  if(x<waveCenter&&previousX>=waveCenter)lows++;
  previousX=x;
}
assert.deepEqual([highs,lows],[2,2],'greeting includes two complete hand swings');

// Interrupt at the peak of each gesture, then continue past the full greeting.
// Returning to a previously interrupted gesture in mid-air would pop at 1.45 s.
for(const [id,cue,event] of [
  ['assistant','wave','greet'],['assistant','apron','greet'],['assistant','hair','greet'],['assistant','bow','greet'],
  ['risk','think','task'],['risk','think','rise'],['main','stretch','rise'],
  ['mail','rub','task'],['mail','yawn','task'],['mail','asleep','task']
]) {
  const a=new floor.Floor().actors.find(actor=>actor.id===id);
  Object.assign(a,{pose:id==='assistant'?'idle':'seated',present:true,deviceBlend:.73});
  let start=0;
  for(;start<160;start+=1/60) {
    const g=rig.idleGesture(a,start);
    if(cue==='asleep'?rig.sleepWeight(a,start,false)>.99:g?.name===cue&&g.weight>.99)break;
  }
  assert.ok(start<160,`interrupted ${id} ${cue} at full weight`);
  const state={};
  let previous;
  for(let frame=-1;frame<=100;frame++) {
    const time=start+(frame+1)/60, age=frame/60;
    if(frame>=0&&event==='task')a.state='running';
    if(frame>=0&&event==='rise')a.pose='rising';
    const greeting=frame>=0&&event==='greet'?rig.greetingGesture(a,age):null;
    const sit=id==='assistant'?0:event==='rise'?rig.smooth(1-age/.55):1;
    const {body,gesture,face}=rig.sample(state,a,time,sit,'task',false,greeting);
    const arms=rig.arms(a,rig.origin(a),sit,time,'task',false,gesture,body);
    state.elbows={left:arms.left.elbow,right:arms.right.elbow};
    if(frame>=0&&event==='task')assert.equal(face.sleep,0,'task wakes the character on the first frame');
    if(cue==='wave'&&age<.27)assert.ok(arms.left.hand.y<-68,'greeting continues an existing wave at full height');
    if(age>.29)assert.ok(!body.releaseGesture,'interrupted movement settles promptly');
    for(const side of sides) {
      verifyArm(arms[side],`${id} ${cue} to ${event}`);
      if(previous) {
        const delta=dist(arms[side].hand,previous[side].hand);
        assert.ok(delta<(frame===0?3:9),`${id} ${cue} to ${event} hand discontinuity at frame ${frame}: ${delta}`);
        // A face contact that is released while the head turns can carry the
        // palm across the shoulder; the elbow then sweeps with it. Those arms
        // are seated and drawn behind the body, so the sweep is not visible.
        assert.ok(dist(arms[side].elbow,previous[side].elbow)<14,'elbow follows a continuous arc');
      }
    }
    previous=arms;
  }
}

// Compare planted contacts in world space, including the shoe's heel/toe roll.
function contact(actor,leg) {
  return {x:actor.x+rig.scale*leg.foot.x,
    y:actor.y+rig.scale*(leg.foot.y+4.9*Math.abs(Math.sin(leg.angle*Math.PI/180)))};
}
let maxSlide=0;
for(let direction=0;direction<8;direction++) {
  const yaw=direction*Math.PI/4,dx=Math.sin(yaw),dy=Math.cos(yaw);
  let previous,first,firstArms;
  for(let i=0;i<=720;i++) {
    const phase=tau*i/720,d=floor.stride*i/720;
    const a={...standing,pose:'walking',phase,dx,dy,x:dx*d,y:dy*d};
    const body={yaw,walk:1,x:Math.sin(phase)*1.4,y:Math.cos(2*phase)*1.4};
    const legs=rig.legs(a,0,false,body);
    assert.notEqual(legs.left.support,legs.right.support,'exactly one foot is supporting the moving body');
    for(const side of sides) {
      const leg=legs[side];
      assert.ok(Math.abs(dist(leg.hip,leg.knee)-25)<1e-8&&Math.abs(dist(leg.knee,leg.ankle)-25)<1e-8,'fixed leg lengths at every yaw');
      if(previous) {
        const prior=previous.legs[side];
        assert.ok(dist(prior.foot,leg.foot)<.23&&dist(prior.knee,leg.knee)<.2,'continuous shoe and knee arcs');
        if(leg.support&&prior.support)maxSlide=Math.max(maxSlide,dist(contact(previous.actor,prior),contact(a,leg)));
      }
    }
    if(!i) {
      first=legs;
      firstArms=rig.arms(a,rig.origin(a),0,0,'task',false,null,body);
    }
    if(i===360) {
      const arms=rig.arms(a,rig.origin(a),0,1,'task',false,null,body);
      for(const side of sides) {
        const along=(p,q)=>(p.x-q.x)*dx+(p.y-q.y)*dy;
        const hand=along(arms[side].hand,firstArms[side].hand);
        const foot=along(legs[side].foot,first[side].foot);
        assert.ok(hand*foot<0,'the hand counter-swings against the same-side foot');
      }
    }
    if(i===720)for(const side of sides)assert.ok(dist(first[side].foot,legs[side].foot)<1e-8,'no stride seam');
    previous={actor:a,legs};
  }
}

// A short last segment, variable refresh intervals, and sharp corners exercise
// movement actually accepted by Floor. Neither speed*dt nor a timer can pass.
const route=new floor.Floor();route.nextRoam=Infinity;
route.actors.forEach(a=>a.present=false);
const walker=Object.assign(route.actors[0],{x:300,y:620,present:true,pose:'walking',dx:1,dy:0,phase:.73});
route.jobs.set(walker.id,{id:walker.id,stage:'stroll',elapsed:0,entry:false,exit:false,
  path:[{x:371.28,y:620},{x:371.28,y:522.34},{x:372.55,y:520.11}]});
const turnState={};
let previous,liveContacts=0,liveSlide=0;
for(let i=0;i<900;i++) {
  const before={x:walker.x,y:walker.y},phase=walker.phase;
  route.tick([1/120,1/48,1/60,0][i%4],false,true);
  const travel=dist(before,walker);
  assert.ok(Math.abs(walker.phase-phase-travel*tau/floor.stride)<1e-9,'gait follows the accepted path length');
  assert.ok(Math.abs(Math.hypot(walker.dx,walker.dy)-1)<1e-9,'last direction is a unit vector');
  const legs=rig.legs(walker,0,false,{walk:1,yaw:Math.atan2(walker.dx,walker.dy)});
  const side=legs.left.support?'left':'right', point=contact(walker,legs[side]);
  if(previous?.side===side)maxSlide=Math.max(maxSlide,dist(point,previous.point));
  if(previous)for(const key of sides)assert.ok(dist(previous.legs[key].foot,legs[key].foot)<7,'shoes follow a turn instead of switching direction instantly');
  const {body}=rig.sample(turnState,walker,route.time,0,'screensaver');
  const live=rig.legs(walker,0,false,body), livePoint=contact(walker,live[side]);
  if(previous?.side===side && Math.min(previous.walk,body.walk)>.999){
    liveSlide=Math.max(liveSlide,dist(previous.livePoint,livePoint));
    liveContacts++;
  }
  previous={side,point,legs,livePoint,walk:body.walk};
  if(route.motion(walker.id)?.stage==='linger')break;
}
assert.equal(route.motion(walker.id)?.stage,'linger','sampled the whole route');
assert.ok(maxSlide<1e-8,'planted contacts stay fixed even as the root turns');
assert.ok(liveContacts>40 && liveSlide<.02,'turning shoulders never drag a planted shoe at cruising speed');
const stopped=walker.phase;
for(let i=0;i<60;i++)route.tick(1/60,false,true);
assert.equal(walker.phase,stopped,'no steps while waiting');
assert.deepEqual(rig.legs({...walker,pose:'walking'},0,true),rig.legs({...walker,pose:'walking',phase:2},0,true),'reduced motion suppresses the gait');
assert.equal(rig.operation(sitting,1,'task',true).input,false,'reduced motion keeps the hands at rest');
console.log(`Whale rig passed: 55,440 desk samples, ${keyboard} keyboard and ${contacts} mouse contacts, ${clicks} click frames, 8 directions and turns, max planted slip ${maxSlide.toExponential(3)} (steady), ${liveSlide.toFixed(4)} (live turn) floor units.`);
