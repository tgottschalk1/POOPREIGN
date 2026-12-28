// Read-only probe of the game's own effect files: dominant colour, light colours, largest particle/scale, spread, loop.
// usage: node fx_probe.mjs out.json id id id ...      Sizes are the file's own numbers (metres before any bullet scaling).
import fs from 'node:fs';
const R='C:/GameMashups/NightreignBossMashup/';
const l=await import('file:///'+R+'extracted/tooling/fxr-runtime/node_modules/@cccode/fxr/dist/fxr.js');
const B=R+'extracted/critical_vfx_assets/sfxbnd_commoneffects.ffxbnd.dcx.unpacked/';
const vals=p=>p==null?[]:typeof p==='number'?[p]:Array.isArray(p)?p.filter(x=>typeof x==='number'):p.keyframes?p.keyframes.flatMap(k=>vals(k.value)):vals(p.value);
const mx=p=>{const v=vals(p).map(Math.abs);return v.length?Math.max(...v):null};
const dur=p=>{const v=vals(p);return !v.length||Math.min(...v)<0?null:Math.max(...v)};  // null = endless (the files store -1/30)
const colour=p=>{if(p==null)return[1,1,1,1];if(Array.isArray(p))return p;if(Array.isArray(p.value))return p.value;if(!p.keyframes)return[1,1,1,1];
  let w=0,m=[0,0,0];for(const k of p.keyframes){const v=k.value,a=Math.max(v[3]??1,.02);w+=a;for(let i=0;i<3;i++)m[i]+=v[i]*a}return[...m.map(x=>x/w),Math.max(...p.keyframes.map(k=>k.value[3]??1))]};
const out={};
for(const id of (process.argv[3]?.endsWith('.json')?JSON.parse(fs.readFileSync(process.argv[3])):process.argv.slice(3).map(Number))){
  try{
    const j=JSON.parse(JSON.stringify((await l.FXR.read(B+'f'+String(id).padStart(9,'0')+'.fxr',l.Game.Nightreign)).toJSON()));
    const parts=[],lights=[];
    const w=o=>{if(!o||typeof o!=='object')return;const a=o.appearance;
      if(a){ if(a.diffuseColor&&!a.color1)lights.push({rgb:colour(a.diffuseColor).slice(0,3).map(x=>+x.toFixed(2)),r:mx(a.radius)});
        else{let c=[1,1,1,1];for(const p of[a.color1??a.color,a.color2,a.color3,o.particleModifier?.color]){const v=colour(p);c=c.map((x,i)=>x*(v[i]??1))}
          const size=Math.max(...[a.width,a.height,a.scaleX,a.scaleY,a.size].map(p=>mx(p)??0));
          const mod=Math.max(1e-3,...[o.particleModifier?.uniformScale,o.particleModifier?.scaleX].map(p=>mx(p)??0));
          const s=size*(mod>1e-3?mod:1), e=o.emitterShape??{};
          const spread=Math.max(0,...[e.radius,e.sizeX,e.sizeZ,e.width].map(p=>mx(p)??0));
          parts.push({t:a.type,s:+s.toFixed(2),spread:+spread.toFixed(2),a:+Math.min(1,c[3]).toFixed(2),rgb:c.slice(0,3),m:mx(a.rgbMultiplier)??1,blend:a.blendMode?.value??a.blendMode,emit:dur(o.nodeAttributes?.duration),ori:a.orientation?.value??a.orientation})}}
      for(const k in o)w(o[k])};w(j.root);
    const add=[0,0,0];for(const p of parts)for(let i=0;i<3;i++)add[i]+=Math.min(20,p.rgb[i]*p.m*p.a);
    const m=Math.max(...add,1e-6);parts.sort((a,b)=>b.s-a.s);
    out[id]={rgb:add.map(x=>+(x/m).toFixed(2)),n:parts.length,endless:parts.filter(p=>p.emit==null).length,maxSize:parts[0]?.s??0,spread:Math.max(0,...parts.map(p=>p.spread)),lights:lights.slice(0,2),
      top:parts.slice(0,3).map(p=>`t${p.t} s${p.s} a${p.a} b${p.blend} m${+(+p.m).toFixed(1)} ${p.emit==null?'endless':p.emit.toFixed(2)+'s'} o${p.ori}`)};
  }catch(e){out[id]={err:String(e).slice(0,120)}}
}
fs.writeFileSync(process.argv[2],JSON.stringify(out,null,1));
if(!process.argv[3]?.endsWith('.json'))for(const[k,v]of Object.entries(out))console.log(k,v.err??`rgb ${v.rgb} n${v.n} endless${v.endless} max ${v.maxSize} spread ${v.spread} light ${JSON.stringify(v.lights)} | ${v.top.join(' | ')}`);
