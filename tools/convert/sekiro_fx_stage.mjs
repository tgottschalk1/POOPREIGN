// Stages one original effect using the pinned, game-aware FXR library. No installation.
// Setup: npm install --prefix extracted/tooling/fxr-runtime --ignore-scripts @cccode/fxr@32.1.0
import fs from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../..');
const {FXR,Game,FadeTermination}=await import(pathToFileURL(path.join(root,'extracted/tooling/fxr-runtime/node_modules/@cccode/fxr/dist/fxr.js')));
const [input,output,report,mappingPath]=process.argv.slice(2);
if(!report) throw Error('Usage: node sekiro_fx_stage.mjs original.fxr staged.fxr report.json');
function exactBuffer(bytes){return bytes.buffer.slice(bytes.byteOffset,bytes.byteOffset+bytes.byteLength);}
const fx=FXR.read(exactBuffer(await fs.readFile(input)),Game.Sekiro,{round:false});
const resources=fx.root.getResources(),references=fx.getReferences();
if(mappingPath){
 const mapping=JSON.parse(await fs.readFile(mappingPath,'utf8'));
 if(!mapping.effects[String(fx.id)])throw Error('Missing explicit effect remapping');
 const sourceId=fx.id;
 fx.id=mapping.effects[String(fx.id)];
 if((mapping.persistent||[]).includes(sourceId)){
  fx.states=new FXR(0,true).states;
  fx.root.termination=new FadeTermination(0.15);
 }
 for(const node of fx.root.walk())if('sfx' in node){
  if(!mapping.effects[String(node.sfx)])throw Error(`Unresolved nested effect ${node.sfx}`);
  node.sfx=mapping.effects[String(node.sfx)];
 }
 const {ResourceType}=await import(pathToFileURL(path.join(root,'extracted/tooling/fxr-runtime/node_modules/@cccode/fxr/dist/fxr.js')));
 fx.root.remapResources((type,id,textureType)=>{
  // Sekiro sound ids are not Nightreign events. Source FMOD playback is routed
  // separately; leaving these ids live can trigger an unrelated native sound.
  if(type===ResourceType.Sound)return 0;
  if(type===ResourceType.Model || type===ResourceType.Anibnd){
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
const rewritten=check.toArrayBuffer(Game.Nightreign);
let normalized=false;
if(!Buffer.from(bytes).equals(Buffer.from(rewritten))){
 const again=FXR.read(rewritten,Game.Nightreign,{round:false});
 if(again.id!==fx.id || !Buffer.from(rewritten).equals(Buffer.from(again.toArrayBuffer(Game.Nightreign))))
  throw Error('Native FXR binary roundtrip is not stable');
 bytes=rewritten;check=again;normalized=true;
}
await fs.mkdir(path.dirname(output),{recursive:true});
await fs.writeFile(output,Buffer.from(bytes));
await fs.writeFile(report,JSON.stringify({status:'STAGED_NOT_INSTALLED',library:'@cccode/fxr@32.1.0',
 source:input,id:fx.id,resources,references,converted_resources:check.root.getResources(),
 native_roundtrip:true,normalized_once:normalized,definition:check.toJSON(),limitations:'Resource collisions/dependency transfer, action behavior, attachment and in-game appearance remain unverified.'},null,2));
console.log(`Original Sekiro FXR ${fx.id}: native format staged and stable readback passed`);
