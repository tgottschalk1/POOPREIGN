#include "poopreign/raid_director.hpp"

#include <algorithm>
#include <cmath>
#include <format>
#include <numbers>
#include <set>
#include <sstream>
#include <stdexcept>

namespace nbl::poopreign::raids {
using Json = nlohmann::json;
namespace {
constexpr double kNoNews = 45;       // seconds an ordered body may stay unseen before it counts as lost
constexpr double kShipFallback = 9;  // a ship that never appears: its squad comes without it
constexpr double kPlacement = 2;     // seconds between two looks for safe ground
double Num(const Json& j, const char* key, double fallback) {
    const double v = j.value(key, fallback);
    if (!std::isfinite(v)) throw std::runtime_error(std::string("invasions: bad number ") + key);
    return v;
}
Line Curve(const Json& j, const char* key, double fallback) {
    if (j.contains(key)) return Line::Parse(j.at(key));
    return Line{{{0, fallback}}};
}
void Need(bool ok, const std::string& what) {
    if (!ok) throw std::runtime_error("invasions: " + what);
}
}  // namespace

double Line::At(double x) const {
    if (points.empty()) return 0;
    if (x <= points.front().first) return points.front().second;
    for (size_t i = 1; i < points.size(); ++i)
        if (x <= points[i].first) {
            const auto& [x0, y0] = points[i - 1];
            const auto& [x1, y1] = points[i];
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0);
        }
    return points.back().second;
}
Line Line::Parse(const Json& j) {
    Line line;
    if (j.is_number()) line.points.emplace_back(0, j.get<double>());
    else
        for (const auto& p : j) line.points.emplace_back(p.at(0).get<double>(), p.at(1).get<double>());
    Need(!line.points.empty(), "empty curve");
    for (size_t i = 0; i < line.points.size(); ++i)
        Need(std::isfinite(line.points[i].first) && std::isfinite(line.points[i].second) && (!i || line.points[i].first > line.points[i - 1].first),
             "curve points must be finite and in rising order");
    return line;
}

