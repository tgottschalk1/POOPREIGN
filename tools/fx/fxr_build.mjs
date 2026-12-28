// Engine-neutral effect description (tools/ror2/unity_fx.py IR) -> native Nightreign FXR files.
//   node tools/fx/fxr_build.mjs <jobs.json> <report.json>
// jobs.json: {"jobs": [{"id": 870000001, "ir": <effect IR>, "out": "f870000001.fxr", "scale": 1.0,
//                       "duration": null | seconds (looping systems emit until then; the effect ends after it),
//                       "persistent": false (never ends: body effects, projectile ghosts),
//                       "beam": metres (LineRenderer lasers whose end point the source sets at runtime),
//                       "textures": {"<png>": <5-digit texture id>}}]}
// Mapping (Unity ParticleSystem -> FXR):
//   GameObject transform     -> BasicNode + StaticNodeTransform (Unity euler order Z, X, Y = FXR's), parent scale baked
//   main + emission          -> one emitting node per emission source: rate -> PeriodicEmitter, each burst -> its own
//                               PeriodicEmitter (count, cycles, interval) delayed to the burst time; ParticleAttributes
//                               (lifetime range, local / world simulation space)
//   shape                    -> Sphere / Disk (cone base) + CircularSpread (cone angle) / Cylinder (circle, donut) / Box /
//                               Point emitter shapes
//   start speed, gravity,    -> ParticleSpeed (speed range, gravity), speed multiplier keyed over particle age (limit
//   limit velocity              velocity dampening), drift along velocity-over-lifetime by direction
//   size, size over life     -> BillboardEx width / height keyed over particle age (+ ObjectScaleCurve), random start size
//                               as a ParticleModifier scale
//   start colour, colour     -> BillboardEx color3 (start, random range) x color2 (gradient keyed over particle age) x
//   over life, material tint    color1 (tint, AnimateShaderAlpha over emission time); boost -> rgbMultiplier
//   Cloud Remap material     -> texture = ramp colour, alpha = intensity; the particle's fading alpha raises an alpha
//                               threshold (RoR2's erosion-style fade) instead of uniformly dimming
//   texture sheet            -> columns / totalFrames, frameIndex keyed over particle age (cycles)
//   rotation                 -> rotationZ random range, angularSpeedZ
//   render modes             -> billboard: camera-facing; horizontal: flat (rotationX 90); vertical: global yaw;
//                               stretched: QuadLine along the motion (length from length / velocity scale); mesh: chunk sprite
//   LineRenderer (laser)     -> BillboardEx along +Z (node turned 90 deg about X, LocalYaw orientation) of `beam` length
//   TrailRenderer            -> Tracer (segment duration = trail time)
//   Light (+ intensity curve)-> PointLight (diffuse multiplier keyed over active time)
import fs from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../..');
const lib = await import(pathToFileURL(path.join(root, 'extracted/tooling/fxr-runtime/node_modules/@cccode/fxr/dist/fxr.js')));
const {
  FXR, Game, BasicNode, NodeAttributes, ParticleAttributes, StaticNodeTransform, PeriodicEmitter, PointEmitterShape,
  SphereEmitterShape, DiskEmitterShape, CylinderEmitterShape, BoxEmitterShape, NoSpread, CircularSpread, ParticleSpeed, ParticleSpeedRandomTurns,
  ParticleModifier, BillboardEx, QuadLine, PointLight, Tracer, LinearProperty, Keyframe, RandomRangeProperty, FadeTermination,
} = lib;
// enums are exported as values on the module in the bundle; fall back to their documented numbers
const BlendMode = lib.BlendMode ?? { Normal: 2, Multiply: 3, Add: 4 };
const AttachMode = lib.AttachMode ?? { None: 0, Parent: 1 };
const InitialDirection = lib.InitialDirection ?? { Emitter: 0, Up: 1, LocalUp: 4, LocalNorth: 6 };
const OrientationMode = lib.OrientationMode ?? { CameraPlane: 1, LocalSouth: 2, GlobalYaw: 4, Camera: 6, LocalYaw: 7 };

const [jobsPath, reportPath] = process.argv.slice(2);
if (!reportPath) throw Error('Usage: node fxr_build.mjs jobs.json report.json');

// ---------------------------------------------------------------------------------------------- IR values
const mean = v => v == null ? 0 : 'c' in v ? v.c : 'r' in v ? (v.r[0] + v.r[1]) / 2
  : 'k' in v ? v.s * v.k.reduce((a, k) => a + k[1], 0) / v.k.length
  : 'kk' in v ? v.s * v.kk.reduce((a, k) => a + (k[1] + k[2]) / 2, 0) / v.kk.length : 0;
const range = v => v == null ? [0, 0] : 'c' in v ? [v.c, v.c] : 'r' in v ? [...v.r] : [mean(v), mean(v)];
const curveOf = v => v == null ? null : 'k' in v ? v.k.map(([t, x]) => [t, x * v.s])
  : 'kk' in v ? v.kk.map(([t, a, b]) => [t, (a + b) / 2 * v.s]) : null;   // normalised time -> value
