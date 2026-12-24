const assert=require('node:assert/strict');
const {actors,rig,mount}=require('./whale_fixture.cjs');
const expected=['neutral','smile','laugh','surprised','puzzled','focus','thinking','frown','sleepy',
  'asleep','yawn','shy','relaxed','welcome','success'];
const easeFields=['blink','arc','brow','smile','open','blush','tilt','nod','pupil'];
const features=f=>easeFields.map(k=>f[k]);
const cast=actors();
assert.deepEqual(Object.keys(rig.expressions),expected);
const roleBeats=[],starts=[],palette=new Set();
for(const [i,name] of expected.entries()){
  const next=expected[(i+1)%expected.length];
  const before=features(rig.face(name)),after=features(rig.face(next));
  palette.add(before.join());
  for(let step=0;step<=60;step++){
    const v=features(rig.face(name,next,step/60));
    for(const [j,start] of before.entries()){
      assert.ok(Number.isFinite(v[j]));
      assert.ok(Math.abs(v[j]-start-(after[j]-start)*step/60)<1e-8,`${name} ${easeFields[j]}`);
    }
  }
}
assert.equal(palette.size,15);
for(const a of cast){
  Object.assign(a,{present:true,state:'idle',pose:'idle'});
  const {frame,state,attrs}=mount(a);
  const expressions=new Set();
  for(const name of expected){
    const pose=rig.sample(state,a,0,0,'idle',true);
    pose.face=rig.face(name);
    const arms=rig.arms(a,rig.origin(a),0,0,'idle',true,null,pose.body);
    rig.paint(state,pose,arms,rig.legs(a,0,true,pose.body));
    expressions.add([attrs('lash-left').d,attrs('brow-left').transform,attrs('lips').d,
      attrs('cheeks').opacity,attrs('iris-left').transform].join());
    if(['laugh','asleep'].includes(name))
      assert.equal(attrs('iris-left').display,'none','no iris through closed lid');
  }
  assert.equal(expressions.size,15,`${a.id} projects all expressions`);
  const spans=[],blinks=[],breaths=[];
  const threshold=rig.expression(a,0,'idle',true).blink*.9;
  let start;
  for(let i=0;i<45*120;i++){
    const t=i/120,f=rig.expression(a,t,'idle');
    if(i%120===0)breaths.push(f.breath.toFixed(3));
    if(f.blink<threshold && start==null)start=t;
    if(f.blink>=threshold && start!=null){spans.push(t-start);blinks.push(start);start=null;}
  }
  assert.ok(blinks.length>=7);
  for(let i=1;i<blinks.length;i++){
    const interval=blinks[i]-blinks[i-1];
    assert.ok(interval>=2.5&&interval<=6.02,`${a.id} blink interval ${interval}`);
    assert.ok(spans[i]>.09 && spans[i]<.23,'eye closes and opens in a fraction of a second');
  }
  starts.push(blinks.slice(0,5).join());
  roleBeats.push(breaths.join());
  // The root of the stalk stays joined to the lumbar region even when
  // its tip crosses the hip line. Test actual paint through two turns.
  let previous;
  for(let ix=0;ix<=480;ix++){
    const angle=ix*Math.PI/120;
    Object.assign(a,{pose:'walking',speed:108,dx:Math.sin(angle),dy:Math.cos(angle),phase:ix*.14});
    const {body}=frame(100+ix/120);
    const coords=attrs('stem').d.match(/-?[\d.]+/g).map(Number);
    assert.ok(Math.abs(coords.at(-2)-coords[0]-10)<.002,'tail never collapses to a line');
    assert.ok(Math.abs((coords[0]+coords.at(-2))/2-body.x+Math.sin(body.yaw)*11)<.002);
    if(previous)assert.ok(Math.abs(previous-body.yaw)<.03,`${a.id} crosses the ±π seam`);
    previous=body.yaw;
  }
  const interrupted=state.channels.tip.x;
  a.pose='waiting';a.speed=0;
  frame(104+1/120);
  assert.ok(Math.abs(state.channels.tip.x-interrupted)<1,'hair retains its velocity on stop');
  const before=JSON.stringify(state.cache);
  frame(105,0,'idle',true);
  assert.notEqual(JSON.stringify(state.cache),before);
  const still=JSON.stringify(state.cache);
  frame(130,0,'idle',true);
  assert.equal(JSON.stringify(state.cache),still,'reduced motion is deterministic');
}
assert.equal(new Set(starts).size,7,'all roles blink independently');
assert.equal(new Set(roleBeats).size,7,'all roles breathe independently');
const lead=cast.find(a=>a.id==='main');
Object.assign(lead,{completionAt:4,state:'completed',pose:'seated'});
assert.equal(rig.completionGesture(lead,4.8).name,'confirm');
for(const state of ['idle','failed','canceled','running','simulated','submitted'])
  assert.equal(rig.completionGesture({...lead,state},4.8),null);
assert.equal(rig.completionGesture(lead,5.701),null);
assert.equal(rig.completionGesture(lead,4.8,true),null);
assert.equal(rig.completionGesture({...lead,id:'risk'},4.8),null);
const helper=cast.find(a=>a.id==='assistant');
helper.pose='idle';
const hello=rig.greetingGesture(helper,.65);
assert.equal(hello.trigger,'greeting');
assert.equal(rig.expression(helper,.65,'idle',false,hello).name,'laugh');
assert.equal(rig.greetingGesture(helper,1.451),null);
assert.equal(rig.greetingGesture(helper,.55,true),null);
const mail=cast.find(a=>a.id==='mail');
mail.pose='seated';
const bed=mount(mail);
for(let i=0;i<=60;i++){
  const {joints}=bed.frame(i/120,1,'sleep');
  for(const hand of [joints.left.hand,joints.right.hand]){
    const y=mail.y+hand.y*rig.scale-mail.deskY;
    assert.ok(y>-1&&y<2.5,'sleeping palms rest on the desk');
  }
  assert.equal(joints.operation.input,false);
}
console.log('Whale expressions passed: 105 distinct role/face pairs, independent eyelids and breath, two turns per role, tail attachment, rest, greeting and receipt gates.');
