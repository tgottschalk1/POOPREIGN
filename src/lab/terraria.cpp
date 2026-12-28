#include "lab/terraria.hpp"
#include "lab/terraria_core.hpp"
#include "lab/terraria_scene.hpp"
#include "lab/terraria_fx.hpp"
#include "lab/terraria_feel.hpp"
#include "lab/arena2d.hpp"
#include <windows.h>
#include <imgui.h>
#include <nlohmann/json.hpp>
#include <algorithm>
#include <atomic>
#include <cmath>
#include <filesystem>
#include <format>
#include <fstream>
#include <limits>
#include <memory>
#include <mutex>
#include "game/chars.hpp"
#include "game/layout.hpp"
#include "game/memory.hpp"
#include "game/spawner.hpp"
#include "lab/audio.hpp"
#include "platform/d3d12_overlay.hpp"
#include "platform/log.hpp"
#include "poopreign/items.hpp"

namespace nbl::lab::terraria {
namespace {
namespace fs = std::filesystem;
using game::Vec3;
constexpr float kStrikeHold = .3f, kStandOff = 1.6f;  // the impact host's attack window and its distance (lab::mc_host)
constexpr float kPlayerCentre = .87f, kHalfBody = 10;  // m above the feet; source px
constexpr float kEndPause = 3;
constexpr size_t kReceivers = 7, kLarge = 2;

struct Receiver {  // an invisible native body that takes weapon hits for the NPC part it stands in
    game::Tracked body; uintptr_t physics = 0;
    bool large = false, exposed = false;
    int maxHp = 0; float retry = 0;
    Npc npc; Vec3 target;
};
struct Fight {
    std::string key, title;
    int boss = 0, difficulty = 0;
    float damage = 1, usualHit = 300;      // native per source damage, and the boss's usual hit (raw: defences come after it)
    int64_t lastLife = 0, killed = 0;      // killed: life ended by our own last blows, not yet seen in a frame
    float lastShare = 1, resume = 1; int facing = 1, departures = 0;  // resume: the life a boss that left comes back with
    std::unique_ptr<Worker> worker; Frame frame; Trails trails; ArenaGrid arena; HitPools pools; DamageScale scale; feel::Jumper jumper; feel::HurtGate gate; feel::Leash leash; feel::Lure lure;
    bool begun = false, over = false, failed = false, day = false, dropping = false, grounded = false, seen = false;
    float age = 0, overFor = 0, dropFor = 0, spawnPause = 0, titleAge = 0;
    Vec3 origin, right{1, 0, 0}; float metres = .03f, floorY = 0, centreX = 0;
    Vec3 last; float vx = 0, vy = 0;
    std::vector<Receiver> receivers;
    std::vector<std::pair<int, int>> strikes; game::SpawnRequest hostRequest; game::Tracked host; int hostIdle = -1; float striking = 0; bool hostTried = false;
    int safeAnimation = -1, safeRequest = -1;
    int music = 0; bool musicOn = false; std::string musicFile;
    float sinceStrike = 10; int guardHp = 0, guardMax = 0;
    int64_t life = 0, lifePeak = 0;
    uint32_t workerTick = 0; float stalled = 0; int absent = 0;  // a worker that hangs, and fights in which the boss never appeared
    fx::Effects fx;
    fs::path cache;

