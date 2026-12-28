// Verifies fx-retexture output: each "before" effect with its textures remapped through the game-aware library must
// serialize byte-identically to the raw-patched "after" effect (no other value touched, no texture missed).
import fs from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../..');
const {FXR,Game,ResourceType}=await import(pathToFileURL(path.join(root,'extracted/tooling/fxr-runtime/node_modules/@cccode/fxr/dist/fxr.js')));
const [dump,mapPath]=process.argv.slice(2);
const map=JSON.parse(await fs.readFile(mapPath,'utf8'));
const read=async f=>{const b=await fs.readFile(f);return FXR.read(b.buffer.slice(b.byteOffset,b.byteOffset+b.byteLength),Game.Nightreign,{round:false});};
let n=0;
for(const name of await fs.readdir(path.join(dump,'before'))){
 const before=await read(path.join(dump,'before',name));
 before.root.remapResources((type,id)=>{
  if(type!==ResourceType.Texture||id<=0)return id;
  if(id>99999&&!map[String(id)])throw Error(`${name}: unmapped texture ${id}`);
  return map[String(id)]??id;
 });
 const after=await fs.readFile(path.join(dump,'after',name));
 if(!Buffer.from(before.toArrayBuffer(Game.Nightreign)).equals(after))throw Error(`${name}: patched effect differs from library remap`);
 const left=(await read(path.join(dump,'after',name))).root.getResources().textures.filter(t=>t.resource>99999);
 if(left.length)throw Error(`${name}: 6-digit texture left ${JSON.stringify(left)}`);
 n++;
}
console.log(`${n} effects verified`);