void Director::Configure(const Json& doc) {
    Need(doc.at("schema").get<int>() == 2, "schema 2 expected");
    Pressure p;
    const auto& j = doc.at("pressure");
    p.firstCheck = Num(j, "first_check_s", p.firstCheck);
    p.missBonus = Num(j, "miss_bonus", p.missBonus);
    p.leash = Num(j, "leash_m", p.leash);
    p.leashSeconds = Num(j, "leash_s", p.leashSeconds);
    p.corpse = Num(j, "corpse_s", p.corpse);
    p.wreck = std::max(p.corpse, Num(j, "wreck_s", p.wreck));
    p.minBodies = std::max(1, j.value("min_bodies", p.minBodies));
    p.interval = Line::Parse(j.at("interval_s"));
    p.chance = Line::Parse(j.at("chance"));
    p.cooldown = Line::Parse(j.at("cooldown_s"));
    p.maxActive = Line::Parse(j.at("max_active"));
    p.bodyBudget = Line::Parse(j.at("body_budget"));
    for (const auto& [x, y] : p.interval.points) Need(y >= 5, "interval_s below 5 s");
    std::vector<Invasion> list;
    std::set<std::string> names;
    for (const auto& e : doc.at("invasions")) {
        Invasion v;
        v.id = e.at("id").get<std::string>();
        Need(names.insert(v.id).second, "duplicate " + v.id);
        v.name = e.at("name").get<std::string>();
        v.enabled = e.value("enabled", true);
        const auto w = e.value("warning", Json::object());
        v.title = w.value("title", v.name);
        v.text = w.value("text", std::string());
        v.sound = w.value("sound", std::string());
        v.noticeSeconds = Num(w, "seconds", 6);
        v.lead = Num(w, "lead_s", 4);
        v.defeated = e.value("defeated", v.name + " defeated");
        v.weight = Curve(e, "weight", 1);
        v.cooldown = Curve(e, "cooldown_s", 0);
        v.credits = Line::Parse(e.at("credits"));
        v.bodies = Line::Parse(e.at("bodies"));
        v.timeout = Num(e, "timeout_s", 300);
        const auto& a = e.at("arrival");
        const auto kind = a.at("kind").get<std::string>();
        Need(kind == "transport" || kind == "ground", v.id + ": arrival kind " + kind);
        v.byTransport = kind == "transport";
        const auto range = a.at("distance_m").get<std::vector<float>>();
        Need(range.size() == 2 && range[0] >= 6 && range[1] >= range[0] && range[1] <= 40, v.id + ": distance_m must be 6 to 40 m");
        v.nearest = range[0], v.farthest = range[1];
        v.stagger = Num(a, "stagger_s", 5);
        v.waveGap = Num(a, "wave_gap_s", 3);
        v.count = Curve(a, v.byTransport ? "count" : "waves", 1);
        if (v.byTransport)
            for (const auto& t : a.at("transports")) {
                Transport s;
                s.id = t.at("id").get<std::string>();
                s.from = Num(t, "from", 0);
                s.capacity = t.at("capacity").get<int>();
                s.dropAt = Num(t, "drop_at_s", s.dropAt);
                s.goneAt = Num(t, "gone_at_s", s.goneAt);
                s.dropGap = Num(t, "drop_gap_s", s.dropGap);
                s.dropHeight = float(Num(t, "drop_height_m", s.dropHeight));
                s.dropRadius = float(Num(t, "drop_radius_m", s.dropRadius));
                s.weight = Curve(t, "weight", 1);
                Need(s.capacity > 0 && s.goneAt > s.dropAt && s.dropHeight >= 0 && s.dropHeight <= 12, s.id + ": bad transport");
                v.transports.push_back(std::move(s));
            }
        Need(!v.byTransport || !v.transports.empty(), v.id + ": no transports");
        for (const auto& u : e.at("units")) {
            Unit s;
            s.id = u.at("id").get<std::string>();
            s.cost = u.at("cost").get<double>();
            s.from = Num(u, "from", 0);
            s.slots = u.value("slots", 1);
            s.weight = Curve(u, "weight", 1);
            s.max = Curve(u, "max", 99);
            Need(s.cost > 0 && s.slots > 0, s.id + ": cost and slots must be above 0");
            v.units.push_back(std::move(s));
        }
        Need(std::any_of(v.units.begin(), v.units.end(), [](const Unit& u) { return u.from <= 1; }), v.id + ": no unit for the start of a run");
        const auto r = e.value("reward", Json::object());
        v.quality = Curve(r, "quality", .5);
        v.drops = Curve(r, "drops", 1);
        v.minKilled = Num(r, "min_killed", .7);
        list.push_back(std::move(v));
    }
    Need(!list.empty(), "no invasions");
    Need(events_.empty(), "stop the active invasions first");
    pressure_ = std::move(p);
    invasions_ = std::move(list);
    enabled_ = doc.value("enabled", true);
    waiting_.reset();
    status_ = enabled_ ? "Waiting" : "Off";
}

double Director::Random() { return std::uniform_real_distribution<double>(0, 1)(random_); }
void Director::Message(std::string text) { status_ = text; messages_.push_back(std::move(text)); }
void Director::Force(const std::string& invasion) { force_ = invasion; }

int Director::Choose(double k, const Context& c) {
    std::vector<double> weight(invasions_.size());
    double sum = 0;
    for (size_t i = 0; i < invasions_.size(); ++i) {
        const auto& v = invasions_[i];
        const auto cd = cooldowns_.find(v.id);
        if (!v.enabled || (cd != cooldowns_.end() && cd->second > 0)) continue;
        const auto can = [&](const auto& list) { return std::any_of(list.begin(), list.end(), [&](const auto& u) { return u.from <= k && (!c.usable || c.usable(u.id)); }); };
        if (!can(v.units) || (v.byTransport && !can(v.transports))) continue;
        sum += weight[i] = std::max(0., v.weight.At(k));
    }
    if (sum <= 0) return -1;
    double r = Random() * sum;
    for (size_t i = 0; i < weight.size(); ++i)
        if (weight[i] > 0 && (r -= weight[i]) < 0) return int(i);
    for (size_t i = weight.size(); i-- > 0;) if (weight[i] > 0) return int(i);
    return -1;
}

