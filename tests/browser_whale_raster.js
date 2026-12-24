/* gstack browse eval tests/browser_whale_raster.js on the disposable console,
 * then eval any of browser_pony_{reference,seated,scarf_colors,scarf_seams}.js.
 * Only detached SVGs are painted. Keep the real office and its task state intact. */
(() => {
  const assert = (ok, message) => { if (!ok) throw new Error(message); };
  assert(['localhost','127.0.0.1','[::1]'].includes(location.hostname) &&
    ['8768','18948'].includes(location.port), 'Use the local disposable console');
  assert(window.WhaleRig && window.WhaleMotion && window.PonyFloor && window.PonyDoor, 'Load the rebuilt console first');
  const colors = {
    main:'#dc092a', prediction:'#74bc6d', risk:'#6900f1', advice:'#f0d415',
    charts:'#19d8c4', mail:'#1698eb', assistant:'#e58b36'
  };
  const roles = new PonyFloor.Floor().actors;
  assert(roles.length === 7 && new Set(roles.map(r => r.id)).size === 7, 'Expected seven unique roles');
  for (const role of roles) assert(colors[role.id] === role.color, 'Role color changed for ' + role.id);

  const NS = 'http://www.w3.org/2000/svg';
  const bodyBox = [-72,-140,144,164], headBox = [-62,-142,124,132], speed=120;
  let sequence = 0;
  function create(role) {
    const svg = document.createElementNS(NS,'svg');
    const group = document.createElementNS(NS,'g');
    svg.append(group);
    group.innerHTML = WhaleRig.markup(role, 'pixel-' + (++sequence));
    const rig = WhaleRig.bind(group);
    group.querySelector('.whale-ground')?.setAttribute('display','none');
    const actor = {...role, x:0, y:0, deskX:0, deskY:-PonyFloor.furniture.seat,
      present:true, state:'idle', pose:'idle', phase:0, dx:0, dy:0, speed:0};
    return {svg, group, actor, rig};
  }

  function paint(probe, time, options={}) {
    const {group, rig, actor} = probe;
    const {pose='idle', sit=pose==='seated'?1:0, phase=0, dx=0, dy=1,
      reduced=false, state=pose==='idle'?'idle':'running', mode=state==='running'?'task':'idle'} = options;
    Object.assign(actor, {pose, state, phase, dx, dy, elapsed:time,
      speed:pose==='walking'?speed:0, heading:Math.sign(dx)||1, doorAction:null});
    if (pose==='door-handle' || pose==='door-close') {
      const closing=pose==='door-close', side=dx>0?'outside':'inside';
      actor.doorAction = {...PonyDoor.sample(time, closing), side, closing};
      actor.x = side==='outside'?PonyDoor.frame.x-30:PonyDoor.frame.insideX;
      actor.y = PonyFloor.gate.y;
    }
    const origin = WhaleMotion.origin(actor);
    const result = WhaleRig.render(rig, actor, time, sit, origin, mode, reduced);
    for (const node of group.querySelectorAll('[transform]')) {
      assert(!/NaN|Infinity|undefined/.test(node.getAttribute('transform')),
        actor.id+' '+pose+' invalid transform on '+node.getAttribute('class'));
    }
    return result;
  }

  function walk(probe, phase, dx, dy) {
    const distance=PonyFloor.stride*phase/(2*Math.PI);
    probe.actor.x=dx*distance;
    probe.actor.y=dy*distance;
    return paint(probe,distance/speed,{pose:'walking',phase,dx,dy});
  }

  // Keep every ancestor transform and all paint servers. Occluders are omitted
  // only for the isolated head comparison. All full-body checks include them.
  function isolate(svg, selector) {
    const copy = svg.cloneNode(true);
    let node = copy.querySelector(selector);
    assert(node, 'Missing layer '+selector);
    while (node!==copy) {
      const parent = node.parentNode;
      for (const sibling of [...parent.children]) {
        if (sibling!==node && !sibling.matches('defs,style')) sibling.remove();
      }
      node = parent;
    }
    return copy;
  }

  function hidden(group, selector) {
    const nodes = [...group.querySelectorAll(selector)];
    assert(nodes.length, 'Missing layer '+selector);
    return nodes.every(n => {
      for (let el=n; el; el=el.parentElement) {
        if (el.getAttribute('display')==='none' || el.style.display==='none' ||
            el.getAttribute('visibility')==='hidden' || el.getAttribute('opacity')==='0') return true;
      }
      return false;
    });
  }

  // Detached elements have no screen CTM. Read the actual SVG transform lists
  // without consolidate(), which could mutate subsequent animation frames.
  function point(group, selector, x=0, y=0) {
    let p = new DOMPoint(x,y), el = group.querySelector(selector);
    assert(el, 'Missing joint '+selector);
    while (el!==group) {
      const list = el.transform.baseVal;
      for(let i=list.numberOfItems-1; i>=0; i--) p = p.matrixTransform(list.getItem(i).matrix);
      el = el.parentElement;
    }
    return p;
  }

  const serializer = new XMLSerializer(), contexts = new Map();
  let draws=0;
  async function raster(svg, scale=2, box=bodyBox) {
    // A loop of SVG decodes can otherwise starve the browser's
    // event queue and time out the status check during long raster runs.
    if (++draws%16===0) await new Promise(resolve=>setTimeout(resolve,0));
    const [x,y,w,h] = box, width=w*scale, height=h*scale;
    svg.setAttribute('viewBox', box.join(' '));
    svg.setAttribute('width', width);
    svg.setAttribute('height', height);
    const key=width+'x'+height;
    if (!contexts.has(key)) {
      const canvas = document.createElement('canvas');
      canvas.width=width;
      canvas.height=height;
      contexts.set(key,canvas.getContext('2d',{willReadFrequently:true}));
    }
    const ctx = contexts.get(key);
    const image = new Image();
    // The console accepts data: images but deliberately disallows blob: URLs.
    try {
      // Skip decode work for invisible texture branches, exactly as the
      // live browser compositor does. Leave the tested rig untouched.
      const visible=svg.cloneNode(true);
      for(const node of visible.querySelectorAll('[display="none"]'))node.remove();
      image.src='data:image/svg+xml;charset=utf-8,'+encodeURIComponent(serializer.serializeToString(visible));
      await image.decode();
      ctx.clearRect(0,0,width,height);
      ctx.drawImage(image,0,0);
      const data = ctx.getImageData(0,0,width,height).data;
      return {data, width, height, x, y, scale};
    } finally {
      image.removeAttribute('src');
    }
  }

  function silhouette(image) {
    const {data,width,height,x,y,scale} = image;
    const mask = new Uint8Array(width*height);
    let left=width,right=-1,top=height,bottom=-1,area=0,sumX=0,sumY=0;
    for(let i=0; i<mask.length; i++) {
      if (data[i*4+3]<128) continue;
      const u=i%width, v=Math.floor(i/width);
      left=Math.min(left,u);
      right=Math.max(right,u);
      top=Math.min(top,v);
      bottom=Math.max(bottom,v);
      area++;
      sumX+=u;
      sumY+=v;
      mask[i]=1;
    }
    assert(area>0, 'Empty silhouette');
    assert(left>0 && right<width-1 && top>0 && bottom<height-1, 'Silhouette clipped by raster viewport');
    return {mask, area:area/(scale*scale), width:(right-left+1)/scale, height:(bottom-top+1)/scale,
      cx:x+(sumX/area+.5)/scale, cy:y+(sumY/area+.5)/scale, bottom:y+(bottom+1)/scale};
  }
  function iou(a,b) {
    assert(a.length===b.length, 'Different mask sizes');
    let intersection=0, union=0;
    for(let i=0; i<a.length; i++) {
      intersection+=a[i]&b[i];
      union+=a[i]|b[i];
    }
    return intersection/union;
  }

  function run(key, test) {
    assert(window[key]?.state!=='running','Already running '+key);
    const report = window[key] = {state:'running'};
    test(report).then(metrics => Object.assign(report,metrics,{state:'done'}))
      .catch(error => Object.assign(report,{state:'failed',error:error.message,stack:error.stack}));
  }
  globalThis.WhaleRaster = {assert, roles, colors, create, paint, walk, isolate, hidden, point, raster,
    silhouette, iou, run, bodyBox, headBox};
})();
