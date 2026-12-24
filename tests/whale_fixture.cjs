/* Exercise the production module order and every SVG setter without a DOM
 * dependency. The browser raster tests cover the final composited pixels. */
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const context=vm.createContext({});
for(const name of ['pony-door','pony-model','whale-motion','whale-expression','whale-textures','whale-art','whale-rig']) {
  const file=`src/stock_predict_mailer/control/web/modules/${name}.js`;
  vm.runInContext(fs.readFileSync(file,'utf8'),context,{filename:file});
}
const {PonyFloor:floor,WhaleArt:art,WhaleRig:rig}=context;
const actors=()=>new floor.Floor().actors;
const parts=['head','rig','body','skirt','bib','hair','fin-right','fin-left','ground','tail','stem',
  'fluke','eyes','brow-left','lid-right','lip-light','sash','calf-right','shoe-left','arm-right','arm-left'];
function mount(actor){
  const html=rig.markup(actor);
  const nodes=Array.from(html.matchAll(/<[^>]+data-part="([^"]+)"[^>]*>/g),([tag,part])=>({
    dataset:{part,side:/data-side="([^"]+)"/.exec(tag)?.[1]},attrs:{},children:[],
    setAttribute(attr,value){
      assert.doesNotMatch(String(value),/NaN|Infinity|undefined|null/,`${actor.id} ${part}.${attr}`);
      this.attrs[attr]=value;
    },
    insertBefore(node,before){
      assert.ok(node,`${this.dataset.part} child`);
      const a=this.children, i=a.indexOf(node);
      if(i>=0)a.splice(i,1);
      a.splice(before && a.includes(before)?a.indexOf(before):a.length,0,node);
    }
  }));
  const state=rig.bind({querySelectorAll:()=>nodes});
  assert.equal(Object.keys(state.parts).length,nodes.length,`${actor.id} duplicate animated node`);
  for(const key of parts)assert.ok(state.parts[key],`${actor.id} ${key}`);
  const attrs=key=>state.parts[key].attrs;
  const frame=(time,sit=0,mode='idle',reduced=false,greeting=null)=>
    rig.render(state,actor,time,sit,rig.origin(actor),mode,reduced,greeting);
  return {state,html,attrs,frame};
}
module.exports={actors,rig,art,floor,mount};