Squad Director::Build(const Invasion& v, double k, int maxBodies, const Context& c) {
    Squad squad;
    const auto usable = [&](const std::string& id) { return !c.usable || c.usable(id); };
    const auto pick = [&](const std::vector<double>& w) {
        double sum = 0;
        for (const double x : w) sum += x;
        double r = Random() * sum;
        for (size_t i = 0; i < w.size(); ++i) if (w[i] > 0 && (r -= w[i]) < 0) return int(i);
        for (size_t i = w.size(); i-- > 0;) if (w[i] > 0) return int(i);
        return -1;
    };
    const int carriers = std::max(1, int(std::lround(v.count.At(k))));
    std::vector<int> room;
    for (int n = 0; n < carriers; ++n) {
        int which = 0;
        if (v.byTransport) {
            std::vector<double> w;
            for (const auto& t : v.transports) w.push_back(t.from <= k && usable(t.id) ? std::max(0., t.weight.At(k)) : 0);
            if ((which = pick(w)) < 0) return {};
        }
        squad.carriers.push_back(which);
        room.push_back(v.byTransport ? v.transports[size_t(which)].capacity : 1 << 20);
    }
    int left = std::min(int(std::lround(v.bodies.At(k))), maxBodies - (v.byTransport ? carriers : 0));
    double credits = v.credits.At(k) * (.9 + .2 * Random());
    std::vector<int> have(v.units.size());
    while (left > 0) {
        const int most = *std::max_element(room.begin(), room.end());
        std::vector<double> w(v.units.size());
        double priciest = 0;
        for (size_t i = 0; i < v.units.size(); ++i) {
            const auto& u = v.units[i];
            if (u.from > k || u.cost > credits || u.slots > most || have[i] >= std::max(1, int(std::floor(u.max.At(k) + 1e-6))) || !usable(u.id)) continue;
            w[i] = std::max(0., u.weight.At(k));
            if (w[i] > 0) priciest = std::max(priciest, u.cost);
        }
        // Risk of Rain's "too cheap" rule: do not fill the places with the smallest unit while the credits could buy more
        const double worth = std::min(priciest, credits / left * .45);
        for (size_t i = 0; i < w.size(); ++i) if (v.units[i].cost < worth) w[i] = 0;
        const int i = pick(w);
        if (i < 0) break;
        const auto& u = v.units[size_t(i)];
        const auto at = std::max_element(room.begin(), room.end());  // spread over the ships
        squad.members.push_back({i, int(at - room.begin())});
        *at -= u.slots;
        credits -= u.cost;
        ++have[size_t(i)];
        --left;
    }
    // no empty ships / waves
    std::vector<int> used(squad.carriers.size(), -1), keep;
    for (auto& m : squad.members) {
        int& slot = used[size_t(m.carrier)];
        if (slot < 0) slot = int(keep.size()), keep.push_back(squad.carriers[size_t(m.carrier)]);
        m.carrier = slot;
    }
    squad.carriers = std::move(keep);
    return squad;
}

