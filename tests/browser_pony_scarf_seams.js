/* gstack browse eval after tests/browser_whale_raster.js. Retain the original
 * 4x alpha tolerance at the new neck, waist, sleeve and hand connections. */
WhaleRaster.run('__scarfSeams', async report => {
  const {roles,create,paint,walk,raster,point,assert}=WhaleRaster;
  let samples=0,totalGaps=0,poses=0;
  const failures=[];
  const scale=4;
  function check(p,image,mirror,frame) {
    const {width,height,x,y,data}=image;
    const index=(u,v)=>Math.floor((v-y)*scale)*width+Math.floor((u-x)*scale);
    const points=[];
    let gaps=0;
    function interior(u,v) {
      const alpha=data[index(u,v)*4+3];
      samples++;
      if (!(alpha>=240)) {
        gaps++;
        if (points.length<5) points.push({x:u,y:v,alpha});
      }
    }
    // Independently specified anatomy on the foot-anchored 124-unit model.
    // A rendered alpha mask used as its own baseline would hide hairline gaps.
    for(let v=-80+.125;v< -21;v+=.25) for(let u=-4+.125;u<4;u+=.25) interior(u,v);
    for(const side of ['left','right']) {
      const palm=point(p.group,'.whale-arm-'+side+' .whale-hand');
      for(let v=-1;v<=1;v+=.25) for(let u=-1;u<=1;u+=.25) interior(palm.x+u,palm.y+v);
      // The wrist turns independently of the body. Sweep the center strip
      // from the sleeve through the lace into the palm in cuff coordinates.
      const cuff='.whale-cuff-'+side;
      for(const u of [-.5,0,.5]) {
        const start=point(p.group,cuff,u,-7), end=point(p.group,cuff,u,1);
        for(let i=0;i<=32;i++) {
          const t=i/32;
          interior(start.x+(end.x-start.x)*t,start.y+(end.y-start.y)*t);
        }
      }
    }
    // Flood from the waist through actual painted pixels. Count disconnected
    // opaque parts below the crown, including cuffs, shoes, hair and flukes.
    const seen=new Uint8Array(width*height), queue=new Int32Array(seen.length);
    let read=0,end=1;
    queue[0]=index(0,-43);
    seen[queue[0]]=1;
    while (read<end) {
      const at=queue[read++];
      for(let dy=-1;dy<=1;dy++) for(let dx=-1;dx<=1;dx++) {
        const next=at+dy*width+dx;
        if (!seen[next] && data[next*4+3]>=64) {
          seen[next]=1;
          queue[end++]=next;
        }
      }
    }
    let detached=0;
    for(let i=index(x,-105);i<seen.length;i++) if(!seen[i] && data[i*4+3]>=240) detached++;
    assert(end>3500*scale*scale,p.actor.id+' missing body component');
    if(gaps || detached>scale*scale) failures.push({id:p.actor.id,mirror,frame,gaps,detached,points});
    totalGaps+=gaps;
    report.poses=++poses;
  }
  for(const role of roles) {
    const still=create(role);
    paint(still,0,{reduced:true});
    check(still,await raster(still.svg,scale),0,'idle');
    if (role.station) {
      const seated=create(role);
      for(const blend of [0,.5,1]) {
        seated.actor.deviceBlend=blend;
        paint(seated,blend*.4,{pose:'seated'});
        check(seated,await raster(seated.svg,scale),0,'seated '+blend);
      }
    }
    for (const mirror of [-1,1]) {
      const p=create(role);
      for(let frame=0;frame<36;frame++) {
        walk(p,frame*Math.PI/18,mirror,0);
        check(p,await raster(p.svg,scale),mirror,frame/2);
      }
      for(const pose of ['door-handle','door-close']) {
        const door=create(role);
        paint(door,1.4,{pose,dx:mirror,dy:0});
        check(door,await raster(door.svg,scale),mirror,pose);
      }
    }
  }
  Object.assign(report,{totalGaps,samples,failures:failures.slice(0,12)});
  assert(poses===557,'Expected 7 idle, 504 walking, 18 seated and 28 door poses');
  assert(!failures.length,failures.length+' poses contain transparent seams or detached parts');
  return {poses,totalGaps,samples,scale};
});
