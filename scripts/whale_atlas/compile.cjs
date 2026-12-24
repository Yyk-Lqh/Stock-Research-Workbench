/* Authoring tool, not a build or runtime dependency. Inputs are the two
 * 1774x887 model sheets provided with the artwork. No source sheet is shipped.
 * node scripts/whale_atlas/compile.cjs poses.png turnarounds.png --out FILE
 * Debug a single pass with --only locks --inspect PATH (a local directory). */
const fs=require('node:fs');
const path=require('node:path');
const {parseArgs}=require('node:util');
const {createCanvas,loadImage,Path2D}=require('@napi-rs/canvas');
const {values,positionals}=parseArgs({allowPositionals:true,options:{
  out:{type:'string'},inspect:{type:'string'},only:{type:'string'},quality:{type:'string',default:'98'}
}});
const files=['portraits','backs','locks','costume'];
const sheetWidth=1774, sheetHeight=887;

// Flood only the neutral paper that reaches the canvas boundary. White lace,
// sclerae, glints and light streaks remain opaque inside the ink line.
function paperAtEdge({data,width,height}) {
  const out=new Uint8Array(width*height), queue=new Int32Array(out.length);
  let start=0, end=0;
  const visit=i=>{
    if(out[i])return;
    const k=i*4,r=data[k],g=data[k+1],b=data[k+2];
    if(r>218 && g>219 && b>220 && Math.max(r,g,b)-Math.min(r,g,b)<22) {
      out[i]=1;
      queue[end++]=i;
    }
  };
  for(let x=0;x<width;x++){visit(x);visit(width*(height-1)+x);}
  for(let y=0;y<height;y++){visit(width*y);visit(width*y+width-1);}
  while(start<end) {
    const i=queue[start++],x=i%width;
    if(x>0)visit(i-1);
    if(x<width-1)visit(i+1);
    if(i>=width)visit(i-width);
    if(i<out.length-width)visit(i+width);
  }
  return out;
}

async function read(name) {
  const image=await loadImage(name),{width,height}=image;
  if(width!==sheetWidth||height!==sheetHeight)throw Error('Expected a 1774x887 sheet');
  const ctx=createCanvas(width,height).getContext('2d');
  ctx.drawImage(image,0,0);
  const source=ctx.getImageData(0,0,width,height);
  const paper=paperAtEdge(source);
  const masked=ctx.getImageData(0,0,width,height), pixels=masked.data;
  for(let i=0;i<paper.length;i++) {
    const k=i*4;
    if(paper[i])pixels[k+3]=0;
    else if(paper[i-1]||paper[i+1]||paper[i-width]||paper[i+width]) {
      // Resolve sub-pixel coverage of navy contours at the outer edge.
      const alpha=Math.min(1,Math.max(.05,(251-Math.min(pixels[k],pixels[k+1],pixels[k+2]))/205));
      for(let c=0;c<3;c++)pixels[k+c]=Math.max(0,(pixels[k+c]-251*(1-alpha))/alpha);
      pixels[k+3]=alpha*255;
    }
  }
  const clean=createCanvas(width,height);
  clean.getContext('2d').putImageData(masked,0,0);
  return {image,clean};
}
const round=v=>Math.round(v*1e4)/1e4;

async function main() {
  if(positionals.length!==2)throw Error('Pass the poses and turnaround PNGs in that order');
  const sheets=await Promise.all(positionals.map(read));
  const assets=Object.create(null);
  let size=0;
  if(values.inspect)fs.mkdirSync(values.inspect,{recursive:true});
  function cut(name,sheet,[cx,cy,k],outline,options={}) {
    if(assets[name]||!/^[-a-z0-9/]+$/i.test(name)||![1,2].includes(sheet))throw Error('Invalid texture '+name);
    const region=new Path2D(outline);
    const [left,top,right,bottom]=region.computeTightBounds();
    const x=Math.max(0,Math.floor(left)-1), y=Math.max(0,Math.floor(top)-1);
    const w=Math.min(sheetWidth,Math.ceil(right)+1)-x,h=Math.min(sheetHeight,Math.ceil(bottom)+1)-y;
    if(!(w>0 && w<=450 && h>0 && h<=400 && k>0))throw Error(name+' invalid texture extent '+[w,h]);
    const source=sheets[sheet-1];
    const sprite=createCanvas(w,h),ctx=sprite.getContext('2d');
    ctx.translate(-x,-y);
    ctx.save();
    ctx.clip(region);
    ctx.drawImage(options.opaque?source.image:source.clean,0,0);
    ctx.restore();
    ctx.globalCompositeOperation='destination-out';
    for(const hole of options.holes||[])ctx.fill(new Path2D(hole));
    ctx.resetTransform();
    ctx.globalCompositeOperation='source-over';
    if(options.noPaper){
      const image=ctx.getImageData(0,0,w,h), data=image.data;
      for(let i=0;i<data.length;i+=4) {
        const min=Math.min(data[i],data[i+1],data[i+2]);
        if(min>213 && Math.max(data[i],data[i+1],data[i+2])-min<23)data[i+3]=0;
      }
      ctx.putImageData(image,0,0);
    }
    const bytes=sprite.toBuffer('image/webp',Number(options.quality||values.quality));
    size+=bytes.length;
    const placement=[(x-cx)*k,(y-cy)*k,w*k,h*k].map(round);
    assets[name]=[...placement,bytes.toString('base64'),...(options.pivot||[]).map(round)];
    if(values.inspect){
      const filename=name.replaceAll('/','_');
      fs.writeFileSync(path.join(values.inspect,filename+'.png'),sprite.toBuffer('image/png'));
      console.log(filename,placement.join(' '),w+'x'+h,bytes.length);
    }
  }
  const passes=values.only?values.only.split(','):files;
  for(const pass of passes){
    if(!files.includes(pass))throw Error('Unknown atlas pass');
    require('./'+pass+'.cjs')({cut});
  }
  const keys=Object.keys(assets).sort();
  const lines=keys.map(key=>'  '+JSON.stringify(key)+':'+JSON.stringify(assets[key]));
  const js='/* Generated by scripts/whale_atlas/compile.cjs. Individual joint textures, in foot coordinates. */\n'+
    'globalThis.WhaleTextures = {\n'+lines.join(',\n')+'\n};\n';
  if(values.out)fs.writeFileSync(values.out,js);
  console.log(keys.length+' joint textures, '+size+' bytes, '+Buffer.byteLength(js)+' bytes in script.');
}
main().catch(error=>{console.error(error);process.exitCode=1;});
