#include "poopreign/selector.hpp"

#include <algorithm>
#include <cmath>

namespace nbl::poopreign {

namespace {
uint64_t SplitMix(uint64_t& x) {
    uint64_t z = (x += 0x9E3779B97F4A7C15ull);
    z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9ull;
    z = (z ^ (z >> 27)) * 0x94D049BB133111EBull;
    return z ^ (z >> 31);
}
uint64_t Rotl(uint64_t x, int k) { return (x << k) | (x >> (64 - k)); }
}  // namespace

uint64_t Rng::Hash(const std::string& s) {  // FNV-1a 64
    uint64_t h = 0xCBF29CE484222325ull;
    for (const unsigned char c : s) h = (h ^ c) * 0x100000001B3ull;
    return h;
}

Rng::Rng(uint64_t seed) {
    for (auto& v : s_) v = SplitMix(seed);
}

Rng::Rng(uint64_t runSeed, int loop, const std::string& purpose)
    : Rng(runSeed ^ (uint64_t(uint32_t(loop)) * 0x9E3779B97F4A7C15ull) ^ Hash(purpose)) {}

uint64_t Rng::Next() {
    const uint64_t result = Rotl(s_[1] * 5, 7) * 9, t = s_[1] << 17;
    s_[2] ^= s_[0];
    s_[3] ^= s_[1];
    s_[1] ^= s_[2];
    s_[0] ^= s_[3];
    s_[2] ^= t;
    s_[3] = Rotl(s_[3], 45);
    return result;
}

double Rng::Uniform() { return double(Next() >> 11) * 0x1.0p-53; }

int Rng::Below(int n) { return n <= 1 ? 0 : int(Next() % uint64_t(n)); }

Bias Bias::ForLoop(const Curves& c, int loop) {
    return {c.Get("target_difficulty", loop, 2.f + float(loop)), std::max(.25f, c.Get("difficulty_spread", loop, 2.f)),
            std::clamp(c.Get("easy_floor", loop, .05f), 0.f, 1.f)};
}

Bias Bias::ForPool(const Curves& c, const std::string& pool, int loop) {
    Bias b = ForLoop(c, loop);
    b.target = c.Get("target_difficulty." + pool, loop, b.target);
    b.spread = std::max(.25f, c.Get("difficulty_spread." + pool, loop, b.spread));
    b.floor = std::clamp(c.Get("easy_floor." + pool, loop, b.floor), 0.f, 1.f);
    b.laplace = c.Get("kernel_laplace", loop, 1.f) > .5f;
    return b;
}

// never exactly 0: the floor keeps every eligible entry possible (no underflow - exp() of a bounded argument)
float Bias::Factor(float difficulty) const {
    const float z = std::min(60.f, std::fabs(difficulty - target) / spread);
    return std::min(ceiling, floor + (1 - floor) * std::exp(laplace ? -z : -.5f * z * z));
}

Bias Bias::ForProgress(const Curves& c, const std::string& pool, int loop, int day) {
    Bias b = ForPool(c, pool, loop);
    b.target += std::max(0, std::clamp(day, 1, 3) - 1) * c.Get("day_difficulty_step", loop, 2.f);
    b.spread = std::max(.25f, b.spread / std::max(.1f, c.Get("difficulty_strength", loop, 1.f)));
    b.floor = std::clamp(c.Get("minimum_difficulty_weight", loop, b.floor), .000001f, 1.f);
    b.ceiling = std::clamp(c.Get("maximum_difficulty_weight",loop,1.f),b.floor,1.f);
    return b;
}

std::vector<Candidate> Weigh(const std::vector<const Entry*>& eligible, const Bias& bias, const std::function<float(const Entry&)>& penalty) {
    std::vector<Candidate> out;
    out.reserve(eligible.size());
    for (const Entry* e : eligible) {
        float w = e->weight * bias.Factor(e->difficulty);
        if (penalty) w *= penalty(*e);
        if (w > 0) out.push_back({e, w});
    }
    return out;
}

const Entry* PickWeighted(const std::vector<Candidate>& candidates, Rng& rng) {
    double total = 0;
    for (const auto& c : candidates) total += c.weight;
    if (total <= 0) return nullptr;
    double r = rng.Uniform() * total;
    for (const auto& c : candidates)
        if ((r -= c.weight) < 0) return c.entry;
    return candidates.back().entry;
}

}  // namespace nbl::poopreign
