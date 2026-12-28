// HELLDIVERS 2 effects as native Nightreign FXR (tools/hd2/hd2_fx.py writes the jobs from the game's own particle data).
//   node tools/hd2/hd2_fxr.mjs <jobs.json> <report.json>
// A job is a list of layers, each one native FXR node:
//   line   - a QuadLine riding its carrier (the bullet): one persistent particle moving slowly along the carrier's
//            forward, so the line lies along the flight. Centred on the carrier (no sign assumptions about the bullet
//            frame), additive, HDR colour (rgbMultiplier = the source's emissive intensity) + native bloom.
//   glow   - camera-facing additive BillboardEx of the soft glow texture (bolt heads, muzzle / impact flashes);
//            `count` > 1 with `spread` scatters them (embers); size keyed start -> end over `life`.
//   light  - PointLight (bolts light the ground they pass over, flashes light the surface they hit).
//   sparks - burst of short QuadLine streaks flying out (hemisphere / cone), gravity, fading: laser impact sparks.
//   stream - world-space glow particles emitted continuously from the carrier (flame jets: each bullet of the stream
//            leaves a growing, cooling trail of fire, so a burst reads as one continuous jet).
// Persistent jobs (the bolt itself) never end on their own: the bullet ends them (FadeTermination), as fxr_build.mjs.
// Lessons kept from fxr_build.mjs (Boss Lab tests 2026-10-11/22): axis-aligned billboards never rendered in Nightreign
// (QuadLine is the streak primitive); every rendered particle node carries a movement action.
import fs from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../..');
const lib = await import(pathToFileURL(path.join(root, 'extracted/tooling/fxr-runtime/node_modules/@cccode/fxr/dist/fxr.js')));
const {
  FXR, Game, BasicNode, NodeAttributes, ParticleAttributes, StaticNodeTransform, PeriodicEmitter, PointEmitterShape,
  SphereEmitterShape, NoSpread, CircularSpread, ParticleSpeed, BillboardEx, QuadLine, PointLight, Tracer, LinearProperty, Keyframe,
  RandomRangeProperty, FadeTermination, InstantTermination,
} = lib;
const BlendMode = lib.BlendMode ?? { Normal: 2, Multiply: 3, Add: 4 };
const AttachMode = lib.AttachMode ?? { None: 0, Parent: 1 };
const InitialDirection = lib.InitialDirection ?? { Emitter: 0, Up: 1, LocalUp: 4, LocalNorth: 6 };
const OrientationMode = lib.OrientationMode ?? { CameraPlane: 1, LocalSouth: 2, GlobalYaw: 4, Camera: 6, LocalYaw: 7 };

const [jobsPath, reportPath] = process.argv.slice(2);
if (!reportPath) throw Error('Usage: node hd2_fxr.mjs jobs.json report.json');
const r4 = x => Math.round(x * 1e4) / 1e4;
const keyed = (pts) => new LinearProperty(false, pts.map(([t, v]) => new Keyframe(r4(t), Array.isArray(v) ? v.map(r4) : r4(v))));
// camera-proximity fade: hidden nearer than near[0] m, fading in up to near[1] m (a bolt grazing the third-person camera
// was a screen-filling flat quad, in game 2026-11-07)
const near = L => Array.isArray(L.near) ? { minDistance: L.near[0], minFadeDistance: L.near[1] } : {};
const range = v => Array.isArray(v) ? (Math.abs(v[1] - v[0]) < 1e-4 ? v[0] : RandomRangeProperty(v[0], v[1])) : v;
const rgba = (c, a) => [c[0], c[1], c[2], a ?? c[3] ?? 1];

function lineLayer(L, persistent, life) {
  return new BasicNode([
    new StaticNodeTransform({ offset: [0, 0, L.offset ?? 0] }),
    new NodeAttributes({ duration: persistent ? -1 : life }),
    new ParticleAttributes({ duration: persistent ? -1 : life, attachment: AttachMode.Parent }),
    new PeriodicEmitter({ interval: 1, perEmission: 1, totalEmissions: 1 }),
    new PointEmitterShape(InitialDirection.LocalNorth), new NoSpread(),
    new ParticleSpeed({ speed: 0.5, gravity: 0 }),
    new QuadLine({ blendMode: BlendMode.Add, width: L.width, length: L.length, color1: [1, 1, 1, 1],
      color3: rgba(L.color, L.alpha ?? 1), startColor: [1, 1, 1, 1], endColor: [1, 1, 1, L.tail ?? 1], rgbMultiplier: L.rgb ?? 1,
      bloom: L.bloom ?? true, bloomColor: rgba(L.bloomColor ?? L.color, L.bloomAlpha ?? 1), ...near(L) }),
  ]);
}

