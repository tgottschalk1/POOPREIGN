#pragma once
// MONSTER HUNTER: WORLD think-table interpreter (.thk, exported by tools/mhw/mhw_think.py). Port of the Python
// reference `Think` in that file, line by line; tests/mhw_think_test.cpp checks both pick the same actions.
//
// Execution model (Leviathon language reference / MHW AI editing tutorial): a context (thklst index) starts at its
// file's first node; nodes run segment by segment (function -> flow control -> action -> call -> directive); an
// action makes the monster perform it and the think resumes with the same segment's call / directive when the action
// ends; calls push, `return` pops, `repeat` restarts the node, `reset` restarts the context. Context switches and
// interrupts restart at the landing context's first node.
#include <array>
#include <cstdint>
#include <functional>
#include <map>
#include <memory>
#include <optional>
#include <set>
#include <string>
#include <vector>

namespace nbl::lab::mhw {
struct Segment {
    int er = 0, flow = 0, br = 0, fn = 0, p1 = 0, p2 = 0, callFile = -1, callNode = -1, action = 0;
    std::array<int, 5> params{};
};
struct Node { std::vector<Segment> segments; };
struct Tables {
    std::map<int, std::vector<Node>> files;  // thk file index -> nodes (index order)
    std::map<int, int> contexts;             // thklst context index -> thk file index
    std::map<int, std::string> actionNames;
};
std::shared_ptr<const Tables> LoadTables(const std::string& path);

// Random source in [0, 100): the DLL uses a real generator, the parity test a fixed LCG shared with Python.
using Roll = std::function<double()>;

class Think {
public:
    struct Action { int id = 0; std::array<int, 5> params{}; };
    using Condition = std::function<bool(int fn, int p1, int p2)>;
    void Bind(std::shared_ptr<const Tables> tables, Roll roll, std::set<int> transient = {});
    bool Bound() const { return tables_ != nullptr; }
    // Restart at the first node of `context` (thklst index); unknown contexts fall back to Combat_Main (0).
    void Enter(int context);
    int Context() const { return context_; }
    // Run until the next action; nullopt when the context halted without one. `now` in seconds (register timers).
    // A transient context (Combat_Enter, Rage_Enter, Exhaust_*) that resets or halts hands over to Combat_Main.
    std::optional<Action> Next(const Condition& condition, double now);
    // Where the think stands (logs): "thkFF#node:segment".
    std::string Where() const;
    int Register(int index) const { return index >= 0 && index < 24 ? reg_[size_t(index)] : 0; }
private:
    struct Chance { double roll = 0, acc = 0; bool taken = false; };
    struct Frame { int file = 0, node = 0, seg = 0; std::vector<bool> ifs; std::vector<Chance> chances; };
    const std::vector<Segment>& Segs() const;
    bool Eval(int fn, int p1, int p2, double now, const Condition& condition);
    bool RegisterOp(int fn, int p1, int p2, double now);
    int Scan(const std::vector<Segment>& segs, int k, int mode) const;
    int StepSegment(const std::vector<Segment>& segs, int k, double now, const Condition& condition);  // 1 run, 0 skip body, -1 moved
    bool Tail(const std::vector<Segment>& segs, int k);
    bool Directive(int flow);
    void Pop();
    void Restart();
    std::shared_ptr<const Tables> tables_;
    Roll roll_;
    std::set<int> transient_;
    int context_ = 0;
    Frame cur_;
    std::vector<std::pair<Frame, int>> stack_;  // caller frame + the calling segment
    int resume_ = -1;
    bool restarted_ = false;
    std::array<int, 24> reg_{};
    std::array<double, 24> timer_{};
};
}
