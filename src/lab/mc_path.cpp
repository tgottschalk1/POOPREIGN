#include "lab/mc_path.hpp"

#include <algorithm>
#include <cmath>
#include <filesystem>
#include <fstream>
#include <queue>
#include <unordered_map>
#include <nlohmann/json.hpp>
#include "lab/arena2d.hpp"
#include "platform/log.hpp"

namespace nbl::lab::mc_path {
namespace {
using game::Vec3;
namespace fs = std::filesystem;
constexpr float kCell = 4.f;

struct Mesh {
    std::vector<Vec3> verts;
    std::vector<std::vector<int>> polys, neighbours;
    std::vector<Vec3> centres;
    std::unordered_map<long long, std::vector<int>> grid;
    bool loaded = false, failed = false;
};
Mesh g;
fs::path g_path;

long long Key(int x, int z) { return (long long(x) << 32) ^ (unsigned(z)); }

void Load() {
    if (g.loaded || g.failed) return;
    std::ifstream in(g_path);
    if (!in) { g.failed = true; platform::log::Info("mc_path: no navigation data in this package, walking straight"); return; }
    try {
        const auto j = nlohmann::json::parse(in);
        for (const auto& v : j.at("vertices")) g.verts.push_back({v[0].get<float>(), v[1].get<float>(), v[2].get<float>()});
        for (const auto& p : j.at("polygons")) g.polys.push_back(p.get<std::vector<int>>());
        for (const auto& n : j.at("neighbours")) g.neighbours.push_back(n.get<std::vector<int>>());
        for (size_t i = 0; i < g.polys.size(); ++i) {
            Vec3 c{};
            float x0 = 1e9f, x1 = -1e9f, z0 = 1e9f, z1 = -1e9f;
            for (const int k : g.polys[i]) {
                const Vec3& v = g.verts[size_t(k)];
                c = {c.x + v.x, c.y + v.y, c.z + v.z};
                x0 = std::min(x0, v.x), x1 = std::max(x1, v.x), z0 = std::min(z0, v.z), z1 = std::max(z1, v.z);
            }
            const float n = float(g.polys[i].size());
            g.centres.push_back({c.x / n, c.y / n, c.z / n});
            for (int cx = int(std::floor(x0 / kCell)); cx <= int(std::floor(x1 / kCell)); ++cx)
                for (int cz = int(std::floor(z0 / kCell)); cz <= int(std::floor(z1 / kCell)); ++cz) g.grid[Key(cx, cz)].push_back(int(i));
        }
        g.loaded = true;
        platform::log::Info("mc_path: navmesh {} polygons, {} vertices", g.polys.size(), g.verts.size());
    } catch (const std::exception& e) {
        g.failed = true;
        platform::log::Warn("mc_path: {}: {}", g_path.string(), e.what());
    }
}

// Height of polygon i's plane at (x, z) when (x, z) lies inside its xz outline.
std::optional<float> HeightIn(int i, float x, float z) {
    const auto& p = g.polys[size_t(i)];
    bool inside = false;
    for (size_t a = 0, b = p.size() - 1; a < p.size(); b = a++) {
        const Vec3 &va = g.verts[size_t(p[a])], &vb = g.verts[size_t(p[b])];
        if ((va.z > z) != (vb.z > z) && x < (vb.x - va.x) * (z - va.z) / (vb.z - va.z + 1e-12f) + va.x) inside = !inside;
    }
    if (!inside) return std::nullopt;
    const Vec3 &a = g.verts[size_t(p[0])], &b = g.verts[size_t(p[1])], &c = g.verts[size_t(p[2])];
    const float ux = b.x - a.x, uy = b.y - a.y, uz = b.z - a.z, vx = c.x - a.x, vy = c.y - a.y, vz = c.z - a.z;
    const float nx = uy * vz - uz * vy, ny = uz * vx - ux * vz, nz = ux * vy - uy * vx;
    if (std::abs(ny) < 1e-6f) return std::nullopt;
    return a.y - (nx * (x - a.x) + nz * (z - a.z)) / ny;
}

// The polygon under a warp-frame point (closest height within `tol`); else the nearest centre within `radius`.
int Locate(const Vec3& p, float tol, float radius) {
    int best = -1;
    float bestD = tol;
    const auto it = g.grid.find(Key(int(std::floor(p.x / kCell)), int(std::floor(p.z / kCell))));
    if (it != g.grid.end())
        for (const int i : it->second)
            if (const auto h = HeightIn(i, p.x, p.z); h && std::abs(*h - p.y) < bestD) bestD = std::abs(*h - p.y), best = i;
    if (best >= 0 || radius <= 0) return best;
    float bestR = radius * radius;
    for (int cx = int(std::floor((p.x - radius) / kCell)); cx <= int(std::floor((p.x + radius) / kCell)); ++cx)
        for (int cz = int(std::floor((p.z - radius) / kCell)); cz <= int(std::floor((p.z + radius) / kCell)); ++cz) {
            const auto c = g.grid.find(Key(cx, cz));
            if (c == g.grid.end()) continue;
            for (const int i : c->second) {
                const Vec3& q = g.centres[size_t(i)];
                const float d = (q.x - p.x) * (q.x - p.x) + (q.z - p.z) * (q.z - p.z);
                if (d < bestR && std::abs(q.y - p.y) < 3) bestR = d, best = i;
            }
        }
    return best;
}

std::optional<Vec3> Shift() { return arena2d::WarpFrameShift(); }
float Dist(const Vec3& a, const Vec3& b) { return std::sqrt((a.x - b.x) * (a.x - b.x) + (a.y - b.y) * (a.y - b.y) + (a.z - b.z) * (a.z - b.z)); }
}  // namespace

void Init(const std::wstring& root) { g_path = fs::path(root) / "mod/minecraft/navmesh_m10.json"; }

std::optional<Vec3> Ground(const Vec3& near, float radius) {
    Load();
    const auto shift = Shift();
    if (!g.loaded || !shift) return std::nullopt;
    const Vec3 p{near.x - shift->x, near.y, near.z - shift->z};
    const int i = Locate(p, 3.f, radius);
    if (i < 0) return std::nullopt;
    const auto h = HeightIn(i, p.x, p.z);
    const Vec3 q = h ? Vec3{p.x, *h, p.z} : g.centres[size_t(i)];
    return Vec3{q.x + shift->x, q.y, q.z + shift->z};
}

bool Find(const Vec3& fromLive, const Vec3& toLive, int maxVisited, std::vector<Vec3>& out) {
    out.clear();
    Load();
    const auto shift = Shift();
    if (!g.loaded || !shift) return false;
    const Vec3 from{fromLive.x - shift->x, fromLive.y, fromLive.z - shift->z}, to{toLive.x - shift->x, toLive.y, toLive.z - shift->z};
    const int start = Locate(from, 2.5f, 2.f), goal = Locate(to, 2.5f, 3.f);
    if (start < 0 || goal < 0) return false;
    // PathFinder.findPath: A* (open set by f = g + h, h = distance to the target), at most maxVisited nodes expanded
    std::unordered_map<int, float> cost{{start, 0.f}};
    std::unordered_map<int, int> came;
    using Item = std::pair<float, int>;
    std::priority_queue<Item, std::vector<Item>, std::greater<>> open;
    open.push({Dist(g.centres[size_t(start)], to), start});
    int visited = 0;
    bool found = start == goal;
    while (!open.empty() && !found) {
        const int cur = open.top().second;
        open.pop();
        if (++visited > maxVisited) break;
        if (cur == goal) { found = true; break; }
        const auto& nb = g.neighbours[size_t(cur)];
        for (size_t k = 0; k < nb.size(); ++k) {
            const int n = nb[k];
            if (n < 0) continue;
            const float step = Dist(g.centres[size_t(cur)], g.centres[size_t(n)]);
            const float c = cost[cur] + step;
            const auto it = cost.find(n);
            if (it != cost.end() && it->second <= c) continue;
            cost[n] = c;
            came[n] = cur;
            open.push({c + Dist(g.centres[size_t(n)], to), n});
        }
    }
    if (!found) return false;
    std::vector<int> chain{goal};
    while (chain.back() != start) chain.push_back(came.at(chain.back()));
    std::reverse(chain.begin(), chain.end());
    // the corridor: portal midpoints between consecutive polygons, then (as PathNavigation skips nodes it can reach
    // directly) every waypoint the mob can walk past in a straight line stays out - the segment and +-0.4 m beside it
    // on the mesh, sampled every 0.5 m
    std::vector<Vec3> corridor{from};
    for (size_t i = 0; i + 1 < chain.size(); ++i) {
        const auto& p = g.polys[size_t(chain[i])];
        const auto& nb = g.neighbours[size_t(chain[i])];
        for (size_t k = 0; k < p.size(); ++k)
            if (nb[k] == chain[i + 1]) {
                const Vec3 &va = g.verts[size_t(p[k])], &vb = g.verts[size_t(p[(k + 1) % p.size()])];
                corridor.push_back({(va.x + vb.x) * .5f, (va.y + vb.y) * .5f, (va.z + vb.z) * .5f});
                break;
            }
    }
    corridor.push_back(to);
    auto clear = [](const Vec3& a, const Vec3& b) {
        const float len = std::hypot(b.x - a.x, b.z - a.z);
        if (len < 1e-3f) return true;
        const float sx = -(b.z - a.z) / len * .4f, sz = (b.x - a.x) / len * .4f;
        for (float t = 0; t <= len; t += .5f) {
            const float f = t / len;
            const Vec3 c{a.x + (b.x - a.x) * f, a.y + (b.y - a.y) * f, a.z + (b.z - a.z) * f};
            for (const float side : {0.f, 1.f, -1.f})
                if (Locate({c.x + sx * side, c.y, c.z + sz * side}, 1.5f, 0) < 0) return false;
        }
        return true;
    };
    size_t at = 0;
    while (at + 1 < corridor.size()) {
        size_t next = corridor.size() - 1;
        while (next > at + 1 && !clear(corridor[at], corridor[next])) --next;
        out.push_back(corridor[next]);
        at = next;
    }
    for (auto& w : out) w = {w.x + shift->x, w.y, w.z + shift->z};
    return true;
}

}  // namespace nbl::lab::mc_path
