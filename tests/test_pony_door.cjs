const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const context=vm.createContext({});
for(const name of ['pony-door','pony-model','whale-motion','whale-expression']) vm.runInContext(fs.readFileSync(`src/stock_predict_mailer/control/web/modules/${name}.js`,'utf8'),context);
const {PonyDoor:door,WhaleMotion:rig}=context;
const distance=(a,b)=>Math.hypot(a.x-b.x,a.y-b.y,(a.z||0)-(b.z||0));
const world=(p,base)=>({x:base.x+p.x*rig.scale,y:base.y+p.y*rig.scale});
let contacts=0,maxError=0;
for(const side of ['outside','inside'])for(const closing of [false,true]) {
  const heading=side==='outside'?1:-1;
  let previous,previousElbow,elbows=null;
  const phases=new Set();
  for(let frame=0;frame<220;frame++) {
    const t=frame/60,action={...door.sample(t,closing),side,closing};
    phases.add(action.phase);
    const actor={seed:0,phase:t,state:'idle',pose:closing?'door-close':'door-handle',heading,doorAction:action,
      x:side==='outside'?door.frame.x-30:door.frame.insideX,y:door.frame.y+120};
    const origin=rig.origin(actor);
    const body={yaw:heading*Math.PI/2,x:Math.sin(t*1.31)*1.4,y:Math.cos(t)*1.4,elbows};
    const joints=rig.arms(actor,origin,0,t,'screensaver',false,null,body),arm=joints.right;
    elbows={left:joints.left.elbow,right:joints.right.elbow};
    assert.equal(joints.operation.input,false,'the door takes control of the hands');
    assert.ok(Math.abs(distance(arm.shoulder,arm.elbow)-rig.arm.upper)<1e-8,'upper arm never stretches');
    assert.ok(Math.abs(distance(arm.elbow,arm.hand)-rig.arm.lower)<1e-8,'forearm never stretches');
    const elbowAngle=Math.acos((rig.arm.upper**2+rig.arm.lower**2-distance(arm.shoulder,arm.hand)**2)/(2*rig.arm.upper*rig.arm.lower))*180/Math.PI;
    assert.ok(elbowAngle>=rig.elbow.min-1e-5&&elbowAngle<=rig.elbow.max+1e-5,'elbow stays within its safe range');
    const hand=world(arm.hand,origin),elbow=world(arm.elbow,origin);
    // The body leans toward the handle; the drawn arm keeps its length.
    assert.ok(arm.shift<1.5,`${side} ${closing?'close':'open'} leans instead of stretching at ${t}`);
    if(action.contact===1) {
      const error=distance(hand,door.geometry(action.open).handle(side));
      maxError=Math.max(maxError,error);
      assert.ok(error<1e-5,'grip tracks the actual moving handle on either face');contacts++;
    }
    if(previous) {
      // The body leans 22 units toward the knob now, so the palm covers a
      // little more ground per frame while it lets go.
      assert.ok(distance(hand,previous)<2,`${side} ${closing?'close':'open'} ${action.phase} has no hand jump at ${t}`);
      assert.ok(distance(elbow,previousElbow)<2,'elbow bends continuously');
    }
    previous=hand;previousElbow=elbow;
    if(action.phase==='align'||action.phase==='reach'||action.phase==='grip') assert.equal(action.open,closing?1:0,'door waits for the hand to grip');
    if(action.done) { assert.equal(action.contact,0);assert.equal(action.open,closing?0:1); }
  }
  for(const phase of ['align','reach','grip','swing','release','settle'])assert.ok(phases.has(phase));
}
assert.ok(contacts>=300,'sampled all four grips at 60 fps');
const floor=new context.PonyFloor.Floor();floor.set('prediction','running');
const cycles=new Set();let finished=false;
for(let i=0;i<6000;i++) {
  floor.tick(1/60);
  const actor=floor.actors.find(a=>a.id==='prediction'),action=actor.doorAction;
  if(actor.pose==='seated'&&!finished){finished=true;floor.finish('completed');}
  if(action&&['grip','swing'].includes(action.phase)) {
    assert.equal(actor.y,550,'floor navigation aligns the character vertically before gripping');
    const origin=rig.origin(actor);
    const arm=rig.arms(actor,origin,0,floor.time,'screensaver',false,null,{yaw:actor.heading*Math.PI/2}).right;
    const view=door.portal(actor,floor.motion(actor.id),floor.door);
    assert.ok(arm.shift<1.5,'interior and exterior actions lean instead of stretching');
    assert.ok(distance(world(arm.hand,origin),door.geometry(floor.door).handle(action.side))<1e-5,'floor actor touches moving door');
    assert.equal(view.visible,action.side==='inside','only the exterior operator is behind the wall');
    cycles.add(`${action.side}-${action.closing?'close':'open'}`);
  }
  if(finished&&!actor.present&&!floor.motion(actor.id))break;
}
assert.equal(cycles.size,4,'actual floor flow covers opening and closing from both sides');

