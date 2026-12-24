// Reference landmarks, projected gait and unique layered art for all seven roles.
const assert=require('node:assert/strict');
const {actors,rig,art,mount}=require('./whale_fixture.cjs');
const tau=Math.PI*2, ids=new Set(), styles=new Set(), names=new Set();
const colors={main:'#dc092a',prediction:'#74bc6d',risk:'#6900f1',advice:'#f0d415',
  charts:'#19d8c4',mail:'#1698eb',assistant:'#e58b36'};
const roles=actors();
assert.equal(roles.length,7);
let maxDelta=0,minSpan=Infinity,maxSpan=0;
for(const a of roles) {
  assert.equal(a.color,colors[a.id]);
  styles.add(art.profiles[a.id].style);
  names.add(art.profiles[a.id].name);
  const {html,frame,attrs}=mount(a);
  assert.ok(html.includes(`<title>${a.name}</title>`),a.id+' role tooltip');
  assert.doesNotMatch(html,/<script|<foreignObject|https?:|pony-(?:hoof|muzzle|ear|scarf)|(?:^|[ "])NaN/);
  const layers=Array.from(html.matchAll(/<image [^>]*>/g),m=>m[0]);
  assert.ok(layers.length>=28,'independent joint textures');
  for(const layer of layers){
    assert.match(layer,/href="data:image\/webp;base64,UklGR/,'local WebP');
    const w=Number(/ width="([^"]+)"/.exec(layer)[1]), h=Number(/ height="([^"]+)"/.exec(layer)[1]);
    assert.ok(w>0&&w<100&&h>0&&h<102,'no entire character or sheet');
  }
  assert.match(html,new RegExp(a.color));
  for(const markup of [html,rig.markup(a)]) {
    const local=new Set();
    for(const [,id] of markup.matchAll(/ id="([^"]+)"/g)) {
      assert.ok(!ids.has(id),`duplicate SVG definition ${id}`);
      local.add(id);ids.add(id);
    }
    for(const [,ref] of markup.matchAll(/url\(#([^)]+)\)/g))assert.ok(local.has(ref),`unresolved ${ref}`);
    assert.equal(markup.match(/<clipPath\b/g).length,4,'independent iris and lid masks');
    assert.ok(local.size>=20,'gradients, eyes and shadow defined inline');
  }
  Object.assign(a,{pose:'walking',speed:118,present:true,dx:0,dy:1});
  for(let i=0;i<=8;i++) {
    a.dx=Math.sin(tau*i/8);a.dy=Math.cos(tau*i/8);
    frame(i,0,'idle',true);
    const visible=attrs('face').display!=='none';
    assert.equal(visible,i<3||i>5,'rear arc has no face, including both rear diagonals');
    assert.equal(attrs('eyes').display!=='none',visible);
    if(visible){
      const eyes=['left','right'].filter(s=>attrs('eye-'+s).display!=='none');
      assert.equal(eyes.length,i===2||i===6?1:2,'projected eye count');
      for(const s of eyes) {
        assert.equal(attrs('iris-'+s).display,'inline');
        assert.match(attrs('lid-'+s).d,/Z$/);
        assert.ok(attrs('lash-'+s).d.length>30);
      }
    }
  }
  // Keep the original 721 phases (40 sub-samples for each of 18 keys).
  // Check the actual moving skeleton and contours rather than traced frames.
  a.dx=1;a.dy=0;
  let previous,first;
  for(let i=0;i<=720;i++) {
    a.phase=tau*i/720;
    const {body,feet,joints}=frame(10+i/1440);
    const coords=[body.x,body.y,body.headX,body.headY,body.tilt];
    for(const s of ['left','right']) {
      const arm=joints[s],leg=feet[s];
      for(const pt of [arm.shoulder,arm.elbow,arm.hand,leg.hip,leg.knee,leg.ankle,leg.foot])coords.push(pt.x,pt.y);
      assert.match(attrs('sleeve-'+s).d,/Z$/);
      assert.match(attrs('forearm-'+s).d,/Z$/);
      assert.ok(arm.reachable);
    }
    assert.ok(coords.every(Number.isFinite));
    if(previous) {
      assert.equal(coords.length,previous.length);
      for(let j=0;j<coords.length;j++)maxDelta=Math.max(maxDelta,Math.abs(coords[j]-previous[j]));
    }
    const span=Math.abs(feet.right.foot.x-feet.left.foot.x);
    minSpan=Math.min(minSpan,span);maxSpan=Math.max(maxSpan,span);
    const gait=[feet.left.foot.x,feet.right.foot.x,feet.left.foot.y,feet.right.foot.y,body.swing];
    if(!i)first=gait;
    if(i===720)gait.forEach((v,j)=>assert.ok(Math.abs(v-first[j])<1e-8,'stride closes'));
    previous=coords;
  }
}
assert.equal(styles.size,7);assert.equal(names.size,7);
assert.ok(maxDelta<4,`interpolated gait delta ${maxDelta}`);
assert.ok(maxSpan-minSpan>18,'stride opens and contracts');
const mail={id:'mail',seed:3,state:'idle',pose:'seated',phase:0};
assert.equal(rig.expression(mail,0,'idle').sleep,1);
assert.equal(rig.operation(mail,0,'idle').input,false);
assert.equal(rig.expression(mail,4,'轨道赛车').sleep,0);
assert.equal(rig.expression({...mail,state:'running'},0,'task').sleep,0);
assert.equal(rig.expression(mail,0,'idle',true).sleep,0);
console.log(`Whale art passed: 7 styles, ${ids.size} scoped IDs, 7 × 721 gait phases, ${maxDelta.toFixed(3)} maximum delta, ${minSpan.toFixed(1)}–${maxSpan.toFixed(1)} stride.`);
