// Six seated characters, sampled at the old quarter-frame resolution (120 Hz).
const assert=require('node:assert/strict');
const {actors,rig,mount}=require('./whale_fixture.cjs');
let count=0, nearest=Infinity, largestTurn=0,largestJump=0;
const group=actors().filter(a=>a.station);
assert.equal(group.length,6);
for(const a of group) {
  Object.assign(a,{pose:'seated',state:'running',present:true});
  const {frame,attrs,state}=mount(a);
  let last,profile=0,back=0,typing=0,mouse=0;
  for(let i=0;i<=17.2*120;i++){
    const at=i/120;
    const {body,joints,feet}=frame(at,1,'task');
    const {headYaw,headX,headY,tilt}=body;
    assert.ok([headYaw,headX,headY,tilt].every(Number.isFinite));
    // Lower edge of the actual display surface is deskY - 58, the monitor
    // casing extends to -51. Include the sprout and tilt, not just the face.
    const tiltRoom=Math.abs(Math.sin(tilt*Math.PI/180))*21;
    const top=a.y+rig.scale*(headY-126-tiltRoom);
    nearest=Math.min(nearest,top-(a.deskY-51));
    assert.ok(top>a.deskY-51,`${a.id} hair meets monitor at ${at}`);
    assert.ok(Math.abs(headX)<6 && headY>4 && headY<12);
    if(Math.cos(headYaw)<-.57){
      assert.equal(attrs('face').display,'none');
      assert.equal(attrs('eyes').display,'none');
      back++;
    }
    if(Math.cos(headYaw)>-.15) {
      assert.equal(attrs('face').display,'inline');
      const eyes=['left','right'].map(s=>attrs('eye-'+s).display);
      assert.equal(eyes.filter(v=>v==='inline').length,1,'only one eye on a seated profile');
      profile++;
    }
    for(const side of ['left','right']){
      const arm=joints[side], foot=feet[side].foot;
      // The drawn arm is a rigid chain; the desk contact is kept by leaning.
      assert.ok(Math.abs(Math.hypot(arm.shoulder.x-arm.elbow.x,arm.shoulder.y-arm.elbow.y)-rig.arm.upper)<1e-8,'upper arm keeps its drawn length');
      assert.ok(Math.abs(Math.hypot(arm.elbow.x-arm.hand.x,arm.elbow.y-arm.hand.y)-rig.arm.lower)<1e-8,'forearm keeps its drawn length');
      assert.ok(arm.shift<8,'seated poses lean instead of stretching');
      assert.ok(foot.y<=-7.99 && Math.abs(foot.x)<12,'legs folded under skirt');
      if(last){
        const p=last.joints[side].hand;
        largestJump=Math.max(largestJump,Math.hypot(p.x-arm.hand.x,p.y-arm.hand.y));
      }
    }
    if(last)largestTurn=Math.max(largestTurn,Math.abs(last.headYaw-headYaw));
    const op=joints.operation;
    if(op.input && op.mouse===0)typing++;
    if(op.input && op.mouse===1)mouse++;
    last={headYaw,joints};
    count++;
  }
  assert.ok(profile>80 && back>600 && typing>50 && mouse>100,
    `${a.id} has a full seated turn, keyboard and mouse cycle`);
  frame(20,1,'task',true);
  const fixed=JSON.stringify(state.cache);
  frame(110,1,'task',true);
  assert.equal(JSON.stringify(state.cache),fixed,`${a.id} completely still in reduced motion`);
}
assert.ok(largestTurn<.06,'no snap during profile change');
assert.ok(largestJump<.55,'continuous keyboard–mouse transition');
const mail=group.find(a=>a.id==='mail');
mail.state='idle';
const sleeper=mount(mail);
let wasAsleep=false;
for(let i=0;i<9*120;i++){
  const pose=sleeper.frame(40+i/120,1,'idle');
  if(pose.face.sleep===1) {
    wasAsleep=true;
    assert.equal(pose.face.blink,0);
    assert.equal(pose.joints.operation.input,false);
    assert.equal(sleeper.attrs('sleep').display,'inline');
    assert.equal(sleeper.attrs('iris-left').display,'none');
  }
}
assert.ok(wasAsleep);
mail.state='running';
const awake=sleeper.frame(49,1,'task');
assert.equal(awake.face.sleep,0);
assert.equal(sleeper.attrs('sleep').display,'none');
assert.ok(awake.face.blink>.6,'new task opens eyes immediately');
let settled;
for(let i=1;i<=120;i++)settled=sleeper.frame(49+i/120,1,'task');
assert.ok(settled.body.sleep<.01);
assert.ok(!settled.joints.operation.leftBusy && !settled.joints.operation.rightBusy);
console.log(`Whale seating passed: ${count} working poses + 1080 sleep samples, ≥${nearest.toFixed(2)} units to monitor, max head Δ ${largestTurn.toFixed(4)} rad, hand Δ ${largestJump.toFixed(3)}.`);
