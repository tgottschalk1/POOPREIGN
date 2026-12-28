#include "lab/codex_menu.hpp"

#include <algorithm>
#include <atomic>
#include <cmath>
#include <cstring>
#include <filesystem>
#include <format>
#include <fstream>
#include <future>
#include <map>
#include <numeric>
#include <optional>
#include <thread>
#include <vector>
#include <windows.h>
#include <xinput.h>
#include <imgui.h>
#include <nlohmann/json.hpp>
#include "game/chr.hpp"
#include "lab/arena2d.hpp"
#include "platform/d3d12_overlay.hpp"
#include "game/chars.hpp"
#include "platform/input_block.hpp"
#include "platform/log.hpp"
#include "poopreign/codex.hpp"
#include "poopreign/loop_run.hpp"

namespace nbl::lab::codex_menu {
namespace {
namespace fs = std::filesystem;
namespace codex = poopreign::codex;
namespace overlay = platform::overlay;

constexpr ImU32 kGold = IM_COL32(214, 184, 120, 255), kGoldDim = IM_COL32(214, 184, 120, 90), kText = IM_COL32(232, 224, 206, 255), kDim = IM_COL32(168, 158, 138, 255),
                kRed = IM_COL32(214, 92, 66, 255), kGreen = IM_COL32(132, 190, 120, 255), kRow = IM_COL32(214, 184, 120, 26), kRowOn = IM_COL32(214, 184, 120, 58);

struct Entry { std::string id, group, name, kind, where, text, model; };   // model: registry id whose model is shown
struct Group { std::string key, name, about; int bit = -1, count = 0; };
struct Book { std::vector<Group> games, sets; std::vector<Entry> enemies, weapons; std::string error; };
struct Sprite { std::wstring file; std::array<ImVec2, 4> uv{ImVec2(0, 0), ImVec2(1, 0), ImVec2(1, 1), ImVec2(0, 1)}; float w = 0, h = 0; };  // corners from the top left, clockwise; w 0 = whole file
struct Vertex { float p[3], n[3], uv[2]; };
struct Mesh { std::string id; std::vector<Vertex> v; std::vector<uint16_t> i; float lo[3]{}, hi[3]{}; bool ok = false; };

std::wstring g_root;
std::atomic<bool> g_open{false}, g_hold{false}, g_near{false}, g_original{false};
std::atomic<int> g_loop{1};
std::atomic<unsigned> g_pad{0};           // buttons for the menu, written by Tick

// render thread only
struct Ui {
    std::optional<Book> book;
    std::future<Book> loading;
    std::map<std::string, Sprite> sprites;
    int tab = 0;                          // 0 enemies, 1 weapons, 2 feedback
    std::array<int, 2> group{0, 1};
    std::string entry;
    int kind = 0;                         // 0 all, 1 bosses, 2 enemies
    char search[64]{};
    float yaw = .5f, pitch = .12f, zoom = 1, idle = 9, fade = 0;
    Mesh mesh;
    std::future<Mesh> meshLoading;
    std::wstring picture;                 // file of the flat picture being shown (some are 64 MB)
    std::string wanted;                   // model being shown or loaded
    std::vector<std::pair<float, int>> order;
    std::vector<ImVec4> screen;
    std::string flagKey, flagTitle;       // the note window, empty = closed
    char note[1500]{};
    bool focusNote = false, wasOpen = false, scroll = false;
};
Ui u;

float K() { return ImGui::GetIO().DisplaySize.y / 1080.f; }
ImFont* Serif() { auto* f = static_cast<ImFont*>(overlay::BossFont()); return f ? f : ImGui::GetFont(); }
float Width(float size, const std::string& t) { return Serif()->CalcTextSizeA(size * K(), FLT_MAX, 0, t.c_str()).x; }
void Text(ImVec2 at, float size, ImU32 color, const std::string& t, float wrap = 0) {
    ImGui::GetWindowDrawList()->AddText(Serif(), size * K(), at, color, t.c_str(), nullptr, wrap);
}
std::string Fit(std::string t, float size, float room) {
    if (Width(size, t) <= room) return t;
    while (t.size() > 1 && Width(size, t + "...") > room) { t.pop_back(); while (!t.empty() && (uint8_t(t.back()) & 0xC0) == 0x80) t.pop_back(); }
    return t + "...";
}

fs::path ModelFile(const std::string& id) {
    auto n = id;
    std::replace(n.begin(), n.end(), '.', '_');
    return fs::path(g_root) / "data/codex/models" / (n + ".pmdl");
}
Book ReadBook(const std::wstring& root) {
    Book b;
    try {
        std::ifstream in(fs::path(root) / "data/codex/entries.json", std::ios::binary);
        if (!in) { b.error = "data/codex/entries.json is missing."; return b; }
        const auto j = nlohmann::json::parse(in);
        std::map<std::string, std::pair<std::string, std::string>> names;
        for (const auto& g : j.at("groups")) names[g.at("key")] = {g.at("name"), g.value("about", "")};
        for (const auto& e : j.at("enemies")) b.enemies.push_back({e.at("id"), e.at("group"), e.at("name"), e.value("kind", "enemy"), e.value("where", ""), e.value("text", "")});
        for (auto& e : b.enemies) e.model = e.id;
        for (size_t i = 0; i < b.enemies.size(); ++i) {  // an entry without a model of its own shows a variant's
            const auto& e = j.at("enemies").at(i);
            std::vector<std::string> ids{b.enemies[i].id};
            if (const auto it = e.find("spawn"); it != e.end() && it->is_string()) ids.push_back(*it);
            for (const auto& a : e.value("also", std::vector<std::string>())) ids.push_back(a);
            std::error_code ec;
            b.enemies[i].model.clear();   // stays empty when this package has no model for it
            for (const auto& id : ids) if (fs::exists(ModelFile(id), ec)) { b.enemies[i].model = id; break; }
        }
        for (const auto& e : j.at("weapons")) b.weapons.push_back({e.at("id"), e.at("group"), e.at("name"), "weapon", e.value("where", ""), e.value("text", "")});
        const auto fill = [&](std::vector<Group>& out, const auto& keys, const std::vector<Entry>& from) {
            for (size_t i = 0; i < keys.size(); ++i) {
                const int n = int(std::count_if(from.begin(), from.end(), [&](const Entry& e) { return e.group == keys[i]; }));
                if (!n) continue;
                const auto it = names.find(keys[i]);
                out.push_back({keys[i], it == names.end() ? keys[i] : it->second.first, it == names.end() ? "" : it->second.second, int(i), n});
            }
        };
        fill(b.games, codex::kEnemies, b.enemies), fill(b.sets, codex::kWeapons, b.weapons);
        // the same game's name is not always right for its weapons
        for (auto& s : b.sets) if (s.key == "base") s.name = "Base game"; else if (s.key == "nightwatch") s.name = "Nightwatch guns"; else if (s.key == "strikes") s.name = "Strikes";
        const auto byName = [](const Entry& x, const Entry& y) { return std::pair(x.kind != "boss", x.name) < std::pair(y.kind != "boss", y.name); };
        std::stable_sort(b.enemies.begin(), b.enemies.end(), byName), std::stable_sort(b.weapons.begin(), b.weapons.end(), byName);
    } catch (const std::exception& e) { b.error = std::string("The codex could not be read: ") + e.what(); }
    return b;
}
std::map<std::string, Sprite> ReadSprites(const std::wstring& root) {
    std::map<std::string, Sprite> out;
    try {
        std::ifstream in(fs::path(root) / "data/codex/sprites.json", std::ios::binary);
        if (!in) return out;
        const auto j = nlohmann::json::parse(in);  // named: items() of a temporary would dangle
        for (const auto& [id, s] : j.items())
{
            Sprite x{(fs::path(root) / fs::path(s.at("file").get<std::string>())).wstring()};
            for (size_t c = 0; c < 4; ++c) x.uv[c] = {s.at("quad").at(c).at(0).get<float>(), s.at("quad").at(c).at(1).get<float>()};
            x.w = s.at("size").at(0), x.h = s.at("size").at(1);
            out[id] = std::move(x);
        }
    } catch (const std::exception& e) { platform::log::Warn("codex: sprites.json: {}", e.what()); }
    return out;
}
Mesh ReadMesh(const fs::path& file, std::string id) {
    Mesh m;
    m.id = std::move(id);
    std::ifstream in(file, std::ios::binary);
    char magic[4]{};
    uint32_t h[5]{};
    in.read(magic, 4), in.read(reinterpret_cast<char*>(h), sizeof(h));
    if (!in || std::memcmp(magic, "PMDL", 4) || h[0] != 1 || !h[1] || h[1] > 60000 || h[2] > 60000 || h[2] % 3) return m;
    in.read(reinterpret_cast<char*>(m.lo), 12), in.read(reinterpret_cast<char*>(m.hi), 12);
    m.v.resize(h[1]), m.i.resize(h[2]);
    in.read(reinterpret_cast<char*>(m.v.data()), std::streamsize(m.v.size() * sizeof(Vertex)));
    in.read(reinterpret_cast<char*>(m.i.data()), std::streamsize(m.i.size() * 2));
    m.ok = in && std::all_of(m.i.begin(), m.i.end(), [&](uint16_t i) { return i < m.v.size(); }) &&
           std::all_of(m.v.begin(), m.v.end(), [](const Vertex& v) { return std::isfinite(v.p[0] + v.p[1] + v.p[2]); });
    return m;
}

// The model as textured triangles from back to front, lit from the upper left. No depth buffer is needed at this size.
void DrawMesh(ImDrawList* dl, ImVec2 a, ImVec2 b) {
    const auto& m = u.mesh;
    const auto tex = overlay::GetTexture(ModelFile(m.id).wstring());
    if (!tex.id) return;
    const float cy = std::cos(u.yaw), sy = std::sin(u.yaw), cp = std::cos(u.pitch), sp = std::sin(u.pitch);
    const float mid[3]{(m.lo[0] + m.hi[0]) / 2, (m.lo[1] + m.hi[1]) / 2, (m.lo[2] + m.hi[2]) / 2};
    const float wide = std::hypot(m.hi[0] - m.lo[0], m.hi[2] - m.lo[2]), high = m.hi[1] - m.lo[1];
    const float radius = std::max(.01f, std::hypot(wide, high) / 2), dist = radius * 3.2f;
    const float w = b.x - a.x, h = b.y - a.y;
    const float scale = std::min(w / std::max(wide, .01f), h / std::max(high * cp + wide * std::abs(sp), .01f)) * .86f * u.zoom * dist;
    const ImVec2 c((a.x + b.x) / 2, (a.y + b.y) / 2);
    u.screen.resize(m.v.size());
    for (size_t i = 0; i < m.v.size(); ++i) {
        const auto& v = m.v[i];
        const float x = v.p[0] - mid[0], y = v.p[1] - mid[1], z = v.p[2] - mid[2];
        const float X = x * cy + z * sy, z1 = -x * sy + z * cy, Y = y * cp - z1 * sp, Z = y * sp + z1 * cp;   // +Z looks at the viewer
        const float d = std::max(dist - Z, radius * .2f);
        const float nx = v.n[0] * cy + v.n[2] * sy, n1 = -v.n[0] * sy + v.n[2] * cy, ny = v.n[1] * cp - n1 * sp, nz = v.n[1] * sp + n1 * cp;
        const float lit = std::clamp(.42f + .55f * std::max(0.f, -.45f * nx + .62f * ny + .64f * nz) + .16f * std::max(0.f, nx) , 0.f, 1.f);
        u.screen[i] = {c.x + X * scale / d, c.y - Y * scale / d, Z, lit};
    }
    const int triangles = int(m.i.size() / 3);
    u.order.resize(size_t(triangles));
    for (int t = 0; t < triangles; ++t) {
        const auto* q = &m.i[size_t(t) * 3];
        u.order[size_t(t)] = {u.screen[q[0]].z + u.screen[q[1]].z + u.screen[q[2]].z, t};
    }
    std::sort(u.order.begin(), u.order.end());
    dl->PushClipRect(a, b, true);
    dl->PushTexture(ImTextureID(tex.id));
    dl->PrimReserve(int(m.i.size()), int(m.v.size()));
    const auto base = ImDrawIdx(dl->_VtxCurrentIdx);
    for (size_t i = 0; i < m.v.size(); ++i) {
        const int l = int(u.screen[i].w * 255 + .5f);
        dl->PrimWriteVtx({u.screen[i].x, u.screen[i].y}, {m.v[i].uv[0], m.v[i].uv[1]}, IM_COL32(l, int(l * .97f), int(l * .92f), int(255 * std::min(1.f, u.fade))));
    }
    for (const auto& [_, t] : u.order) for (int k = 0; k < 3; ++k) dl->PrimWriteIdx(ImDrawIdx(base + m.i[size_t(t) * 3 + size_t(k)]));
    dl->PopTexture();
    dl->PopClipRect();
}
bool DrawPicture(ImDrawList* dl, ImVec2 a, ImVec2 b, const Sprite& s) {
    const auto tex = overlay::GetTexture(s.file);
    if (!tex.id) return false;
    const float w = s.w > 0 ? s.w : float(tex.width), h = s.h > 0 ? s.h : float(tex.height);
    const float k = std::min((b.x - a.x) / std::max(w, 1.f), (b.y - a.y) / std::max(h, 1.f)) * .88f;
    const ImVec2 c((a.x + b.x) / 2, (a.y + b.y) / 2), p(c.x - w * k / 2, c.y - h * k / 2), q(c.x + w * k / 2, c.y + h * k / 2);
    dl->AddImageQuad(ImTextureID(tex.id), p, {q.x, p.y}, q, {p.x, q.y}, s.uv[0], s.uv[1], s.uv[2], s.uv[3]);
    return true;
}

bool Hot() { return ImGui::IsItemHovered() || ImGui::IsItemFocused(); }
bool Button(const char* id, const std::string& label, ImVec2 at, ImVec2 size, bool on = true, bool strong = false) {
    ImGui::SetCursorScreenPos(at);
    ImGui::BeginDisabled(!on);
    const bool hit = ImGui::InvisibleButton(id, size, ImGuiButtonFlags_EnableNav);
    const bool hot = on && Hot();
    ImGui::EndDisabled();
    auto* dl = ImGui::GetWindowDrawList();
    const ImVec2 end(at.x + size.x, at.y + size.y);
    dl->AddRectFilled(at, end, strong ? IM_COL32(120, 88, 38, hot ? 255 : 210) : hot ? IM_COL32(84, 68, 40, 255) : IM_COL32(40, 33, 24, 255), 4 * K());
    dl->AddRect(at, end, on ? (hot ? kGold : kGoldDim) : IM_COL32(120, 110, 90, 60), 4 * K());
    const float s = 20;
    Text({at.x + (size.x - Width(s, label)) / 2, at.y + (size.y - s * K()) / 2 - K()}, s, on ? kText : IM_COL32(140, 130, 112, 140), label);
    return hit && on;
}
bool Switch(const char* id, ImVec2 at, bool on, bool usable) {
    const float k = K();
    const ImVec2 size(46 * k, 24 * k);
    ImGui::SetCursorScreenPos(at);
    ImGui::BeginDisabled(!usable);
    const bool hit = ImGui::InvisibleButton(id, size, ImGuiButtonFlags_EnableNav);
    const bool hot = usable && Hot();
    ImGui::EndDisabled();
    auto* dl = ImGui::GetWindowDrawList();
    const int alpha = usable ? 255 : 110;
    dl->AddRectFilled(at, {at.x + size.x, at.y + size.y}, on ? IM_COL32(96, 142, 74, alpha) : IM_COL32(74, 60, 52, alpha), size.y / 2);
    dl->AddRect(at, {at.x + size.x, at.y + size.y}, hot ? kGold : IM_COL32(0, 0, 0, 120), size.y / 2);
    dl->AddCircleFilled({on ? at.x + size.x - size.y / 2 : at.x + size.y / 2, at.y + size.y / 2}, size.y / 2 - 3 * k, IM_COL32(236, 228, 210, alpha));
    return hit && usable;
}
void Pennant(ImVec2 at, float h, ImU32 color) {  // the little flag
    auto* dl = ImGui::GetWindowDrawList();
    dl->AddLine(at, {at.x, at.y + h}, color, std::max(1.f, 2 * K()));
    dl->AddTriangleFilled(at, {at.x + h * .72f, at.y + h * .3f}, {at.x, at.y + h * .6f}, color);
}
void OpenNote(std::string key, std::string title, const codex::Store& store) {
    const auto* old = store.Find(key);
    strncpy_s(u.note, old ? old->text.c_str() : "", _TRUNCATE);
    u.flagKey = std::move(key), u.flagTitle = std::move(title), u.focusNote = true;
}
bool Contains(std::string a, std::string b) {
    const auto low = [](std::string& s) { for (char& c : s) c = char(std::tolower(uint8_t(c))); };
    low(a), low(b);
    return a.find(b) != std::string::npos;
}

void DrawGames(ImVec2 at, ImVec2 size, const codex::Store& store, bool weapons) {
    const float k = K();
    const auto& list = weapons ? u.book->sets : u.book->games;
    const bool hold = g_hold.load();
    ImGui::SetCursorScreenPos(at);
    ImGui::BeginChild("games", {size.x, size.y - 108 * k}, ImGuiChildFlags_NavFlattened);
    const float row = 42 * k;
    for (int i = 0; i < int(list.size()); ++i) {
        const auto& g = list[size_t(i)];
        ImGui::PushID(i);
        const ImVec2 p(ImGui::GetWindowPos().x, ImGui::GetWindowPos().y - ImGui::GetScrollY() + float(i) * (row + 2 * k));
        const float w = ImGui::GetWindowWidth() - 10 * k;
        const bool off = store.off & codex::Mask(weapons, g.bit), chosen = u.group[weapons] == i;
        ImGui::SetCursorScreenPos(p);
        if (ImGui::InvisibleButton("game", {w - 60 * k, row}, ImGuiButtonFlags_EnableNav)) u.group[weapons] = i, u.entry.clear(), u.scroll = true;
        const bool hot = Hot();
        auto* dl = ImGui::GetWindowDrawList();
        if (chosen || hot) dl->AddRectFilled(p, {p.x + w, p.y + row}, chosen ? kRowOn : kRow, 4 * k);
        if (chosen) dl->AddRectFilled(p, {p.x + 4 * k, p.y + row}, kGold);
        const bool flagged = store.Find((weapons ? "weapons:" : "game:") + g.key);
        Text({p.x + 14 * k, p.y + 11 * k}, 21, off ? kDim : kText, Fit(g.name, 21, w - (flagged ? 150 : 126) * k));
        const auto count = std::to_string(g.count);
        Text({p.x + w - 62 * k - Width(17, count), p.y + 14 * k}, 17, kDim, count);
        if (flagged) Pennant({p.x + w - 116 * k, p.y + 13 * k}, 18 * k, kRed);
        const bool fixed = weapons && (g.key == "base" || g.key == "eldenring");
        if (!fixed && Switch("on", {p.x + w - 52 * k, p.y + 10 * k}, !off, hold)) codex::SetOff(weapons, g.bit, !off);
        ImGui::PopID();
    }
    ImGui::EndChild();
    const uint64_t half = weapons ? 0xFFFFFFFF00000000ull : 0xFFFFFFFFull, all = store.off & half;
    const float y = at.y + size.y - 96 * k, w = (size.x - 18 * k) / 2;
    if (Button("allon", "All on", {at.x, y}, {w, 40 * k}, hold && all)) codex::SetAll(store.off & ~half);
    if (Button("baseonly", weapons ? "Base only" : "Base game only", {at.x + w + 8 * k, y}, {w, 40 * k}, hold)) {
        uint64_t off = store.off & ~half;
        for (const auto& g : list) if (g.key != (weapons ? "base" : "nightreign")) off |= codex::Mask(weapons, g.bit);
        codex::SetAll(off);
    }
    Text({at.x, y + 50 * k}, 17, kDim, hold ? "Changes count from the next expedition." : "Switches work in the Roundtable Hold.");
}

void DrawList(ImVec2 at, ImVec2 size, const codex::Store& store, bool weapons, const Group& group) {
    const float k = K();
    const auto& all = weapons ? u.book->weapons : u.book->enemies;
    float x = at.x;
    if (!weapons) for (int i = 0; i < 3; ++i) {
        const char* names[]{"All", "Bosses", "Enemies"};
        const float w = Width(18, names[i]) + 22 * k;
        ImGui::PushID(i);
        ImGui::SetCursorScreenPos({x, at.y});
        if (ImGui::InvisibleButton("kind", {w, 32 * k}, ImGuiButtonFlags_EnableNav)) u.kind = i, u.scroll = true;
        const bool hot = Hot();
        if (u.kind == i || hot) ImGui::GetWindowDrawList()->AddRectFilled({x, at.y}, {x + w, at.y + 32 * k}, u.kind == i ? kRowOn : kRow, 16 * k);
        Text({x + 11 * k, at.y + 7 * k}, 18, u.kind == i ? kGold : kDim, names[i]);
        ImGui::PopID();
        x += w + 4 * k;
    }
    ImGui::SetCursorScreenPos({x + 6 * k, at.y});
    ImGui::PushFont(Serif(), 18 * k);
    ImGui::PushStyleVar(ImGuiStyleVar_FramePadding, {8 * k, 6 * k});
    ImGui::SetNextItemWidth(at.x + size.x - x - 6 * k);
    if (ImGui::InputTextWithHint("##search", "Search", u.search, sizeof(u.search))) u.scroll = true;
    ImGui::PopStyleVar();
    ImGui::PopFont();

    ImGui::SetCursorScreenPos({at.x, at.y + 44 * k});
    ImGui::BeginChild("entries", {size.x, size.y - 44 * k}, ImGuiChildFlags_NavFlattened);
    if (std::exchange(u.scroll, false)) ImGui::SetScrollY(0);
    const float row = 38 * k, w = ImGui::GetWindowWidth() - 14 * k;
    int n = 0;
    std::string first;
    bool have = false;
    for (const auto& e : all) {
        if (*u.search ? !Contains(e.name, u.search) : e.group != group.key) continue;  // a search looks through every game
        if (!weapons && u.kind && (e.kind == "boss") != (u.kind == 1)) continue;
        if (first.empty()) first = e.id;
        have |= e.id == u.entry;
        const ImVec2 p(ImGui::GetWindowPos().x, ImGui::GetWindowPos().y - ImGui::GetScrollY() + float(n++) * (row + 2 * k));
        ImGui::PushID(e.id.c_str());
        ImGui::SetCursorScreenPos(p);
        if (ImGui::InvisibleButton("entry", {w, row}, ImGuiButtonFlags_EnableNav) || (ImGui::IsItemFocused() && ImGui::IsKeyPressed(ImGuiKey_GamepadFaceDown))) u.entry = e.id;
        const bool hot = Hot(), chosen = u.entry == e.id;
        if (ImGui::IsRectVisible(p, {p.x + w, p.y + row})) {
            auto* dl = ImGui::GetWindowDrawList();
            if (chosen || hot) dl->AddRectFilled(p, {p.x + w, p.y + row}, chosen ? kRowOn : kRow, 4 * k);
            const bool boss = e.kind == "boss";
            if (boss) { const ImVec2 c(p.x + 14 * k, p.y + row / 2); dl->AddQuadFilled({c.x, c.y - 6 * k}, {c.x + 6 * k, c.y}, {c.x, c.y + 6 * k}, {c.x - 6 * k, c.y}, kGold); }
            const bool flagged = store.Find((weapons ? "weapon:" : "enemy:") + e.id);
            Text({p.x + 28 * k, p.y + 8 * k}, 21, chosen ? kGold : kText, Fit(e.name, 21, w - (flagged ? 66 : 40) * k));
            if (flagged) Pennant({p.x + w - 24 * k, p.y + 10 * k}, 18 * k, kRed);
        }
        ImGui::PopID();
    }
    if (!n) Text({ImGui::GetWindowPos().x + 10 * k, ImGui::GetWindowPos().y + 10 * k}, 19, kDim, "Nothing found.");
    ImGui::EndChild();
    if (!have) u.entry = first;
}

void DrawEntry(ImVec2 at, ImVec2 size, const codex::Store& store, bool weapons) {
    const float k = K();
    const auto& all = weapons ? u.book->weapons : u.book->enemies;
    const auto it = std::find_if(all.begin(), all.end(), [&](const Entry& e) { return e.id == u.entry; });
    if (it == all.end()) return;
    const auto& e = *it;
    auto* dl = ImGui::GetWindowDrawList();
    // an entry without a model or picture in this package gets no frame: its text starts at the top
    const bool bare = !weapons && e.model.empty() && !u.sprites.contains(e.id);
    const ImVec2 a(at.x, at.y), b(at.x + size.x, bare ? at.y - 14 * k : at.y + size.y - 300 * k);
    if (!bare) {
    dl->AddRectFilledMultiColor(a, b, IM_COL32(84, 72, 56, 255), IM_COL32(60, 51, 40, 255), IM_COL32(24, 20, 16, 255), IM_COL32(36, 30, 23, 255));
    dl->AddRect(a, b, kGoldDim);
    // the model
    Sprite picture{(fs::path(g_root) / "data/codex/pics/weapons" / (e.id + ".etdi")).wstring()};
    const auto sprite = u.sprites.find(e.id);
    const bool flat = weapons || sprite != u.sprites.end();
    bool shown = false, waiting = false;
    if (flat) {
        static std::map<std::wstring, bool> there;
        const auto& s = weapons ? picture : sprite->second;
        if (u.picture != s.file) {
            if (!u.picture.empty()) overlay::ReleaseTextures(u.picture);
            u.picture = s.file;
        }
        const auto [f, fresh] = there.try_emplace(s.file, false);
        if (fresh) { std::error_code ec; f->second = fs::exists(s.file, ec); }
        if (f->second) shown = DrawPicture(dl, a, b, s), waiting = !shown;
    } else {
        if (u.wanted != e.model && !u.meshLoading.valid()) {
            if (!u.mesh.id.empty()) overlay::ReleaseTextures(ModelFile(u.mesh.id).wstring());
            u.mesh = {}, u.wanted = e.model, u.fade = 0, u.yaw = .5f, u.pitch = .12f, u.zoom = 1;
            u.meshLoading = std::async(std::launch::async, ReadMesh, ModelFile(e.model), e.model);
        }
        if (u.meshLoading.valid() && u.meshLoading.wait_for(std::chrono::seconds(0)) == std::future_status::ready) u.mesh = u.meshLoading.get();
        waiting = u.meshLoading.valid() || u.wanted != e.model;
        if (!waiting && u.mesh.ok) {
            u.fade += ImGui::GetIO().DeltaTime * 4;
            DrawMesh(dl, a, b), shown = true;
        }
        ImGui::SetCursorScreenPos(a);
        ImGui::InvisibleButton("turn", {b.x - a.x, b.y - a.y}, ImGuiButtonFlags_MouseButtonLeft | ImGuiButtonFlags_MouseButtonRight);
        auto& io = ImGui::GetIO();
        u.idle += io.DeltaTime;
        if (ImGui::IsItemActive()) u.yaw += io.MouseDelta.x * .009f, u.pitch = std::clamp(u.pitch + io.MouseDelta.y * .006f, -.6f, 1.2f), u.idle = 0;
        if (ImGui::IsItemHovered() && io.MouseWheel) u.zoom = std::clamp(u.zoom * std::pow(1.12f, io.MouseWheel), .5f, 4.f);
        if (u.idle > 1.5f) u.yaw += io.DeltaTime * .45f;
        if (shown) Text({b.x - Width(15, "Drag to turn, wheel to zoom") - 12 * k, b.y - 24 * k}, 15, IM_COL32(214, 200, 170, 120), "Drag to turn, wheel to zoom");
    }
    if (!shown) { const std::string t = waiting ? "Loading..." : "No picture yet"; Text({(a.x + b.x - Width(20, t)) / 2, (a.y + b.y) / 2 - 10 * k}, 20, kDim, t); }
    }

    // name and text
    float y = b.y + 14 * k;
    Text({at.x, y}, 34, kGold, Fit(e.name, 34, size.x - 250 * k));
    const auto key = (weapons ? "weapon:" : "enemy:") + e.id;
    const auto* note = store.Find(key);
    if (Button("flag", note ? "Edit flag" : "Flag this", {at.x + size.x - 150 * k, y}, {150 * k, 38 * k}, true, note != nullptr)) OpenNote(key, e.name, store);
    y += 46 * k;
    std::string game;
    for (const auto& g : weapons ? u.book->sets : u.book->games) if (g.key == e.group) game = g.name;
    Text({at.x, y}, 18, kDim, game + (weapons ? "" : e.kind == "boss" ? "  -  Boss" : "  -  Enemy"));
    y += 30 * k;
    const auto para = [&](float s, ImU32 c, const std::string& t) {
        if (t.empty()) return;
        Text({at.x, y}, s, c, t, size.x);
        y += Serif()->CalcTextSizeA(s * k, FLT_MAX, size.x, t.c_str()).y + 8 * k;
    };
    para(20, kText, e.where.empty() ? "" : "Found in: " + e.where);
    para(20, IM_COL32(206, 196, 176, 255), e.text);
    if (note && !note->text.empty()) para(17, kRed, "Your note: " + Fit(note->text, 17, size.x - 100 * k));
}

void DrawFeedback(ImVec2 at, ImVec2 size, const codex::Store& store) {
    const float k = K();
    Text(at, 30, kGold, "Notes for the developer");
    Text({at.x, at.y + 42 * k}, 19, kDim, "Flag an enemy, a boss, a weapon or a whole game anywhere in the codex and write down what is wrong or needs balancing.");
    const auto* general = store.Find("general");
    const float y = at.y + 82 * k;
    if (Button("general", general ? "Edit general note" : "Write a general note", {at.x, y}, {240 * k, 42 * k})) OpenNote("general", "General note", store);
    const auto status = codex::Status();
    if (Button("send", codex::Online() ? "Send to the developer" : "Save and copy all notes", {at.x + 256 * k, y}, {290 * k, 42 * k}, !store.notes.empty() && !status.busy, true)) codex::Send();
    if (!status.text.empty()) Text({at.x + 566 * k, y + 10 * k}, 19, status.busy ? kDim : status.ok ? kGreen : kRed, status.text, size.x - 566 * k);
    ImGui::SetCursorScreenPos({at.x, y + 66 * k});
    ImGui::BeginChild("notes", {size.x, size.y - 150 * k}, ImGuiChildFlags_NavFlattened);
    if (store.notes.empty()) Text(ImGui::GetWindowPos(), 21, kDim, "No flags yet.");
    float h = 0;
    for (size_t i = 0; i < store.notes.size(); ++i) {
        const auto& n = store.notes[i];
        const std::string words = n.text.empty() ? "Flagged without a note." : n.text;
        const float wrap = size.x - 330 * k, tall = Serif()->CalcTextSizeA(19 * k, FLT_MAX, wrap, words.c_str()).y + 54 * k;
        const ImVec2 p(ImGui::GetWindowPos().x, ImGui::GetWindowPos().y - ImGui::GetScrollY() + h);
        ImGui::PushID(int(i));
        ImGui::GetWindowDrawList()->AddRectFilled(p, {p.x + size.x - 14 * k, p.y + tall}, kRow, 4 * k);
        Pennant({p.x + 14 * k, p.y + 13 * k}, 20 * k, kRed);
        Text({p.x + 42 * k, p.y + 10 * k}, 22, kText, n.title + (n.key.starts_with("game:") ? "  (whole game)" : n.key.starts_with("weapons:") ? "  (all weapons)" : "") + (n.sent ? "  -  sent" : ""));
        Text({p.x + 42 * k, p.y + 40 * k}, 19, kDim, words, wrap);
        if (Button("edit", "Edit", {p.x + size.x - 250 * k, p.y + 10 * k}, {100 * k, 34 * k})) OpenNote(n.key, n.title, store);
        if (Button("remove", "Remove", {p.x + size.x - 142 * k, p.y + 10 * k}, {110 * k, 34 * k})) codex::Unflag(n.key);
        ImGui::PopID();
        h += tall + 8 * k;
    }
    ImGui::EndChild();
}

void DrawNote(const codex::Store& store) {
    const float k = K();
    const auto screen = ImGui::GetIO().DisplaySize;
    const ImVec2 size(760 * k, 420 * k), at((screen.x - size.x) / 2, (screen.y - size.y) / 2);
    ImGui::SetNextWindowPos({0, 0});
    ImGui::SetNextWindowSize(screen);
    ImGui::SetNextWindowFocus();
    ImGui::PushStyleColor(ImGuiCol_WindowBg, IM_COL32(0, 0, 0, 170));
    ImGui::Begin("##codexnote", nullptr, ImGuiWindowFlags_NoDecoration | ImGuiWindowFlags_NoMove | ImGuiWindowFlags_NoSavedSettings);
    auto* dl = ImGui::GetWindowDrawList();
    dl->AddRectFilled(at, {at.x + size.x, at.y + size.y}, IM_COL32(26, 21, 16, 255), 6 * k);
    dl->AddRect(at, {at.x + size.x, at.y + size.y}, kGold, 6 * k, 0, 1.5f * k);
    Text({at.x + 26 * k, at.y + 20 * k}, 28, kGold, Fit("Flag: " + u.flagTitle, 28, size.x - 52 * k));
    Text({at.x + 26 * k, at.y + 58 * k}, 18, kDim, "What is wrong, or what should change? You can also leave it empty.");
    ImGui::SetCursorScreenPos({at.x + 26 * k, at.y + 90 * k});
    ImGui::PushFont(Serif(), 21 * k);
    ImGui::PushStyleVar(ImGuiStyleVar_FramePadding, {12 * k, 10 * k});
    if (std::exchange(u.focusNote, false)) ImGui::SetKeyboardFocusHere();
    ImGui::InputTextMultiline("##note", u.note, sizeof(u.note), {size.x - 52 * k, 240 * k}, ImGuiInputTextFlags_WordWrap);
    ImGui::PopStyleVar();
    ImGui::PopFont();
    const float y = at.y + size.y - 66 * k;
    const bool known = store.Find(u.flagKey) != nullptr;
    if (Button("save", "Save flag", {at.x + 26 * k, y}, {170 * k, 42 * k}, true, true)) {
        codex::Flag({u.flagKey, u.flagTitle, u.note, g_loop.load()});
        u.flagKey.clear();
    }
    if (known && Button("drop", "Remove flag", {at.x + 210 * k, y}, {170 * k, 42 * k})) codex::Unflag(u.flagKey), u.flagKey.clear();
    if (Button("cancel", "Cancel", {at.x + size.x - 166 * k, y}, {140 * k, 42 * k})) u.flagKey.clear();
    ImGui::End();
    ImGui::PopStyleColor();
}

void FeedPad() {
    auto& io = ImGui::GetIO();
    const unsigned pad = g_pad.load();
    io.BackendFlags |= ImGuiBackendFlags_HasGamepad;
    io.ConfigFlags |= ImGuiConfigFlags_NavEnableGamepad;
    const std::pair<unsigned, ImGuiKey> keys[]{{XINPUT_GAMEPAD_DPAD_UP, ImGuiKey_GamepadDpadUp}, {XINPUT_GAMEPAD_DPAD_DOWN, ImGuiKey_GamepadDpadDown}, {XINPUT_GAMEPAD_DPAD_LEFT, ImGuiKey_GamepadDpadLeft},
        {XINPUT_GAMEPAD_DPAD_RIGHT, ImGuiKey_GamepadDpadRight}, {XINPUT_GAMEPAD_A, ImGuiKey_GamepadFaceDown}};
    for (const auto& [b, key] : keys) io.AddKeyEvent(key, (pad & b) != 0);
    static unsigned before = 0;
    const unsigned now = pad & ~before;
    before = pad;
    if (now & XINPUT_GAMEPAD_LEFT_SHOULDER) u.tab = (u.tab + 2) % 3;
    if (now & XINPUT_GAMEPAD_RIGHT_SHOULDER) u.tab = (u.tab + 1) % 3;
    if (now & XINPUT_GAMEPAD_B) { if (u.flagKey.empty()) g_open = false; else u.flagKey.clear(); }
}
}  // namespace

void Init(const std::wstring& root) { g_root = root; }
bool IsOpen() { return g_open.load(); }
void SetOpen(bool open) { g_open = open; }

// The book in the Roundtable Hold (m10_00_00_00, talk 603001000): the place and reach of the game's own "Open Visual Codex" prompt.
bool AtBook() {
    const auto me = game::MainPlayer();
    const auto p = me ? game::Position(me) : std::nullopt;
    const auto yaw = me ? game::Yaw(me) : std::nullopt;
    if (!p || !yaw) return false;
    // The game shifts its zero point in steps of 8 m while one walks: the book's own invisible character (c0100) shows where it is now.
    static std::optional<game::Vec3> book;
    static ULONGLONG next = 0;
    if (const ULONGLONG now = GetTickCount64(); now >= next) {
        next = now + 500;
        const auto grid = [](float a, float b) { const float d = a - b; return std::abs(d - std::round(d / 8) * 8) < .06f; };
        const auto before = book;
        book.reset();
        for (const auto& c : game::chars::All())
            if (!c.player && c.npcParam == 500010300 && std::abs(c.pos.y - 10.287f) < .3f && grid(c.pos.x, -23.282f) && grid(c.pos.z, 46.015f)) { book = c.pos; break; }
        if (book && (!before || std::hypot(book->x - before->x, book->z - before->z) > 1)) platform::log::Info("codex: the book is at {:.2f} {:.2f} {:.2f}", book->x, book->y, book->z);
    }
    if (!book) return false;
    const float dx = book->x - p->x, dy = book->y - p->y, dz = book->z - p->z, flat = std::hypot(dx, dz);
    return flat < 2.6f && std::abs(dy) < 2.5f && (flat < .3f || (-std::sin(*yaw) * dx - std::cos(*yaw) * dz) / flat > -.1f);
}
void PressInteract() {  // for the game: its own codex
    std::thread([scan = WORD(MapVirtualKeyW('F', MAPVK_VK_TO_VSC))] {
        const auto send = [&](DWORD up) { INPUT i{}; i.type = INPUT_KEYBOARD; i.ki.wScan = scan; i.ki.dwFlags = KEYEVENTF_SCANCODE | up; SendInput(1, &i, sizeof(i)); };
        send(0); Sleep(120); send(KEYEVENTF_KEYUP);
    }).detach();
}

void Tick(bool hold, int loop) {
    g_hold = hold, g_loop = loop;
    const bool open = g_open.load();
    static bool before = false;
    if (open != std::exchange(before, open)) {
        if (open) arena2d::InjectPad(0, 0, false);  // only so that the pad is read through our hook, which holds it back from the game
        platform::input_block::Set(open);
        platform::log::Info("codex: {}", open ? "opened" : "closed");
    }
    arena2d::Pad pad{};
    const bool have = arena2d::ReadPad(pad);
    unsigned buttons = have ? pad.buttons : 0;
    static bool both = false;
    const bool chord = (buttons & (XINPUT_GAMEPAD_LEFT_THUMB | XINPUT_GAMEPAD_RIGHT_THUMB)) == (XINPUT_GAMEPAD_LEFT_THUMB | XINPUT_GAMEPAD_RIGHT_THUMB);
    if (chord && !both) g_open = false;
    both = chord;
    static ULONGLONG pass = 0;  // until then the interact key belongs to the game
    const ULONGLONG now = GetTickCount64();
    DWORD pid = 0;
    GetWindowThreadProcessId(GetForegroundWindow(), &pid);
    const bool focused = pid == GetCurrentProcessId();
    if (g_original && !g_open && !platform::input_block::On()) {
        g_original = false, pass = now + 2000;
        platform::input_block::HoldInteract(false);
        if (focused) PressInteract();
    }
    const bool near_ = hold && now > pass && !g_open && !game::NativeMenuOpen() && AtBook();
    if (near_ != g_near.exchange(near_)) {
        if (near_) arena2d::InjectPad(0, 0, false);  // the pad is read through our hook
        platform::log::Info("codex: {} the book", near_ ? "at" : "left");
    }
    platform::input_block::HoldInteract(near_);
    static bool down = true;
    const bool press = (focused && (GetAsyncKeyState('F') & 0x8000)) || (buttons & XINPUT_GAMEPAD_Y);
    if (near_ && press && !down && !platform::input_block::On()) g_open = true, g_near = false;
    down = press;
    if (have && std::abs(int(pad.ly)) > 16000) buttons |= pad.ly > 0 ? XINPUT_GAMEPAD_DPAD_UP : XINPUT_GAMEPAD_DPAD_DOWN;
    g_pad = g_open ? buttons : 0;
}

void Draw() {
    if (!g_open) {
        if (g_near) {
            const char* line = "POOPREIGN Codex: choose your games and weapons, leave feedback";
            const auto size = ImGui::GetIO().DisplaySize;
            const float px = 22 * K(), w = Width(22, line), x = (size.x - w) / 2, y = size.y * .69f;
            auto* list = ImGui::GetForegroundDrawList();
            list->AddRectFilled({x - 16 * K(), y - 8 * K()}, {x + w + 16 * K(), y + px + 10 * K()}, IM_COL32(13, 11, 9, 190), 4 * K());
            list->AddText(Serif(), px, {x, y}, kGold, line);
        }
        if (std::exchange(u.wasOpen, false)) {
            overlay::ReleaseTextures((fs::path(g_root) / "data/codex").wstring());
            if (!u.picture.empty()) overlay::ReleaseTextures(u.picture);
            u.mesh = {}, u.wanted.clear(), u.picture.clear(), u.flagKey.clear();
            ImGui::GetIO().ConfigFlags &= ~ImGuiConfigFlags_NavEnableGamepad;
        }
        return;
    }
    u.wasOpen = true;
    if (!u.book && !u.loading.valid()) u.loading = std::async(std::launch::async, ReadBook, g_root), u.sprites = ReadSprites(g_root);
    if (u.loading.valid() && u.loading.wait_for(std::chrono::seconds(0)) == std::future_status::ready) u.book = u.loading.get();
    FeedPad();
    const auto store = codex::Get();
    const float k = K();
    const auto screen = ImGui::GetIO().DisplaySize;
    ImGui::PushStyleVar(ImGuiStyleVar_Alpha, 1.f);
    ImGui::PushStyleVar(ImGuiStyleVar_WindowBorderSize, 0.f);
    ImGui::PushStyleVar(ImGuiStyleVar_WindowPadding, ImVec2(0, 0));
    ImGui::PushStyleVar(ImGuiStyleVar_ScrollbarSize, 8 * k);
    ImGui::PushStyleVar(ImGuiStyleVar_FrameRounding, 4 * k);
    ImGui::PushStyleColor(ImGuiCol_WindowBg, IM_COL32(13, 11, 9, 244));
    ImGui::PushStyleColor(ImGuiCol_ChildBg, IM_COL32(0, 0, 0, 0));
    ImGui::PushStyleColor(ImGuiCol_FrameBg, IM_COL32(40, 33, 24, 255));
    ImGui::PushStyleColor(ImGuiCol_Text, kText);
    ImGui::PushStyleColor(ImGuiCol_TextDisabled, kDim);
    ImGui::PushStyleColor(ImGuiCol_ScrollbarBg, IM_COL32(0, 0, 0, 0));
    ImGui::PushStyleColor(ImGuiCol_ScrollbarGrab, kGoldDim);
    ImGui::PushStyleColor(ImGuiCol_NavCursor, kGold);
    ImGui::SetNextWindowPos({0, 0});
    ImGui::SetNextWindowSize(screen);
    ImGui::Begin("##codex", nullptr, ImGuiWindowFlags_NoDecoration | ImGuiWindowFlags_NoMove | ImGuiWindowFlags_NoSavedSettings | ImGuiWindowFlags_NoBringToFrontOnFocus);
    auto* dl = ImGui::GetWindowDrawList();
    // everything stands in a 16:9 field, also on a wider screen
    const float wide = std::min(screen.x, screen.y * 16 / 9), left = (screen.x - wide) / 2 + 70 * k, right = (screen.x + wide) / 2 - 70 * k, room = right - left;
    Text({left, 38 * k}, 46, kGold, "POOPREIGN Codex");
    const char* tabs[]{"Enemies & bosses", "Weapons", "Feedback"};
    float x = left + 420 * k;
    for (int i = 0; i < 3; ++i) {
        const std::string name = i == 2 && !store.notes.empty() ? std::format("{} ({})", tabs[i], store.notes.size()) : tabs[i];
        const float w = Width(25, name);
        ImGui::PushID(i);
        ImGui::SetCursorScreenPos({x - 14 * k, 44 * k});
        if (ImGui::InvisibleButton("tab", {w + 28 * k, 44 * k}, ImGuiButtonFlags_EnableNav)) u.tab = i, u.entry.clear(), u.search[0] = 0, u.scroll = true;
        const bool hot = Hot();
        ImGui::PopID();
        Text({x, 51 * k}, 25, u.tab == i ? kGold : hot ? kText : kDim, name);
        if (u.tab == i) dl->AddRectFilled({x, 86 * k}, {x + w, 88.5f * k}, kGold);
        x += w + 46 * k;
    }
    if (Button("close", "Close", {right - 110 * k, 46 * k}, {110 * k, 38 * k})) g_open = false;
    if (Button("original", "Original Visual Codex", {right - 342 * k, 46 * k}, {220 * k, 38 * k})) g_original = true, g_open = false;
    if (g_hold && g_loop > 1) {  // back to loop 1: asks once more
        static double asked = -10;
        const bool sure = ImGui::GetTime() - asked < 5;
        if (Button("end", sure ? "Sure? Back to loop 1" : "End this run", {right - 554 * k, 46 * k}, {200 * k, 38 * k}, true, sure)) {
            if (sure) poopreign::loop::RequestEnd(), asked = -10; else asked = ImGui::GetTime();
        }
    }
    dl->AddLine({left, 100 * k}, {right, 100 * k}, kGoldDim);
    const float top = 122 * k, bottom = screen.y - 62 * k;
    if (!u.book) Text({left, top}, 24, kDim, "Loading...");
    else if (!u.book->error.empty()) Text({left, top}, 24, kRed, u.book->error);
    else if (u.tab == 2) DrawFeedback({left, top}, {room, bottom - top}, store);
    else {
        const bool weapons = u.tab == 1;
        const auto& list = weapons ? u.book->sets : u.book->games;
        if (!list.empty()) {
            u.group[weapons] = std::clamp(u.group[weapons], 0, int(list.size()) - 1);
            const auto& g = list[size_t(u.group[weapons])];
            const float a = 390 * k, b = 460 * k, gap = 32 * k;
            DrawGames({left, top}, {a, bottom - top}, store, weapons);
            const float mx = left + a + gap;
            Text({mx, top - 4 * k}, 28, kGold, Fit(g.name, 28, b - 170 * k));
            const auto key = (weapons ? "weapons:" : "game:") + g.key;
            const bool flagged = store.Find(key) != nullptr;
            if (Button("flaggame", flagged ? "Edit flag" : weapons ? "Flag all" : "Flag game", {mx + b - 150 * k, top - 6 * k}, {150 * k, 36 * k}, true, flagged)) OpenNote(key, g.name, store);
            const std::string about = weapons && g.key == "base" ? "The game's own weapons. They always stay on." : weapons && g.key == "eldenring" ? "Not in the loot yet, only in the developer tools." : g.about;
            Text({mx, top + 38 * k}, 17, kDim, about, b);
            const float down = 48 * k + Serif()->CalcTextSizeA(17 * k, FLT_MAX, b, about.c_str()).y;
            DrawList({mx, top + down}, {b, bottom - top - down}, store, weapons, g);
            DrawEntry({mx + b + gap, top}, {right - mx - b - gap, bottom - top}, store, weapons);
        }
    }
    Text({left, screen.y - 40 * k}, 17, kDim, "Esc: close      Controller: LB / RB: tabs, A: choose, B: back and close");
    ImGui::End();
    if (!u.flagKey.empty()) DrawNote(store);
    if (ImGui::IsKeyPressed(ImGuiKey_Escape, false)) { if (u.flagKey.empty()) g_open = false; else u.flagKey.clear(); }
    ImGui::PopStyleColor(8);
    ImGui::PopStyleVar(5);
}
}  // namespace nbl::lab::codex_menu