std::optional<Point> Director::Spot(const Context& c, float nearest, float farthest) {
    if (!c.ground) return std::nullopt;
    for (int n = 0; n < 14; ++n) {  // in front of the player first, then wider
        const double spread = std::min(std::numbers::pi, .5 + n * .22), a = c.yaw + (Random() * 2 - 1) * spread, r = nearest + (farthest - nearest) * Random();
        const float x = c.player[0] - float(std::sin(a) * r), z = c.player[2] - float(std::cos(a) * r);
        if (const auto y = c.ground(x, z)) return Point{x, *y, z};
    }
    return std::nullopt;
}
std::vector<Point> Director::Around(const Context& c, const Point& at, float radius, int n) {
    std::vector<Point> out;
    const double turn = Random() * 2 * std::numbers::pi;
    for (int i = 0; i < n; ++i) {
        Point p = at;
        for (int t = 0; t < 3; ++t) {
            const double a = turn + 2 * std::numbers::pi * i / std::max(1, n) + t * .4, r = radius * (n == 1 ? 0 : t == 2 ? .4 : .65 + .35 * Random());
            const float x = at[0] + float(std::cos(a) * r), z = at[2] + float(std::sin(a) * r);
            if (const auto y = c.ground ? c.ground(x, z) : std::nullopt) { p = {x, *y, z}; break; }
        }
        out.push_back(p);
    }
    return out;
}

bool Director::Start(int index, Squad squad, const Context& c) {
    const auto& v = invasions_[size_t(index)];
    if (!Spot(c, v.nearest, v.farthest)) return false;
    Event e;
    e.invasion = index, e.serial = ++serial_, e.coefficient = c.coefficient, e.last = c.player;
    const auto tag = std::format("invasion#{}", e.serial);
    for (size_t n = 0; n < squad.carriers.size(); ++n) {
        Carrier s;
        s.transport = v.byTransport ? squad.carriers[n] : -1;
        s.group = std::format("{}.ship{}", tag, n);
        s.due = v.lead + double(n) * (v.byTransport ? v.stagger : v.waveGap);
        e.carriers.push_back(std::move(s));
    }
    std::map<std::string, int> count;
    for (size_t n = 0; n < squad.members.size(); ++n) {
        Soldier s;
        s.unit = squad.members[n].unit, s.carrier = squad.members[n].carrier;
        s.group = std::format("{}.u{}", tag, n);
        ++count[v.units[size_t(s.unit)].id];
        e.soldiers.push_back(std::move(s));
    }
    std::string list;
    for (const auto& [id, n] : count) list += std::format(" {}x{}", n, id);
    ++started_;
    cooldown_ = pressure_.cooldown.At(c.coefficient);
    cooldowns_[v.id] = v.cooldown.At(c.coefficient);
    notices_.push_back({v.title, v.text, v.sound, v.noticeSeconds, true});
    Message(std::format("{} #{} starts at {:.1f} min, coefficient {:.2f}: {} {},{}", v.id, e.serial, c.seconds / 60, c.coefficient,
                        e.carriers.size(), v.byTransport ? "ships" : "waves", list));
    events_.push_back(std::move(e));
    return true;
}

void Director::Unload(Event& e, int carrier, const Context& c) {
    auto& ship = e.carriers[size_t(carrier)];
    const auto& v = invasions_[size_t(e.invasion)];
    const Transport* t = ship.transport >= 0 ? &v.transports[size_t(ship.transport)] : nullptr;
    std::vector<Soldier*> squad;
    for (auto& s : e.soldiers) if (s.carrier == carrier && s.life == Life::Waiting) squad.push_back(&s);
    const auto places = Around(c, ship.at, t ? t->dropRadius : 3.5f, int(squad.size()));
    for (size_t i = 0; i < squad.size(); ++i) {
        squad[i]->at = places[i];
        squad[i]->drop = t ? t->dropHeight : 0;
        squad[i]->due = e.clock + double(i) * (t ? t->dropGap : .15);
    }
    ship.unloaded = true;
}

void Director::End(Event& e, const std::string& why, bool won) {
    const auto& v = invasions_[size_t(e.invasion)];
    cancellations_.push_back(std::format("invasion#{}", e.serial));
    e.over = true;
    Message(std::format("{} #{} {}: {}", v.id, e.serial, won ? "beaten" : "over", why));
}