const colorMean = c => c == null ? [1, 1, 1, 1] : 'c' in c ? c.c : 'r' in c ? c.r[0].map((x, i) => (x + c.r[1][i]) / 2)
  : (c.g || (c.gg || [[]])[0]).reduce((a, k) => a.map((x, i) => x + k[i + 1] / (c.g || c.gg[0]).length), [0, 0, 0, 0]);
const gradOf = c => c == null ? null : c.g || (c.gg ? c.gg[0].map((k, i) => k.map((x, j) => j === 0 ? x : (x + (c.gg[1][i] ?? k)[j]) / 2)) : null);
const clamp = (x, a, b) => Math.min(b, Math.max(a, x));
const r4 = x => Math.round(x * 1e4) / 1e4;

function keyed(points, loop = false) {  // [[t, value]] -> property (constant when flat)
  const pts = points.filter(p => Number.isFinite(p[0])).sort((a, b) => a[0] - b[0]);
  if (!pts.length) return null;
  const flat = pts.every(p => JSON.stringify(p[1]) === JSON.stringify(pts[0][1]));
  if (flat) return pts[0][1];
  const dedup = pts.filter((p, i) => i === 0 || p[0] > pts[i - 1][0] + 1e-4);
  return new LinearProperty(loop, dedup.map(([t, v]) => new Keyframe(r4(t), Array.isArray(v) ? v.map(r4) : r4(v))));
}

// ---------------------------------------------------------------------------------------------- conversion
const used = new Set();
const stats = { effects: 0, nodes: 0, particles: 0, lights: 0, lines: 0, trails: 0, skipped: [] };

function emitterShape(sh, k) {
  const r = (sh.radius ?? 0) * k;
  // sh.up: the source emits along its local +Y (DARK SOULS II effects, tools/ds2/ds2_vfx.py), Unity along +Z
  const dir = sh.up ? InitialDirection.LocalUp : InitialDirection.LocalNorth;
  switch (sh.type) {
    case 'sphere': return [new SphereEmitterShape({ radius: Math.max(r, 0.001), emitInside: !!sh.volume }), new NoSpread()];
    case 'hemisphere': return [new SphereEmitterShape({ radius: Math.max(r, 0.001), emitInside: !!sh.volume }), new NoSpread()];
    case 'cone':
      return [r > 0.02 ? new DiskEmitterShape({ radius: r, direction: dir })
        : new PointEmitterShape(dir),
        sh.angle > 0.5 ? new CircularSpread({ angle: clamp(sh.angle, 0, 180) }) : new NoSpread()];
    case 'circle': case 'donut':
      return [new CylinderEmitterShape({ radius: Math.max(r, 0.001), height: 0, direction: InitialDirection.Emitter, emitInside: !sh.edge && sh.thickness > 0.05 }), new NoSpread()];
    case 'box': case 'rectangle': case 'mesh':
      return [new BoxEmitterShape({ sizeX: (sh.box?.[0] ?? 1) * k, sizeY: (sh.box?.[1] ?? 1) * k, sizeZ: (sh.box?.[2] ?? 1) * k,
        direction: dir, emitInside: true }), sh.random_dir > 0.5 ? new CircularSpread({ angle: 180 }) : new NoSpread()];
    case 'edge':
      return [new BoxEmitterShape({ sizeX: Math.max(r * 2, 0.001), sizeY: 0, sizeZ: 0, direction: InitialDirection.LocalUp, emitInside: true }), new NoSpread()];
    default:
      return [new PointEmitterShape(dir), new NoSpread()];
  }
}

function blendOf(m) { return m.blend === 'add' ? BlendMode.Add : m.blend === 'multiply' ? BlendMode.Multiply : BlendMode.Normal; }

