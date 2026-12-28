#include "poopreign/director.hpp"

#include <algorithm>
#include <cmath>
#include <format>

namespace nbl::poopreign {

namespace {
constexpr float kStagger = 3.f;   // staggered entrances: the design gives no spacing
constexpr float kSpacing = 3.5f;  // metres between spawn points (spiral round the anchor)

bool Mine(const WorldActor& a, const std::string& tag) { return a.group.size() > tag.size() && a.group.compare(0, tag.size() + 1, tag + ".") == 0; }
bool Alive(const WorldActor& a) { return a.pending || a.hp > 0; }
}  // namespace

std::array<float, 3> Director::Place(const std::array<float, 3>& c, int index, float spacing) {
    if (index == 0) return c;
    const float r = spacing * std::sqrt(float(index)), a = float(index) * 2.39996323f;  // golden-angle spiral: even, never stacked
    return {c[0] + r * std::cos(a), c[1], c[2] + r * std::sin(a)};
}

std::string Director::Start(const Entry& e, const std::array<float, 3>& at, const std::string& kind, uint64_t seed) {
    Run r;
    r.tag = std::format("{}#{}", kind, ++serial_);
    r.kind = kind;
    r.entry = &e;
    r.at = at;
    r.seed = seed;
    // a boss encounter shows its name on a shared bar; POI minibosses their health_bar; plain groups none
    r.barName = !e.healthBar.empty() ? e.healthBar : (kind == "night" || kind == "field" || kind == "poi_boss" || kind == "intermission") ? e.name : std::string();
    for (const auto& st : e.stages)
        if (st.repeat > 1 && !st.intermission.empty()) r.intermissionsLeft += st.repeat - 1;
    log_.push_back(std::format("{} starts: {} ({} stages)", r.tag, e.name, e.stages.size()));
    runs_.push_back(std::move(r));
    return runs_.back().tag;
}

void Director::SpawnStage(Run& r, const Stage& st, const Spawn& spawn, std::vector<Run>& added) {
    (void)added;
    const std::string group = std::format("{}.{}", r.tag, ++r.groupSerial);
    int n = 0;
    for (const auto& a : st.actors)
        for (int k = 0; k < a.count; ++k, ++n) {
            SpawnOrder o{a.id, Place(r.at, r.spawnedTotal++, kSpacing), group};
            o.at[0] += a.offset[0], o.at[2] += a.offset[1];
            ++r.spawned[a.id];
            if (st.staggered && n > 0) r.staggerQueue.push_back(o);
            else spawn(o);
        }
    r.stageClock = 0;
    log_.push_back(std::format("{}: stage {} ({}, {} actors{})", r.tag, r.stage + 1, st.phase, n, st.staggered ? ", staggered" : ""));
}

void Director::Tick(float dt, const std::vector<WorldActor>& world, const Registry& reg, int loop, const Spawn& spawn, const Bias& bias) {
    std::vector<Run> added;
    for (size_t ri = 0; ri < runs_.size(); ++ri) {
        Run& r = runs_[ri];
        if (r.finished || r.failed) continue;
        const auto& stages = r.entry->stages;
        r.stageClock += dt;
        // who of this run lives (phase successors / queued spawns count as alive until they are dead too)
        int alive = 0;
        std::map<std::string, int> aliveById;
        for (const auto& a : world)
            if (Mine(a, r.tag) && Alive(a)) ++alive, ++aliveById[a.id];
        // staggered entrances
        if (!r.staggerQueue.empty() && (r.staggerTimer -= dt) <= 0) {
            spawn(r.staggerQueue.front());
            r.staggerQueue.erase(r.staggerQueue.begin());
            r.staggerTimer = kStagger;
            ++alive;
        }
        // on_death branches of the stages spawned so far: each new death of a parent spawns its children there
        for (size_t s = 0; s < std::min(r.stage, stages.size()); ++s)
            for (const auto& b : stages[s].branches) {
                const int deaths = r.spawned[b.parent] - aliveById[b.parent];
                for (int d = r.deathsSeen[b.parent]; d < deaths; ++d) {
                    std::array<float, 3> where = r.at;
                    for (const auto& a : world)  // where a parent fell (a dead one of this run)
                        if (Mine(a, r.tag) && a.id == b.parent && !Alive(a)) { where = {a.pos[0], a.pos[1], a.pos[2]}; break; }
                    const std::string group = std::format("{}.{}", r.tag, ++r.groupSerial);
                    int k = 0;
                    for (const auto& c : b.spawn)
                        for (int i = 0; i < c.count; ++i, ++k) {
                            spawn({c.id, Place(where, k + 1, kSpacing), group});
                            ++r.spawned[c.id];
                            ++alive;
                        }
                    log_.push_back(std::format("{}: {} fell -> {} {}", r.tag, b.parent, k, k == 1 ? "spawn" : "spawns"));
                }
                r.deathsSeen[b.parent] = std::max(r.deathsSeen[b.parent], deaths);
            }
        // an intermission in progress holds the run
        if (!r.child.empty()) {
            if (!Finished(r.child)) continue;
            r.child.clear();
            const Stage& st = stages[r.stage - 1];
            ++r.wave;
            SpawnStage(r, st, spawn, added);
            continue;
        }
        const bool cleared = alive == 0 && r.staggerQueue.empty();
        if (r.stage == 0) {  // the opening stage and every stage that starts with it
            do SpawnStage(r, stages[r.stage], spawn, added), ++r.stage;
            while (r.stage < stages.size() && stages[r.stage].trigger == "start" &&
                   !(stages[r.stage].phase == "main" && stages[r.stage - 1].phase == "pre_boss"));
            continue;
        }
        const Stage& last = stages[r.stage - 1];
        if (r.wave + 1 < last.repeat) {  // more waves of the same stage
            if (!cleared) continue;
            if (!last.intermission.empty() && r.intermissionsLeft > 0) {
                std::vector<const Entry*> pool;
                for (const Entry& e : reg.Entries())
                    if ((e.InPool(Pool::Night1) || e.InPool(Pool::Night2)) && e.EligibleInLoop(loop) && !e.meta && e.Spawnable()) pool.push_back(&e);
                if (!pool.empty()) {
                    Rng rng(r.seed, loop, std::format("{}/intermission{}", r.tag, r.wave));
                    const Entry* selected = PickWeighted(Weigh(pool,bias),rng);
                    if (!selected) { r.failed = true; log_.push_back(r.tag + ": FAILED: intermission pool has zero eligible weight"); continue; }
                    const Entry& pick = *selected;
                    --r.intermissionsLeft;
                    log_.push_back(std::format("{}: intermission after wave {}: {}", r.tag, r.wave + 1, pick.name));
                    Run child;
                    child.tag = std::format("{}/i{}", r.tag, r.wave + 1);
                    child.kind = "intermission";
                    child.entry = &pick;
                    child.at = r.at;
                    child.seed = r.seed ^ uint64_t(r.wave + 1);
                    child.barName = pick.healthBar.empty() ? pick.name : pick.healthBar;
                    r.child = child.tag;
                    added.push_back(std::move(child));
                    continue;
                }
                log_.push_back(std::format("{}: no eligible intermission encounter - next wave", r.tag));
            }
            ++r.wave;
            SpawnStage(r, last, spawn, added);
            continue;
        }
        if (r.stage < stages.size()) {
            const Stage& next = stages[r.stage];
            const bool afterPre = next.phase == "main" && last.phase == "pre_boss";
            bool go = false;
            if (afterPre || next.trigger == "previous_cleared" || next.trigger == "start") go = cleared;
            else if (next.trigger == "delay") go = r.stageClock >= next.delay;
            else if (next.trigger == "health_below") {
                const std::string of = !next.of.empty() ? next.of : (last.actors.empty() ? std::string() : last.actors.front().id);
                for (const auto& a : world)
                    if (Mine(a, r.tag) && a.id == of && a.hp > 0 && a.maxHp > 0 && float(a.hp) < float(a.maxHp) * next.fraction) go = true;
                go = go || cleared;  // the leader died before the threshold was seen
            }
            if (go) {
                r.wave = 0;
                do SpawnStage(r, stages[r.stage], spawn, added), ++r.stage;
                while (r.stage < stages.size() && stages[r.stage].trigger == "start" && stages[r.stage].phase == stages[r.stage - 1].phase);
            }
            continue;
        }
        if (cleared) {
            r.finished = true;
            log_.push_back(std::format("{}: {} defeated", r.tag, r.entry->name));
        }
    }
    for (auto& a : added) runs_.push_back(std::move(a));
}

void Director::Fail(const std::string& group, const std::string& reason) {
    for (auto& r : runs_)
        if (group == r.tag || group.starts_with(r.tag + ".") || group.starts_with(r.tag + "/")) {
            if (!r.failed) log_.push_back(r.tag + ": FAILED (no victory/reward): " + reason);
            r.failed = true;
        }
    for (const auto& parent : runs_) if (parent.failed)
        for (auto& child : runs_) if (child.tag.starts_with(parent.tag + "/")) child.failed = true;
}

bool Director::Failed(const std::string& tag) const {
    for (const auto& r : runs_) if (r.tag == tag) return r.failed;
    return false;
}

void Director::Recenter(float dx, float dz) {
    for (auto& r : runs_) {
        r.at[0] += dx; r.at[2] += dz;
        for (auto& o : r.staggerQueue) { o.at[0] += dx; o.at[2] += dz; }
    }
}

bool Director::Running(const std::string& tag) const {
    for (const auto& r : runs_)
        if (r.tag == tag) return !r.finished && !r.failed;
    return false;
}

bool Director::Finished(const std::string& tag) const {
    for (const auto& r : runs_)
        if (r.tag == tag) return r.finished && !r.failed;
    return false;
}

size_t Director::Active() const {
    return size_t(std::count_if(runs_.begin(), runs_.end(), [](const Run& r) { return !r.finished && !r.failed; }));
}

std::optional<Director::Bar> Director::CurrentBar(const std::vector<WorldActor>& world) const {
    const Run* selected = nullptr;
    auto priority = [](const Run& r) { return r.kind == "night" ? 0 : r.kind == "intermission" ? 1 : r.kind == "poi_boss" ? 2 : 3; };
    for (const auto& r : runs_) {
        if (r.finished || r.failed || r.barName.empty() || !r.child.empty()) continue;  // an intermission shows its own bar
        if (!selected || priority(r) < priority(*selected)) selected = &r;
    }
    if (selected) {
        Bar b{selected->barName, 0, 0};
        for (const auto& a : world)  // everything this run spawned so far: the fallen keep their share of the maximum
            if (Mine(a, selected->tag)) b.hp += std::max(0, a.hp), b.maxHp += std::max(0, a.maxHp);
        return b;
    }
    return std::nullopt;
}

}  // namespace nbl::poopreign