void Director::Run(Event& e, double dt, const Context& c, const std::vector<Body>& bodies) {
    const auto& v = invasions_[size_t(e.invasion)];
    e.clock += dt;
    // arrivals
    for (size_t n = 0; n < e.carriers.size(); ++n) {
        auto& ship = e.carriers[n];
        if (ship.done) continue;
        if (!ship.placed) {
            if (e.clock < ship.due) continue;
            const auto at = Spot(c, v.nearest, v.farthest);
            if (!at) {
                ship.due = e.clock + 1;  // no safe ground right now
                if (e.clock > v.lead + double(n) * v.stagger + 25) {
                    ship.done = ship.unloaded = true;
                    for (auto& s : e.soldiers) if (s.carrier == int(n)) s.life = Life::Lost;
                }
                continue;
            }
            ship.at = *at, ship.placed = true, ship.orderedAt = e.clock;
            if (ship.transport < 0) { Unload(e, int(n), c); ship.done = true; continue; }
            const float dx = c.player[0] - at->at(0), dz = c.player[2] - at->at(2);
            orders_.push_back({v.transports[size_t(ship.transport)].id, ship.group, ship.at, 0, std::atan2(-dx, -dz) + float(Random() - .5)});
        }
        const auto& t = v.transports[size_t(ship.transport)];
        if (ship.seenAt < 0)
            for (const auto& b : bodies) if (b.group == ship.group && b.actor) { ship.seenAt = e.clock; break; }
        if (!ship.unloaded && (ship.seenAt >= 0 ? e.clock >= ship.seenAt + t.dropAt : e.clock >= ship.orderedAt + kShipFallback)) Unload(e, int(n), c);
        if (ship.unloaded && e.clock >= (ship.seenAt >= 0 ? ship.seenAt + t.goneAt : ship.orderedAt + kShipFallback)) ship.done = true, cancellations_.push_back(ship.group);
    }
    // soldiers
    int open = 0, dead = 0, wrecks = 0;
    for (const auto& s : e.soldiers) wrecks += s.life == Life::Dead && !s.retired;
    // big bodies stay longer as wrecks while few corpses lie around (every one still holds an actor)
    const auto keep = [&](const Soldier& s) { return v.units[size_t(s.unit)].slots > 1 && s.life == Life::Dead && wrecks <= 3 ? pressure_.wreck : pressure_.corpse; };
    for (auto& s : e.soldiers) {
        if (s.life == Life::Waiting && s.due >= 0 && e.clock >= s.due) {
            orders_.push_back({v.units[size_t(s.unit)].id, s.group, s.at, s.drop, std::nullopt});
            s.life = Life::Ordered, s.since = 0;
        }
        const Body* own = nullptr;
        bool company = false;  // anything else alive in its group: summons, phases
        for (const auto& b : bodies)
            if (b.group == s.group) {
                if (!own && b.id == v.units[size_t(s.unit)].id) own = &b;
                else if (b.pending || b.hp > 0) company = true;
            }
        s.since += dt;
        if (s.life == Life::Ordered) {
            if (own && own->actor && own->hp > 0) s.life = Life::Alive, s.since = 0;
            else if (own && own->pending) s.since = 0;
            else if (s.since > kNoNews) s.life = Life::Lost;
        } else if (s.life == Life::Alive) {
            if (own) s.at = own->at;
            if (own && own->hp <= 0 && !own->pending) s.life = Life::Dead, s.since = 0, e.last = s.at;
            else if (own) s.since = 0;
            else if (s.since > 2) s.life = Life::Lost;
        }
        const bool gone = s.life == Life::Dead || s.life == Life::Lost;
        if (gone && !s.retired && !company && s.since > keep(s)) s.retired = true, cancellations_.push_back(s.group);
        if (!gone || (company && s.since < 40)) ++open;
        dead += s.life == Life::Dead;
    }
    const int total = int(e.soldiers.size());
    if (e.settled || !open) {
        const bool first = !std::exchange(e.settled, true);
        const bool won = total > 0 && dead >= v.minKilled * total - 1e-9;
        if (first && won) {
            ++completed_;
            rewards_.push_back({v.id, e.last, std::clamp(v.quality.At(e.coefficient), 0., 1.), std::max(1, int(v.drops.At(e.coefficient) + 1e-6))});
            notices_.push_back({v.defeated, "", "", 4, false});
        }
        // the last corpses keep their few seconds and the ships finish their flight
        if (std::any_of(e.soldiers.begin(), e.soldiers.end(), [&](const Soldier& s) { return s.life == Life::Dead && !s.retired && s.since <= keep(s); }) ||
            std::any_of(e.carriers.begin(), e.carriers.end(), [](const Carrier& s) { return !s.done; })) return;
        End(e, std::format("{} of {} killed", dead, total), won);
        return;
    }
    // left behind: far from everything that is still alive
    double nearest = 1e9;
    for (const auto& s : e.soldiers)
        if (s.life == Life::Alive) nearest = std::min(nearest, double(std::hypot(s.at[0] - c.player[0], s.at[2] - c.player[2])));
    e.away = nearest < 1e8 && nearest > pressure_.leash ? e.away + dt : 0;
    if (e.away > pressure_.leashSeconds) {
        notices_.push_back({v.name + " lost your trail", "", "", 4, false});
        End(e, "the player left", false);
    } else if (e.clock > v.timeout) End(e, "time is up", false);
}