// trail - a Tracer: a camera-facing ribbon through the carrier's own world positions over the last `duration`
//         seconds. It always lies along the actual flight (the QuadLine streaks took their direction from the bullet
//         effect's local frame, which did not always match the flight: "some of the shots are sideways", owner
//         2026-11-07). Length = speed x duration (HD2's ParticleThrusterEffectLength is exactly this, in seconds);
//         the strip texture is soft across its width, the ribbon fades from the head to the tail.
function trailLayer(L, persistent, life, tex) {
  return new BasicNode([
    new NodeAttributes({ duration: persistent ? -1 : life }),
    new ParticleAttributes({ duration: persistent ? -1 : life, attachment: AttachMode.Parent }),
    new PeriodicEmitter({ interval: 1, perEmission: 1, totalEmissions: 1 }), new PointEmitterShape(InitialDirection.LocalNorth), new NoSpread(),
    new ParticleSpeed({ speed: 0, gravity: 0 }),
    new Tracer({ texture: tex, blendMode: L.blend === 'normal' ? BlendMode.Normal : BlendMode.Add, width: L.width, color1: [1, 1, 1, 1], color3: rgba(L.color, L.alpha ?? 1),
      // orientation Travel: the ribbon faces the camera across the flight. The default (LocalZ) laid it along the bullet's
      // own forward axis - edge-on, zero width: "Tracer renders nothing" (in game 2026-11-07)
      orientation: lib.TracerOrientationMode?.Travel ?? 0, ...near(L),
      rgbMultiplier: L.rgb ?? 1, segmentInterval: L.interval ?? 0, segmentDuration: L.duration, concurrentSegments: L.segments ?? 32,
      fadeOutTime: L.duration, startFadeEndpoint: 0, endFadeEndpoint: L.fadeEnd ?? 1, attachedUV: true, textureFraction: 1,
      bloom: L.bloom ?? true, bloomColor: rgba(L.color, 1) }),
  ]);
}

function glowLayer(L, persistent, life, tex) {
  // a life range [min, max] keys the size / fade over its max: the range itself as a key time broke every explosion
  // fireball / ember / smoke layer (only the flash and the sparks showed)
  const t = Array.isArray(L.life) ? L.life[1] : (L.life ?? life);
  const [s0, s1] = Array.isArray(L.size) ? L.size : [L.size, L.size];
  const fade = L.fade ?? !persistent;  // `fade: false`: full brightness for the whole layer
  const n = L.count ?? 1;
  return new BasicNode([
    new NodeAttributes({ duration: persistent ? -1 : r4(t + (L.delay ?? 0) + 0.05), delay: L.delay ?? 0 }),
    new ParticleAttributes({ duration: persistent ? -1 : range(Array.isArray(L.life) ? L.life : t),
      attachment: L.world ? AttachMode.None : AttachMode.Parent }),
    new PeriodicEmitter({ interval: 1, perEmission: n, totalEmissions: 1, maxConcurrent: n }),
    n > 1 ? new SphereEmitterShape({ radius: L.radius ?? 0.05, emitInside: true }) : new PointEmitterShape(InitialDirection.LocalNorth),
    n > 1 ? new CircularSpread({ angle: L.spread ?? 180 }) : new NoSpread(),
    new ParticleSpeed({ speed: range(L.speed ?? 0), gravity: L.gravity ?? 0 }),
    new BillboardEx({ texture: tex, blendMode: L.blend === 'normal' ? BlendMode.Normal : BlendMode.Add, ...near(L),
      // `grow` [[t, size]] / `ramp` [[t, rgba]]: keyed over the particle's age, also on a persistent (bullet) glow - a
      // flamer fireball grows and cools while its bullet flies
      width: L.grow ? keyed(L.grow) : persistent || s0 === s1 ? s0 : keyed([[0, s0], [t, s1]]),
      height: L.grow ? keyed(L.grow) : persistent || s0 === s1 ? s0 : keyed([[0, s0], [t, s1]]),
      color1: [1, 1, 1, 1], color3: L.ramp ? [1, 1, 1, 1] : rgba(L.color, L.alpha ?? 1),
      color2: L.ramp ? keyed(L.ramp) : L.blink ? blinkKeys(L.blink, L.blinkLow ?? 0.15)
        : fade ? keyed([[0, [1, 1, 1, L.fadeIn ? 0 : 1]], [t * (L.hold ?? 0.25), [1, 1, 1, 1]], [t, [1, 1, 1, 0]]]) : [1, 1, 1, 1],
      rgbMultiplier: L.rgb ?? 1, orientation: OrientationMode.CameraPlane, depthBlend: true,
      rotationZ: RandomRangeProperty(0, 360), ...(L.spin ? { angularSpeedZ: RandomRangeProperty(-L.spin, L.spin) } : {}),
      bloom: L.bloom ?? true, bloomColor: rgba(L.color ?? [1, 0.5, 0.2], 1), uniformScale: true }),
  ]);
}

