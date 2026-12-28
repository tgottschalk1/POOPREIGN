#pragma once
// Invasions of the endless run (docs/INVASIONS.md, "Invasions of the endless run"): when one starts, what it sends, and how it
// ends. Pressure is RunProgress.coefficient, so it grows with total time over every loop; several invasions can overlap late.
// Everything specific to one invasion is data (data/poopreign/invasions_run.json). No game memory, no files: the adapter
// (invasion_runtime.cpp) supplies the context and the live bodies and carries out the orders; tests drive it the same way.
#include <array>
#include <cstdint>
#include <functional>
#include <map>
#include <optional>
#include <random>
#include <string>
#include <utility>
#include <vector>
#include <nlohmann/json.hpp>

namespace nbl::poopreign::raids {

using Point = std::array<float, 3>;

// [[x, value], ...]: straight lines between the points, held past the ends
struct Line {
    std::vector<std::pair<double, double>> points;
    double At(double x) const;
    static Line Parse(const nlohmann::json& j);
};

struct Unit {
    std::string id;
    double cost = 1, from = 0;
    int slots = 1;
    Line weight, max;
};
struct Transport {
    std::string id;
    double from = 0, dropAt = 7, goneAt = 17, dropGap = .25;
    int capacity = 6;
    float dropHeight = 10, dropRadius = 4;
    Line weight;
};
struct Invasion {
    std::string id, name, title, text, sound, defeated;
    bool enabled = true, byTransport = false;
    double noticeSeconds = 6, lead = 4, stagger = 5, waveGap = 3, timeout = 300, minKilled = .7;
    float nearest = 15, farthest = 24;
    Line weight, cooldown, credits, bodies, count, quality, drops;  // count: ships, or ground waves
    std::vector<Unit> units;
    std::vector<Transport> transports;
};
struct Pressure {
    double firstCheck = 240, missBonus = .05, leash = 110, leashSeconds = 10, corpse = 8, wreck = 20;  // wreck: vehicles and Hulk class (slots > 1)
    int minBodies = 3;
    Line interval, chance, cooldown, maxActive, bodyBudget;
};

struct Body {  // one actor of ours in the world, or a queued creation (actor 0)
    std::string group, id;
    uint64_t actor = 0;
    int hp = 0;
    bool pending = false;
    Point at{};
};
struct Order {  // spawn `id` at `at`; drop > 0: it falls from that height; yaw: which way it faces
    std::string id, group;
    Point at{};
    float drop = 0;
    std::optional<float> yaw;
};
struct Notice { std::string title, text, sound; double seconds = 6; bool warning = true; };
struct Reward { std::string invasion; Point at{}; double quality = 0; int count = 1; };

struct Context {
    bool running = false;    // an expedition is loaded; false ends every invasion without a word
    bool frozen = false;     // loading screen, menu, unreadable state: nothing moves
    bool allowed = false;    // daytime, alone in the session, on Limveld: invasions may exist
    bool follow = false;     // co-op: another player's game decides when a raid comes, this one only starts what it is told
    bool blocked = false;    // a native special event or a boss next to the player: no NEW invasion
    double seconds = 0, coefficient = 1;
    Point player{};
    float yaw = 0;
    int otherBodies = 0;     // debug-created actors that are not ours
    std::function<bool(const std::string&)> usable;                    // can this registry id be spawned?
    std::function<std::optional<float>(float x, float z)> ground;      // safe standing height near the player, or nothing
};

struct Squad {               // what one invasion sends, decided when it starts
    struct Member { int unit = 0, carrier = 0; };
    std::vector<int> carriers;   // transport index per ship; ground: one entry per wave (value unused)
    std::vector<Member> members;
};

class Director {
public:
    explicit Director(uint64_t entropy = 0) : random_(entropy) {}
    void Configure(const nlohmann::json& document);  // throws on anything the runtime could not carry out
    void Tick(double dt, const Context& c, const std::vector<Body>& bodies);
    void Force(const std::string& invasion);          // developer: start now (placement and budget still count); "" = any
    void Stop(const std::string& why);
    void SpawnFailed(const std::string& group);
    void Recenter(float dx, float dz);

