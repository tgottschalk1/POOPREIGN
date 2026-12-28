#include "lab/boss_hud.hpp"

#include <algorithm>
#include <cmath>
#include <filesystem>
#include <format>

#include <imgui.h>

#include "platform/d3d12_overlay.hpp"

namespace nbl::lab::boss_hud {
namespace {

std::filesystem::path g_assets;
struct Animation {
    uint64_t encounter = 0;
    int hp = 0, maxHp = 0;
    float trail = 0, hold = 0, damageTime = 0, deadTime = 0;
    int64_t damage = 0;
} g;

ImU32 White(float alpha) { return IM_COL32(255, 255, 255, static_cast<int>(255 * alpha)); }

}  // namespace

void Init(const std::wstring& assetDir) {
    g_assets = assetDir;
    platform::overlay::SetBossFontPath((g_assets / "font_boss.ttf").string());
}
void Reset() { g = {}; }

void Draw(const View& view) {
    if (view.maxHp <= 0 || view.name.empty()) { Reset(); return; }
    const int hp = std::clamp(view.hp, 0, view.maxHp);
    const float fraction = static_cast<float>(hp) / static_cast<float>(view.maxHp);
    const float dt = std::clamp(ImGui::GetIO().DeltaTime, 0.f, .1f);
    // New actors, shared-pool changes, healing and F4/F5 reset immediately.
    // None should look like a hit against the previous encounter.
    if (g.maxHp != view.maxHp || g.encounter != view.encounter || hp > g.hp) {
        g = {};
        g.encounter = view.encounter;
        g.maxHp = view.maxHp;
        g.hp = hp;
        g.trail = fraction;
    }
    if (hp < g.hp) {
        g.damage += static_cast<int64_t>(g.hp) - hp;
        g.damageTime = 1.6f;
        g.hold = .6f;
    }
    g.hp = hp;
    g.hold = std::max(0.f, g.hold - dt);
    if (g.hold <= 0) g.trail = std::max(fraction, g.trail - dt * .45f);
    g.damageTime = std::max(0.f, g.damageTime - dt);
    if (g.damageTime <= 0) g.damage = 0;
    g.deadTime = hp == 0 ? g.deadTime + dt : 0;
    const float alpha = 1.f - std::clamp((g.deadTime - 1.f) / .5f, 0.f, 1.f);
    if (alpha <= 0) return;

    // Original /menu/01_000_fe.gfx, BossList/Boss/HP: 1920x1080 canvas,
    // (461,855), 1000x11; MenuFont_01 title field (459,820.5), 24 px, #ccc.
    // Fit its central canvas on other aspect ratios, as the native HUD does.
    const ImVec2 display = ImGui::GetIO().DisplaySize;
    const float scale = std::min(display.x / 1920.f, display.y / 1080.f);
    if (scale <= 0) return;
    const ImVec2 origin((display.x - 1920.f * scale) * .5f, (display.y - 1080.f * scale) * .5f);
    const auto at = [&](float x, float y) { return ImVec2(origin.x + x * scale, origin.y + y * scale); };
    ImDrawList* dl = ImGui::GetForegroundDrawList();
    const ImU32 white = White(alpha);
    const auto cap = platform::overlay::GetTexture((g_assets / L"boss_cap.etdi").wstring());
    const auto gauge = [&](const wchar_t* name, float filled, ImU32 top, ImU32 bottom, bool endpoint) {
        if (filled <= 0) return;
        const auto texture = platform::overlay::GetTexture((g_assets / name).wstring());
        const ImVec2 lo = at(461, 855), hi = at(461 + 1000 * filled, 866);
        if (texture.id)
            dl->AddImage(static_cast<ImTextureID>(texture.id), lo, hi, ImVec2(0, 0), ImVec2(filled, 1), white);
        else
            dl->AddRectFilledMultiColor(lo, hi, top, top, bottom, bottom);
        if (endpoint && cap.id) {
            // The original timeline translates a fixed 30 px highlight with
            // the mask; it never shrinks the artwork when HP decreases.
            dl->PushClipRect(lo, hi, true);
            const float edge = 461 + 1000 * filled;
            dl->AddImage(static_cast<ImTextureID>(cap.id), at(edge - 30, 855), at(edge, 866), ImVec2(0, 0), ImVec2(1, 1), white);
            dl->PopClipRect();
        }
    };
    // Native background, yellow recent damage and red remaining HP artwork,
    // cropped from this owner's atlas by tools/lab/build_boss_hud.py.
    gauge(L"boss_bg.etdi", 1, IM_COL32(18, 17, 16, static_cast<int>(230 * alpha)), IM_COL32(12, 11, 10, static_cast<int>(230 * alpha)), false);
    gauge(L"boss_damage.etdi", g.trail, IM_COL32(167, 142, 25, static_cast<int>(255 * alpha)), IM_COL32(100, 75, 8, static_cast<int>(255 * alpha)), true);
    gauge(L"boss_hp.etdi", fraction, IM_COL32(105, 25, 20, static_cast<int>(255 * alpha)), IM_COL32(58, 13, 10, static_cast<int>(255 * alpha)), true);

    ImFont* font = static_cast<ImFont*>(platform::overlay::BossFont());
    if (!font) font = ImGui::GetFont();
    const float size = 24 * scale;
    const ImVec2 title = at(459, 820.5f);
    const ImU32 text = IM_COL32(204, 204, 204, static_cast<int>(255 * alpha));
    const ImU32 shadow = IM_COL32(0, 0, 0, static_cast<int>(200 * alpha));
    // The native title field is 800 px wide; clip long labels before damage text.
    dl->PushClipRect(at(458, 814), at(1260, 855), true);
    dl->AddText(font, size, ImVec2(title.x + scale, title.y + scale), shadow, view.name.c_str());
    dl->AddText(font, size, title, text, view.name.c_str());
    dl->PopClipRect();
    if (g.damage > 0) {
        const std::string damage = std::format("{}", g.damage);
        const float damageSize = 21 * scale;
        const float width = font->CalcTextSizeA(damageSize, 10000, 0, damage.c_str()).x;
        const ImVec2 position = at(1461, 820.5f);
        dl->AddText(font, damageSize, ImVec2(position.x - width + scale, position.y + scale), shadow, damage.c_str());
        dl->AddText(font, damageSize, ImVec2(position.x - width, position.y), text, damage.c_str());
    }
}

}  // namespace nbl::lab::boss_hud
