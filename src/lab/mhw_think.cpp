#include "lab/mhw_think.hpp"

#include <cmath>
#include <format>
#include <fstream>
#include <stdexcept>
#include <nlohmann/json.hpp>

namespace nbl::lab::mhw {
namespace {
// Register functions: 0x80-0x93 unary on registers 0-19, 0x94-0xA7 binary, 0xA8-0xAF the extended registers 20-23
// (unary even, binary odd). Unary: ++ |- -- ## #- ||. Binary: == >= > <= < != := += -= *= /= %= #> #<.
bool RegisterIndex(int fn, int& reg, bool& unary) {
    if (fn >= 0x80 && fn <= 0x93) { reg = fn - 0x80; unary = true; return true; }
    if (fn >= 0x94 && fn <= 0xA7) { reg = fn - 0x94; unary = false; return true; }
    // 0xAC and up are conditions: no table ever sets them, and 0xAF is only asked as (5000, 0), "ground below"
    if (fn >= 0xA8 && fn <= 0xAB) { reg = 20 + (fn - 0xA8) / 2; unary = (fn - 0xA8) % 2 == 0; return true; }
    return false;
}
constexpr int Modulo(int a, int b) { return ((a % b) + b) % b; }
}

std::shared_ptr<const Tables> LoadTables(const std::string& path) {
    std::ifstream input(path);
    if (!input) throw std::runtime_error("cannot open MHW think tables " + path);
    const auto j = nlohmann::json::parse(input);
    auto t = std::make_shared<Tables>();
    for (const auto& [k, v] : j.at("contexts").items()) t->contexts.emplace(std::stoi(k), v.get<int>());
    for (const auto& [k, nodes] : j.at("files").items()) {
        auto& out = t->files[std::stoi(k)];
        for (const auto& n : nodes) {
            Node node;
            for (const auto& s : n.at("segments")) {
                if (s.size() != 14) throw std::runtime_error("MHW think segment needs 14 fields");
                Segment g{s[0], s[1], s[2], s[3], s[4], s[5], s[6], s[7], s[8], {s[9], s[10], s[11], s[12], s[13]}};
                node.segments.push_back(g);
            }
            out.push_back(std::move(node));
        }
    }
    const auto names = j.value("action_names", nlohmann::json::object());  // a named copy: iterating the temporary dangles
    for (const auto& [k, v] : names.items()) t->actionNames.emplace(std::stoi(k), v.get<std::string>());
    if (!t->contexts.contains(0) || !t->files.contains(t->contexts.at(0))) throw std::runtime_error("MHW think tables lack Combat_Main");
    for (const auto& [file, nodes] : t->files)
        for (const auto& node : nodes)
            for (const auto& s : node.segments)
                if (s.callFile >= 0 && (!t->files.contains(s.callFile) || s.callNode >= int(t->files.at(s.callFile).size())))
                    throw std::runtime_error(std::format("MHW think call to a missing node (file {} -> {}#{})", file, s.callFile, s.callNode));
    return t;
}

void Think::Bind(std::shared_ptr<const Tables> tables, Roll roll, std::set<int> transient) {
    tables_ = std::move(tables); roll_ = std::move(roll); transient_ = std::move(transient);
    reg_.fill(0); timer_.fill(0);
    Enter(1);
}

void Think::Enter(int context) {
    if (!tables_) return;
    context_ = tables_->contexts.contains(context) ? context : 0;
    cur_ = Frame{tables_->contexts.at(context_), 0, 0, {}, {}};
    stack_.clear(); resume_ = -1;
}

void Think::Restart() {
    restarted_ = true;
    Enter(transient_.contains(context_) ? 0 : context_);
}

const std::vector<Segment>& Think::Segs() const {
    static const std::vector<Segment> none;
    const auto f = tables_->files.find(cur_.file);
    if (f == tables_->files.end() || cur_.node < 0 || cur_.node >= int(f->second.size())) return none;
    return f->second[size_t(cur_.node)].segments;
}

bool Think::RegisterOp(int fn, int p1, int p2, double now) {
    int r = 0; bool unary = false;
    RegisterIndex(fn, r, unary);
    auto& v = reg_[size_t(r)];
    const double elapsed = (now - timer_[size_t(r)]) * 100;  // timer unit: 1/100 s
    if (unary) {
        switch (Modulo(p1, 6)) {
            case 0: ++v; break;
            case 1: v = 0; break;
            case 2: --v; break;
            case 3: timer_[size_t(r)] = now; break;
            case 4: v = int(elapsed); break;
            case 5: v = std::abs(v); break;
        }
        return false;
    }
    switch (Modulo(p1, 14)) {
        case 0: return v == p2;
        case 1: return v >= p2;
        case 2: return v > p2;
        case 3: return v <= p2;
        case 4: return v < p2;
        case 5: return v != p2;
        case 6: v = p2; break;
        case 7: v += p2; break;
        case 8: v -= p2; break;
        case 9: v *= p2; break;
        case 10: if (p2) v = int(double(v) / p2); break;
        case 11: if (p2) v = Modulo(v, p2); break;
        case 12: return elapsed > p2;
        case 13: return elapsed < p2;
    }
    return false;
}

bool Think::Eval(int fn, int p1, int p2, double now, const Condition& condition) {
    if (fn <= 2) return true;
    int r = 0; bool unary = false;
    if (RegisterIndex(fn, r, unary)) return RegisterOp(fn, p1, p2, now);
    return condition(fn, p1, p2);
}

// mode 0: endchance (br 1); 1: endchance or the next chance branch; 2: elif / else / endif / endall; 3: endif / endall.
// The first index >= k at nesting depth 0 that stops (nested if / chance series are skipped whole), or a node end.
int Think::Scan(const std::vector<Segment>& segs, int k, int mode) const {
    int di = 0, dc = 0;
    for (; k < int(segs.size()); ++k) {
        const auto& s = segs[size_t(k)];
        if (s.er == 1) return k;
        if (di == 0 && dc == 0) {
            const bool stop = mode == 0 ? s.br == 1 : mode == 1 ? (s.br == 1 || s.er == 0xC0 || s.er == 0x80)
                            : mode == 2 ? (s.br == 4 || s.br == 8 || s.br == 0x10) : (s.br == 8 || s.br == 0x10);
            if (stop) return k;
        }
        if (s.br == 2) ++di;
        else if (s.br == 8 && di) --di;
        else if (s.br == 0x10) di = 0;
        if (s.er == 0x40) ++dc;
        else if (s.br == 1 && dc) --dc;
    }
    return k;
}

int Think::StepSegment(const std::vector<Segment>& segs, int k, double now, const Condition& condition) {
    const auto& s = segs[size_t(k)];
    if (s.er == 0x40) cur_.chances.push_back({roll_ ? roll_() : 0.0, 0, false});
    if (s.er == 0x40 || s.er == 0xC0 || s.er == 0x80) {
        Chance fallback{0, 0, true};
        Chance& c = cur_.chances.empty() ? fallback : cur_.chances.back();
        if (c.taken) { cur_.seg = Scan(segs, k + 1, 0); return -1; }
        c.acc += s.p1;
        if (c.roll >= c.acc) { cur_.seg = Scan(segs, k + 1, 1); return -1; }
        c.taken = true;
        return 1;
    }
    if (s.br == 1) { if (!cur_.chances.empty()) cur_.chances.pop_back(); return 1; }
    if (s.br == 2) {
        const bool ok = Eval(s.fn, s.p1, s.p2, now, condition);
        cur_.ifs.push_back(ok);
        if (!ok) { cur_.seg = Scan(segs, k + 1, 2); return -1; }
        return 1;
    }
    if (s.br == 4) {
        if (cur_.ifs.empty() || cur_.ifs.back()) { cur_.seg = Scan(segs, k + 1, 3); return -1; }
        if (!Eval(s.fn, s.p1, s.p2, now, condition)) { cur_.seg = Scan(segs, k + 1, 2); return -1; }
        cur_.ifs.back() = true;
        return 1;
    }
    if (s.br == 8) { if (!cur_.ifs.empty()) cur_.ifs.pop_back(); return 1; }
    if (s.br == 0x10) { cur_.ifs.clear(); return 1; }
    return s.fn > 2 ? (Eval(s.fn, s.p1, s.p2, now, condition) ? 1 : 0) : 1;
}

void Think::Pop() {
    auto [frame, k] = std::move(stack_.back());
    stack_.pop_back();
    cur_ = std::move(frame);
    const auto& segs = Segs();
    if (k < 0 || k >= int(segs.size()) || !Directive(segs[size_t(k)].flow)) cur_.seg = k + 1;  // the call's own directive
}

bool Think::Directive(int flow) {
    if (flow == 8) { if (stack_.empty()) Restart(); else Pop(); return true; }
    if (flow == 4) { cur_.seg = 0; cur_.ifs.clear(); cur_.chances.clear(); return true; }
    if (flow == 0x80) { Restart(); return true; }
    return false;
}

bool Think::Tail(const std::vector<Segment>& segs, int k) {
    const auto& s = segs[size_t(k)];
    if (s.callFile >= 0 && s.callNode >= 0) {
        if (stack_.size() > 64) throw std::runtime_error("MHW think call stack overflow at " + Where());
        Frame caller = cur_;
        stack_.push_back({std::move(caller), k});
        cur_ = Frame{s.callFile, s.callNode, 0, {}, {}};
        return true;
    }
    return Directive(s.flow);
}

std::optional<Think::Action> Think::Next(const Condition& condition, double now) {
    if (!tables_) return std::nullopt;
    int restarts = 0;  // a full pass that issued nothing restarts twice: the monster idles a moment instead
    auto restarted = [&] { if (!restarted_) return false; restarted_ = false; return ++restarts >= 2; };
    restarted_ = false;
    for (int budget = 5000; budget > 0; --budget) {
        if (resume_ >= 0) {  // the action of this segment ended: its call, then its directive
            const int k = resume_; resume_ = -1;
            const auto& segs = Segs();
            if (k < int(segs.size()) && !Tail(segs, k)) cur_.seg = k + 1;
            if (restarted()) return std::nullopt;
            continue;
        }
        const auto& segs = Segs();
        if (cur_.seg >= int(segs.size()) || segs[size_t(cur_.seg)].er == 1) {  // node end without a directive
            if (!stack_.empty()) { Pop(); if (restarted()) return std::nullopt; continue; }
            Restart();
            if (restarted()) return std::nullopt;
            continue;
        }
        const int k = cur_.seg;
        const int run = StepSegment(segs, k, now, condition);
        if (run < 0) continue;
        if (run == 0) { cur_.seg = k + 1; continue; }
        const auto& s = segs[size_t(k)];
        if (s.action > 0) { resume_ = k; return Action{s.action, s.params}; }
        if (!Tail(segs, k)) cur_.seg = k + 1;
        if (restarted()) return std::nullopt;
    }
    throw std::runtime_error("MHW think ran without issuing an action at " + Where());
}

std::string Think::Where() const { return std::format("thk{:02}#{}:{} ctx {}", cur_.file, cur_.node, cur_.seg, context_); }
}