// a looping on / off pulse (grenade fuse light): `period` seconds, on for the first half
function blinkKeys(period, low) {
  const h = period / 2;
  return new LinearProperty(true, [new Keyframe(0, [1, 1, 1, 1]), new Keyframe(r4(h - 0.01), [1, 1, 1, 1]), new Keyframe(r4(h), [1, 1, 1, low]),
    new Keyframe(r4(period - 0.01), [1, 1, 1, low]), new Keyframe(r4(period), [1, 1, 1, 1])]);
}

function lightLayer(L, persistent, life) {
  const t = L.life ?? life;
  const h = (L.blink ?? 0) / 2;
  const mult = L.blink ? new LinearProperty(true, [new Keyframe(0, L.mult), new Keyframe(r4(h - 0.01), L.mult), new Keyframe(r4(h), L.mult * 0.1),
      new Keyframe(r4(L.blink - 0.01), L.mult * 0.1), new Keyframe(r4(L.blink), L.mult)])
    : persistent || L.steady ? L.mult : keyed([[0, L.mult], [t, 0]]);
  return new BasicNode([
    new NodeAttributes({ duration: persistent ? -1 : r4(t + 0.05) }),
    new ParticleAttributes({ duration: persistent ? -1 : t, attachment: AttachMode.Parent }),
    new PeriodicEmitter({ interval: 1, perEmission: 1, totalEmissions: 1 }), new PointEmitterShape(InitialDirection.LocalNorth), new NoSpread(),
    new ParticleSpeed({ speed: 0, gravity: 0 }),
    new PointLight({ diffuseColor: rgba(L.color, 1), specularColor: rgba(L.color, 1), radius: L.radius,
      diffuseMultiplier: mult, specularMultiplier: mult, fadeOutTime: L.fadeOut ?? 0.1, shadows: false }),
  ]);
}

function sparkLayer(L) {
  const t = Array.isArray(L.life) ? L.life[1] : L.life;
  return new BasicNode([
    new NodeAttributes({ duration: r4(t + 0.1) }),
    new ParticleAttributes({ duration: range(L.life), attachment: AttachMode.None }),
    new PeriodicEmitter({ interval: 1, perEmission: L.count, totalEmissions: 1, maxConcurrent: L.count }),
    new SphereEmitterShape({ radius: 0.03, emitInside: true }), new CircularSpread({ angle: L.spread ?? 180 }),
    new ParticleSpeed({ speed: range(L.speed), gravity: L.gravity ?? 9.8 }),
    new QuadLine({ blendMode: BlendMode.Add, width: L.width, length: L.length, color1: [1, 1, 1, 1], color3: rgba(L.color, 1),
      color2: keyed([[0, [1, 1, 1, 1]], [t, [1, 1, 1, 0]]]), startColor: [1, 1, 1, 1], endColor: [1, 1, 1, 0.2],
      rgbMultiplier: L.rgb ?? 4, bloom: true, bloomColor: rgba(L.color, 1) }),
  ]);
}

function streamLayer(L, tex) {
  const t = Array.isArray(L.life) ? L.life[1] : L.life;
  const [s0, s1] = L.size;
  const ramp = L.ramp;  // [[t fraction, [r, g, b, a]]...]: hot core -> flame -> dark smoke
  return new BasicNode([
    new NodeAttributes({ duration: -1 }),
    new ParticleAttributes({ duration: range(L.life), attachment: AttachMode.None }),
    new PeriodicEmitter({ interval: L.interval, perEmission: 1, totalEmissions: -1, maxConcurrent: Math.ceil(t / L.interval) + 4 }),
    new SphereEmitterShape({ radius: L.radius ?? 0.05, emitInside: true }), new CircularSpread({ angle: L.spread ?? 180 }),
    new ParticleSpeed({ speed: range(L.speed ?? 0.3), gravity: L.gravity ?? -1.5 }),
    new BillboardEx({ texture: tex, blendMode: L.blend === 'normal' ? BlendMode.Normal : BlendMode.Add, width: keyed([[0, s0], [t, s1]]), height: keyed([[0, s0], [t, s1]]),
      color1: [1, 1, 1, 1], color3: [1, 1, 1, 1], color2: keyed(ramp.map(([f, c]) => [f * t, c])), rgbMultiplier: L.rgb ?? 3,
      orientation: OrientationMode.CameraPlane, depthBlend: true, rotationZ: RandomRangeProperty(0, 360), angularSpeedZ: RandomRangeProperty(-90, 90),
      bloom: L.blend !== 'normal', bloomColor: [1, 0.5, 0.2, 1], uniformScale: true }),
  ]);
}