    Vec3 World(float x, float y, float depth = 0) const {
        const float along = (x - centreX) * metres;
        return {origin.x + right.x * along - right.z * depth, origin.y + (floorY - y) * metres, origin.z + right.z * along + right.x * depth};
    }
    std::pair<float, float> Source(const Vec3& p) const {
        return {centreX + ((p.x - origin.x) * right.x + (p.z - origin.z) * right.z) / metres, floorY - (p.y - origin.y) / metres};
    }
    Vec3 Park(float side = 0) const { return {origin.x - right.z * (40 + side), origin.y + 40, origin.z + right.x * (40 + side)}; }
};
struct Quad { std::wstring texture; Vec3 at[4]; float u0 = 0, v0 = 0, u1 = 1, v1 = 1; ImU32 color = IM_COL32_WHITE; };
// The arena's picture in arena pixels, so that it follows when the game shifts its coordinates.
struct Scenery {
    std::shared_ptr<const scene::Scene> scene;
    std::vector<std::wstring> files;   // per sheet of the scene; empty: not unpacked yet. Never ask the overlay for those: a missing file stays refused.
    bool whole = false, asked = false; // the worker's arena (not the stand-in floor); every sheet is there
    float metres = .03f, floorY = 0, centreX = 0;
};
struct View {
    game::Camera camera; Vec3 centre, right;
    std::shared_ptr<const Scenery> scenery;
    std::vector<Quad> sprites, bodies, digging;  // sprites: shots, over everything; bodies: just behind the player
     // digging: worms, hidden by solid ground
    fx::Scene fx; fs::path cache; float metres = .03f, floorY = 0, centreX = 0;  // effects in source px
    std::string note;
};
struct Motion { uintptr_t physics; Vec3 target; };

fs::path root;
std::unique_ptr<Fight> fight;
std::atomic<bool> active{false};
std::atomic<float> jumpVelocity{std::numeric_limits<float>::quiet_NaN()};
std::mutex motionMutex, viewMutex;
std::vector<Motion> motions;
std::shared_ptr<const View> view;
std::atomic<float> screenAspect{16 / 9.f};
std::shared_ptr<const Scenery> scenery;
float sceneryAge = 0, sceneryLook = 0; bool sceneryWarned = false;
game::Spawner creator;
enum class Order { None, Small, Large, Host } order = Order::None;
bool cancelled = false;
std::wstring texturesOf; ULONGLONG texturesUnusedAt = 0;  // given back half a minute after the last fight (0: in use)
std::vector<game::Tracked> corpses;
std::unique_ptr<Worker> warm;       // started ahead of its fight
Worker::Setup warmSetup;            // what it was started for: it has built that boss's arena
bool broken = false, hpGuard = false;  // broken: a worker failed in this session
float budgetHp = 0, budgetHit = 0;  // an expedition host's own numbers

nlohmann::json ReadJson(const fs::path& p) {
    std::ifstream in(p);
    if (!in) throw std::runtime_error("missing " + p.filename().string());
    return nlohmann::json::parse(in);
}
void Release(game::Tracked& t) {
    if (t.valid()) { game::SetHp(t.chr, 0); corpses.push_back(t); }
    t.reset();
}
std::optional<Size> SheetInfo(const fs::path& cache, const std::string& name) {
    static std::map<std::string, Size> known;
    if (const auto it = known.find(name); it != known.end()) return it->second;
    static std::map<std::string, ULONGLONG> absent;  // asked for each frame and body while it is unpacked: open the file only now and then
    const auto now = GetTickCount64();
    if (auto& next = absent[name]; now < next) return {}; else next = now + 250;
    std::ifstream in(cache / "textures" / (name + ".etdi"), std::ios::binary);
    char magic[4]; uint32_t w = 0, h = 0;
    if (!in.read(magic, 4) || !in.read(reinterpret_cast<char*>(&w), 4) || !in.read(reinterpret_cast<char*>(&h), 4) || std::memcmp(magic, "ETDI", 4) != 0) return {};
    return known[name] = {int(w), int(h)};
}
std::wstring SheetPath(const fs::path& cache, const std::string& name) { return (cache / "textures" / (name + ".etdi")).wstring(); }

// Installed copies: data/terraria.json names other folders when Steam is elsewhere.
Worker::Setup Folders(const nlohmann::json& config, const nlohmann::json& arena) {
    Worker::Setup s;
    fs::path common = L"C:\\Program Files (x86)\\Steam\\steamapps\\common";
    wchar_t steam[MAX_PATH]; DWORD size = sizeof(steam);
    if (RegGetValueW(HKEY_CURRENT_USER, L"Software\\Valve\\Steam", L"SteamPath", RRF_RT_REG_SZ, nullptr, steam, &size) == ERROR_SUCCESS)
        common = fs::path(steam) / "steamapps/common";
    // Another library: beside the running Nightreign.
    wchar_t exe[MAX_PATH]; std::error_code ec;
    if (!fs::exists(common / "tModLoader", ec) && GetModuleFileNameW(nullptr, exe, MAX_PATH))
        for (fs::path p = fs::path(exe).parent_path(); p.has_relative_path(); p = p.parent_path())
            if (fs::exists(p / "tModLoader", ec)) { common = p; break; }
    const auto pick = [&](const char* key, const fs::path& usual) {
        const auto own = config.value(key, std::string());
        return (own.empty() ? usual : fs::path(own)).lexically_normal().make_preferred().wstring();
    };
    s.boss = arena.value("npc", 0);
    s.tml = pick("tmodloader", common / "tModLoader");
    s.content = pick("terraria_content", common / "Terraria/Content");
    const auto base = fs::absolute(root) / "terraria_worker";
    s.save = base.lexically_normal().make_preferred().wstring();
    s.cache = (base / "cache").lexically_normal().make_preferred().wstring();
    if (const auto file = arena.value("arena", std::string()); !file.empty()) {
        const auto path = (fs::absolute(root) / file).lexically_normal().make_preferred();
        if (!fs::exists(path)) throw std::runtime_error("arena file missing: " + file);
        if (path.extension() == ".wld") {
            s.world = path.wstring();
            s.rect = arena.at("arena_rect"); s.entry = arena.at("arena_entry");
        } else s.arena = path.wstring();
    }
    return s;
}

void Expose(Fight& f, Receiver& r, bool on) {
    if (!on) r.target = f.Park();
    if (r.exposed == on || !game::SetPosition(r.body.chr, r.target)) return;
    game::SetDebugFlags(r.body.chr, on ? 0 : game::L().flagNoHit, on ? game::L().flagNoHit : 0);
    r.exposed = on;
}

nlohmann::json Config() { return fs::exists(root / "data/terraria.json") ? ReadJson(root / "data/terraria.json") : nlohmann::json::object(); }
std::unique_ptr<Worker> Launch(const Worker::Setup& setup, std::string& why) {
    const bool same = setup.boss == warmSetup.boss && setup.arena == warmSetup.arena && setup.world == warmSetup.world && setup.rect == warmSetup.rect &&
                      setup.entry == warmSetup.entry && setup.cache == warmSetup.cache;
    if (warm && same && warm->Running() && warm->GetState() != State::Error) return std::move(warm);
    if (warm && !same) platform::log::Info("terraria: the warm worker was for npc {}, starting one for npc {}", warmSetup.boss, setup.boss);
    warm.reset();
    std::error_code ec;  // nothing of an earlier fight may be taken for this one's
    for (const auto* name : {L"arena.bin", L"scene.json"}) fs::remove(fs::path(setup.cache) / name, ec);
    auto w = std::make_unique<Worker>();
    if (!w->Start(setup, why)) return nullptr;
    return w;
}

void ServiceSpawns(Fight& f, float dt) {
    f.spawnPause = std::max(0.f, f.spawnPause - dt);
    std::string why;
    if (cancelled) return;  // still the last fight's body: Pump takes it
    if (order != Order::None) {
        uintptr_t made = 0;
        const auto state = creator.poll(made, &why);
        if (state == game::Spawner::State::Failed) { platform::log::Warn("terraria: helper spawn failed: {}", why); f.spawnPause = 1; order = Order::None; creator = {}; }
        if (state != game::Spawner::State::Done) return;
        if (order == Order::Host) {
            f.host = game::Track(made);
            game::SetPosition(made, f.Park(4));
            if (f.hostIdle >= 0) game::RequestAnimation(made, f.hostIdle);
            platform::log::Info("terraria: impact host ready");
        } else {
            Receiver r;
            r.body = game::Track(made); r.physics = game::PhysicsModule(made); r.large = order == Order::Large; r.target = f.Park();
            game::SetYaw(made, std::atan2(-f.right.x, -f.right.z));
            game::SetDebugFlags(made, game::L().flagNoHit, 0);
            game::SetPosition(made, r.target);
            game::RequestAnimation(made, f.safeRequest);
            if (const auto hp = game::Hp(made)) r.maxHp = (*hp)[1];
            f.receivers.push_back(r);
        }
        order = Order::None; creator = {};
        return;
    }
    if (f.over || f.spawnPause > 0) return;
    if (!f.host.valid() && !f.strikes.empty()) {
        auto request = f.hostRequest; request.pos = f.Park(4);
        if (creator.request(request, &why)) order = Order::Host;
    } else if (f.receivers.size() < kReceivers) {
        const bool large = size_t(std::count_if(f.receivers.begin(), f.receivers.end(), [](const Receiver& r) { return r.large; })) < kLarge;
        // Hollow Knight's measured query-only receivers (data/hollow_knight_hurt_profiles.json): 1.01 x 1.58 m and .32 x .65 m.
        if (creator.request({large ? "c8462" : "c8449", large ? 68440039 : 68440026, 68421500, -1, f.Park()}, &why)) order = large ? Order::Large : Order::Small;
    } else return;
    if (order == Order::None) { platform::log::Warn("terraria: helper spawn rejected: {}", why); f.spawnPause = 1; }
}

void ReadHits(Fight& f) {
    for (auto& r : f.receivers) {
        const auto hp = game::Hp(r.body.chr);
        if (!hp) continue;
        if ((*hp)[1] > 0 && r.maxHp != (*hp)[1]) { r.maxHp = (*hp)[1]; continue; }
        if ((*hp)[0] >= r.maxHp) continue;
        const int taken = r.maxHp - (*hp)[0];
        game::SetHp(r.body.chr, r.maxHp);
        if (!r.exposed || f.over || (*hp)[0] <= 0) continue;
        if (!f.pools.Take(r.npc.Pool(), f.age)) continue;
        const int damage = f.scale.Convert(r.npc.Pool(), float(taken) * poopreign::items::StrikePower());
        if (damage <= 0) continue;
        f.worker->Hit(r.npc, damage, r.npc.x > f.Source(f.last).first ? 1 : -1);
        for (const auto& n : f.frame.npcs) if (n.slot == r.npc.Pool() && damage >= n.life && feel::Counts(f.boss, n)) f.killed += n.life;
        const auto [px, py] = f.Source({f.last.x, f.last.y + kPlayerCentre, f.last.z});
        const float hw = float(r.npc.width) / 2, hh = float(r.npc.height) / 2;  // where the swing meets the drawn body
        f.fx.OnHit(r.npc.slot, r.npc.type, std::clamp(px, r.npc.x - hw, r.npc.x + hw), std::clamp(py, r.npc.y - hh, r.npc.y + hh), damage, f.fx.Strong(damage), r.npc.x > px ? 1 : -1);
        platform::log::Info("terraria: hit npc {} slot {} native {} -> source {} (life {})", r.npc.type, r.npc.slot, taken, damage, r.npc.life);
    }
}

// Each receiver stands in the part of an NPC box nearest to the middle of the player's swing (terraria_feel.hpp), so a weapon
// meets the drawn body where it really is, also when that body covers the player.
void PlaceReceivers(Fight& f, float dt, float px, float py) {
    const auto [ax, ay] = feel::Aim(px, py, f.facing, f.metres);
    std::vector<std::pair<float, const Npc*>> closest;
    if (!f.over)
        for (const auto& n : f.frame.npcs)
            if (n.Hittable() && !n.Hidden()) closest.push_back({feel::Distance(n, ax, ay), &n});
    std::sort(closest.begin(), closest.end(), [](const auto& a, const auto& b) { return a.first < b.first; });
    std::vector<Receiver*> open;
    for (auto& r : f.receivers) open.push_back(&r);
    for (const auto& [distance, n] : closest) {
        if (open.empty()) break;
        const float w = float(n->width) * f.metres, h = float(n->height) * f.metres;
        const bool wantLarge = w > 2 && h > 1.6f;
        auto it = std::find_if(open.begin(), open.end(), [&](const Receiver* r) { return r->large == wantLarge; });
        if (it == open.end()) { if (!wantLarge) continue; it = open.begin(); }
        Receiver& r = **it;
        open.erase(it);
        const float rx = (r.large ? 1.01f : .32f) / f.metres, ry = (r.large ? .79f : .33f) / f.metres;
        const auto [x, y] = feel::Stand(*n, ax, ay, rx, ry);
        r.npc = *n;
        r.target = f.World(x, y);
        Expose(f, r, true);
    }
    for (auto* r : open) Expose(f, *r, false);
    std::vector<Motion> next;
    for (auto& r : f.receivers) {
        if (const auto at = game::Position(r.body.chr); at && std::hypot(at->x - r.target.x, at->y - r.target.y, at->z - r.target.z) > .025f) game::SetPosition(r.body.chr, r.target);
        next.push_back({r.physics, r.target});
        if ((r.retry -= dt) <= 0)
            if (const auto a = game::CurrentAnimation(r.body.chr); a && a->id != f.safeAnimation) { game::RequestAnimation(r.body.chr, f.safeRequest); r.retry = .5f; }
    }
    std::lock_guard lock(motionMutex);
    motions = std::move(next);
}

// The hit itself is a real strike of the invisible impact host, so rolls, guards and i-frames decide what it does.
void ServiceHurts(Fight& f, float dt, const Vec3& player) {
    f.gate.Step(dt);
    f.sinceStrike += dt;
    if (f.striking > 0 && (f.striking -= dt) <= 0 && f.host.valid()) {
        game::SetPosition(f.host.chr, f.Park(4));
        if (f.hostIdle >= 0) game::RequestAnimation(f.host.chr, f.hostIdle);
    }
    auto hurts = f.worker->TakeHurts();
    const auto [px, py] = f.Source({player.x, player.y + kPlayerCentre, player.z});
    std::erase_if(hurts, [&, x = px, y = py](const Hurt& h) {
        if (h.kind) return !f.gate.Open(h);
        const auto n = std::find_if(f.frame.npcs.begin(), f.frame.npcs.end(), [&](const Npc& k) { return k.slot == h.slot && k.type == h.type; });
        return n == f.frame.npcs.end() || !feel::Touches(*n, x, y);
    });
    if (hurts.empty() || f.over || f.gate.pause > 0 || !f.host.valid()) return;
    const auto worst = std::max_element(hurts.begin(), hurts.end(), [](const Hurt& a, const Hurt& b) { return a.damage < b.damage; });
    const float damage = feel::NativeHit(worst->damage, f.damage, f.usualHit);
    const int request = NearestStrike(f.strikes, damage);
    if (request < 0 || !f.gate.Take(*worst)) return;
    const float push = float(worst->direction < 0 ? -1 : 1);
    game::SetPosition(f.host.chr, {player.x - f.right.x * push * kStandOff, player.y, player.z - f.right.z * push * kStandOff});
    game::SetYaw(f.host.chr, std::atan2(-f.right.x * push, -f.right.z * push));
    game::RequestAnimation(f.host.chr, request);
    f.striking = kStrikeHold; f.sinceStrike = 0;
    platform::log::Info("terraria: {} {} meets the player: source {} -> strike near {:.0f}", worst->kind ? "projectile" : "npc", worst->type, worst->damage, damage);
}

void ServiceJump(Fight& f, float dt, const Vec3& at) {
    bool jump = false, down = false;
    DWORD process = 0;
    GetWindowThreadProcessId(GetForegroundWindow(), &process);
    if (process == GetCurrentProcessId()) { jump = (GetAsyncKeyState('F') & 0x8000) != 0; down = (GetAsyncKeyState('S') & 0x8000) != 0; }
    if (arena2d::Pad pad; arena2d::ReadPad(pad)) { jump |= (pad.buttons & 0x1000) != 0; down |= feel::StickDown(pad.lx, pad.ly); }
    const float floor = SupportHeight(at).value_or(f.origin.y), step = at.y - f.last.y;
    const float measured = f.seen && dt > 0 && std::abs(step) < 2 ? step / dt : 0;
    f.grounded = !f.jumper.Rising() && at.y < floor + .05f && at.y > floor - .15f;
    // Down opens the platform under the feet long enough to be through it, also after a short tap.
    f.dropFor = std::max(0.f, f.dropFor - dt);
    const bool through = down && f.grounded && floor > f.origin.y + .1f;
    if (through) { f.dropFor = .12f; f.grounded = false; }
    f.dropping = down || f.dropFor > 0;
    // The arena owns the whole jump from the first frame: the native one starts late here, or not at all.
    const auto jumped = f.jumper.Step(dt, jump, f.grounded, measured);
    if (through) f.jumper.Drop();
    if (jumped == feel::Jump::Air) { const auto [x, y] = f.Source(at); f.fx.OnJump(x, y); }
    if (jumped != feel::Jump::None) platform::log::Info("terraria: {} jump at {:.2f} m", jumped == feel::Jump::Air ? "air" : "ground", at.y - f.origin.y);
    jumpVelocity = f.jumper.active ? f.jumper.speed : std::numeric_limits<float>::quiet_NaN();
}

void ServiceAudio(Fight& f) {
    int voices = 0;
    for (const auto& s : f.worker->TakeSounds()) {
        std::string name = s.path;
        constexpr std::string_view head = "Terraria/Sounds/";
        if (!name.starts_with(head) || ++voices > 6) continue;
        name.erase(0, head.size());
        std::replace(name.begin(), name.end(), '/', '_');
        f.fx.OnSound(name);
        const auto file = f.cache / "sounds" / (name + ".wav");
        std::error_code ec;
        if (!fs::exists(file, ec)) continue;  // being unpacked: plays from the next time on
        const float away = std::isfinite(s.x) ? std::abs(s.x - f.Source(f.last).first) : 0;
        const float volume = std::clamp(s.volume, 0.f, 1.f) * std::clamp(1 - away / 1600, 0.f, 1.f);
        if (volume > .02f) audio::PlayVoice(file.wstring(), volume, std::exp2(std::clamp(s.pitch, -1.f, 1.f)), false);
    }
    if (f.musicOn || f.over || !f.worker->Head() || !f.worker->Head()->music) return;
    const auto file = f.cache / "music" / std::format("Music_{}.wav", f.worker->Head()->music);
    std::error_code ec;
    if (!fs::exists(file, ec)) return;
    f.musicOn = true;
    f.music = audio::StreamVoice(file.wstring(), .8f);
    platform::log::Info("terraria: music {} {}", f.worker->Head()->music, f.music ? "started" : "could not be played");
}

// The picture of the arena. Before the worker has built it, and for every sheet still being unpacked, plain coloured ground
// stands in: the player never stands on something unseen.
void BuildTiles(Fight& f, float dt) {
    const bool whole = !f.arena.tiles.empty();  // read only after this fight's worker reported Idle
    bool fresh = !scenery || scenery->whole != whole || scenery->floorY != f.floorY || scenery->centreX != f.centreX;
    if (!fresh && whole && !scenery->scene->Description().given && f.frame.tick && scenery->scene->Description().day != f.frame.day) fresh = true;
    if (fresh) {
        auto next = std::make_shared<Scenery>();
        next->whole = whole; next->metres = f.metres; next->floorY = f.floorY; next->centreX = f.centreX;
        std::string why;
        auto desc = whole ? scene::Load((f.cache / "scene.json").wstring(), f.boss, why) : scene::Desc{};
        // One left over from another arena would put the trees into the ground.
        if (desc.given && (std::abs(desc.floorY - f.floorY) > 16 || std::abs(desc.centreX - f.centreX) > 64)) { why = "made for another arena"; desc.given = false; }
        if (!desc.given) { desc = scene::Plain(f.frame.day); desc.floorY = f.floorY; desc.centreX = f.centreX; }
        next->scene = std::make_shared<const scene::Scene>(f.arena, std::move(desc));
        next->files.resize(next->scene->Sheets().size());
        const auto& d = next->scene->Description();
        if (whole) platform::log::Info("terraria: arena built with {} tiles, {} sheets, scenery {}", next->scene->Tiles(), next->files.size(),
            d.given ? std::format("{} ({} far pictures, {} props, {} lights)", d.theme, d.backgrounds.size(), d.props.size(), d.glow.size()) : "plain: " + why);
        scenery = std::move(next); sceneryAge = sceneryLook = 0; sceneryWarned = false;
    }
    sceneryAge += dt;
    if (scenery->asked || (sceneryLook -= dt) > 0) return;
    sceneryLook = .25f;  // looks for files only until all are there
    auto next = std::make_shared<Scenery>(*scenery);
    std::string missing; int left = 0;
    for (size_t i = 0; i < next->files.size(); i++) {
        if (!next->files[i].empty()) continue;
        const auto& name = next->scene->Sheets()[i];
        if (SheetInfo(f.cache, name)) next->files[i] = SheetPath(f.cache, name);
        else if (left++ < 8) missing += " " + name;
    }
    next->asked = left == 0;
    scenery = std::move(next);
    if (left && sceneryAge > 20 && !sceneryWarned) { sceneryWarned = true; platform::log::Warn("terraria: {} sheets still missing after 20 s, plain colours stand in:{}", left, missing); }
}

void Publish(Fight& f, const game::Camera& camera) {
    auto next = std::make_shared<View>();
    next->camera = camera; next->centre = f.origin; next->right = f.right; next->scenery = scenery;
    const auto [playerX, playerY] = f.Source({f.last.x, f.last.y + kPlayerCentre, f.last.z});
    for (const auto& s : BuildSprites(f.frame, f.trails, [&](const std::string& name) { return SheetInfo(f.cache, name); }, {playerX, playerY})) {
        Quad q;
        q.texture = SheetPath(f.cache, s.sheet);
        for (int i = 0; i < 4; i++) q.at[i] = f.World(s.corner[size_t(i) * 2], s.corner[size_t(i) * 2 + 1]);
        q.u0 = s.u0; q.v0 = s.v0; q.u1 = s.u1; q.v1 = s.v1; q.color = IM_COL32(s.r, s.g, s.b, s.a);
        const float flash = f.fx.FlashOf(s);
        const auto white = s.sheet + "_white";  // the body's silhouette, unpacked with it
        const bool shine = flash > 0 && SheetInfo(f.cache, white).has_value();
        if (flash > 0 && !shine) q.color = IM_COL32(255, int(255 - 120 * flash), int(255 - 120 * flash), s.a);
        if (s.behind) {
            next->digging.push_back(q);
            q.color = (q.color & ~IM_COL32_A_MASK) | ImU32(s.a * 3 / 10) << IM_COL32_A_SHIFT;  // a faint shape through the ground: nobody can hear where it digs
        }
        auto& into = s.body ? next->bodies : next->sprites;
        into.push_back(q);
        if (shine) { q.texture = SheetPath(f.cache, white); q.color = IM_COL32(255, 255, 255, int(170 * flash)); into.push_back(std::move(q)); }
    }
    f.life = feel::Life(f.boss, f.frame);
    f.lifePeak = std::max(f.lifePeak, f.life);  // dead worm segments and twins stay counted
    const Vec3 to{f.origin.x - camera.position.x, f.origin.y - camera.position.y, f.origin.z - camera.position.z};
    const float away = std::max(1.f, to.x * camera.forward.x + to.y * camera.forward.y + to.z * camera.forward.z);
    // In an expedition the night host has the game's own boss bar.
    f.fx.Build(next->fx, [&](const std::string& name) { return SheetInfo(f.cache, name); }, f.cache / "textures", screenAspect, 540 * f.metres / (away * std::tan(camera.fov * .5f)), !hpGuard, f.life, f.lifePeak);
    if (const auto fresh = f.fx.TakeFresh(); !fresh.empty()) {
        std::vector<std::wstring> files;
        for (const auto& name : fresh) files.push_back(SheetPath(f.cache, name));
        platform::overlay::PreloadTextures(std::move(files));
    }
    next->cache = f.cache; next->metres = f.metres; next->floorY = f.floorY; next->centreX = f.centreX;
    next->note = f.failed ? "The Terraria worker stopped. Ctrl+Backspace returns." : f.over || f.begun ? "" : "Starting Terraria...";
    std::lock_guard lock(viewMutex);
    view = std::move(next);
}
}  // namespace

void Init(const std::wstring& dir) { root = dir; }
bool Active() { return active.load(std::memory_order_acquire); }

void Stop() {
    active = false;
    jumpVelocity = std::numeric_limits<float>::quiet_NaN();
    if (fight) {
        if (fight->music) audio::StopVoice(fight->music);
        for (auto& r : fight->receivers) Release(r.body);
        Release(fight->host);
        texturesUnusedAt = GetTickCount64();
        fight.reset();  // the worker's job object ends its process
        audio::StopVoices(true);
        audio::UnloadVoices();
        platform::log::Info("terraria: fight closed, worker ended");
    }
    if (order != Order::None) cancelled = true;
    scenery.reset();
    { std::lock_guard lock(motionMutex); motions.clear(); }
    std::lock_guard lock(viewMutex);
    view.reset();
}

void Pump() {
    if (texturesUnusedAt && !fight && GetTickCount64() - texturesUnusedAt > 30000) { platform::overlay::ReleaseTextures(texturesOf); texturesUnusedAt = 0; }
    std::erase_if(corpses, [](const game::Tracked& c) { if (!c.valid()) return true; game::SetHp(c.chr, 0); return game::chars::ReleaseDebugActor(c); });  // the game has room for 76
    if (order == Order::None || (fight && !cancelled)) return;
    uintptr_t made = 0; std::string why;
    const auto state = creator.poll(made, &why);
    if (state != game::Spawner::State::Done && state != game::Spawner::State::Failed) return;
    order = Order::None; cancelled = false; creator = {};
    if (made) { game::SetHp(made, 0); corpses.push_back(game::Track(made)); }
}

bool Start(const std::string& key) {
    Stop();
    try {
        const auto arena = ReadJson(root / "data/arenas" / ("terraria_" + key + ".json"));
        const auto config = Config();
        auto f = std::make_unique<Fight>();
        f->key = key; f->title = arena.value("name", key);
        f->boss = arena.at("npc"); f->difficulty = arena.value("difficulty", 0);
        f->metres = arena.at("source_world_scale");
        f->damage = arena.at("native_per_source_damage");
        f->scale.nativePerSource = arena.at("native_per_source_hp");
        if (budgetHp > 0 && budgetHit > 0) {  // the expedition's budget for this night
            f->scale.nativePerSource = budgetHp * arena.value("budget_share", 1.f) / arena.at("source_life").get<float>();
            // budgetHit is health lost (a Hollow Knight mask); our strikes still go through the defences, so the file's raw hit stays.
        }
        f->usualHit = f->damage * arena.at("source_hit").get<float>();
        if (!(f->scale.nativePerSource > 0) || !(f->damage > 0)) throw std::runtime_error("bad damage scale");
        const auto shared = ReadJson(root / "mod/hollow_knight/pure_vessel/combat.json");
        f->safeAnimation = shared.at("projectile_idle").at("animation"); f->safeRequest = shared.at("projectile_idle").at("request");
        // The shared impact host: one strike clip per attack row, in order.
        const auto impact = ReadJson(root / "bosses/Minecraft/Impact/boss.json"), clips = ReadJson(root / "bosses/Minecraft/Impact/animations.json");
        const auto& attacks = impact.at("pipeline").at("attacks");
        size_t i = 0;
        for (const auto& c : clips.at("animations")) {
            const auto name = c.at("name").get<std::string>();
            if (name == "Minecraft Idle") f->hostIdle = c.at("request");
            if (!name.starts_with("Minecraft Strike") || i >= attacks.size()) continue;
            const int damage = attacks[i++].at("damage");
            if (name.find("Grenade") != std::string::npos) continue;  // those throw the player down
            if (damage >= 50 && damage <= 1500) f->strikes.push_back({damage, c.at("request").get<int>()});
        }
        const auto& spawn = impact.at("spawn");
        f->hostRequest = {spawn.at("model").get<std::string>(), spawn.at("npc_param").get<int>(), spawn.at("think_param").get<int>(), -1, {}};
        const auto setup = Folders(config, arena);
        f->cache = setup.cache;
        std::string why;
        f->worker = Launch(setup, why);
        if (!f->worker) { broken = true; throw std::runtime_error(why); }
        texturesOf = (f->cache / "textures").wstring(); texturesUnusedAt = 0;
        fight = std::move(f);
        active.store(true, std::memory_order_release);
        platform::log::Info("terraria: worker starting for {} (npc {})", key, fight->boss);
        return true;
    } catch (const std::exception& e) {
        Stop();
        platform::log::Warn("terraria: {} unavailable: {}", key, e.what());
        return false;
    }
}

void Tick(float dt, const Vec3& origin, const Vec3& right, float, const game::Camera& camera) {
    if (!fight) return;
    Fight& f = *fight;
    dt = std::clamp(std::isfinite(dt) ? dt : 0.f, 0.f, .1f);
    f.age += dt; f.origin = origin; f.right = right;
    const uintptr_t player = game::MainPlayer();
    const auto at = game::Position(player); const auto hp = game::Hp(player);
    if (!at || !hp) return;
    // Expeditions: health lost to anything but this fight's own strikes (night rain) comes back.
    if (hpGuard && f.guardHp > 0 && f.sinceStrike > .6f && f.guardMax == (*hp)[1] && (*hp)[0] > 0 && (*hp)[0] < f.guardHp) game::SetHp(player, f.guardHp);
    else { f.guardHp = (*hp)[0]; f.guardMax = (*hp)[1]; }
    const auto state = f.worker->GetState();
    if (!f.failed && !f.over && (state == State::Error || (state == State::Loading && f.age > 180))) {
        f.failed = f.over = broken = true;
        platform::log::Warn("terraria: worker {} (see terraria_worker/worker_console.log)", state == State::Error ? "stopped or reported an error" : "did not get ready");
    }
    const auto* head = f.worker->Head();
    // It counts its ticks also while idle: one that stands still hangs, and a boss that never appears is no fight.
    if (head && state != State::Loading && head->tick == f.workerTick) f.stalled += dt; else f.stalled = 0;
    if (head) f.workerTick = head->tick;
    if (!f.failed && !f.over && (f.stalled > 20 || f.absent >= 5)) {
        f.failed = f.over = broken = true;
        platform::log::Warn("terraria: worker {}", f.absent >= 5 ? "never showed the boss" : "hangs");
    }
    if (!f.failed && !f.begun && (state == State::Idle || state == State::Gone || state == State::Won) && f.worker->CommandDone() && head) {
        f.floorY = head->floorY; f.centreX = head->centreX;
        if (!f.arena.Load((f.cache / "arena.bin").wstring())) { f.arena = {}; platform::log::Warn("terraria: arena.bin unreadable, floor only"); }
        const auto [x, y] = f.Source({at->x, at->y + kPlayerCentre, at->z});
        f.worker->SetPlayer(x, y, 0, 0, 1, (*hp)[0], (*hp)[1], false, false);
        f.worker->Begin(f.boss, f.difficulty);
        f.begun = true; f.gate = {}; f.leash = {}; f.lure = {}; f.titleAge = 0; f.fx.Reset(f.boss, f.title, f.floorY);
        platform::log::Info("terraria: {} begins after {:.1f} s", f.key, f.age);
    }
    std::erase_if(f.receivers, [](const Receiver& r) { return !r.body.valid(); });
    ServiceSpawns(f, dt);
    ServiceJump(f, dt, *at);
    if (const auto yaw = game::Yaw(player)) f.facing = std::sin(*yaw) * right.x + std::cos(*yaw) * right.z > 0 ? -1 : 1;  // Plane::FacingYaw
    if (f.begun && !f.failed) {
        if (f.seen && dt > 0) {
            // Smoothed over a few frames: bosses lead their dashes by it. Source px per tick.
            const float k = 1 / (f.metres * dt * 60), blend = .35f;
            const float along = (at->x - f.last.x) * right.x + (at->z - f.last.z) * right.z;
            if (std::abs(along) < 2 && std::abs(at->y - f.last.y) < 2) { f.vx += (along * k - f.vx) * blend; f.vy += (-(at->y - f.last.y) * k - f.vy) * blend; }
        }
        f.last = *at; f.seen = true;
        const auto [x, y] = f.Source({at->x, at->y + kPlayerCentre, at->z});
        const auto [seenX, seenY] = f.lure.Step(dt, f.boss, f.frame, x, y, f.grounded, f.floorY, f.metres);
        f.worker->SetPlayer(seenX, seenY, f.vx, f.vy, f.facing, (*hp)[0], (*hp)[1], false, f.gate.pause > 0);
        if (f.worker->CommandDone()) {
            const auto before = f.frame.tick;
            if (f.worker->Read(f.frame) && f.frame.tick != before) { f.trails.Add(f.frame); f.fx.Watch(f.frame, x); }
            ReadHits(f);
            f.titleAge += dt;
            const auto now = f.worker->GetState();
            if (const auto life = feel::Life(f.boss, f.frame); life > 0 && f.lifePeak > 0) {
                if (life < f.lastLife) f.killed = 0;
                f.lastLife = life;
                f.lastShare = float(double(std::max<int64_t>(0, life - f.killed)) / double(f.lifePeak));
            }
            if (f.resume < 1 && f.titleAge > .5f) {  // it left before: what it had lost then is gone again
                int sent = 0;
                for (const auto& n : f.frame.npcs)
                    if (feel::Counts(f.boss, n) && n.Hittable() && sent++ < 60) f.worker->Hit(n, std::clamp(int(float(n.life) * (1 - f.resume)), 1, std::max(1, n.life - 1)), 1);
                f.resume = 1;
            }
            const bool won = !f.over && now == State::Won, real = feel::RealWin(f.boss, f.lastShare);
            if (won && real) { f.over = true; f.life = 0; f.fx.OnDefeated(); platform::log::Info("terraria: {} defeated", f.key); }
            // A boss that flew away is no victory: it comes back with the life it had.
            const bool lost = !f.over && now == State::Running && f.leash.Step(dt, f.boss, f.frame, x, y, f.metres);
            if (lost) f.worker->EndFight();
            if (!f.over && (now == State::Gone || (won && !real) || lost)) {
                f.absent = f.lifePeak > 0 ? 0 : f.absent + 1;
                f.begun = false; f.resume = std::clamp(f.lastShare, .02f, 1.f); f.lifePeak = f.lastLife = f.killed = 0; f.frame = {}; f.departures++;
                platform::log::Info("terraria: {} left ({}), comes back with {:.0f} % life", f.key, f.departures, f.resume * 100);
            }
        }
        PlaceReceivers(f, dt, x, y);
        ServiceHurts(f, dt, *at);
        ServiceAudio(f);
        f.fx.Player(x, f.Source(*at).second, (*hp)[0], f.sinceStrike < .6f, f.grounded);
        if (f.over && (f.overFor += dt) > kEndPause) {
            if (f.music) { audio::StopVoice(f.music); f.music = 0; }
            for (auto& r : f.receivers) Release(r.body);
            f.receivers.clear();
        }
    } else { f.last = *at; f.seen = true; }
    f.fx.Tick(dt);
    if (const auto [side, up] = f.fx.Shake(); side != 0 || up != 0) arena2d::SetCameraShake(side, up);
    BuildTiles(f, dt);
    Publish(f, camera);
}

bool Available() {
    if (broken) return false;
    try {
        const auto s = Folders(Config(), nlohmann::json::object());
        std::error_code ec;
        return fs::exists(fs::path(s.tml) / "tModLoader.dll", ec) && fs::exists(fs::path(s.tml) / "dotnet/dotnet.exe", ec) &&
               fs::exists(fs::path(s.content) / "Images", ec) && fs::exists(fs::path(s.save) / "Mods/NightreignBridge.tmod", ec);
    } catch (const std::exception&) { return false; }
}
void Warm(const std::string& key) {
    if (fight || warm || broken) return;
    try {
        std::string why;
        const auto setup = Folders(Config(), ReadJson(root / "data/arenas" / ("terraria_" + key + ".json")));
        warm = Launch(setup, why);
        warmSetup = setup;
        if (warm) platform::log::Info("terraria: worker warming up for {}", key);
        else { broken = true; platform::log::Warn("terraria: no worker: {}", why); }
    } catch (const std::exception& e) { broken = true; platform::log::Warn("terraria: no worker: {}", e.what()); }
}
void Cool() { if (warm) { warm.reset(); platform::log::Info("terraria: unused worker ended"); } }
void SetBudget(float hp, float hit) { budgetHp = hp; budgetHit = hit; }
void SetHpGuard(bool on) { hpGuard = on; }
std::optional<FightProgress> GetProgress() {
    if (!fight || fight->failed) return {};
    const auto& f = *fight;
    return FightProgress{f.over ? 0.f : f.resume < 1 ? f.resume : f.lifePeak > 0 ? float(double(f.life) / double(f.lifePeak)) : 1.f, f.over};
}

std::optional<float> SupportHeight(const Vec3& feet) {
    if (!fight) return {};
    if (fight->arena.tiles.empty()) return fight->origin.y;  // still loading: the floor alone
    const auto [x, y] = fight->Source(feet);
    const auto top = fight->arena.Support(x, y, kHalfBody, fight->dropping);
    if (!top) return {};
    return fight->World(x, *top).y;
}
std::optional<float> JumpVelocity() {
    const float v = jumpVelocity.load(std::memory_order_relaxed);
    return std::isnan(v) ? std::nullopt : std::optional(v);
}
bool CommitMotion(uintptr_t physics, Vec3& candidate) {
    std::lock_guard lock(motionMutex);
    for (const auto& m : motions) if (m.physics == physics) { candidate = m.target; return true; }
    return false;
}
bool ProxyVelocity(uintptr_t proxy, float dt, Vec3& velocity) {
    if (!std::isfinite(dt) || dt <= 0 || dt > .2f) return false;
    std::lock_guard lock(motionMutex);
    for (const auto& m : motions) {
        if (proxy != game::Read<uintptr_t>(m.physics + 0x98).value_or(0) && proxy != game::Read<uintptr_t>(m.physics + 0xA0).value_or(0)) continue;
        const auto at = game::Read<Vec3>(m.physics + 0x70);
        if (!at) return false;
        velocity = {(m.target.x - at->x) / dt, (m.target.y - at->y) / dt, (m.target.z - at->z) / dt};
        return true;
    }
    return false;
}
bool IsProxy(uintptr_t chr) {
    return fight && ((fight->host.chr && fight->host.chr == chr) || std::any_of(fight->receivers.begin(), fight->receivers.end(), [&](const Receiver& r) { return r.body.chr == chr; }));
}
std::string Report() {
    if (!fight) return "no Terraria fight";
    const auto& f = *fight;
    std::string out = std::format("{} worker state {} tick {}, {} npcs, {} projectiles, {} receivers, host {}, grounded {}", f.key, unsigned(f.worker->GetState()), f.frame.tick,
                                  f.frame.npcs.size(), f.frame.projectiles.size(), f.receivers.size(), f.host.valid(), f.grounded);
    for (const auto& r : f.receivers) if (r.exposed) out += std::format(" [npc {} slot {} life {}]", r.npc.type, r.npc.slot, r.npc.life);
    return out;
}
void DebugHit(int damage) {
    if (fight) for (auto& r : fight->receivers)
        if (r.exposed) if (const auto hp = game::Hp(r.body.chr)) { game::SetHp(r.body.chr, (*hp)[0] - damage); return; }
}

// Sky, walls and tiles stand behind the player, in the depth-tested world pass. Render thread.
static void DrawScenery(const View& v, float aspect) {
    if (!v.scenery) return;
    const auto& s = *v.scenery; const auto& c = v.camera;
    const Vec3 to{v.centre.x - c.position.x, v.centre.y - c.position.y, v.centre.z - c.position.z};
    const float distance = to.x * c.forward.x + to.y * c.forward.y + to.z * c.forward.z, tangent = std::tan(c.fov * .5f);
    if (!(distance > 1) || !(tangent > 0) || !(s.metres > 0)) return;
    scene::Camera eye;
    eye.x = s.centreX - (to.x * v.right.x + to.z * v.right.z) / s.metres; eye.y = s.floorY + to.y / s.metres;
    eye.halfH = distance * tangent / s.metres; eye.halfW = eye.halfH * aspect;

    static scene::Mesh mesh; static std::vector<Size> sizes; static std::vector<unsigned long long> ids;  // kept for their memory
    static std::weak_ptr<const scene::Scene> complete;                                                   // announced already
    sizes.assign(s.files.size(), {}); ids.assign(s.files.size(), 0);
    bool all = s.whole && s.asked;
    for (size_t i = 0; i < s.files.size(); i++) {
        if (s.files[i].empty()) continue;
        const auto t = platform::overlay::GetTexture(s.files[i]);
        if (t.id) { ids[i] = t.id; sizes[i] = {t.width, t.height}; } else all = false;
    }
    s.scene->Compose(eye, float(double(GetTickCount64() % 86400000) / 1000), sizes, mesh);

    platform::overlay::WorldFrame frame;
    const float camera[16] = {c.right.x, c.right.y, c.right.z, tangent, c.up.x, c.up.y, c.up.z, aspect,
                              c.forward.x, c.forward.y, c.forward.z, 0, c.position.x, c.position.y, c.position.z, 0};
    std::copy(std::begin(camera), std::end(camera), frame.camera);
    frame.nearZ = std::min(c.nearZ, c.farZ);
    frame.vertices.resize(mesh.vertices.size());
    for (size_t i = 0; i < mesh.vertices.size(); i++) {
        const auto& p = mesh.vertices[i];
        // Depth only decides what hides what: every point keeps its place in the picture.
        const float z = distance + p.depth, k = s.metres * z / distance, x = (p.x - eye.x) * k, y = (eye.y - p.y) * k;
        frame.vertices[i] = {c.position.x + c.right.x * x + c.up.x * y + c.forward.x * z, c.position.y + c.right.y * x + c.up.y * y + c.forward.y * z,
                             c.position.z + c.right.z * x + c.up.z * y + c.forward.z * z, p.u, p.v, p.r, p.g, p.b, p.a};
    }
    frame.indices = mesh.indices;
    const auto bodies = [&](const std::vector<Quad>& list, float back) {
        for (const auto& q : list) {
            const auto t = platform::overlay::GetTexture(q.texture);
            if (!t.id) continue;
            const auto base = unsigned(frame.vertices.size());
            const auto lit = [&](unsigned shift) { return scene::LitBy(1) * float(q.color >> shift & 255) / 255.f; };
            for (int i = 0; i < 4; i++) {  // the same place in the picture, just behind the tiles
                const float z = (q.at[i].x - c.position.x) * c.forward.x + (q.at[i].y - c.position.y) * c.forward.y + (q.at[i].z - c.position.z) * c.forward.z;
                const float k = z > 1 ? (z + back) / z : 1.f;
                frame.vertices.push_back({c.position.x + (q.at[i].x - c.position.x) * k, c.position.y + (q.at[i].y - c.position.y) * k, c.position.z + (q.at[i].z - c.position.z) * k,
                                          i == 0 || i == 3 ? q.u0 : q.u1, i < 2 ? q.v0 : q.v1, lit(IM_COL32_R_SHIFT), lit(IM_COL32_G_SHIFT), lit(IM_COL32_B_SHIFT), float(q.color >> IM_COL32_A_SHIFT & 255) / 255.f});
            }
            platform::overlay::WorldDraw d;
            d.textures[0] = t.id;
            for (int i : {0, 1, 2, 3, 4, 6, 7, 8, 16, 17}) d.material[i] = 1;
            d.material[5] = 2; d.first = unsigned(frame.indices.size()); d.count = 6;
            for (const unsigned i : {0u, 1u, 2u, 0u, 2u, 3u}) frame.indices.push_back(base + i);
            frame.draws.push_back(d);
        }
    };
    for (const auto& b : mesh.batches) {
        if (size_t(&b - mesh.batches.data()) == mesh.ground) bodies(v.digging, .7f);
        platform::overlay::WorldDraw d;
        d.textures[0] = b.sheet >= 0 ? ids[size_t(b.sheet)] : platform::overlay::WhiteTexture().id;
        for (int i : {0, 1, 2, 3, 4, 6, 7, 8, 16, 17}) d.material[i] = 1;  // as hollow_knight::DrawBehind: tint, alpha, boost, texture scale
        d.material[5] = 2;                                                 // the texture's own colour x the vertex colour
        d.blend = b.add ? 1 : 0; d.first = b.first; d.count = b.count;
        frame.draws.push_back(d);
    }
    bodies(v.bodies, 1.5f);  // the player's own depth hides them: nobody gets lost behind Moon Lord
    const bool announced = !complete.owner_before(s.scene) && !s.scene.owner_before(complete);
    if (all && !announced && platform::overlay::WorldPassReady()) {
        complete = s.scene;
        platform::log::Info("terraria: picture complete, {} sheets, {} triangles in {} draws, view {:.0f} x {:.0f} px", s.files.size(), mesh.indices.size() / 3, mesh.batches.size(), eye.halfW * 2, eye.halfH * 2);
    }
    platform::overlay::SubmitWorldBehind(std::move(frame));
}

void Draw() {
    std::shared_ptr<const View> v;
    { std::lock_guard lock(viewMutex); v = view; }
    if (!v) return;
    const auto size = ImGui::GetIO().DisplaySize;
    const auto& c = v->camera;
    screenAspect = size.x / std::max(1.f, size.y);
    DrawScenery(*v, screenAspect);

    auto* list = ImGui::GetBackgroundDrawList();
    for (const auto& q : v->sprites) {
        const auto t = platform::overlay::GetTexture(q.texture);
        if (!t.id) continue;
        ImVec2 p[4]; bool ok = true;
        for (int i = 0; i < 4 && ok; i++) if (const auto s = game::Project(c, q.at[i], size.x, size.y)) p[i] = {s->x, s->y}; else ok = false;
        if (ok) list->AddImageQuad(ImTextureRef(static_cast<ImTextureID>(t.id)), p[0], p[1], p[2], p[3], {q.u0, q.v0}, {q.u1, q.v0}, {q.u1, q.v1}, {q.u0, q.v1}, q.color);
    }
    auto* front = ImGui::GetForegroundDrawList();
    const auto text = [&](const std::string& s, float y, float scale, float alpha) {
        const auto w = ImGui::CalcTextSize(s.c_str());
        front->AddText(nullptr, ImGui::GetFontSize() * scale, {(size.x - w.x * scale) * .5f, size.y * y}, IM_COL32(238, 237, 228, int(255 * alpha)), s.c_str());
    };
    if (!v->note.empty()) text(v->note, .3f, 1.6f, 1);
    auto* target = list;
    const std::string* bound = nullptr; platform::overlay::Texture sheet{};  // neighbours share their sheet
    const auto draw = [&](bool hud) {
        fx::Draw(v->fx, hud, size.y,
            [&](float x, float y) {
                const float along = (x - v->centreX) * v->metres;
                return game::Project(c, {v->centre.x + v->right.x * along, v->centre.y + (v->floorY - y) * v->metres, v->centre.z + v->right.z * along}, size.x, size.y);
            },
            [&](const std::string& name, const std::array<float, 8>& p, const fx::Quad& q) {
                if (bound != &name) { bound = &name; sheet = name.empty() ? platform::overlay::WhiteTexture() : platform::overlay::GetTexture(SheetPath(v->cache, name)); }
                if (sheet.id) target->AddImageQuad(ImTextureRef(static_cast<ImTextureID>(sheet.id)), {p[0], p[1]}, {p[2], p[3]}, {p[4], p[5]}, {p[6], p[7]}, {q.u0, q.v0}, {q.u1, q.v0}, {q.u1, q.v1}, {q.u0, q.v1}, IM_COL32(q.r, q.g, q.b, q.a));
            },
            [&](const fx::Label& l, float x, float y, float height) {
                const float k = height / ImGui::GetFontSize();
                const auto w = ImGui::CalcTextSize(l.text);
                const ImVec2 at{l.centred ? x - w.x * k / 2 : x, y - height / 2};
                target->AddText(nullptr, height, {at.x + 2, at.y + 2}, IM_COL32(0, 0, 0, l.a), l.text);
                target->AddText(nullptr, height, at, IM_COL32(l.r, l.g, l.b, l.a), l.text);
            });
    };
    draw(false);
    target = front;
    draw(true);
}
}  // namespace nbl::lab::terraria
