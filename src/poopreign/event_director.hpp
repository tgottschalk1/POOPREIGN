#pragma once
// Runtime event checks use their own persisted random stream, never the map or
// POOPREIGN planning seed. The game adapter supplies eligibility and executes
// accepted requests; this class has no game-memory or filesystem dependencies.
#include <cstdint>
#include <map>
#include <optional>
#include <random>
#include <set>
#include <string>
#include <vector>
#include <nlohmann/json.hpp>

namespace nbl::poopreign::events {
class EventDirector {
public:
    struct Context {
        bool available=false, expedition=false, daytime=false, permitted=false, blocked=false;
        int day=1, loop=1;
        std::set<std::string> eligible; // loaded actors, grounded placement, budgets
    };
    struct Request { std::string id; uint64_t serial=0; };
    explicit EventDirector(uint64_t entropy=0);
    void Configure(const nlohmann::json& document);
    void Tick(double seconds,const Context& context);
    void Finish(bool cleared,const std::string& reason);
    void EndExpedition();
    void CheckSoon(); // a developer check; eligibility and chance still apply
    nlohmann::json Save() const;
    void Load(const nlohmann::json& state); // active debug actors cannot survive a process restart
    std::optional<Request> TakeRequest();
    std::vector<std::string> TakeMessages();
    bool Dirty() const { return dirty_; }
    void Saved() { dirty_=false; }
    const std::string& Active() const { return active_; }
    bool Enabled() const { return enabled_; }
    double Remaining() const { return remaining_; }
    double Elapsed() const { return elapsed_; }
    int Checks() const { return checks_; }
    int Started() const { return started_; }
    int Completed() const { return completed_; }
    const std::string& Status() const { return status_; }
    const nlohmann::json& Document() const { return document_; }
private:
    struct Rule { int loop=1,day=1; double min=240,max=300,chance=.15; };
    const Rule& RuleFor(int loop,int day) const;
    double Random();
    double Interval(const Rule& rule);
    void Message(const std::string& text);
    nlohmann::json document_;
    std::vector<Rule> rules_;
    std::mt19937_64 random_;
    bool enabled_=false,open_=false,dirty_=false;
    int checks_=0,started_=0,completed_=0,misses_=0,day_=1,loop_=1;
    uint64_t serial_=0;
    double elapsed_=0,remaining_=0,cooldown_=0,activeElapsed_=0;
    double firstCheck_=180,globalCooldown_=120,pity_=0,maxChance_=.65;
    int maxEvents_=3,maxPerDay_=2;
    std::map<int,int> perDay_;
    std::map<std::string,int> occurrences_;
    std::map<std::string,double> lastStarted_;
    std::string active_,status_="No invasion definitions loaded";
    std::optional<Request> request_;
    nlohmann::json lastCheck_=nullptr;
    std::vector<std::string> messages_;
};
}
