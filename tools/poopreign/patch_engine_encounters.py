"""One-off source patch (2026-10-19): encounter stages in the POOPREIGN content model + per-pool Laplace weighting.
Kept for the record; already applied when this file exists in git."""
from pathlib import Path
import os
os.chdir(Path(__file__).resolve().parents[2])


def edit(path, pairs):
    p = Path(path)
    s = p.read_text()
    for old, new in pairs:
        assert old in s, (path, old[:90])
        s = s.replace(old, new, 1)
    p.write_text(s)


edit("src/poopreign/content.hpp", [
    ('''struct Stage {           // a wave: actors that appear together; the next stage waits for the trigger
    std::vector<Actor> actors;
    std::string trigger = "start";  // start | previous_cleared | previous_half | delay
    float delay = 0;
};''',
     '''struct Branch {          // on_death: every death of `parent` spawns `spawn` (siblings keep fighting)
    std::string parent;
    std::vector<Actor> spawn;
};
struct Stage {           // a wave: actors that appear together; the next stage waits for the trigger
    std::vector<Actor> actors;
    // start | previous_cleared | health_below (the stage's `of` actor - default the first actor of the previous stage -
    // falls under `fraction` of its health) | delay
    std::string trigger = "start";
    float delay = 0, fraction = .5f;
    std::string of;
    std::string phase = "main";          // pre_boss | main
    std::vector<Branch> branches;        // death-triggered spawns
    int repeat = 1;                      // the same wave this many times, each after the previous is cleared
    std::string intermission;            // between repeats: one random eligible encounter of this kind ("boss_encounter")
    bool staggered = false;              // entrances one after another (spacing not given by the design: 3 s)
    std::string roster;                  // "every_boss": the whole boss roster in batches of `batch`
    int batch = 5;
};'''),
    ('''    bool eliteCapable = true;       // may be upgraded to an elite version (Deep of Night style)''',
     '''    bool eliteCapable = true;       // may be upgraded to an elite version (Deep of Night style)
    // design-workbook encounters (spawn.type "encounter"): status from tools/poopreign/build_encounters.py; only IMPLEMENTED
    // ones are enabled (every other status has zero selection probability)
    std::string category, status, healthBar;
    bool meta = false;                  // a gauntlet that runs other encounters (never picked as an intermission)'''),
])

edit("src/poopreign/content.cpp", [
    ('''    if (j.contains("settings")) e.settings = j["settings"];''',
     '''    if (j.contains("settings")) e.settings = j["settings"];
    if (j.contains("category")) e.category = j["category"].get<std::string>();
    if (j.contains("status")) e.status = j["status"].get<std::string>();
    if (j.contains("health_bar")) e.healthBar = j["health_bar"].get<std::string>();
    if (j.contains("meta")) e.meta = j["meta"].get<bool>();'''),
    ('''        for (const auto& st : s.value("stages", nlohmann::json::array())) {
            Stage x;
            x.actors = ParseActors(st.at("actors"));
            x.trigger = st.value("trigger", std::string("previous_cleared"));
            x.delay = st.value("delay_s", 0.f);
            e.stages.push_back(std::move(x));
        }''',
     '''        for (const auto& st : s.value("stages", nlohmann::json::array())) {
            Stage x;
            x.actors = ParseActors(st.at("actors"));
            x.trigger = st.value("trigger", std::string("previous_cleared"));
            x.delay = st.value("delay_s", 0.f);
            x.fraction = st.value("fraction", .5f);
            x.of = st.value("of", std::string());
            x.phase = st.value("phase", std::string("main"));
            x.repeat = std::max(1, st.value("repeat", 1));
            x.staggered = st.value("staggered", false);
            if (st.contains("intermission")) x.intermission = st["intermission"].value("pool", std::string("boss_encounter"));
            for (const auto& b : st.value("branches", nlohmann::json::array()))
                x.branches.push_back({b.at("parent").get<std::string>(), ParseActors(b.at("spawn"))});
            for (const auto& a : st.at("actors"))
                if (a.contains("roster")) x.roster = a["roster"].get<std::string>(), x.batch = std::max(1, a.value("batch", 5));
            e.stages.push_back(std::move(x));
        }'''),
    ('''std::vector<Actor> ParseActors(const nlohmann::json& list) {
    std::vector<Actor> out;
    for (const auto& a : list) {''',
     '''std::vector<Actor> ParseActors(const nlohmann::json& list) {
    std::vector<Actor> out;
    for (const auto& a : list) {
        if (!a.contains("id")) continue;  // missing / unspecified / roster placeholders (their encounter is not IMPLEMENTED)'''),
    ('''    if (e.spawnType == "registry") return e.ActorCount() > 0 ? "" : "registry encounter without actors";''',
     '''    if (e.spawnType == "registry") return e.ActorCount() > 0 ? "" : "registry encounter without actors";
    if (e.spawnType == "encounter") return e.stages.empty() ? "encounter without stages" : "";'''),
])

