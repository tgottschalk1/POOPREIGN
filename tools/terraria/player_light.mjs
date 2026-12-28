// The light around the player in the 2D arenas: high above the map the game has none and the character is pure black.
//   node tools/terraria/player_light.mjs <out folder> <first id> <strength...>   one FXR per strength
import fs from 'node:fs/promises'; import path from 'node:path'; import { fileURLToPath, pathToFileURL } from 'node:url';
const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../..');
const { FXR, Game, BasicNode, NodeAttributes, ParticleAttributes, StaticNodeTransform, PeriodicEmitter, PointEmitterShape, NoSpread, ParticleSpeed, PointLight, FadeTermination, AttachMode } =
  await import(pathToFileURL(path.join(root, 'extracted/tooling/fxr-runtime/node_modules/@cccode/fxr/dist/fxr.js')));
const [out, first, ...strengths] = process.argv.slice(2);
const attach = AttachMode?.Parent ?? 1;
// Six lamps around the body: whichever way it turns, one stands on the camera's side.
const lamp = (x, y, z, mult) => new BasicNode([
  new NodeAttributes({ duration: -1, attachment: attach }), new StaticNodeTransform({ offset: [x, y, z] }),
  new ParticleAttributes({ duration: -1, attachment: attach }), new PeriodicEmitter({ interval: 1, perEmission: 1, totalEmissions: 1 }),
  new PointEmitterShape(), new NoSpread(), new ParticleSpeed({ speed: 0, gravity: 0 }),
  new PointLight({ diffuseColor: [1, .96, .9, 1], specularColor: [1, .96, .9, 1], radius: 7, diffuseMultiplier: mult, specularMultiplier: mult * .5, fadeOutTime: .2, shadows: false })]);
for (const [i, s] of strengths.entries()) {
  const d = 2.6, k = Number(s), fxr = new FXR(Number(first) + i, true,
    [[d, 0, 0], [-d, 0, 0], [0, d, 0], [0, -d, 0], [0, 0, d], [0, 0, -d]].map(p => lamp(...p, k)));
  fxr.root.termination = new FadeTermination(.3);
  if (FXR.read(fxr.toArrayBuffer(Game.Nightreign), Game.Nightreign, { round: false }).id !== Number(first) + i) throw Error('readback');
  await fs.writeFile(path.join(out, `f${String(Number(first) + i).padStart(9, '0')}.fxr`), Buffer.from(fxr.toArrayBuffer(Game.Nightreign)));
}
