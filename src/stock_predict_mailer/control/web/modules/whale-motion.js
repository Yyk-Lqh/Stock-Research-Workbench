/* Pose in local character coordinates. The floor owns translation and time.
 * The arm is a rigid two-bone chain in the picture plane: the drawn length
 * from shoulder to wrist is the same in every pose, so a pose can never look
 * like a longer arm. Anything a pose cannot reach with that length has to come
 * from the body (lean, shoulder shift), never from stretching the limb. */
globalThis.WhaleMotion = (() => {
  const scale=.88, tau=Math.PI*2, stride=PonyFloor.stride/scale;
  // Key pockets and mouse sit close to the apron so a chibi-sized forearm
  // can rest on them without the elbow having to leave the torso silhouette.
  const desk=Object.freeze({keyboard:{left:{x:-13.5,y:1},right:{x:12,y:1}},mouse:{x:23.5,y:1},seatY:PonyFloor.furniture.seat});
  // Drawn bone lengths. The model sheet rests the palm at (±19.2,-34) under a
  // shoulder at (±10,-54), a span of 22.01; 22.6 keeps that pose almost
  // straight and gives every other pose exactly the same drawn arm.
  const arm=Object.freeze({upper:11.07,lower:11.53});
  const unit=t=>Math.max(0,Math.min(1,t));
  const smooth=t=>{t=unit(t);return t*t*(3-2*t);};
  // Spread the door's quintic reach over the whole interval. This avoids
  // accelerating both the palm and its shoulder at the same instant.
  const progress=t=>Math.acos(1-2*unit(t))/Math.PI;
  const mix=(a,b,t)=>a+(b-a)*t;
  const lerp=(a,b,t)=>({x:mix(a.x,b.x,t),y:mix(a.y,b.y,t),z:mix(a.z||0,b.z||0,t)});
  // The elbow may fold almost completely: a hand on the chin sits closer to
  // the shoulder than any comfortable bend, and the arm still has to be drawn
  // at full length. It never opens past 165 degrees.
  const elbow=Object.freeze({min:8,max:165});
  const lowCos=Math.cos(elbow.min*Math.PI/180), highCos=Math.cos(elbow.max*Math.PI/180);
  // Farthest and nearest shoulder-to-wrist span the elbow limits allow.
  const reach=Object.freeze({
    max:Math.sqrt(arm.upper*arm.upper+arm.lower*arm.lower-2*arm.upper*arm.lower*highCos),
    min:Math.sqrt(arm.upper*arm.upper+arm.lower*arm.lower-2*arm.upper*arm.lower*lowCos)});
  // Fingertip distance from the wrist anchor. Both hand sprites are drawn so
  // their tip sits exactly here, which keeps shoulder-to-fingertip constant.
  const handReach=3.1;
  function walkingWeight(actor,body,reduced) {
    const value=body.walk??Number(actor.pose==='walking');
    return reduced||value<1e-5?0:value;
  }

  function origin(actor) {
    const action=actor.doorAction;
    if (!action) return {x:actor.x,y:actor.y};
    const outside=action.side==='outside';
    // The outside operator is behind the wall. Follow the foreshortened leaf
    // while gripping it, without moving the collision body through a closed door.
    const follow=outside ? PonyDoor.geometry(action.open).handle('outside').x-PonyDoor.geometry(0).handle('outside').x : 0;
    return {x:actor.x+follow+(outside?1:-1)*action.lean,y:actor.y};
  }

  // Cosine rule plus an elbow pole (preferred bend direction) in the drawing
  // plane. Both links keep their drawn length, so the chain is rigid: the arm
  // drawn from shoulder to wrist is arm.upper+arm.lower in every pose.
  function solve(shoulder,target,bend=1,upper=arm.upper,lower=arm.lower,previous=null) {
    const dx=target.x-shoulder.x, dy=target.y-shoulder.y;
    const raw=Math.hypot(dx,dy), sum=upper*upper+lower*lower, twice=2*upper*lower;
    const min=Math.sqrt(sum-twice*lowCos), max=Math.sqrt(sum-twice*highCos);
    const d=Math.max(min,Math.min(max,raw));
    const x=raw?dx/raw:0, y=raw?dy/raw:-1;
    // Unit normal of the shoulder-to-palm axis, on the side the pole prefers.
    let px,py;
    if (typeof bend==='number') { px=-y*bend; py=x*bend; }
    else {
      const dot=bend.x*x+bend.y*y;
      px=bend.x-dot*x; py=bend.y-dot*y;
      const n=Math.hypot(px,py);
      if (n<1e-6) { px=-y; py=x; } else { px/=n; py/=n; }
    }
    const along=(upper*upper-lower*lower+d*d)/(2*d), h=Math.sqrt(Math.max(0,upper*upper-along*along));
    let elbow={x:shoulder.x+x*along+px*h,y:shoulder.y+y*along+py*h,z:0};
    // A bent arm has two solutions. Keep the one nearer the previous elbow, so
    // the joint follows a continuous arc instead of popping to the other side;
    // a nearly straight arm has nothing to pop, so it follows the pole.
    if (previous && h>.4) {
      const mirror={x:shoulder.x+x*along-px*h,y:shoulder.y+y*along-py*h,z:0};
      if (Math.hypot(mirror.x-previous.x,mirror.y-previous.y)<Math.hypot(elbow.x-previous.x,elbow.y-previous.y)) elbow=mirror;
    }
    const hand={x:shoulder.x+x*d,y:shoulder.y+y*d,z:0};
    return {shoulder,elbow,hand,reachable:raw>=min&&raw<=max,upper,lower};
  }

  const rates={main:8.4,prediction:13.2,risk:6.4,advice:8,charts:9.4,mail:9.8};
  const mouseModes=new Set(['扫雷','绘图','打砖块','点亮目标']);
  function operation(actor,time,mode,reduced=false) {
    const seed=actor.seed||0, task=actor.state==='running';
    const clock=task ? time+seed*3.71 : (actor.idleClock||0)+seed*2.37;
    const cycle=clock%11, drawing=mouseModes.has(mode) || (task&&actor.id==='charts');
    const enter=drawing ? .8 : 5.2, exit=drawing ? 8.8 : 8.2;
    const intended=smooth((cycle-enter)/.85)*(1-smooth((cycle-exit)/.8));
    const mouse=reduced?0:unit(actor.deviceBlend??intended);
    const input=!reduced && actor.pose==='seated' && cycle<9.5 && !['off','result','sleep','disconnected'].includes(mode)
      && WhaleExpression.sleepWeight(actor,time,false)<.05;
    const tapEnvelope=input?smooth(cycle/.15)*smooth((9.5-cycle)/.15):0;
    const beat=Math.sin(clock*(rates[actor.id]||7.8))*.95*tapEnvelope;
    return {clock,mouse,input,leftLift:Math.max(0,beat),rightLift:Math.max(0,-beat)*(1-mouse),
      mouseX:Math.sin(clock*(drawing?1.7:.9))*1.4*mouse,
      mouseY:Math.cos(clock*(drawing?1.3:.7))*.7*mouse,
      click:input && mouse===1 && Math.sin(clock*4)>.9,
      label:!input?'观察屏幕':mouse===1?'操作鼠标':mouse>0?'移动手掌':'交替输入'};
  }

  function gestureGoal(gesture,side,body,sit) {
    const {name,age}=gesture, x=body.headX??0, y=body.headY??sit*7;
    if (name==='wave' && side<0) {
      // Finish both complete swings between the lift and return envelopes.
      // SD proportions: a 2.1-head chibi raises the palm only to shoulder /
      // cheek height beside the hair; the palm stays outside the face and the
      // elbow hangs under the shoulder instead of reaching above the crown.
      // Every goal here stays inside the drawn arm length, so the shoulder
      // never has to move to make a gesture.
      const swing=Math.sin(2*tau*unit((age-.31)/.79));
      return {x:-21+2.6*swing,y:-73.6+1.1*swing*swing,z:-5};
    }
    if (name==='stretch') {
      // Both palms rise into a soft V beside the head. The highest reach is
      // about half a head height from the shoulder, per Q-version anatomy.
      const rise=Math.sin(age*2.05+sit*.35), spread=Math.sin(age*1.5+.6);
      return {x:side*(19.6+sit*1+1*spread),y:-76-rise*1.4+sit,z:-6};
    }
    // Both palms smooth the apron front; shoulders stay over the apron edges
    // and the elbows hang beside the waist instead of flaring outward.
    if (name==='apron') return {x:side*(8.6+.8*sit+.9*Math.sin(age*3)),y:-40+sit*5+1.2*Math.cos(age*5),z:-15-2*sit};
    if (side<0) return null;
    // Face contacts turn with the skull, including the tilt around the chin.
    const s=Math.sin(body.headYaw||0);
    function onFace(u,v) {
      const angle=(body.tilt||0)*Math.PI/180, a=Math.cos(angle), b=Math.sin(angle);
      return {x:x+u*a-(v+61)*b,y:y-61+u*b+(v+61)*a,z:-22};
    }
    switch (name) {
      // A raised celebratory hand beside the cheek; the elbow stays folded.
      case 'confirm': return {x:18.5+.8*Math.sin(age*4.2),y:-82+.9*Math.cos(age*6),z:-5};
      case 'think': return onFace(5.5+9*s,-60);
      case 'rub': return onFace(10.8+5.5*s+Math.sin(age*13)*1.1,-70.7+Math.cos(age*13));
      case 'yawn': return onFace(22*s,-63);
      // A small hand-to-skirt greeting: the right palm settles at the skirt
      // edge while the head dips, instead of crossing the apron fold.
      case 'bow': return {x:22.4+.9*Math.sin(age*5),y:-40+sit*2+.7*Math.cos(age*4),z:-4-3*sit};
      // Tuck a lock beside the temple; the elbow stays near the cheek line.
      case 'hair': return {x:x+15.8+.9*Math.sin(age*3),y:y-73.5-1.1*Math.sin(age*2),z:-8};
      default: return null;
    }
  }

  function arms(actor,base,sit,time,mode,reduced=false,gesture=null,body={}) {
    const op=operation(actor,time,mode,reduced), action=actor.doorAction;
    const seat=smooth(sit), x=body.x||0, y=body.y||0, yaw=body.yaw??Math.atan2(actor.dx||0,actor.dy??1);
    const width=Math.abs(Math.cos(yaw)), walk=walkingWeight(actor,body,reduced);
    const swing=walk*Math.cos(actor.phase||0), dx=Math.sin(yaw), dy=Math.cos(yaw);
    const sleep=reduced?0:body.sleep??WhaleExpression.sleepWeight(actor,time,false);
    // Finish the return to the desk before handing control back to the mouse.
    const rest=unit((sleep-.01)/.99);
    const previous=body.releaseGesture;
    op.leftBusy=op.rightBusy=!!action||actor.pose!=='seated'||rest>0;
    const local=(p,ox=0,oy=0)=>({
      x:((actor.deskX??base.x)+p.x+ox-base.x)/scale,
      y:((actor.deskY??base.y-desk.seatY)+p.y+oy-base.y)/scale
    });
    function arm(side) {
      // Seated shoulders stay inside the torso silhouette; the puffed sleeve
      // then reads as a shoulder, not a wing joint beside the head. Sitting at
      // the desk lifts them toward the keys, because the desk surface sits
      // above shoulder height and the arm itself never gets longer.
      const shoulder={x:x+side*mix(3+7*width,13.6,seat),y:y-54+seat*.6+sleep*3-seat*3.4};
      let target={x:x+side*(5.2+14*width+dx*swing*10),
        y:y-34+side*dy*swing*4-swing*swing*2.5};
      // The elbow bends outward and slightly down, in the drawing plane.
      let pole={x:side*1,y:.35};
      // A pinned hand has to stay exactly on a contact (key, mouse, door
      // handle); every other hand is free and may simply stop short.
      let pinned=false;
      if (action) {
        const dir=action.side==='outside'?1:-1;
        const look=progress(action.look), contact=progress(action.contact);
        // The palm leaves the knob quickly as the body straightens, so the
        // bent elbow never stretches out while the lean is already fading.
        const reach=contact*contact;
        shoulder.x=mix(shoulder.x,x+dir*(side>0?11:-5),look);
        target.x=mix(target.x,x+dir*(side>0?14:-7),look);
        if (side>0) {
          const handle=PonyDoor.geometry(action.open).handle(action.side);
          target=lerp(target,{x:(handle.x-base.x)/scale,y:(handle.y-base.y)/scale},reach);
          target.x+=dir*Math.sin(reach*Math.PI)*3;
          target.y-=Math.sin(reach*Math.PI)*3;
          pole=lerp(pole,{x:-dir*.3,y:1},reach);
          pinned=true;
        }
      } else {
        // Resolve the hand's owner before constructing the device target.
        // An occupied palm cannot also depress a key or click the mouse.
        const from=!reduced && previous && gestureGoal(previous,side,body,sit);
        const to=!reduced && gesture && gestureGoal(gesture,side,body,sit);
        pinned=seat>0&&!from&&!to;
        if (side<0) {
          if (from||to) op.leftBusy=true;
          if (op.leftBusy) op.leftLift=0;
        } else {
          if (from||to) op.rightBusy=true;
          if (op.rightBusy) {op.rightLift=0;op.click=false;}
        }
        if (seat>0) {
          let device=side<0 ? local(desk.keyboard.left,0,-op.leftLift) : local(desk.keyboard.right,0,-op.rightLift);
          if (side>0) {
            device=lerp(device,local(desk.mouse,op.mouseX,op.mouseY+(op.click ? .35 : 0)),op.mouse);
            device.y-=Math.sin(Math.PI*op.mouse)*1.5;
          }
          // Rest just in front of the keys, on the desk surface. The hands
          // remain separate from the mouse and cannot press it in this pose.
          if (rest>0) device=lerp(device,local({x:side*11.5,y:1.7}),rest);
          target=lerp(target,device,seat);
          // Hands sweep around the hips while sitting down or standing up;
          // a straight blend to the near keys would pass through the shoulder.
          target.x+=side*Math.sin(seat*Math.PI)*11.5;
          // A key stroke lifts the shoulder and gently folds the elbow.
          // The palm stays within the actual key, even in a small viewport.
          const lift=side<0 ? op.leftLift : op.rightLift;
          shoulder.y-=lift*1.26*seat;
          // Reaching the mouse carries the right shoulder out over the desk.
          if (side>0) shoulder.x+=op.mouse*4*seat;
          // Elbows drop beside the waist while the forearms reach the keys.
          pole=lerp(pole,{x:side*.6,y:.8},seat);
        }
        function poseHand(cue,goal,t=cue.weight) {
          target=lerp(target,goal,t);
          // Swing the palm out along an arc. A straight blend from a face or
          // apron contact passes right beside the shoulder, where the folded
          // elbow would flip through its tightest angle within a few frames.
          const arc=Math.sin(Math.PI*t), raised=['wave','stretch','confirm'].includes(cue.name);
          target.x+=side*arc*(cue.name==='wave'?3.2:2.6);
          // Raised-hand gestures lift the shoulder a little and keep the
          // elbow folded beside the upper arm. Apron, hair and skirt-side
          // touches tuck the elbow down along the waist; face contacts keep
          // the elbow resting down beside the body. All pole shapes scale with
          // the side so the upper arm never flares past the chibi shoulder.
          const elbows={wave:{x:.9,y:.5},stretch:{x:.85,y:.55},confirm:{x:.9,y:.5},
            apron:{x:.3,y:1},hair:{x:.6,y:.8},bow:{x:.5,y:.8}};
          const shape=elbows[cue.name];
          pole=lerp(pole,shape?{x:side*shape.x,y:shape.y}:{x:side*.9,y:.6},t);
          if(raised && (cue.name==='stretch'||(cue.name==='wave'?side<0:side>0)))shoulder.y-=2.5*t;
          if(cue.name==='confirm'&&side>0)shoulder.y-=3.8*t;
        }
        if (from && to && previous.name==='wave' && gesture.name==='wave' && previous.trigger!==gesture.trigger) {
          // A greeting can interrupt a spontaneous wave. Blend the two arcs
          // at their combined height so the already raised arm stays up.
          const total=previous.weight+gesture.weight;
          poseHand(gesture,lerp(from,to,gesture.weight/(total||1)),unit(total));
        } else {
          if (from && previous.name!==gesture?.name) poseHand(previous,from);
          if (to) poseHand(gesture,to);
        }
      }
      // The arm never stretches. A free hand (standing, walking, a gesture)
      // simply stops at the drawn reach; a pinned contact (keyboard, mouse,
      // door handle) keeps its exact target and the shoulder moves toward it
      // instead, which reads as the body leaning in. `reachable` reports
      // whether the pose was authored inside the reach, `shift` how far the
      // body had to lean.
      const authored=Math.hypot(target.x-shoulder.x,target.y-shoulder.y);
      const wanted=Math.max(reach.min,Math.min(reach.max,authored));
      if (authored>1e-9 && wanted!==authored) {
        const k=(authored-wanted)/authored;
        if (pinned) { shoulder.x+=(target.x-shoulder.x)*k; shoulder.y+=(target.y-shoulder.y)*k; }
        else { target={x:shoulder.x+(target.x-shoulder.x)*(wanted/authored),
          y:shoulder.y+(target.y-shoulder.y)*(wanted/authored)}; }
      }
      const joint=solve(shoulder,target,pole,arm.upper,arm.lower,body.elbows?.[side>0?'right':'left']||null);
      joint.reachable=authored>=reach.min-1e-9&&authored<=reach.max+1e-9;
      joint.shift=pinned?Math.abs(authored-wanted):0;
      joint.clamped=pinned?0:Math.abs(authored-wanted);
      joint.authored=authored;
      return joint;
    }
    const left=arm(-1), right=arm(1);
    if (op.leftBusy && op.rightBusy) {
      op.input=op.click=false;
      op.leftLift=op.rightLift=0;
      op.label='观察屏幕';
    } else if (op.input && (op.rightBusy||op.leftBusy&&op.mouse===0)) op.label='键盘输入';
    return {left,right,operation:op};
  }

  // Offsets along the actual polyline keep a planted shoe on its old segment
  // when the center of the character has already turned the corner.
  function routeOffset(actor,d,dx,dy) {
    let x=dx*d,y=dy*d;
    const bends=d<0?actor.trace?.past:actor.trace?.ahead;
    if (bends) for (const bend of bends) {
      const remaining=Math.abs(d)-bend.at/scale;
      if (remaining<=0) break;
      const span=d<0?-remaining:remaining;
      x+=(bend.dx-dx)*span; y+=(bend.dy-dy)*span;
      dx=bend.dx; dy=bend.dy;
    }
    return {x,y};
  }
  function legs(actor,sit,reduced=false,body={}) {
    const yaw=body.yaw??Math.atan2(actor.dx||0,actor.dy??1), facing=Math.sin(yaw);
    const dx=actor.dx??facing, dy=actor.dy??Math.cos(yaw);
    const walk=walkingWeight(actor,body,reduced);
    const width=Math.abs(Math.cos(yaw)), turning=actor.trace?.past.length||actor.trace?.ahead.length;
    const lean=actor.doorAction?(actor.doorAction.side==='outside'?1:-1)*actor.doorAction.lean/scale:0;
    function leg(side) {
      // During support the foot cancels root translation exactly. During swing
      // the same foot advances a whole stride with zero world speed at each end.
      const at=walk?(actor.phase||0)/tau+(side>0?.5:0):0, phase=at-Math.floor(at);
      const transfer=Math.max(0,phase*2-1);
      const travel=stride*(.25-phase+smooth(transfer))*walk;
      const lift=6.4*Math.sin(transfer*Math.PI)**2*walk;
      const roll=phase<.5 ? -10*(1-smooth(phase/.1))+14*smooth((phase-.38)/.12)
        : 14-24*smooth(transfer)+4*Math.sin(tau*transfer);
      const angle=facing*roll*walk, radians=angle*Math.PI/180;
      const hip={x:(body.x||0)+side*(1.6+5.4*width),y:(body.y||0)-32+7*sit};
      // During takeoff the feet turn with the torso. At speed use the accepted
      // direction so a shoulder still turning after a corner cannot drag a shoe.
      const lock=smooth(2*walk-1);
      let fx=mix(facing,dx,lock)*travel,fy=mix(Math.cos(yaw),dy,lock)*travel;
      let breadth=mix(width,Math.abs(dy),lock);
      if (walk>0 && turning) {
        // Average points around the contact, so the airborne foot rounds
        // the corner while the support foot's world-space target stays fixed.
        const h=stride*.2, at=routeOffset(actor,travel,dx,dy);
        const before=routeOffset(actor,travel-h,dx,dy), after=routeOffset(actor,travel+h,dx,dy);
        fx=(before.x+2*at.x+after.x)/4;
        fy=(before.y+2*at.y+after.y)/4;
        breadth=Math.abs(after.y-before.y)/(2*h);
      }
      const foot={x:side*(1.8+6.8*mix(width,breadth,walk))+fx-lean,
        y:fy-lift-4.9*Math.abs(Math.sin(radians))-sit*8};
      const ankle={x:foot.x+4.5*Math.sin(radians),y:foot.y-4.5*Math.cos(radians)};
      // Equal links have their joint in the perpendicular bisector plane.
      // Bring the knee forward on the passing pose and fold it toward the desk.
      const vx=ankle.x-hip.x, vy=ankle.y-hip.y, length=Math.hypot(vx,vy)||1;
      const nx=vy/length, ny=-vx/length, radius=Math.sqrt(Math.max(0,25*25-length*length/4));
      const bend=nx*(side*(.4+sit*1.8)+facing*walk*(1.8+lift*.84))-ny*5*sit;
      const offset=Math.max(-radius,Math.min(radius,bend));
      const knee={x:(hip.x+ankle.x)/2+nx*offset,y:(hip.y+ankle.y)/2+ny*offset,z:Math.sqrt(Math.max(0,radius*radius-offset*offset))};
      return {hip,knee,ankle,foot,angle,support:phase<.5||walk===0};
    }
    return {left:leg(-1),right:leg(1)};
  }
  return {scale,desk,arm,reach,elbow,handReach,smooth,solve,origin,operation,arms,legs};
})();
