import fs from 'node:fs';
import { FXR, Game, BasicNode, NodeAttributes, ParticleAttributes, PeriodicEmitter, PointEmitterShape,
         NoSpread, ParticleSpeed, Model, FadeTermination, StaticNodeTransform }
    from '../../extracted/tooling/fxr-runtime/node_modules/@cccode/fxr/dist/fxr.js';

const [file, id, model, lift] = process.argv.slice(2);
const node = new BasicNode([
    new StaticNodeTransform({offset: [0, Number(lift), 0]}),
    new NodeAttributes({duration: -1}),
    new ParticleAttributes({duration: -1, attachment: 1}),
    new PeriodicEmitter({interval: 1, perEmission: 1, totalEmissions: 1}),
    new PointEmitterShape(6), new NoSpread(), new ParticleSpeed({speed: 0, gravity: 0}),
    new Model({model: Number(model), sizeX: 1, sizeY: 1, sizeZ: 1}),
]);
const fx = new FXR(Number(id), true, [node]);
fx.root.termination = new FadeTermination(0.05);
const bytes = Buffer.from(fx.toArrayBuffer(Game.Nightreign));
const check = FXR.read(bytes, Game.Nightreign, {round: false});
if (check.id !== Number(id) || !bytes.equals(Buffer.from(check.toArrayBuffer(Game.Nightreign))))
    throw Error('scale model FXR readback changed');
fs.writeFileSync(file, bytes);