// jet - a flame jet from a muzzle effect: for `emit` seconds, world-space fire particles leave along the carrier's
//       forward (LocalNorth, a small cone) fast and slowing (keyed speed: HD2's flame drag), growing, colour-ramped
//       white-yellow -> orange -> red -> smoke. A burst per shot; overlapping bursts make the continuous jet (the
//       per-bullet trails were isolated dots at 5 shots / s, in game 2026-11-07).
function jetLayer(L, tex) {
  const t = Array.isArray(L.life) ? L.life[1] : L.life;
  const [s0, s1] = L.size;
  const [v0, v1] = L.speed;  // start / end speed (m/s)
  const n = Math.max(1, Math.round(L.emit / L.interval));
  return new BasicNode([
    new NodeAttributes({ duration: r4(L.emit + t + 0.1) }),
    new ParticleAttributes({ duration: range(L.life), attachment: AttachMode.None }),
    new PeriodicEmitter({ interval: L.interval, perEmission: L.per ?? 1, totalEmissions: n, maxConcurrent: n * (L.per ?? 1) + 4 }),
    new PointEmitterShape(InitialDirection.LocalNorth), new CircularSpread({ angle: L.spread ?? 6 }),
    // constant speed x keyed multiplier (as tools/fx/fxr_build.mjs): a keyed `speed` left the particles standing in game
    new ParticleSpeed({ speed: v0, speedMultiplier: keyed([[0, 1], [t * 0.5, r4((v0 + v1) / 2 * 0.7 / v0)], [t, r4(v1 / v0)]]), gravity: L.gravity ?? -2.0 }),
    new BillboardEx({ texture: tex, blendMode: L.blend === 'normal' ? BlendMode.Normal : BlendMode.Add, ...near(L),
      width: keyed([[0, s0], [t, s1]]), height: keyed([[0, s0], [t, s1]]),
      color1: [1, 1, 1, 1], color3: [1, 1, 1, 1], color2: keyed(L.ramp.map(([f, c]) => [f * t, c])), rgbMultiplier: L.rgb ?? 3,
      orientation: OrientationMode.CameraPlane, depthBlend: true, rotationZ: RandomRangeProperty(0, 360), angularSpeedZ: RandomRangeProperty(-120, 120),
      bloom: L.blend !== 'normal', bloomColor: [1, 0.5, 0.2, 1], uniformScale: true }),
  ]);
}

const jobs = JSON.parse(await fs.readFile(jobsPath, 'utf8')).jobs;
const report = [];
for (const job of jobs) {
  const persistent = !!job.persistent, life = job.duration ?? 0.5;
  const used = new Set();
  const texOf = L => L.tex === 'fire' ? job.fireTexture : L.tex === 'smoke' ? job.smokeTexture : job.texture;
  const nodes = job.layers.map(L => {
    switch (L.type) {
      case 'line': return lineLayer(L, persistent, life);
      case 'trail': used.add(job.trailTexture); return trailLayer(L, persistent, life, job.trailTexture);
      case 'glow': { const tx = texOf(L); used.add(tx); return glowLayer(L, persistent, life, tx); }
      case 'light': return lightLayer(L, persistent, life);
      case 'sparks': return sparkLayer(L);
      case 'stream': { const tx = texOf(L); used.add(tx); return streamLayer(L, tx); }
      case 'jet': { const tx = texOf(L); used.add(tx); return jetLayer(L, tx); }
      default: throw Error(`job ${job.id}: unknown layer ${L.type}`);
    }
  });
  const fxr = persistent ? new FXR(job.id, true, nodes) : new FXR(job.id, r4(life + 0.2), nodes);
  // a QuadLine left fading after its bullet died lost the bullet's motion and swung to a fixed world direction
  // ("some of the shots are sideways", owner test 2026-11-07): line bolts end with their bullet, instantly
  if (persistent) fxr.root.termination = job.termination === 'instant' ? new InstantTermination() : new FadeTermination(job.fadeOut ?? 0.08);
  const bytes = fxr.toArrayBuffer(Game.Nightreign);
  const check = FXR.read(bytes, Game.Nightreign, { round: false });
  if (check.id !== job.id) throw Error(`FXR ${job.id}: identity changed on readback`);
  if (!Buffer.from(bytes).equals(Buffer.from(check.toArrayBuffer(Game.Nightreign)))) throw Error(`FXR ${job.id}: binary roundtrip unstable`);
  await fs.mkdir(path.dirname(job.out), { recursive: true });
  await fs.writeFile(job.out, Buffer.from(bytes));
  report.push({ id: job.id, name: job.name, status: 'ok', bytes: bytes.byteLength, layers: job.layers.map(l => l.type), textures: [...used] });
}
await fs.writeFile(reportPath, JSON.stringify({ effects: report }, null, 1));
console.log(`HD2 FXR: ${report.length} effects`);
