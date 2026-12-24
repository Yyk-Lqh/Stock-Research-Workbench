// Check the screen-space shoulder-to-palm span as well as both bone lengths.
const assert=require('node:assert/strict');
const fs=require('node:fs'),vm=require('node:vm');
const {actors,rig,mount}=require('./whale_fixture.cjs');
const context=vm.createContext({});
vm.runInContext(fs.readFileSync('src/stock_predict_mailer/control/web/modules/pony-door.js','utf8'),context);
const door=context.PonyDoor;
const {upper:UPPER,lower:LOWER}=rig.arm;
const dist=(a,b)=>Math.hypot(a.x-b.x,a.y-b.y);
const sides=['left','right'];
const standing={...actors().find(a=>a.id==='assistant'),state:'idle',pose:'idle',dx:0,dy:1,present:true};
const down=rig.arms(standing,rig.origin(standing),0,0,'idle').right;
const span=a=>dist(a.shoulder,a.hand);
const natural=span(down);
assert.ok(Math.abs(natural-Math.hypot(9.2,20))<1e-8,'preserve the original hanging pose');

// A fixed sum of bone lengths alone still allows a bent arm to grow on screen.
// Sample the lift and return as well as the fully extended pose.
for(const [name,hands] of [['wave',['left']],['stretch',sides],['confirm',['right']]]) {
  // The film uses the palm artwork at native size, facing the viewer.
  const {state,attrs}=mount(standing);
  for(const weight of [0,1,0]) {
    const gesture={name,weight,age:.62};
    const pose=rig.sample(state,standing,0,0,'idle',false,gesture);
    const arms=rig.arms(standing,rig.origin(standing),0,0,'idle',false,gesture,pose.body);
    rig.paint(state,{...pose,gesture},arms,rig.legs(standing,0,false,pose.body));
    for(const side of sides) {
      const open=weight===1&&hands.includes(side);
      assert.equal(attrs('palm-'+side).display,open?'inline':'none');
      assert.equal(attrs('fist-'+side).display,open?'none':'inline');
      if(!open)continue;
      const transform=attrs('hand-'+side).transform;
      const match=/^translate\(([-.\d]+) ([-.\d]+)\)rotate\(([-.\d]+) 0 0\)$/.exec(transform);
      assert.ok(match,`${name} preserves the original palm size`);
      assert.ok(Math.abs(+match[3])<=19,'open hand faces the viewer');
      assert.ok(dist({x:+match[1],y:+match[2]},arms[side].hand)<.001,'palm stays on the wrist');
    }
  }
  for(const sit of [0,1]) {
    const actor={...standing,pose:sit?'seated':'idle',deskX:0,deskY:0,x:0,y:rig.desk.seatY};
    for(let i=0;i<=120;i++) {
      const weight=Math.min(1,i/30,(120-i)/30);
      const arms=rig.arms(actor,rig.origin(actor),sit,i/60,'idle',false,{name,age:i/60,weight});
      for(const side of hands) if(!sit || weight===1)
        assert.ok(Math.abs(span(arms[side])-natural)<1e-8,`${name} ${side} frame ${i} keeps the hanging span`);
    }
  }
}

function check(arm,where) {
  assert.ok(Math.abs(dist(arm.shoulder,arm.elbow)-UPPER)<1e-8,`${where} keeps the drawn upper arm`);
  assert.ok(Math.abs(dist(arm.elbow,arm.hand)-LOWER)<1e-8,`${where} keeps the drawn forearm`);
  assert.ok(dist(arm.shoulder,arm.hand)<=rig.reach.max+1e-8,`${where} never draws a longer arm`);
  assert.ok(span(arm)<=natural+1e-8,`${where} stays within the hanging span`);
  assert.ok(arm.shift<8,`${where} leans instead of stretching`);
}
let frames=0, contacts=0, maxShift=0;
function visit(state,actor,time,sit,mode,greeting,where) {
  const pose=rig.sample(state,actor,time,sit,mode,false,greeting);
  const arms=rig.arms(actor,rig.origin(actor),sit,time,mode,false,pose.gesture,pose.body);
  state.elbows={left:arms.left.elbow,right:arms.right.elbow};
  for(const side of sides) { check(arms[side],`${where} ${side}`); maxShift=Math.max(maxShift,arms[side].shift); }
  frames++;
  return arms;
}

// 1. Hanging, walking and turning at eight headings.
for(const role of actors()) for(const pose of ['idle','walking']) {
  const state={};
  for(let heading=0;heading<8;heading++) {
    const yaw=heading*Math.PI/4;
    for(let i=0;i<120;i++) {
      const actor={...role,pose,state:'idle',present:true,dx:Math.sin(yaw),dy:Math.cos(yaw),
        phase:i*Math.PI/60,speed:pose==='walking'?65:0};
      visit(state,actor,i/60,0,'screensaver',null,`${role.id} ${pose} heading ${heading}`);
    }
  }
}

