// Co-op link rules: two simulated PCs that only exchange packets must end with the same health and the same run.
#include <cstdio>
#include <map>
#include "poopreign/coop.hpp"
using namespace nbl::poopreign::coop;
int bad = 0;
void Check(bool ok, const char* what) { if (!ok) ++bad, std::printf("FAIL %s\n", what); }
struct Pc {
    Health health;
    std::vector<Puppet> bodies;
    void Lose(size_t i, int n) { if (i < bodies.size()) bodies[i].hp = std::max(0, bodies[i].hp - n); }
    std::vector<Hit> Step(const std::vector<Hit>& in) {
        auto out = health.Report(bodies);
        for (const auto& h : in) health.Receive(h);
        for (const auto& [chr, hp] : health.Apply(bodies)) for (auto& b : bodies) if (b.chr == chr) b.hp = hp;
        return out;
    }
};
std::vector<Hit> Wire(std::vector<Hit> h) { Packet p; p.hits = std::move(h); const auto raw = Encode(p); const auto back = Decode(raw.data(), raw.size()); Check(back.has_value(), "packet survives"); return back ? back->hits : std::vector<Hit>{}; }
int main() {
    Run a{5, 3, 1, 0, 0, 10}, b{9, 1, 2, 0, 0, 99};
    Check(Leads(a, 20, b, 10) && !Leads(b, 10, a, 20), "the further loop leads");
    b.loop = 3;
    Check(Leads(b, 10, a, 20) && !Leads(a, 20, b, 10), "then the lower id leads, on both PCs");
    // both lose: whatever arrives in which order, both end on the same new run
    for (int order = 0; order < 2; ++order) {
        Run host{5, 3, 1, 0, 0, 10}, guest{5, 3, 1, 0, 0, 10, 1};
        const auto adopt = [&] {
            if (Leads(host, 20, guest, 10)) { if (!guest.stage) guest = host, guest.adopted = 1; }
            else if (!host.stage) host = guest, host.adopted = 1;
        };
        (order ? host : guest) = order ? Run{100, 1, 0} : Run{200, 1, 2};
        adopt();
        (order ? guest : host) = order ? Run{200, 1, 2} : Run{100, 1, 0};
        for (int i = 0; i < 3; ++i) adopt();
        Check(host.seed == guest.seed && host.loop == 1 && guest.loop == 1, "one new run after a defeat");
    }
    Check(PuppetKey("nightlord_lab#1.s0.a2", "x", 0) == PuppetKey("nightlord_lab#9.s0.a2", "x", 0), "the serial does not count");
    Check(PuppetKey("n#1.s0.a2", "x", 0) != PuppetKey("n#1.s0.a3", "x", 0) && PuppetKey("n#1.s0.a2", "x", 0) != PuppetKey("n#1.s0.a2", "x", 1), "bodies differ");
    Packet p; p.build = 77; p.run = a; p.raid = 4; p.raidId = "raid.pillagers"; p.hits = {{1, 50, 1}, {2, -3, 0}};
    auto raw = Encode(p); const auto q = Decode(raw.data(), raw.size());
    Check(q && q->build == 77 && q->run.seed == 5 && q->run.loop == 3 && q->raidId == "raid.pillagers" && q->hits.size() == 2 && q->hits[1].amount == -3, "round trip");
    for (size_t n = 0; n < raw.size(); ++n) Check(!Decode(raw.data(), n), "a cut packet is refused");
    raw.push_back(0); Check(!Decode(raw.data(), raw.size()), "a long packet is refused");
    // two PCs hit the same three bodies, packets take a while, the third body appears late on PC 2
    Pc one, two;
    for (int i = 0; i < 3; ++i) one.bodies.push_back({uintptr_t(100 + i), uint64_t(i + 1), 1000});
    for (int i = 0; i < 2; ++i) two.bodies.push_back({uintptr_t(200 + i), uint64_t(i + 1), 1000});
    std::vector<Hit> to1, to2;
    for (int t = 0; t < 60; ++t) {
        if (t == 5) one.Lose(0, 100), one.Lose(2, 70);
        if (t == 6) two.Lose(0, 250);
        if (t == 7) one.Lose(0, 30), two.Lose(1, 1000);
        if (t == 20) two.bodies.push_back({202, 3, 1000});
        const auto o1 = Wire(one.Step(to1)), o2 = Wire(two.Step(to2));
        to1 = o2, to2 = o1;
    }
    Check(one.bodies[0].hp == 620 && two.bodies[0].hp == 620, "both hit the same body");
    Check(one.bodies[1].hp == 0 && two.bodies[1].hp == 0, "a kill counts for both");
    Check(one.bodies[2].hp == 930 && two.bodies[2].hp == 930, "damage waits for a late body");
    // taking over in the Hold: never from somebody who has just won, never back to the loop already left
    Run mine{5, 4, 3, 1, 0, 50, 1}, theirs{5, 3, 1, 0, 2, 50};
    Check(!Adopt(mine, theirs), "a winner's old loop is not taken over");
    theirs.stage = 1; Check(!Adopt(mine, theirs), "nor while they still fight on it");
    theirs.stage = 0; Check(Adopt(mine, theirs), "back in the Hold they decide, a lower loop too");
    theirs = {5, 4, 3, 1, 0, 60}; Check(!Adopt(mine, theirs), "the same run is no change");
    theirs = {8, 1, 2, -1, 1, 5}; Check(Adopt(mine, theirs), "another run is taken over, also if they are out already");
    Packet sent; sent.run = {5, 2, 1, 0, 0, 3, 1, 0x0000000800000400ull};
    const auto packed = Encode(sent); const auto arrived = Decode(packed.data(), packed.size());
    Check(arrived && arrived->run.off == sent.run.off && arrived->run.adopted == 1 && arrived->run.loop == 2, "the leader's switched off games arrive");
    // three players: everybody names the same leader, whatever they hold
    const Run runs[] = {{1, 2, 0, 0, 0, 0, 0}, {2, 2, 0, 0, 0, 0, 0}, {3, 9, 0, 0, 0, 0, 1}};
    for (int x = 0; x < 3; ++x) for (int y = 0; y < 3; ++y) if (x != y) Check(Leads(runs[x], uint64_t(x + 1), runs[y], uint64_t(y + 1)) != Leads(runs[y], uint64_t(y + 1), runs[x], uint64_t(x + 1)), "one of two leads");
    Check(Leads(runs[0], 1, runs[1], 2) && Leads(runs[1], 2, runs[2], 3) && Leads(runs[0], 1, runs[2], 3), "three players agree");
    // whose hits count here
    Check(SameWorld({5, 3, 1, 0, 1}, {5, 3, 1, 0, 2}) && !SameWorld({5, 3, 1, 0, 0}, {5, 3, 1, 0, 1}) && !SameWorld({6, 3, 1, 0, 1}, {5, 3, 1, 0, 1}), "hits count on the same run only");
    Check(!Shared((0x10Full << 20) | 7) && !Shared((0x111ull << 20) | 7) && Shared((0x101ull << 20) | 7) && !Shared(0) && !Shared(~0ull), "bodies of one game only keep their hits");
    Check(PuppetKey("nightlord_lab#2.s0.a1", "x", 0, 5) == PuppetKey("nightlord_lab#7.s0.a1", "x", 0, 5) && PuppetKey("nightlord_lab#7.s0.a1", "x", 0, 5) != PuppetKey("nightlord_lab#7.s0.a1", "x", 0, 6), "a crowd body belongs to its fight");
    // damage of a fight that ended here first must not fall on the next one
    Pc late; late.Step({{PuppetKey("a.s0", "x", 0, 1), 900, 1}});
    late.bodies.push_back({300, PuppetKey("b.s0", "x", 0, 2), 1000});
    for (int i = 0; i < 3; ++i) late.Step({});
    Check(late.bodies[0].hp == 1000, "an old fight's damage stays there");
    Packet n; n.hits = {{9, 5, 0, 12345678}}; const auto wire = Encode(n); const auto got = Decode(wire.data(), wire.size());
    Check(got && got->hits[0].npc == 12345678, "a hit names the body's row");
    std::printf("coop rules: %d failures\n", bad);
    return bad != 0;
}
