// Offline Hollow Knight runtime simulator: runs an exported world headless and
// reports FSM flow, unsupported actions, hero damage and draw-list snapshots.
//
//   HkSim.exe <world.json> [--seconds N] [--hit-every S] [--damage D] [--hero X Y]
//             [--entry CENTER FLOOR HALF_WIDTH] [--trace <fsm-owner-name>]
//             [--frames <dir> --frame-every S] [--seed N]
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <format>
#include <algorithm>
#include <chrono>
#include <cstdio>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <map>
#include <set>

#include "hk/hk_behaviours.hpp"
#include "hk/hk_fsm.hpp"
#include "hk/hk_render.hpp"
#include "hk_sampler.hpp"
#undef DrawText
#undef GetObject

using namespace nbl::hk;

namespace {
struct SimHost : Host {
    World* world = nullptr;
    int nextHandle = 1;
    std::map<int, double> sources;  // handle -> end time
    std::map<std::string, int> sounds;
    std::vector<std::string> damageLog;
    int heroDamage = 0;
    void Log(const std::string& t) override { std::cout << t << "\n"; }
    double Now() const { return world ? world->realtime : 0; }
    double Length(const std::string& id) const {
        if (!world) return 1;
        auto it = world->audio.find(id);
        return it != world->audio.end() && it->second.length > 0 ? it->second.length : 1;
    }
    void PlayOneShot(const std::string& id, float, float, Vec3) override { sounds[id]++; }
    int PlaySource(const std::string& id, float, float pitch, bool loop, Vec3) override {
        sounds[id]++;
        const int h = nextHandle++;
        sources[h] = loop ? 1e30 : Now() + Length(id) / std::max(.1f, pitch);
        return h;
    }
    void StopSource(int h) override { sources.erase(h); }
    bool SourcePlaying(int h) override { auto it = sources.find(h); return it != sources.end() && it->second > Now(); }
    void SetSourceVolume(int, float) override {}
    void SetSourcePitch(int, float) override {}
    void ApplyMusicCue(const std::string& cue, float, bool) override { std::cout << "[music] cue " << cue << "\n"; }
    void CameraShake(const std::string&, float, float) override {}
    void HeroDamaged(GameObject* src, int damage, int hazard, Vec2) override {
        heroDamage += damage;
        damageLog.push_back((src ? src->name : std::string("?")) + " x" + std::to_string(damage) + " hazard " + std::to_string(hazard));
    }
    void BossSceneEnded() override { std::cout << "[scene] boss scene ended\n"; }
};

std::string Path(const GameObject* g) {
    std::string p = g->name;
    for (const GameObject* q = g->parent; q; q = q->parent) p = q->name + "/" + p;
    return p;
}
}  // namespace

