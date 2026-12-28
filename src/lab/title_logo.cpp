// The title is found by looking: while no player exists, the red channel of the DAYBREAK lettering's place on the screen is read back
// (platform::overlay::ReadScreen, ~12 times a second) and compared with the lettering's shape. The sticker lies on the NIGHTREIGN line
// above it, outside the region looked at, so it never disturbs its own check.
#include "lab/title_logo.hpp"

#include <algorithm>
#include <atomic>
#include <cmath>
#include <filesystem>
#include <optional>
#include <string_view>

#include <imgui.h>

#include "game/chr.hpp"
#include "platform/d3d12_overlay.hpp"
#include "platform/log.hpp"

namespace nbl::lab::title_logo {
namespace {

// all in a centred 1920x1080 picture; the same numbers as in tools/codex/title_poop.py (BOX, PROBE, GRID)
constexpr float kSticker[4] = {636, 232, 336, 144};
constexpr int kCols = 72, kRows = 10, kParts = 4;
constexpr platform::overlay::ScreenProbe kProbe{600, 376, 720, 150, kCols, kRows};
// mean red per cell (hex, 0-15) of the original title: tools/codex/title_poop.py --probe <screenshot>
constexpr std::string_view kShape[kRows] = {
    "000000000000000000000000000000000000000000000000000000000000000000000000",
    "001233222200122322223222232210000013233333220000000222223222222300000222",
    "001476676200046564345757556666400003585755655330000146899666767600000147",
    "000006876000016820000a78000387830000097800037453000001997000003700000009",
    "0000018784001682000019a810018ba40000198a10005566000001b9910000010000004b",
    "1000012989415941000019991113ab9100011abb11117975100001ba9111127100001297",
    "21000013a9a6b62100012bab568cd93210012bcc3227bb72100012cbb7787a82100128b3",
    "721000126ccd931000013ccb578bddd731113beddccdd421000013ddc9999b9210124bbb",
    "d42100023aee731000024eec42236eee73124cee658eec42100024eec43234931123bc88",
    "fa4200024bfe831000135efd52124bffa4225dfe544cffd5321135ffd42112334348f942",
};
constexpr float kAlike = 0.80f;  // every quarter of the lettering must match this well (a window in front of the logo hides the sticker)

std::atomic<bool> g_look{true};  // no player: the title may be on screen

float Shape(int row, int col) {
    const char c = kShape[row][size_t(col)];
    return (c <= '9' ? c - '0' : c - 'a' + 10) / 15.f;
}

// How much of the logo's own contrast is on screen (0: something else is there, 1: the full logo; between: it is fading).
float LogoStrength(const std::vector<float>& cells) {
    if (cells.size() != size_t(kCols * kRows)) return 0;
    float weakest = 1;
    constexpr int width = kCols / kParts;
    for (int part = 0; part < kParts; ++part) {
        float sa = 0, sb = 0, aa = 0, bb = 0, ab = 0;
        for (int r = 0; r < kRows; ++r)
            for (int c = part * width; c < (part + 1) * width; ++c) {
                const float a = Shape(r, c), b = cells[size_t(r * kCols + c)];
                sa += a; sb += b; aa += a * a; bb += b * b; ab += a * b;
            }
        constexpr float n = float(kRows * width);
        const float va = aa - sa * sa / n, vb = bb - sb * sb / n, cov = ab - sa * sb / n;
        if (vb < n * 0.0004f || cov < kAlike * std::sqrt(va * vb)) return 0;  // flat (black) or another picture
        weakest = std::min(weakest, cov / va);
    }
    return std::clamp(weakest * 2, 0.f, 1.f);  // full at half the contrast: an HDR back buffer holds a flatter picture
}

}  // namespace

void Tick(float) { g_look = game::MainPlayer() == 0; }

void Draw(const std::wstring& root) {
    static float shown = 0, target = 0;
    static unsigned seen = 0;
    static std::optional<unsigned> ignore;  // an answer from before the look began is stale
    static bool reported = false;
    if (!g_look) {
        shown = target = 0;
        ignore.reset();
        return;
    }
    unsigned serial = 0;
    const auto* cells = platform::overlay::ReadScreen(kProbe, &serial);
    if (!ignore) ignore = serial;
    if (cells && serial != *ignore && serial != seen) {
        seen = serial;
        target = LogoStrength(*cells);
        if (target > 0 && !reported) {
            reported = true;
            platform::log::Info("title: logo found, sticker on (strength {:.2f})", target);
        }
    }
    const float step = ImGui::GetIO().DeltaTime * 8;  // 1/8 s
    shown += std::clamp(target - shown, -step, step);
    if (shown < 0.01f) return;
    static const std::wstring picture = (std::filesystem::path(root) / "data/codex/title_poop.etdi").wstring();
    const auto texture = platform::overlay::GetTexture(picture);
    if (!texture.id) return;
    const ImVec2 size = ImGui::GetIO().DisplaySize;
    const float s = std::min(size.x / 1920, size.y / 1080);
    const float x = (size.x - 1920 * s) / 2 + kSticker[0] * s, y = (size.y - 1080 * s) / 2 + kSticker[1] * s;
    ImGui::GetBackgroundDrawList()->AddImage(static_cast<ImTextureID>(texture.id), {x, y}, {x + kSticker[2] * s, y + kSticker[3] * s}, {0, 0}, {1, 1},
                                             IM_COL32(255, 255, 255, int(shown * 255)));
}

}  // namespace nbl::lab::title_logo
