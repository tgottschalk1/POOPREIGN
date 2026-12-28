// Parity of the DLL's MHW think interpreter (src/lab/mhw_think.cpp) with the Python reference
// (tools/mhw/mhw_think.py): the same tables, random rolls and hunter states must give the same action sequence.
//   MhwThinkTests <think.json> <think_parity.json>   (tools/mhw/mhw_think_sim.py em002 --parity <out>)
#include "lab/mhw_think.hpp"

#include <cmath>
#include <cstdint>
#include <fstream>
#include <iostream>
#include <set>
#include <string>
#include <nlohmann/json.hpp>

namespace nbl::platform::log { void Write(std::string_view, std::string_view) {} }

namespace {
struct State { double dist = 0, angle = 0, height = 0; bool flying = false, enraged = false, fatigued = false; };
State World(int i, bool flying) {
    return {1 + (i * 37 % 400) / 10.0, double(i * 53 % 360), 0, flying, (i / 40) % 3 == 0, (i / 50) % 7 == 3};
}
bool Condition(const State& s, int fn, int p1, int p2) {
    const double d = s.dist * 100;
    if (fn == 6 || fn == 8 || fn == 0xA || fn == 0xC) return d <= p1;
    if (fn == 7 || fn == 9 || fn == 0xB || fn == 0xD) return d > p1;
    if (fn == 0xE) return std::abs(s.height * 100) <= p1;
    if (fn == 0xF) return std::abs(s.height * 100) > p1;
    if (fn == 0x10 || fn == 0x13) return p1 == 0 ? s.flying : false;
    if (fn == 0x14 || fn == 0x16) {
        const double a = fn == 0x16 ? std::fmod(s.angle, 360) : std::fmod(360 - s.angle, 360);
        const int lo = ((p1 % 360) + 360) % 360, hi = ((p2 % 360) + 360) % 360;
        return lo <= hi ? (a >= lo && a <= hi) : (a >= lo || a <= hi);
    }
    if (fn == 0x1C) return true;
    if (fn == 0x1E) return s.enraged;
    if (fn == 0x1F) return s.fatigued;
    if (fn == 0x70) return s.flying;
    if (fn == 0xB8) return p1 == 1;
    if (fn == 3) return p1 == 1 || p1 == 2 || p1 == 13 || p1 == 49 || p1 == 50 || p1 == 66;
    if (fn == 4 || fn == 5) return true;
    return false;
}
}

int main(int argc, char** argv) {
    if (argc < 3) { std::cerr << "usage: MhwThinkTests <think.json> <think_parity.json>\n"; return 2; }
    try {
        const auto tables = nbl::lab::mhw::LoadTables(argv[1]);
        std::ifstream in(argv[2]);
        const auto parity = nlohmann::json::parse(in);
        const std::set<std::string> airOn = parity.at("air_on").get<std::set<std::string>>();
        const std::set<std::string> airOff = parity.at("air_off").get<std::set<std::string>>();
        uint64_t x = 12345;
        nbl::lab::mhw::Think think;
        think.Bind(tables, [&] { x = (x * 1103515245ull + 12345ull) % (1ull << 31); return double((x >> 8) % 10000) / 100.0; }, {1, 7, 9, 10});
        bool flying = false;
        const auto& expected = parity.at("actions");
        for (int i = 0; i < parity.at("steps").get<int>(); ++i) {
            const State s = World(i, flying);
            if (i == 300) think.Enter(7);
            if (i == 500) think.Enter(9);
            const auto a = think.Next([&](int fn, int p1, int p2) { return Condition(s, fn, p1, p2); }, i * 2.0);
            const int id = a ? a->id : 0;
            if (id != expected[size_t(i)].get<int>()) {
                std::cerr << "step " << i << ": C++ " << id << " Python " << expected[size_t(i)] << " at " << think.Where() << "\n";
                return 1;
            }
            const auto name = tables->actionNames.contains(id) ? tables->actionNames.at(id) : std::string();
            if (airOn.contains(name)) flying = true;
            if (airOff.contains(name)) flying = false;
        }
        std::cout << "MHW think parity: " << parity.at("steps").get<int>() << " actions match\n";
        return 0;
    } catch (const std::exception& e) {
        std::cerr << "MHW think test failed: " << e.what() << "\n";
        return 1;
    }
}
