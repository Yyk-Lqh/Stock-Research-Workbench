/* Timed expressions and voluntary gestures. The floor and task adapter own all business state. */
globalThis.WhaleExpression = (() => {
  const ease = t => t <= 0 ? 0 : t >= 1 ? 1 : t*t*(3-2*t);
  const envelope = (age, length, rise, fall) => ease(age/rise) * ease((length-age)/fall);
  const wave = (t, period) => Math.sin(t*2*Math.PI/period);
  const idle = {
    main: ['look','nod','think','bow','look','stretch'],
    prediction: ['stretch','look','look','nod','stretch','bow'],
    risk: ['think','look','think','bow','nod','stretch'],
    advice: ['nod','think','bow','look','stretch','nod'],
    charts: ['look','bow','nod','stretch','think','look'],
    mail: ['rub','bow','yawn','stretch','look','rub'],
    assistant: ['wave','look','apron','hair','bow','look']
  };
  // Phase of the original 47 s mail monitor cycle is independent of idleClock,
  // which stops while she is asleep. A task interrupts the cycle immediately.
  function sleepCycle(actor,time) {
    return (time+(actor.seed||0)*9.13)%47;
  }
  function sleepWeight(actor,time,reduced) {
    if (reduced || actor.pose!=='seated' || actor.id!=='mail' || actor.state!=='idle') return 0;
    const at = sleepCycle(actor,time);
    return ease((at-24)/2)*ease((30-at)/2);
  }
  function idleGesture(actor,time,reduced=false) {
    if (reduced || actor.doorAction || actor.state!=='idle' || !['idle','seated'].includes(actor.pose)) return null;
    const seed = actor.seed||0;
    let available=1;
    if (actor.id==='mail' && actor.pose==='seated') {
      const cycle = sleepCycle(actor,time);
      if (cycle>20 && cycle<31) {
        if (cycle>=24) return null;
        const age = (cycle-20)%2;
        return {name:cycle<22?'yawn':'rub',age,weight:envelope(age,2,.5,.52)};
      }
      available=cycle<=20 ? ease((20-cycle)/.62) : ease((cycle-31)/.62);
    }
    const choices = actor.pose==='idle' && actor.id!=='assistant' ? ['look','wave','bow','look','apron','hair'] : idle[actor.id];
    if (!choices) return null;
    const period = 10.5+seed*.54;
    const clock = time + seed*4.287;
    const index = Math.floor(clock/period);
    // A seeded, uneven rest between gestures also makes replay independent of FPS.
    const age = clock%period - 1 - (index*17+seed*13)%7*.44;
    const name = choices[(index+seed)%choices.length];
    const length = name==='wave'?1.45:name==='look'?3.7:2.7;
    if (age<=0 || age>=length) return null;
    return {name,age,weight:available*envelope(age,length,length*.22,length*.24)};
  }
  function completionGesture(actor,time,reduced=false) {
    const age = time-actor.completionAt;
    if (reduced || actor.id!=='main' || actor.doorAction || actor.state!=='completed' ||
        actor.pose!=='seated' || !(age>0 && age<1.7)) return null;
    return {name:'confirm',age,weight:envelope(age,1.7,.4,.38)};
  }
  function greetingGesture(actor,age,reduced=false) {
    if (reduced || actor.id!=='assistant' || !actor.present || actor.doorAction || actor.state!=='idle' ||
        actor.pose!=='idle' || !(age>=0 && age<1.45)) return null;
    return {name:'wave',trigger:'greeting',age,weight:envelope(age,1.45,.27,.32)};
  }

  // Lid opening, lash arc, brow slant, smile, mouth height, blush, head roll,
  // head drop and pupil scale. Positive lash arcs close into a laughing crescent.
  const expressions = {
    neutral:   [1,    0,   0,  .03, 0,    .53, 0,   0,    1],
    smile:     [.95,  .15, 0,  .86, .06,  .6,  1,   0,    1],
    laugh:     [0,    1,  -.3, 1,   .78,  .96,-4,  -1.2,  1],
    surprised: [1.15, 0,  -.6, 0,   .64,  .42, 1,  -1.1,  .8],
    puzzled:   [.94,  0,  -.9,-.4,  .2,   .48, 7,   .3,   .98],
    focus:     [.87,  0,   .5,-.06, 0,    .33, 0,   .55,  .94],
    thinking:  [.81,  0,   .2,-.25, .06,  .38,-5,   .85,  1],
    frown:     [.7,   0,   1, -.76, 0,    .45, 1.8, 1,    .95],
    sleepy:    [.46, -.45,-.3,-.45, .1,   .47, 3,   1.8,  1],
    asleep:    [0,   -1,  -.4, .1,  .08,  .49, 7,   5.5,  1],
    yawn:      [.12, -.55,-.8, .16, 1,    .72,-4,  -1.4,  1],
    shy:       [.78,  .1, -.6, .57, .11,  1,  -5,   2,    1],
    relaxed:   [.71,  .3, -.4, .66, .06,  .62, 2,   .45,  1],
    welcome:   [1.04, .2, -.4, 1,   .73,  .88,-4,  -.65,  1.06],
    success:   [.76,  .7, -.6, 1,   .54,  .91, 3,  -1.4,  1.05]
  };
  function face(name,other=name,t=0) {
    const a=expressions[name], b=expressions[other];
    const [blink,arc,brow,smile,open,blush,tilt,nod,pupil] = a.map((v,i)=>v+(b[i]-v)*t);
    return {name:t>.5?other:name,blink,arc,brow,smile,open,blush,tilt,nod,pupil,
      look:0,lookY:0,breath:0,sleep:0};
  }
  function expression(actor,time,mode,reduced=false,gesture=null) {
    const {id,pose,state}=actor, seed=actor.seed||0;
    const working=state==='running' && pose==='seated', resting=state==='idle' && pose==='seated';
    const mail=id==='mail' && resting, cycle=sleepCycle(actor,time);
    const sleep=sleepWeight(actor,time,reduced);
    let base = state==='failed' || mode==='disconnected' ? 'frown' :
      working || actor.doorAction ? 'focus' :
      id==='assistant'||id==='advice' ? 'smile' : id==='risk' ? 'thinking' : 'neutral';
    let aim=base, weight=0;
    const motion=gesture?.name;
    if (sleep>0) {
      base='sleepy'; aim='asleep'; weight=sleep;
    } else if (mail && !reduced && cycle>=22 && cycle<31) {
      // Keep the lids heavy as the hand leaves the eye. The rub envelope
      // controls only the hand, not a second wake-up just before sleep.
      aim='sleepy';weight=ease((cycle-22)/.5)*ease(31-cycle);
    } else if (motion) {
      aim=({confirm:'success',wave:'welcome',stretch:'relaxed',yawn:'yawn',rub:'sleepy',apron:'shy',
        bow:'shy',think:'thinking',look:'puzzled',hair:'relaxed',nod:'smile'})[motion] || base;
      weight=gesture.weight;
    } else if (working && !reduced) {
      const scan=(time+seed*1.7)%9;
      aim = id==='prediction' ? 'surprised' : id==='risk' ? 'frown' : 'thinking';
      weight = envelope(scan-6.9,1.8,.5,.45);
    }
    const f=face(base,aim,weight);
    if(id==='assistant')f.pupil*=1.05;
    if(id==='risk')f.blink*=.94;
    if(id==='mail')f.blink*=.96;
    f.sleep=sleep;
    if (reduced) { f.nod=f.tilt=0; return f; }
    const clock=time+seed*2.21;
    const interval=3.48+(seed*7%5)*.36;
    const at=clock%interval-.86-.65*wave(Math.floor(clock/interval)+seed,5.6);
    const closing=envelope(at,mail?.22:.182,.077,mail?.143:.105);
    f.blink*=1-closing;
    f.breath=wave(clock,3.25+seed*.22)*(sleep>.5?.56:1);
    const glance=((clock*1.18)%7);
    f.look=(working ? wave(clock,id==='charts'?2.05:id==='prediction'?1.3:4.8) :
      .86*envelope(glance-.45,1.67,.16,.26)-.76*envelope(glance-3.9,1.94,.22,.2))*(1-sleep);
    f.lookY=working?-.45:actor.doorAction?.look || .12*wave(clock,2.4);
    if (motion==='wave' || motion==='confirm') {
      const joy=envelope(gesture.age-.39,.72,.14,.23);
      f.look*=1-weight; f.blink*=1-joy; f.arc+=(1-f.arc)*joy;
      if(joy>.65 && motion==='wave') f.name='laugh';
      if(motion==='confirm') f.nod+=weight*3*envelope(gesture.age-.42,.62,.26,.31);
    }
    if (motion==='look') f.look=weight*wave(gesture.age,3.1);
    if (motion==='nod') f.nod+=weight*2.1*(.5-.5*wave(gesture.age,.95));
    if (motion==='bow'||motion==='apron') f.lookY=weight;
    return f;
  }
  return {expressions,face,expression,idleGesture,completionGesture,greetingGesture,sleepWeight};
})();
