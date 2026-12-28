// TerrariaFxTests                                              pure checks (CTest)
// TerrariaFxTests --picture <cache/textures> <out.bmp> <npc> <seconds after death> [life]   the effects over a plain sky, 1920 x 1080
#include "lab/terraria_fx.hpp"
#include <windows.h>
#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <map>
using namespace nbl::lab::terraria;
namespace fs = std::filesystem;
static int failures = 0;
#define CHECK(x) do { if (!(x)) { std::printf("FAILED line %d: %s\n", __LINE__, #x); failures++; } } while (0)

static Npc Body(int slot, int type, float x, float y, int life, int max) {
    Npc n{}; n.slot = slot; n.type = type; n.width = 100; n.height = 110; n.life = life; n.lifeMax = max; n.realLife = -1; n.x = x; n.y = y; n.scale = 1; n.flags = 2; n.direction = 1; n.frameCount = 6; n.frameY = 0;
    return n;
}
static size_t Shown(const fx::Effects& e) { return size_t(std::count_if(e.Numbers().begin(), e.Numbers().end(), [](const auto& n) { return n.alive; })); }

static void Pure() {
    const SheetSize none = [](const std::string&) -> std::optional<Size> { return {}; };
    const SheetSize all = [](const std::string&) -> std::optional<Size> { return Size{1000, 120}; };
    fx::Scene scene;
    { fx::Effects e; e.Tick(1); e.Watch({}, 0); e.Build(scene, none, ".", 1.78f, 2, true, 1, 1); CHECK(scene.world.empty() && !scene.sheets); }  // before a fight
    fx::Effects e; e.Reset(4, "Eye of Cthulhu", 1000);
    Frame f; f.npcs = {Body(3, 4, 500, 500, 2800, 2800)};
    e.Watch(f, 500);
    CHECK(e.Line() == "Eye of Cthulhu has awoken!");
    // numbers: rapid hits add up, later ones and other bodies get their own
    CHECK(!e.Strong(20) && !e.Strong(22) && e.Strong(60));
    e.OnHit(3, 4, 500, 500, 20, false, 1); e.Tick(.05f); e.OnHit(3, 4, 500, 500, 25, false, 1);
    CHECK(Shown(e) == 1 && std::any_of(e.Numbers().begin(), e.Numbers().end(), [](const auto& n) { return n.alive && n.value == 45; }));
    CHECK(e.Flash(3) > .9f && e.Flash(4) == 0);
    for (int i = 0; i < 24; i++) e.Tick(1 / 60.f);
    CHECK(e.Flash(3) == 0);
    e.OnHit(3, 4, 500, 500, 60, true, 1); CHECK(Shown(e) == 2);
    e.Build(scene, none, ".", 1.78f, 1.9f, true, 2000, 2800);
    CHECK(!scene.world.empty() && scene.worldText.size() == 2 && scene.hudText.size() == 3 && scene.hud.size() == 2);  // no pictures: plain shapes, own font
    e.Build(scene, none, ".", 1.78f, 1.9f, false, 2000, 2800); CHECK(scene.hud.empty() && scene.hudText.size() == 1);  // an expedition: the line only
    for (int i = 0; i < 400; i++) e.Tick(1 / 60.f);
    CHECK(Shown(e) == 0 && e.Count() == 0 && std::abs(e.Shake()[0]) < .001f);
    // flash finds the struck body's sprite, not its afterimage
    e.OnHit(3, 4, 500, 500, 20, false, 1);
    Sprite s; s.sheet = "NPC_4"; s.corner = {450, 445, 550, 445, 550, 555, 450, 555};
    CHECK(e.FlashOf(s) > .9f); s.a = 90; CHECK(e.FlashOf(s) == 0); s.a = 255; s.sheet = "NPC_40"; CHECK(e.FlashOf(s) == 0);
    // a body that leaves unhurt is no death; one that was struck down is
    Frame gone;
    fx::Effects left; left.Reset(4, "Eye of Cthulhu", 1000); left.Watch(f, 500); left.Watch(gone, 500); CHECK(left.Count() == 0);
    fx::Effects died; died.Reset(4, "Eye of Cthulhu", 1000); f.npcs[0].life = 15; died.Watch(f, 500); died.OnHit(3, 4, 500, 500, 20, false);
    const auto before = died.Count(); died.Watch(gone, 500); CHECK(died.Count() >= before + 60);
    died.OnDefeated(); CHECK(died.Line() == "Eye of Cthulhu has been defeated!");
    // the last Twin gets the great burst
    fx::Effects twins; twins.Reset(125, "The Twins", 1000);
    Frame two; two.npcs = {Body(1, 125, 100, 100, 5, 100), Body(2, 126, 300, 100, 50, 100)}; two.npcs[0].width = two.npcs[0].height = 40;
    twins.Watch(two, 0); twins.OnHit(1, 125, 100, 100, 10, false); Frame one; one.npcs = {two.npcs[1]}; twins.Watch(one, 0);
    CHECK(twins.Line() == "The Twins have awoken!" && twins.Count() > 20);
    // projectiles: sparks when stopped early, none for those that faded, four at most
    fx::Effects shots; shots.Reset(134, "The Destroyer", 1000);
    Frame fire; for (int i = 0; i < 9; i++) { Projectile p{}; p.slot = i; p.type = 100; p.damage = 20; p.timeLeft = 100; p.x = float(i * 10); p.vx = 8; fire.projectiles.push_back(p); }
    shots.Watch(fire, 0); shots.Watch(gone, 0); CHECK(shots.Count() == 28);
    for (auto& p : fire.projectiles) p.timeLeft = 2;
    fx::Effects faded; faded.Reset(134, "The Destroyer", 1000); faded.Watch(fire, 0); faded.Watch(gone, 0); CHECK(faded.Count() == 0);
    // the player: only a strike's loss shows; a real fall raises dust
    fx::Effects me; me.Reset(4, "x", 1000);
    me.Player(0, 1000, 500, false, true); me.Player(0, 1000, 450, false, true); CHECK(Shown(me) == 0);
    me.Player(0, 1000, 400, true, true); CHECK(Shown(me) == 1); for (int i = 0; i < 200; i++) me.Tick(1 / 60.f);
    me.Player(0, 800, 400, false, false); me.Player(0, 1000, 400, false, true); CHECK(me.Count() > 0);
    // limits and cost
    fx::Effects many; many.Reset(4, "Eye of Cthulhu", 1000); f.npcs[0].life = 2800; many.Watch(f, 500);
    many.Build(scene, all, ".", 1.78f, 1.9f, true, 1, 1);
    CHECK(!many.TakeFresh().empty() && many.TakeFresh().empty());
    double worst = 0, sum = 0; int runs = 0;
    for (int i = 0; i < 600; i++) {
        for (int k = 0; k < 6; k++) many.OnHit(k + i % 7, 4, 500, 500, 500, true, 1);
        many.OnDeath(f.npcs[0], true); many.OnJump(1, 1);
        CHECK(many.Count() <= fx::kParticles);
        const auto t = std::chrono::steady_clock::now();
        many.Tick(1 / 60.f); many.Build(scene, all, ".", 1.78f, 1.9f, true, 1000, 2800);
        const double ms = std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - t).count();
        worst = std::max(worst, ms); sum += ms; runs++;
    }
    for (const auto& q : scene.world) for (const float v : q.at) CHECK(std::isfinite(v));
    std::printf("full load: %.3f ms average, %.3f worst, %zu quads\n", sum / runs, worst, scene.world.size() + scene.hud.size());
    CHECK(sum / runs < .3);
}

