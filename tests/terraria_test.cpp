// TerrariaTests                                   pure checks (CTest)
// TerrariaTests --scene <cache> <out.bmp> [metres right] [metres up] [seconds]   the DLL's own scenery triangles, with the world pass's maths
// TerrariaTests --fight <root> <npc id> <seconds> <out dir> [strike damage]   real worker, scripted player, frames as .bmp
#include "lab/terraria_core.hpp"
#include "terraria_replay.hpp"
#include "lab/terraria_scene.hpp"
#include <chrono>
#include "lab/terraria_feel.hpp"
#include <windows.h>
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <map>
#include <string>
#include <tuple>
#include <vector>
using namespace nbl::lab::terraria;
namespace fs = std::filesystem;
static int failures = 0;
#define CHECK(x) do { if (!(x)) { std::printf("FAILED line %d: %s\n", __LINE__, #x); failures++; } } while (0)

// One jump from the floor at a frame rate: {apex, seconds until the feet are back}. second < 0: no air jump.
static std::pair<float, float> Arc(float fps, float press, float second) {
    feel::Jumper j; float y = 0, apex = 0, t = 0; const float dt = 1 / fps;
    for (int i = 0; i < int(fps * 4); i++, t += dt) {
        const bool down = t < press || (second >= 0 && t >= second && t < second + .3f);
        j.Step(dt, down, y <= 0 && !j.Rising());
        if (i && y <= 0 && !j.Rising()) break;
        y = std::max(0.f, y + (j.active ? j.speed : 0) * dt); apex = std::max(apex, y);
    }
    return {apex, t};
}
static void Feel() {
    for (const float fps : {30.f, 60.f, 144.f}) {
        const auto full = Arc(fps, .3f, -1), tap = Arc(fps, .03f, -1), two = Arc(fps, .3f, .45f);
        std::printf("jump at %3.0f fps: full %.2f m in %.2f s, tap %.2f m, with the air jump %.2f m in %.2f s\n", double(fps), double(full.first), double(full.second), double(tap.first), double(two.first), double(two.second));
        CHECK(full.first > 3.36f + .3f && full.first < 4.4f && full.second < 1.15f);  // one jump: the next row, 7 tiles up
        CHECK(tap.first > 1 && tap.first < 2.5f && two.first > 6.72f);                // two: two rows
    }
    const float dt = 1 / 60.f; feel::Jumper j;
    j.Step(dt, false, true); j.Step(dt, false, false);
    CHECK(j.Step(dt, true, false) == feel::Jump::Ground);  // a moment after the edge it is still the ground jump
    j.Step(dt, false, false); CHECK(j.Step(dt, true, false) == feel::Jump::Air);
    j.Step(dt, false, false); CHECK(j.Step(dt, true, false) == feel::Jump::None);
    CHECK(j.Step(dt, true, true) == feel::Jump::Ground);  // pressed just before landing
    j = {}; for (int i = 0; i < 12; i++) j.Step(dt, false, false, -4); CHECK(j.active && j.speed < -4);  // walked off
    j = {}; j.Step(dt, false, true); j.Drop(); CHECK(!j.Rising() && j.Step(dt, true, false) == feel::Jump::Air);
    CHECK(feel::StickDown(3000, -30000) && !feel::StickDown(-23000, -23000) && !feel::StickDown(0, -9000));
    feel::HurtGate g; CHECK(!g.Take()); g.Step(3.1f); CHECK(g.Take() && !g.Take()); g.Step(1.3f); CHECK(!g.Take()); g.Step(.15f); CHECK(g.Take());
    const Hurt spike{1, 0, 961, 26, 1, 0}, claw{0, 0, 668, 20, 1, 0}; g = {}; g.Step(4); CHECK(g.Take(spike)); g.Step(1.5f); CHECK(!g.Take(spike) && g.Open(claw)); g.Step(1); CHECK(g.Take(spike));
    CHECK(feel::NativeHit(20, 10, 350) == 200 && std::abs(feel::NativeHit(100, 10, 350) - 595) < .1f);
    Npc n{}; n.type = 4; n.width = n.height = 100; n.realLife = -1; n.life = 10; n.x = 1000; n.y = 500;
    CHECK(feel::Touches(n, 1050, 500) && !feel::Touches(n, 1062, 500)); n.alpha = 255; CHECK(!feel::Touches(n, 1000, 500)); n.alpha = 0;
    // Drawn over the player: the receiver stands in front of the side they face. Far off: at the near edge, at their height.
    auto [ax, ay] = feel::Aim(1000, 500, -1, .03f); auto at = feel::Stand(n, ax, ay, 10, 10);
    CHECK(at.first < 970 && at.first >= 960 && at.second == 500);
    std::tie(ax, ay) = feel::Aim(400, 520, 1, .03f); at = feel::Stand(n, ax, ay, 10, 10); CHECK(at.first == 960 && at.second == 520);
    Frame f; f.npcs = {n}; f.npcs[0].type = 134; f.npcs[0].realLife = f.npcs[0].slot = 3; CHECK(feel::Life(134, f) == 10);
    f.npcs = {n, n}; f.npcs[0].type = 397; f.npcs[0].ai[0] = -2; f.npcs[1].type = 398; CHECK(feel::Life(398, f) == 10);
    CHECK(!feel::RealWin(13, .8f) && feel::RealWin(13, .1f));
    feel::Lure lure; Frame sky; CHECK(lure.Step(.1f, 636, sky, 100, 900, true, 929, .03f).second == 900);
    CHECK(lure.Step(.1f, 636, sky, 100, 700, false, 929, .03f).second == 900 && lure.Step(.1f, 636, sky, 100, 950, false, 929, .03f).second == 950);  // not after a jump, down at once
    sky.projectiles.resize(1); auto& shot = sky.projectiles[0]; shot = {}; shot.damage = 10; shot.width = shot.height = 10; shot.x = 300; shot.y = 700; shot.vx = -40;
    CHECK(lure.Step(.1f, 636, sky, 100, 700, false, 929, .03f).second == 700);  // a shot on its way: the real place
    CHECK(lure.Step(.1f, 50, {}, 100, 600, false, 929, .03f).second == 600);
    feel::Leash l; f.npcs[1].x = 1000; for (int i = 0; i < 11; i++) CHECK(!l.Step(1, 398, f, 3000, 500, .03f)); l.Step(1, 398, f, 3000, 500, .03f); CHECK(l.Step(1, 398, f, 3000, 500, .03f));
    CHECK(!l.Step(1, 398, f, 1100, 500, .03f));
}
static void Pure() {
    Feel();
    AirJump j;
    CHECK(!j.Update(true, true));     // the ground jump itself
    CHECK(!j.Update(false, true));    // still held
    CHECK(!j.Update(false, false));
    CHECK(j.Update(false, true));     // second press in the air
    j.Update(false, false);
    CHECK(!j.Update(false, true));    // only one
    j.Update(true, false); j.Update(false, false);
    CHECK(j.Update(false, true));     // given back by landing
    Worker relative; std::string why;
    CHECK(!relative.Start({L"C:\\x", L"extracted", L"C:\\x", L"C:\\x", {}, {}, {}, {}}, why) && !relative.Running());
    CHECK(!relative.Start({L"C:\\none", L"C:\\none", L"C:\\none", L"C:\\none", {}, {}, {}, {}}, why) && why.find("not installed") != std::string::npos);
    ArenaGrid g; g.width = 4; g.height = 10; g.tiles.resize(40);
    g.tiles[3 * 4 + 1].solid = 2;                                     // a platform tile at row 3
    for (int i = 0; i < 4; i++) g.tiles[size_t(9 * 4 + i)].solid = 1;  // floor at row 9
    CHECK(g.Support(24, 10, 5, false) == 48.f && g.Support(24, 10, 5, true) == 144.f && g.Support(56, 10, 5, false) == 144.f);
    CHECK(g.Support(24, 60, 5, false) == 144.f && !g.Support(200, 10, 5, false));
    Flight fly; fly.Launch(8);
    for (int i = 0; i < 30; i++) fly.Step(1 / 60.f, 20, 18, false);
    CHECK(fly.active && fly.speed < 0); fly.Step(1 / 60.f, 20, 18, true); CHECK(!fly.active);
    DamageScale scale; scale.nativePerSource = 4;
    CHECK(scale.Convert(1, 10) == 2 && scale.Convert(1, 10) == 3 && scale.Convert(2, 3) == 0);
    CHECK(NearestStrike({{175, 7}, {300, 8}, {600, 9}}, 320) == 8 && NearestStrike({}, 5) == -1);
    HitPools pools;
    CHECK(pools.Take(3, 1.f) && !pools.Take(3, 1.05f) && pools.Take(4, 1.05f) && pools.Take(3, 1.2f));
    Npc n{}; n.type = 1; n.width = 20; n.height = 20; n.realLife = -1; n.scale = 1; n.frameCount = 2; n.frameY = 1; n.x = 100; n.y = 50; n.life = 5;
    CHECK(n.Hittable() && n.Pool() == 0);
    Frame f; f.npcs = {n};
    const auto s = BuildSprites(f, {}, [](const std::string&) { return std::optional<Size>({40, 80}); });
    CHECK(s.size() == 1 && s[0].v0 == .5f && s[0].v1 == 1.f);
    CHECK(std::abs(s[0].corner[5] - (50 + 10 + 4)) < .01f && std::abs(s[0].corner[0] - 80) < .01f);  // stands on the box, centred
    Frame grid; grid.npcs = {n}; grid.npcs[0].type = 668; grid.npcs[0].frameY = 7; grid.npcs[0].direction = 1;
    const auto cell = BuildSprites(grid, {}, [](const std::string&) { return std::optional<Size>({500, 500}); });
    CHECK(cell.size() == 1 && std::abs(cell[0].u0 - .2f) < .001f && std::abs(cell[0].v0 - .4f) < .001f);  // column 1, row 2
    // Skeletron's hand hangs on two bones, drawn behind both; without the bone sheet only the bodies are left.
    Frame arm; arm.npcs = {n, n}; arm.npcs[0].type = 35; arm.npcs[1].type = 36; arm.npcs[1].slot = 1; arm.npcs[1].x = 300; arm.npcs[1].ai[0] = -1;
    const auto bones = BuildSprites(arm, {}, [](const std::string&) { return std::optional<Size>({26, 98}); });
    CHECK(bones.size() == 4 && bones[0].sheet == "Arm_Bone" && bones[1].sheet == "Arm_Bone" && bones[3].sheet == "NPC_35");
    CHECK(BuildSprites(arm, {}, [](const std::string& s) { return s[0] == 'N' ? std::optional<Size>({40, 80}) : std::nullopt; }).size() == 2);
    // Deerclops' and Queen Slime's sheets look the other way than everybody else's.
    grid.npcs[0].direction = -1;
    const auto turned = BuildSprites(grid, {}, [](const std::string&) { return std::optional<Size>({500, 500}); });
    CHECK(turned.size() == 1 && turned[0].u0 > turned[0].u1 && cell[0].u0 < cell[0].u1);
    auto any = [](const std::string&) { return std::optional<Size>({100, 120}); };
    auto count = [&](const Frame& x, const Trails& t, const char* sheet) { int k = 0; for (const auto& q : BuildSprites(x, t, any)) k += q.sheet == sheet; return k; };
    // Moon Lord: torso twice, upper arm per hand, body before hands before head.
    Frame moon; moon.npcs = {n, n, n, n};
    for (int i = 0; i < 4; i++) { auto& m = moon.npcs[size_t(i)]; m.slot = i; m.type = i == 0 ? 398 : i == 3 ? 396 : 397; m.flags = 4; m.frameY = 0; m.ai[2] = i == 2; m.ai[3] = 0; }
    CHECK(count(moon, {}, "Extra_13") == 2 && count(moon, {}, "Extra_14") == 2 && count(moon, {}, "Extra_15") == 2 && count(moon, {}, "NPC_396") == 1);
    const auto lord = BuildSprites(moon, {}, any);
    auto place = [&](const char* sheet) { return std::find_if(lord.begin(), lord.end(), [&](const Sprite& q) { return q.sheet == sheet; }) - lord.begin(); };
    CHECK(place("NPC_398") < place("NPC_397") && place("NPC_397") < place("NPC_396"));
    // King Slime: ninja inside, crown on top.
    Frame king; king.npcs = {n}; king.npcs[0].type = 50;
    const auto slime = BuildSprites(king, {}, any);
    CHECK(slime.size() == 3 && slime[0].sheet == "Ninja" && slime[1].sheet == "NPC_50" && slime[2].sheet == "Extra_39");
    // The twins' sinew is drawn once, under both; the lights of a worm are light and worms belong behind the ground.
    Frame twins; twins.npcs = {n, n}; twins.npcs[0].type = 125; twins.npcs[1].type = 126; twins.npcs[1].slot = 1; twins.npcs[1].x = 400;
    const auto pair = BuildSprites(twins, {}, any);
    CHECK(!pair.empty() && pair[0].sheet == "Chain12" && count(twins, {}, "Chain12") == 10);
    Frame worm; worm.npcs = {n}; worm.npcs[0].type = 134; worm.npcs[0].frameCount = 1;
    const auto segment = BuildSprites(worm, {}, any);
    CHECK(segment.size() == 2 && segment[0].behind && !segment[0].light && segment[1].sheet == "Dest1" && segment[1].light);
    // Afterimages: only bodies that have them, never across a jump, gone with the body.
    Trails tail; Frame move = twins; move.npcs.resize(1);
    for (int i = 0; i < 20; i++) { move.tick = uint32_t(i); move.npcs[0].x += 10; tail.Add(move); }
    CHECK(tail.points[0].size() == 10 && tail.points[0][1].x == move.npcs[0].x - 10 && count(move, tail, "NPC_125") == 6);
    move.npcs[0].x += 2000; tail.Add(move); CHECK(tail.points[0].size() == 1);
    move.npcs.clear(); tail.Add(move); CHECK(tail.points.empty());
    Frame ray; ray.projectiles.resize(1); auto& sun = ray.projectiles[0]; sun = {}; sun.type = 923; sun.scale = 1; sun.identity = 5; sun.frameCount = 2;
    Trails sky; for (uint32_t i = 0; i < 80; i++) { ray.tick = i; sky.Add(ray); }
    CHECK(sky.shots[5].born == 0 && sky.shots[5].points.size() == 1 && count(ray, sky, "Projectile_923") == 4);
    ray.projectiles.clear(); ray.tick++; sky.Add(ray); CHECK(sky.shots.empty());
    Frame beam; beam.projectiles.resize(1); beam.projectiles[0] = {}; beam.projectiles[0].type = 455; beam.projectiles[0].alpha = 255; beam.projectiles[0].scale = 1; beam.projectiles[0].width = 400;
    CHECK(count(beam, {}, "Projectile_455") == 1 && count(beam, {}, "Extra_21") > 0 && count(beam, {}, "Extra_22") == 1);  // seen although its alpha says hidden
    beam.projectiles[0].type = 719; CHECK(BuildSprites(beam, {}, any).empty());
    // No sheet, no quad, no fault.
    CHECK(BuildSprites(moon, {}, [](const std::string&) -> std::optional<Size> { return std::nullopt; }).empty());
    f.npcs[0].flags = 4;
    CHECK(BuildSprites(f, {}, [](const std::string&) { return std::optional<Size>({40, 80}); }).empty());
}