// One Unity particle system -> emitting nodes (one per emission source).
function particleNodes(n, job, ctx) {
  const p = n.particles, k = job.scale, m = p.material;
  if (!m || m.skip || p.render.mode === 'none') { stats.skipped.push(`${n.name}: ${m?.skip ?? 'no material'}`); return []; }
  if (job.persistent && !p.loop) return [];  // body effects keep their continuous emitters (bursts are event-driven at the source)
  const tex = job.textures[m.tex];
  if (tex == null) { stats.skipped.push(`${n.name}: texture ${m.tex} not allocated`); return []; }
  used.add(tex);
  const simSpeed = p.speed_scale || 1;
  const [lifeMin, lifeMax] = range(p.lifetime).map(x => Math.max(0.02, x / simSpeed));
  const life = (lifeMin + lifeMax) / 2;
  const [sizeMin, sizeMax] = range(p.size).map(x => Math.max(0.001, x * k));
  const size = (sizeMin + sizeMax) / 2;
  const sizeY = p.size_y ? Math.max(0.001, mean(p.size_y) * k) : null;
  // size over life (+ ObjectScaleCurve when the particles are born at the start and live in the node's space)
  let sizeCurve = curveOf(p.size_life) ?? [[0, 1], [1, 1]];
  const scaleCurve = ctx.scaleCurve;
  const bornAtStart = mean(p.rate) <= 0 && p.bursts.every(b => b.t <= 0.05 && b.cycles <= 1);
  const sizeKeys = sizeCurve.map(([t, v]) => {
    let s = v;
    if (scaleCurve && bornAtStart) s *= sampleCurve(scaleCurve.keys, t * life);
    return [t * life, s];
  });
  // colours
  const start = p.color && 'r' in p.color ? null : colorMean(p.color);
  const life_grad = gradOf(p.color_life);
  const tint = m.tint ?? [1, 1, 1, 1];
  const alphaKeys = life_grad ? life_grad.map(g => [g[0] * life, g[4]]) : [[0, 1], [life, 1]];
  let color2, alphaThreshold = 0;
  if (m.remap) {
    // erosion: the texel's intensity must exceed the particle's fading (1 - alpha); colour stays the ramp's
    color2 = keyed((life_grad ?? [[0, 1, 1, 1, 1], [1, 1, 1, 1, 1]]).map(g => [g[0] * life, [g[1], g[2], g[3], Math.sqrt(clamp(g[4], 0, 1))]]));
    alphaThreshold = keyed(alphaKeys.map(([t, a]) => [t, Math.round(clamp(1 - a, 0, 1) * 235)]));
  } else {
    color2 = life_grad ? keyed(life_grad.map(g => [g[0] * life, [g[1], g[2], g[3], g[4]]])) : [1, 1, 1, 1];
  }
  const color3 = start ?? RandomRangeProperty(p.color.r[0], p.color.r[1]);
  const alphaCurve = ctx.alphaCurve;
  const color1 = alphaCurve ? keyed(alphaCurve.keys.map(([t, a]) => [t, [tint[0], tint[1], tint[2], tint[3] * a]])) : tint;
  // texture sheet
  const sheet = p.sheet;
  const frames = sheet ? sheet.frames : 1;
  const frameCurve = sheet ? (curveOf(sheet.frame) ?? [[0, 0], [1, 1]]) : null;
  // Unity: frame = frameOverTime(age) x frames, repeated `cycles` times over the particle's life. A linear 0..1 curve
  // (the usual case) is one looping ramp per cycle; other curves are sampled.
  const cycles = Math.max(1, sheet?.cycles || 1);
  const linear = frameCurve && frameCurve.every(([t, f]) => Math.abs(f - t) < 0.02);
  const frameIndex = !sheet ? 0 : linear
    ? new LinearProperty(cycles > 1, [new Keyframe(0, 0), new Keyframe(r4(life / cycles), frames - 0.01)])
    : keyed(frameCurve.map(([t, f]) => [t * life, clamp(f * frames, 0, frames - 0.01)]));
  // rotation
  const [rotMin, rotMax] = range(p.rotation);
  const spin = mean(p.spin);
  // appearance
  let appearance;
  const mode = p.render.mode;
  // mesh particles: the mesh's extent scales the particle (Unity: start size x mesh); planes lie in the mesh's plane
  const ms = mode === 'mesh' && m.mesh_size ? m.mesh_size : null;
  const meshScale = ms ? Math.max(...ms) : 1;
  const flatAxis = ms && m.mesh_shape === 'plane' ? ms.indexOf(Math.min(...ms)) : -1;
  const width = keyed(sizeKeys.map(([t, s]) => [t, s * size * meshScale]));
  const height = sizeY ? keyed(sizeKeys.map(([t, s]) => [t, s * sizeY * meshScale])) : width;
  // Unity trail module (a ribbon behind every particle; FXR has no per-particle ribbon): the particle becomes a streak
  // along its motion as long as the ribbon (travel speed, or the noise's random walk, x trail lifetime fraction x life)
  let trailLen = 0;
  if (p.trail && mode !== 'mesh') {
    const travel = Math.max(...range(p.speed).map(x => Math.abs(x * k)), p.noise ? Math.max(...range(p.noise.strength).map(Math.abs)) * k * 0.7 : 0);
    trailLen = clamp(travel * clamp(mean(p.trail.lifetime) || 1, 0.02, 1) * life, 0, 30);
    if (trailLen > size * 1.5) stats.trailStreaks = (stats.trailStreaks ?? 0) + 1; else trailLen = 0;
  }
  if (mode === 'stretch' || trailLen > 0) {
    const speed = Math.max(0, mean(p.speed) * k);
    const len = trailLen || size * (p.render.length_scale || 1) + speed * (p.render.velocity_scale || 0) * 0.5;
    const c = m.avg ?? [1, 1, 1, 1];
    appearance = new QuadLine({ blendMode: blendOf(m), width: keyed(sizeKeys.map(([t, s]) => [t, s * size * (trailLen ? 0.5 : 0.35)])), length: Math.max(len, size),
      color1: tint, color2: color2, color3: Array.isArray(color3) ? color3.map((x, i) => x * c[i]) : color3,
      startColor: [1, 1, 1, 1], endColor: [1, 1, 1, 0], rgbMultiplier: m.boost ?? 1 });
  } else {
    const flat = mode === 'horizontal' || (flatAxis >= 0 && p.render.align !== 0);
    appearance = new BillboardEx({
      texture: tex, blendMode: blendOf(m), width, height, color1, color2, color3, rgbMultiplier: m.boost ?? 1,
      alphaThreshold, rotationX: flat && (mode === 'horizontal' || flatAxis === 1) ? 90 : 0, rotationY: flat && flatAxis === 0 ? 90 : 0,
      rotationZ: Math.abs(rotMax - rotMin) > 0.5 ? RandomRangeProperty(rotMin, rotMax) : rotMin,
      angularSpeedZ: spin, columns: sheet ? sheet.tiles[0] : 1, totalFrames: sheet ? sheet.tiles[0] * sheet.tiles[1] : 1,
      frameIndex: sheet ? frameIndex : 0, interpolateFrames: false,
      orientation: flat ? OrientationMode.LocalSouth : mode === 'vertical' ? OrientationMode.GlobalYaw : OrientationMode.CameraPlane,
      depthBlend: true, uniformScale: !sizeY,
    });
  }
  // movement
  const [vMin, vMax] = range(p.speed).map(x => x * k);
  const g = mean(p.gravity) * 9.81 * k;
  let dirOverride = null, drift = 0;
  if (p.velocity) {   // velocity over lifetime: the dominant axis becomes the travel when the start speed is ~0
    const v = p.velocity.xyz.map(mean);
    const mag = Math.hypot(...v);
    if (mag > 1e-3 && Math.max(Math.abs(vMin), Math.abs(vMax)) < 0.05) {
      dirOverride = Math.abs(v[1]) >= Math.hypot(v[0], v[2]) ? (v[1] > 0 ? InitialDirection.LocalUp : InitialDirection.LocalDown ?? 5) : InitialDirection.LocalNorth;
      drift = mag;
    } else if (mag > 1e-3) {
      drift = 0;  // combined with a start speed: approximated by gravity on the vertical part below
    }
  }
  let speedMult = 1;
  if (p.limit && p.limit.dampen > 0) {  // Unity dampening per frame above the limit (limit ~0: exponential slow-down)
    const per = Math.pow(1 - clamp(p.limit.dampen, 0, 0.99), 30);
    speedMult = keyed([0, 0.25, 0.5, 0.75, 1].map(f => [f * life, Math.pow(per, f * life)]));
  }
  const vy = p.velocity ? mean(p.velocity.xyz[1]) * k : 0;
  const gravity = g - (dirOverride == null && Math.abs(vy) > 1e-3 ? 2 * vy / life : 0);  // vertical drift as a constant pull
  const speed = dirOverride != null ? drift : Math.abs(vMax - vMin) > 1e-3 ? RandomRangeProperty(vMin, vMax) : vMin;
  // Unity noise module (curl noise adding a velocity of about `strength`): random turns at an interval from the noise
  // frequency; particles slower than the noise random-walk at about its strength (charge fire, embers, smoke)
  const noise = p.noise ? Math.max(...range(p.noise.strength).map(Math.abs)) * k : 0;
  const base = Math.max(Math.abs(vMin), Math.abs(vMax), dirOverride != null ? drift : 0);
  const walk = noise > 0.01 && base < noise * 0.5;
  const move = noise > 0.01
    ? new ParticleSpeedRandomTurns({ speed: walk ? r4(noise * 0.7) : speed, gravity, speedMultiplier: speedMult,
        maxTurnAngle: walk ? 120 : r4(clamp(Math.atan2(noise, base) * 180 / Math.PI * 1.5, 5, 120)),
        turnInterval: r4(clamp(Math.round(0.5 / Math.max(0.05, p.noise.frequency) / 0.02) * 0.02, 0.04, 0.5)) })
    : new ParticleSpeed({ speed, gravity, speedMultiplier: speedMult });
  if (noise > 0.01) stats.noise = (stats.noise ?? 0) + 1;
  let [shape, spread] = emitterShape(p.shape, k);
  if (dirOverride != null && 'direction' in shape) shape.direction = dirOverride;
  const modifier = Math.abs(sizeMax - sizeMin) > 1e-3 * size
    ? new ParticleModifier({ uniformScale: true, scaleX: RandomRangeProperty(sizeMin / size, sizeMax / size) }) : null;
  const shapeTransform = p.shape && (p.shape.pos?.some(x => Math.abs(x) > 1e-4) || p.shape.euler?.some(x => Math.abs(x) > 0.01))
    ? new StaticNodeTransform({ offset: p.shape.pos.map(x => x * k), rotation: p.shape.euler }) : null;
  // emission sources
  const [delayMin] = range(p.delay);
  const window = p.loop ? (job.persistent ? Infinity : (job.duration ?? ctx.effectDuration)) : p.duration;
  const sources = [];
  const rate = mean(p.rate) * simSpeed;
  if (rate > 0.01) {
    const total = Number.isFinite(window) ? Math.max(1, Math.round(rate * Math.max(0.05, window - delayMin))) : -1;
    sources.push({ delay: delayMin, emitter: new PeriodicEmitter({ interval: r4(1 / rate), perEmission: 1, totalEmissions: total, maxConcurrent: Math.min(p.max, 2000) }),
      end: Number.isFinite(window) ? window : Infinity });
  }
  for (const b of p.bursts) {
    const count = Math.max(1, Math.round((b.count[0] + b.count[1]) / 2 * (b.probability ?? 1)));
    const cycles = b.cycles > 0 ? b.cycles : (Number.isFinite(window) ? Math.max(1, Math.floor(window / Math.max(0.01, b.interval))) : -1);
    sources.push({ delay: delayMin + b.t / simSpeed, emitter: new PeriodicEmitter({ interval: Math.max(0.01, b.interval / simSpeed), perEmission: count, totalEmissions: cycles,
      maxConcurrent: Math.min(p.max, 2000) }), end: cycles < 0 ? Infinity : delayMin + b.t + cycles * b.interval });
  }
  if (!sources.length) { stats.skipped.push(`${n.name}: no emission`); return []; }
  stats.particles++;
  return sources.map(s => {
    const nodeLife = !Number.isFinite(s.end) || job.persistent ? -1 : r4(Math.max(0.05, s.end - s.delay) + lifeMax + 0.05);
    const actions = [
      new NodeAttributes({ duration: nodeLife, delay: r4(Math.max(0, s.delay)) }),
      new ParticleAttributes({ duration: Math.abs(lifeMax - lifeMin) > 1e-3 ? RandomRangeProperty(lifeMin, lifeMax) : lifeMin,
        attachment: p.space === 'world' ? AttachMode.None : AttachMode.Parent }),
      s.emitter, shape, spread, move, appearance,
    ];
    if (modifier) actions.push(modifier);
    if (shapeTransform) actions.push(shapeTransform);  // the emitter's own offset / rotation (the GameObject's is the parent's)
    stats.nodes++;
    return new BasicNode(actions);
  });
}

