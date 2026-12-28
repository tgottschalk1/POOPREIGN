#include "lab/terraria_scene.hpp"
#include <algorithm>
#include <cmath>
#include <filesystem>
#include <fstream>
#include <map>
#include <nlohmann/json.hpp>

namespace nbl::lab::terraria::scene {
namespace {
using nlohmann::json;
constexpr float kPi = 3.14159265f;
// Metres behind the fight's plane. Compose's user keeps each point on its place in the picture whatever the depth.
constexpr float kSky = 4, kStars = 3.9f, kBody = 3.8f, kFar = 3.6f, kHaze = 2.4f, kProps = 1.4f, kWalls = 1, kTiles = .45f, kWater = .43f, kGlow = .42f, kFront = -.6f;
constexpr float kCameraHome = 220;      // px above the floor where the far pictures sit as authored (6.6 m; Scenes.cs and preview.py count from it too)
constexpr size_t kMost = 4000;          // entries of one list
constexpr float kFarLimit = 200000;     // px

float Lin(float c) { return c <= .04045f ? c / 12.92f : std::pow((c + .055f) / 1.055f, 2.4f); }
float Clean(const json& j, const char* key, float fallback, float low, float high) {
    const auto it = j.find(key);
    if (it == j.end() || !it->is_number()) return fallback;
    const double v = it->get<double>();
    return std::isfinite(v) ? float(std::clamp(v, double(low), double(high))) : fallback;
}
template <size_t N> std::array<float, N> Color(const json& j, const char* key, std::array<float, N> fallback) {
    const auto it = j.find(key);
    if (it == j.end() || !it->is_array() || it->size() < 3) return fallback;
    for (size_t i = 0; i < std::min(N, it->size()); i++) if ((*it)[i].is_number()) fallback[i] = float(std::clamp((*it)[i].get<double>() / 255, 0., 1.));
    return fallback;
}
bool Flag(const json& j, const char* key, bool fallback) { const auto it = j.find(key); return it != j.end() && it->is_boolean() ? it->get<bool>() : fallback; }
std::string Text(const json& j, const char* key) { const auto it = j.find(key); return it != j.end() && it->is_string() ? it->get<std::string>() : std::string(); }
std::string SheetName(const json& j) {  // a plain file name, never a path
    auto s = Text(j, "sheet");
    const bool ok = !s.empty() && s.size() < 64 && std::all_of(s.begin(), s.end(), [](unsigned char c) { return std::isalnum(c) || c == '_' || c == '-'; });
    return ok ? s : std::string();
}
bool Rect(const json& j, Src& out) {  // absent: the whole sheet; present: must be sound
    const auto it = j.find("src");
    if (it == j.end() || it->is_null()) return true;
    if (!it->is_array() || it->size() != 4) return false;
    float v[4];
    for (size_t i = 0; i < 4; i++) { if (!(*it)[i].is_number()) return false; v[i] = (*it)[i].get<float>(); if (!(v[i] >= 0 && v[i] <= 8192)) return false; }
    out = {v[0], v[1], v[2], v[3]};
    return v[2] >= 1 && v[3] >= 1;
}
template <class F> void Each(const json& j, const char* key, F&& f) {
    const auto it = j.find(key);
    if (it == j.end() || !it->is_array()) return;
    for (size_t i = 0; i < std::min(it->size(), kMost); i++) if ((*it)[i].is_object()) f((*it)[i]);
}

struct Table { std::array<float, 1025> v{}; float At(float x) const { x = std::clamp(x, 0.f, 1.f) * 1024; const int i = std::min(1023, int(x)); return v[size_t(i)] + (v[size_t(i) + 1] - v[size_t(i)]) * (x - float(i)); } };
float Untone(float shown) {  // linear light in and out
    float low = 0, high = 24;
    for (int i = 0; i < 40; i++) { const float m = (low + high) / 2; (Tone(m) < shown ? low : high) = m; }
    return high;
}
const Table& ShownTable() {
    static const Table t = [] { Table o; for (size_t i = 0; i < o.v.size(); i++) o.v[i] = Untone(std::min(Lin(float(i) / 1024), .97f)); return o; }();
    return t;
}
const Table& LitTable() {  // over 0..2
    static const Table t = [] { Table o; constexpr float mid = .45f; for (size_t i = 0; i < o.v.size(); i++) o.v[i] = Untone(Lin(mid * float(i) / 512)) / Lin(mid); return o; }();
    return t;
}
Rgb Shown(const Rgb& c) { return {ShownAs(c[0]), ShownAs(c[1]), ShownAs(c[2])}; }
Rgb Lit(const Rgb& c) { return {LitBy(c[0]), LitBy(c[1]), LitBy(c[2])}; }
Rgb Mix(const Rgb& a, const Rgb& b, float t) { return {a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t}; }

// Rough colours of common tiles for the moments before their picture is there.
Rgb PlainTile(int tile, bool platform) {
    if (platform) return {.55f, .40f, .25f};
    switch (tile) {
        case 0: return {.59f, .42f, .30f};                       // dirt
        case 2: return {.30f, .62f, .30f};                       // grass
        case 23: case 25: case 112: return {.40f, .36f, .52f};   // corruption
        case 53: return {.80f, .72f, .42f};                      // sand
        case 59: case 60: return {.42f, .38f, .32f};             // mud, jungle grass
        case 109: case 117: return {.45f, .62f, .70f};           // hallow
        case 147: case 161: case 162: return {.72f, .82f, .92f}; // snow, ice
        case 199: case 203: return {.58f, .28f, .28f};           // crimson
        case 226: return {.55f, .30f, .10f};                     // lihzahrd brick
        default: return {.50f, .50f, .52f};
    }
}
float Noise(unsigned i, unsigned salt) {  // fixed random 0..1
    unsigned h = i * 374761393u + salt * 668265263u;
    h = (h ^ (h >> 13)) * 1274126177u;
    return float((h ^ (h >> 16)) & 0xFFFF) / 65535.f;
}
float Wrap(float v, float size) { v = std::fmod(v, size); return v < 0 ? v + size : v; }

void Start(Mesh& out, int sheet, bool add = false) {
    if (out.batches.empty() || out.batches.back().sheet != sheet || out.batches.back().add != add) out.batches.push_back({sheet, add, unsigned(out.indices.size()), 0});
}
void Finish(Mesh& out, unsigned base) {
    for (const unsigned i : {0u, 1u, 2u, 0u, 2u, 3u}) out.indices.push_back(base + i);
    out.batches.back().count += 6;
}
// A plain quad: corners top left, top right, bottom right, bottom left; colours already for the pass.
void Flat(Mesh& out, const std::array<float, 8>& p, float depth, const Rgb& top, const Rgb& bottom, float aTop, float aBottom, bool add = false) {
    Start(out, -1, add);
    const auto base = unsigned(out.vertices.size());
    for (size_t i = 0; i < 4; i++) { const auto& c = i < 2 ? top : bottom; out.vertices.push_back({p[i * 2], p[i * 2 + 1], depth, 0, 0, c[0], c[1], c[2], i < 2 ? aTop : aBottom}); }
    Finish(out, base);
}
void Box(Mesh& out, float x0, float y0, float x1, float y1, float depth, const Rgb& c, float a) { Flat(out, {x0, y0, x1, y0, x1, y1, x0, y1}, depth, c, c, a, a); }
// A piece of a sheet; `lean` moves the top edge sideways.
void Picture(Mesh& out, int sheet, const Src& s, const Size& size, float x0, float y0, float x1, float y1, float depth, const Rgb& c, float a, float lean = 0) {
    Start(out, sheet);
    const auto base = unsigned(out.vertices.size());
    const float w = float(size.width), h = float(size.height), u0 = (s.x + .5f) / w, u1 = (s.x + s.w - .5f) / w, v0 = (s.y + .5f) / h, v1 = (s.y + s.h - .5f) / h;
    out.vertices.push_back({x0 + lean, y0, depth, u0, v0, c[0], c[1], c[2], a}); out.vertices.push_back({x1 + lean, y0, depth, u1, v0, c[0], c[1], c[2], a});
    out.vertices.push_back({x1, y1, depth, u1, v1, c[0], c[1], c[2], a}); out.vertices.push_back({x0, y1, depth, u0, v1, c[0], c[1], c[2], a});
    Finish(out, base);
}
Src Fit(Src s, const Size& size) {
    if (s.w <= 0) return {0, 0, float(size.width), float(size.height)};
    s.x = std::min(s.x, float(size.width) - 1); s.y = std::min(s.y, float(size.height) - 1);
    s.w = std::min(s.w, float(size.width) - s.x); s.h = std::min(s.h, float(size.height) - s.y);
    return s;
}
}  // namespace

float Tone(float c) {
    c = std::max(c, 0.f) * 1.67f;
    return std::clamp((c * (c + .0245786f) - .000090537f) / (c * (.983729f * c + .4329510f) + .238081f), 0.f, 1.f);
}
float ShownAs(float srgb) { return ShownTable().At(srgb); }
float LitBy(float level) { return LitTable().At(level / 2); }

Desc Plain(bool day) {
    Desc d;
    d.day = day; d.stars = !day;
    if (day) { d.top = {.27f, .51f, .86f}; d.bottom = {.69f, .84f, .96f}; }
    return d;
}

Desc Parse(const std::string& text, int boss, std::string& why) {
    why.clear();
    try {
        const auto j = json::parse(text, nullptr, false);
        if (j.is_discarded() || !j.is_object()) { why = "not readable as JSON"; return {}; }
        const auto whole = [&](const char* key) { const auto it = j.find(key); return it != j.end() && it->is_number_integer() ? it->get<int64_t>() : int64_t(-1); };
        if (whole("schema") != 1) { why = "unknown schema"; return {}; }
        if (boss && whole("boss") != boss) { why = "made for another boss"; return {}; }
        Desc d;
        d.boss = int(whole("boss")); d.theme = Text(j, "theme").substr(0, 40); d.day = Flag(j, "day", false);
        for (const char* key : {"floor_y", "centre_x"}) if (!j.contains(key) || !j.at(key).is_number()) { why = std::string(key) + " missing"; return {}; }
        d.floorY = Clean(j, "floor_y", 0, -kFarLimit, kFarLimit); d.centreX = Clean(j, "centre_x", 0, -kFarLimit, kFarLimit);
        d.halfWidth = Clean(j, "half_width", 0, 0, kFarLimit);
        const auto plain = Plain(d.day);
        d.top = plain.top; d.bottom = plain.bottom; d.stars = plain.stars;
        if (const auto it = j.find("sky"); it != j.end() && it->is_object()) {
            d.top = Color(*it, "top", d.top); d.bottom = Color(*it, "bottom", d.bottom); d.stars = Flag(*it, "stars", d.stars);
            if (const auto b = it->find("body"); b != it->end() && b->is_object() && Rect(*b, d.body.src)) {
                d.body.sheet = SheetName(*b); d.body.x = Clean(*b, "x", .7f, -1, 2); d.body.y = Clean(*b, "y", .2f, -1, 2); d.body.scale = Clean(*b, "scale", 1, .1f, 8);
            }
        }
        if (const auto it = j.find("light"); it != j.end() && it->is_object()) {
            d.ambient = Color(*it, "ambient", d.ambient);
            for (auto& c : d.ambient) c = std::max(c, .16f);  // never so dark that the ground is gone
            Each(*it, "glow", [&](const json& g) {
                if (d.glow.size() < 200) d.glow.push_back({Clean(g, "x", 0, -kFarLimit, kFarLimit), Clean(g, "y", 0, -kFarLimit, kFarLimit), Clean(g, "radius", 100, 8, 2000), Clean(g, "flicker", 0, 0, 1), Color(g, "color", Rgb{1, .8f, .5f})});
            });
        }
        Each(j, "backgrounds", [&](const json& b) {
            Background o; o.sheet = SheetName(b);
            if (o.sheet.empty() || !Rect(b, o.src) || d.backgrounds.size() >= 12) return;
            o.parallax = Clean(b, "parallax", .2f, 0, 1.5f); o.baseY = Clean(b, "base_y", d.floorY, -kFarLimit, kFarLimit); o.scale = Clean(b, "scale", 1, .1f, 16);
            o.repeat = Flag(b, "repeat", true); o.color = Color(b, "color", o.color);
            d.backgrounds.push_back(std::move(o));
        });
        Each(j, "props", [&](const json& p) {
            Prop o; o.sheet = SheetName(p);
            if (o.sheet.empty() || !Rect(p, o.src) || !p.contains("x") || !p.contains("y")) return;
            o.x = Clean(p, "x", 0, -kFarLimit, kFarLimit); o.y = Clean(p, "y", 0, -kFarLimit, kFarLimit); o.sway = Clean(p, "sway", 0, 0, 24);
            o.front = Text(p, "layer") == "front"; o.color = Color(p, "color", o.color);
            d.props.push_back(std::move(o));
        });
        Each(j, "liquid", [&](const json& l) {
            Liquid o{Clean(l, "x", 0, -kFarLimit, kFarLimit), Clean(l, "y", 0, -kFarLimit, kFarLimit), Clean(l, "w", 0, 0, 20000), Clean(l, "h", 0, 0, 20000), 0};
            const auto kind = Text(l, "kind"); o.kind = kind == "lava" ? 1 : kind == "honey" ? 2 : 0;
            if (o.w >= 1 && o.h >= 1 && d.liquid.size() < 200) d.liquid.push_back(o);
        });
        Each(j, "ambient", [&](const json& a) {
            const auto it = std::find(kAmbient.begin(), kAmbient.end(), Text(a, "kind"));
            if (it != kAmbient.end() && d.particles.size() < 4) d.particles.push_back({int(it - kAmbient.begin()), Clean(a, "rate", 1, 0, 3)});
        });
        d.given = true;
        return d;
    } catch (const std::exception& e) { why = e.what(); return {}; }
}

Desc Load(const std::wstring& file, int boss, std::string& why) {
    try {
        std::ifstream in(std::filesystem::path(file), std::ios::binary | std::ios::ate);
        if (!in) { why = "no scene.json"; return {}; }
        const auto size = std::streamoff(in.tellg());
        if (size <= 0 || size > 8 << 20) { why = "scene.json has a wrong size"; return {}; }
        std::string text(size_t(size), '\0');
        in.seekg(0);
        if (!in.read(text.data(), size)) { why = "scene.json could not be read"; return {}; }
        return Parse(text, boss, why);
    } catch (const std::exception& e) { why = e.what(); return {}; }
}

int Scene::Sheet(const std::string& name) {
    const auto it = std::find(sheets_.begin(), sheets_.end(), name);
    if (it != sheets_.end()) return int(it - sheets_.begin());
    sheets_.push_back(name);
    return int(sheets_.size()) - 1;
}
Rgb Scene::LightAt(float x, float y, float shade) const {
    Rgb c{desc_.ambient[0] * shade, desc_.ambient[1] * shade, desc_.ambient[2] * shade};
    for (const auto& g : desc_.glow) {
        const float dx = x - g.x, dy = y - g.y, r2 = dx * dx + dy * dy;
        if (r2 >= g.radius * g.radius) continue;
        const float m = 1 - std::sqrt(r2) / g.radius, k = m * std::sqrt(m) * .8f * (.35f + .65f * shade);
        for (size_t i = 0; i < 3; i++) c[i] += g.color[i] * k;
    }
    for (auto& v : c) v = std::min(v, 1.6f);
    return c;
}

Scene::Scene(const ArenaGrid& grid, Desc desc) : desc_(std::move(desc)) {
    if (!desc_.body.sheet.empty()) body_ = Sheet(desc_.body.sheet);
    for (const auto& b : desc_.backgrounds) backgrounds_.push_back(Sheet(b.sheet));
    for (const auto& p : desc_.props) props_.push_back(Sheet(p.sheet));
    const auto plainQuad = [&](Layer& layer, float x0, float y0, float x1, float y1, const Rgb& c, float shadeTop, float shadeBottom) {
        Quad q{{x0, x1, x1, x0}, {y0, y0, y1, y1}, {}, {}, {}, c, 1};
        for (size_t i = 0; i < 4; i++) q.light[i] = LightAt(q.x[i], q.y[i], i < 2 ? shadeTop : shadeBottom);
        layer.quads.push_back(q);
    };
    const int w = grid.width, h = grid.height;
    if (w <= 0 || h <= 0 || grid.tiles.size() < size_t(w) * size_t(h)) {  // the floor that holds the player until the arena is known
        Layer floor{-1, kTiles, {}};
        const float left = desc_.centreX - 2400, right = desc_.centreX + 2400, y = desc_.floorY;
        plainQuad(floor, left, y, right, y + 8, {.62f, .62f, .64f}, 1, 1);
        plainQuad(floor, left, y + 8, right, y + 160, {.50f, .50f, .52f}, 1, .15f);
        plainQuad(floor, left, y + 160, right, y + 900, {.50f, .50f, .52f}, .15f, .1f);
        solid_.push_back(std::move(floor));
        return;
    }
    // Light falls off with the way to the next open tile: bright skin, dark inside.
    std::vector<float> away(size_t(w) * size_t(h));
    const auto at = [&](int x, int y) -> float& { return away[size_t(y) * size_t(w) + size_t(x)]; };
    const auto tile = [&](int x, int y) -> const ArenaTile& { return grid.tiles[size_t(y) * size_t(w) + size_t(x)]; };
    for (int y = 0; y < h; y++) for (int x = 0; x < w; x++) at(x, y) = tile(x, y).solid == 1 ? 99.f : 0.f;
    for (int pass = 0; pass < 2; pass++) {
        const auto relax = [&](int x, int y, int side) {
            float& d = at(x, y);
            const auto from = [&](int nx, int ny, float step) { if (nx >= 0 && ny >= 0 && nx < w && ny < h) d = std::min(d, at(nx, ny) + step); };
            from(x - side, y, 1); from(x, y - side, 1); from(x - side, y - side, 1.4f); from(x + side, y - side, 1.4f);
        };
        if (!pass) { for (int y = 0; y < h; y++) for (int x = 0; x < w; x++) relax(x, y, 1); }
        else for (int y = h - 1; y >= 0; y--) for (int x = w - 1; x >= 0; x--) relax(x, y, -1);
    }
    const auto shade = [&](int x, int y) { return std::max(.12f, std::pow(.80f, std::max(0.f, at(std::clamp(x, 0, w - 1), std::clamp(y, 0, h - 1)) - 1))); };
    std::vector<float> corner(size_t(w + 1) * size_t(h + 1));
    for (int y = 0; y <= h; y++) for (int x = 0; x <= w; x++)
        corner[size_t(y) * size_t(w + 1) + size_t(x)] = (shade(x - 1, y - 1) + shade(x, y - 1) + shade(x - 1, y) + shade(x, y)) / 4;
    std::vector<Rgb> cornerLight(corner.size());
    for (int y = 0; y <= h; y++) for (int x = 0; x <= w; x++) {
        const size_t i = size_t(y) * size_t(w + 1) + size_t(x);
        cornerLight[i] = LightAt(float((grid.left + x) * 16), float((grid.top + y) * 16), corner[i]);
    }
    const auto light = [&](float px, float py) {  // px, py inside the grid's pixels
        const float gx = std::clamp(px / 16 - float(grid.left), 0.f, float(w)), gy = std::clamp(py / 16 - float(grid.top), 0.f, float(h));
        const int x = std::min(w - 1, int(gx)), y = std::min(h - 1, int(gy));
        const auto c = [&](int cx, int cy) -> const Rgb& { return cornerLight[size_t(cy) * size_t(w + 1) + size_t(cx)]; };
        return Mix(Mix(c(x, y), c(x + 1, y), gx - float(x)), Mix(c(x, y + 1), c(x + 1, y + 1), gx - float(x)), gy - float(y));
    };
    std::map<int, size_t> wallAt, tileAt;  // one layer per sheet: equal sheets are drawn together
    const auto layer = [&](std::vector<Layer>& list, std::map<int, size_t>& index, int sheet, float depth) -> Layer& {
        const auto [it, fresh] = index.try_emplace(sheet, list.size());
        if (fresh) list.push_back({sheet, depth, {}});
        return list[it->second];
    };
    // Rows from the top: every layer's quads stay sorted by y.
    for (int y = 0; y < h; y++) for (int x = 0; x < w; x++) {
        const auto& t = tile(x, y);
        const float px = float((grid.left + x) * 16), py = float((grid.top + y) * 16);
        if (t.wall) {
            Quad q{};
            for (size_t i = 0; i < 4; i++) {
                q.x[i] = i == 1 || i == 2 ? 1.f : 0.f; q.y[i] = i > 1 ? 1.f : 0.f;
                q.u[i] = float(t.wallX) + .5f + q.x[i] * 31; q.v[i] = float(t.wallY) + .5f + q.y[i] * 31;
                q.x[i] = px - 8 + q.x[i] * 32; q.y[i] = py - 8 + q.y[i] * 32;
                const auto c = light(q.x[i], q.y[i]);
                q.light[i] = {c[0] * .56f, c[1] * .56f, c[2] * .56f};  // behind everything that matters: darker
            }
            q.plain = {.42f, .40f, .40f}; q.a = 1;
            layer(walls_, wallAt, Sheet("Wall_" + std::to_string(t.wall)), kWalls).quads.push_back(q);
            tiles_++;
        }
        if (!t.tile && !t.solid) continue;
        // Something that carries the player is always drawn, a picture or not.
        const int sheet = t.tile ? Sheet("Tiles_" + std::to_string(t.tile - 1)) : -1;
        float qx[4] = {0, 1, 1, 0}, qy[4] = {0, 0, 1, 1}, qv[4] = {0, 0, 1, 1};
        const int slope = t.solid == 2 ? 0 : t.shape & 7;
        if (t.shape & 8) { qy[0] = qy[1] = .5f; qv[2] = qv[3] = .5f; }
        else if (slope == 1) { qy[1] = 1; qv[2] = 0; }      // falls to the right; the picture follows the surface
        else if (slope == 2) { qy[0] = 1; qv[3] = 0; }
        else if (slope == 3) { qy[2] = 0; qv[1] = 1; }      // hangs from above
        else if (slope == 4) { qy[3] = 0; qv[0] = 1; }
        Quad q{};
        for (size_t i = 0; i < 4; i++) {
            q.x[i] = px + qx[i] * 16; q.y[i] = py + qy[i] * 16;
            q.u[i] = float(t.frameX) + .5f + qx[i] * 15; q.v[i] = float(t.frameY) + .5f + qv[i] * 15;
            q.light[i] = light(q.x[i], q.y[i]);
        }
        // Degenerate corners (2 at 1, 3 at 0): the triangles 0 1 2 / 0 2 3 still cover the slope.
        q.plain = PlainTile(int(t.tile) - 1, t.solid == 2); q.a = 1;
        layer(solid_, tileAt, sheet, kTiles).quads.push_back(q);
        tiles_++;
    }
    // Ground goes on below and beside what the worker sent, so no camera ever sees its cut edge.
    Layer more{-1, kTiles + .02f, {}};
    const float left = float(grid.left * 16), top = float(grid.top * 16), right = left + float(w * 16), low = top + float(h * 16);
    for (int side = 0; side < 2; side++) {
        const int x = side ? w - 1 : 0;
        for (int y = 0; y < h; y++) {
            if (tile(x, y).solid != 1) continue;
            int end = y; while (end < h && tile(x, end).solid == 1) end++;
            plainQuad(more, side ? right : left - 1600, top + float(y * 16), side ? right + 1600 : left, top + float(end * 16), PlainTile(int(tile(x, y).tile) - 1, false), .8f, .12f);
            y = end;
        }
    }
    for (int x = 0; x < w; x++) {
        if (tile(x, h - 1).solid != 1) continue;
        int end = x; while (end < w && tile(end, h - 1).solid == 1) end++;
        plainQuad(more, x ? left + float(x * 16) : left - 1600, low, end == w ? right + 1600 : left + float(end * 16), low + 1200, PlainTile(int(tile(x, h - 1).tile) - 1, false), .12f, .1f);
        x = end;
    }
    std::stable_sort(more.quads.begin(), more.quads.end(), [](const Quad& a, const Quad& b) { return a.y[0] < b.y[0]; });
    solid_.insert(solid_.begin(), std::move(more));
    // Vertex light becomes what the pass needs once, here.
    for (auto* list : {&walls_, &solid_}) for (auto& l : *list) if (l.sheet >= 0) for (auto& q : l.quads) for (auto& c : q.light) c = Lit(c);
}

void Scene::Compose(const Layer& layer, const Camera& camera, const std::vector<Size>& sizes, Mesh& out) const {
    const float x0 = camera.x - camera.halfW, x1 = camera.x + camera.halfW, y0 = camera.y - camera.halfH, y1 = camera.y + camera.halfH;
    const Size size = layer.sheet >= 0 && size_t(layer.sheet) < sizes.size() ? sizes[size_t(layer.sheet)] : Size{};
    const bool picture = size.width > 0 && size.height > 0;
    const float iu = picture ? 1 / float(size.width) : 0, iv = picture ? 1 / float(size.height) : 0;
    auto it = layer.quads.begin();
    if (layer.sheet >= 0) it = std::lower_bound(it, layer.quads.end(), y0 - 40, [](const Quad& q, float y) { return q.y[3] < y && q.y[0] < y; });
    for (; it != layer.quads.end(); ++it) {
        const Quad& q = *it;
        if (std::min(q.y[0], q.y[1]) > y1 + 16) { if (layer.sheet >= 0) break; continue; }
        if (std::max(q.y[2], q.y[3]) < y0 || q.x[1] < x0 || q.x[0] > x1) continue;
        Start(out, picture ? layer.sheet : -1);
        const auto base = unsigned(out.vertices.size());
        for (size_t i = 0; i < 4; i++) {
            Rgb c = q.light[i];
            if (!picture) {
                // light is a factor for textures there and a level in plain layers; both times: colour x brightness
                if (layer.sheet >= 0) for (size_t k = 0; k < 3; k++) c[k] *= Lin(q.plain[k]);
                else for (size_t k = 0; k < 3; k++) c[k] = ShownAs(q.plain[k] * c[k]);
            }
            out.vertices.push_back({q.x[i], q.y[i], layer.depth, q.u[i] * iu, q.v[i] * iv, c[0], c[1], c[2], q.a});
        }
        Finish(out, base);
        if (!picture && layer.sheet >= 0) out.waiting++;
    }
}

void Scene::Compose(const Camera& camera, float time, const std::vector<Size>& sizes, Mesh& out) const {
    out.vertices.clear(); out.indices.clear(); out.batches.clear(); out.waiting = 0;
    const auto& d = desc_;
    const auto known = [&](int sheet) { return sheet >= 0 && size_t(sheet) < sizes.size() ? sizes[size_t(sheet)] : Size{}; };
    // A little more than the picture: the camera may shake.
    const float hw = camera.halfW * 1.06f, hh = camera.halfH * 1.06f, x0 = camera.x - hw, x1 = camera.x + hw, y0 = camera.y - hh, y1 = camera.y + hh;
    constexpr int kBands = 10;
    for (int i = 0; i < kBands; i++) {
        const auto place = [&](int k) { return float(k) / kBands; };
        const float a = place(i), b = place(i + 1);
        Flat(out, {x0, y0 + (y1 - y0) * a, x1, y0 + (y1 - y0) * a, x1, y0 + (y1 - y0) * b, x0, y0 + (y1 - y0) * b}, kSky, Shown(Mix(d.top, d.bottom, a)), Shown(Mix(d.top, d.bottom, b)), 1, 1);
    }
    if (d.stars) for (unsigned i = 0; i < 150; i++) {
        const float x = Wrap(Noise(i, 1) * 2.4f * camera.halfW - camera.x * .02f, 2.4f * camera.halfW) + camera.x - 1.2f * camera.halfW;
        const float share = Noise(i, 2), y = camera.y - camera.halfH + share * camera.halfH * 1.5f, r = .7f + Noise(i, 3) * .8f;
        const float twinkle = .75f + .25f * std::sin(time * (.6f + Noise(i, 4) * 1.8f) + float(i));
        const float v = ShownAs((.55f + .45f * Noise(i, 5)));
        Box(out, x - r, y - r, x + r, y + r, kStars, {v, v, v * 1.05f}, twinkle * (1 - share * .75f));
    }
    if (const auto size = known(body_); size.width > 0) {
        const auto s = Fit(d.body.src, size);
        const float w = s.w * d.body.scale, h = s.h * d.body.scale, x = camera.x + (d.body.x * 2 - 1) * camera.halfW, y = camera.y + (d.body.y * 2 - 1) * camera.halfH;
        const float v = LitBy(1.05f);
        Picture(out, body_, s, size, x - w / 2, y - h / 2, x + w / 2, y + h / 2, kBody, {v, v, v}, 1);
    }
    const float home = d.floorY - kCameraHome;
    for (size_t i = 0; i < d.backgrounds.size(); i++) {
        const auto& b = d.backgrounds[i];
        const auto size = known(backgrounds_[i]);
        if (!size.width) continue;
        const auto s = Fit(b.src, size);
        const float w = s.w * b.scale, h = s.h * b.scale, depth = kFar - float(i) * .05f;
        const float bottom = camera.y + (b.baseY - home) - (camera.y - home) * b.parallax, top = bottom - h;
        const float first = camera.x - w / 2 - (camera.x - d.centreX) * b.parallax;
        const Rgb c = Lit({b.color[0] * .86f, b.color[1] * .86f, b.color[2] * .86f});  // the fight stands out in front of it
        const int from = b.repeat ? int(std::floor((x0 - first) / w)) : 0, to = b.repeat ? int(std::floor((x1 - first) / w)) : 0;
        if (to - from > 64) continue;
        for (int k = from; k <= to; k++) {
            const float x = first + float(k) * w;
            if (x > x1 || x + w < x0) continue;
            if (top < y1 && bottom > y0) Picture(out, backgrounds_[i], s, size, x, top, x + w, bottom, depth, c, b.color[3]);
            // Its last row goes on below: a camera high up must not see where the picture is cut.
            if (b.repeat && bottom < y1) Picture(out, backgrounds_[i], {s.x, s.y + s.h - 1, s.w, 1}, size, x, bottom, x + w, y1, depth, c, b.color[3]);
        }
    }
    if (!d.backgrounds.empty()) {  // air between the far pictures and the arena
        const auto c = Shown(Mix({d.bottom[0] * .7f, d.bottom[1] * .7f, d.bottom[2] * .7f}, {d.top[0] * .7f, d.top[1] * .7f, d.top[2] * .7f}, .4f));
        Flat(out, {x0, y0, x1, y0, x1, y1, x0, y1}, kHaze, c, c, .10f, .24f);
    }
    const auto props = [&](bool front) {
        for (size_t i = 0; i < d.props.size(); i++) {
            const auto& p = d.props[i];
            if (p.front != front || p.x > x1 + 24 || p.y > y1) continue;
            const auto size = known(props_[i]);
            if (!size.width) { continue; }
            const auto s = Fit(p.src, size);
            if (p.x + s.w < x0 - 24 || p.y + s.h < y0) continue;
            auto c = LightAt(p.x + s.w / 2, p.y + s.h / 2, 1);
            for (size_t k = 0; k < 3; k++) c[k] = std::max(c[k], .3f) * p.color[k] * (front ? 1.f : .92f);
            const float lean = p.sway > 0 ? p.sway * (.7f * std::sin(time * .9f + p.x * .011f) + .3f * std::sin(time * 2.1f + p.x * .023f)) : 0;
            Picture(out, props_[i], s, size, p.x, p.y, p.x + s.w, p.y + s.h, front ? kFront : kProps, Lit(c), p.color[3], lean);
        }
    };
    for (const auto& l : walls_) Compose(l, camera, sizes, out);
    props(false);
    out.ground = out.batches.size();
    for (const auto& l : solid_) Compose(l, camera, sizes, out);
    for (const auto& l : d.liquid) {
        if (l.x > x1 || l.x + l.w < x0 || l.y > y1 || l.y + l.h < y0) continue;
        static constexpr Rgb kDeep[3] = {{.10f, .24f, .62f}, {.86f, .24f, .03f}, {.80f, .52f, .08f}}, kSkin[3] = {{.45f, .68f, .98f}, {1.f, .72f, .20f}, {1.f, .84f, .35f}};
        static constexpr float kAlpha[3] = {.62f, .92f, .82f}, kSpeed[3] = {1.6f, .7f, .4f}, kHeight[3] = {1.6f, 1.2f, .7f};
        const size_t k = size_t(l.kind);
        Rgb dark = kDeep[k], skin = kSkin[k];
        if (l.kind != 1) for (size_t c = 0; c < 3; c++) { const float a = std::min(1.f, .35f + d.ambient[c] * .65f); dark[c] *= a; skin[c] *= a; }  // lava shines by itself
        const auto wave = [&](float x) { return kHeight[k] * (std::sin(x * .045f + time * kSpeed[k]) + .6f * std::sin(x * .11f - time * kSpeed[k] * 1.7f)); };
        const auto body = Shown(dark), low = Shown({dark[0] * .55f, dark[1] * .55f, dark[2] * .55f}), line = Shown(skin);
        const float step = 16, begin = std::max(l.x, l.x + std::floor((x0 - l.x) / step) * step), end = std::min(l.x + l.w, x1 + step);
        for (float x = begin; x < end; x += step) {
            const float r = std::min(x + step, l.x + l.w), a = l.y + 2 + wave(x), b = l.y + 2 + wave(r);
            Flat(out, {x, a, r, b, r, l.y + l.h, x, l.y + l.h}, kWater, body, low, kAlpha[k], std::min(1.f, kAlpha[k] + .2f));
            Flat(out, {x, a, r, b, r, b + 2, x, a + 2}, kWater - .01f, line, line, .85f, .85f);
        }
    }
    // Warm light in the air around lamps, fires and lava.
    for (size_t i = 0; i < d.glow.size(); i++) {
        const auto& g = d.glow[i];
        const float r = g.radius * .6f;
        if (g.x + r < x0 || g.x - r > x1 || g.y + r < y0 || g.y - r > y1) continue;
        const float beat = 1 - g.flicker * (.5f + .3f * std::sin(time * 9.1f + float(i) * 2.3f) + .2f * std::sin(time * 23.f + float(i)));
        const auto c = Shown({g.color[0] * .8f, g.color[1] * .8f, g.color[2] * .8f});
        Start(out, -1, true);
        const auto base = unsigned(out.vertices.size());
        constexpr unsigned kSides = 20;
        out.vertices.push_back({g.x, g.y, kGlow, 0, 0, c[0], c[1], c[2], .13f * beat});
        for (const float ring : {.4f, 1.f}) for (unsigned s = 0; s < kSides; s++) {
            const float a = float(s) * 2 * kPi / kSides;
            out.vertices.push_back({g.x + std::cos(a) * r * ring, g.y + std::sin(a) * r * ring, kGlow, 0, 0, c[0], c[1], c[2], ring < 1 ? .035f * beat : 0.f});
        }
        for (unsigned s = 0; s < kSides; s++) {
            const unsigned n = (s + 1) % kSides, in = base + 1, far = base + 1 + kSides;
            for (const unsigned v : {base, in + s, in + n, in + s, far + s, far + n, in + s, far + n, in + n}) out.indices.push_back(v);
        }
        out.batches.back().count += kSides * 9;
    }
    props(true);
    // Each particle is a function of the time alone, so nothing is kept between frames.
    struct Look { float vx, vy, size, tall, alpha, drift; Rgb a, b; bool light; };
    static constexpr Look kLooks[kAmbient.size()] = {
        {-34, 26, 3.2f, .6f, .9f, 22, {.42f, .62f, .24f}, {.74f, .60f, .20f}, false}, {-16, 42, 1.7f, 1, .8f, 14, {.95f, .97f, 1.f}, {.80f, .88f, 1.f}, false},
        {10, -46, 1.5f, 1, .9f, 12, {1.f, .62f, .18f}, {1.f, .34f, .08f}, true},      {6, -9, 1.7f, 1, .7f, 16, {.45f, .95f, .55f}, {.60f, .80f, 1.f}, true},
        {0, -34, 2.2f, 1, .45f, 8, {.65f, .85f, 1.f}, {.85f, .95f, 1.f}, false},      {7, 3, 1.1f, 1, .35f, 9, {.85f, .80f, .70f}, {.70f, .68f, .62f}, false},
        {-60, 620, .7f, 14, .35f, 0, {.60f, .70f, .90f}, {.50f, .62f, .85f}, false},  {-26, 22, 2.6f, .7f, .85f, 24, {1.f, .62f, .78f}, {1.f, .82f, .90f}, false}};
    for (const auto& p : d.particles) {
        const auto& k = kLooks[size_t(p.kind)];
        const unsigned count = unsigned(std::clamp(p.rate * 42, 0.f, 126.f));
        const float bw = 2.3f * camera.halfW, bh = 2.3f * camera.halfH;
        for (unsigned i = 0; i < count; i++) {
            const unsigned id = i + unsigned(p.kind) * 1000;
            const float speed = .6f + .8f * Noise(id, 11), phase = Noise(id, 12) * 2 * kPi, turn = time * (1 + Noise(id, 13)) + phase;
            const float x = Wrap(Noise(id, 14) * bw + k.vx * speed * time + k.drift * std::sin(turn) - camera.x, bw) + camera.x - bw / 2;
            const float y = Wrap(Noise(id, 15) * bh + k.vy * speed * time - camera.y, bh) + camera.y - bh / 2;
            if (y > d.floorY - 2) continue;  // none inside the ground
            const float r = k.size * (.7f + .6f * Noise(id, 16)), a = k.alpha * (k.light ? .6f + .4f * std::sin(turn * 2.3f) : 1.f);
            const auto c = Shown(Mix(k.a, k.b, Noise(id, 17)));
            const float spin = k.tall < 1 ? turn : 0, cs = std::cos(spin), sn = std::sin(spin), ry = r * k.tall;
            // Half of them pass in front of the fighters, small enough not to hide anything.
            Flat(out, {x - r * cs + ry * sn, y - r * sn - ry * cs, x + r * cs + ry * sn, y + r * sn - ry * cs, x + r * cs - ry * sn, y + r * sn + ry * cs, x - r * cs - ry * sn, y - r * sn + ry * cs},
                 i % 3 ? kGlow : kFront, c, c, a, a);
        }
    }
}
}  // namespace nbl::lab::terraria::scene