void Director::Stop(const std::string& why) {
    for (auto& e : events_) End(e, why, false);
    events_.clear();
    waiting_.reset();
    orders_.clear();
}
void Director::Fresh(const Context& c) {
    checks_ = started_ = completed_ = misses_ = 0;
    cooldown_ = 0;
    cooldowns_.clear();
    remaining_ = std::max(0., pressure_.firstCheck - c.seconds);
    Message("a new run begins");
}

void Director::Tick(double dt, const Context& c, const std::vector<Body>& bodies) {
    if (!enabled_ || invasions_.empty()) return;
    if (c.frozen) return;
    if (!c.running) {
        if (!events_.empty() || waiting_) Stop("the expedition ended");
        return;
    }
    dt = std::clamp(dt, 0., .25);
    if (!open_ || c.seconds + 5 < lastSeconds_) {  // first run of this file, or the run clock went back: a new run
        if (!events_.empty()) Stop("a new run");
        open_ = true;
        Fresh(c);
    }
    lastSeconds_ = c.seconds;
    if (!c.allowed) {
        if (!events_.empty() || waiting_) {
            if (!events_.empty()) notices_.push_back({"The invaders withdraw", "", "", 4, false});
            Stop("night or another place");
        }
        return;
    }
    for (auto& e : events_) Run(e, dt, c, bodies);
    std::erase_if(events_, [](const Event& e) { return e.over; });

    const double k = c.coefficient;
    remaining_ = std::max(0., remaining_ - dt);
    cooldown_ = std::max(0., cooldown_ - dt);
    placement_ = std::max(0., placement_ - dt);
    for (auto& [_, t] : cooldowns_) t = std::max(0., t - dt);
    int used = c.otherBodies;
    for (const auto& b : bodies) used += b.pending || b.hp > 0;
    for (const auto& e : events_) for (const auto& s : e.soldiers) used += s.life == Life::Waiting;
    const int budget = int(pressure_.bodyBudget.At(k)) - used;
    const auto recruit = [&](int index) {
        waiting_ = Waiting{index, Build(invasions_[size_t(index)], k, budget, c), 0};
        if (int(waiting_->squad.members.size()) < std::min(pressure_.minBodies, budget)) waiting_.reset();
        placement_ = 0;
    };
    if (force_) {
        const auto want = *std::exchange(force_, std::nullopt);
        int index = -1;
        for (size_t i = 0; i < invasions_.size(); ++i) if (!want.empty() && invasions_[i].id.find(want) != std::string::npos) index = int(i);
        if (index < 0 && want.empty()) index = Choose(k, c);
        if (index >= 0) recruit(index);
        if (!waiting_) Message("forced invasion not possible: unknown name, missing units or no body budget");
    }
    if (!waiting_ && !c.follow && !c.blocked && remaining_ <= 0 && cooldown_ <= 0 && int(events_.size()) < int(pressure_.maxActive.At(k)) && budget >= pressure_.minBodies + 1) {
        ++checks_;
        lastChance_ = std::clamp(pressure_.chance.At(k) + misses_ * pressure_.missBonus, 0., 1.);
        remaining_ = pressure_.interval.At(k) * (.85 + .3 * Random());
        if (Random() < lastChance_) {
            if (const int index = Choose(k, c); index >= 0) recruit(index);
        } else {
            ++misses_;
            status_ = std::format("check {}: nothing ({:.0f}% chance)", checks_, lastChance_ * 100);
        }
    }
    if (waiting_ && !c.blocked) {
        waiting_->age += dt;
        if (placement_ <= 0) {
            placement_ = kPlacement;
            if (Start(waiting_->invasion, waiting_->squad, c)) waiting_.reset(), misses_ = 0;
            else if (waiting_->age > 90) { Message("no safe ground for 90 s: this invasion is dropped"); waiting_.reset(); }
            else status_ = "an invasion waits for safe ground";
        }
    }
}

