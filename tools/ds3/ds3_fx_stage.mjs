// Stages one original DARK SOULS III effect (FXR3 v4) as a native Nightreign FXR with the pinned, game-aware library
// (copy of tools/convert/sekiro_fx_stage.mjs reading Game.DarkSouls3). No installation.
// Setup: npm install --prefix extracted/tooling/fxr-runtime --ignore-scripts @cccode/fxr@32.1.0
import fs from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../..');
const {FXR,Game,FadeTermination}=await import(pathToFileURL(path.join(root,'extracted/tooling/fxr-runtime/node_modules/@cccode/fxr/dist/fxr.js')));
const [input,output,report,mappingPath]=process.argv.slice(2);
if(!report) throw Error('Usage: node ds3_fx_stage.mjs original.fxr staged.fxr report.json');
function exactBuffer(bytes){return bytes.buffer.slice(bytes.byteOffset,bytes.byteOffset+bytes.byteLength);}
const fx=FXR.read(exactBuffer(await fs.readFile(input)),Game.DarkSouls3,{round:false});
const resources=fx.root.getResources(),references=fx.getReferences();
if(mappingPath){
 const mapping=JSON.parse(await fs.readFile(mappingPath,'utf8'));
 if(!mapping.effects[String(fx.id)])throw Error('Missing explicit effect remapping');
 const sourceId=fx.id;
 fx.id=mapping.effects[String(fx.id)];
 // Always-on body / weapon effects are re-spawned by every clip (TAE 96, tools/ds3/build_ds3_enemy.py): they must end
 // when that event ends (external value 0 -> 1) and fade out, or the looping copies pile up (the Angel's halo blinded
 // the owner, 2026-10-26). Same state as the RoR2 persistent effects (tools/fx/fxr_build.mjs).
 if((mapping.persistent||[]).includes(sourceId)){fx.states=new FXR(0,true).states;fx.root.termination=new FadeTermination(0.15);}
 for(const node of fx.root.walk())if('sfx' in node){
  if(!mapping.effects[String(node.sfx)])throw Error(`Unresolved nested effect ${node.sfx}`);
  node.sfx=mapping.effects[String(node.sfx)];
 }
 const {ResourceType}=await import(pathToFileURL(path.join(root,'extracted/tooling/fxr-runtime/node_modules/@cccode/fxr/dist/fxr.js')));
 fx.root.remapResources((type,id,textureType)=>{
  if(type===ResourceType.Model || type===ResourceType.Anibnd){ // model and its native animation binder share an id
   if(id<=0)return id;
   const mapped=(mapping.models||{})[String(id)];
   if(!mapped)throw Error(`Unresolved model ${id}`);
   return mapped;
  }
  if(type!==ResourceType.Texture)return id;
  if(id<=0)return id; // Native/source null/default texture slot; not a file dependency.
  const mapped=mapping.textures[`${id}:${textureType}`];
  if(!mapped)throw Error(`Unresolved texture ${id}:${textureType}`);
  return mapped;
 });
}
// Empty action slots are an explicit no-op, not an unsupported action.
const genericActions=[...new Set([...fx.root.walkActions()].filter(a=>a.constructor.name==='Action' && a.type!==0).map(a=>a.type))];
if(genericActions.length) throw Error(`Unclassified source actions cannot be safely converted: ${genericActions}`);
let bytes=fx.toArrayBuffer(Game.Nightreign);
let check=FXR.read(bytes,Game.Nightreign,{round:false});
if(check.id!==fx.id) throw Error('Converted FXR identity changed');
let rewritten=check.toArrayBuffer(Game.Nightreign);
let normalized=false;
if(!Buffer.from(bytes).equals(Buffer.from(rewritten))){
 // Some source effects (Crystal Sage 613211 / 613222 / 613282) only settle after one native write -> read (the
 // writer canonicalises what the DS3 reader produced). Accept the second generation when it is a fixed point.
 const again=FXR.read(rewritten,Game.Nightreign,{round:false}),third=again.toArrayBuffer(Game.Nightreign);
 if(again.id!==fx.id || !Buffer.from(rewritten).equals(Buffer.from(third))) throw Error('Native FXR binary roundtrip is not stable');
 bytes=rewritten;check=again;normalized=true;
}
await fs.mkdir(path.dirname(output),{recursive:true});
await fs.writeFile(output,Buffer.from(bytes));
await fs.writeFile(report,JSON.stringify({status:'STAGED_NOT_INSTALLED',library:'@cccode/fxr@32.1.0',
 source:input,id:fx.id,resources,references,converted_resources:check.root.getResources(),
 native_roundtrip:true,normalized_once:normalized,definition:check.toJSON(),limitations:'Resource collisions/dependency transfer, action behavior, attachment and in-game appearance remain unverified.'},null,2));
console.log(`Original DS3 FXR ${fx.id}: native format staged and stable readback passed`);
