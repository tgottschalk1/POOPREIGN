// Read original effect sound actions; no conversion or installed writes.
import fs from 'node:fs/promises';
import path from 'node:path';
import {fileURLToPath, pathToFileURL} from 'node:url';
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../..');
const {FXR,Game}=await import(pathToFileURL(path.join(root,'extracted/tooling/fxr-runtime/node_modules/@cccode/fxr/dist/fxr.js')));
const file=process.argv[2];
const inventory=JSON.parse(await fs.readFile(file,'utf8'));
const report=[];
for (const [file,meta] of Object.entries(inventory.effects)) {
  const fx=await FXR.read(file,Game.EldenRing,{round:false});
  const sounds=[];
  for(const node of fx.root.walk()) {
    for(const action of node.getActions(Game.EldenRing)) {
      if('sound' in action && action.sound>0) sounds.push({type:action.type,sound:action.sound});
    }
  }
  report.push({...meta,sounds});
}
await fs.writeFile(path.join(path.dirname(file),'fxr_sounds.json'),JSON.stringify(report,null,2)+'\n');
