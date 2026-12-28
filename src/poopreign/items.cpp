#include "poopreign/items.hpp"
#include "poopreign/run_progress.hpp"
#include <algorithm>
#include <array>
#include <cmath>
#include <deque>
#include <format>
#include <fstream>
#include <limits>
#include <map>
#include <mutex>
#include <random>
#include <set>
#include <unordered_map>
#include <vector>
#include <nlohmann/json.hpp>
#include <imgui.h>
#include "game/camera.hpp"
#include "game/chars.hpp"
#include "game/layout.hpp"
#include "game/memory.hpp"
#include "lab/leveling.hpp"
#include "lab/ground.hpp"
#include "lab/mhw_weapon.hpp"
#include "platform/log.hpp"
#include "poopreign/great_hollow.hpp"

namespace nbl::poopreign::items {
namespace {
using Json = nlohmann::json;
using nbl::game::Vec3;
using Count = int64_t;
using Bag = std::map<std::string, Count>;
constexpr Count maxCount = std::numeric_limits<Count>::max();
constexpr int frameBudget = 32;
// Diminishing stacks (owner 2026-12-24, as in Risk of Rain 2): the 2nd copy adds 62 % of the first, the 3rd 53 %,
// the 10th 36 %. Never flat, so late loops still gain. items_stage.py uses the same curve for the cast tiers.
double Effective(double n) { return n > 0 ? std::pow(n, .7) : 0; }
constexpr const char* tiers[]{"common", "uncommon", "legendary", "boss"};
struct Item {
    std::string id, name, text, effect;
    int tier, icon;
    double amount, chance, cost;
    int row, duration, cooldown;
    std::string trigger;
    int Step(Count n) const { return int(std::clamp<Count>(n,1,50))-1; }
    int Payload(Count n) const { return row + (effect=="cast" ? Step(n) : 0); }
    float Delay(Count n) const {
        if (effect=="cast") return float(cooldown/(1+(id=="phalanx" ? .38 : .08)*(Effective(Step(n)+1)-1)));
        return float(std::max(duration+4.,cooldown/(1+.08*(Effective(double(n))-1))));
    }
};
struct Stats {
    double power = 1, flat = 0, cost = 0, haste = 0, thorn = 0;
    double healHit = 0, healKill = 0, stamina = 0, wardHit = 0, wardKill = 0, runes = 0;
    std::array<double,4> rates{};
    std::vector<std::pair<const Item*,double>> procs;
    std::vector<const Item*> native;
    std::string rescue;
};
struct Inventory {
    Bag owned, stolen;
    Count barrier = 0;
    int loop = 0;
    std::set<uint32_t> opened;
};
std::vector<Item> defs;
std::array<std::vector<size_t>,4> pools;
Inventory inv;
Stats stats;
uint64_t revision = 0;
bool ready = false;
bool pagesEnabled = false;
std::mt19937_64 rng;
double Roll() { return std::generate_canonical<double,53>(rng); }
Count Get(const Bag& b, const std::string& id) {
    auto it = b.find(id);
    return it == b.end() ? 0 : it->second;
}
void Add(Count& n, Count more) { n += std::min(maxCount - n, more); }
double Chance(double p, double n) { return .95 * n * p / (.95 + (n - 1) * p); }
double Rate(double x) { return .8 * x / (.8 + x); }

void Recalculate() {
    ++revision;
    stats = {};
    auto& s = stats;
    for (auto& item : defs) {
        const double n = Effective(double(Get(inv.owned, item.id)));
        if (!n) continue;
        s.power += .008*n;
        s.cost += item.cost*n;
        const auto& e = item.effect;
        const double x = n*item.amount;
        if (item.chance) s.procs.emplace_back(&item, Chance(item.chance,n));
        else if (e == "power") s.power += x;
        else if (e == "flat") s.flat += x;
        else if (e == "guard") s.rates[0] += x;
        else if (e == "stride") s.rates[1] += x;
        else if (e == "skill") s.rates[2] += x;
        else if (e == "art") s.rates[3] += x;
        else if (e == "healHit") s.healHit += x;
        else if (e == "healKill") s.healKill += x;
        else if (e == "wardHit") s.wardHit += x;
        else if (e == "wardKill") s.wardKill += x;
        else if (e == "stamina") s.stamina += x;
        else if (e == "runes") s.runes += x;
        else if (e == "haste") s.haste += x;
        else if (e == "thorn") s.thorn += x;
        else if (e == "nova") s.procs.emplace_back(&item, x);
        else if (e == "rescue") s.rescue = item.id;
        else if (e == "native" || e == "cast") s.native.push_back(&item);
    }
}

void Catalog(const Json& j) {
    defs.clear();
    pools = {};
    std::set<std::string> ids;
    std::set<int> rows;
    pagesEnabled = j.value("companion_enabled",false);
    for (const auto& r : j.at("items")) {
        auto tier = std::find(std::begin(tiers), std::end(tiers), r.at("rarity").get<std::string>());
        Item i{r.at("id"),r.at("name"),r.at("text"),r.at("effect"),int(tier-tiers),
               r.at("icon"),r.at("amount"),r.value("chance",0.),r.value("cost",0.),
               r.value("row",0),r.value("duration",0),r.value("cooldown",0),r.value("trigger","")};
        if (i.effect=="cast" && (i.row<1970000000 || i.row>1970100000 || i.row%10000 ||
            !rows.insert(i.row).second || i.duration || i.cooldown<2 ||
            (i.trigger!="hit" && i.trigger!="kill" && i.trigger!="hurt" && i.trigger!="near" && i.trigger!="run")))
            throw std::runtime_error("bad payload " + i.id);
        if (i.effect=="native" && (i.row<99994401 || i.row>99994411 || !rows.insert(i.row).second ||
            i.duration<0 || i.cooldown<i.duration+4 ||
            (i.trigger!="hit" && i.trigger!="kill" && i.trigger!="hurt")))
            throw std::runtime_error("bad native item " + i.id);
        if (i.tier >= 4 || i.amount <= 0 || i.chance < 0 || i.chance >= .95 || !ids.insert(i.id).second)
            throw std::runtime_error("bad item " + i.id);
        if (i.effect!="companion" || pagesEnabled) pools[i.tier].push_back(defs.size());
        defs.push_back(std::move(i));
    }
    for (auto& p : pools) if (p.empty()) throw std::runtime_error("empty rarity");
}

// Negative quality denotes chests. Invasions pass a continuous [0,1] quality.
struct Offer { size_t index; int count; };
Offer Loot(double quality, double coefficient) {
    double growth = std::log2(std::max(1., std::min(coefficient,1.e12)));
    double late = growth/(growth+3);
    double q = std::clamp(quality,0.,1.);
    double roll = Roll();
    int tier;
    if (quality < 0) {
        tier = roll < .015+.075*late ? 2 : roll < .17+.28*late ? 1 : 0;
    } else {
        tier = roll < .36*q*q+.18*late ? 3 : roll < .12+.57*q+.22*late ? 2 :
               roll < .60+.40*q+.12*late ? 1 : 0;
    }
    auto& pool = pools[tier];
    int count = quality < 0 ? 1+int(growth/2.5) : 1+int(q+.32*growth+Roll()*.5);
    return {pool[std::uniform_int_distribution<size_t>(0,pool.size()-1)(rng)], count};
}
void Grant(Offer o) {
    const auto& i = defs[o.index];
    auto& n = inv.owned[i.id];
    Add(n,std::min<Count>(o.count,maxCount-Get(inv.stolen,i.id)-n));
    Recalculate();
}

struct Hit {
    size_t target;
    double damage, coefficient;
    bool kill;
};
struct Frame {
    int left = frameBudget;
    std::deque<Hit> queue;
    bool Spend() { if (!left) return false; --left; return true; }
    // Only a real hit starts at 1. Branches decay geometrically. Do not
    // recurse via observed HP changes or let kill bursts bypass the budget.
    void Push(size_t target, double damage, double coeff, bool kill) {
        if (coeff >= .025 && queue.size() < frameBudget) queue.push_back({target,damage,coeff,kill});
    }
    template<class Apply> void Resolve(Apply apply) {
        while (!queue.empty() && left) {
            auto hit = queue.front();
            queue.pop_front();
            for (const auto& [item,value] : stats.procs) {
                bool nova = item->effect == "nova";
                if (nova ? !hit.kill : Roll() >= value*hit.coefficient) continue;
                double amount = nova ? value*hit.coefficient : item->amount;
                if (!left) return;
                apply(*item,hit,hit.damage*amount);
            }
        }
    }
};
struct ChestScan {
    std::set<uint32_t> off;
    size_t next = 0;
    bool Rising(uint32_t flag, bool on) {
        if (!on) { off.insert(flag); return false; }
        return off.erase(flag) && inv.opened.insert(flag).second;
    }
};
ChestScan scan;
void ResetTransient();
void RecallPages();
}  // namespace

Json Snapshot() {
    return {{"version",1},{"owned",inv.owned},{"stolen",inv.stolen},{"barrier",inv.barrier},
            {"loop",inv.loop},{"opened",inv.opened}};
}
uint64_t Revision() { return revision; }
void Clear() {
    if (!ready) return;
    RecallPages();
    inv = {};
    scan = {};
    ResetTransient();
    Recalculate();
}
void Restore(const Json& j) {
    Clear();
    if (!ready || !j.is_object()) return;
    try {
        if (j.value("version",0) != 1) return;
        Inventory next;
        for (auto& i : defs) {
            auto n = j.at("owned").value(i.id,Count(0));
            auto m = j.at("stolen").value(i.id,Count(0));
            if (n > 0) next.owned[i.id] = n;
            if (m > 0 && n >= 0 && m <= maxCount-n) next.stolen[i.id] = m;
        }
        next.barrier = std::max(Count(0),j.value("barrier",Count(0)));
        next.loop = j.value("loop",0);
        next.opened = j.value("opened",std::set<uint32_t>());
        inv = std::move(next);
        Recalculate();
    } catch (const Json::exception&) { Clear(); }
}
int Steal(int n) {
    int moved = 0;
    for (auto it = inv.owned.begin(); moved < n && it != inv.owned.end();) {
        int take = int(std::min<Count>(n-moved,it->second));
        inv.stolen[it->first] += take;
        moved += take;
        it->second -= take;
        if (!it->second) it = inv.owned.erase(it); else ++it;
    }
    if (moved) Recalculate();
    return moved;
}
void ReturnStolen() {
    if (inv.stolen.empty()) return;
    for (auto& [id,n] : inv.stolen) Add(inv.owned[id],n);
    inv.stolen.clear();
    Recalculate();
}


namespace {
namespace engine = nbl::game;
namespace log = platform::log;
std::vector<uint32_t> flags;
std::set<int> enemies;
std::map<int,int> rewards, pay;
std::set<int> bosses;
struct Drop { Vec3 pos; Offer offer; float life; bool keep = false; float age = 0, away = 99; };  // keep: a night's reward, never lost
struct Tile { int icon, tier; Count count; };
struct Message { std::string title, text; int icon = 0, tier = 0; };
struct View {
    std::vector<Tile> tiles;
    Message card;
    float cardLeft = 0, cardAge = 0;
    Count barrier = 0;
    std::vector<Drop> drops;
    std::optional<engine::Camera> camera;
};
std::mutex hudLock;
View hud;
struct Wound { uint64_t handle; double tick; float time; int left; };
struct Session {
    std::vector<Drop> drops;
    std::deque<Message> messages;
    std::set<uint64_t> down;
    std::unordered_map<uint64_t,std::array<int,2>> hp;
    std::vector<Wound> wounds;
    std::map<int,float> cooldown;
    uint64_t player = 0, target = 0;
    double needle = 0, lastDamage = 0;
    std::optional<Vec3> lastPos;
    std::vector<std::array<int,3>> owed;  // runes a fallen boss should pay: amount, runes at its death, twentieths of a second left
    int lastHp = 0;
    float active = 0, messageTime = 0, messageTotal = 0, poll = 0, elapsed = 0;
};
Session live;
std::set<int> timed;
std::array<int,4> applied{};
void ResetTransient() {
    live = {};
    std::lock_guard lock(hudLock);
    hud = {};
}
void Sync(uintptr_t player, bool enabled) {
    if (!player) return;
    // Only remove private effects. A stolen item cannot leave a live buff.
    std::erase_if(timed,[&](int row) {
        auto has = engine::HasSpEffect(player,row);
        if (has==false) return true;
        if (enabled && std::any_of(stats.native.begin(),stats.native.end(),[&](auto i){return i->row==row;})) return false;
        return has==true && engine::RemoveSpEffect(player,row);
    });
    for (int k=0;k<4;++k) {
        int step = enabled ? int(std::round(Rate(stats.rates[k])*100)) : 0;
        int want = step ? 99994000+100*k+step : 0;
        auto& old = applied[k];
        if (old && old != want) {
            auto has = engine::HasSpEffect(player,old);
            if (!has || (*has && !engine::RemoveSpEffect(player,old))) continue;
            old = 0;
        }
        if (!want) continue;
        auto has = engine::HasSpEffect(player,want);
        if (has == true) old = want;
        else if (has == false) {
            bool ok = engine::ApplySpEffect(player,want);
            if (!old) log::Info("items: stat {} applied {}",want,ok);
            if (ok) old = want;
        }
    }
}
bool Allowed() {
    return ready && InGreatHollow() == false && ((Progress().solo && native::Flag(203) == true && native::Flag(202) == false) || game::g_sharedSession);
}
float Distance(Vec3 a,Vec3 b) {
    return std::hypot(a.x-b.x,a.y-b.y,a.z-b.z);
}
void Pickup(Offer offer, const char* source) {
    Grant(offer);
    const auto& i = defs[offer.index];
    const auto owned = Get(inv.owned,i.id);
    Message m{owned>1 ? std::format("{}   x{}",i.name,owned) : i.name,i.text,i.icon,i.tier};
    if (i.row) m.text += std::format(" {:.1f} s cooldown.",i.Delay(owned));
    live.messages.push_back(std::move(m));
    log::Info("items: {} {} x{} total {} power {:.3f}",source,i.id,offer.count,Get(inv.owned,i.id),stats.power);
}
bool (*interact)(bool) = nullptr;
constexpr float kReach = 1.7f;
void Lay(Vec3 at, Offer offer, bool keep) {
    at.y = lab::ground::Height(at.x, at.y+1.2f, at.z, 30).value_or(at.y);
    for (const auto& d : live.drops)  // not inside one another
        if (std::hypot(d.pos.x-at.x,d.pos.z-at.z) < .5f) at.x += .8f;
    live.drops.push_back({at,offer,keep ? 180.f : 900.f,keep});
    log::Info("items: {} lies at {:.1f},{:.1f},{:.1f}",defs[offer.index].id,at.x,at.y,at.z);
}
void Chests(Vec3 at,float yaw) {
    // Sweep in small batches. Ignore flags already set on arrival, during a
    // load or after a crash. Event banks may be temporarily unreadable.
    for (size_t j=0;j<std::min<size_t>(32,flags.size());++j) {
        auto id = flags[scan.next++ % flags.size()];
        auto on = native::Flag(id);
        if (on && scan.Rising(id,*on)) {
            log::Info("items: chest flag {}",id);
            const float side = (live.drops.size()%2 ? -1.3f : 1.3f);  // beside whoever stands at the chest
            Lay({at.x+std::cos(yaw)*side,at.y,at.z-std::sin(yaw)*side},Loot(-1,Progress().coefficient),false);
        }
    }
}
void Publish(float dt,Vec3 at) {
    // A pile of pickups goes by faster than a single one.
    if (!live.messages.empty() && live.messageTime <= 0) live.messageTotal = live.messageTime = live.messages.size()>2 ? 1.6f : 4.5f;
    View v;
    if (!live.messages.empty()) {
        v.card = live.messages.front();
        v.cardLeft = live.messageTime, v.cardAge = live.messageTotal-live.messageTime;
        if ((live.messageTime -= dt) <= 0) live.messages.pop_front();
    }
    v.barrier = inv.barrier;
    for (const auto& i : defs)
        if (auto n = Get(inv.owned,i.id)) v.tiles.push_back({i.icon,i.tier,n});
    if (!live.drops.empty()) {
        v.camera = engine::MainCamera(&at);
        v.drops = live.drops;
    }
    std::lock_guard lock(hudLock);
    hud = std::move(v);
}

bool (*carrier)(uintptr_t) = nullptr;
struct Foe {
    uintptr_t chr;
    uint64_t handle;
    Vec3 pos;
    int hp, max, lost;
    bool carrier = false, boss = false;
};
int Units(double x) { return int(std::clamp(std::round(x),0.,2.e9)); }
void Combat(float dt,uintptr_t player,Vec3 at,int hp,int maxHp) {
    Frame frame;
    std::vector<Foe> foes;
    std::unordered_map<uint64_t,std::array<int,2>> seen;
    std::set<uint64_t> down;
    const auto playerId = engine::Handle(player);
    if (live.player != playerId) {
        live.lastHp = 0;
        live.lastPos.reset();
    }
    // Horizontal displacement in Havok space. Reject discontinuities on
    // warp, load and recentre. This deliberately also accepts fast rolls.
    float speed = live.lastPos && dt>0 ? std::hypot(at.x-live.lastPos->x,at.z-live.lastPos->z)/dt : 0;
    live.lastPos = at;
    live.player = playerId;
    for (const auto& c : engine::chars::All()) {
        if (c.player || c.npcParam==pageNpc || c.maxHp <= 1 || !enemies.contains(c.npcParam) || Distance(c.pos,at)>48) continue;
        // Dormant map variants can have an HP block before their controller
        // starts. Never splash a hidden phase, or interfere with Tung's swap.
        if (auto b = native::Find(c.npcParam)) {
            if (b->registry.starts_with("tung.") || (c.hp>0 && !native::CanDrive(*b,c.chr))) continue;
        }
        auto id = engine::Handle(c.chr);
        if (!id || id == UINT64_MAX) continue;
        auto it = live.hp.find(id);
        const bool carries = carrier && carrier(c.chr);
        int now = std::max(0,c.hp);
        int lost = carries ? 0 : it != live.hp.end() && it->second[1]==c.maxHp ? std::max(0,it->second[0]-now) : 0;
        // a carrier's own death (the 2D fight was won) still pays its boss reward below
        if (now || lost || (carries && it != live.hp.end() && it->second[0]>0)) foes.push_back({c.chr,id,c.pos,now,c.maxHp,lost,carries,rewards.contains(c.npcParam) || bosses.contains(c.npcParam)});
    }
    auto nearest = [&](Vec3 pos,float radius,size_t except) {
        size_t result = foes.size();
        for (size_t j=0;j<foes.size();++j) if (j!=except && foes[j].hp) {
            float d = Distance(pos,foes[j].pos);
            if (d < radius) result = j, radius = d;
        }
        return result;
    };
    double heal = 0, ward = 0, runes = 0, stamina = 0, cost = 0;
    bool killed = false, struck = false;
    auto kill = [&](double coeff) {
        killed = true;
        heal += stats.healKill*coeff;
        ward += stats.wardKill*coeff;
        runes += stats.runes*coeff;
    };
    auto damage = [&](size_t j,double amount,double child,bool primary=false) {
        if (j >= foes.size()) return;
        auto& f = foes[j];
        if (f.carrier) return;
        // The killing blow on a boss stays the player's (or a native projectile's): HP written to 0 from outside skips
        // the immortality its scripts use between phases and pays the night early (2D Hornet night, 2026-12-24).
        int n = std::min(f.boss ? f.hp-1 : f.hp,Units(amount));
        if (!n || !frame.Spend()) return;
        const auto& layout = engine::L();
        if (layout.chrDebugFlagsVerified) {
            auto debug = engine::DebugFlags(f.chr);
            if (!debug || (*debug & (layout.flagNoDamage|layout.flagNoHit))) return;
            if (*debug & layout.flagNoDead) n = std::min(n,f.hp-1);
        }
        if (!n) return;
        if (!engine::SetHp(f.chr,f.hp-n)) return;
        game::DirectHit(f.chr,n);
        f.hp -= n;
        lab::mhw_weapon::PassiveDamage(f.chr,f.hp);
        if (!f.hp) kill(primary ? 1 : child > 0 ? child : .2);
        if (child > 0) frame.Push(j,n,child,!f.hp);
    };
    int taken = std::max(0,live.lastHp-hp);
    if (taken) {
        int absorbed = int(std::min<Count>(taken,inv.barrier));
        inv.barrier -= absorbed;
        if (absorbed) ++revision;
        heal += absorbed;
        if (stats.thorn) damage(nearest(at,10,foes.size()),taken*stats.thorn,.2);
        // Never write a dead player back to life. Tung bypasses this entirely.
        if (!stats.rescue.empty() && hp+absorbed < .2*maxHp) {
            if (!--inv.owned[stats.rescue]) inv.owned.erase(stats.rescue);
            heal += maxHp*.6;
            live.messages.push_back({"Winter Lily broke","It saved you from death: +60% HP.",31,2});
            Recalculate();
        }
    }
    // Solo observation: sample only losses on stable handles with unchanged
    // max HP. Save the post-proc HP below so no item can retrigger itself.
    for (size_t j=0;j<foes.size();++j) {
        auto& f = foes[j];
        if (!f.lost) continue;
        struck = true;
        bool died = f.hp == 0;
        if (died) kill(1);
        if (!frame.left || inv.owned.empty()) continue;
        heal += stats.healHit;
        stamina += stats.stamina;
        ward += stats.wardHit;
        cost += stats.cost;
        double strike = f.lost*stats.power+stats.flat;
        if (!died) {
            damage(j,strike-f.lost,0,true);
            live.target = f.handle;
            live.lastDamage = strike;
            live.active = 2;
        }
        frame.Push(j,strike,1,!f.hp);
    }
    live.active -= dt;
    if (live.active>0 && stats.haste>0) {
        live.needle += dt*stats.haste;
        for (size_t j=0;j<foes.size();++j) if (foes[j].handle == live.target) {
            while (live.needle>=1 && frame.left && foes[j].hp) {
                --live.needle;
                damage(j,live.lastDamage*.25,.25);
            }
        }
        live.needle = std::fmod(live.needle,1.);
    }
    for (auto& w : live.wounds) if ((w.time-=dt)<=0 && frame.left) {
        w.time += .45f;
        --w.left;
        for (size_t j=0;j<foes.size();++j)
            if (foes[j].handle==w.handle) damage(j,w.tick,0);
    }
    std::erase_if(live.wounds,[](auto& w){return !w.left;});
    frame.Resolve([&](const Item& i,Hit h,double amount) {
        auto& f = foes[h.target];
        double coeff = h.coefficient*.25;
        if (i.effect=="crit") damage(h.target,amount,coeff);
        if (i.effect=="chain") damage(nearest(f.pos,8,h.target),amount,coeff);
        if (i.effect=="bleed" && f.hp && live.wounds.size()<96 && frame.Spend())
            live.wounds.push_back({f.handle,amount/3,.45f,3});
        if (i.effect=="blast" || i.effect=="nova")
            for (size_t j=0;j<foes.size() && frame.left;++j)
                if (Distance(f.pos,foes[j].pos)<4) damage(j,amount,coeff);
    });
    // One request per ready payload, charged to the common proc budget.
    // Native damage arrives later in the same HP stream as player damage.
    // Keep a single timer across all stack levels of a given payload.
    for (auto& [_,left] : live.cooldown) left -= dt;
    for (auto i : stats.native) {
        bool trigger = i->trigger=="hit" ? struck : i->trigger=="kill" ? killed :
                       i->trigger=="run" ? speed>5 && speed<25 :
                       i->trigger=="near" ? nearest(at,24,foes.size())<foes.size() : taken>0;
        if (!trigger) continue;
        auto& left = live.cooldown[i->row];
        if (left>0) continue;
        if (!frame.Spend()) break;
        auto count = Get(inv.owned,i->id);
        int row = i->Payload(count);
        bool ok = engine::ApplySpEffect(player,row);
        left = ok ? i->Delay(count) : 1.f;
        if (ok && i->duration) timed.insert(row);
        log::Info("items: native {} row {} applied {} cooldown {}",i->id,row,ok,left);
    }
    for (const auto& f : foes) {
        if (f.hp) seen[f.handle] = {f.hp,f.max};
        else if (f.carrier && !live.down.contains(f.handle)) seen[f.handle] = {1,f.max}, down.insert(f.handle);  // 0 for one look only is no death
        else if (auto it = rewards.find(engine::NpcParam(f.chr)); it != rewards.end()) {
            bool night = it->second/100000 == 62 ||
                         (native::Flag(7504)==true && native::Flag(7502)==false) ||
                         (native::Flag(7509)==true && native::Flag(7507)==false);
            log::Info("items: boss lot {} night {} npc {}",it->second,night,engine::NpcParam(f.chr));
            const bool far_ = std::hypot(f.pos.x-at.x,f.pos.z-at.z)>25;
            Lay(far_ ? at : Vec3{f.pos.x,std::min(f.pos.y,at.y+3),f.pos.z},Loot(night ? 1 : .68,Progress().coefficient),night);
            if (const auto due = pay.find(engine::NpcParam(f.chr)); due!=pay.end())
                if (const auto data = lab::leveling::PlayerGameData())
                    live.owed.push_back({due->second,engine::Read<int32_t>(data+0x6c).value_or(0),12*20});
        }
    }
    live.hp = std::move(seen);
    live.down = std::move(down);
    if (ward>=1) { Add(inv.barrier,Units(ward)); ++revision; }
    if (runes>=1) {
        auto data = lab::leveling::PlayerGameData();
        if (data) if (auto old = engine::Read<int32_t>(data+0x6c); old && *old>=0)
            lab::leveling::SetRunes(*old+std::min(INT_MAX-*old,Units(runes)));
    }
    if (stamina>0) if (auto s = engine::Stamina(player))
        engine::SetStamina(player,std::min((*s)[1],Units((*s)[0]+stamina)));
    int next = std::clamp(Units(hp+heal-cost),1,maxHp);
    live.lastHp = hp;
    if (next!=hp && engine::SetHp(player,next)) live.lastHp = next;
}
} // namespace

void Init(const std::filesystem::path& root) {
    auto dir = root/"data/poopreign";
    std::ifstream src(dir/"items_sources.json"), catalog(dir/"items.json");
    if (!src || !catalog) { log::Info("items: no items.json / items_sources.json in this package, passive items are off"); return; }
    try {
        auto j = Json::parse(src);
        flags = j.at("chests").get<std::vector<uint32_t>>();
        enemies = j.at("enemies").get<std::set<int>>();
        if (j.contains("bosses")) bosses = j.at("bosses").get<std::set<int>>();
        for (auto& [k,v] : j.at("rewards").items()) rewards[std::stoi(k)] = v.get<int>();
        if (j.contains("pay")) for (auto& [k,v] : j.at("pay").items()) pay[std::stoi(k)] = v.get<int>();
        Catalog(Json::parse(catalog));
        rng.seed(std::random_device{}());
        ready = true;
        log::Info("items: {} definitions, {} chest flags, {} reward rows",defs.size(),flags.size(),rewards.size());
    } catch (const std::exception& e) { log::Warn("items: disabled: {}",e.what()); }
}
void DropReward(Vec3 position,float quality) {
    if (Progress().inExpedition && Allowed() && std::isfinite(quality))
        Lay(position,Loot(std::clamp(quality,0.f,1.f),Progress().coefficient),false);
}
void SetInteract(bool (*key)(bool)) { interact = key; }
void SetCarrier(bool (*which)(uintptr_t)) { carrier = which; }
void OthersHit(uint64_t handle, int amount) {
    if (const auto it = live.hp.find(handle); it != live.hp.end()) it->second[0] = std::max(1, it->second[0] - amount);  // 1: a death is still noticed, bosses pay both
}
float StrikePower() { return ready && Allowed() && Progress().inExpedition ? float(stats.power) : 1.f; }
bool Give(const std::string& id, int count) {
    for (size_t i=0;ready && count>0 && i<defs.size();++i)
        if (defs[i].id==id) { Offer o{}; o.index=i; o.count=count; Pickup(o,"test"); return true; }
    return false;
}
void Recenter(float dx,float dz) {
    RecallPages();
    live.lastPos.reset();
    for (auto& d : live.drops) d.pos.x += dx, d.pos.z += dz;
}
void NightlordReward() {
    if (Allowed() && Progress().inExpedition) Pickup(Loot(1,Progress().coefficient),"nightlord");
}
void Tick(float dt) {
    if (!ready) return;
    auto player = engine::MainPlayer();
    if (!Progress().inExpedition || !Allowed() || native::Flag(6000)!=false || native::Flag(6001)!=true) {
        Sync(player,false);
        ResetTransient();
        scan = {};
        if (interact) interact(false);
        return;
    }
    if (inv.loop != Progress().loop) {
        RecallPages();
        inv.loop = Progress().loop;
        inv.opened.clear();
        ++revision;
        scan = {};
    }
    auto hp = engine::Hp(player);
    auto at = engine::Position(player);
    if (!hp || !at || (*hp)[0]<=0 || (*hp)[1]<=0) {
        live.lastHp = 0;
        live.lastPos.reset();
        live.hp.clear();
        if (interact) interact(false);
        return;
    }
    dt = std::clamp(dt,0.f,.25f);
    Chests(*at,engine::Yaw(player).value_or(0));
    if ((live.poll -= dt)<=0) {
        Sync(player,true);
        live.poll = .35f;
    }
    live.elapsed += dt;
    if (live.elapsed>=.05f) {
        Combat(live.elapsed,player,*at,(*hp)[0],(*hp)[1]);
        // A body whose death the game never finishes pays nothing (Wandering Vagrant, 2026-12-27): no runes in 12 s, then from here.
        if (const auto data = live.owed.empty() ? 0 : lab::leveling::PlayerGameData()) {
            const int now = engine::Read<int32_t>(data+0x6c).value_or(0);
            std::erase_if(live.owed,[&](auto& o) {
                if (now>o[1]) { log::Info("items: boss paid, runes {} -> {} (its own {})",o[1],now,o[0]); return true; }
                o[1] = now;
                if (--o[2]>0) return false;
                log::Info("items: boss paid nothing, {} runes given",o[0]);
                lab::leveling::SetRunes(now+std::min(INT_MAX-now,o[0]));
                return true;
            });
        }
        live.elapsed = 0;
    }
    Drop* nearest = nullptr;
    for (auto& d : live.drops) {
        d.age += dt;
        d.away = std::abs(d.pos.y-at->y)<2.5f ? std::hypot(d.pos.x-at->x,d.pos.z-at->z) : 99;
        if (d.away<kReach && (!nearest || d.away<nearest->away)) nearest = &d;
    }
    if (interact && interact(nearest!=nullptr) && nearest) { Pickup(nearest->offer,"taken"); nearest->life = -1, nearest->keep = false; }
    std::erase_if(live.drops,[&](Drop& d){
        const bool gone = (d.life-=dt)<=0 || (d.keep && Distance(*at,d.pos)>150);
        if (gone && d.keep) Pickup(d.offer,"left behind");
        return gone;
    });
    Publish(dt,*at);
}

namespace {
struct Page {
    engine::Tracked actor;
    float wait = 0, stuck = 0, check = 0, previous = 0;
    int strength = 0;
    float refill = 0, fraction = 1;
};
std::array<Page,2> pages;
int reserved = 0, pending = -1;
bool cancelled = false, recall = false;
void RecallPages() {
    recall = true;
    reserved = 0;
    if (pending>=0) cancelled = true;
}
int Strength(Count stacks,double coefficient) {
    return int(std::clamp(std::floor(2*std::max(0.,coefficient-1)+3*Effective(double(stacks))-2),1.,60.));
}
// Use the same dead-debug-slot release path as the lab. Never adopt a
// native buddy or write to a slot reused by a different spawn.
void Retire(Page& p,float wait) {
    if (p.actor.valid() && engine::NpcParam(p.actor.chr)==pageNpc) {
        engine::SetHp(p.actor.chr,0);
        if (!engine::chars::ReleaseDebugActor(p.actor)) {
            p.wait = wait;
            return;
        }
    }
    p = {};
    p.wait = wait;
}
std::optional<Vec3> Beside(Vec3 at,uintptr_t player,int slot) {
    float yaw = engine::Yaw(player).value_or(0);
    float side = slot ? -2.f : 2.f;
    at.x += side*std::cos(yaw)-1.5f*std::sin(yaw);
    at.z -= side*std::sin(yaw)+1.5f*std::cos(yaw);
    auto floor = lab::ground::Height(at.x,at.y+2,at.z,4);
    if (!floor || !std::isfinite(*floor) || std::abs(*floor-at.y)>1.5f) return {};
    at.y = *floor+.3f;
    return at;
}
}

int ReservePages(int capacity,bool recruiting) {
    int want = pagesEnabled ? int(std::min<Count>(2,Get(inv.owned,"page"))) : 0;
    // Do not increase the reservation while a rolled squad is finding
    // ground, in transit or fighting. Its waiting soldiers own those slots.
    reserved = std::min({want,std::max(0,capacity),recruiting ? 2 : reserved});
    int occupied = pending>=0 ? 1 : 0;
    for (auto& p : pages) occupied += p.actor.chr!=0;
    return std::max(reserved,occupied);
}

void Pages(float dt,engine::Spawner& creator,uintptr_t created,bool blocked,bool idle) {
    using State = engine::Spawner::State;
    if (!pagesEnabled && pending<0) return;
    dt = std::clamp(dt,0.f,.25f);
    auto player = engine::MainPlayer();
    auto at = engine::Position(player);
    auto health = engine::Hp(player);
    const auto stacks = Get(inv.owned,"page");
    bool field = !recall && !blocked && ready && stacks && Progress().inExpedition && Allowed() &&
        at && health && (*health)[0]>0 && native::Flag(6001)==true && native::Flag(6000)==false &&
        (native::Flag(7500)==true || native::Flag(7505)==true) && native::Flag(7510)==false &&
        ((native::Flag(7500)==true && native::Flag(7502)==false && native::Flag(7504)==false) ||
         (native::Flag(7505)==true && native::Flag(7507)==false && native::Flag(7509)==false));
    int limit = field ? std::min(reserved,int(std::min<Count>(2,stacks))) : 0;
    recall = false;
    if (pending>=0) {
        cancelled |= pending>=limit;
        if (creator.state()==State::Done || creator.state()==State::Failed) {
            auto& p = pages[pending];
            if (created && engine::NpcParam(created)==pageNpc) {
                p.actor = engine::Track(created);
                if (cancelled) Retire(p,1);
                else if (p.actor.valid()) {
                    engine::ApplySpEffect(created,705060);
                    log::Info("items: Page {} joined handle {}",pending,p.actor.handle);
                }
            } else p.wait = 5;
            pending = -1;
            cancelled = false;
            creator = {};
        }
    }
    for (int slot=0;slot<2;++slot) {
        auto& p = pages[slot];
        if (slot==pending) continue;
        if (p.actor.chr && (!p.actor.valid() || engine::NpcParam(p.actor.chr)!=pageNpc)) p = {};
        if (slot>=limit) {
            if (p.actor.chr) Retire(p,1);
            if (!stacks) p.wait = 0;
            continue;
        }
        if (!p.actor.chr) {
            if ((p.wait-=dt)>0 || pending>=0 || !idle || creator.state()!=State::Idle) continue;
            p.wait = .5f;
            auto pos = Beside(*at,player,slot);
            if (!pos) continue;
            std::string why;
            if (creator.request({"c3703",pageNpc,137030000,-1,*pos},&why)) pending = slot;
            else {
                log::Warn("items: Page spawn failed: {}",why);
                p.wait = 5;
            }
            continue;
        }
        auto chr = p.actor.chr;
        auto hp = engine::Hp(chr);
        if (!hp || (*hp)[1]<=0) continue;
        if ((*hp)[0]<=0) {
            Retire(p,30);
            continue;
        }
        if (p.refill>0 && (p.refill-=dt)<=0)
            engine::SetHp(chr,std::max(1,int(p.fraction*(*hp)[1])));
        if ((p.check-=dt)>0) continue;
        p.check = .5f;
        int want = 99994500+Strength(stacks,Progress().coefficient);
        if (want!=p.strength && (!p.strength || engine::RemoveSpEffect(chr,p.strength))) {
            p.strength = 0;
            if (engine::ApplySpEffect(chr,want)) {
                p.strength = want;
                p.fraction = float((*hp)[0])/float((*hp)[1]);
                p.refill = .1f;
            }
        }
        auto pos = engine::Position(chr);
        if (!pos) continue;
        float d = Distance(*at,*pos);
        p.stuck = d>7 && d>=p.previous-.4f ? p.stuck+.5f : 0;
        p.previous = d;
        // Native think handles nearby movement. Catch up only between
        // strides, never continually overwrite the Havok position.
        if (d>18 || p.stuck>=4 || d<1.2f) {
            if (auto dest = Beside(*at,player,slot); dest && engine::SetPosition(chr,*dest)) {
                p.stuck = 0;
                p.check = 1;
            }
        }
    }
}

static float hudBottom = 0;
float HudBottom() { return hudBottom; }

std::vector<Lying> Lie(std::optional<engine::Camera>& camera) {
    std::lock_guard lock(hudLock);
    camera = hud.camera;
    std::vector<Lying> r;
    for (const auto& d : hud.drops) r.push_back({d.pos,defs[d.offer.index].tier,d.age});
    return r;
}
void Draw(ImFont* font, uint64_t art) {
    hudBottom = 0;
    View v;
    { std::lock_guard lock(hudLock); v = hud; }
    if (v.tiles.empty() && v.drops.empty() && !v.barrier && v.card.title.empty()) return;
    auto* dl = ImGui::GetBackgroundDrawList();
    const auto size = ImGui::GetIO().DisplaySize;
    const float k = size.y/1080;  // laid out for 1080 lines, like the game's own HUD
    if (!font) font = ImGui::GetFont();
    constexpr ImU32 colors[]{IM_COL32(198,213,216,255),IM_COL32(94,230,174,255),
                             IM_COL32(255,180,70,255),IM_COL32(244,117,161,255)};
    constexpr auto bg = IM_COL32(12,14,19,205);
    const auto fade = [](ImU32 c,float a) {
        return (c & ~IM_COL32_A_MASK) | (ImU32(float(c>>IM_COL32_A_SHIFT)*std::clamp(a,0.f,1.f))<<IM_COL32_A_SHIFT);
    };
    const auto width = [&](const std::string& t,float h) { return font->CalcTextSizeA(h,10000,0,t.c_str()).x; };
    const auto text = [&](float x,float y,float h,ImU32 c,const std::string& t,float wrap = 0) {
        dl->AddText(font,h,{x+k,y+k},fade(IM_COL32(0,0,0,215),float(c>>IM_COL32_A_SHIFT)/255),t.c_str(),nullptr,wrap);
        dl->AddText(font,h,{x,y},c,t.c_str(),nullptr,wrap);
    };
    // Eight centre marks and eight silhouettes, one distinct seal per item.
    // art: tools/streams/item_art.py, 8 columns of 128 px pictures, below them the same at 64 px for small tiles.
    const auto icon = [&](float x,float y,int code,ImU32 color,float u) {
        if (art && code<64) {
            const float half = 11.5f*u, cell = half>24 ? 128.f : 64.f, top = half>24 ? 0.f : 1024.f;
            const float s = cell/1024, t = cell/1536, l = float(code%8)*s, h = top/1536+float(code/8)*t;
            dl->AddImage(ImTextureID(art),{x-half,y-half},{x+half,y+half},{l,h},{l+s,h+t},
                         fade(IM_COL32_WHITE,float(color>>IM_COL32_A_SHIFT)/255));
            return;
        }
        const auto ink = fade(IM_COL32(12,14,19,255),float(color>>IM_COL32_A_SHIFT)/255);
        const auto P = [&](float dx,float dy) { return ImVec2{x+dx*u,y+dy*u}; };
        switch (code%8) {
        case 0: dl->AddNgonFilled({x,y},9*u,color,4); break;
        case 1: dl->AddRectFilled(P(-7,-7),P(7,7),color,2*u); break;
        case 2: dl->AddCircleFilled({x,y},8*u,color); break;
        case 3: dl->AddTriangleFilled(P(0,-10),P(-9,7),P(9,7),color); break;
        case 4: dl->AddTriangleFilled(P(0,10),P(-9,-7),P(9,-7),color); break;
        case 5: dl->AddRectFilled(P(-9,-4),P(9,4),color); dl->AddRectFilled(P(-4,-9),P(4,9),color); break;
        case 6: dl->AddRectFilled(P(-6,-9),P(6,9),color,6*u); break;
        case 7: dl->AddNgonFilled({x,y},9*u,color,4); dl->AddRectFilled(P(-6,-6),P(6,6),color); break;
        }
        const int mark = code/8;
        if (mark==7) dl->AddLine(P(0,-4),P(0,4),ink,2*u);
        if (mark==0) dl->AddCircleFilled({x,y},2*u,ink);
        if (mark==1 || mark==2) dl->AddLine(P(-4,0),P(4,0),ink,2*u);
        if (mark==2) dl->AddLine(P(0,-4),P(0,4),ink,2*u);
        if (mark==3) dl->AddTriangleFilled(P(0,-4),P(-4,3),P(4,3),ink);
        if (mark==4) dl->AddRect(P(-3,-3),P(3,3),ink,0,0,u);
        if (mark==5 || mark==6) dl->AddLine(P(-3,-3),P(3,3),ink,2*u);
        if (mark==6) dl->AddLine(P(-3,3),P(3,-3),ink,2*u);
    };
    // Upper right, under the runes: away from the player and the bottom boss bars.
    const float right = size.x-30*k;
    float x = right, y = size.y*.115f;
    const float q = k*(v.tiles.size()>40 ? .7f : v.tiles.size()>24 ? .84f : 1.f);  // a big collection gets smaller tiles
    for (const auto& t : v.tiles) {
        const auto n = std::to_string(t.count);
        const float w = 46*q+(t.count>1 ? width(n,21*q)+4*q : 0);
        if (x-w<size.x*.615f) x = right, y+=48*q;
        x -= w;
        dl->AddRectFilled({x,y},{x+w-4*q,y+42*q},bg,5*q);
        dl->AddRect({x,y},{x+w-4*q,y+42*q},fade(colors[t.tier],.45f),5*q,0,q);
        icon(x+21*q,y+21*q,t.icon,colors[t.tier],1.65f*q);
        if (t.count>1) text(x+41*q,y+10*q,21*q,IM_COL32(236,230,218,255),n);
    }
    if (!v.tiles.empty()) y += 42*q+10*k;
    if (v.barrier) {
        const auto t = std::format("Barrier {}",v.barrier);
        text(right-width(t,22*k),y,22*k,IM_COL32(150,205,255,255),t);
        y += 30*k;
    }
    if (!v.tiles.empty() || v.barrier) hudBottom = y;
    if (!v.card.title.empty()) {
        const float a = std::min(std::clamp(v.cardAge/.18f,0.f,1.f),std::clamp(v.cardLeft/.5f,0.f,1.f));
        const float wide = 560*k, pad = 14*k, left = right-wide+(1-std::clamp(v.cardAge/.18f,0.f,1.f))*18*k;
        const float body = font->CalcTextSizeA(20*k,10000,wide-104*k,v.card.text.c_str()).y, high = std::max(38*k+body+2*pad,88*k);
        hudBottom = y+high;
        const auto color = fade(colors[v.card.tier],a);
        dl->AddRectFilled({left,y},{right,y+high},fade(IM_COL32(12,14,19,228),a),6*k);
        dl->AddRectFilled({left,y},{left+4*k,y+high},color,2*k);
        icon(left+48*k,y+high*.5f,v.card.icon,color,3.3f*k);
        text(left+92*k,y+pad-2*k,29*k,color,v.card.title);
        text(left+92*k,y+pad+34*k,20*k,fade(IM_COL32(222,216,204,255),a),v.card.text,wide-104*k);
    }
    bool prompted = false;
    std::sort(v.drops.begin(),v.drops.end(),[](const Drop& a,const Drop& b){return a.away<b.away;});
    if (v.camera) for (auto& d : v.drops) {
        if (d.away>5) continue;  // what it is shows from close by
        const bool reach = d.away<kReach;
        d.pos.y += .95f;
        if (auto p = engine::Project(*v.camera,d.pos,size.x,size.y); p && p->y>size.y*.2f && p->y<size.y*.76f) {
            const auto& i = defs[d.offer.index];
            const float pulse = .5f+.5f*std::sin(d.life*4);
            dl->AddCircleFilled({p->x,p->y},(33+5*pulse)*k,fade(colors[i.tier],.16f+.1f*pulse));
            dl->AddCircleFilled({p->x,p->y},28*k,bg);
            dl->AddCircle({p->x,p->y},28*k,colors[i.tier],0,1.5f*k);
            icon(p->x,p->y,i.icon,colors[i.tier],2.2f*k);
            text(p->x-width(i.name,21*k)*.5f,p->y+34*k,21*k,colors[i.tier],i.name);
            if (reach && !std::exchange(prompted,true)) {
                const float wide = 460*k, high = font->CalcTextSizeA(19*k,10000,wide,i.text.c_str()).y;
                const float left = size.x*.5f-wide*.5f, top = size.y*.64f;
                dl->AddRectFilled({left-16*k,top-10*k},{left+wide+16*k,top+66*k+high},fade(bg,.95f),6*k);
                text(left,top,25*k,colors[i.tier],d.offer.count>1 ? std::format("{}   x{}",i.name,d.offer.count) : i.name);
                text(left,top+31*k,19*k,IM_COL32(222,216,204,255),i.text,wide);
                text(left,top+37*k+high,19*k,IM_COL32(240,205,120,255),"F / Y   Pick up");
            }
        }
    }
}
} // namespace nbl::poopreign::items