// 2. Seated typing, mouse, resting, sitting down and standing up.
for(const role of actors().filter(a=>a.station)) {
  const state={};
  for(const mode of ['task','贪吃蛇','扫雷','绘图','idle']) {
    for(let i=0;i<360;i++) {
      const actor={...role,pose:'seated',state:mode==='task'?'running':'idle',present:true,phase:i*.025,idleClock:i/60};
      const arms=visit(state,actor,i/60,1,mode,null,`${role.id} seated ${mode}`);
      const op=arms.operation;
      if(op.input&&!op.rightBusy&&op.mouse===0&&op.rightLift===0) {
        const world={x:actor.x+arms.right.hand.x*rig.scale,y:actor.y+arms.right.hand.y*rig.scale};
        assert.ok(dist(world,{x:actor.deskX+rig.desk.keyboard.right.x,y:actor.deskY+rig.desk.keyboard.right.y})<1e-6,
          `${role.id} right palm stays on its key`);
        contacts++;
      }
      if(op.input&&!op.leftBusy&&op.mouse===0&&op.leftLift===0) {
        const world={x:actor.x+arms.left.hand.x*rig.scale,y:actor.y+arms.left.hand.y*rig.scale};
        assert.ok(dist(world,{x:actor.deskX+rig.desk.keyboard.left.x,y:actor.deskY+rig.desk.keyboard.left.y})<1e-6,
          `${role.id} left palm stays on its key`);
        contacts++;
      }
      if(op.input&&!op.rightBusy&&op.mouse===1) {
        const world={x:actor.x+arms.right.hand.x*rig.scale,y:actor.y+arms.right.hand.y*rig.scale};
        assert.ok(dist(world,{x:actor.deskX+rig.desk.mouse.x+op.mouseX,y:actor.deskY+rig.desk.mouse.y+op.mouseY+(op.click?.35:0)})<1e-6,
          `${role.id} right palm stays on the mouse`);
        contacts++;
      }
    }
  }
  for(let i=0;i<=60;i++) visit(state,{...role,pose:'sitting',state:'idle',present:true,phase:0,idleClock:0},i/60,i/60,'task',null,`${role.id} sitting`);
}

// 3. Every idle gesture, the greeting and the completion acknowledgement.
for(const role of actors()) for(const pose of ['idle','seated']) {
  const state={}, actor={...role,pose,state:'idle',present:true,phase:0,idleClock:0};
  for(let i=0;i<120*60;i++) visit(state,actor,i/60,pose==='seated'?1:0,'扫雷',null,`${role.id} ${pose} gestures`);
}
{
  const assistant={...actors().find(a=>a.id==='assistant'),pose:'idle',state:'idle',present:true}, state={};
  for(let i=0;i<=87;i++) visit(state,assistant,i/60,0,'screensaver',rig.greetingGesture(assistant,i/60),'greeting');
  const lead={...actors().find(a=>a.id==='main'),pose:'seated',state:'completed',completionAt:0,present:true};
  for(let i=0;i<=102;i++) visit(state,lead,i/60,1,'task',null,'completion');
}

// 4. The door, from both sides, opening and closing.
for(const side of ['inside','outside']) for(const closing of [false,true]) {
  let elbows=null;
  for(let frame=0;frame<220;frame++) {
    const t=frame/60, action={...door.sample(t,closing),side,closing};
    const actor={id:'main',seed:0,state:'idle',pose:closing?'door-close':'door-handle',heading:side==='outside'?1:-1,
      doorAction:action,x:side==='outside'?door.frame.x-30:door.frame.insideX,y:door.frame.y+120,deskX:230,deskY:160};
    const origin=rig.origin(actor);
    const arms=rig.arms(actor,origin,0,t,'screensaver',false,null,{yaw:actor.heading*Math.PI/2,elbows});
    elbows={left:arms.left.elbow,right:arms.right.elbow};
    for(const s of sides) { check(arms[s],`door ${side} ${closing?'close':'open'} ${s}`); maxShift=Math.max(maxShift,arms[s].shift); }
    frames++;
    if(action.contact===1) {
      const hand={x:origin.x+arms.right.hand.x*rig.scale,y:origin.y+arms.right.hand.y*rig.scale};
      assert.ok(dist(hand,door.geometry(action.open).handle(side))<1e-5,`${side} grip tracks the moving handle`);
      contacts++;
    }
  }
}

console.log(`Arm length passed: ${frames} frames, ${contacts} exact contacts, resting and extended span ${natural.toFixed(3)}, largest shoulder lean ${maxShift.toFixed(2)}.`);