# an encounter entry is enabled only when its status is IMPLEMENTED (zero probability otherwise)
edit("src/poopreign/content.hpp", [
    ('''    bool EligibleInLoop(int loop) const { return enabled && loop >= minLoop && (maxLoop <= 0 || loop <= maxLoop); }''',
     '''    bool EligibleInLoop(int loop) const {
        return enabled && (status.empty() || status == "IMPLEMENTED") && loop >= minLoop && (maxLoop <= 0 || loop <= maxLoop);
    }
    bool Spawnable() const { return spawnType == "registry" || spawnType == "encounter"; }  // the DLL spawns it'''),
])

# per-pool Laplace kernel (owner's formula) with a floor
edit("src/poopreign/selector.hpp", [
    ('''struct Bias {
    float target = 3, spread = 2, floor = .05f;
    static Bias ForLoop(const Curves& c, int loop);
    float Factor(float difficulty) const;
};''',
     '''struct Bias {
    float target = 3, spread = 2, floor = .05f;
    bool laplace = true;  // weight x exp(-|d - target| / spread) (owner's formula); false = the Gaussian bell
    static Bias ForLoop(const Curves& c, int loop);
    // a pool's own distribution: curves "<name>.<pool>" (e.g. target_difficulty.night2) override the shared ones
    static Bias ForPool(const Curves& c, const std::string& pool, int loop);
    float Factor(float difficulty) const;
};'''),
])
edit("src/poopreign/selector.cpp", [
    ('''float Bias::Factor(float difficulty) const {
    const float z = (difficulty - target) / spread;
    return floor + (1 - floor) * std::exp(-.5f * z * z);
}''',
     '''Bias Bias::ForPool(const Curves& c, const std::string& pool, int loop) {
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
    return floor + (1 - floor) * std::exp(laplace ? -z : -.5f * z * z);
}'''),
])

# planner: each pool weighted by its own distribution
p = Path("src/poopreign/planner.cpp")
s = p.read_text()
old = '''struct Ctx {
    const Registry& reg;
    const Curves& curves;
    const PlanOptions& opt;
    Bias bias;'''
assert old in s
s = s.replace(old, '''struct Ctx {
    const Registry& reg;
    const Curves& curves;
    const PlanOptions& opt;
    Bias bias;  // the pool being picked (set before each pool by WithPool)''', 1)
old = '''Pick Choose(const Ctx& c, Rng& rng, const std::vector<const Entry*>& eligible, const std::string& previous,'''
assert old in s
s = s.replace(old, '''void WithPool(Ctx& c, Pool pool) { c.bias = Bias::ForPool(c.curves, PoolName(pool), c.loop); }

Pick Choose(const Ctx& c, Rng& rng, const std::vector<const Entry*>& eligible, const std::string& previous,''', 1)
s = s.replace('''        if (e->spawnType == "registry") p.count = std::max(1, int(std::lround(e->ActorCount() * c.curves.Get("enemy_quantity", c.loop, 1.f))));''',
              '''        if (e->spawnType == "registry") p.count = std::max(1, int(std::lround(e->ActorCount() * c.curves.Get("enemy_quantity", c.loop, 1.f))));
        else if (e->spawnType == "encounter") p.count = e->ActorCount();  // design encounters keep their exact counts''')
for pool, marker in (("Nightlord", '''        Rng rng(runSeed, loop, "nightlord");'''), ("Night1", '''        Rng rng(runSeed, loop, "night1");'''),
                     ("Night2", '''        Rng rng(runSeed, loop, "night2");'''), ("FieldBoss", '''        Rng rng(runSeed, loop, "field_boss");'''),
                     ("Poi", '''        Rng rng(runSeed, loop, "poi");'''), ("Roaming", '''        Rng rng(runSeed, loop, "hordes");''')):
    assert marker in s, marker
    s = s.replace(marker, marker + f"\n        WithPool(c, Pool::{pool});", 1)
s = s.replace('''    Ctx c{reg, curves, opt, Bias::ForLoop(curves, loop), loop, runSeed,''', '''    Ctx c{reg, curves, opt, Bias::ForLoop(curves, loop), loop, runSeed,''')
s = s.replace('''                return e.spawnType == "registry";
            });
            Pick p = Choose(c, rng, eligible, "", used, slot->id);''', '''                return e.Spawnable();
            });
            Pick p = Choose(c, rng, eligible, "", used, slot->id);''')
s = s.replace('''Eligible(c, Pool::FieldBoss, [&](const Entry& e) { return e.spawnType == "registry" && e.AllowedAt("field_boss"); });''',
              '''Eligible(c, Pool::FieldBoss, [&](const Entry& e) { return e.Spawnable() && e.AllowedAt("field_boss"); });''')
s = s.replace('''Eligible(c, Pool::Poi, [&](const Entry& e) { return e.spawnType == "registry" && e.AllowedAt(p.type); }),''',
              '''Eligible(c, Pool::Poi, [&](const Entry& e) { return e.Spawnable() && e.AllowedAt(p.type); }),''')
p.write_text(s)
print("patched")
