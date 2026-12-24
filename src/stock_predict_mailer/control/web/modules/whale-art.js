/* Joint textures from the supplied sheets, with SVG geometry between them. Local coordinates have the soles at (0,0).
 * Each instance owns its gradients and clips. Build once, pose with WhaleRig.
 */
globalThis.WhaleArt = (() => {
  // Hair at the crown, mid-length and tips, iris, fluke breadth and tail rhythm.
  const profiles = {
    main:       {name:'澜汐',style:'waves',  root:'#414b86', mid:'#6179b9', tip:'#9cd6fa', iris:'#4782e0', fluke:1, beat:.91},
    prediction: {name:'青漪',style:'high',   root:'#385a99', mid:'#5184cf', tip:'#a4e2ff', iris:'#278cce', fluke:.96,beat:1.26},
    risk:       {name:'暮汐',style:'braid',  root:'#353969', mid:'#555596', tip:'#9ba5ee', iris:'#6355ba', fluke:.86,beat:.62},
    advice:     {name:'星沫',style:'bun',    root:'#556eb2', mid:'#819de1', tip:'#c0ebff', iris:'#4495e5', fluke:1.07,beat:.83},
    charts:     {name:'澄波',style:'twins',  root:'#314677', mid:'#407cb7', tip:'#72e9ec', iris:'#229ab7', fluke:.9,beat:1.14},
    mail:       {name:'眠蓝',style:'ribbon', root:'#415896', mid:'#6a88c3', tip:'#afe1ff', iris:'#6386c0', fluke:.99,beat:.73},
    assistant:  {name:'泡芙',style:'curl',   root:'#393f80', mid:'#5976bd', tip:'#90d3ff', iris:'#2978d6', fluke:1.04,beat:1.31}
  };
  for(const [id,p] of Object.entries(profiles)){
    p.id=id;
    p.front=id==='mail'?'main':id;
    p.rear=id==='mail'||id==='assistant'?'main':id;
  }
  let serial=0;
  const ink='#22294a', line='#253264';
  const fill = color => color.startsWith('@') ? `url(#${color})` : color;
  const g = (name,content,attrs='') => `<g class="whale-${name}" data-part="${name}" ${attrs}>${content}</g>`;
  const path = (d,color='none',stroke='none',width=.48,extra='') =>
    `<path d="${d}" fill="${fill(color)}" stroke="${stroke}" stroke-width="${width}" ${extra}/>`;
  const pearl = (x,y,r,color,h=r) => `<ellipse cx="${x}" cy="${y}" rx="${r}" ry="${h}" fill="${fill(color)}"/>`;
  const pair = fn => [-1,1].map(sign=>`<g transform="scale(${sign} 1)">${fn(sign===1?'right':'left')}</g>`).join('');
  const place = (x,y,scale,content,angle=0) => `<g transform="translate(${x} ${y}) rotate(${angle}) scale(${scale})">${content}</g>`;
  const highlight = (d,opacity=.45) => path(d,'#daeeff','none',0,`opacity="${opacity}"`);
  const shade = (d,opacity=.28) => path(d,'#192454','none',0,`opacity="${opacity}"`);

  function defs(p) {
    const stops = values => values.map((v,i)=>{
      const [shade,opacity=1,at=i/(values.length-1)] = Array.isArray(v)?v:[v];
      return `<stop offset="${at}" stop-color="${shade}" stop-opacity="${opacity}"/>`;
    }).join('');
    const linear=(id,values,attrs='x2="0" y2="1"')=>`<linearGradient id="@${id}" ${attrs}>${stops(values)}</linearGradient>`;
    const radial=(id,values,attrs='')=>`<radialGradient id="@${id}" ${attrs}>${stops(values)}</radialGradient>`;
    return `<defs>
      ${radial('shade',[['#253557',.27],['#374d78',.13],['#61789c',0]])}
      ${linear('hair',[p.root,p.mid,p.tip])}
      ${radial('crown',[p.mid,p.mid,p.root],'cx=".48" cy=".28" r=".79"')}
      ${linear('skin',['#e9b5b7','#fff1e7','#fff8f2','#fff0e9'])}
      ${radial('blush',[['#ff8396',.89],['#ff99a0',.51],['#ffaaaa',0]])}
      ${linear('sea',['#232650','#39447d','#495894'])}
      ${inked('shoe','','id="@front-foot"')}
      ${inked('shoeBack','','id="@rear-foot"')}
      ${inked('shoeSide','','id="@side-foot"')}
      ${linear('lace',['#ffffff','#edf1ff','#c5cce2','#fff9f3'])}
      ${radial('porcelain',['#ffffff','#fffefb','#dde4f6'],'cx=".5" cy=".43" r=".6"')}
      ${linear('cloth',['#24284b','#343d72','#444f83'])}
      ${linear('sleeve',['#49568a','#313963','#222747'],'x2=".94" y2=".34"')}
      ${linear('tongue',['#a34462','#fa858d','#ffc0ac'])}
      <clipPath id="@eye-left"><path data-part="lid-left"/></clipPath>
      <clipPath id="@eye-right"><path data-part="lid-right"/></clipPath>
    </defs>`;
  }

  function bow(color, long=false, edge=ink) {
    return pair(()=> (long ?
      path('M.4 .5C2.9 1.4 5.3 5.3 8.9 9.9L6 9 4.6 11C3 8.5 1.3 4.1 .4 .5Z',color,edge,.52)+
      shade('M.8 1.1Q3 1.6 6 6L3.7 4.6 5.1 9.4Z') : '') +
      path('M.6-.4Q4-4.2 7.2-3.8C8.9-3.8 8.1-.8 7.8.5Q8.3 3.2 6.8 3.8 4.1 3.7 .5 .9Z',color,edge,.49)+
      highlight('M1.8-.6C3-1.8 6.7-4.1 7.4-3 6.2-2.8 3.1-1.1 1.8-.6Z',.58)+
      shade('M1.4-.2Q6.4-2.1 5.9-.4 5.3.4 1.4.5ZM2 1.2Q6.8 3.6 7.7 1.4 7.6 5.5 2 1.2Z',.24)
    ) + path('M-1.4-1.2Q-.5-2 1.3-1.4L1.6 1.2Q.3 1.8-1.3 1.2Z',color,edge,.52) +
      pearl(0,-.74,.85,'#ffffff9e',.34);
  }
  function inked(name,tf='',attrs=''){
    const [x,y,w,h,bytes]=WhaleTextures[name];
    return `<image data-ink="${name}" x="${x}" y="${y}" width="${w}" height="${h}" preserveAspectRatio="none" href="data:image/webp;base64,${bytes}" ${tf?`transform="${tf}"`:''} ${attrs}/>`;
  }
  function pivot(name){return WhaleTextures[name].slice(5);}
  function eye(p,side){
    return g('eye-'+side,
      `<defs><clipPath id="@pupil-${side}"><path d="M-3.8-1Q0-5 3.8-1V4Q0 6-3.8 4Z"/></clipPath></defs>`+
      `<g clip-path="url(#@eye-${side})">`+
        g('open-'+side,inked(p.front+'/'+side+'Eye','',`id="@ink-${side}"`)+
          `<g clip-path="url(#@pupil-${side})">`+g('iris-'+side,`<use href="#@ink-${side}"/>`+pearl(.85,-1.58,.77,'#fff'))+'</g>')+
        g('profile-eye-'+side,inked('profile/leftEye'))+
      '</g>'+
      `<path data-part="lash-${side}" fill="#321b32"/>`+
      `<path data-part="brow-${side}" d="M-4 .1 Q0-1.6 3.8 .1" fill="none" stroke="#7b474c" stroke-width=".53"/>`);
  }
  function face(p){
    return g('face',
      g('portrait',
        g('skin',path('M-21-81Q0-93 21-81L19-69Q11-60 0-60Q-18-61-21-71Z','@skin')+
          inked(p.front+'/face'))+
        g('bonnet',inked(p.front+'/crown')))+
      g('profile',path('M-15-81H-2L-4-65H-15Z','@skin')+inked('profile/face')+inked('profile/crown'))+
      g('cheeks',pair(()=>pearl(11,-66,8,'@blush',3.9)))+
      g('eyes',eye(p,'left')+eye(p,'right'))+
      g('mouth',g('rest-lips',inked(p.front+'/mouth'))+g('side-lips',inked('profile/mouth'))+
        '<path data-part="lips" stroke="#b86461" stroke-width=".4" fill="url(#@tongue)"/>'+
        '<path data-part="lip-light" fill="#ffb8ad"/>'));
  }
  const clasp=color=>path('M-1.4 0A1.4 1.4 0 1 0 1.4 0A1.4 1.4 0 1 0-1.4 0Z',color,'#372744',.24,'class="whale-accent"')+
    pearl(-.42,-.42,.18,'white');
  function fin(p,side,color){
    const tied=['waves','curl','ribbon'].includes(p.style);
    return g('fin-'+side,g('front-fin-'+side,inked(tied?'hairFin':'plainFin'))+
      g('near-fin-'+side,inked('sideFin'))+g('clasp-'+side,clasp(color)),
      p.style==='high' && side==='left'?'id="@near-clip"':'');
  }
  function head(p,color) {
    const pin=p.id==='main'?'':inked(p.id==='mail'?'mail/envelope':p.id+'/pin');
    return g('head',
      g('sprout',inked('sprout'))+
      g('cap',path('M-26-82C-26-102-17-112 0-112Q26-112 26-82Q26-67 11-65L-9-65Q-26-65-26-82Z','@crown'))+
      g('back',(p.id==='prediction'?inked('main/back'):'')+inked(p.rear+'/back'))+
      face(p)+fin(p,'left',color)+fin(p,'right',color)+
      g('pin',pin+(p.id==='main'?'':g('pin-stud',clasp(color))))+
      (p.id==='mail'?g('pillow',inked('mail/back')):''));
  }
  function locks(p){
    const id=p.id,back=p.rear;
    const part=name=>WhaleTextures[name]?inked(name):'';
    const long=['waves','high','bun','ribbon'].includes(p.style);
    const base=long?path('M-24-87Q-29-75-23-57L-20-40L-13-43H14L21-39Q27-42 23-57L24-85Z','@hair'):
      id==='assistant'?path('M-28-71Q-29-65-28-58C-27-55-27-49-29-46Q-24-46-21-53C-15-62-7-55-4-62L-6-72Z','@hair',line,.43):'';
    return g('hair',
      g('front-length',base+g('length-left',inked(p.front+'/left'))+g('length-right',inked(p.front+'/right')))+
      g('side-length',inked(id==='mail'?'mail/locks':'profile/locks'))+
      g('back-length',inked(back+'/flow')+g('stream-left',part(back+'/flowLeft'))+
        g('stream-right',part(back+'/flowRight')))+
      (id==='mail'?g('nap-length',inked('mail/flow')):''))+
      g('style',g('tied-front',part(id+'/extra'))+g('tied-back',part(id+'/queue'))+
        (id==='mail'?g('blue-bow',inked('mail/bow')):''));
  }
  function costume(p) {
    const personal=p.id==='assistant'||p.id==='main';
    const skirt=personal?p.id+'/skirt':'skirt',apron=personal?p.id+'/apron':'apron';
    return g('body',
      path('M-8-79H8L7-55Q0-51-7-55Z','@cloth',ink)+
      g('neck',path('M-4-65H4L4-55Q0-51-4-55Z','@skin',ink))+
      path('M-6-59Q-15-57-13-50L-10-40H10L13-50Q15-57 6-59Z','@cloth',ink,.54)+
      g('blouse',inked('blouseBack'))+
      g('skirt',path('M-9.7-44Q-12-35-25-23Q0-9 25-23Q12-35 9.7-44Z','@cloth')+
        g('hem-back',inked('skirtBack','scale(-1 1)')+inked('skirtBack'))+
        g('hem-front',inked(skirt)+g('apron',inked(apron)))+
        g('hem-side',inked('skirtSide')+inked('apronSide'))))+
      g('bib',inked(p.id==='mail'?'charts/bib':p.id+'/bib'))+
      g('sash',p.id==='main'?place(0,0,1.87,bow('#ce3957',true))+inked('main/sash'):
        p.id==='assistant'||p.id==='mail'?place(0,0,1.74,bow('@lace',true)):inked(p.id+'/sash'))+
      g('wings',p.id==='main'?inked('main/red'):'');
  }
  function leg(side) {
    const reflect=side==='left'?'scale(-1 1)':'';
    return g('leg-'+side,
      `<path data-part="calf-${side}" fill="none" stroke="${ink}" stroke-width="9.9"/>
       <path data-part="stocking-${side}" fill="none" stroke="url(#@skin)" stroke-width="8.9"/>`+
      g('shoe-'+side,
        path('M-4.8-9Q0-7.8 4.8-9L4.5-3H-4.5Z','@porcelain',ink,.48)+
        g('front-shoe-'+side,`<use href="#@front-foot" transform="${reflect}"/>`)+
        g('rear-shoe-'+side,`<use href="#@rear-foot" transform="${reflect}"/>`)+
        g('side-shoe-'+side,'<use href="#@side-foot" transform="scale(.81 1) rotate(-31)"/>')));
  }
  function arm(side) {
    const align=side==='left'?'scale(-1 1) rotate(25)':'rotate(25)';
    return g('arm-'+side,
      `<path data-part="sleeve-${side}" fill="url(#@sleeve)" stroke="${ink}" stroke-width=".72"/>
       <path data-part="forearm-${side}" fill="url(#@sleeve)" stroke="${ink}" stroke-width=".52"/>
       <path data-part="fold-${side}" stroke="#6874a6" stroke-width=".46" fill="none"/>`+
      g('cloth-'+side,inked('sleeve',align))+
      g('hand',g('fist-'+side,inked('fist',align))+g('palm-'+side,inked('palm')),`data-side="${side}"`)+
      g('cuff-'+side,inked('cuff',align)));
  }
  function tail() {
    return g('tail',
      `<path data-part="stem" fill="url(#@sea)" stroke="${ink}" stroke-width=".68"/>
       <path data-part="tail-gloss" fill="none" stroke="#9bcdff" stroke-opacity=".55" stroke-width=".48"/>`)+
      g('fluke',inked('fluke'));
  }
  function markup(role,index=0) {
    const p=profiles[role.id];
    const key=`whale-${role.id}-${index}-${serial++}`.replace(/[^\w-]/g,'');
    const pieces=tail()+locks(p)+leg('left')+leg('right')+
      arm('left')+arm('right')+costume(p)+head(p,role.color)+
      (p.style==='high'?g('near-clip','<use href="#@near-clip"/>'):'')+
      g('sleep','<text font-family="sans-serif" font-weight="bold" fill="#403657" font-size="7">z<tspan dy="-4" font-size="8">Z</tspan><tspan dy="-6" font-size="9">Z</tspan></text>');
    return (`<title>${p.name} · ${role.name}</title>`+defs(p)+
      `<ellipse class="whale-ground" data-part="ground" rx="30" ry="6" cy="0" fill="url(#@shade)"/>`+
      g('rig',pieces,'stroke-linejoin="round" stroke-linecap="round"')).replace(/@([\w-]+)/g,key+'-$1');
  }
  return {profiles,markup,pivot};
})();