function sampleCurve(keys, t) {
  if (!keys?.length) return 1;
  if (t <= keys[0][0]) return keys[0][1];
  for (let i = 1; i < keys.length; i++) if (t <= keys[i][0]) {
    const [t0, a] = keys[i - 1], [t1, b] = keys[i];
    return a + (b - a) * (t - t0) / Math.max(1e-6, t1 - t0);
  }
  return keys[keys.length - 1][1];
}

function lightNode(n, job, ctx) {
  const l = n.light, k = job.scale;
  const c = l.color;
  const base = Math.max(0.05, l.intensity);
  const mult = l.curve ? keyed(l.curve.map(([t, v]) => [t, Math.max(0, v) * base]), !!l.loop) : base;
  const life = job.persistent ? -1 : r4(l.curve_t ?? job.duration ?? ctx.effectDuration);
  stats.lights++; stats.nodes++;
  return new BasicNode([
    new NodeAttributes({ duration: life }),
    new ParticleAttributes({ duration: life, attachment: AttachMode.Parent }),
    new PeriodicEmitter({ interval: 1, perEmission: 1, totalEmissions: 1 }), new PointEmitterShape(InitialDirection.LocalNorth), new NoSpread(),
    new ParticleSpeed({ speed: 0, gravity: 0 }),  // every rendered particle node carries a movement action
    new PointLight({ diffuseColor: [c[0], c[1], c[2], 1], specularColor: [c[0], c[1], c[2], 1], radius: Math.max(0.1, l.range * k),
      diffuseMultiplier: mult, specularMultiplier: mult, fadeOutTime: 0.15, shadows: false }),
  ]);
}