    std::vector<Order> TakeOrders() { return std::exchange(orders_, {}); }
    std::vector<std::string> TakeCancellations() { return std::exchange(cancellations_, {}); }
    std::vector<Notice> TakeNotices() { return std::exchange(notices_, {}); }
    std::vector<Reward> TakeRewards() { return std::exchange(rewards_, {}); }
    std::vector<std::string> TakeMessages() { return std::exchange(messages_, {}); }

    nlohmann::json Save() const;                      // the check stream; live invasions do not survive a restart
    void Load(const nlohmann::json& state);

    struct Bar { std::string name; int alive = 0, total = 0; };
    std::vector<Bar> Bars() const;
    int Active() const { return int(events_.size()); }
    bool Committed() const { return waiting_.has_value() || !events_.empty(); }
    int Checks() const { return checks_; }
    int Started() const { return started_; }
    std::string Newest() const { return events_.empty() ? std::string() : invasions_[size_t(events_.back().invasion)].id; }
    int Completed() const { return completed_; }
    double Remaining() const { return remaining_; }
    double LastChance() const { return lastChance_; }
    const std::string& Status() const { return status_; }
    bool Enabled() const { return enabled_; }
    const std::vector<Invasion>& Invasions() const { return invasions_; }
    const Pressure& Rules() const { return pressure_; }

    // Pure pieces, public for the tests
    int Choose(double coefficient, const Context& c);  // index of the next invasion, or -1
    Squad Build(const Invasion& v, double coefficient, int maxBodies, const Context& c);

private:
    enum class Life { Waiting, Ordered, Alive, Dead, Lost };
    struct Soldier {
        int unit = 0, carrier = 0;
        std::string group;
        Life life = Life::Waiting;
        double due = -1, since = 0;   // due: event clock; since: seconds in the current state without news
        bool retired = false;
        Point at{};
        float drop = 0;
    };
    struct Carrier {
        int transport = -1;
        std::string group;
        double due = 0, orderedAt = -1, seenAt = -1;
        bool placed = false, unloaded = false, done = false;
        Point at{};
    };
    struct Event {
        int invasion = 0;
        uint64_t serial = 0;
        double coefficient = 1, clock = 0, away = 0;
        std::vector<Carrier> carriers;
        std::vector<Soldier> soldiers;
        Point last{};
        bool settled = false, over = false;  // settled: won or lost, only corpses and ships are still leaving
    };
    double Random();
    double Roll(const Line& line, double c);
    void Message(std::string text);
    std::optional<Point> Spot(const Context& c, float nearest, float farthest);
    std::vector<Point> Around(const Context& c, const Point& at, float radius, int n);
    bool Start(int invasion, Squad squad, const Context& c);
    void Run(Event& e, double dt, const Context& c, const std::vector<Body>& bodies);
    void Unload(Event& e, int carrier, const Context& c);
    void End(Event& e, const std::string& why, bool won);
    void Fresh(const Context& c);

    Pressure pressure_;
    std::vector<Invasion> invasions_;
    bool enabled_ = false, open_ = false;
    std::mt19937_64 random_;
    double remaining_ = 0, cooldown_ = 0, lastSeconds_ = 0, lastChance_ = 0, placement_ = 0;
    std::map<std::string, double> cooldowns_;
    int checks_ = 0, started_ = 0, completed_ = 0, misses_ = 0;
    uint64_t serial_ = 0;
    std::vector<Event> events_;
    struct Waiting { int invasion = 0; Squad squad; double age = 0; };
    std::optional<Waiting> waiting_;                  // a won roll that has no safe ground yet
    std::optional<std::string> force_;
    std::vector<Order> orders_;
    std::vector<std::string> cancellations_, messages_;
    std::vector<Notice> notices_;
    std::vector<Reward> rewards_;
    std::string status_ = "No invasions loaded";
};

}  // namespace nbl::poopreign::raids
