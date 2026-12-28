#pragma once
// POOPREIGN selection: deterministic randomness and the weighted, difficulty-biased pick every pool shares.
//
// Weight of an eligible entry in loop L:
//     weight x (floor + (1 - floor) x exp(-((difficulty - target) / spread)^2 / 2)) x repeat
// target = curve target_difficulty(L), spread = difficulty_spread(L), floor = easy_floor(L), repeat = the config's
// repeat_penalty when the entry was picked for the same pool in the previous loop. Early loops centre on easy ratings,
// later loops on hard ones; the floor keeps every eligible entry possible (easy ones never vanish). Ratings never
// change stats.
//
// Every decision draws from its own stream, Rng(runSeed, loop, purpose): Night 1 and Night 2 (and every other pool)
// are independent of each other, and the same seed always reproduces the same loop (multiplayer: every DLL that knows
// the run seed derives the same plan).
#include <cstdint>
#include <functional>
#include <string>
#include <vector>
#include "poopreign/content.hpp"
#include "poopreign/curves.hpp"

namespace nbl::poopreign {

class Rng {  // xoshiro256** seeded through splitmix64
public:
    explicit Rng(uint64_t seed);
    Rng(uint64_t runSeed, int loop, const std::string& purpose);
    uint64_t Next();
    double Uniform();                // [0, 1)
    int Below(int n);                // [0, n)
    static uint64_t Hash(const std::string& s);

private:
    uint64_t s_[4];
};

struct Bias {
    float target = 3, spread = 2, floor = .05f;
    bool laplace = true;  // weight x exp(-|d - target| / spread) (owner's formula); false = the Gaussian bell
    float ceiling = 1.f;
    static Bias ForLoop(const Curves& c, int loop);
    // a pool's own distribution: curves "<name>.<pool>" (e.g. target_difficulty.night2) override the shared ones
    static Bias ForPool(const Curves& c, const std::string& pool, int loop);
    static Bias ForProgress(const Curves& c, const std::string& pool, int loop, int day);
    float Factor(float difficulty) const;
};

struct Candidate {
    const Entry* entry;
    float weight;  // after bias and penalties
};

// The candidates' final weights (for display / tests) and one weighted pick (nullptr when nothing is eligible).
std::vector<Candidate> Weigh(const std::vector<const Entry*>& eligible, const Bias& bias,
                             const std::function<float(const Entry&)>& penalty = {});
const Entry* PickWeighted(const std::vector<Candidate>& candidates, Rng& rng);

}  // namespace nbl::poopreign