function lineNode(n, job, ctx) {
  const l = n.line, k = job.scale, m = l.material;
  if (!m || m.skip || job.textures[m.tex] == null) { stats.skipped.push(`${n.name}: line material`); return []; }
  let length = job.beam ?? 0;
  if (!l.world && l.points.length >= 2) {
    const a = l.points[0], b = l.points[l.points.length - 1];
    length = Math.max(length, Math.hypot(b[0] - a[0], b[1] - a[1], b[2] - a[2]) * k);
  }
  if (length <= 0.01) length = 20;
  const grad = l.color?.length ? l.color : [[0, 1, 1, 1, 1], [1, 1, 1, 1, 1]];
  const avg = grad.reduce((a, g) => a.map((x, i) => x + g[i + 1] / grad.length), [0, 0, 0, 0]);
  const life = job.persistent ? -1 : r4(job.duration ?? ctx.effectDuration);
  stats.lines++; stats.nodes++;
  // A beam is one stationary particle drawn as a QuadLine (the stretched-particle action) along the muzzle dummy's
  // forward. Billboards laid along the axis (LocalYaw / LocalSouth) never rendered in
  // Nightreign (Boss Lab tests 2026-10-11).
  // Bullet tracers (RoR2 Tracer*: a textured streak tapering to nothing): the untextured QuadLine at the line's full
  // width read as "giant white blocky lines" (Clay Templar minigun, owner 2026-10-22) - a third of the width, fading out
  const tracer = /tracer/i.test(job.source ?? '');
  const look = job.laser ? laserLook(job, m, length, life) : {
    width: Math.max(0.01, l.width * k * (tracer ? 0.35 : 1)), color1: m.tint ?? [1, 1, 1, 1], color3: avg, rgbMultiplier: m.boost ?? 1,
    blendMode: blendOf(m), endColor: tracer ? [1, 1, 1, 0] : [1, 1, 1, 1] };
  const dbg = process.env.NBL_DEBUG_BEAM && job.laser;
  return [new BasicNode([
    // a QuadLine is centred on its particle: move the particle half a length along the carrier's forward so the line
    // starts at the muzzle (Boss Lab test 2026-10-11: unshifted, half the Golem's laser ran out behind it)
    // InitialDirection has no LocalSouth: undefined fell back to the emitter default and every line ran straight up
    // (Golem laser "off to the side", Voidling's beam a vertical pillar - 2026-10-22). Lines run along +Z, the dummy's
    // forward (Unity forward in the IR), centred half a length ahead so they start at the muzzle.
    new StaticNodeTransform({ offset: [0, 0, (process.env.NBL_BEAM_SIGN === '-' ? -1 : 1) * length / 2] }),
    new NodeAttributes({ duration: life }),
    new ParticleAttributes({ duration: life, attachment: AttachMode.Parent }),
    new PeriodicEmitter({ interval: 1, perEmission: 1, totalEmissions: 1 }),
    // a QuadLine trails behind its particle's motion: the particle "moves" backward so the line runs forward
    new PointEmitterShape(InitialDirection.LocalNorth), new NoSpread(),
    // QuadLine follows its particle's velocity: lines ride bullets (aim lines, tracers) and move slowly along the
    // carrier's facing
    new ParticleSpeed({ speed: 0.5, gravity: 0 }),
    new QuadLine({ blendMode: look.blendMode ?? BlendMode.Add, width: dbg ? 0.5 : look.width, length,
      color1: look.color1, color3: look.color3, startColor: [1, 1, 1, 1], endColor: look.endColor ?? [1, 1, 1, 1],
      rgbMultiplier: look.rgbMultiplier ?? 1 }),
  ])];
}

