#pragma once
// Pictures of codex models: many games keep their creatures almost black and rely on their own lights. Lifted to a readable middle.
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <vector>

namespace nbl::platform {
inline void BrightenModel(std::vector<uint8_t>& rgba) {
    double sum = 0, n = 0;
    for (size_t i = 0; i + 3 < rgba.size(); i += 4)
        if (rgba[i + 3] > 127 && rgba[i] + rgba[i + 1] + rgba[i + 2] > 6) sum += (rgba[i] * .3 + rgba[i + 1] * .59 + rgba[i + 2] * .11) / 255, ++n;
    const double mean = n ? std::clamp(sum / n, .02, .98) : .5;
    if (mean >= .42) return;
    const double power = std::clamp(std::log(.42) / std::log(mean), .42, 1.);
    std::array<uint8_t, 256> lift{};
    for (int i = 0; i < 256; ++i) lift[size_t(i)] = uint8_t(std::lround(std::pow(i / 255., power) * 255));
    for (size_t i = 0; i + 3 < rgba.size(); i += 4) for (size_t k = 0; k < 3; ++k) rgba[i + k] = lift[rgba[i + k]];
}
}  // namespace nbl::platform