void Director::SpawnFailed(const std::string& group) {
    for (auto& e : events_) {
        for (auto& s : e.soldiers)
            if (s.group == group && (s.life == Life::Ordered || s.life == Life::Alive)) s.life = Life::Lost, s.since = 0;
        for (auto& ship : e.carriers)
            if (ship.group == group && ship.seenAt < 0) ship.orderedAt = e.clock - kShipFallback;  // its squad comes without it
    }
}
void Director::Recenter(float dx, float dz) {
    const auto move = [&](Point& p) { p[0] += dx, p[2] += dz; };
    for (auto& e : events_) {
        move(e.last);
        for (auto& s : e.soldiers) move(s.at);
        for (auto& s : e.carriers) move(s.at);
    }
    for (auto& o : orders_) move(o.at);
    for (auto& r : rewards_) move(r.at);
}
std::vector<Director::Bar> Director::Bars() const {
    std::vector<Bar> out;
    for (const auto& e : events_) {
        Bar b{invasions_[size_t(e.invasion)].name, 0, int(e.soldiers.size())};
        for (const auto& s : e.soldiers) b.alive += s.life != Life::Dead && s.life != Life::Lost;
        if (b.alive) out.push_back(std::move(b));
    }
    return out;
}

Json Director::Save() const {
    std::ostringstream rng;
    rng << random_;
    return {{"schema", 2}, {"rng", rng.str()}, {"open", open_}, {"seconds", lastSeconds_}, {"remaining", remaining_}, {"cooldown", cooldown_},
            {"cooldowns", cooldowns_}, {"checks", checks_}, {"started", started_}, {"completed", completed_}, {"misses", misses_}, {"serial", serial_}};
}
void Director::Load(const Json& j) {
    if (j.value("schema", 0) != 2) return;
    std::istringstream rng(j.at("rng").get<std::string>());
    std::mt19937_64 loaded;
    if (!(rng >> loaded)) throw std::runtime_error("invasions: broken random state");
    random_ = loaded;
    open_ = j.at("open").get<bool>();
    lastSeconds_ = j.at("seconds").get<double>();
    remaining_ = j.at("remaining").get<double>();
    cooldown_ = j.at("cooldown").get<double>();
    cooldowns_ = j.at("cooldowns").get<std::map<std::string, double>>();
    checks_ = j.at("checks").get<int>(), started_ = j.at("started").get<int>(), completed_ = j.at("completed").get<int>(), misses_ = j.at("misses").get<int>();
    serial_ = j.at("serial").get<uint64_t>();
}

}  // namespace nbl::poopreign::raids
