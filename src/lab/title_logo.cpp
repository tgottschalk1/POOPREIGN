// The title is found by looking: while no player exists, the red channel of the place where the logo has its REIGN is read back
// (platform::overlay::ReadScreen, ~12 times a second) and compared with the shape of these letters. The sticker lies on the NIGHT
// beside them, outside the region looked at, so it never disturbs its own check.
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

// all in a centred 1920x1080 picture; the same numbers as in tools/codex/title_poop.py (SCREEN, PROBE, GRID)
constexpr float kSticker[4] = {195, 281, 823, 353};
constexpr int kCols = 64, kRows = 10, kParts = 4;
constexpr platform::overlay::ScreenProbe kProbe{1000, 396, 656, 160, kCols, kRows};
// mean red per cell (hex, 0-15) of the untouched title: tools/codex/title_poop.py --probe <screenshot>
constexpr std::string_view kShape[kRows] = {
    "2222221000001232222222200012221000000134444331000021000001111111",
    "0463113640000027522222400004620000034310001253000035200000001310",
    "0262000383000016400000100004620000341000000003000046641000000310",
    "1273000282000018400000000003520003300000000000000134256200000410",
    "0283000530000028644443000003520005500000000000000055004640001210",
    "0682157300000027511113000002520016720000002344100055000265200310",
    "0462004520000004300000000002520003640000000144000045000013850410",
    "0352000255000015300000000003730001242000000044000055000000265610",
    "0452000036510015511000220003530000015621000165000054000000005620",
    "1232100000122123233433300012231000000224554331011222100000000210",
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
