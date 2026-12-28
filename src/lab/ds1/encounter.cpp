#include "encounter.hpp"
#include <algorithm>
#include <cmath>
#include <utility>

namespace nbl::lab::ds1 {
namespace {
bool Delta(float dt) { return std::isfinite(dt) && dt >= 0; }
}

void FourKings::Start(float sharedHp, std::array<Point, 4> positions) {
    Stop();
    if (!std::isfinite(sharedHp) || sharedHp <= 0) return;
    positions_ = positions;
    health_ = sharedHp;
    elapsed_ = 0;
    active_ = true;
    alive_.fill(false); pending_.fill(false);
    Spawn(0);
    commands_.push_back({Operation::SharedHealth, -1, -1, -1, -1, {}, health_});
}

void FourKings::Spawn(int slot) {
    if (occupied_[slot]) {
        commands_.push_back({Operation::Despawn, slot});
        occupied_[slot] = false;
    }
    pending_[slot] = true;
    commands_.push_back({Operation::Spawn, slot, 539001, 539000, 6200, positions_[slot]});
}

void FourKings::Tick(float dt, bool paused) {
    if (!active_ || paused || !Delta(dt)) return;
    elapsed_ += dt;
    // At most one spawn request per tick. Preserve elapsed phase; never burst
    // several Kings into the world after a loading stall.
    if (elapsed_ < 40) return;
    elapsed_ = std::fmod(elapsed_, 40.f);
    for (int slot = 0; slot < 4; ++slot)
        if (!alive_[slot] && !pending_[slot]) { Spawn(slot); break; }
}

void FourKings::Spawned(int slot, bool success) {
    if (!active_ || slot < 0 || slot >= 4 || !pending_[slot]) return;
    pending_[slot] = false;
    alive_[slot] = success;
    occupied_[slot] = success;
}

void FourKings::Damaged(int slot, float damage) {
    if (!active_ || slot < 0 || slot >= 4 || !alive_[slot] || !std::isfinite(damage) || damage <= 0) return;
    health_ = std::max(0.f, health_ - damage);
    commands_.push_back({Operation::SharedHealth, -1, -1, -1, -1, {}, health_});
    if (health_ > 0) return;
    std::erase_if(commands_, [](const Command& c) { return c.operation == Operation::Spawn; });
    // The source ends all individual Kings when the shared health owner dies.
    for (int i = 0; i < 4; ++i)
        if (alive_[i]) commands_.push_back({Operation::Play, i, -1, -1, 7000});
    for (int i = 0; i < 4; ++i)
        if (pending_[i]) commands_.push_back({Operation::Despawn, i});
    active_ = false;
    pending_.fill(false);
    commands_.push_back({Operation::Complete});
}

void FourKings::Depleted(int slot) {
    if (!active_ || slot < 0 || slot >= 4 || !alive_[slot]) return;
    alive_[slot] = false;
    commands_.push_back({Operation::Play, slot, -1, -1, 2200});
}

void FourKings::Stop() {
    // Cancel queued spawns before cleanup. Host must also discard callbacks
    // from an older encounter generation; an identical slot number is not an ID.
    commands_.clear();
    for (int i = 0; i < 4; ++i)
        if (occupied_[i] || pending_[i]) commands_.push_back({Operation::Despawn, i});
    alive_.fill(false); pending_.fill(false); occupied_.fill(false);
    active_ = false; health_ = elapsed_ = 0;
}

std::vector<Command> FourKings::TakeCommands() { return std::exchange(commands_, {}); }

void Pinwheel::Start(std::array<Point, 14> clonePositions, std::array<Point, 8> frenzyPositions,
                     std::array<Point, 7> destinations) {
    Stop();
    clonePositions_ = clonePositions; frenzyPositions_ = frenzyPositions; destinations_ = destinations;
    alive_.fill(false); pending_.fill(false);
    frenzy_ = dismissOldWave_ = frenzyWaveSpawned_ = hidden_ = teleportAcknowledged_ = false;
    hiddenTime_ = 0; destination_ = 0; active_ = true;
}

void Pinwheel::Pair(int pair) {
    if (pair < 0 || pair >= 7) return;
    // A source pair can only be reused after both old copies have disappeared.
    for (int i = pair * 2; i < pair * 2 + 2; ++i)
        if (alive_[i] || pending_[i]) return;
    for (int i = pair * 2; i < pair * 2 + 2; ++i) {
        pending_[i] = true;
        const auto point = frenzy_ && i < 8 ? frenzyPositions_[i] : clonePositions_[i];
        commands_.push_back({Operation::Spawn, i + 1, 332001, 332001, 7000, point});
    }
}

void Pinwheel::Signal(int slot, int event, int randomPair) {
    if (!active_) return;
    if (slot > 0 && slot <= 14 && event == 710) { CloneGone(slot); return; }
    if (slot != 0) return;
    if (event == 600 && !hidden_) {
        hidden_ = true; hiddenTime_ = 0; teleportAcknowledged_ = false;
        destination_ = std::clamp(randomPair, 0, 6);
        commands_.push_back({Operation::Visible, 0, -1, -1, -1, {}, 0});
    }
    if (event != 700 || hidden_) return;
    if (frenzy_) {
        // Source waits for the old copies to vanish, then creates a single
        // eight-clone wave (11305398), using slots1..8 of its fourteen-slot pool.
        if (frenzyWaveSpawned_) return;
        if (std::any_of(alive_.begin(), alive_.end(), [](bool b) { return b; }) ||
            std::any_of(pending_.begin(), pending_.end(), [](bool b) { return b; })) return;
        dismissOldWave_ = false;
        frenzyWaveSpawned_ = true;
        for (int pair = 0; pair < 4; ++pair) Pair(pair);
    } else {
        Pair(std::clamp(randomPair, 0, 6));
    }
}

void Pinwheel::HealthRatio(float ratio) {
    if (!active_ || !std::isfinite(ratio)) return;
    if (ratio <= 0) { Stop(); commands_.push_back({Operation::Complete}); return; }
    if (ratio <= .3f && !frenzy_) {
        frenzy_ = dismissOldWave_ = true;
        for (int i = 0; i < 14; ++i)
            if (alive_[i]) commands_.push_back({Operation::Play, i + 1, -1, -1, 3009});
    }
}

void Pinwheel::Spawned(int slot, bool success) {
    if (!active_ || slot < 1 || slot > 14 || !pending_[slot - 1]) return;
    pending_[slot - 1] = false;
    alive_[slot - 1] = success;
    if (success && dismissOldWave_) commands_.push_back({Operation::Play, slot, -1, -1, 3009});
}

void Pinwheel::CloneGone(int slot) {
    if (!active_ || slot < 1 || slot > 14 || (!alive_[slot - 1] && !pending_[slot - 1])) return;
    alive_[slot - 1] = pending_[slot - 1] = false;
    commands_.push_back({Operation::Despawn, slot});
}

void Pinwheel::AcknowledgeTeleport() {
    if (active_ && hidden_ && !teleportAcknowledged_) {
        teleportAcknowledged_ = true;
        hiddenTime_ = 0;
    }
}

void Pinwheel::Reappear() {
    // Host makes ONE ground-safe warp to point before playing the original
    // emergence animation; no per-frame warps or player-position writes.
    commands_.push_back({Operation::Visible, 0, -1, -1, 7000, destinations_[destination_], 1});
    hidden_ = false;
}

void Pinwheel::Tick(float dt, bool paused) {
    if (!active_ || paused || !hidden_ || !Delta(dt)) return;
    hiddenTime_ += dt;
    // Original event waits for relocation acknowledgement (max 5s), then 3s.
    if (teleportAcknowledged_ || hiddenTime_ >= 5) {
        if (!teleportAcknowledged_) { teleportAcknowledged_ = true; hiddenTime_ = 0; }
        if (hiddenTime_ >= 3) Reappear();
    }
}

void Pinwheel::Stop() {
    commands_.clear();
    for (int i = 0; i < 14; ++i)
        if (alive_[i] || pending_[i]) commands_.push_back({Operation::Despawn, i + 1});
    if (hidden_) commands_.push_back({Operation::Visible, 0, -1, -1, -1, {}, 1});
    alive_.fill(false); pending_.fill(false);
    active_ = hidden_ = frenzy_ = dismissOldWave_ = frenzyWaveSpawned_ = teleportAcknowledged_ = false;
    hiddenTime_ = 0;
}

std::vector<Command> Pinwheel::TakeCommands() { return std::exchange(commands_, {}); }

void NitoGuards::Start(std::array<Point, 6> positions) {
    Stop(); positions_ = positions; time_ = 0; next_ = 0; active_ = true;
}

void NitoGuards::Tick(float dt, bool paused) {
    if (!active_ || paused || !Delta(dt)) return;
    constexpr std::array<float, 6> wake{0, .3f, .8f, 1.f, 1.3f, 2.f};
    constexpr std::array<int, 6> npc{290030, 290032, 290030, 291012, 291012, 291012};
    constexpr std::array<int, 6> think{290000, 290002, 290000, 291000, 291000, 291000};
    time_ += dt;
    while (next_ < 6 && time_ >= wake[next_]) {
        commands_.push_back({Operation::Spawn, next_ + 1, npc[next_], think[next_], 9061, positions_[next_]});
        ++next_;
    }
}

void NitoGuards::Stop() {
    commands_.clear();
    for (int i = 0; i < next_; ++i) commands_.push_back({Operation::Despawn, i + 1});
    active_ = false; next_ = 0; time_ = 0;
}

std::vector<Command> NitoGuards::TakeCommands() { return std::exchange(commands_, {}); }
}
