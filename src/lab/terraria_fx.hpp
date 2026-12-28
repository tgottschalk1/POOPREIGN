#pragma once
// What a Terraria fight shows besides bodies and scenery: damage numbers, dust, gores, clouds, the boss bar and the purple lines.
// Motion follows the source (CombatText.Update, Dust, Gore, NPC.HitEffect; source px, 60 ticks a second, y down). No game or ImGui
// dependencies: tests/terraria_fx_test.cpp. The pictures come from the owner's install through the worker's cache; each may be missing.
#include "lab/terraria_core.hpp"
#include <array>
#include <filesystem>
#include <memory>
#include <string>
#include <vector>

namespace nbl::lab::terraria::fx {
constexpr size_t kParticles = 200, kNumbers = 20;

struct Quad { std::array<float, 8> at{}; float u0 = 0, v0 = 0, u1 = 1, v1 = 1; uint16_t sheet = 0; uint8_t r = 255, g = 255, b = 255, a = 255; };  // corners as Sprite; sheet 0: plain
struct Label { float x = 0, y = 0, size = 0; bool centred = false; uint8_t r = 255, g = 255, b = 255, a = 255; char text[64] = {}; };  // while the game's letters are missing
struct Scene {
    std::shared_ptr<const std::vector<std::string>> sheets;
    std::vector<Quad> world, hud;           // hud: pixels of a screen 1080 high
    std::vector<Label> worldText, hudText;  // the overlay's own font
};

struct Particle {
    float x = 0, y = 0, vx = 0, vy = 0, rotation = 0, scale = 1, alpha = 1;
    int ticks = 0, life = 0;                // gore and clouds; dust ends by its size
    uint16_t sheet = 0, dust = 0;
    uint8_t frame = 0, r = 255, g = 255, b = 255;
    bool gore = false, floats = false;      // floats: no gravity
};
struct Number {
    float x = 0, y = 0, vx = 0, vy = 0, scale = 0, rotation = 0, alpha = 1, shake = 0;
    int slot = -1, value = 0, left = 0, age = 0, fade = -1;
    bool strong = false, hurt = false, alive = false;
    bool Step();                            // one tick; false when it is over
};
bool Step(Particle& p, float floor);

class Effects {
public:
    void Reset(int boss = 0, const std::string& title = {}, float floor = 1e9f);
    void OnHit(int slot, int type, float x, float y, int damage, bool strong, int direction = 0);
    void OnPlayerHurt(float x, float y, int damage);
    void OnDeath(const Npc& n, bool boss);
    void OnJump(float x, float y);
    void OnLand(float x, float y, float speed);  // px per tick
    void OnProjectileEnd(int type, float x, float y, float vx, float vy);
    void OnSound(const std::string& name);       // roars and explosions shake
    void OnDefeated();
    // Finds deaths, ended projectiles and the boss's arrival by comparing with the frame before.
    void Watch(const Frame& f, float playerX);
    // Health lost while one of this fight's strikes runs is shown; also landings. feet: source px.
    void Player(float x, float feet, int hp, bool struck, bool grounded);
    bool Strong(int damage);                     // clearly above the usual hit
    void Tick(float dt);
    float Flash(int slot) const;                 // 1 right after a hit, 0 soon after
    float FlashOf(const Sprite& s) const;        // the same for a body sprite of BuildSprites
    std::array<float, 2> Shake() const;          // metres right, up
    // zoom: screen pixels (of 1080) per source px. fonts: folder of Font_*.txt.
    void Build(Scene& out, const SheetSize& size, const std::filesystem::path& folder, float aspect, float zoom, bool bar, int64_t life, int64_t lifeMax);
    std::vector<std::string> TakeFresh();        // sheets that became available, to be read before they are needed
    static std::vector<std::string> SheetsFor(int boss);

    size_t Count() const { return count_; }
    const std::array<Particle, kParticles>& Particles() const { return particles_; }
    const std::array<Number, kNumbers>& Numbers() const { return numbers_; }
    const std::string& Line() const { return line_; }

private:
    struct Glyph { float x = 0, y = 0, w = 0, h = 0, px = 0, py = 0, left = 0, wide = 0, right = 0; };
    struct Font { bool ok = false; float line = 0, spacing = 0; std::array<Glyph, 95> glyphs{}; };
    struct HitMark { int slot = -1, pool = -1, type = 0, damage = 0; float age = 9, x = 0, y = 0; };
    struct Blast { float x = 0, y = 0, w = 0, h = 0; int type = 0, left = 0; };
    float Random(float low, float high);
    Particle& Add();
    void Dust(int dust, float x, float y, float vx, float vy, float scale, bool floats = false, uint32_t tint = 0xffffff);
    void Body(int type, float x, float y, float w, float h, int count, float vx, float vy, float speed, float scale);
    void Gore(int id, float x, float y, float vx, float vy, float scale = 1, int life = 150);
    void Shock(float metres);
    void Step();
    float Width(const Font& f, const char* text) const;
    void Text(std::vector<Quad>& out, std::vector<Label>& plain, int font, const char* text, float x, float y, float scale, float rotation, float anchor, float outline, std::array<uint8_t, 4> color) const;
    uint16_t SheetOf(const std::string& name) const;
    int Icon() const;

    std::array<Particle, kParticles> particles_{}; size_t count_ = 0;
    std::array<Number, kNumbers> numbers_{};
    std::array<HitMark, 24> marks_{}; size_t mark_ = 0;
    std::array<Blast, 4> blasts_{};
    std::vector<Npc> npcs_; std::vector<Projectile> projectiles_; std::vector<uint32_t> seen_; uint32_t stamp_ = 0;
    std::shared_ptr<const std::vector<std::string>> names_; std::vector<Size> sizes_; std::vector<std::string> fresh_;
    std::array<Font, 4> fonts_;
    std::string title_, line_;
    int boss_ = 0, hp_ = 0; float floor_ = 1e9f, lineAge_ = 99, carry_ = 0, look_ = 0, shock_ = 0, shake_ = 0, bossDead_ = 99, usual_ = 0, shown_ = 1, fallFrom_ = 0;
    bool arrived_ = false, defeated_ = false, burst_ = false, grounded_ = true; Npc last_{};
    uint32_t random_ = 0x9E3779B9;
};

// hud: the screen layer, else the arena layer. project(x, y) -> optional screen point of a source px place; image(sheet name, points, uv corners, colour); text(label, x, y, pixel size).
template <class Project, class Image, class Text>
void Draw(const Scene& s, bool hud, float height, Project project, Image image, Text text) {
    if (!s.sheets) return;
    const float k = height / 1080;
    std::array<float, 8> p;
    if (!hud) for (const auto& q : s.world) {
        bool ok = true;
        for (size_t i = 0; i < 8 && ok; i += 2) if (const auto at = project(q.at[i], q.at[i + 1])) { p[i] = at->x; p[i + 1] = at->y; } else ok = false;
        if (ok) image((*s.sheets)[q.sheet], p, q);
    }
    if (!hud) for (const auto& l : s.worldText) if (const auto at = project(l.x, l.y)) text(l, at->x, at->y, l.size * k);
    if (!hud) return;
    for (const auto& q : s.hud) { for (size_t i = 0; i < 8; i++) p[i] = q.at[i] * k; image((*s.sheets)[q.sheet], p, q); }
    for (const auto& l : s.hudText) text(l, l.x * k, l.y * k, l.size * k);
}
}  // namespace nbl::lab::terraria::fx