struct Sheet { int w = 0, h = 0; std::vector<uint8_t> px; };
static int Picture(const fs::path& textures, const fs::path& file, int boss, float after, int life) {
    constexpr int W = 1920, H = 1080; constexpr float zoom = 1.9f, left = 500 - W / 2 / zoom, top = 600 - H / 2 / zoom;
    std::map<std::string, Sheet> sheets;
    const auto sheet = [&](const std::string& name) -> const Sheet& {
        auto [it, fresh] = sheets.try_emplace(name);
        if (fresh) {
            std::ifstream in(textures / (name + ".etdi"), std::ios::binary); char magic[4]; uint32_t w = 0, h = 0;
            if (in.read(magic, 4) && in.read(reinterpret_cast<char*>(&w), 4) && in.read(reinterpret_cast<char*>(&h), 4)) { it->second.w = int(w); it->second.h = int(h); it->second.px.resize(size_t(w) * h * 4); in.read(reinterpret_cast<char*>(it->second.px.data()), std::streamsize(it->second.px.size())); }
        }
        return it->second;
    };
    const SheetSize size = [&](const std::string& n) -> std::optional<Size> { const auto& s = sheet(n); return s.w ? std::optional(Size{s.w, s.h}) : std::nullopt; };
    fx::Effects e; e.Reset(boss, boss == 4 ? "Eye of Cthulhu" : "Terraria Boss " + std::to_string(boss), 760);
    Frame f; f.npcs = {Body(3, boss, 560, 500, life, 2800)}; fx::Scene scene; Trails trails;
    if (const auto s = size("NPC_" + std::to_string(boss))) f.npcs[0].width = std::min(160, s->width), f.npcs[0].height = std::min(160, s->height);
    e.Watch(f, 500); e.Build(scene, size, textures, 16 / 9.f, zoom, true, life, 2800);
    const auto wait = [&](float t) { for (; t > 0; t -= 1 / 60.f) e.Tick(1 / 60.f); };
    wait(.4f); e.OnJump(380, 700); e.OnPlayerHurt(420, 735, 123); wait(.1f); e.OnProjectileEnd(83, 330, 640, 8, 1); e.OnProjectileEnd(102, 700, 700, 2, 4);
    e.OnHit(3, boss, 530, 540, 23, false, 1); wait(.12f); e.OnHit(3, boss, 540, 500, 88, true, 1); wait(.05f);
    if (after > 0) { e.OnHit(3, boss, 530, 540, 5000, false, 1); e.Watch({}, 500); e.OnDefeated(); f.npcs.clear(); wait(after); }
    for (int i = 0; i < 40; i++) e.Build(scene, size, textures, 16 / 9.f, zoom, true, life, 2800);
    std::vector<uint8_t> img(size_t(W) * H * 3);
    for (int y = 0; y < H; y++) for (int x = 0; x < W; x++) { auto* o = &img[(size_t(H - 1 - y) * W + size_t(x)) * 3]; const bool ground = float(y) / zoom + top > 760; o[0] = uint8_t(ground ? 50 : 70 + y / 14); o[1] = uint8_t(ground ? 70 : 34 + y / 20); o[2] = uint8_t(ground ? 80 : 26 + y / 24); }
    const auto draw = [&](const std::string& name, const std::array<float, 8>& c, float u0, float v0, float u1, float v1, int r, int g, int b, int a, bool white) {
        const Sheet* k = name.empty() ? nullptr : &sheet(name);
        if (k && !k->w) return;
        const float ax = c[2] - c[0], ay = c[3] - c[1], bx = c[6] - c[0], by = c[7] - c[1], det = ax * by - ay * bx;
        if (std::abs(det) < .01f) return;
        const auto [lx, hx] = std::minmax({c[0], c[2], c[4], c[6]}); const auto [ly, hy] = std::minmax({c[1], c[3], c[5], c[7]});
        for (int y = std::max(0, int(ly)); y < std::min(H, int(hy) + 1); y++) for (int x = std::max(0, int(lx)); x < std::min(W, int(hx) + 1); x++) {
            const float dx = float(x) + .5f - c[0], dy = float(y) + .5f - c[1], u = (dx * by - dy * bx) / det, v = (dy * ax - dx * ay) / det;
            if (u < 0 || v < 0 || u >= 1 || v >= 1) continue;
            uint8_t plain[4] = {255, 255, 255, 255}; const uint8_t* q = plain;
            if (k) q = &k->px[(size_t(std::clamp(int((v0 + (v1 - v0) * v) * float(k->h)), 0, k->h - 1)) * size_t(k->w) + size_t(std::clamp(int((u0 + (u1 - u0) * u) * float(k->w)), 0, k->w - 1))) * 4];
            const int al = q[3] * a / 255; auto* o = &img[(size_t(H - 1 - y) * W + size_t(x)) * 3];
            const int rgb[3] = {(white ? 255 : q[2]) * b / 255, (white ? 255 : q[1]) * g / 255, (white ? 255 : q[0]) * r / 255};
            for (int i = 0; i < 3; i++) o[i] = uint8_t((o[i] * (255 - al) + rgb[i] * al) / 255);
        }
    };
    for (const auto& s : BuildSprites(f, trails, size, {500, 739})) {
        std::array<float, 8> c; for (size_t i = 0; i < 8; i++) c[i] = (s.corner[i] - (i % 2 ? top : left)) * zoom;
        draw(s.sheet, c, s.u0, s.v0, s.u1, s.v1, s.r, s.g, s.b, s.a, false);
        if (const float k = e.FlashOf(s); k > 0) draw(s.sheet, c, s.u0, s.v0, s.u1, s.v1, 255, 255, 255, int(170 * k), true);
    }
    draw("", {(490 - left) * zoom, (718 - top) * zoom, (510 - left) * zoom, (718 - top) * zoom, (510 - left) * zoom, (760 - top) * zoom, (490 - left) * zoom, (760 - top) * zoom}, 0, 0, 1, 1, 30, 30, 34, 255, false);
    struct Point { float x, y; };
    int labels = 0;
    for (const bool hud : {false, true}) fx::Draw(scene, hud, float(H), [&](float x, float y) { return std::optional(Point{(x - left) * zoom, (y - top) * zoom}); },
             [&](const std::string& name, const std::array<float, 8>& p, const fx::Quad& q) { draw(name, p, q.u0, q.v0, q.u1, q.v1, q.r, q.g, q.b, q.a, false); },
             [&](const fx::Label&, float, float, float) { labels++; });
    BITMAPFILEHEADER fh{0x4D42, DWORD(54 + img.size()), 0, 0, 54}; BITMAPINFOHEADER ih{40, W, H, 1, 24, 0, 0, 0, 0, 0, 0};
    std::ofstream o(file, std::ios::binary);
    o.write(reinterpret_cast<char*>(&fh), sizeof(fh)).write(reinterpret_cast<char*>(&ih), sizeof(ih)).write(reinterpret_cast<char*>(img.data()), std::streamsize(img.size()));
    std::printf("npc %d: %zu particles, %zu + %zu quads, %d lines without letters\n", boss, e.Count(), scene.world.size(), scene.hud.size(), labels);
    return o ? 0 : 1;
}
int main(int argc, char** argv) {
    if (argc >= 6 && std::string(argv[1]) == "--picture") return Picture(argv[2], argv[3], std::atoi(argv[4]), float(std::atof(argv[5])), argc > 6 ? std::atoi(argv[6]) : 1900);
    Pure();
    std::printf(failures ? "%d failed\n" : "terraria effects: ok\n", failures);
    return failures ? 1 : 0;
}
