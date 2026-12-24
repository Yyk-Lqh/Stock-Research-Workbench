/* gstack browse eval after tests/browser_whale_raster.js. The historical
 * __scarfColors result now measures visible, unoccluded whale hair ornaments. */
WhaleRaster.run('__scarfColors', async report => {
  const {roles,colors,create,paint,walk,raster,assert}=WhaleRaster;
  const scale=4,span=124;
  const hue = (r,g,b) => {
    const max=Math.max(r,g,b), min=Math.min(r,g,b), d=max-min;
    const h=d?(max===r?(g-b)/d:max===g?(b-r)/d+2:(r-g)/d+4)/6:0;
    return {h:(h+1)%1,s:max?d/max:0};
  };
  const rows=[];
  async function check(p, mirror, phase) {
    const id=p.actor.id;
    const copy=p.svg.cloneNode(true);
    const accents=[...copy.querySelectorAll('.whale-head .whale-accent')];
    for (const side of ['left','right']) assert(copy.querySelector('.whale-fin-'+side+' .whale-accent'),
      id+' has no '+side+' fin gem');
    if (id!=='main') assert(copy.querySelector('.whale-pin .whale-accent'),id+' has no role pin');
    // Opposite diagnostic colors expose only the contribution of the paint
    // layer, preserving real strokes, clips, hair occlusion, and transparency.
    // Reuse one parsed model for three side-by-side samples. The first has no
    // override and keeps the exact production fill through the CSS fallback.
    const ns=copy.namespaceURI, source=copy.firstElementChild;
    const defs=document.createElementNS(ns,'defs');
    source.id='whale-palette-probe';
    for (const el of accents) el.setAttribute('fill','var(--tint,'+el.getAttribute('fill')+')');
    defs.append(source);
    copy.append(defs);
    for(const [index,tint] of [null,'#000000','#ffffff'].entries()) {
      const layer=document.createElementNS(ns,'use');
      layer.setAttribute('href','#'+source.id);
      layer.setAttribute('x',index*span);
      if (tint) layer.style.setProperty('--tint',tint);
      copy.append(layer);
    }
    const {data,height}=await raster(copy,scale,[-span/2,-108,span*3,60]);
    const width=span*scale,mask=new Uint8Array(width*height);
    const offset=i=>4*(Math.floor(i/width)*width*3 + i%width);
    for(let i=0;i<mask.length;i++) {
      const black=offset(i)+width*4, white=black+width*4;
      mask[i]=Number(data[white]-data[black]>=250 && data[white+1]-data[black+1]>=250 &&
        data[white+2]-data[black+2]>=250 && data[white+3]>=250);
    }
    const rgb=colors[id].slice(1).match(/../g).map(v=>parseInt(v,16)), wanted=hue(...rgb);
    let samples=0,bad=0,maxHue=0,maxChannel=0;
    for(let y=1;y<height-1;y++) for(let x=1;x<width-1;x++) {
      const i=y*width+x;
      if (!mask[i]) continue;
      let inside=true;
      for(let dy=-1;dy<=1;dy++) for(let dx=-1;dx<=1;dx++) {
        if (!mask[i+dy*width+dx]) inside=false;
      }
      if (!inside) continue;
      const at=offset(i), value=hue(data[at],data[at+1],data[at+2]), delta=Math.abs(value.h-wanted.h);
      const diff=Math.min(delta,1-delta);
      const channel=Math.max(...rgb.map((v,k)=>Math.abs(v-data[at+k])));
      maxHue=Math.max(maxHue,diff);
      maxChannel=Math.max(maxChannel,channel);
      samples++;
      if(value.s<.25 || diff>.015 || data[at+3]<240 || channel>6) bad++;
    }
    rows.push({id,mirror,phase,samples,bad,maxHue,maxChannel});
    report.poses=rows.length;
  }
  for(const role of roles) for(const mirror of [-1,1]) {
    for (const angle of [90,135]) {
      const p=create(role), theta=angle*Math.PI/180;
      for(let frame=0;frame<18;frame++) {
        walk(p,frame*Math.PI/9,mirror*Math.sin(theta),Math.cos(theta));
        await check(p,mirror,'walk '+angle+'° '+frame);
      }
    }
    for(const pose of ['idle','seated','sitting','rising','door-handle','door-close']) {
      const p=create(role);
      const sit=pose==='seated'?1:['sitting','rising'].includes(pose)?.5:0;
      paint(p,1.4,{pose,sit,dx:mirror,dy:0});
      await check(p,mirror,pose);
    }
  }
  const failures=rows.filter(r=>!r.samples || r.bad);
  report.failures=failures.slice(0,12);
  assert(rows.length===588,'Missing roles or angles');
  assert(!failures.length,failures.length+' poses have missing or incorrect role color');
  return {poses:rows.length,samples:rows.reduce((n,r)=>n+r.samples,0),
    maxHue:Math.max(...rows.map(r=>r.maxHue)),maxChannel:Math.max(...rows.map(r=>r.maxChannel))};
});
