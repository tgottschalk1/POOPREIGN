#pragma once
// Executes exported actor choreography without native progression/reward flags.
// The default caller is the Boss Lab final preview; the runtime invasion adapter
// uses an isolated instance with an explicit invasion namespace.
#include <array>
#include <cstdint>
#include <map>
#include <optional>
#include <string>
#include <vector>
#include <nlohmann/json.hpp>
#include "poopreign/director.hpp"

namespace nbl::poopreign {
class NightlordPreview {
public:
    struct Body {
        std::string group, id;
        uintptr_t key = 0;
        int hp = 0, maxHp = 0;
        bool pending = false;
        std::array<float,3> at{};
    };
    struct Bar { std::string name; int64_t hp=0, maxHp=0; };
    bool Start(const nlohmann::json& graph, const std::array<float,3>& at, std::string* error,
               const std::string& kind="nightlord_lab");
    void Tick(float dt, const std::vector<Body>& bodies);
    void Fail(const std::string& group, const std::string& reason);
    void Stop();
    void Recenter(float dx, float dz);
    std::vector<SpawnOrder> TakeSpawns();
    std::vector<std::string> TakeRetirements();
    std::optional<Bar> CurrentBar() const;
    bool Running() const { return running_; }
    bool Completed() const { return completed_; }
    bool Assembling(const std::string& group) const;
    bool Assembling() const;
    const std::string& Tag() const { return tag_; }
    const std::string& Status() const { return status_; }
private:
    struct Family {
        std::string group, id;
        int segment=0, ordinal=0;
        bool requested=false, pending=false, retired=false;
        float waiting=0;
        std::map<uintptr_t,Body> seen;
        std::vector<std::string> requiredMembers;
        std::map<std::string,int> requiredCounts;
        bool Cleared() const;
    };
    struct Segment { bool released=false; float clock=0,readyFor=0; std::vector<size_t> families; };
    bool Cleared(int segment) const;
    bool Ready(const nlohmann::json& gate) const;
    const Family* Parent(const nlohmann::json& gate) const;
    nlohmann::json graph_;
    std::vector<Family> families_;
    std::vector<Segment> segments_;
    std::vector<SpawnOrder> spawns_;
    std::vector<std::string> retirements_;
    std::array<float,3> at_{};
    bool running_=false,completed_=false;
    int serial_=0;
    std::string tag_, status_="No Nightlord test running";
    std::string label_="Nightlord test";
};
}
