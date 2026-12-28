#include "lab/terraria_fx.hpp"
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <utility>

namespace nbl::lab::terraria::fx {
namespace {
constexpr float kPi = 3.14159265f;
enum : uint16_t { kPlain, kDust, kBar, kFonts };  // first sheets; then head icons and gores by name
enum { kText, kCrit, kChat, kStack };
constexpr const char* kFontNames[4] = {"Font_Combat_Text", "Font_Combat_Crit", "Font_Mouse_Text", "Font_Item_Stack"};

// NPC.HitEffect: the dust a body throws, and its gores on death. Two dusts share evenly.
struct Look { int dust, other; uint32_t tint; };
// The slimes' own dust 4 is a dark grey that the game tints by adding light; the pale 212 gives the same colours by multiplying.
Look LookOf(int type) {
    switch (type) {
    case 1: case 50: case 535: return {212, 212, 0x4f9bff};
    case 657: return {212, 212, 0xe07cff};
    case 658: return {212, 212, 0x78a8ff};
    case 659: return {243, 243, 0xffffff};
    case 660: return {212, 212, 0xc890ff};
    case 13: case 14: case 15: case 222: return {18, 18, 0xffffff};
    case 35: case 36: return {26, 26, 0xffffff};
    case 127: case 128: case 129: case 130: case 131: case 134: case 135: case 136: case 139: return {6, 31, 0xffffff};
    case 245: case 246: case 247: case 248: case 249: return {148, 148, 0xffffff};
    case 262: return {166, 167, 0xffffff};
    case 263: case 264: case 265: return {167, 167, 0xffffff};
    case 371: return {212, 212, 0x70ffe0};
    case 396: case 397: case 398: case 400: case 401: return {229, 229, 0xffffff};
    case 454: case 455: case 456: case 457: case 458: case 459: case 521: return {16, 16, 0xffffff};
    case 636: return {67, 69, 0xffffff};
    default: return {5, 5, 0xffffff};
    }
}
bool Machine(int type) { return (type >= 125 && type <= 131) || (type >= 134 && type <= 136) || type == 139; }
std::vector<int> GoresOf(int type) {
    switch (type) {
    case 4: return {2, 2, 7, 7, 9, 9, 10, 10};
    case 125: return {2, 2, 7, 7, 9, 9, 146, 146};
    case 126: return {2, 2, 7, 7, 9, 9, 145, 145};
    case 5: return {6, 7};
    case 13: return {24, 25};
    case 14: return {26, 27};
    case 15: return {28, 29};
    case 35: return {54, 55, 56, 57, 57, 57};
    case 50: return {734};
    case 127: return {149, 150};
    case 128: case 129: case 130: case 131: return {147, 148};
    case 134: case 135: case 136: return {156};
    case 222: return {303, 304, 305, 306, 307, 308};
    case 245: return {368, 370, 368, 370, 360, 361, 362, 363, 364, 367, 366};
    case 249: return {365, 363, 362, 369, 371, 370};
    case 262: return {381, 382, 383, 384, 385, 386, 386, 387, 387};
    case 263: return {390, 391};
    case 264: return {388, 389};
    case 266: return {396, 397, 398, 399, 400, 401};
    case 267: return {402};
    case 370: return {576, 574, 575, 573, 574, 575};
    case 439: return {902, 903, 901, 901};
    case 636: return {1262, 1263, 1264, 1265, 1266, 1267, 1268, 1267, 1268};
    case 657: return {1259, 1259, 1258};
    case 660: return {1260, 1260};
    case 668: return {1274, 1274, 1272, 1273, 1273, 1270, 1271};
    default: return {};
    }
}
std::vector<int> HeadsOf(int boss) {  // NPCID.Sets.BossHeadTextures, second phases of GetBossHeadTextureIndex
    switch (boss) {
    case 4: return {0, 1};
    case 13: return {2};
    case 35: return {19};
    case 50: return {7};
    case 125: case 126: return {15, 16, 20, 21};
    case 127: return {18};
    case 134: return {25};
    case 222: return {14};
    case 245: return {5};
    case 262: return {11, 12};
    case 266: return {23};
    case 370: return {4};
    case 398: return {8};
    case 439: return {24};
    case 636: return {37};
    case 657: return {38};
    case 668: return {39};
    default: return {};
    }
}
struct Spark { int dust; uint32_t tint; bool blast; };
Spark SparkOf(int projectile) {
    switch (projectile) {
    case 83: case 84: case 100: return {235, 0xffffff, false};                         // eye, death and Prime lasers
    case 96: case 101: return {167, 0xffffff, false};                                  // cursed flames
    case 102: return {6, 0xffffff, true};                                             // Prime's bombs
    case 258: case 259: case 467: case 468: case 686: return {6, 0xffffff, false};     // fireballs
    case 275: case 276: return {166, 0xffffff, false};                                // Plantera's seeds
    case 277: return {167, 0xffffff, false};
    case 270: return {26, 0xffffff, false};                                           // skulls
    case 384: case 385: case 386: case 405: return {16, 0x90d8ff, false};              // sharknado bolts
    case 452: case 454: case 455: case 456: case 462: return {229, 0xffffff, false};   // Moon Lord
    case 464: case 465: case 466: case 490: case 526: return {67, 0xffffff, false};    // the cultist's ice and lightning
    case 719: return {18, 0xffffff, false};                                           // stingers
    case 872: case 873: case 874: case 919: case 923: case 924: return {69, 0xffffff, false};  // Empress
    case 920: case 921: case 922: case 926: return {212, 0xe07cff, false};               // Queen Slime
    case 961: case 962: return {67, 0xffffff, false};                                 // Deerclops' ice
    case 965: return {31, 0xffffff, false};
    default: return {31, 0xffffff, false};
    }
}
uint32_t Plain(int dust) {  // mean colour of the dust in Dust.png, for a cache without the sheet
    switch (dust) {
    case 4: return 0xb0b0b0; case 5: return 0x9a1010; case 6: return 0xfd6602; case 16: return 0x90b4fd; case 18: return 0x84942e;
    case 26: return 0x8c8c64; case 67: return 0x1778a3; case 69: return 0xc1169b; case 148: return 0x7a3812; case 166: return 0xcc5c9f;
    case 167: return 0x5c9206; case 212: return 0xa8b1be; case 229: return 0x2eeac9; case 235: return 0xff0000; case 243: return 0xb21e71;
    default: return 0xada794;
    }
}
void Turned(Quad& q, float x, float y, float halfW, float halfH, float rotation) {
    const float c = std::cos(rotation), s = std::sin(rotation), sx[4] = {-halfW, halfW, halfW, -halfW}, sy[4] = {-halfH, -halfH, halfH, halfH};
    for (size_t i = 0; i < 4; i++) { q.at[i * 2] = x + sx[i] * c - sy[i] * s; q.at[i * 2 + 1] = y + sx[i] * s + sy[i] * c; }
}
Quad Flat(float x, float y, float w, float h) { Quad q; q.at = {x, y, x + w, y, x + w, y + h, x, y + h}; return q; }
}  // namespace

bool Number::Step() {  // CombatText.Update
    age++;
    alpha += float(fade) * .05f;
    if (alpha <= .6f) fade = 1;
    if (alpha >= 1) { alpha = 1; fade = -1; }
    vy *= strong ? .92f * .92f : .92f;
    vx *= .93f;
    x += vx; y += vy;
    if (--left <= 0) {
        left = 0;
        scale -= strong ? .03f : .1f;
        if (strong) fade = -1;
        return alive = scale >= .1f;
    }
    if (strong) rotation += vx < 0 ? .001f : -.001f;
    scale = std::min(1.f, scale + .1f);
    shake = strong && age < 26 ? std::sin(float(age) * 2.4f) * 3.f * (1 - float(age) / 26) : 0;
    return true;
}

bool Step(Particle& p, float floor) {
    p.ticks++;
    p.x += p.vx; p.y += p.vy;
    if (p.gore) {
        if (!p.floats) {
            p.vy = std::min(p.vy + .2f, 16.f);
            if (p.y > floor && p.vy > 0) { p.y = floor; p.vy = p.vy > 2 ? p.vy * -.3f : 0; p.vx *= .9f; }
            p.rotation += p.vx * .05f;
        } else { p.vx *= .97f; p.vy *= .97f; p.rotation += p.vx * .02f; p.scale += .004f; }
        p.alpha = std::clamp(float(p.life - p.ticks) / 30, 0.f, 1.f);
        return p.ticks < p.life;
    }
    // Dust: noGravity slows down and shrinks faster.
    if (p.floats) { p.vx *= .92f; p.vy *= .92f; p.scale -= .04f; }
    else { p.vy += .1f; p.vx *= .99f; p.scale -= .015f; if (p.y > floor && p.vy > 0) { p.y = floor; p.vy = 0; p.vx *= .7f; p.scale -= .02f; } }
    p.rotation += p.vx * .5f;
    return p.scale > .1f;
}

std::vector<std::string> Effects::SheetsFor(int boss) {
    std::vector<std::string> out{"", "Dust", "UI_BossBar"};
    for (const auto* f : kFontNames) out.push_back(f);
    for (const int h : HeadsOf(boss)) out.push_back("NPC_Head_Boss_" + std::to_string(h));
    std::vector<int> gores{11, 12, 13, 61, 62, 63}, types{boss};
    switch (boss) {  // bodies that come with it
    case 125: case 126: types = {125, 126}; break;
    case 4: types = {4, 5}; break;
    case 13: types = {13, 14, 15}; break;
    case 127: types = {127, 128}; break;
    case 245: types = {245, 249}; break;
    case 262: types = {262, 263, 264}; break;
    case 266: types = {266, 267}; break;
    case 657: types = {657, 660}; break;
    default: break;
    }
    for (const int t : types) for (const int g : GoresOf(t)) gores.push_back(g);
    std::sort(gores.begin(), gores.end());
    gores.erase(std::unique(gores.begin(), gores.end()), gores.end());
    for (const int g : gores) out.push_back("Gore_" + std::to_string(g));
    return out;
}

void Effects::Reset(int boss, const std::string& title, float floor) {
    const auto random = random_;
    *this = Effects{};
    random_ = random; boss_ = boss; title_ = title; floor_ = floor;
    names_ = std::make_shared<const std::vector<std::string>>(SheetsFor(boss));
    sizes_.assign(names_->size(), {});
    seen_.assign(1200, 0);
}

float Effects::Random(float low, float high) {
    random_ ^= random_ << 13; random_ ^= random_ >> 17; random_ ^= random_ << 5;
    return low + (high - low) * float(random_ >> 8) / 16777215.f;
}
Particle& Effects::Add() {
    if (count_ < kParticles) return particles_[count_++] = {};
    size_t worst = 0; float least = 1e9f;  // the smallest dust makes room; gores last
    for (size_t i = 0; i < count_; i++)
        if (const float keep = particles_[i].gore ? 100 + particles_[i].alpha : particles_[i].scale; keep < least) { least = keep; worst = i; }
    return particles_[worst] = {};
}
void Effects::Dust(int dust, float x, float y, float vx, float vy, float scale, bool floats, uint32_t tint) {
    auto& p = Add();  // Dust.NewDust: a little spread, 80 to 120 % of the size
    p.x = x; p.y = y; p.vx = vx + Random(-1, 1); p.vy = vy + Random(-1, 1);
    p.scale = scale * Random(.9f, 1.3f); p.dust = uint16_t(dust); p.sheet = kDust; p.frame = uint8_t(std::min(2.f, Random(0, 3))); p.floats = floats;
    p.r = uint8_t(tint >> 16); p.g = uint8_t(tint >> 8); p.b = uint8_t(tint);
}
void Effects::Body(int type, float x, float y, float w, float h, int count, float vx, float vy, float speed, float scale) {
    const auto look = LookOf(type);
    for (int i = 0; i < count; i++) {
        const float angle = Random(0, 2 * kPi), fast = Random(.2f, 1) * speed;
        const bool other = i & 1;
        Dust(other ? look.other : look.dust, x + Random(-.5f, .5f) * w, y + Random(-.5f, .5f) * h, vx + std::cos(angle) * fast, vy + std::sin(angle) * fast, scale, look.dust == 6 && !other, look.tint);
    }
}
uint16_t Effects::SheetOf(const std::string& name) const {
    if (names_) for (size_t i = 1; i < names_->size(); i++) if ((*names_)[i] == name) return sizes_[i].width > 0 ? uint16_t(i) : uint16_t(0);
    return 0;
}
void Effects::Gore(int id, float x, float y, float vx, float vy, float scale, int life) {
    char name[16]; std::snprintf(name, sizeof(name), "Gore_%d", id);
    const bool cloud = (id >= 11 && id <= 13) || (id >= 61 && id <= 63);
    const auto sheet = SheetOf(name);
    if (!sheet) { if (cloud) for (int i = 0; i < 4; i++) Dust(id < 20 ? 16 : 31, x, y, vx, vy, 1.6f, true); return; }
    auto& p = Add();
    p.gore = true; p.floats = cloud; p.sheet = sheet; p.x = x; p.y = y; p.vx = vx; p.vy = vy; p.scale = scale;
    p.life = cloud ? 38 : life + int(Random(0, 50)); p.rotation = cloud ? Random(0, 2 * kPi) : 0;
}
void Effects::Shock(float metres) { shock_ = std::max(shock_, metres); }

bool Effects::Strong(int damage) {
    const float d = float(damage);
    const bool strong = usual_ > 0 && d >= usual_ * 1.5f;
    usual_ = usual_ > 0 ? usual_ + (d - usual_) * .12f : d;
    return strong;
}
void Effects::OnHit(int slot, int type, float x, float y, int damage, bool strong, int direction) {
    HitMark* mark = nullptr;
    for (auto& m : marks_) if (m.slot == slot && m.age < 1) mark = &m;
    if (!mark) { mark = &marks_[mark_++ % marks_.size()]; *mark = {}; mark->slot = slot; }
    int pool = slot;
    for (const auto& n : npcs_) if (n.slot == slot) pool = n.Pool();
    mark->pool = pool; mark->type = type; mark->damage += damage; mark->age = 0; mark->x = x; mark->y = y;
    Body(type, x, y, 22, 22, strong ? 18 : std::clamp(4 + damage / 12, 5, 11), float(direction) * 2, -1.4f, strong ? 3.6f : 2.2f, strong ? 1.5f : 1.2f);
    if (strong) Shock(.05f);
    Number* n = nullptr;
    for (auto& o : numbers_) if (o.alive && !o.hurt && o.slot == slot && o.age < 15) n = &o;
    if (n) {  // rapid hits add up in the number that is already there
        n->value += damage; n->strong |= strong; n->left = strong || n->strong ? 100 : 55; n->scale = std::min(n->scale, .8f); n->vy = std::min(n->vy, -2.f);
        return;
    }
    n = &*std::max_element(numbers_.begin(), numbers_.end(), [](const Number& a, const Number& b) { return (a.alive ? a.age : 100000) < (b.alive ? b.age : 100000); });
    *n = {};
    n->alive = true; n->slot = slot; n->value = damage; n->strong = strong; n->left = strong ? 100 : 60;
    n->x = x + Random(-18, 18); n->y = y - 16 + Random(-10, 10); n->vy = strong ? -12.f : -7.f;
    if (strong) { n->vx = Random(-1.25f, 1.25f); n->rotation = n->vx < 0 ? -.12f : .12f; }
}
void Effects::OnPlayerHurt(float x, float y, int damage) {
    for (int i = 0; i < 14; i++) Dust(5, x + Random(-10, 10), y + Random(-20, 20), Random(-2, 2), Random(-3, 0), 1.2f);
    Shock(.07f);
    auto& n = *std::max_element(numbers_.begin(), numbers_.end(), [](const Number& a, const Number& b) { return (a.alive ? a.age : 100000) < (b.alive ? b.age : 100000); });
    n = {};
    n.alive = n.hurt = true; n.value = damage; n.left = 70; n.x = x + Random(-8, 8); n.y = y - 30; n.vy = -7;
}
void Effects::OnDeath(const Npc& n, bool boss) {
    const float w = float(n.width) * n.scale, h = float(n.height) * n.scale;
    const bool segment = (n.type >= 13 && n.type <= 15) || (n.type >= 134 && n.type <= 136);
    boss = boss && !(segment && n.type != 13 && n.type != 134);
    Body(n.type, n.x, n.y, w, h, boss ? 80 : segment ? 8 : 16, n.vx * .3f, n.vy * .3f - 1.5f, boss ? 6.f : 3.f, boss ? 1.9f : 1.4f);
    if (Machine(n.type)) for (int i = 0; i < (boss ? 8 : 2); i++) Gore(61 + int(Random(0, 2.99f)), n.x + Random(-.4f, .4f) * w, n.y + Random(-.4f, .4f) * h, Random(-2, 2), Random(-2, 2));
    for (const int id : GoresOf(n.type))
        Gore(id, n.x + Random(-.3f, .3f) * w, n.y + Random(-.3f, .3f) * h, n.vx * .4f + Random(-5, 5), n.vy * .4f + Random(-7, 1), 1, boss ? 210 : 100);
    if (!boss) return;
    burst_ = true; bossDead_ = 0;
    auto& b = *std::min_element(blasts_.begin(), blasts_.end(), [](const Blast& p, const Blast& q) { return p.left < q.left; });
    b = {n.x, n.y, w, h, n.type, n.type == 398 ? 120 : 50};
    Shock(n.type == 398 ? .4f : .22f);
}
void Effects::OnJump(float x, float y) {  // the Cloud in a Bottle's puffs
    for (int i = 0; i < 3; i++) Gore(11 + i, x + float(i - 1) * 14, y - 4, float(i - 1) * .7f, .5f, .9f);
    for (int i = 0; i < 9; i++) Dust(16, x + Random(-14, 14), y, Random(-1, 1), Random(.2f, 1.5f), 1.4f, true);
}
void Effects::OnLand(float x, float y, float speed) {
    if (speed < 5) return;
    const int each = std::clamp(int(speed * .5f), 2, 6);
    for (int side = -1; side <= 1; side += 2)
        for (int i = 0; i < each; i++) Dust(31, x + float(side) * Random(2, 10), y - 3, float(side) * Random(1, 3), Random(-1, 0), 1.1f, true);
}
void Effects::OnProjectileEnd(int type, float x, float y, float vx, float vy) {
    const auto s = SparkOf(type);
    const float speed = std::hypot(vx, vy), back = speed > 0 ? -std::min(2.5f, speed * .3f) / speed : 0;
    for (int i = 0; i < (s.blast ? 14 : 7); i++) Dust(s.dust, x, y, vx * back + Random(-1.6f, 1.6f), vy * back + Random(-1.6f, 1.6f), s.blast ? 2.f : 1.3f, i & 1, s.tint);
    if (!s.blast) return;
    for (int i = 0; i < 3; i++) Gore(61 + i, x + Random(-12, 12), y + Random(-12, 12), Random(-1.5f, 1.5f), Random(-1.5f, 1.5f));
    Shock(.06f);
}
void Effects::OnSound(const std::string& name) {
    if (name.starts_with("Roar") || name.find("DeerclopsScream") != std::string::npos) Shock(.12f);
}
void Effects::OnDefeated() {
    if (defeated_) return;
    defeated_ = true;
    if (!burst_ && last_.type) OnDeath(last_, true);  // Moon Lord fades on his own long after the last hit
    line_ = title_ + (title_ == "The Twins" ? " have been defeated!" : " has been defeated!"); lineAge_ = 0;
}

void Effects::Watch(const Frame& f, float playerX) {
    if (seen_.empty()) return;
    // Bodies
    for (const auto& was : npcs_) {
        const Npc* now = nullptr;
        for (const auto& n : f.npcs) if (n.slot == was.slot && n.type == was.type) { now = &n; break; }
        if (now) continue;
        const int pool = was.Pool();
        int life = was.life, hurt = 0;
        for (const auto& n : npcs_) if (n.slot == pool) life = n.life;
        for (const auto& m : marks_) if (m.age < 1 && m.pool == pool) hurt += m.damage;
        const bool main = was.type == boss_ || (was.flags & 2) || (boss_ == 13 && was.type >= 13 && was.type <= 15);
        if (hurt > 0 && life <= hurt) {
            bool rest = false;  // worms and Twins: the great burst belongs to the last one
            if (main) for (const auto& n : f.npcs) rest |= n.type == was.type || (boss_ == 13 && n.type >= 13 && n.type <= 15);
            OnDeath(was, main && !rest);
        } else if (bossDead_ < 1) OnDeath(was, false);
    }
    // Projectiles: ended before their time and near enough to be seen.
    stamp_++;
    for (const auto& p : f.projectiles) if (p.slot >= 0 && size_t(p.slot) < seen_.size()) seen_[size_t(p.slot)] = stamp_;
    int ended = 0;
    for (const auto& was : projectiles_) {
        if (ended >= 4) break;
        if (was.slot < 0 || size_t(was.slot) >= seen_.size() || seen_[size_t(was.slot)] == stamp_) continue;
        const bool blast = SparkOf(was.type).blast;
        if (was.damage <= 0 || (!blast && (was.timeLeft <= 3 || std::hypot(was.vx, was.vy) < 1)) || std::abs(was.x - playerX) > 1100) continue;
        OnProjectileEnd(was.type, was.x, was.y, was.vx, was.vy);
        ended++;
    }
    for (const auto& n : f.npcs)
        if (n.type == boss_) {
            last_ = n;
            if (!arrived_) { arrived_ = true; line_ = title_ + (title_ == "The Twins" ? " have awoken!" : " has awoken!"); lineAge_ = 0; Shock(.1f); }
            break;
        }
    npcs_.assign(f.npcs.begin(), f.npcs.end());
    projectiles_.assign(f.projectiles.begin(), f.projectiles.end());
}
void Effects::Player(float x, float feet, int hp, bool struck, bool grounded) {
    if (struck && hp_ > 0 && hp < hp_) OnPlayerHurt(x, feet - 24, hp_ - hp);
    hp_ = hp;
    if (!grounded) { if (grounded_) fallFrom_ = feet; fallFrom_ = std::min(fallFrom_, feet); }
    else if (!grounded_) OnLand(x, feet, std::sqrt(std::max(0.f, feet - fallFrom_) * .8f));  // the fall's speed at .4 px per tick^2
    grounded_ = grounded;
}

void Effects::Step() {
    size_t kept = 0;
    for (size_t i = 0; i < count_; i++) if (fx::Step(particles_[i], floor_)) { if (kept != i) particles_[kept] = particles_[i]; kept++; }
    count_ = kept;
    for (auto& n : numbers_) if (n.alive) n.Step();
    for (auto& b : blasts_) if (b.left > 0) {
        b.left--;
        const float x = b.x + Random(-.6f, .6f) * b.w, y = b.y + Random(-.6f, .6f) * b.h;
        Body(b.type, x, y, 8, 8, 2, 0, -1, 3, 1.7f);
        if (b.left % 6 == 0) Gore(61 + b.left / 6 % 3, x, y, Random(-1, 1), Random(-1.5f, 0), 1.2f);
    }
    shake_ += 1.9f; shock_ = shock_ < .004f ? 0 : shock_ * .9f;
}
void Effects::Tick(float dt) {
    dt = std::clamp(std::isfinite(dt) ? dt : 0.f, 0.f, .1f);
    for (auto& m : marks_) m.age += dt;
    lineAge_ += dt; bossDead_ += dt; look_ -= dt;
    for (carry_ += dt * 60; carry_ >= 1; carry_ -= 1) Step();
}
float Effects::Flash(int slot) const {
    float best = 0;
    for (const auto& m : marks_) if (m.slot == slot) best = std::max(best, 1 - m.age / .12f);
    return best;
}
float Effects::FlashOf(const Sprite& s) const {
    if (s.a < 200 || !s.sheet.starts_with("NPC_")) return 0;  // afterimages are fainter
    float best = 0;
    for (const auto& m : marks_) {
        if (m.age >= .12f || s.sheet.compare(4, std::string::npos, std::to_string(m.type)) != 0) continue;
        const float x = (s.corner[0] + s.corner[4]) / 2, y = (s.corner[1] + s.corner[5]) / 2;
        for (const auto& n : npcs_)
            if (n.slot == m.slot && std::abs(n.x - x) < float(n.width) * .6f + 4 && std::abs(n.y - y) < float(n.height) * .6f + 4) best = std::max(best, 1 - m.age / .12f);
    }
    return best;
}
std::array<float, 2> Effects::Shake() const { return {shock_ * std::sin(shake_), shock_ * .8f * std::sin(shake_ * 1.37f + 1)}; }

std::vector<std::string> Effects::TakeFresh() { return std::exchange(fresh_, {}); }

float Effects::Width(const Font& f, const char* text) const {
    float x = 0; bool first = true;
    for (; *text; text++) {
        if (*text < 32 || *text > 126) continue;
        const auto& g = f.glyphs[size_t(*text - 32)];
        x += (first ? std::max(0.f, g.left) : g.left + f.spacing) + g.wide + g.right; first = false;
    }
    return x;
}
// x, y: anchor (0 left, .5 middle, 1 right) and the line's middle.
void Effects::Text(std::vector<Quad>& out, std::vector<Label>& plain, int font, const char* text, float x, float y, float scale, float rotation, float anchor, float outline, std::array<uint8_t, 4> color) const {
    const auto& f = fonts_[size_t(font)];
    const auto sheet = size_t(kFonts + font);
    if (!f.ok || sizes_[sheet].width <= 0) {
        Label l; l.x = x; l.y = y; l.size = (font == kCrit ? 34.f : 26.f) * scale; l.centred = anchor == .5f; l.r = color[0]; l.g = color[1]; l.b = color[2]; l.a = color[3];
        std::snprintf(l.text, sizeof(l.text), "%s", text);
        plain.push_back(l);
        return;
    }
    const float wide = Width(f, text), c = std::cos(rotation), s = std::sin(rotation), sw = float(sizes_[sheet].width), sh = float(sizes_[sheet].height);
    for (int pass = outline > 0 ? 0 : 4; pass < 5; pass++) {
        const float ox = pass == 0 ? -outline : pass == 1 ? outline : 0, oy = pass == 2 ? -outline : pass == 3 ? outline : 0;
        float pen = -wide * anchor; bool first = true;
        for (const char* t = text; *t; t++) {
            if (*t < 32 || *t > 126) continue;
            const auto& g = f.glyphs[size_t(*t - 32)];
            pen += first ? std::max(0.f, g.left) : g.left + f.spacing; first = false;
            if (*t != ' ') {
                Quad q; q.sheet = uint16_t(sheet);
                const float left = pen + g.px, top = g.py - f.line / 2, xs[4] = {left, left + g.w, left + g.w, left}, ys[4] = {top, top, top + g.h, top + g.h};
                for (size_t i = 0; i < 4; i++) { q.at[i * 2] = x + ox + (xs[i] * c - ys[i] * s) * scale; q.at[i * 2 + 1] = y + oy + (xs[i] * s + ys[i] * c) * scale; }
                q.u0 = g.x / sw; q.v0 = g.y / sh; q.u1 = (g.x + g.w) / sw; q.v1 = (g.y + g.h) / sh;
                if (pass < 4) { q.r = q.g = q.b = 0; q.a = uint8_t(color[3] * 3 / 4); } else { q.r = color[0]; q.g = color[1]; q.b = color[2]; q.a = color[3]; }
                out.push_back(q);
            }
            pen += g.wide + g.right;
        }
    }
}
int Effects::Icon() const {
    const Npc* n = nullptr;
    for (const auto& o : npcs_) if (o.type == boss_) { n = &o; break; }
    if (!n && boss_ == 125) for (const auto& o : npcs_) if (o.type == 126) return o.ai[0] >= 3 ? 21 : 20;
    const auto heads = HeadsOf(boss_);
    if (heads.empty()) return -1;
    if (!n || heads.size() < 2) return heads[0];
    const bool second = boss_ == 4 ? n->ai[0] >= 2 : boss_ == 262 ? n->life <= n->lifeMax / 2 : n->ai[0] >= 3;
    return heads[second ? 1 : 0];
}

void Effects::Build(Scene& out, const SheetSize& size, const std::filesystem::path& folder, float aspect, float zoom, bool bar, int64_t life, int64_t lifeMax) {
    out.world.clear(); out.hud.clear(); out.worldText.clear(); out.hudText.clear();
    if (!names_) return;
    if (look_ <= 0) {  // the worker is still unpacking: ask again for what is missing once a second
        look_ = 1;
        for (size_t i = 1; i < sizes_.size(); i++)
            if (sizes_[i].width <= 0) if (const auto found = size((*names_)[i])) { sizes_[i] = *found; fresh_.push_back((*names_)[i]); }
        for (size_t i = 0; i < 4; i++) {
            auto& f = fonts_[i];
            if (f.ok || sizes_[kFonts + i].width <= 0) continue;
            std::ifstream in(folder / (std::string(kFontNames[i]) + ".txt"));
            if (!(in >> f.line >> f.spacing)) continue;
            int code = 0, letters = 0; Glyph g;
            while (in >> code >> g.x >> g.y >> g.w >> g.h >> g.px >> g.py >> g.left >> g.wide >> g.right)
                if (code >= 32 && code <= 126) { f.glyphs[size_t(code - 32)] = g; letters++; }
            f.ok = letters >= 90;
        }
    }
    out.sheets = names_;
    out.world.reserve(count_ + 200); out.hud.reserve(256);
    const auto alpha = [](float a) { return uint8_t(std::clamp(a, 0.f, 1.f) * 255); };
    const bool dusty = sizes_[kDust].width > 0;
    for (int pass = 0; pass < 2; pass++)  // gores behind the dust
        for (size_t i = 0; i < count_; i++) {
            const auto& p = particles_[i];
            if (p.gore != (pass == 0)) continue;
            Quad q; q.r = p.r; q.g = p.g; q.b = p.b;
            if (p.gore) {
                const auto& s = sizes_[p.sheet];
                q.sheet = p.sheet; q.a = alpha(p.alpha * (p.floats ? .75f : 1.f));
                Turned(q, p.x, p.y - (p.floats ? 0 : float(s.height) * .3f), float(s.width) * p.scale / 2, float(s.height) * p.scale / 2, p.rotation);
            } else if (dusty) {  // Dust.png: 10 px cells, 100 kinds a row, three looks each
                const float w = float(sizes_[kDust].width), h = float(sizes_[kDust].height), x = float(p.dust % 100 * 10), y = float(p.dust / 100 * 30 + p.frame * 10);
                q.sheet = kDust; q.u0 = x / w; q.v0 = y / h; q.u1 = (x + 8) / w; q.v1 = (y + 8) / h; q.a = p.dust == 212 ? 215 : 255;
                Turned(q, p.x, p.y, 4 * p.scale, 4 * p.scale, p.rotation);
            } else {
                const auto c = Plain(p.dust);
                q.r = uint8_t((c >> 16 & 255) * p.r / 255); q.g = uint8_t((c >> 8 & 255) * p.g / 255); q.b = uint8_t((c & 255) * p.b / 255);
                Turned(q, p.x, p.y, 2.6f * p.scale, 2.6f * p.scale, p.rotation);
            }
            out.world.push_back(q);
        }
    const float letters = std::clamp(1.7f / std::max(zoom, .01f), .3f, 1.5f);  // readable at every camera distance
    char text[64];
    for (const auto& n : numbers_) {
        if (!n.alive) continue;
        std::snprintf(text, sizeof(text), "%d", n.value);
        const std::array<uint8_t, 4> color = n.hurt ? std::array<uint8_t, 4>{255, 80, 90, alpha(n.alpha)} : n.strong ? std::array<uint8_t, 4>{255, 100, 30, alpha(n.alpha)} : std::array<uint8_t, 4>{255, 160, 80, alpha(n.alpha)};
        const float k = n.scale * letters * (n.strong ? 1.15f : 1.f);
        const auto before = out.worldText.size();
        Text(out.world, out.worldText, n.strong ? kCrit : kText, text, n.x + n.shake, n.y, k, n.rotation, .5f, 1.6f * letters, color);
        for (size_t i = before; i < out.worldText.size(); i++) out.worldText[i].size *= zoom;
    }

    if (lineAge_ < 6 && !line_.empty())  // chat line: above the game's own item slots
        Text(out.hud, out.hudText, kChat, line_.c_str(), 72, 792, 1.5f, 0, 0, 2, {175, 75, 255, alpha(std::min(lineAge_ * 5, (6 - lineAge_) * .8f))});
    if (!bar || lifeMax <= 0 || life <= 0) { shown_ = 1; return; }
    // BigProgressBarHelper.DrawFancyBar: 516 x 58 frames; 0 rim, 1 end, 2 fill, 3 back; the life field is 456 x 22 at 32, 24.
    const float share = std::clamp(float(double(life) / double(lifeMax)), 0.f, 1.f);
    shown_ += (share - shown_) * .2f;
    const float k = 1.5f, middle = 540 * aspect, left = middle - 228 * k, top = 860 - 11 * k, fill = std::max(2.f, 456 * shown_) * k;
    if (const auto& s = sizes_[kBar]; s.width > 0) {
        const float w = float(s.width), h = float(s.height), cell = h / 6;
        const auto part = [&](float x, float y, float width, float height, float sx, float sy, float sw, float sh, uint8_t a) {
            Quad q = Flat(x, y, width, height); q.sheet = kBar; q.a = a; q.u0 = sx / w; q.u1 = (sx + sw) / w; q.v0 = sy / h; q.v1 = (sy + sh) / h; out.hud.push_back(q);
        };
        auto back = Flat(left, top, 456 * k, 22 * k); back.r = back.g = back.b = 10; back.a = 120; out.hud.push_back(back);
        part(left - 32 * k, top - 24 * k, w * k, cell * k, 0, 3 * cell, w, cell, 140);
        part(left, top, fill, 22 * k, 32.5f, 2 * cell + 24, 1, 22, 255);
        part(left + fill - 2 * k, top, 2 * k, 22 * k, 32.5f, cell + 24, 1, 22, 255);
        part(left - 32 * k, top - 24 * k, w * k, cell * k, 0, 0, w, cell, 255);
        if (const int icon = Icon(); icon >= 0) {
            char name[24]; std::snprintf(name, sizeof(name), "NPC_Head_Boss_%d", icon);
            if (const auto sheet = SheetOf(name)) {
                const auto& i = sizes_[sheet];
                Quad q; q.sheet = sheet; Turned(q, left - 32 * k + 17 * k, top - 24 * k + 34 * k, float(i.width) * k / 2, float(i.height) * k / 2, 0); out.hud.push_back(q);
            }
        }
    } else {
        auto q = Flat(left - 3, top - 3, 456 * k + 6, 22 * k + 6); q.r = 8; q.g = 10; q.b = 16; q.a = 220; out.hud.push_back(q);
        q = Flat(left, top, fill, 22 * k); q.r = 186; q.g = 44; q.b = 52; out.hud.push_back(q);
    }
    std::snprintf(text, sizeof(text), "%lld/%lld", static_cast<long long>(life), static_cast<long long>(lifeMax));
    Text(out.hud, out.hudText, kStack, text, middle, top + 12 * k, 1.35f, 0, .5f, 2, {255, 255, 255, 255});
    Text(out.hud, out.hudText, kChat, title_.c_str(), middle, top - 26 * k, 1.35f, 0, .5f, 2, {255, 255, 255, 255});
}
}  // namespace nbl::lab::terraria::fx
