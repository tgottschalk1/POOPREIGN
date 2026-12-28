#include <cstdio>
#include "lab/mhw_signature.hpp"
using namespace nbl::lab::mhw_signature;
using V = nbl::game::Vec3;
static int failed = 0;
#define CHECK(x) do { if (!(x)) { std::printf("FAILED line %d: %s\n", __LINE__, #x); ++failed; } } while (0)
static std::vector<Blast> Run(Field& f, float seconds, std::optional<V> player = {}, bool rage = false, std::vector<Body> bodies = {}) {
    std::vector<Blast> all;
    for (int i = 0; i < int(seconds * 60 + .5f); ++i)
        for (const auto& b : f.Tick(1 / 60.f, {0, 0, 0}, player, rage, bodies, 0, {})) all.push_back(b);
    return all;
}
int main() {
    { Field f; f.Release({5, 3, 0}, {0, 0, 0}, false);  // falls, lies on its fuse, blasts once
      CHECK(Run(f, 1).empty()); CHECK(f.mines().size() == 1 && f.mines()[0].lying >= 0 && f.mines()[0].at.y == 0);
      const auto b = Run(f, 4); CHECK(b.size() == 1 && b[0].cause == Cause::Fuse && !b[0].hurts); CHECK(f.mines().empty()); }
    { Field f; f.Release({5, 1, 0}, {}, false); f.Release({8, 1, 0}, {}, false); f.Release({20, 1, 0}, {}, false); Run(f, 1);
      const auto b = Run(f, .02f, {}, false, {{{5, 0, 0}, 1}});  // a slam sets one off, its neighbour chains, the far one stays
      CHECK(b.size() == 2 && b[0].cause == Cause::Body && b[1].cause == Cause::Chain); CHECK(f.mines().size() == 1); }
    { Field f; f.Release({5, 1, 0}, {}, false); CHECK(Run(f, 1, V{5, 0, 0}).empty());  // calm: touching it does nothing
      const auto b = Run(f, .02f, V{5, 0, 0}, true); CHECK(b.size() == 1 && b[0].cause == Cause::Contact && b[0].hurts); }
    { Field f; f.Release({5, 1, 0}, {}, false); const auto b = Run(f, 4, V{7, 0, 0}); CHECK(b.size() == 1 && b[0].hurts); }
    { Field f; f.Release({5, 1, 0}, {}, false); const auto b = Run(f, 4, V{8, 0, 0}); CHECK(b.size() == 1 && !b[0].hurts); }
    { Field f; for (int i = 0; i < 32; ++i) f.Release({float(i) * 2 - 30, 40, 0}, {}, false);  // cap
      CHECK(f.mines().size() == 30); const auto b = Run(f, .02f); CHECK(b.size() == 2 && b[0].cause == Cause::Cap); }
    { Field f; f.Release({90, 1, 0}, {}, false); CHECK(Run(f, .02f).empty() && f.mines().empty()); }  // far away: dropped quietly
    { Bursts b; b.Add({10, 0, 0}, 16.5f, 0, "nova"); b.Add({0, 0, 0}, 3, 1, "vent"); b.Add({0, 0, 0}, 3, 1.1f, "vent");
      auto h = b.Tick(1 / 60.f, V{0, 0, 0}); CHECK(h.size() == 1 && h[0].hurts && h[0].strike == "nova"); CHECK(b.pending().size() == 2);
      CHECK(b.TakeLooks().size() == 1);  // the centre now, the ring follows
      int hurt = 0, late = 0; for (int i = 0; i < 120; ++i) { for (const auto& x : b.Tick(1 / 60.f, V{0, 0, 0})) hurt += x.hurts; late += int(b.TakeLooks().size()); }
      CHECK(hurt == 1 && late == 8 && b.pending().empty()); }  // two vents within half a second hurt once
    { Bursts b; b.Add({20, 0, 0}, 16.5f, 0, "nova"); CHECK(!b.Tick(.02f, V{0, 0, 0})[0].hurts); }
    { Bursts b; b.Add({0, 6, 0}, 3, 0, "air"); CHECK(!b.Tick(.02f, V{0, 0, 0})[0].hurts); }  // above the head
    CHECK(Within({{1, 2}}, 1.5f) && !Within({{1, 2}}, 2.5f) && !Within({}, 0));
    std::printf(failed ? "%d failed\n" : "mhw_signature ok\n", failed);
    return failed != 0;
}