struct Sheet { int w = 0, h = 0; std::vector<uint8_t> px; };
static int Fight(const fs::path& root, int boss, float seconds, const fs::path& dir, int damage) {
    constexpr int W = 1280, H = 720;
    fs::create_directories(dir);
    const fs::path cache = (root / "extracted/terraria/cache").make_preferred();
    std::map<std::string, Sheet> sheets;
    auto sheet = [&](const std::string& name) -> Sheet& {
        auto [it, fresh] = sheets.try_emplace(name);
        if (fresh || !it->second.w)  // unpacked on first use: may still be on its way
            if (std::ifstream in(cache / "textures" / (name + ".etdi"), std::ios::binary); in) {
                char magic[4]; uint32_t w = 0, h = 0;
                in.read(magic, 4).read(reinterpret_cast<char*>(&w), 4).read(reinterpret_cast<char*>(&h), 4);
                it->second = {int(w), int(h), std::vector<uint8_t>(size_t(w) * h * 4)};
                in.read(reinterpret_cast<char*>(it->second.px.data()), std::streamsize(it->second.px.size()));
            }
        return it->second;
    };
    Worker worker; std::string why;
    if (!worker.Start({L"C:\\Program Files (x86)\\Steam\\steamapps\\common\\tModLoader", (root / "extracted/terraria/worker").make_preferred().wstring(),
        L"C:\\Program Files (x86)\\Steam\\steamapps\\common\\Terraria\\Content", cache.wstring(), {}, {}, {}, {}}, why)) { std::printf("%s\n", why.c_str()); return 1; }
    const auto began = GetTickCount64();
    while (worker.GetState() == State::Loading && GetTickCount64() - began < 60000) Sleep(20);
    if (worker.GetState() != State::Idle) { std::printf("worker state %u\n", unsigned(worker.GetState())); return 1; }
    std::printf("worker ready %.1f s\n", double(GetTickCount64() - began) / 1000);
    const float floor = worker.Head()->floorY; float x = worker.Head()->centreX, y = floor - 21, vy = 0;
    worker.SetPlayer(x, y, 0, 0, 1, 400, 400, false, false);
    worker.Begin(boss, 0);
    while (!worker.CommandDone() && worker.Running()) Sleep(1);
    ArenaGrid arena; arena.Load((cache / "arena.bin").wstring());
    constexpr float M = .03f; const float left0 = worker.Head()->centreX - 19.5f / M, right0 = worker.Head()->centreX + 19.5f / M;
    Frame f; Trails trails; HitPools pools; feel::Jumper jump; feel::HurtGate gate; feel::Lure lure; uint32_t last = 0; int ticks = 0, shots = 0, hurts = 0, sounds = 0, strikes = 0, doubles = 0; int64_t life0 = 0, life = 0;
    int reach = 0, inView = 0, seen = 0, taken = 0, rejected = 0, way = 1, facing = 1, dodge = 0, roll = -60, rolls = 0, rolled = 0; float swing = 0, top = 0, nativeTaken = 0; std::map<int, int> by;
    const auto start = GetTickCount64();
    while (GetTickCount64() - start < uint64_t(seconds * 1000) && worker.GetState() == State::Running) {
        if (!worker.Read(f) || f.tick == last) { Sleep(1); continue; }
        last = f.tick; ticks++;
        // The player of the arena: runs at 5 m/s, keeps beside the boss, jumps when it is above or close, swings every .7 s in reach,
        // and rolls (.4 s without harm) three times out of four when a body is about to touch it.
        constexpr float dt = 1 / 60.f; const float t = float(ticks) * dt;
        const Npc* target = nullptr; float best = 1e9f;
        for (const auto& n : f.npcs) if (n.Hittable() && !n.Hidden()) if (const float d = feel::Distance(n, x, y); d < best) { best = d; target = &n; }
        if (ticks % 45 == 0) way = !target ? -way : best * M < .8f ? (target->x > x ? -1 : 1) : target->x > x ? 1 : -1;
        if (target) facing = target->x > x ? 1 : -1;
        if (roll > -40) roll--;
        else for (const auto& n : f.npcs) if (n.damage > 0 && !n.Hidden()) {
            Npc soon = n; soon.x += n.vx * 8; soon.y += n.vy * 8;
            if (!feel::Touches(soon, x, y)) continue;
            if (rolls++ % 4 != 3) { roll = 24; way = n.x > x ? -1 : 1; if (n.vx * float(way) > 3) way = -way; } else roll = 0;  // away, or through a charge
            break;
        }
        const float vx = float(way) * (roll > 0 ? 8.f : best * M < 1.6f && best * M > .8f ? .5f : 5.f) / M * dt;
        x = std::clamp(x + vx, left0, right0);
        const auto ground = arena.Support(x, y + 29, 10, dodge > 0); const float feet = y + 29, under = ground ? *ground : floor;
        const bool grounded = !jump.Rising() && feet > under - 1.7f;
        const bool above = target && target->y + float(target->height) / 2 < y - 20;
        const int beat = ticks % 100;
        const bool press = above ? beat < 18 || (beat > 26 && beat < 45) : ticks % 170 < 6;  // full jump, then the air jump near its top
        if (dodge > 0) dodge--; else if (grounded && under < floor - 20 && target && target->y > y + 120) { dodge = 12; jump.Drop(); }
        if (jump.Step(dt, press, grounded && !dodge) == feel::Jump::Air) doubles++;
        const float before = y;
        if (jump.active) y = std::min(y - jump.speed * dt / M, (jump.speed <= 0 && feet <= under + 4 ? under : floor) - 29); else y = under - 29;
        top = std::max(top, (floor - 29 - y) * M);
        gate.Step(dt);
        const auto [seenX, seenY] = lure.Step(dt, boss, f, x, y, grounded, floor, M);
        worker.SetPlayer(seenX, seenY, vx, y - before, facing, 400, 400, false, gate.pause > 0);
        trails.Add(f);
        life = feel::Life(boss, f); life0 = std::max(life0, life);
        const auto [ax, ay] = feel::Aim(x, y, facing, M);
        // A sword of 2 m around the middle of the swing.
        std::vector<const Npc*> hit; bool shown = false;
        const float eye = std::min(y + 29, floor) - 3.7f / M;
        for (const auto& n : f.npcs) {
            if (n.Hittable() && !n.Hidden() && feel::Distance(n, ax, ay) * M < 1.3f) hit.push_back(&n);
            if (feel::Counts(boss, n)) shown |= std::abs(n.y - eye) * M < 9.4f + float(n.height) * M / 2;
        }
        seen += life > 0; inView += shown; reach += !hit.empty();
        if ((swing -= dt) <= 0 && !hit.empty()) { swing = .7f; strikes++; for (const auto* n : hit) if (pools.Take(n->Pool(), t, .4f)) worker.Hit(*n, damage, facing); }
        for (const auto& h : worker.TakeHurts()) {
            hurts++;
            const auto n = std::find_if(f.npcs.begin(), f.npcs.end(), [&](const Npc& k) { return k.slot == h.slot && k.type == h.type; });
            if (!h.kind && (n == f.npcs.end() || !feel::Touches(*n, x, y))) { rejected++; continue; }
            if (gate.Take(h)) { if (roll > 0) { rolled++; continue; } taken++; nativeTaken += float(h.damage); by[h.kind * 1000 + h.type]++; }
        }
        sounds += int(worker.TakeSounds().size());
        if (ticks % 90 != 0 || shots >= 12) continue;
        std::vector<uint8_t> img(size_t(W) * H * 3);
        for (size_t i = 0; i < img.size(); i += 3) { img[i] = 70; img[i + 1] = 45; img[i + 2] = 40; }
        const float left = x - W / 2.f, top = floor - 560;
        auto box = [&](float x0, float y0, float x1, float y1, uint8_t r, uint8_t g, uint8_t b) {
            for (int py = std::max(0, int(y0 - top)); py < std::min(H, int(y1 - top)); py++)
                for (int px = std::max(0, int(x0 - left)); px < std::min(W, int(x1 - left)); px++) { auto* o = &img[(size_t(H - 1 - py) * W + size_t(px)) * 3]; o[0] = b; o[1] = g; o[2] = r; }
        };
        box(left, floor, left + W, floor + 200, 90, 90, 90);
        for (int r = 1; r <= 3; r++) box(left, floor - float(r) * 112, left + W, floor - float(r) * 112 + 6, 120, 90, 60);
        box(x - 10, y - 21, x + 10, y + 21, 240, 240, 240);
        for (const auto& s : BuildSprites(f, trails, [&](const std::string& n) -> std::optional<Size> { auto& k = sheet(n); return k.w ? std::optional<Size>({k.w, k.h}) : std::nullopt; }, {x, y})) {
            const Sheet& k = sheet(s.sheet); const auto& c = s.corner;
            const float ax = c[2] - c[0], ay = c[3] - c[1], bx = c[6] - c[0], by = c[7] - c[1], det = ax * by - ay * bx;
            if (std::abs(det) < .01f) continue;
            const auto [lx, hx] = std::minmax({c[0], c[2], c[4], c[6]}); const auto [ly, hy] = std::minmax({c[1], c[3], c[5], c[7]});
            for (int py = std::max(0, int(ly - top)); py < std::min(H, int(hy - top) + 1); py++)
                for (int px = std::max(0, int(lx - left)); px < std::min(W, int(hx - left) + 1); px++) {
                    const float dx = float(px) + left - c[0], dy = float(py) + top - c[1], u = (dx * by - dy * bx) / det, v = (dy * ax - dx * ay) / det;
                    if (u < 0 || v < 0 || u >= 1 || v >= 1) continue;
                    const int tx = std::clamp(int((s.u0 + (s.u1 - s.u0) * u) * float(k.w)), 0, k.w - 1), ty = std::clamp(int((s.v0 + (s.v1 - s.v0) * v) * float(k.h)), 0, k.h - 1);
                    const uint8_t* q = &k.px[(size_t(ty) * size_t(k.w) + size_t(tx)) * 4]; const int a = q[3] * s.a / 255;
                    auto* o = &img[(size_t(H - 1 - py) * W + size_t(px)) * 3];
                    o[0] = uint8_t((o[0] * (255 - a) + q[2] * s.b / 255 * a) / 255); o[1] = uint8_t((o[1] * (255 - a) + q[1] * s.g / 255 * a) / 255); o[2] = uint8_t((o[2] * (255 - a) + q[0] * s.r / 255 * a) / 255);
                }
        }
        BITMAPFILEHEADER fh{0x4D42, DWORD(54 + img.size()), 0, 0, 54}; BITMAPINFOHEADER ih{40, W, H, 1, 24, 0, 0, 0, 0, 0, 0};
        std::ofstream o(dir / ("npc" + std::to_string(boss) + "_" + std::to_string(shots++) + ".bmp"), std::ios::binary);
        o.write(reinterpret_cast<char*>(&fh), sizeof(fh)).write(reinterpret_cast<char*>(&ih), sizeof(ih)).write(reinterpret_cast<char*>(img.data()), std::streamsize(img.size()));
    }
    const float minutes = std::max(.01f, float(ticks) / 3600);
    std::printf("boss %d state %u %.0f s life %lld -> %lld | rolled through %d, in reach %.0f %%, swings %.0f a minute | hit %.1f times a minute, mean source %.0f (%d contacts seen, %d not touching) | in view %.0f %% | highest %.1f m, %d air jumps, %d sounds, %d pictures | by", boss, unsigned(worker.GetState()), double(ticks) / 60,
        (long long)life0, (long long)life, rolled, 100. * reach / std::max(1, ticks), double(float(strikes) / minutes), double(float(taken) / minutes), double(nativeTaken / float(std::max(1, taken))), hurts, rejected, 100. * inView / std::max(1, seen), double(top), doubles, sounds, shots);
    for (const auto& [k, v] : by) std::printf(" %s%d x%d", k >= 1000 ? "projectile " : "npc ", k % 1000, v);
    std::printf("\n");
    return life0 > 0 && ticks > 60 ? 0 : 1;
}
static void SceneChecks() {
    namespace sc = nbl::lab::terraria::scene;
    std::string why;
    const std::string good = R"({"schema":1,"boss":4,"theme":"forest","day":false,"floor_y":160,"centre_x":80,"half_width":80,
        "sky":{"top":[10,20,40],"bottom":[60,70,120],"stars":true,"body":{"sheet":"Moon_0","src":[0,0,50,50],"x":0.7,"y":0.2,"scale":1.0}},
        "light":{"ambient":[200,210,255],"glow":[{"x":80,"y":150,"radius":120,"color":[255,200,120],"flicker":0.1}]},
        "backgrounds":[{"sheet":"Background_7","src":[0,0,1024,600],"parallax":0.15,"base_y":200,"scale":2.0,"repeat":true,"color":[255,255,255,255]}],
        "props":[{"sheet":"Tree_Tops_0","src":[0,0,80,80],"x":10,"y":20,"layer":"front","color":[255,255,255,255],"sway":2.0}],
        "liquid":[{"x":0,"y":150,"w":64,"h":32,"kind":"lava"}],"ambient":[{"kind":"leaves","rate":1.0}]})";
    const auto d = sc::Parse(good, 4, why);
    CHECK(d.given && why.empty() && d.theme == "forest" && d.floorY == 160 && d.backgrounds.size() == 1 && d.props.size() == 1 && d.props[0].front);
    CHECK(d.glow.size() == 1 && d.liquid.size() == 1 && d.liquid[0].kind == 1 && d.particles.size() == 1 && d.body.sheet == "Moon_0" && std::abs(d.ambient[2] - 1) < .001f);
    CHECK(!sc::Parse(good, 50, why).given && why == "made for another boss");
    // Every cut and many damaged bytes: no crash, no throw.
    for (size_t i = 0; i < good.size(); i++) CHECK(!sc::Parse(good.substr(0, i), 4, why).given);
    for (size_t i = 0; i < good.size(); i++) { auto bad = good; bad[i] = "x9\"[-{"[i % 6]; const auto k = sc::Parse(bad, 4, why); (void)sc::Scene({}, k); }
    CHECK(!sc::Parse("", 4, why).given && !sc::Parse("[]", 4, why).given && !sc::Parse("{\"schema\":2,\"boss\":4}", 4, why).given);
    CHECK(!sc::Load(L"C:/none/scene.json", 4, why).given && why == "no scene.json");
    const auto odd = sc::Parse(R"({"schema":1,"boss":4,"floor_y":1e99,"centre_x":-5,"sky":7,"light":{"ambient":[0,0,0],"glow":[{"radius":-4},3]},
        "backgrounds":[{"sheet":"../../x"},{"sheet":"A","src":[0,0,0,0]},{"sheet":"B","scale":-3,"src":[0,0,1e30,4]},{"sheet":"C","scale":0}],
        "props":[{"sheet":"T"},{"sheet":"T","x":"a","y":1}],"liquid":[{"w":-1}],"ambient":[{"kind":"fish"}]})", 4, why);
    CHECK(odd.given && odd.floorY <= 200000 && odd.backgrounds.size() == 1 && odd.backgrounds[0].scale > 0 && odd.ambient[0] > .1f && odd.liquid.empty() && odd.particles.empty() && odd.props.size() == 1);
    // A floor of stone at row 10 of 14, one slope; the sheet is not there yet, then it is.
    ArenaGrid g; g.width = 10; g.height = 14; g.tiles.resize(140);
    for (int y = 10; y < 14; y++) for (int x = 0; x < 10; x++) { auto& t = g.tiles[size_t(y * 10 + x)]; t.tile = 2; t.solid = 1; }
    g.tiles[10 * 10 + 5].shape = 1; g.tiles[3].solid = 1;  // and an invisible tile that carries the player
    const sc::Scene s(g, d);
    CHECK(s.Tiles() == 41);
    sc::Mesh m; const sc::Camera eye{80, 100, 400, 250};
    std::vector<Size> sizes(s.Sheets().size());
    const auto covered = [&](float x, float y) {  // something opaque of the arena is drawn there
        for (size_t i = 0; i + 2 < m.indices.size(); i += 3) {
            const auto &a = m.vertices[m.indices[i]], &b = m.vertices[m.indices[i + 1]], &c = m.vertices[m.indices[i + 2]];
            if (a.depth > .5f || a.depth < .4f || a.a < 1) continue;
            const float e0 = (b.x - a.x) * (y - a.y) - (b.y - a.y) * (x - a.x), e1 = (c.x - b.x) * (y - b.y) - (c.y - b.y) * (x - b.x), e2 = (a.x - c.x) * (y - c.y) - (a.y - c.y) * (x - c.x);
            if ((e0 >= 0 && e1 >= 0 && e2 >= 0) || (e0 <= 0 && e1 <= 0 && e2 <= 0)) if (std::abs(e0) + std::abs(e1) + std::abs(e2) > 0) return true;
        }
        return false;
    };
    for (int pass = 0; pass < 2; pass++) {
        s.Compose(eye, 1.5f, sizes, m);
        CHECK((m.waiting == 0) == (pass == 1));
        for (float x = -300; x < 460; x += 7) CHECK(covered(x, 200) && covered(x, 330));  // ground everywhere, beside and below the grid too
        CHECK(covered(56, 5) && covered(82, 174) && !covered(94, 163));                    // the unseen tile, the slope's body, the air above it
        CHECK(std::all_of(m.indices.begin(), m.indices.end(), [&](unsigned i) { return i < m.vertices.size(); }));
        CHECK(std::all_of(m.vertices.begin(), m.vertices.end(), [](const sc::Vertex& v) { return std::isfinite(v.x + v.y + v.u + v.v + v.r + v.g + v.b + v.a) && v.r >= 0 && v.a >= 0 && v.a <= 1; }));
        unsigned next = 0; for (const auto& b : m.batches) { CHECK(b.first == next && b.count % 3 == 0); next += b.count; } CHECK(next == m.indices.size());
        for (auto& k : sizes) k = {1200, 900};
    }
    ArenaGrid none; const sc::Scene stand(none, sc::Plain(true));  // still loading: a floor all the same
    stand.Compose({0, -100, 500, 280}, 0, {}, m); CHECK(covered(0, 20) && covered(-480, 100) && covered(480, 3));
    CHECK(std::abs(sc::Tone(sc::ShownAs(.5f)) - .214f) < .01f && sc::LitBy(1) > sc::LitBy(.5f));
}

