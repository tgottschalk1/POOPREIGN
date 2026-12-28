// Shuriken ParticleSystem subset: main/emission/shape/velocity/force/limit/
// colour/size/rotation-over-lifetime and texture-sheet animation, which covers
// the effects used by the six Hollow Knight boss scenes.
#include "hk/hk_particles.hpp"

namespace nbl::hk {

namespace {
float JF(const json& d, const char* k, float def = 0) {
    if (!d.is_object()) return def;
    auto it = d.find(k);
    if (it == d.end()) return def;
    if (it->is_number()) return it->get<float>();
    if (it->is_boolean()) return it->get<bool>() ? 1.f : 0.f;
    if (it->is_object() && it->contains("value")) return JF(*it, "value", def);
    return def;
}
bool JB(const json& d, const char* k, bool def = false) { return JF(d, k, def ? 1.f : 0.f) != 0; }
Color JC(const json& c) { return {JF(c, "r", 1), JF(c, "g", 1), JF(c, "b", 1), JF(c, "a", 1)}; }

std::vector<std::pair<float, float>> Keys(const json& curve) {
    std::vector<std::pair<float, float>> out;
    if (!curve.is_object()) return out;
    for (const auto& k : JRefArray(curve, "m_Curve")) out.push_back({JF(k, "time"), JF(k, "value")});
    return out;
}
float EvalKeys(const std::vector<std::pair<float, float>>& keys, float t) {
    if (keys.empty()) return 1;
    if (t <= keys.front().first) return keys.front().second;
    for (size_t i = 0; i + 1 < keys.size(); i++)
        if (t <= keys[i + 1].first) {
            const float span = keys[i + 1].first - keys[i].first;
            const float u = span > 0 ? (t - keys[i].first) / span : 0;
            return Lerp(keys[i].second, keys[i + 1].second, u);
        }
    return keys.back().second;
}
MinMaxCurve ReadCurve(const json& j, float def = 0) {
    MinMaxCurve c;
    c.scalar = def;
    if (!j.is_object()) return c;
    c.mode = int(JF(j, "minMaxState"));
    c.scalar = JF(j, "scalar", def);
    c.minScalar = JF(j, "minScalar");
    c.maxKeys = Keys(JRefNull(j, "maxCurve"));
    c.minKeys = Keys(JRefNull(j, "minCurve"));
    return c;
}
std::vector<std::pair<float, Color>> GradientKeys(const json& g) {
    std::vector<std::pair<float, Color>> out;
    if (!g.is_object()) return out;
    const int nc = int(JF(g, "m_NumColorKeys", 2)), na = int(JF(g, "m_NumAlphaKeys", 2));
    // Colour and alpha keys are stored separately; merge into RGBA samples.
    std::vector<std::pair<float, Color>> colors, alphas;
    for (int i = 0; i < nc && i < 8; i++) {
        const Color c = JC(g["key" + std::to_string(i)]);
        colors.push_back({JF(g, ("ctime" + std::to_string(i)).c_str()) / 65535.f, c});
    }
    for (int i = 0; i < na && i < 8; i++) {
        const Color c = JC(g["key" + std::to_string(i)]);
        alphas.push_back({JF(g, ("atime" + std::to_string(i)).c_str()) / 65535.f, Color{0, 0, 0, c.a}});
    }
    auto sample = [](const std::vector<std::pair<float, Color>>& k, float t, bool alpha) {
        if (k.empty()) return 1.f;
        auto get = [&](const Color& c) { return alpha ? c.a : 0.f; };
        if (t <= k.front().first) return get(k.front().second);
        for (size_t i = 0; i + 1 < k.size(); i++)
            if (t <= k[i + 1].first) {
                const float s = k[i + 1].first - k[i].first;
                const float u = s > 0 ? (t - k[i].first) / s : 0;
                return Lerp(get(k[i].second), get(k[i + 1].second), u);
            }
        return get(k.back().second);
    };
    auto sampleC = [](const std::vector<std::pair<float, Color>>& k, float t) {
        if (k.empty()) return Color{};
        if (t <= k.front().first) return k.front().second;
        for (size_t i = 0; i + 1 < k.size(); i++)
            if (t <= k[i + 1].first) {
                const float s = k[i + 1].first - k[i].first;
                const float u = s > 0 ? (t - k[i].first) / s : 0;
                const Color a = k[i].second, b = k[i + 1].second;
                return Color{Lerp(a.r, b.r, u), Lerp(a.g, b.g, u), Lerp(a.b, b.b, u), 1};
            }
        return k.back().second;
    };
    for (int i = 0; i <= 16; i++) {
        const float t = float(i) / 16.f;
        Color c = sampleC(colors, t);
        c.a = sample(alphas, t, true);
        out.push_back({t, c});
    }
    return out;
}
MinMaxGradient ReadGradient(const json& j) {
    MinMaxGradient g;
    if (!j.is_object()) return g;
    g.mode = int(JF(j, "minMaxState"));
    g.minColor = JC(JRefObject(j, "minColor"));
    g.maxColor = JC(JRefObject(j, "maxColor"));
    g.maxKeys = GradientKeys(JRefNull(j, "maxGradient"));
    g.minKeys = GradientKeys(JRefNull(j, "minGradient"));
    return g;
}
Color EvalGradient(const std::vector<std::pair<float, Color>>& k, float t) {
    if (k.empty()) return {};
    const float f = std::clamp(t, 0.f, 1.f) * float(k.size() - 1);
    const size_t i = std::min(size_t(f), k.size() - 1), j = std::min(i + 1, k.size() - 1);
    const float u = f - float(i);
    const Color a = k[i].second, b = k[j].second;
    return {Lerp(a.r, b.r, u), Lerp(a.g, b.g, u), Lerp(a.b, b.b, u), Lerp(a.a, b.a, u)};
}
}  // namespace

float MinMaxCurve::Evaluate(float t, float lerp) const {
    switch (mode) {
        case 0: return scalar;
        case 1: return scalar * EvalKeys(maxKeys, t);
        case 2: return scalar * Lerp(EvalKeys(minKeys, t), EvalKeys(maxKeys, t), lerp);
        case 3: return Lerp(minScalar, scalar, lerp);
        default: return scalar;
    }
}
Color MinMaxGradient::Evaluate(float t, float lerp) const {
    switch (mode) {
        case 0: return maxColor;
        case 1: return EvalGradient(maxKeys, t);
        case 2: {
            return {Lerp(minColor.r, maxColor.r, lerp), Lerp(minColor.g, maxColor.g, lerp), Lerp(minColor.b, maxColor.b, lerp), Lerp(minColor.a, maxColor.a, lerp)};
        }
        case 3: {
            const Color a = EvalGradient(minKeys, t), b = EvalGradient(maxKeys, t);
            return {Lerp(a.r, b.r, lerp), Lerp(a.g, b.g, lerp), Lerp(a.b, b.b, lerp), Lerp(a.a, b.a, lerp)};
        }
        case 4: return EvalGradient(maxKeys, lerp);
        default: return maxColor;
    }
}

void ParticleSystemC::Load(const json& d, const json* renderer, World& w) {
    duration = JF(d, "lengthInSec", 5);
    simulationSpeed = JF(d, "simulationSpeed", 1);
    looping = JB(d, "looping", true);
    prewarm = JB(d, "prewarm");
    playOnAwake = JB(d, "playOnAwake", true);
    worldSpace = int(JF(d, "moveWithTransform")) == 1;
    scalingMode = int(JF(d, "scalingMode", 1));
    startDelay = ReadCurve(JRefNull(d, "startDelay"));
    const json& im = JRefObject(d, "InitialModule");
    startLifetime = ReadCurve(JRefNull(im, "startLifetime"), 5);
    startSpeed = ReadCurve(JRefNull(im, "startSpeed"), 5);
    startSize = ReadCurve(JRefNull(im, "startSize"), 1);
    size3D = JB(im, "size3D");
    startSizeY = ReadCurve(JRefNull(im, "startSizeY"), 1);
    startSizeZ = ReadCurve(JRefNull(im, "startSizeZ"), 1);
    startRotation = ReadCurve(JRefNull(im, "startRotation"));
    rotation3D = JB(im, "rotation3D");
    startRotationX = ReadCurve(JRefNull(im, "startRotationX"));
    startRotationY = ReadCurve(JRefNull(im, "startRotationY"));
    gravityModifier = ReadCurve(JRefNull(im, "gravityModifier"));
    startColor = ReadGradient(JRefNull(im, "startColor"));
    maxParticles = int(JF(im, "maxNumParticles", 1000));
    const json& em = JRefObject(d, "EmissionModule");
    emissionEnabled = JB(em, "enabled", true);
    rateOverTime = ReadCurve(JRefNull(em, "rateOverTime"), 10);
    rateOverDistance = ReadCurve(JRefNull(em, "rateOverDistance"));
    for (const auto& b : JRefArray(em, "m_Bursts")) {
        const MinMaxCurve count = ReadCurve(JRefNull(b, "countCurve"));
        bursts.push_back({JF(b, "time"), int(count.mode == 3 ? count.minScalar : count.scalar), int(count.scalar), std::max(1, int(JF(b, "cycleCount", 1))), JF(b, "repeatInterval", .01f)});
    }
    const json& sm = JRefObject(d, "ShapeModule");
    shapeEnabled = JB(sm, "enabled");
    shapeType = int(JF(sm, "type"));
    // HK serializes mesh emitters as ShapeModule.type=6. The Blizzard
    // emitter uses Unity's actual Plane mesh, rotated into the arena view.
    if (shapeType == 6 && sm.contains("m_Mesh")) {
        const auto id = w.ResolveAsset(sm["m_Mesh"]);
        const auto& meshes = JRefObject(w.data, "meshes");
        const auto mesh = meshes.find(id);
        if (mesh != meshes.end() && mesh->is_object()) {
            for (const auto& p : mesh->at("vertices")) shapeVertices.push_back({p[0],p[1],p[2]});
            for (const auto& n : mesh->at("normals")) shapeNormals.push_back({n[0],n[1],n[2]});
            float area = 0;
            for (const auto& t : mesh->at("triangles")) {
                const std::array<int,3> indices{t[0],t[1],t[2]};
                const Vec3 a=shapeVertices[indices[1]]-shapeVertices[indices[0]], b=shapeVertices[indices[2]]-shapeVertices[indices[0]];
                const Vec3 cross{a.y*b.z-a.z*b.y,a.z*b.x-a.x*b.z,a.x*b.y-a.y*b.x};
                area += cross.Length()*.5f;
                shapeTriangles.push_back(indices);
                shapeAreas.push_back(area);
            }
        }
    }
    shapeRadius = JF(sm, "radius", 1);
    shapeAngle = JF(sm, "angle", 25);
    shapeArc = JF(sm, "arc", 360);
    radiusThickness = JF(sm, "radiusThickness", 1);
    if (sm.contains("m_Scale")) shapeScale = {JF(sm["m_Scale"], "x", 1), JF(sm["m_Scale"], "y", 1), JF(sm["m_Scale"], "z", 1)};
    if (sm.contains("m_Position")) shapePosition = {JF(sm["m_Position"], "x"), JF(sm["m_Position"], "y"), JF(sm["m_Position"], "z")};
    if (sm.contains("m_Rotation")) shapeRotation = {JF(sm["m_Rotation"], "x"), JF(sm["m_Rotation"], "y"), JF(sm["m_Rotation"], "z")};
    randomDirection = JF(sm, "randomDirectionAmount") > 0;
    const json& vm = JRefObject(d, "VelocityModule");
    velocityEnabled = JB(vm, "enabled");
    velX = ReadCurve(JRefNull(vm, "x"));
    velY = ReadCurve(JRefNull(vm, "y"));
    velZ = ReadCurve(JRefNull(vm, "z"));
    velWorld = JB(vm, "inWorldSpace");
    const json& lm = JRefObject(d, "ClampVelocityModule");
    limitEnabled = JB(lm, "enabled");
    limitMagnitude = ReadCurve(JRefNull(lm, "magnitude"), 1);
    dampen = JF(lm, "dampen");
    const json& colm = JRefObject(d, "CollisionModule");
    collideWorld = JB(colm, "enabled") && int(JF(colm, "type")) == 1;
    collisionBounce = ReadCurve(JRefNull(colm, "m_Bounce"), 1);
    collisionDampen = ReadCurve(JRefNull(colm, "m_Dampen"));
    collisionLifetimeLoss = ReadCurve(JRefNull(colm, "m_EnergyLossOnCollision"));
    const json& fm = JRefObject(d, "ForceModule");
    forceEnabled = JB(fm, "enabled");
    forceX = ReadCurve(JRefNull(fm, "x"));
    forceY = ReadCurve(JRefNull(fm, "y"));
    forceZ = ReadCurve(JRefNull(fm, "z"));
    const json& cm = JRefObject(d, "ColorModule");
    colorEnabled = JB(cm, "enabled");
    colorOverLifetime = ReadGradient(JRefNull(cm, "gradient"));
    const json& zm = JRefObject(d, "SizeModule");
    sizeEnabled = JB(zm, "enabled");
    sizeOverLifetime = ReadCurve(JRefNull(zm, "curve"), 1);
    const json& rm = JRefObject(d, "RotationModule");
    rotationEnabled = JB(rm, "enabled");
    rotationOverLifetime = ReadCurve(JRefNull(rm, "curve"));
    rotationSeparate = JB(rm, "separateAxes");
    rotationX = ReadCurve(JRefNull(rm, "x"));
    rotationY = ReadCurve(JRefNull(rm, "y"));
    const json& um = JRefObject(d, "UVModule");
    sheetEnabled = JB(um, "enabled");
    tilesX = std::max(1, int(JF(um, "tilesX", 1)));
    tilesY = std::max(1, int(JF(um, "tilesY", 1)));
    sheetAnimation = int(JF(um, "animationType"));
    sheetRow = int(JF(um, "rowIndex"));
    sheetCycles = std::max(1, int(JF(um, "cycles", 1)));
    frameOverTime = ReadCurve(JRefNull(um, "frameOverTime"), 1);
    startFrame = ReadCurve(JRefNull(um, "startFrame"));
    const json& nm = JRefObject(d, "NoiseModule");
    noiseEnabled = JB(nm, "enabled");
    noiseStrength = ReadCurve(JRefNull(nm, "strength"), 1).scalar;
    noiseFrequency = JF(nm, "frequency", .5f);
    if (renderer) {
        rendererEnabled = renderer->value("enabled", true);
        renderMode = renderer->value("render_mode", 0);
        sortingLayer = renderer->value("sorting_layer", 0);
        sortingOrder = renderer->value("sorting_order", 0);
        lengthScale = renderer->value("length_scale", 2.f);
        velocityScale = renderer->value("velocity_scale", 0.f);
        maxParticleSize = renderer->value("max_particle_size", .5f);
        if (const auto pv = renderer->find("pivot"); pv != renderer->end() && pv->is_array() && pv->size() >= 3)
            pivot = {(*pv)[0].get<float>(), (*pv)[1].get<float>(), (*pv)[2].get<float>()};
        alignment = renderer->value("alignment", 0);
        if (renderMode == 4 && renderer->contains("mesh") && (*renderer)["mesh"].is_string()) {
            const json& meshes = w.data.contains("meshes") ? w.data["meshes"] : json::object();
            if (const auto it = meshes.find((*renderer)["mesh"].get<std::string>()); it != meshes.end() && it->is_object()) {
                for (const auto& v : it->value("vertices", json::array())) meshVertices.push_back({v[0].get<float>(), v[1].get<float>(), v[2].get<float>()});
                for (const auto& u : it->value("uvs", json::array())) meshUvs.push_back({u[0].get<float>(), u[1].get<float>()});
                for (const auto& t : it->value("triangles", json::array())) for (int k = 0; k < 3; k++) meshIndices.push_back(t[k].get<int>());
            }
        }
        for (const auto& m : renderer->value("materials", json::array())) {
            MaterialInst inst;
            if (m.is_string()) if (auto it = w.materials.find(m.get<std::string>()); it != w.materials.end()) {
                inst.def = &it->second;
                inst.colors = it->second.colors;
                inst.floats = it->second.floats;
            }
            materials.push_back(std::move(inst));
        }
    }
}

void ParticleSystemC::OnEnable() {
    if (playOnAwake) Play();
}
void ParticleSystemC::OnDisable() {
    playing = false;
    emitting = false;
    particles.clear();
}
void ParticleSystemC::Play() {
    playing = true;
    emitting = true;
    time = 0;
    emitAccumulator = 0;
    burstFired.assign(bursts.size(), 0);
    delayLeft = startDelay.Evaluate(0, go->world->Random01());
    lastPosition = go->Position();
    // Children play with their parent system.
    for (GameObject* c : go->children)
        if (auto* p = c->Get<ParticleSystemC>(); p && c->ActiveInHierarchy()) p->Play();
    if (prewarm && looping) Simulate(duration);
}
void ParticleSystemC::Stop(bool clear) {
    playing = false;
    emitting = false;
    if (clear) particles.clear();
    for (GameObject* c : go->children)
        if (auto* p = c->Get<ParticleSystemC>()) p->Stop(clear);
}
void ParticleSystemC::Emit(int count) {
    for (int i = 0; i < count && int(particles.size()) < maxParticles; i++) EmitOne();
}

void ParticleSystemC::EmitOne() {
    World& w = *go->world;
    Particle p;
    const float t = duration > 0 ? std::fmod(time, duration) / duration : 0;
    p.random = w.Random01();
    p.lifetime = std::max(.01f, startLifetime.Evaluate(t, w.Random01()));
    p.size = startSize.Evaluate(t, w.Random01());
    if (size3D && std::abs(p.size) > 1e-6f) {
        p.ratioY = startSizeY.Evaluate(t, w.Random01()) / p.size;
        p.ratioZ = startSizeZ.Evaluate(t, w.Random01()) / p.size;
    }
    p.rotation = startRotation.Evaluate(t, w.Random01()) * kRad2Deg;
    if (rotation3D) {
        p.rotX = startRotationX.Evaluate(t, w.Random01()) * kRad2Deg;
        p.rotY = startRotationY.Evaluate(t, w.Random01()) * kRad2Deg;
    }
    p.color = startColor.Evaluate(t, w.Random01());
    const float speed = startSpeed.Evaluate(t, w.Random01());
    // Shape: direction and position in the emitter's local space.
    Vec3 pos{}, dir{0, 0, 1};
    if (shapeEnabled) {
        const float r = shapeRadius * (radiusThickness >= 1 ? std::sqrt(w.Random01()) : Lerp(1 - radiusThickness, 1.f, w.Random01()));
        switch (shapeType) {
            case 0: case 1: case 2: case 3: {  // sphere / hemisphere
                const float a = w.RandomRange(0.f, 2 * kPi), z = w.RandomRange(shapeType >= 2 ? 0.f : -1.f, 1.f);
                const float s = std::sqrt(std::max(0.f, 1 - z * z));
                dir = {s * std::cos(a), s * std::sin(a), z};
                pos = dir * r;
                break;
            }
            case 4: case 7: case 8: case 9: {  // cone (opens along +Z)
                const float a = w.RandomRange(0.f, 2 * kPi);
                const float rr = r * std::sqrt(w.Random01());
                const Vec3 base{std::cos(a) * rr, std::sin(a) * rr, 0};
                const float spread = std::tan(shapeAngle * kDeg2Rad) * (shapeRadius > 0 ? rr / shapeRadius : 1);
                dir = Vec3{base.x / std::max(1e-4f, rr) * spread, base.y / std::max(1e-4f, rr) * spread, 1};
                const float l = dir.Length();
                dir = dir * (1 / l);
                pos = base;
                break;
            }
            case 6: {  // mesh: sample triangles by their real source area
                if (shapeTriangles.empty() || shapeAreas.back() <= 0) break;
                const float pick=w.Random01()*shapeAreas.back();
                const size_t i=std::min(size_t(std::lower_bound(shapeAreas.begin(),shapeAreas.end(),pick)-shapeAreas.begin()),shapeTriangles.size()-1);
                const auto t=shapeTriangles[i];
                const float u=std::sqrt(w.Random01()), v=w.Random01();
                const float a=1-u, b=u*(1-v), c=u*v;
                pos=shapeVertices[t[0]]*a+shapeVertices[t[1]]*b+shapeVertices[t[2]]*c;
                if (shapeNormals.size()==shapeVertices.size()) dir=shapeNormals[t[0]]*a+shapeNormals[t[1]]*b+shapeNormals[t[2]]*c;
                break;
            }
            case 5: case 15: case 16: {  // box
                pos = {w.RandomRange(-.5f, .5f), w.RandomRange(-.5f, .5f), w.RandomRange(-.5f, .5f)};
                dir = {0, 0, 1};
                break;
            }
            case 10: case 11: {  // circle / circle edge (XY plane)
                const float a = w.RandomRange(0.f, shapeArc * kDeg2Rad);
                const float rr = shapeType == 11 ? shapeRadius : r;
                dir = {std::cos(a), std::sin(a), 0};
                pos = dir * rr;
                break;
            }
            case 12: {  // single-sided edge along X
                pos = {w.RandomRange(-shapeRadius, shapeRadius), 0, 0};
                dir = {0, 1, 0};
                break;
            }
            case 17: {  // donut
                const float a = w.RandomRange(0.f, 2 * kPi);
                dir = {std::cos(a), std::sin(a), 0};
                pos = dir * shapeRadius;
                break;
            }
            default: break;
        }
        pos = {pos.x * shapeScale.x, pos.y * shapeScale.y, pos.z * shapeScale.z};
        const Quat sr = Quat::Euler(shapeRotation);
        pos = sr.Rotate(pos) + shapePosition;
        dir = sr.Rotate(dir);
        if (randomDirection) {
            const float a = w.RandomRange(0.f, 2 * kPi), z = w.RandomRange(-1.f, 1.f), s = std::sqrt(1 - z * z);
            dir = {s * std::cos(a), s * std::sin(a), z};
        }
    }
    p.velocity = dir * speed;
    if (worldSpace) {
        const Affine m = go->LocalToWorld();
        p.position = m.Point(pos);
        p.velocity = go->Rotation().Rotate(p.velocity);
    } else {
        p.position = pos;
    }
    if (sheetEnabled) p.frame = int(startFrame.Evaluate(0, w.Random01()));
    if (sheetEnabled && sheetAnimation == 1) p.frame = w.RandomRange(0, tilesY);  // random row selection
    particles.push_back(p);
}

void ParticleSystemC::Simulate(float dt) {
    World& w = *go->world;
    dt *= simulationSpeed;
    if (dt <= 0) return;
    if (delayLeft > 0) {
        delayLeft -= dt;
        if (delayLeft > 0) return;
    }
    if (emitting) {
        const float before = time;
        time += dt;
        const float t = duration > 0 ? std::fmod(time, duration) / duration : 0;
        if (emissionEnabled) {
            const float rate = rateOverride >= 0 ? rateOverride : rateOverTime.Evaluate(t, w.Random01());
            emitAccumulator += rate * dt;
            while (emitAccumulator >= 1) { Emit(1); emitAccumulator -= 1; }
            if (rateOverDistance.scalar > 0 && worldSpace) {
                const float moved = (go->Position() - lastPosition).Length();
                const int n = int(moved * rateOverDistance.scalar);
                Emit(n);
            }
            for (size_t i = 0; i < bursts.size(); i++) {
                const Burst& b = bursts[i];
                const float cycleTime = duration > 0 && looping ? std::fmod(time, duration) : time;
                const float prev = duration > 0 && looping ? std::fmod(before, duration) : before;
                const bool wrapped = cycleTime < prev;
                if (wrapped) burstFired[i] = 0;
                while (burstFired[i] < b.cycles && cycleTime >= b.time + b.interval * float(burstFired[i])) {
                    Emit(w.RandomRange(b.minCount, b.maxCount + 1));
                    burstFired[i]++;
                }
            }
        }
        if (!looping && time >= duration) emitting = false, playing = false;
    }
    lastPosition = go->Position();
    const float gravity = w.particleGravity;
    const bool collide = collideWorld && hasFloor;
    const Affine toWorld = collide && !worldSpace ? go->LocalToWorld() : Affine{};
    const Affine toLocal = collide && !worldSpace ? toWorld.Inverse() : Affine{};
    for (auto& p : particles) {
        p.age += dt;
        const float life = Clamp01(p.age / p.lifetime);
        p.velocity.y += gravity * gravityModifier.Evaluate(life, p.random) * dt;
        if (forceEnabled) p.velocity += Vec3{forceX.Evaluate(life, p.random), forceY.Evaluate(life, p.random), forceZ.Evaluate(life, p.random)} * dt;
        Vec3 extra{};
        if (velocityEnabled) extra = {velX.Evaluate(life, p.random), velY.Evaluate(life, p.random), velZ.Evaluate(life, p.random)};
        if (limitEnabled) {
            const float lim = limitMagnitude.Evaluate(life, p.random), sp = p.velocity.Length();
            if (sp > lim && sp > 0) p.velocity = p.velocity * (1 - dampen * (1 - lim / sp));
        }
        p.position += (p.velocity + extra) * dt;
        if (collide) {  // Unity CollisionModule against the floor plane: bounce keeps that much normal speed, dampen
            Vec3 wp = worldSpace ? p.position : toWorld.Point(p.position);  // takes speed, lifetime loss ages it
            if (wp.y < floorY) {
                Vec3 wv = worldSpace ? p.velocity : toWorld.Vector(p.velocity);
                wp.y = floorY;
                if (wv.y < 0) {
                    wv.y = -wv.y * collisionBounce.Evaluate(life, p.random);
                    wv = wv * (1 - collisionDampen.Evaluate(life, p.random));
                    p.age += collisionLifetimeLoss.Evaluate(life, p.random) * p.lifetime;
                }
                p.position = worldSpace ? wp : toLocal.Point(wp);
                p.velocity = worldSpace ? wv : toLocal.Vector(wv);
            }
        }
        if (rotationEnabled) {
            p.rotation += rotationOverLifetime.Evaluate(life, p.random) * kRad2Deg * dt;
            if (rotationSeparate) {
                p.rotX += rotationX.Evaluate(life, p.random) * kRad2Deg * dt;
                p.rotY += rotationY.Evaluate(life, p.random) * kRad2Deg * dt;
            }
        }
    }
    std::erase_if(particles, [](const Particle& p) { return p.age >= p.lifetime; });
}

void ParticleSystemC::Update() { Simulate(go->world->deltaTime); }

}  // namespace nbl::hk
