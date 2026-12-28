#pragma once
// Pictures of a recorded Terraria fight, drawn from BuildSprites itself (tools/terraria/replay.py).
#include "lab/terraria_core.hpp"
#include <windows.h>
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <filesystem>
#include <fstream>
#include <map>
#include <string>
#include <vector>
namespace replay {
namespace fs = std::filesystem;
using namespace nbl::lab::terraria;
struct Sheet { int w = 0, h = 0; std::vector<uint8_t> px; };
struct Sheets {
    fs::path folder; std::map<std::string, Sheet> held;
    Sheet& operator()(const std::string& name) {
        auto [it, fresh] = held.try_emplace(name);
        if (fresh || !it->second.w)  // unpacked on first use: may still be on its way
            if (std::ifstream in(folder / (name + ".etdi"), std::ios::binary); in) {
                char magic[4]; uint32_t w = 0, h = 0;
                in.read(magic, 4).read(reinterpret_cast<char*>(&w), 4).read(reinterpret_cast<char*>(&h), 4);
                it->second = {int(w), int(h), std::vector<uint8_t>(size_t(w) * h * 4)};
                in.read(reinterpret_cast<char*>(it->second.px.data()), std::streamsize(it->second.px.size()));
            }
        return it->second;
    }
    SheetSize Sizes() { return [this](const std::string& n) -> std::optional<Size> { auto& k = (*this)(n); return k.w ? std::optional<Size>({k.w, k.h}) : std::nullopt; }; }
};
constexpr int W = 1280, H = 720;
struct Picture {
    float left, top, zoom = 1; std::vector<uint8_t> img = std::vector<uint8_t>(size_t(W) * H * 3);
    uint8_t* At(int x, int y) { return &img[(size_t(H - 1 - y) * W + size_t(x)) * 3]; }
    void Box(float x0, float y0, float x1, float y1, uint8_t r, uint8_t g, uint8_t b) {
        for (int y = std::max(0, int((y0 - top) * zoom)); y < std::min(H, int((y1 - top) * zoom)); y++)
            for (int x = std::max(0, int((x0 - left) * zoom)); x < std::min(W, int((x1 - left) * zoom)); x++) { auto* o = At(x, y); o[0] = b; o[1] = g; o[2] = r; }
    }
    void Draw(const Sprite& s, const Sheet& k) {
        std::array<float, 8> c;
        for (size_t i = 0; i < 8; i++) c[i] = (s.corner[i] - (i & 1 ? top : left)) * zoom;
        const float ax = c[2] - c[0], ay = c[3] - c[1], bx = c[6] - c[0], by = c[7] - c[1], det = ax * by - ay * bx;
        if (std::abs(det) < .0001f) return;
        const auto [lx, hx] = std::minmax({c[0], c[2], c[4], c[6]}); const auto [ly, hy] = std::minmax({c[1], c[3], c[5], c[7]});
        for (int py = std::max(0, int(ly)); py < std::min(H, int(hy) + 1); py++)
            for (int px = std::max(0, int(lx)); px < std::min(W, int(hx) + 1); px++) {
                const float dx = float(px) - c[0], dy = float(py) - c[1], u = (dx * by - dy * bx) / det, v = (dy * ax - dx * ay) / det;
                if (u < 0 || v < 0 || u >= 1 || v >= 1) continue;
                const int tx = std::clamp(int((s.u0 + (s.u1 - s.u0) * u) * float(k.w)), 0, k.w - 1), ty = std::clamp(int((s.v0 + (s.v1 - s.v0) * v) * float(k.h)), 0, k.h - 1);
                const uint8_t* q = &k.px[(size_t(ty) * size_t(k.w) + size_t(tx)) * 4]; const int a = q[3] * s.a / 255; auto* o = At(px, py);
                o[0] = uint8_t((o[0] * (255 - a) + q[2] * s.b / 255 * a) / 255); o[1] = uint8_t((o[1] * (255 - a) + q[1] * s.g / 255 * a) / 255); o[2] = uint8_t((o[2] * (255 - a) + q[0] * s.r / 255 * a) / 255);
            }
    }
    void Save(const fs::path& file) {
        BITMAPFILEHEADER fh{0x4D42, DWORD(54 + img.size()), 0, 0, 54}; BITMAPINFOHEADER ih{40, W, H, 1, 24, 0, 0, 0, 0, 0, 0};
        std::ofstream o(file, std::ios::binary);
        o.write(reinterpret_cast<char*>(&fh), sizeof(fh)).write(reinterpret_cast<char*>(&ih), sizeof(ih)).write(reinterpret_cast<char*>(img.data()), std::streamsize(img.size()));
    }
};
// Recording: floor (float), then per frame tick, day, npc count, shot count (int32), player x, y (float), the bodies, the shots.
inline int Replay(const fs::path& file, const fs::path& folder, const fs::path& dir, const std::vector<int>& wanted) {
    std::ifstream in(file, std::ios::binary); Sheets sheets{folder, {}}; Trails trails; Frame f; float floor = 0; size_t most = 0; double slowest = 0;
    fs::create_directories(dir); in.read(reinterpret_cast<char*>(&floor), 4);
    for (int index = 0;; index++) {
        int32_t head[4]; float at[2];
        if (!in.read(reinterpret_cast<char*>(head), 16).read(reinterpret_cast<char*>(at), 8)) break;
        f.tick = uint32_t(head[0]); f.day = head[1] != 0; f.npcs.resize(size_t(head[2])); f.projectiles.resize(size_t(head[3]));
        in.read(reinterpret_cast<char*>(f.npcs.data()), std::streamsize(f.npcs.size() * sizeof(Npc))).read(reinterpret_cast<char*>(f.projectiles.data()), std::streamsize(f.projectiles.size() * sizeof(Projectile)));
        trails.Add(f);
        LARGE_INTEGER a, b, rate; QueryPerformanceFrequency(&rate); QueryPerformanceCounter(&a);
        const auto sprites = BuildSprites(f, trails, sheets.Sizes(), {at[0], at[1]});
        QueryPerformanceCounter(&b);
        most = std::max(most, sprites.size()); if (index > 300) slowest = std::max(slowest, double(b.QuadPart - a.QuadPart) * 1000 / double(rate.QuadPart));
        for (const auto& s : sprites) for (const float c : s.corner) if (!std::isfinite(c)) { std::printf("frame %d: %s has no finite corner\n", index, s.sheet.c_str()); return 1; }
        if (std::find(wanted.begin(), wanted.end(), index) == wanted.end()) continue;
        float x0 = at[0] - 100, x1 = at[0] + 100, y0 = floor - 300, y1 = floor + 30;  // the player and every body in the picture, at most three times smaller
        for (const auto& n : f.npcs) if (std::abs(n.x - at[0]) < 1500 && std::abs(n.y - at[1]) < 1100) { x0 = std::min(x0, n.x - 160); x1 = std::max(x1, n.x + 160); y0 = std::min(y0, n.y - 160); y1 = std::max(y1, n.y + 60); }
        const float zoom = std::clamp(std::min(W / (x1 - x0), H / (y1 - y0)), .33f, 2.f);
        Picture p{(x0 + x1) / 2 - W / zoom / 2, (y0 + y1) / 2 - H / zoom / 2, zoom};
        for (size_t i = 0; i < p.img.size(); i += 3) { p.img[i] = 110; p.img[i + 1] = 85; p.img[i + 2] = 70; }
        p.Box(p.left, floor, p.left + W / zoom, floor + 2000, 90, 90, 90); p.Box(at[0] - 10, at[1] - 21, at[0] + 10, at[1] + 21, 240, 240, 240);
        for (const auto& s : sprites) p.Draw(s, sheets(s.sheet));
        p.Save(dir / (file.stem().string() + "_" + std::to_string(index) + ".bmp"));
    }
    std::string missing; for (const auto& [name, s] : sheets.held) if (!s.w) missing += " " + name;
    std::printf("%s: at most %zu sprites, slowest %.2f ms, no sheet:%s\n", file.stem().string().c_str(), most, slowest, missing.c_str());
    return 0;
}
}  // namespace replay