// The final diagonal approach used to cover any distance in 450 ms and could
// run faster than the meeting/exit gait. Include its final fractional step.
for(const hz of [20,60,120]) {
  const scene=new context.PonyFloor.Floor();
  scene.actors.forEach(a=>a.present=false);
  const actor=scene.actors.find(a=>a.id==='risk');
  Object.assign(actor,{x:35,y:515,present:true,pose:'walking',speed:120});
  scene.jobs.set(actor.id,{id:actor.id,exit:true,stage:'exit-open',elapsed:0,approachX:actor.x,approachY:actor.y});
  const blocker=scene.actors.find(a=>a.id==='main'), initialPhase=actor.phase;
  Object.assign(blocker,{x:118,y:515,present:true});
  for(let i=0;i<5;i++)scene.tick(1/hz);
  assert.equal(actor.pose,'waiting');
  assert.deepEqual([actor.x,actor.y,actor.phase],[35,515,initialPhase],'blocked steps do not advance gait');
  blocker.present=false;
  scene.relocateDoor(11,447);
  assert.deepEqual([actor.x,actor.y,actor.phase],[46,532,initialPhase],'door relocation adds no footsteps');
  scene.relocateDoor(0,430);
  for(let i=0;i<2*hz&&!actor.doorAction;i++) {
    const before={x:actor.x,y:actor.y},phase=actor.phase;
    scene.tick(1/hz);
    const travel=distance(before,actor);
    assert.ok(travel*hz<=120+actor.seed*5+1e-6,'approach respects maximum walking speed');
    assert.ok(Math.abs(actor.phase-phase-travel*2*Math.PI/context.PonyFloor.stride)<1e-9,'approach gait uses accepted distance');
  }
  assert.equal(actor.doorAction?.phase,'align','approach ends in handle alignment');
  assert.deepEqual([actor.x,actor.y],[door.frame.insideX,550]);
}
for(const stage of ['open','close']) {
  const actor={present:true,x:-30,y:550};
  assert.equal(door.portal(actor,{stage,entry:stage==='open',exit:stage==='close'},1).visible,false,'outside body and shadow are hidden');
}
for(const stage of ['enter','cross'])for(let x=door.frame.outsideWalkX;x<=door.frame.insideX;x+=1){
  const actor={present:true,x,y:550},view=door.portal(actor,{stage},1);
  assert.equal(view.clipped,true,'the whole threshold transit uses the aperture mask');
  if(x+door.frame.bodyHalfWidth<=door.frame.left)assert.equal(view.visible,false,'nothing appears to the left of the aperture');
  assert.equal(door.portal(actor,{stage},0).visible,false,'a closed door never reveals a crossing character');
}
console.log(`Door contact passed: ${contacts} interior/exterior grip samples, max error ${maxError.toExponential(3)} floor units, fixed lengths and continuous release.`);