// Aiming laser (RoR2 Golem ChargeLaser.Update, measured in the reference lab): a solid line in the line renderer's
// runtime colour whose width ramps 0 -> max until 0.5 s before the shot, then strobes at 30 Hz. The width is twice the
// measured RoR2 width: RoR2's HDR bloom makes its 2 cm line read as 2-3 px, Nightreign blooms far less.
function laserLook(job, m, length, life) {
  const L = job.laser, c = L.color ?? [1, 0, 0, 1];
  const w = (L.width ?? 0.02) < 0.1 ? Math.max(0.02, (L.width ?? 0.02) * 2) : L.width;  // thin lines only
  const bright = (c[3] ?? 1) > 0.5;
  const props = { blendMode: BlendMode.Add, color1: [1, 1, 1, 1], color3: [c[0], c[1], c[2], c[3] ?? 1], rgbMultiplier: bright ? 6 : 1.5 };
  if (!L.grow) return { ...props, width: w };
  const t = life > 0 ? life : 3, ramp = Math.max(0.05, t - 0.5);
  const strobe = [];
  for (let x = ramp, on = 1; x < t; x += 1 / 30, on = 1 - on) strobe.push([x, [1, 1, 1, on]]);
  return { ...props, width: keyed([[0, 0.002], [ramp, w], [t, w]]), color1: keyed([[0, [1, 1, 1, 1]], [ramp, [1, 1, 1, 1]], ...strobe]) };
}

function trailNode(n, job, ctx) {
  const t = n.trail, k = job.scale, m = t.material;
  if (!m || m.skip || job.textures[m.tex] == null) { stats.skipped.push(`${n.name}: trail material`); return []; }
  const grad = t.color?.length ? t.color : [[0, 1, 1, 1, 1], [1, 1, 1, 1, 0]];
  const life = job.persistent ? -1 : r4(job.duration ?? ctx.effectDuration);
  stats.trails++; stats.nodes++;
  return [new BasicNode([
    new NodeAttributes({ duration: life }),
    new ParticleAttributes({ duration: life, attachment: AttachMode.Parent }),
    new PeriodicEmitter({ interval: 1, perEmission: 1, totalEmissions: 1 }), new PointEmitterShape(InitialDirection.LocalNorth), new NoSpread(),
    new ParticleSpeed({ speed: 0, gravity: 0 }),  // every rendered particle node carries a movement action
    used.add(job.textures[m.tex]) && new Tracer({ texture: job.textures[m.tex], blendMode: blendOf(m), width: Math.max(0.01, t.width * k), color1: m.tint ?? [1, 1, 1, 1],
      color3: [grad[0][1], grad[0][2], grad[0][3], grad[0][4]], rgbMultiplier: m.boost ?? 1, segmentInterval: 1 / 30,
      segmentDuration: Math.max(0.05, t.time), concurrentSegments: Math.min(200, Math.ceil(t.time * 30) + 2), fadeOutTime: Math.max(0.05, t.time),
      startFadeEndpoint: 0, endFadeEndpoint: 1 }),
  ])];
}

