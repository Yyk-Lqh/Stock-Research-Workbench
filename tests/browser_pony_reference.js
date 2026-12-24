/* gstack browse eval after tests/browser_whale_raster.js. Compare the rendered
 * proportions to the uploaded design and the 3x silhouette to a 6x sample.
 * This is a resolution and motion check, not a claim of pixel identity to art. */
WhaleRaster.run('__referenceVerification', async report => {
  const {roles,create,paint,walk:step,raster,silhouette,isolate,iou,hidden,point,assert} = WhaleRaster;
  const tau = 2*Math.PI;
  async function compare(svg, limit, label) {
    const small = await raster(svg,3), large = await raster(svg,6);
    const shape = silhouette(small), mask = new Uint8Array(shape.mask.length);
    // Integrate 2×2 supersamples before thresholding to avoid nearest-neighbor bias.
    const {data, width} = large;
    for (let i=0; i<mask.length; i++) {
      const at=4*(Math.floor(i/small.width)*2*width + (i%small.width)*2)+3;
      const sum=data[at]+data[at+4]+data[at+width*4]+data[at+width*4+4];
      mask[i] = Number(sum>=512);
    }
    const ratio = iou(mask,shape.mask);
    assert(ratio>limit, label+' cross-resolution IoU '+ratio);
    return {shape,ratio,image:small};
  }
  function facePixels({data,x,y,width,height,scale}) {
    let count=0,sumX=0;
    // Restrict to the head. Bare hands below the chin are intentionally excluded.
    for (let row=0; row<height; row++) {
      const v=y+(row+.5)/scale;
      if (v< -99 || v> -61) continue;
      for (let col=0; col<width; col++) {
        const u=x+(col+.5)/scale, at=4*(row*width+col);
        const r=data[at],g=data[at+1],b=data[at+2];
        if (data[at+3]>245 && r>230 && g>175 && b>147 && r-g>5 && r-b>11 && r-b<86) {
          count++;
          sumX+=u;
        }
      }
    }
    return {area:count/(scale*scale),x:sumX/Math.max(1,count)};
  }
  const ids = new Set(), front = [], back = [], turns = [];
  let doorContacts=0, maxDoorError=0;
  let turnFrames=0, minTurnIoU=1, maxFlukeDelta=0, maxPinDelta=0;
  for(const role of roles) {
    const probe=create(role), label=role.id+' standing';
    for(const node of probe.group.querySelectorAll('[id]')) {
      assert(!ids.has(node.id), 'Shared SVG definition '+node.id);
      ids.add(node.id);
    }
    paint(probe,0,{reduced:true});
    const {shape,ratio,image} = await compare(probe.svg,.975,label);
    // Source image gives about .70 width/height, 2.17 heads, and shoes at y=0.
    assert(shape.height>=115 && shape.height<=133 && Math.abs(shape.bottom)<2,
      label+' height or shoe baseline '+[shape.height,shape.bottom]);
    assert(shape.width/shape.height>.58 && shape.width/shape.height<.88,
      label+' width/height '+shape.width/shape.height);
    assert(shape.area>4200 && shape.area<9800, label+' occupied area '+shape.area);
    assert(!hidden(probe.group,'.whale-face') && !hidden(probe.group,'.whale-eyes'),label+' hidden face');
    // Reference sheet landmarks use the top of the lace (excluding the
    // sprout), the chin and the two eye centers, all in foot-relative units.
    const bonnet=silhouette(await raster(isolate(probe.svg,'.whale-bonnet'),3));
    const face=silhouette(await raster(isolate(probe.svg,'[data-part="skin"]'),3));
    const heads=shape.height/(face.bottom-bonnet.bottom+bonnet.height);
    assert(heads>=2 && heads<=2.3,label+' head to height ratio '+heads);
    const eyes=['left','right'].map(side=>point(probe.group,'.whale-eye-'+side));
    const eyeSpacing=(eyes[1].x-eyes[0].x)/shape.height;
    assert(eyeSpacing>.14 && eyeSpacing<.19,label+' eye spacing '+eyeSpacing);
    for(const eye of eyes) {
      const depth=1+(eye.y-shape.bottom)/shape.height;
      assert(depth>.39 && depth<.47,label+' eye line '+depth);
      // Require a visible blue iris with both a dark eyelid and highlights
      // in the composite. A displaced bang can hide a valid eye layer.
      let blue=0,dark=0,light=0;
      const col=Math.round((eye.x-image.x)*image.scale), row=Math.round((eye.y-image.y)*image.scale);
      const inIris=k=>image.data[k+2]-image.data[k]>30 || image.data[k]<75;
      for(let v=row-14;v<=row+14;v++) for(let u=col-12;u<=col+12;u++) {
        const at=4*(v*image.width+u), r=image.data[at],g=image.data[at+1],b=image.data[at+2];
        if (b>125 && b-r>50 && b-g>12) blue++;
        if (r<75 && g<75 && b<115) dark++;
        // A white glint has blue iris or dark pupil on either side.
        // This excludes the much larger cream-colored cheek area.
        if (r>235 && g>235 && b>235 && inIris(at-20) && inIris(at+20)) light++;
      }
      assert(blue>75 && dark>15 && light>4,label+' missing eye details '+[blue,dark,light]);
    }
    front.push(shape.mask);
    if (role.id==='main') report.still = {silhouetteIoU:ratio, width:shape.width, height:shape.height, bottom:shape.bottom,heads,eyeSpacing};
    const faces = {};
    for(const angle of [0,45,-45,90,-90,135,-135,180]) {
      const p=create(role), theta=angle*Math.PI/180;
      step(p,0,Math.sin(theta),Math.cos(theta));
      const image=await raster(p.svg,3), silhouetteAtAngle=silhouette(image);
      const rear=Math.abs(angle)>120, key=role.id+' '+angle+'°';
      assert(hidden(p.group,'.whale-face')===rear && hidden(p.group,'.whale-eyes')===rear,
        key+' wrong visible face layers');
      assert(silhouetteAtAngle.width>48 && silhouetteAtAngle.height>110,key+' collapsed body');
      faces[angle]=facePixels(image);
      // The cream-colored paper on the mail clip falls in the skin range.
      // Keep the full composite for occlusion/back checks. Measure direction
      // from the face itself so the clip cannot steer the cheek centroid.
      if(!rear) {
        assert(faces[angle].area>(Math.abs(angle)===90?12:40),key+' occluded face');
        faces[angle]=facePixels(await raster(isolate(p.svg,'.whale-face'),3));
      }
      if (angle===180) back.push(silhouetteAtAngle.mask);
      turns.push({id:role.id,angle,face:faces[angle]});
    }
    assert(faces[0].area>100,role.id+' missing rendered face');
    assert(faces[180].area<faces[0].area*.06,role.id+' face colors leaked onto back');
    for(const sign of [1,-1]) {
      const quarter=faces[sign*45],side=faces[sign*90];
      assert(quarter.area>40 && side.area>12,role.id+' invisible profile '+sign);
      assert(sign*(quarter.x-faces[0].x)>2 && sign*(side.x-quarter.x)>1,
        role.id+' profile does not follow heading '+sign);
      for(const pose of ['door-handle','door-close']) {
        const p=create(role);
        for(const time of [1.23,1.4,1.92,2.29]) {
          paint(p,time,{pose,dx:sign,dy:0});
          const {doorAction:action}=p.actor;
          assert(action.pressed, 'Expected a grip or swing sample');
          const handle=PonyDoor.geometry(action.open).handle(action.side);
          const origin=WhaleMotion.origin(p.actor), hand=point(p.group,'.whale-arm-right .whale-hand');
          const error=Math.hypot(origin.x+hand.x*WhaleMotion.scale-handle.x,
            origin.y+hand.y*WhaleMotion.scale-handle.y);
          assert(error<.05,role.id+' '+action.side+' '+pose+' palm missed handle by '+error);
          maxDoorError=Math.max(maxDoorError,error);
          doorContacts++;
        }
      }
    }
    // Walk a full circle at 60 Hz on one rig. Passing through +π to -π is
    // especially sensitive to a flipped face, hair ornament or tail.
    const p=create(role);
    let previous=null, arc=0;
    for(let frame=0; frame<=120; frame++) {
      const theta=tau*frame/120, dx=Math.sin(theta), dy=Math.cos(theta);
      if (frame) {
        p.actor.x+=2*dx;
        p.actor.y+=2*dy;
      }
      const {body}=paint(p,frame/60,{pose:'walking',phase:tau*frame*2/PonyFloor.stride,dx,dy});
      const image=await raster(p.svg,2);
      const label=role.id+' turn '+frame, shape=silhouette(image);
      assert(shape.width>48 && shape.height>104,label+' collapsed profile');
      const pin=point(p.group,'.whale-pin'), fluke=point(p.group,'.whale-fluke');
      if (previous) {
        const delta=body.yaw-previous.yaw;
        const angle=Math.atan2(Math.sin(delta),Math.cos(delta));
        assert(angle>=0 && angle<.09,label+' reversed or jumped heading '+angle);
        arc+=angle;
        // Count fractional pixel coverage across moving hair and lace.
        // Thresholding a whole fading strand at 50% would discard it in a
        // single frame. Keep the original binary checks for solid key poses.
        let intersection=0,union=0;
        for(let i=3;i<image.data.length;i+=4){
          intersection+=Math.min(previous.rgba[i],image.data[i]);
          union+=Math.max(previous.rgba[i],image.data[i]);
        }
        const overlap=intersection/union;
        const pinDelta=Math.hypot(pin.x-previous.pin.x,pin.y-previous.pin.y);
        const flukeDelta=Math.hypot(fluke.x-previous.fluke.x,fluke.y-previous.fluke.y);
        assert(overlap>.90,label+' disconnected silhouettes '+overlap);
        assert(pinDelta<4 && flukeDelta<8,label+' ornament or tail jumped '+[pinDelta,flukeDelta]);
        minTurnIoU=Math.min(minTurnIoU,overlap);
        maxPinDelta=Math.max(maxPinDelta,pinDelta);
        maxFlukeDelta=Math.max(maxFlukeDelta,flukeDelta);
      }
      previous={rgba:image.data,yaw:body.yaw,pin,fluke};
      report.turnFrames=++turnFrames;
    }
    assert(arc>tau-.35 && arc<=tau+.05,role.id+' did not complete the turn '+arc);
  }
  for(const view of [front,back]) for(let i=1; i<roles.length; i++) for(let j=0; j<i; j++) {
    assert(iou(view[i],view[j])<.999,roles[i].id+' and '+roles[j].id+' differ by color alone');
  }
  const walk = [], main=roles.find(r=>r.id==='main');
  for(const direction of [-1,1]) {
    const p=create(main), contacts=[];
    let prior=null;
    // Include all 18 original phase positions plus every halfway point.
    for(let frame=0; frame<36; frame++) {
      step(p,tau*frame/36,direction,0);
      const label='walk '+direction+' frame '+frame;
      const {shape,ratio,image} = await compare(p.svg,.96,label);
      const adjacent=prior?iou(prior,shape.mask):1;
      assert(adjacent>.94,label+' abrupt silhouette change '+adjacent);
      assert(Math.abs(shape.bottom)<2,label+' floating or sunken shoe '+shape.bottom);
      let sumX=0, count=0;
      for(let i=0; i<shape.mask.length; i++) {
        const y=image.y+Math.floor(i/image.width)/image.scale;
        if (shape.mask[i] && y>=shape.bottom-1.5) {
          sumX+=image.x+(i%image.width+.5)/image.scale;
          count++;
        }
      }
      assert(count>0,label+' no contact');
      contacts.push(sumX/count);
      prior=shape.mask;
      walk.push({direction,frame,iou:ratio,adjacent});
      report.frames=walk.length;
    }
    assert(Math.max(...contacts)-Math.min(...contacts)>6,'Stationary shoes in walk '+direction);
  }
  return {roles:roles.length,definitions:ids.size,views:turns.length,doorContacts,maxDoorError,walk,
    turnFrames,minTurnIoU,maxFlukeDelta,maxPinDelta,
    minWalkIoU:Math.min(...walk.map(row=>row.iou)),
    meanWalkIoU:walk.reduce((n,row)=>n+row.iou,0)/walk.length,
    minAdjacent:Math.min(...walk.map(row=>row.adjacent)),
    note:'3x vs 6x alpha masks without ground shadow, independent proportion, foot and face checks'};
});
