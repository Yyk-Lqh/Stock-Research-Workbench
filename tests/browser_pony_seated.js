/* gstack browse eval after tests/browser_whale_raster.js. Six actual work rigs,
 * 168 samples each at 30 Hz, followed by full rise and sit cycles at 60 Hz. */
WhaleRaster.run('__seatedVerification', async report => {
  const {roles,create,paint,raster,headBox,isolate,silhouette,point,hidden,assert} = WhaleRaster;
  // A rear lock fades continuously through 50% opacity as she turns. Preserve
  // fractional coverage so thresholding does not drop the whole lock at once.
  function alphaIoU(before,after) {
    let intersection=0,union=0;
    for(let i=3;i<after.length;i+=4) {
      intersection+=Math.min(before[i],after[i]);
      union+=Math.max(before[i],after[i]);
    }
    return intersection/union;
  }
  const workers=roles.filter(r=>r.station);
  assert(workers.length===6, 'Expected six staffed desks');
  const rows=[], metrics=[];
  let transitionSamples=0, keyboard=0, mouse=0;
  for (const role of workers) {
    const p=create(role), states=new Set();
    const desk=document.querySelector('[data-office-desk="'+role.id+'"]');
    const keys=desk?.querySelector('.office-keyboard path');
    const pointer=desk?.querySelector('.office-mouse ellipse');
    assert(keys && pointer, role.id+' missing desk devices');
    const palm = side => {
      const joint=point(p.group,'.whale-arm-'+side+' .whale-hand');
      return new DOMPoint(joint.x*WhaleMotion.scale, joint.y*WhaleMotion.scale+PonyFloor.furniture.seat);
    };
    let previous=null, lastPin=null, lowest=1, heightAtSeat, highest=0, maxPinDelta=0, rearFrames=0;
    const hands=[],leftHeights=[];
    for (let frame=0; frame<168; frame++) {
      const {body}=paint(p,frame/30,{pose:'seated'});
      const image=await raster(isolate(p.svg,'.whale-head'),2,headBox);
      const head=silhouette(image);
      const label=role.id+' seated frame '+frame;
      assert(head.width>50 && head.height>45 && head.area>1700, label+' head missing or collapsed');
      if (!frame) heightAtSeat=head.cy;
      // The seeded work cycle can already be mid-glance on the first frame.
      // Test actual head orientation over the full sequence, including turns.
      if (Math.cos(body.headYaw)<=-.54) {
        assert(hidden(p.group,'.whale-face') && hidden(p.group,'.whale-eyes'),label+' face visible on back');
        rearFrames++;
      } else if (Math.cos(body.headYaw)>-.4) {
        assert(!hidden(p.group,'.whale-face') && !hidden(p.group,'.whale-eyes'),label+' missing turned face');
      }
      const overlap=previous?alphaIoU(previous,image.data):1;
      assert(overlap>.94, label+' abrupt head change '+overlap);
      if (p.group.querySelector('.whale-pin .whale-accent')) {
        const pin=point(p.group,'.whale-pin');
        if (lastPin) {
          const delta=Math.hypot(pin.x-lastPin.x,pin.y-lastPin.y);
          maxPinDelta=Math.max(maxPinDelta,delta);
          assert(delta<6,label+' ornament jumped '+delta);
        }
        lastPin=pin;
      }
      lowest=Math.min(lowest,overlap);
      highest=Math.max(highest,Math.abs(head.cy-heightAtSeat));
      states.add(head.area+' '+head.cx.toFixed(2)+' '+head.cy.toFixed(2));
      const left=palm('left'), right=palm('right');
      assert(keys.isPointInFill(left) && left.x<0,label+' left palm outside left key bank '+[left.x,left.y]);
      assert(right.x>0,label+' crossed arms '+[left.x,right.x]);
      keyboard++;
      leftHeights.push(left.y);
      hands.push(right);
      if (frame) assert(Math.hypot(right.x-hands[frame-1].x,right.y-hands[frame-1].y)<4,
        label+' right palm jumped between devices');
      rows.push({id:role.id,frame,iou:overlap});
      previous=image.data;
      report.samples=rows.length;
    }
    assert(rearFrames>60,role.id+' never settled into a sustained back view');
    assert(states.size>10,role.id+' motionless head');
    assert(highest<10,role.id+' head drifted away from shoulders');
    assert(Math.max(...leftHeights)-Math.min(...leftHeights)>.5,role.id+' frozen typing hand');
    // Drive the same blend as the live office so even a role that paused or
    // typed for the entire window is checked at both physical device endpoints.
    let previousRight=null;
    for (let frame=0; frame<=48; frame++) {
      p.actor.deviceBlend=frame/48;
      paint(p,168/30+frame/60,{pose:'seated'});
      const right=palm('right');
      if (frame===0) {
        assert(keys.isPointInFill(right) && right.x>0,role.id+' right palm outside right key bank '+[right.x,right.y]);
        keyboard++;
      } else if (frame===48) {
        assert(pointer.isPointInFill(right),role.id+' right palm off mouse '+[right.x,right.y]);
        mouse++;
      }
      if (previousRight) assert(Math.hypot(previousRight.x-right.x,previousRight.y-right.y)<1.5,
        role.id+' skipped the arc from keyboard to mouse at '+frame);
      previousRight=right;
    }
    const start=168/30+49/60;
    let lastY=null;
    for (const [pose,count,offset] of [['rising',33,0],['sitting',42,34]]) {
      for (let frame=0; frame<=count; frame++) {
        const t=frame/count, eased=t*t*(3-2*t), sit=pose==='sitting'?eased:1-eased;
        paint(p,start+(offset+frame)/60,{pose,sit,dx:0,dy:-1});
        const shape=silhouette(await raster(p.svg,2));
        const label=role.id+' '+pose+' '+frame;
        assert(shape.width>48 && shape.height>96 && shape.area>3500,label+' collapsed during turn');
        if (lastY!==null) assert(Math.abs(shape.cy-lastY)<3,label+' abrupt vertical displacement');
        lastY=shape.cy;
        transitionSamples++;
      }
    }
    metrics.push({id:role.id,min:lowest,distinct:states.size,headTravel:highest,maxPinDelta,rearFrames});
  }
  assert(rows.length===1008 && transitionSamples===462,'Missing frame samples');
  const worst=rows.reduce((a,b)=>a.iou<b.iou?a:b);
  return {frames:168,samples:rows.length,transitionSamples,min:worst,roles:metrics,keyboard,mouse,
    mean:rows.reduce((n,row)=>n+row.iou,0)/rows.length,
    note:'Consecutive 30 Hz head masks, plus whole-body sit/rise and transformed palm centers in real desk paths'};
});