// A long cylinder along +Z (RoR2 beams: Voidling's spin beam, 14.7 x 250 m) is a QuadLine along that axis - the
// camera-facing strip every converted beam uses (billboards laid along an axis never rendered in Nightreign); as a
// flat sprite it was edge-on from most angles. Same construction as lineNode, placed over the cylinder's real span.
function beamMeshNode(n, job, ctx, b) {
  const k = job.scale, m = n.mesh.material;
  const length = (b[1][2] - Math.max(0, b[0][2])) * k, width = ((b[1][0] - b[0][0]) + (b[1][1] - b[0][1])) / 2 * k;
  const life = job.persistent ? -1 : r4(job.duration ?? ctx.effectDuration);
  const c = m.avg ?? [1, 1, 1, 1], tint = m.tint ?? [1, 1, 1, 1];
  stats.lines++; stats.nodes++;
  return [new BasicNode([
    new StaticNodeTransform({ offset: [0, 0, length / 2 + Math.max(0, b[0][2]) * k] }),
    new NodeAttributes({ duration: life }),
    new ParticleAttributes({ duration: life, attachment: AttachMode.Parent }),
    new PeriodicEmitter({ interval: 1, perEmission: 1, totalEmissions: 1 }),
    new PointEmitterShape(InitialDirection.LocalNorth), new NoSpread(),
    new ParticleSpeed({ speed: 0.5, gravity: 0 }),
    new QuadLine({ blendMode: blendOf(m), width: Math.max(0.05, width), length, color1: tint,
      color3: [c[0], c[1], c[2], 1], startColor: [1, 1, 1, 1], endColor: [1, 1, 1, 1], rgbMultiplier: m.boost ?? 1 }),
  ])];
}

function meshNode(n, job, ctx) {
  const mesh = n.mesh, k = job.scale, m = mesh.material;
  if (!m || m.skip || job.textures[m.tex] == null) return [];
  const b = mesh.bounds;
  if (b) {
    const e = [0, 1, 2].map(i => b[1][i] - b[0][i]);
    if (e[2] > 5 * Math.max(e[0], e[1]) && Math.min(e[0], e[1]) > 0.6 * Math.max(e[0], e[1]) && b[1][2] > 0) return beamMeshNode(n, job, ctx, b);
  }
  // the material's mesh bake decides (unity_fx: 'plane' = the mesh drawn along its thinnest axis); else the extent
  const s = mesh.size.map(x => x * k), big = Math.max(...s);
  const flat = m.mesh_shape ? m.mesh_shape === 'plane' : Math.min(...s) < big * 0.2, thin = s.indexOf(Math.min(...s));
  const life = job.persistent ? -1 : r4(job.duration ?? ctx.effectDuration);
  const sc = ctx.scaleCurve ? keyed(ctx.scaleCurve.keys.map(([t, v]) => [t, v * big])) : big;
  stats.nodes++;
  return [new BasicNode([
    new NodeAttributes({ duration: life }),
    new ParticleAttributes({ duration: life, attachment: AttachMode.Parent }),
    new PeriodicEmitter({ interval: 1, perEmission: 1, totalEmissions: 1 }), new PointEmitterShape(InitialDirection.LocalNorth), new NoSpread(),
    new ParticleSpeed({ speed: 0, gravity: 0 }),  // every rendered particle node carries a movement action
    used.add(job.textures[m.tex]) && new BillboardEx({ texture: job.textures[m.tex], blendMode: blendOf(m), width: sc, height: sc, color1: m.tint ?? [1, 1, 1, 1],
      rgbMultiplier: m.boost ?? 1, rotationX: flat && thin === 1 ? 90 : 0, rotationY: flat && thin === 0 ? 90 : 0,
      orientation: flat ? OrientationMode.LocalSouth : OrientationMode.CameraPlane, depthBlend: true }),
  ])];
}

function convertNode(n, job, ctx) {
  if (n.active === false) return [];
  const inner = { ...ctx, scaleCurve: n.scale_curve ?? ctx.scaleCurve, alphaCurve: n.alpha_curve ?? ctx.alphaCurve };
  const children = [];
  if (n.particles) children.push(...particleNodes(n, job, inner));
  if (n.light) children.push(lightNode(n, job, inner));
  if (n.line) children.push(...lineNode(n, job, inner));
  if (n.trail) children.push(...trailNode(n, job, inner));
  if (n.mesh) children.push(...meshNode(n, job, inner));
  for (const c of n.children ?? []) children.push(...convertNode(c, job, inner));
  if (!children.length) return [];
  const life = job.persistent ? -1 : r4((job.duration ?? ctx.effectDuration) + ctx.tail);
  stats.nodes++;
  return [new BasicNode([new StaticNodeTransform({ offset: n.pos.map(x => x * job.scale), rotation: n.euler }), new NodeAttributes({ duration: life })], children)];
}

function longestLife(n) {
  let best = 0;
  if (n.particles) best = Math.max(best, range(n.particles.lifetime)[1] / (n.particles.speed_scale || 1));
  for (const c of n.children ?? []) best = Math.max(best, longestLife(c));
  return best;
}