// Software copy of the overlay's world pass (bilinear, ACES, sRGB target), so the picture is what the DLL would show.
static int Picture(const fs::path& cache, const fs::path& out, float right, float up, float time) {
    namespace sc = nbl::lab::terraria::scene;
    constexpr int W = 1280, H = 720; constexpr float metres = .03f;
    ArenaGrid g; std::string why;
    if (!g.Load((cache / "arena.bin").wstring())) { std::printf("no arena.bin\n"); return 1; }
    auto d = sc::Load((cache / "scene.json").wstring(), 0, why);
    if (!d.given) {
        std::printf("plain scenery: %s\n", why.c_str()); d = sc::Plain(false);
        d.centreX = float(g.left * 16 + g.width * 8);
        for (int y = 0; y < g.height && !d.floorY; y++) { int n = 0; for (int x = 0; x < g.width; x++) n += g.tiles[size_t(y * g.width + x)].solid == 1; if (n > g.width * 9 / 10) d.floorY = float((g.top + y) * 16); }
    }
    const auto ms = [](auto a) { return std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - a).count(); };
    auto clock = std::chrono::steady_clock::now();
    const sc::Scene s(g, d); std::printf("built in %.1f ms, %zu tiles, %zu sheets\n", ms(clock), s.Tiles(), s.Sheets().size());
    std::vector<Sheet> sheets(s.Sheets().size()); std::vector<Size> sizes(sheets.size());
    for (size_t i = 0; i < sheets.size(); i++) {
        for (const auto& dir : {cache / "textures", cache / "../textures"}) if (std::ifstream in(dir / (s.Sheets()[i] + ".etdi"), std::ios::binary); in && !sheets[i].w) {
            char magic[4]; uint32_t w = 0, h = 0; in.read(magic, 4).read(reinterpret_cast<char*>(&w), 4).read(reinterpret_cast<char*>(&h), 4);
            sheets[i] = {int(w), int(h), std::vector<uint8_t>(size_t(w) * h * 4)}; in.read(reinterpret_cast<char*>(sheets[i].px.data()), std::streamsize(sheets[i].px.size())); sizes[i] = {int(w), int(h)};
        }
        if (!sheets[i].w) std::printf("missing %s\n", s.Sheets()[i].c_str());
    }
    const float halfH = 44.22f * std::tan(12.f * 3.14159265f / 180) / metres; const sc::Camera eye{d.centreX + right / metres, d.floorY - (3.7f + up) / metres, halfH * W / H, halfH};
    sc::Mesh m; s.Compose(eye, time, sizes, m);
    clock = std::chrono::steady_clock::now(); for (int i = 0; i < 200; i++) s.Compose(eye, time + float(i) / 60, sizes, m);
    std::printf("composed in %.3f ms, %zu vertices, %zu draws, %d waiting\n", ms(clock) / 200, m.vertices.size(), m.batches.size(), m.waiting);
    s.Compose(eye, time, sizes, m);
    const auto lin = [](float c) { return c <= .04045f ? c / 12.92f : std::pow((c + .055f) / 1.055f, 2.4f); };
    std::array<float, 256> table; for (int i = 0; i < 256; i++) table[size_t(i)] = lin(float(i) / 255);
    std::vector<float> img(size_t(W) * H * 3);
    const float zoom = H / (2 * halfH);
    for (const auto& b : m.batches) for (unsigned t = b.first; t < b.first + b.count; t += 3) {
        const sc::Vertex* v[3]; float x[3], y[3];
        for (size_t i = 0; i < 3; i++) { v[i] = &m.vertices[m.indices[t + i]]; x[i] = (v[i]->x - eye.x) * zoom + W / 2.f; y[i] = (v[i]->y - eye.y) * zoom + H / 2.f; }
        const float area = (x[1] - x[0]) * (y[2] - y[0]) - (y[1] - y[0]) * (x[2] - x[0]);
        if (std::abs(area) < 1e-4f) continue;
        const auto [lx, hx] = std::minmax({x[0], x[1], x[2]}); const auto [ly, hy] = std::minmax({y[0], y[1], y[2]});
        for (int py = std::max(0, int(ly)); py <= std::min(H - 1, int(hy)); py++) for (int px = std::max(0, int(lx)); px <= std::min(W - 1, int(hx)); px++) {
            const float cx = float(px) + .5f, cy = float(py) + .5f;
            const float w1 = ((cx - x[0]) * (y[2] - y[0]) - (cy - y[0]) * (x[2] - x[0])) / area, w2 = ((x[1] - x[0]) * (cy - y[0]) - (y[1] - y[0]) * (cx - x[0])) / area, w0 = 1 - w1 - w2;
            // Top-left rule stand-in: shared edges belong to one side only.
            if (w0 < 0 || w1 < 0 || w2 <= 0) continue;
            const auto mix = [&](auto f) { return f(*v[0]) * w0 + f(*v[1]) * w1 + f(*v[2]) * w2; };
            float c[4] = {mix([](auto& q) { return q.r; }), mix([](auto& q) { return q.g; }), mix([](auto& q) { return q.b; }), mix([](auto& q) { return q.a; })};
            if (b.sheet >= 0) {
                const auto& k = sheets[size_t(b.sheet)];
                const float u = mix([](auto& q) { return q.u; }) * float(k.w) - .5f, w = mix([](auto& q) { return q.v; }) * float(k.h) - .5f; const float fu = u - std::floor(u), fw = w - std::floor(w);
                float tex[4]{};
                for (int j = 0; j < 4; j++) {
                    const int tx = std::clamp(int(std::floor(u)) + (j & 1), 0, k.w - 1), ty = std::clamp(int(std::floor(w)) + (j >> 1), 0, k.h - 1); const float f = ((j & 1) ? fu : 1 - fu) * ((j >> 1) ? fw : 1 - fw);
                    for (size_t n = 0; n < 4; n++) tex[n] += f * float(k.px[(size_t(ty) * size_t(k.w) + size_t(tx)) * 4 + n]) / 255;
                }
                for (size_t n = 0; n < 3; n++) c[n] *= lin(tex[n]);
                c[3] *= tex[3];
            }
            float* o = &img[(size_t(py) * W + size_t(px)) * 3];
            const float q0 = c[0] * 1.67f, q1 = c[1] * 1.67f, q2 = c[2] * 1.67f;
            float n[3] = {q0 * .59719f + q1 * .35458f + q2 * .04823f, q0 * .07600f + q1 * .90834f + q2 * .01566f, q0 * .02840f + q1 * .13383f + q2 * .83777f};
            for (auto& e : n) e = (e * (e + .0245786f) - .000090537f) / (e * (.983729f * e + .4329510f) + .238081f);
            const float r[3] = {n[0] * 1.60475f - n[1] * .53108f - n[2] * .07367f, -n[0] * .10208f + n[1] * 1.10813f - n[2] * .00605f, -n[0] * .00327f - n[1] * .07276f + n[2] * 1.07602f};
            for (size_t i = 0; i < 3; i++) o[i] = std::min(1.f, o[i] * (b.add ? 1 : 1 - c[3]) + std::clamp(r[i], 0.f, 1.f) * c[3]);
        }
    }
    std::vector<uint8_t> px(img.size());
    for (int y = 0; y < H; y++) for (int x = 0; x < W; x++) for (int c = 0; c < 3; c++) {
        const float v = img[(size_t(y) * W + size_t(x)) * 3 + size_t(c)], e = v <= .0031308f ? v * 12.92f : 1.055f * std::pow(v, 1 / 2.4f) - .055f;
        px[(size_t(H - 1 - y) * W + size_t(x)) * 3 + size_t(2 - c)] = uint8_t(std::clamp(e, 0.f, 1.f) * 255 + .5f);
    }
    BITMAPFILEHEADER fh{0x4D42, DWORD(54 + px.size()), 0, 0, 54}; BITMAPINFOHEADER ih{40, W, H, 1, 24, 0, 0, 0, 0, 0, 0};
    std::ofstream o(out, std::ios::binary); o.write(reinterpret_cast<char*>(&fh), sizeof(fh)).write(reinterpret_cast<char*>(&ih), sizeof(ih)).write(reinterpret_cast<char*>(px.data()), std::streamsize(px.size()));
    return o ? 0 : 1;
}
int main(int argc, char** argv) {
    if (argc >= 4 && std::string(argv[1]) == "--scene") return Picture(argv[2], argv[3], argc > 4 ? float(std::atof(argv[4])) : 0, argc > 5 ? float(std::atof(argv[5])) : 0, argc > 6 ? float(std::atof(argv[6])) : 3);
    if ((argc == 6 || argc == 7) && std::string(argv[1]) == "--fight") return Fight(fs::absolute(argv[2]).lexically_normal(), std::atoi(argv[3]), float(std::atof(argv[4])), argv[5], argc == 7 ? std::atoi(argv[6]) : 30);
    if (argc >= 6 && std::string(argv[1]) == "--replay") { std::vector<int> at; for (int i = 5; i < argc; i++) at.push_back(std::atoi(argv[i])); return replay::Replay(argv[2], argv[3], argv[4], at); }
    Pure();
    SceneChecks();
    std::printf(failures ? "%d failed\n" : "terraria: ok\n", failures);
    return failures ? 1 : 0;
}