int main(int argc, char** argv) {
    if(argc==2 && std::string(argv[1])=="--list-actions") {
        std::set<std::string> names;
        for(const auto& [name,factory]:ActionRegistry())names.insert(name);
        for(const auto& name:names)std::cout<<name<<"\n";
        return 0;
    }
    if (argc == 2 && std::string(argv[1]) == "--verify-contact-lifecycle") {
        // Regression: a projectile's TriggerEnter can remove its damage and
        // recycle it before the bridge's post-physics overlap query runs.
        for (bool projectile : {false,true}) {
            SimHost host;
            World w(&host);
            host.world=&w;
            w.collisionMatrix.fill(~0u);
            w.CreateKnight()->SetPosition({0,World::KnightFeetOffset,0});
            auto owned=std::make_unique<GameObject>();
            auto* g=owned.get();
            g->world=&w;g->uid=100;g->name=projectile?"Firebat hurter":"Hammer hitter";g->layer=22;
            g->localPosition={0,.7f,0};
            auto col=std::make_unique<Collider2D>();col->go=g;col->isTrigger=true;col->size={1,1};
            auto* collider=col.get();g->components.push_back(std::move(col));
            auto damage=std::make_unique<DamageHero>();damage->go=g;damage->damageDealt=2;
            auto* dh=damage.get();g->components.push_back(std::move(damage));
            w.objects.push_back(std::move(owned));
            w.ActivateHierarchy(g);
            w.proxies[g].push_back({ProxyListener::Kind::TriggerEnter,nullptr,[&](Collider2D*,const Collision2D*) {
                dh->damageDealt=0;
                if(projectile) g->SetActive(false); else collider->enabled=false;
            }});
            w.Step(.02f);
            if(w.heroContact.source!=g || w.heroContact.damage!=2 || w.HeroHazard().source) {
                std::cerr<<g->name<<": source contact lost during callback\n";return 1;
            }
        }
        for (int afterEvent : {2,3}) {
            SimHost host;
            World w(&host);host.world=&w;
            auto owned=std::make_unique<GameObject>();
            auto* g=owned.get();g->world=&w;g->uid=100;g->name="Pooled balloon";
            auto audio=std::make_unique<AudioSourceC>();audio->go=g;g->components.push_back(std::move(audio));
            auto recycle=BehaviourRegistry().at("AutoRecycleSelf")(g,json{{"afterEvent",afterEvent}});
            recycle->go=g;g->components.push_back(std::move(recycle));
            w.objects.push_back(std::move(owned));w.ActivateHierarchy(g);
            for(int i=0;i<120;i++)w.Step(1.f/60);
            if(g->ActiveInHierarchy()!=(afterEvent==2)) {
                std::cerr<<"AutoRecycleSelf confused level unload and audio completion\n";return 1;
            }
        }
        std::cout<<"Projectile/hammer contacts survive callbacks; pooled adds survive until their source recycle event\n";
        return 0;
    }
    if (argc < 2) {
        std::cerr << "usage: HkSim <world.json> [--seconds N] [--hit-every S] [--damage D] [--hero X Y] [--trace name] [--frames dir --frame-every S]\n";
        return 2;
    }
    std::string path = argv[1], frames;
    struct Sent { std::string object, fsm, event; float at = 0; bool sent = false; };
    std::vector<Sent> sends;
    Sent done;
    std::vector<std::string> effects;  // RoR2 effect prefabs (world "effects" names) spawned at the hero point
    float effectEvery = 0, effectTimer = 1e9f;  // first spawn on the first step
    float seconds = 60, hitEvery = 0, frameEvery = 1, heroX = NAN, heroY = NAN;
    int damage = 21;
    unsigned seed = 1234567u;
    std::set<std::string> trace, watch, dump;
    std::map<std::string, std::map<int, int>> groundY;  // boss -> grounded collider bottom (x100) -> frames
    bool hitAll = false;  // every hurtable HealthManager in turn (spawned adds too)
    size_t hitCursor = 0;
    struct Move { float t, x, y; };
    std::vector<Move> moves;
    float watchEvery = .05f, watchTimer = 0;
    std::optional<std::array<float, 3>> entry;
    std::string terrainPath;
    struct Surface { float x, top, width; int effect; std::optional<bool> enabled; };
    std::vector<Surface> surfaces;
    bool traceAll = false, bench = false, profile = false;  // --bench: time World::Step and CollectDraws alone, list the textures that were drawn
    float pitLo = 0, pitHi = -1, pitY = 0;
    json presets = json::object();
    std::string activePath;  // --pits: floor span with no source ground (bridge hazard rule)
    for (int i = 2; i < argc; i++) {
        const std::string a = argv[i];
        auto next = [&] { return i + 1 < argc ? std::string(argv[++i]) : std::string(); };
        if (a == "--seconds") seconds = std::stof(next());
        else if (a == "--hit-every") hitEvery = std::stof(next());
        else if (a == "--damage") damage = std::stoi(next());
        else if (a == "--hero") { heroX = std::stof(next()); heroY = std::stof(next()); }
        else if (a == "--entry") entry = std::array{std::stof(next()), std::stof(next()), std::stof(next())};
        else if (a == "--terrain") terrainPath = next();
        else if (a == "--trace") { const auto n = next(); if (n == "*") traceAll = true; else trace.insert(n); }
        else if (a == "--frames") frames = next();
        else if (a == "--effect") effects.push_back(next());
        else if (a == "--effect-every") effectEvery = std::stof(next());
        else if (a == "--frame-every") frameEvery = std::stof(next());
        else if (a == "--seed") seed = unsigned(std::stoul(next()));
        else if (a == "--watch") watch.insert(next());
        else if (a == "--hit-all") hitAll = true;
        else if (a == "--send") { Sent s; s.object = next(); s.fsm = next(); s.event = next(); s.at = std::stof(next()); sends.push_back(s); }  // start_events of an encounter
        else if (a == "--complete") { done.object = next(); done.fsm = next(); done.event = next(); }                                       // its complete_state
        else if (a == "--bench") bench = true;
        else if (a == "--profile") bench = profile = true;
        else if (a == "--hero-at") { const float at = std::stof(next()), x = std::stof(next()), y = std::stof(next()); moves.push_back({at, x, y}); }
        else if (a == "--dump-fsm") dump.insert(next());
        else if (a == "--watch-every") watchEvery = std::stof(next());
        else if (a == "--pd") {  // PlayerData preset: name=true|false|number|text
            const auto kv = next(); const auto eq = kv.find('=');
            const std::string k = kv.substr(0, eq), v = eq == std::string::npos ? "true" : kv.substr(eq + 1);
            if (v == "true" || v == "false") presets[k] = v == "true";
            else { char* end = nullptr; const double d = std::strtod(v.c_str(), &end);
                   presets[k] = end && *end == 0 ? (d == std::floor(d) ? json(int(d)) : json(d)) : json(v); }
        }
        else if (a == "--dump-active") activePath = next();  // scene objects active at the end (arena bake)
        else if (a == "--pits") { pitLo = std::stof(next()); pitHi = std::stof(next()); pitY = std::stof(next()); }
    }
    std::cout << std::unitbuf;
    SimHost host;
    World world(&host);
    host.world = &world;
    world.rng.seed(seed);
    const auto t0 = std::chrono::steady_clock::now();
    std::string error;
    for (const auto& [k, v] : presets.items()) world.playerData["pd:" + k] = v;
    if (!world.Load(path, error)) { std::cerr << error << "\n"; return 1; }
    const double loadMs = std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - t0).count();
    MarkBakedScenery(world);
    if (!terrainPath.empty()) {
        std::ifstream stream(terrainPath);
        const auto config = json::parse(stream);
        auto add = [&](const json& source, int effect) {
            surfaces.push_back({source.at("source_center_x"), source.at("source_top_y"), source.at("source_width"), effect, {}});
        };
        int effect = 66990200;
        for (const auto& platform : config.value("platforms", json::array())) add(platform, effect++);
        for (const auto& platform : config.value("dynamic_surfaces", json::array())) add(platform, platform.at("effect"));
    }
    // Hero spawn: BossSceneController.heroSpawn, else the boss position.
    Vec3 spawn = world.HeroSpawn().value_or(Vec3{});
    if (entry) {
        const auto [center, floor, halfWidth] = *entry;
        const auto ground = world.GroundedEntryX(center, floor, halfWidth);
        if (!ground) { std::cerr << "No source ground at the arena entrance\n"; return 1; }
        spawn = {*ground, floor + World::KnightFeetOffset, 0};
    }
    if (!std::isnan(heroX)) spawn = {heroX, heroY, 0};
    GameObject* hero = world.CreateKnight();
    hero->SetPosition({spawn.x, spawn.y, .004f});
    std::cout << "loaded " << world.objects.size() << " objects in " << loadMs << " ms; hero at " << spawn.x << "," << spawn.y << "\n";

    if (std::getenv("HKSIM_COLLIDERS")) {
        for (Collider2D* c : world.colliders) {
            const Bounds2 b = c->WorldShape().bounds;
            std::printf("collider %s layer %d enabled %d active %d trigger %d bounds %.2f,%.2f..%.2f,%.2f rb %d\n", Path(c->go).c_str(), c->go->layer,
                        int(c->enabled), int(c->go->ActiveInHierarchy()), int(c->isTrigger), b.min.x, b.min.y, b.max.x, b.max.y, int(c->AttachedRigidbody() != nullptr));
        }
    }
    // Bosses: active scene objects with a HealthManager.
    std::vector<HealthManager*> bosses;
    for (const auto& o : world.objects)
        if (!o->prefabAsset && o->instanceMap == world.sceneMap)
            if (auto* h = o->Get<HealthManager>()) bosses.push_back(h);
    std::map<Fsm*, std::string> lastState;
    std::vector<DrawMesh> meshes;
    std::vector<DrawText> texts;
    float hitTimer = 0, frameTimer = 0, heroInvulnerable = 0;
    int frameIndex = 0, heroHits = 0;
    std::map<std::string, int> visited;
    const float dt = 1.f / 60;
    std::vector<double> stepMs, drawMs;
    Sampler sampler;
    if (profile) sampler.Start();
    std::set<std::string> drawnTextures;
    size_t meshPeak = 0, objectPeak = 0;
    unsigned long long fingerprint = 14695981039346656037ull;
    float lastNew = 0;
    if (!frames.empty()) std::filesystem::create_directories(frames);
    for (float t = 0; t < seconds; t += dt) {
        if (std::getenv("HKSIM_VERBOSE")) std::printf("step %.3f\n", t);
        // Silksong: arrive after World::SilksongArrival (trigger enters fire as in the source).
        if (world.silksong && t < World::SilksongArrival + dt) hero->SetPosition(t < World::SilksongArrival ? Vec3{World::OffStage, World::OffStage, .004f} : Vec3{spawn.x, spawn.y, .004f});
        for (const auto& m : moves)
            if (t <= m.t && t + dt > m.t) hero->SetPosition({m.x, m.y, .004f});
        if (!effects.empty() && (effectTimer += dt) >= (effectEvery > 0 ? effectEvery : 1e8f)) {
            effectTimer = 0;
            static json names = [&] { std::ifstream in(path); return json::parse(in).value("effects", json::object()); }();
            for (const auto& e : effects) {
                GameObject* prefab = names.contains(e) ? world.ResolveId(names[e].get<std::string>(), nullptr) : nullptr;
                if (!prefab) { std::printf("effect %s: not in the world\n", e.c_str()); continue; }
                world.Spawn(prefab, {spawn.x, spawn.y, 0}, Quat{});
            }
        }
        const auto stepStart = std::chrono::steady_clock::now();
        if (profile) sampler.Begin(int(stepMs.size()));
        world.Step(dt);
        if (profile) sampler.End();
        for (auto& s : sends) if (!s.sent && t >= s.at) {
            s.sent = true;
            for (const auto& o : world.objects) if (!o->prefabAsset && !o->destroyed && o->name == s.object)
                for (auto* f : o->GetAll<FsmComponent>()) if (f->fsm && f->fsm->name == s.fsm) f->fsm->Event(s.event);
        }
        if (!done.object.empty() && !done.sent)
            for (const auto& o : world.objects) if (!o->prefabAsset && !o->destroyed && o->name == done.object)
                for (auto* f : o->GetAll<FsmComponent>()) if (f->fsm && f->fsm->name == done.fsm && f->fsm->ActiveStateName() == done.event) { done.sent = true; std::printf("%7.3f [scene] boss scene ended (complete state)\n", t); }
        if (bench) {
            const auto stepped = std::chrono::steady_clock::now();
            Bounds2 view;
            view.Add({spawn.x - 60, spawn.y - 30});
            view.Add({spawn.x + 60, spawn.y + 160});
            CollectDraws(world, meshes, texts, view);
            const auto drawn = std::chrono::steady_clock::now();
            stepMs.push_back(std::chrono::duration<double, std::milli>(stepped - stepStart).count());
            drawMs.push_back(std::chrono::duration<double, std::milli>(drawn - stepped).count());
            for (const auto& m : meshes) {
                const bool glow = m.blend == Blend::Additive || m.blend == Blend::Screen;
                if (drawnTextures.insert(m.texture + (glow ? "|_add" : m.blend == Blend::Multiply ? "|_mul" : "|")).second) lastNew = t;
                if (m.flashAmount > 0) drawnTextures.insert(m.texture + "|_mask");
            }
            meshPeak = std::max(meshPeak, meshes.size());
            objectPeak = std::max(objectPeak, world.objects.size());
            // Fingerprint of the whole fight: an optimisation must not change it (same seed, same steps).
            const auto mix = [&](const void* p, size_t n) { for (size_t i = 0; i < n; i++) fingerprint = (fingerprint ^ static_cast<const unsigned char*>(p)[i]) * 1099511628211ull; };
            for (const auto& o : world.objects) {
                if (o->destroyed || o->prefabAsset) continue;
                const Vec3 at = o->Position(); const float v[4] = {at.x, at.y, at.z, float(o->ActiveInHierarchy())};
                mix(v, sizeof v);
            }
            for (const auto& m : meshes) { mix(m.positions.data(), m.positions.size() * sizeof m.positions[0]); mix(&m.color, sizeof m.color); mix(m.texture.data(), m.texture.size()); }
        }
        for (auto& surface : surfaces) {
            const bool enabled = world.SupportsSurface(surface.x, surface.top, surface.width);
            if (surface.enabled != enabled) {
                surface.enabled = enabled;
                std::printf("%7.3f terrain %d %s at %.3f,%.3f\n", t, surface.effect, enabled ? "on" : "off", surface.x, surface.top);
            }
        }
        // Where bosses actually stand: collider bottom while touching terrain from above.
        for (HealthManager* h : bosses)
            if (auto* rb = Alive(h->go) ? h->go->Get<Rigidbody2D>() : nullptr)
                for (const auto& c : rb->contacts)
                    if (c.normal.y > .7f && c.other && c.other->go->layer == 8) { groundY[h->go->name][int(std::lround(c.self->WorldBounds().min.y * 100))]++; break; }
        // Hero damage: DamageHero colliders overlapping the hero box.
        if (const auto hit = world.heroContact; hit.source) {
            // Silksong worlds model the player's 1.3 s hit invulnerability, which
            // their FSMs read through HeroController.CanTakeDamage.
            if (!world.silksong || world.heroCanTakeDamage) {
                heroHits++;
                host.HeroDamaged(hit.source, hit.damage, hit.hazardType, {});
                if (world.silksong) { world.heroCanTakeDamage = false; heroInvulnerable = 1.3f; }
            }
        }
        if (world.silksong && heroInvulnerable > 0 && (heroInvulnerable -= dt) <= 0) world.heroCanTakeDamage = true;
        // Periodic nail hits on the first living boss.
        if (hitEvery > 0 && (hitTimer += dt) >= hitEvery) {
            hitTimer = 0;
            if (hitAll) {
                bosses.clear();
                for (const auto& o : world.objects)
                    if (!o->destroyed && !o->prefabAsset)
                        if (auto* h = o->Get<HealthManager>()) bosses.push_back(h);
                if (!bosses.empty()) std::rotate(bosses.begin(), bosses.begin() + long(hitCursor++ % bosses.size()), bosses.end());
            }
            // A real nail reaches whichever hurtbox it overlaps; prefer one that can take damage.
            std::stable_partition(bosses.begin(), bosses.end(), [](HealthManager* h) { return !h->isInvincible; });
            for (HealthManager* h : bosses) {
                Bounds2 hurt;
                if (!Alive(h->go) || !h->TakesHits() || !h->HurtBounds(hurt)) continue;  // Silksong special deaths (e.g. out of a killable range) need a further hit
                HitInstance hit;
                hit.source = hero;
                hit.damage = damage;
                hit.direction = hero->Position().x < h->go->Position().x ? 0.f : 180.f;
                const int before = h->hp;
                world.NailSlash(hurt);
                h->Hit(hit);
                if (std::getenv("HKSIM_HITS")) std::printf("%7.3f hit %s hp %d -> %d invincible %d evasion %.2f\n", t, h->go->name.c_str(), before, h->hp, int(h->isInvincible), h->evasionByHitRemaining);
                break;
            }
        }
        for (const auto& o : world.objects) {
            if (o->destroyed || o->prefabAsset) continue;
            for (auto* f : o->GetAll<FsmComponent>()) {
                if (!f->fsm) continue;
                const std::string s = f->fsm->ActiveStateName();
                auto& last = lastState[f->fsm.get()];
                if (s == last) continue;
                last = s;
                visited[o->name + "/" + f->fsm->name + ":" + s]++;
                if (traceAll || trace.contains(o->name))
                    std::printf("%7.3f %s/%s -> %s\n", t, Path(o.get()).c_str(), f->fsm->name.c_str(), s.c_str());
            }
        }
        if (!watch.empty() && (watchTimer += dt) >= watchEvery) {
            watchTimer = 0;
            for (const auto& o : world.objects) {
                if (o->destroyed || o->prefabAsset || !watch.contains(o->name)) continue;
                const Vec3 p = o->Position();
                auto* rb = o->Get<Rigidbody2D>();
                std::printf("%7.3f watch %s pos %.3f,%.3f active %d", t, o->name.c_str(), p.x, p.y, int(o->ActiveInHierarchy()));
                if (rb) std::printf(" vel %.2f,%.2f body %d grav %.2f", rb->velocity.x, rb->velocity.y, rb->bodyType, rb->gravityScale);
                if (auto* h = o->Get<HealthManager>()) {
                    Bounds2 b;
                    if (h->HurtBounds(b)) std::printf(" hurt %.3f,%.3f..%.3f,%.3f inv %d", b.min.x,b.min.y,b.max.x,b.max.y,int(h->isInvincible));
                    else std::printf(" hurt disabled");
                }
                std::printf("\n");
            }
        }
        if (!frames.empty() && (frameTimer += dt) >= frameEvery) {
            frameTimer = 0;
            Bounds2 view;
            view.Add({spawn.x - 30, spawn.y - 15});
            view.Add({spawn.x + 30, spawn.y + 25});
            CollectDraws(world, meshes, texts, view);
            nlohmann::json out = nlohmann::json::array();
            for (const auto& m : meshes) {
                nlohmann::json j;
                j["tex"] = m.texture;
                for (const auto& o : world.objects)
                    if (o->uid == m.object) { j["name"] = Path(o.get()); break; }
                j["blend"] = int(m.blend);
                j["color"] = {m.color.r, m.color.g, m.color.b, m.color.a};
                j["flash"] = m.flashAmount;
                nlohmann::json pos = nlohmann::json::array(), uv = nlohmann::json::array();
                for (auto& p : m.positions) pos.push_back({p.x, p.y, p.z});
                for (auto& u : m.uvs) uv.push_back({u.x, u.y});
                j["pos"] = pos;
                j["uv"] = uv;
                j["idx"] = m.indices;
                out.push_back(j);
            }
            nlohmann::json hb;
            hb["hero"] = {hero->Position().x, hero->Position().y};
            hb["t"] = t;
            hb["meshes"] = out;
            char name[64];
            std::snprintf(name, sizeof name, "frame_%04d.json", frameIndex++);
            std::ofstream(std::filesystem::path(frames) / name) << hb.dump();
        }
    }
    if (profile) sampler.Report(stepMs, 8);
    if (bench) {
        const auto stats = [](std::vector<double> v) {
            std::sort(v.begin(), v.end());
            double sum = 0; for (double x : v) sum += x;
            return std::format("avg {:.3f} p99 {:.3f} max {:.2f}", sum / double(v.size()), v[v.size() * 99 / 100], v.back());
        };
        std::cout << std::format("BENCH load {:.0f} ms | step {} | draws {} | meshes {} objects {} textures {}/{} last new at {:.0f}s | hits {} print {:016x}\n", loadMs, stats(stepMs), stats(drawMs),
                                 meshPeak, objectPeak, drawnTextures.size(), world.textures.size(), lastNew, heroHits, fingerprint);
        std::cout << "BENCHTEX";
        for (const auto& key : drawnTextures) if (const auto it = world.textures.find(key.substr(0, key.rfind('|'))); it != world.textures.end()) std::cout << " " << it->second.file << key.substr(key.rfind('|'));
        std::cout << "\n";
        return 0;
    }
    if (!activePath.empty()) {
        json active = json::array();
        for (const auto& o : world.objects)
            if (!o->prefabAsset && !o->destroyed && o->instanceMap == world.sceneMap && !o->defId.empty() && o->ActiveInHierarchy()) active.push_back(o->defId);
        std::ofstream(activePath) << active.dump();
    }
    if (!dump.empty()) std::printf("=== time %.3f timeScale %.3f\n", world.time, world.timeScale);
    for (const auto& o : world.objects) {
        if (o->destroyed || o->prefabAsset || !dump.contains(o->name)) continue;
        for (auto* f : o->GetAll<FsmComponent>()) {
            if (!f->fsm) continue;
            std::printf("=== fsm %s/%s state %s enabled %d active %d finished %d\n", Path(o.get()).c_str(), f->fsm->name.c_str(),
                        f->fsm->ActiveStateName().c_str(), int(f->enabledActive), int(o->ActiveInHierarchy()), int(f->fsm->finished));
            if (auto* st = f->fsm->GetState(f->fsm->ActiveStateName())) {
                std::printf("  state active %d finished %d activeActions %zu time %.3f\n", int(st->active), int(st->finished), st->activeActions.size(), st->stateTime);
                for (auto& a : st->actions)
                    std::printf("    %-34s enabled %d active %d finished %d entered %d\n", a->type.c_str(), int(a->enabled), int(a->active), int(a->finished), int(a->entered));
            }
            for (const auto& [k, v] : f->fsm->vars) {  // variables (GameObject vars show their target)
                const Value& x = v->value;
                if (x.type == VarType::GameObject) std::printf("  var %s = %s\n", v->name.c_str(), x.go ? Path(x.go).c_str() : "(null)");
                else if (x.type == VarType::Float) std::printf("  var %s = %g\n", v->name.c_str(), x.f);
                else if (x.type == VarType::Int || x.type == VarType::Bool) std::printf("  var %s = %d\n", v->name.c_str(), x.type == VarType::Int ? x.i : int(x.b));
            }
        }
    }
    if (pitHi > pitLo) {
        std::string spans;
        float start = 0;
        bool open = false;
        for (float x = pitLo; x <= pitHi + .001f; x += .25f) {
            const bool pit = !world.GroundBelow({x, pitY}, .6f);
            if (pit && !open) { start = x; open = true; }
            if (open && (!pit || x + .25f > pitHi + .001f)) { spans += std::format(" {:.2f}..{:.2f}", start, pit ? x : x - .25f); open = false; }
        }
        const auto* hc = world.hero ? world.hero->Get<HeroControllerC>() : nullptr;
        const std::string respawn = hc && hc->hasHazardRespawn ? std::format("({:.2f},{:.2f})", hc->hazardRespawn.x, hc->hazardRespawn.y) : std::string("unset");
        std::printf("=== pits%s | hazard respawn %s\n", spans.empty() ? " none" : spans.c_str(), respawn.c_str());
    }
    for (const auto& [name, hist] : groundY) {
        auto best = std::max_element(hist.begin(), hist.end(), [](auto& a, auto& b) { return a.second < b.second; });
        std::printf("=== ground %s y %.2f (%d frames)\n", name.c_str(), best->first / 100.f, best->second);
    }
    std::cout << "\n=== bosses\n";
    for (HealthManager* h : bosses)
        std::cout << "  " << Path(h->go) << " hp=" << h->hp << " dead=" << h->isDead << " alive=" << Alive(h->go) << "\n";
    std::cout << "=== hero hit frames " << heroHits << ", damage events " << host.damageLog.size() << "\n";
    std::map<std::string, int> sources;
    for (auto& d : host.damageLog) sources[d]++;
    for (auto& [k, v] : sources) std::cout << "  " << v << " x " << k << "\n";
    std::cout << "=== warnings " << world.warnings.size() << "\n";
    for (auto& w : world.warnings) std::cout << "  " << w << "\n";
    std::cout << "=== states visited " << visited.size() << "\n";
    return 0;
}