// Area telegraph (no RoR2 prefab: the user asked to see where a big blast will land, 2026-10-12): a ring of glowing
// camera-facing dots on the ground at the blast radius plus a sparse fill, brightening toward the blast. Carried by a
// harmless bullet that stays at the attacker's feet (Bullet FollowType 2) for the wind-up.
function ringNodes(job) {
  const R = Math.max(1, job.ring.radius), life = r4(Math.max(0.2, job.ring.duration));
  const c = job.ring.color ?? [1, 0.25, 0.15, 1];
  const tex = job.textures[job.ring.tex];
  used.add(tex);
  const dot = (n, size, inside, alpha) => new BasicNode([
    new StaticNodeTransform({ offset: [0, 0.2, 0] }),
    new NodeAttributes({ duration: life }),
    new ParticleAttributes({ duration: life, attachment: AttachMode.Parent }),
    new PeriodicEmitter({ interval: 1, perEmission: n, totalEmissions: 1, maxConcurrent: n }),
    new CylinderEmitterShape({ radius: R, height: 0, direction: InitialDirection.Up, emitInside: inside }), new NoSpread(),
    new ParticleSpeed({ speed: 0, gravity: 0 }),
    new BillboardEx({ texture: tex, blendMode: BlendMode.Add, width: size, height: size, color1: [1, 1, 1, 1],
      color2: keyed([[0, [1, 1, 1, alpha * 0.35]], [life * 0.7, [1, 1, 1, alpha * 0.7]], [life, [1, 1, 1, alpha]]]),
      color3: c, rgbMultiplier: 3, orientation: OrientationMode.CameraPlane, depthBlend: false }),
  ]);
  stats.particles += 2; stats.nodes += 3;
  const ring = Math.min(1500, Math.ceil(2 * Math.PI * R / 0.45));
  return [new BasicNode([new NodeAttributes({ duration: life })],
    [dot(ring, 0.7, false, 1), dot(Math.min(600, Math.ceil(R * R * 0.25)), 0.5, true, 0.35)])];
}

// ---------------------------------------------------------------------------------------------- jobs
const jobs = JSON.parse(await fs.readFile(jobsPath, 'utf8')).jobs;
const report = [];
for (const job of jobs) {
  if (job.ring) {
    used.clear();
    const fxr = new FXR(job.id, r4(job.ring.duration + 0.1), ringNodes(job));
    fxr.root.termination = new FadeTermination(0.15);
    const bytes = fxr.toArrayBuffer(Game.Nightreign);
    await fs.mkdir(path.dirname(job.out), { recursive: true });
    await fs.writeFile(job.out, Buffer.from(bytes));
    stats.effects++;
    report.push({ id: job.id, name: 'telegraph', status: 'ok', bytes: bytes.byteLength, duration: job.ring.duration, particles: 2, lights: 0,
      lines: 0, trails: 0, skipped: [], textures: [...used].sort((a, b) => a - b) });
    continue;
  }
  const ir = job.ir;
  const tail = longestLife(ir.nodes[0]);
  const effectDuration = job.duration ?? ir.duration ?? 1;
  const ctx = { effectDuration, tail, scaleCurve: null, alphaCurve: null };
  const before = { ...stats, skipped: stats.skipped.length };
  used.clear();
  const nodes = ir.nodes.flatMap(n => convertNode(n, job, ctx));
  if (!nodes.length) { report.push({ id: job.id, name: ir.name, status: 'empty' }); continue; }
  // Persistent effects (projectile ghosts, body fire) end when their owner ends them (external value 0 -> 1: the bullet
  // dies, the TAE event ends) and fade out over 0.15 s. They were built without that state and never ended: every
  // projectile visual stayed in the air forever after its bullet was gone (2026-10-12 test).
  const fxr = job.persistent ? new FXR(job.id, true, nodes) : new FXR(job.id, r4(effectDuration + tail + 0.1), nodes);
  if (job.persistent) fxr.root.termination = new FadeTermination(0.15);
  const bytes = fxr.toArrayBuffer(Game.Nightreign);
  const check = FXR.read(bytes, Game.Nightreign, { round: false });
  if (check.id !== job.id) throw Error(`FXR ${job.id}: identity changed on readback`);
  const again = check.toArrayBuffer(Game.Nightreign);
  if (!Buffer.from(bytes).equals(Buffer.from(again))) throw Error(`FXR ${job.id}: binary roundtrip unstable`);
  await fs.mkdir(path.dirname(job.out), { recursive: true });
  await fs.writeFile(job.out, Buffer.from(bytes));
  const textures = [...used].sort((a, b) => a - b);
  stats.effects++;
  report.push({ id: job.id, name: ir.name, status: 'ok', bytes: bytes.byteLength, duration: job.persistent ? -1 : r4(effectDuration + tail),
    particles: stats.particles - before.particles, lights: stats.lights - before.lights, lines: stats.lines - before.lines, trails: stats.trails - before.trails,
    skipped: stats.skipped.slice(before.skipped), textures });
}
await fs.writeFile(reportPath, JSON.stringify({ stats: { ...stats, skipped: stats.skipped.length }, effects: report }, null, 1));
console.log(`FXR: ${stats.effects} effects, ${stats.particles} particle systems, ${stats.lights} lights, ${stats.lines} beams, ${stats.trails} trails, ${stats.noise ?? 0} noise, ${stats.trailStreaks ?? 0} particle-trail streaks; ${stats.skipped.length} parts skipped`);
